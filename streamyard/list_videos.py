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

After a video is in the bucket, posts that link to
https://streamyard.com/{mediaId} are updated to
https://cedarmountainnews.todschmidt.com/videos-news/{filename}. Set
WORDPRESS_USER and WORDPRESS_APP_PASSWORD (an application password). A post
that does not contain the StreamYard link is left unchanged.

--sync walks every recording from oldest to newest. Add --confirm to ask
before each download, upload, and link update. y does that recording, n skips
it, q stops.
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
CLOUDFRONT_BASE = "https://cedarmountainnews.todschmidt.com/videos-news/"
WORDPRESS_URL = "https://cedarmountaincanteen.com"
WORDPRESS_TYPES = ("posts", "pages", "tribe_events")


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


def cloudfront_url(filename: str) -> str:
    return CLOUDFRONT_BASE + urllib.parse.quote(filename)


def wordpress_auth() -> tuple[str, dict[str, str]] | None:
    user = os.environ.get("WORDPRESS_USER", "").strip()
    password = os.environ.get("WORDPRESS_APP_PASSWORD", "").replace(" ", "")
    if not user or not password:
        return None
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    base = os.environ.get("WORDPRESS_URL", WORDPRESS_URL).rstrip("/")
    return base, {"Authorization": f"Basic {token}"}


def wp_json(url: str, auth_header: dict[str, str], timeout: float, method: str = "GET", body: dict | None = None):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Accept": "application/json", "User-Agent": USER_AGENT, **auth_header}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", errors="replace"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        return exc.code, detail


def replace_streamyard_link(media_id: str, filename: str, timeout: float) -> None:
    """Point WordPress hrefs for this recording at CloudFront.

    Missing links are not an error. Live /watch/ links are a different path
    and are not changed.
    """
    auth = wordpress_auth()
    streamyard = f"https://streamyard.com/{media_id}"
    replacement = cloudfront_url(filename)
    if auth is None:
        print(
            "wordpress: skipped (set WORDPRESS_USER and WORDPRESS_APP_PASSWORD "
            f"to replace {streamyard})"
        )
        return

    base, header = auth
    pattern = re.compile(
        rf"https?://streamyard\.com/{re.escape(media_id)}/?(?=[\"'\s<>]|$)",
        re.IGNORECASE,
    )
    updated = 0
    for rest_base in WORDPRESS_TYPES:
        page = 1
        while page <= 20:
            query = urllib.parse.urlencode(
                {
                    "search": media_id,
                    "per_page": 100,
                    "page": page,
                    "context": "edit",
                    "status": "any",
                }
            )
            status, payload = wp_json(
                f"{base}/wp-json/wp/v2/{rest_base}?{query}",
                header,
                timeout,
            )
            if status == 400 and page > 1:
                break
            if status in {401, 403}:
                print(f"wordpress: {rest_base} rejected the application password (HTTP {status})")
                return
            if status == 404:
                break
            if status != 200 or not isinstance(payload, list):
                print(f"wordpress: {rest_base} search returned HTTP {status}")
                break
            if not payload:
                break
            for post in payload:
                raw = ""
                content = post.get("content")
                if isinstance(content, dict):
                    raw = content.get("raw") or ""
                if not raw or not pattern.search(raw):
                    continue
                new_raw, count = pattern.subn(replacement, raw)
                if count == 0 or new_raw == raw:
                    continue
                write_status, write_body = wp_json(
                    f"{base}/wp-json/wp/v2/{rest_base}/{post.get('id')}",
                    header,
                    timeout,
                    method="POST",
                    body={"content": new_raw},
                )
                title = post.get("title")
                title_text = title.get("raw") if isinstance(title, dict) else title
                if write_status in {200, 201}:
                    updated += 1
                    print(f"wordpress: updated {rest_base} {post.get('id')} {title_text!r} ({count} link(s))")
                else:
                    detail = write_body if isinstance(write_body, str) else json.dumps(write_body)[:300]
                    print(f"wordpress: failed to update {rest_base} {post.get('id')} HTTP {write_status} {detail}")
            if len(payload) < 100:
                break
            page += 1

    if updated == 0:
        print(f"wordpress: link not found ({streamyard})")
    else:
        print(f"wordpress: {updated} item(s) now point to {replacement}")


def episode_destination(episode: dict) -> tuple[Path, str, str]:
    dest = Path(__file__).resolve().parent / "downloads" / safe_filename(episode_title(episode))
    bucket, key = s3_target(dest.name)
    return dest, bucket, key


def episode_action(dest: Path, bucket: str, key: str) -> str:
    if s3_object_exists(bucket, key):
        return "already in S3; update the WordPress link only"
    if dest.is_file():
        return "upload the local file, then update the WordPress link"
    return "download, upload, then update the WordPress link"


def confirm_episode(index: int, total: int, episode: dict, dest: Path, bucket: str, key: str) -> str:
    """Return yes, skip, or quit. Anything else is asked again."""
    print()
    print(
        f"[{index}/{total}] {episode.get('id')}  started={episode_started(episode)}  "
        f"title={episode_title(episode)!r}"
    )
    print(f"  file: {dest.name}")
    print(f"  s3:   s3://{bucket}/{key}")
    print(f"  link: {cloudfront_url(dest.name)}")
    print(f"  next: {episode_action(dest, bucket, key)}")
    while True:
        try:
            answer = input("Do this one? [y]es / [n]ext / [q]uit: ").strip().lower()
        except EOFError:
            print()
            return "quit"
        if answer in {"y", "yes"}:
            return "yes"
        if answer in {"n", "next", "s", "skip"}:
            return "skip"
        if answer in {"q", "quit"}:
            return "quit"
        print("Type y, n, or q.")


def process_episode(folder_id: str, episode: dict, jwt: str, timeout: float) -> int:
    """Download if needed, upload unless the key exists, then update WordPress."""
    dest, bucket, key = episode_destination(episode)
    if s3_object_exists(bucket, key):
        print(f"already in bucket: s3://{bucket}/{key}")
    else:
        if not dest.is_file():
            video_url = signed_video_url(folder_id, episode, jwt, timeout)
            try:
                download_file(video_url, dest, max(timeout, 120.0))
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
    media_id = episode.get("id")
    if isinstance(media_id, str) and media_id:
        replace_streamyard_link(media_id, dest.name, timeout)
    return 0


def sync_episodes(folder_id: str, episodes: list[dict], jwt: str, timeout: float, confirm: bool) -> int:
    ordered = sorted(
        episodes,
        key=lambda episode: (episode_started(episode) == "", episode_started(episode), str(episode.get("id") or "")),
    )
    total = len(ordered)
    if confirm:
        print(f"sync: {total} recording(s), oldest first. y does one, n skips it, q stops.")
    else:
        print(f"sync: {total} recording(s), oldest first.")
    done = 0
    skipped = 0
    for index, episode in enumerate(ordered, start=1):
        dest, bucket, key = episode_destination(episode)
        if confirm:
            choice = confirm_episode(index, total, episode, dest, bucket, key)
            if choice == "quit":
                print(f"stopped. updated {done}, skipped {skipped}, left {total - index + 1}.")
                return 0
            if choice == "skip":
                skipped += 1
                print("skipped")
                continue
        else:
            print()
            print(
                f"[{index}/{total}] {episode.get('id')}  started={episode_started(episode)}  "
                f"title={episode_title(episode)!r}"
            )
        status = process_episode(folder_id, episode, jwt, timeout)
        if status != 0:
            return status
        done += 1
    print(f"sync finished. updated {done}, skipped {skipped}.")
    return 0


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
    parser.add_argument(
        "--sync",
        action="store_true",
        help="Download, upload, and update links for every recording, oldest first",
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="With --sync, ask before each one. y does it, n skips it, q stops",
    )
    args = parser.parse_args()
    if args.download_oldest and args.sync:
        parser.error("Use either --download-oldest or --sync.")
    if args.confirm and not args.sync:
        parser.error("--confirm is used with --sync.")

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
                if not args.download_oldest and not args.sync:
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
    if args.sync:
        if not episodes_all:
            print("No recordings to sync.")
            return 1
        return sync_episodes(folder_id, episodes_all, jwt, args.timeout, args.confirm)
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
    return process_episode(folder_id, oldest, jwt, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
