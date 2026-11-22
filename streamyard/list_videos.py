"""List recordings in a StreamYard workspace folder.

https://streamyard.com/workspaces/{workspaceId}/folder/{folderId}/videos loads

    GET https://streamyard.com/api/broadcasts/{folderId}/episodes?excludeLive=true&limit=20

The browser sends two cookies: jwt (the session) and csrfToken. The csrf
value is the csrfToken claim inside that same JWT. Set STREAMYARD_JWT to the
jwt cookie value only. Whitespace from a wrapped paste is ignored. The value
is a bearer session: do not commit it.

Downloaded videos are uploaded to
s3://cedar-mountain-podcast-dev-podcast-files/videos-news/. boto3 uses the
standard AWS environment variables (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY,
and AWS_REGION or AWS_DEFAULT_REGION). An object already stored under that
filename is left in place.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import time
import urllib.error
from pathlib import Path
import urllib.parse
import urllib.request

DEFAULT_URL = "https://streamyard.com/workspaces/7JhQFZvrwGcHdMf6ONexOQjO/folder/ibgyy4fhtj/videos"
API_ORIGIN = "https://streamyard.com"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
PAGE_SIZE = 20
MAX_PAGES = 200
S3_URI = "s3://cedar-mountain-podcast-dev-podcast-files/videos-news/"
S3_REGION_FALLBACK = "us-east-1"


def folder_from_url(url: str) -> tuple[str, str]:
    path = url.split("?", 1)[0].rstrip("/")
    match = re.search(r"/workspaces/([^/]+)/folder/([^/]+)/videos$", path)
    if not match:
        raise SystemExit(
            "Expected a folder videos URL: "
            "https://streamyard.com/workspaces/{workspaceId}/folder/{folderId}/videos"
        )
    workspace_id, folder_id = match.group(1), match.group(2)
    if workspace_id.startswith(":") or folder_id.startswith(":"):
        raise SystemExit(f"URL still has a route template: {path}")
    return workspace_id, folder_id


def jwt_value() -> str:
    raw = os.environ.get("STREAMYARD_JWT", "").strip().strip('"').strip("'")
    raw = re.sub(r"\s+", "", raw)
    if raw.lower().startswith("jwt="):
        raw = raw[4:]
    if not raw:
        raise SystemExit("Set STREAMYARD_JWT to the value of the jwt cookie.")
    return raw


def csrf_from_jwt(token: str) -> str:
    parts = token.split(".")
    if len(parts) < 2:
        raise SystemExit("STREAMYARD_JWT is not a JWT (expected three dot-separated parts).")
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except (ValueError, json.JSONDecodeError) as exc:
        raise SystemExit(f"STREAMYARD_JWT payload could not be decoded: {exc}") from exc
    csrf = claims.get("csrfToken") if isinstance(claims, dict) else None
    if not isinstance(csrf, str) or not csrf:
        raise SystemExit("STREAMYARD_JWT has no csrfToken claim.")
    return csrf


def get_json(url: str, jwt: str, timeout: float) -> tuple[int, object | str]:
    csrf = csrf_from_jwt(jwt)
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
            "Cookie": f"jwt={jwt}; csrfToken={csrf}",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            status = resp.status
    except urllib.error.HTTPError as exc:
        body = exc.read()
        status = exc.code
    text = body.decode("utf-8", errors="replace")
    try:
        return status, json.loads(text)
    except json.JSONDecodeError:
        return status, text


def episodes_url(folder_id: str, cursor: str | None) -> str:
    query = {"excludeLive": "true", "limit": str(PAGE_SIZE)}
    if cursor:
        query["cursor"] = cursor
    return f"{API_ORIGIN}/api/broadcasts/{folder_id}/episodes?{urllib.parse.urlencode(query)}"


def episode_title(episode: dict) -> str:
    title = episode.get("title") or episode.get("name")
    return title if isinstance(title, str) and title else str(episode.get("id") or "recording")


def episode_started(episode: dict) -> str:
    when = episode.get("startedAt") or episode.get("createdAt")
    return when if isinstance(when, str) else ""


def print_episode(episode: dict) -> None:
    print(
        f"  - {episode.get('id')}  status={episode.get('status')}  "
        f"started={episode_started(episode)}  title={episode_title(episode)!r}"
    )


def safe_filename(title: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]', "-", title)
    cleaned = re.sub(r"\s+", " ", cleaned).strip().rstrip(".")
    if not cleaned:
        cleaned = "recording"
    if not cleaned.lower().endswith(".mp4"):
        cleaned += ".mp4"
    return cleaned[:180]


def signed_video_url(folder_id: str, episode: dict, jwt: str, timeout: float) -> str:
    media_id = episode.get("id")
    broadcast_id = episode.get("broadcastId") or folder_id
    query = urllib.parse.urlencode({"mediaId": media_id, "type": "video"})
    url = f"{API_ORIGIN}/api/broadcasts/{broadcast_id}/vod_download_urls?{query}"
    print(f"GET {API_ORIGIN}/api/broadcasts/{broadcast_id}/vod_download_urls?mediaId={media_id}&type=video")
    status, payload = get_json(url, jwt, timeout)
    print(f"status: {status}")
    if status != 200 or not isinstance(payload, dict):
        detail = payload if isinstance(payload, (dict, list)) else str(payload)[:800]
        raise SystemExit(f"Could not get a download URL: {detail}")
    video_url = payload.get("videoUrl")
    if not isinstance(video_url, str) or not video_url:
        raise SystemExit(f"Download response had no videoUrl. Keys: {sorted(payload)}")
    return video_url


def s3_target(filename: str) -> tuple[str, str]:
    parsed = urllib.parse.urlparse(S3_URI)
    if parsed.scheme != "s3" or not parsed.netloc:
        raise SystemExit(f"Not an s3 URI: {S3_URI}")
    prefix = parsed.path.lstrip("/")
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    return parsed.netloc, prefix + filename


def s3_client():
    try:
        import boto3
    except ImportError as exc:
        raise SystemExit("boto3 is required to upload videos to S3.") from exc
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or S3_REGION_FALLBACK
    return boto3.client("s3", region_name=region)


def s3_object_exists(bucket: str, key: str) -> bool:
    from botocore.exceptions import ClientError, NoCredentialsError

    try:
        s3_client().head_object(Bucket=bucket, Key=key)
    except NoCredentialsError as exc:
        raise SystemExit(
            "AWS credentials were not found. Set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY."
        ) from exc
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        if code in {"404", "NoSuchKey", "NotFound"}:
            return False
        raise
    return True


def _fmt_bytes(amount: float) -> str:
    if amount >= 1024**3:
        return f"{amount / 1024**3:.2f} GB"
    if amount >= 1024**2:
        return f"{amount / 1024**2:.1f} MB"
    if amount >= 1024:
        return f"{amount / 1024:.0f} KB"
    return f"{amount:.0f} B"


def _fmt_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    minutes, secs = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


class Progress:
    """One-line transfer meter. Rewrites itself on a terminal."""

    def __init__(self, label: str, total: int | None):
        self.label = label
        self.total = total if total and total > 0 else None
        self.done = 0
        self.started = time.monotonic()
        self.last_draw = 0.0
        self.tty = sys.stdout.isatty()

    def add(self, count: int) -> None:
        self.done += count
        now = time.monotonic()
        if now - self.last_draw >= 0.25:
            self.render()
            self.last_draw = now

    def render(self, final: bool = False) -> None:
        elapsed = max(time.monotonic() - self.started, 0.001)
        rate = self.done / elapsed
        if self.total:
            frac = min(1.0, self.done / self.total)
            filled = int(round(frac * 28))
            bar = f"[{'#' * filled}{'-' * (28 - filled)}] "
            pct = f"{frac * 100:5.1f}% "
            amounts = f"{_fmt_bytes(self.done)}/{_fmt_bytes(self.total)}"
            remaining = (self.total - self.done) / rate if rate else 0
            eta = f"  eta {_fmt_duration(remaining)}"
        else:
            bar = ""
            pct = ""
            amounts = _fmt_bytes(self.done)
            eta = ""
        line = f"{self.label} {pct}{bar}{amounts}  {_fmt_bytes(rate)}/s{eta}"
        if self.tty:
            print("\r" + line.ljust(100), end="\n" if final else "", flush=True)
        else:
            print(line, flush=True)

    def finish(self) -> None:
        self.render(final=True)


def upload_video(path: Path) -> str:
    """Upload a video unless videos-news/ already has that filename."""
    bucket, key = s3_target(path.name)
    uri = f"s3://{bucket}/{key}"
    if s3_object_exists(bucket, key):
        print(f"already in bucket: {uri}")
        return uri
    print(f"upload {uri}")
    progress = Progress("upload", path.stat().st_size)

    def _on_upload(count: int) -> None:
        progress.add(count)

    s3_client().upload_file(
        str(path),
        bucket,
        key,
        ExtraArgs={"ContentType": "video/mp4"},
        Callback=_on_upload,
    )
    progress.finish()
    print(f"uploaded {uri}")
    return uri


def download_file(url: str, dest: Path, timeout: float) -> None:
    parsed = urllib.parse.urlsplit(url)
    print(f"GET {parsed.scheme}://{parsed.netloc}{parsed.path}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method="GET")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as out:
        length = resp.headers.get("Content-Length")
        total = int(length) if length and length.isdigit() else None
        print(f"status: {resp.status}  type: {resp.headers.get('Content-Type', '')}")
        progress = Progress("download", total)
        while True:
            block = resp.read(256 * 1024)
            if not block:
                break
            out.write(block)
            progress.add(len(block))
        progress.finish()
    print(f"saved {dest} ({_fmt_bytes(progress.done)})")


def main() -> int:
    parser = argparse.ArgumentParser(description="List recordings in a StreamYard workspace folder.")
    parser.add_argument("url", nargs="?", default=DEFAULT_URL, help="Workspace folder videos URL")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument(
        "--download-oldest",
        action="store_true",
        help="Download only the oldest recording into streamyard/downloads",
    )
    args = parser.parse_args()

    workspace_id, folder_id = folder_from_url(args.url)
    jwt = jwt_value()
    print(f"workspace: {workspace_id}")
    print(f"folder: {folder_id}")

    cursor: str | None = None
    seen_cursors: set[str] = set()
    episodes_all: list[dict] = []

    for page in range(1, MAX_PAGES + 1):
        url = episodes_url(folder_id, cursor)
        print(f"GET {url}")
        try:
            status, payload = get_json(url, jwt, args.timeout)
        except urllib.error.URLError as exc:
            print(f"FAILED: could not reach streamyard.com ({exc.reason})")
            return 2

        print(f"status: {status}")
        if status == 401:
            print("REJECTED: StreamYard did not accept this jwt.")
            if isinstance(payload, (dict, list)):
                print(json.dumps(payload)[:500])
            elif isinstance(payload, str) and payload.strip():
                print(payload[:500])
            return 1
        if status != 200 or not isinstance(payload, dict):
            print("UNEXPECTED response")
            if isinstance(payload, (dict, list)):
                print(json.dumps(payload, indent=2)[:4000])
            else:
                print(str(payload)[:800])
            return 1

        episodes = payload.get("episodes")
        if not isinstance(episodes, list):
            print("UNEXPECTED response: no episodes list")
            print(json.dumps(payload, indent=2)[:4000])
            return 1

        print(f"page {page}: {len(episodes)} recording(s)")
        for episode in episodes:
            if isinstance(episode, dict):
                if not args.download_oldest:
                    print_episode(episode)
                episodes_all.append(episode)

        if not payload.get("hasMore"):
            break

        next_cursor = payload.get("nextCursor") or payload.get("endCursor")
        if not isinstance(next_cursor, str) or not next_cursor or next_cursor in seen_cursors:
            break
        seen_cursors.add(next_cursor)
        cursor = next_cursor
    else:
        print(f"STOPPED: hit the {MAX_PAGES} page cap")

    print(f"OK: {len(episodes_all)} recording(s)")
    if not args.download_oldest:
        return 0
    if not episodes_all:
        print("No recordings to download.")
        return 1

    oldest = min(episodes_all, key=episode_started)
    print(
        f"oldest: {oldest.get('id')}  started={episode_started(oldest)}  "
        f"title={episode_title(oldest)!r}"
    )
    dest = Path(__file__).resolve().parent / "downloads" / safe_filename(episode_title(oldest))
    bucket, key = s3_target(dest.name)
    if s3_object_exists(bucket, key):
        print(f"already in bucket: s3://{bucket}/{key}")
        return 0
    if not dest.is_file():
        video_url = signed_video_url(folder_id, oldest, jwt, args.timeout)
        try:
            download_file(video_url, dest, max(args.timeout, 120.0))
        except urllib.error.HTTPError as exc:
            print(f"FAILED: download HTTP {exc.code}")
            print(exc.read(500).decode("utf-8", errors="replace"))
            return 1
        except urllib.error.URLError as exc:
            print(f"FAILED: download could not reach storage ({exc.reason})")
            return 2
    else:
        print(f"local file already downloaded: {dest}")
    upload_video(dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
