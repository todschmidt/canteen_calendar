"""Match leftover StreamYard links on the community news page to S3 videos.

The news page repeats the same video grid on every /page/N/ view. This walks
those pages, keeps each StreamYard link once, and compares the date in the
tile title with dates in the videos-news object names. A filename within
three days counts. It asks before replacing
a link. m applies the suggested file, a number picks another candidate, s skips,
and q stops.

Set WORDPRESS_USER and WORDPRESS_APP_PASSWORD. AWS credentials are the same
ones used to upload the videos.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import list_videos

NEWS_URL = "https://cedarmountaincanteen.com/cedar-mountain-community-news/"
MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "augus": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
MONTH_NAMES = (
    "",
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
STOPWORDS = {
    "cedar",
    "mountain",
    "community",
    "news",
    "presents",
    "present",
    "with",
    "guest",
    "and",
    "the",
    "for",
    "tod",
    "schmidt",
    "cmc",
    "cmctv",
}
STREAMYARD_HREF = re.compile(
    r"""href=["'](https?://streamyard\.com/([A-Za-z0-9]{8,})/?)["']""",
    re.IGNORECASE,
)
FUSION_TEXT = re.compile(r'<div class="fusion-text[^"]*">(.*?)</div>', re.DOTALL)
TITLE_DATE = re.compile(
    r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b",
    re.IGNORECASE,
)
FILE_MDY = re.compile(r"(?<!\d)(\d{1,2})[-_](\d{1,2})[-_](\d{4})(?!\d)")
FILE_YMD = re.compile(r"(?<!\d)(\d{4})[-_](\d{1,2})[-_](\d{1,2})(?!\d)")
FILE_COMPACT = re.compile(r"(?<!\d)(\d{4})(\d{2})(\d{2})(?!\d)")
FILE_MONTH = re.compile(
    r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b",
    re.IGNORECASE,
)


def archive_root(url: str) -> str:
    path = urllib.parse.urlsplit(url)
    cleaned = re.sub(r"/page/\d+/?$", "/", path.path)
    if not cleaned.endswith("/"):
        cleaned += "/"
    return urllib.parse.urlunsplit((path.scheme, path.netloc, cleaned, "", ""))


def page_slug(url: str) -> str:
    root = archive_root(url)
    parts = [part for part in urllib.parse.urlsplit(root).path.split("/") if part]
    if not parts:
        raise SystemExit(f"No page slug in {url}")
    return parts[-1]


def fetch_html(url: str, timeout: float) -> tuple[int, str]:
    req = urllib.request.Request(url, headers={"User-Agent": list_videos.USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def plain_text(fragment: str) -> str:
    text = re.sub(r"<[^>]+>", " ", fragment)
    text = html.unescape(text).replace("\xa0", " ")
    return re.sub(r"\s+", " ", text).strip()


def streamyard_links(page_html: str, page_url: str) -> list[dict]:
    """StreamYard hrefs on this page, paired with the tile title when it is there."""
    found: list[dict] = []
    covered: list[tuple[int, int]] = []
    for block in FUSION_TEXT.finditer(page_html):
        match = STREAMYARD_HREF.search(block.group(1))
        if not match:
            continue
        covered.append((block.start(), block.end()))
        found.append(
            {
                "title": plain_text(block.group(1)),
                "href": match.group(1),
                "page_url": page_url,
            }
        )
    for match in STREAMYARD_HREF.finditer(page_html):
        if any(start <= match.start() < end for start, end in covered):
            continue
        found.append({"title": "", "href": match.group(1), "page_url": page_url})
    return found


def dedupe_links(pages: list[tuple[str, str]]) -> list[dict]:
    """The video grid is copied onto every paginated view. Keep the first copy."""
    unique: list[dict] = []
    seen: set[tuple[str, str, int]] = set()
    for page_url, page_html in pages:
        counts: dict[tuple[str, str], int] = {}
        for item in streamyard_links(page_html, page_url):
            pair = (item["title"], item["href"])
            counts[pair] = counts.get(pair, 0) + 1
            key = (item["title"], item["href"], counts[pair])
            if key in seen:
                continue
            seen.add(key)
            unique.append(item)
    return unique


def collect_pages(start_url: str, timeout: float) -> list[tuple[str, str]]:
    root = archive_root(start_url)
    queue = [root]
    seen: set[str] = set()
    pages: list[tuple[str, str]] = []
    while queue and len(seen) < 40:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)
        print(f"GET {url}")
        status, page_html = fetch_html(url, timeout)
        print(f"status: {status}")
        if status == 404:
            continue
        if status != 200:
            print(f"skipped {url} (HTTP {status})")
            continue
        pages.append((url, page_html))
        for number in re.findall(r"/page/(\d+)/", page_html):
            nxt = f"{root}page/{int(number)}/"
            if nxt not in seen:
                queue.append(nxt)
    return pages


def _valid_day(year: int | None, month: int, day: int) -> tuple[int | None, int, int] | None:
    if not 1 <= month <= 12 or not 1 <= day <= 31:
        return None
    if year is not None and not 2000 <= year <= 2100:
        return None
    try:
        date(year or 2024, month, day)
    except ValueError:
        return None
    return (year, month, day)


def title_date(title: str) -> tuple[int | None, int, int] | None:
    match = TITLE_DATE.search(title)
    if not match:
        return None
    return _valid_day(int(match.group(3)), MONTHS[match.group(1).lower()], int(match.group(2)))


def filename_dates(name: str) -> list[tuple[int | None, int, int]]:
    found: list[tuple[int | None, int, int]] = []

    def add(hit: tuple[int | None, int, int] | None) -> None:
        if hit and hit not in found:
            found.append(hit)

    for match in FILE_MDY.finditer(name):
        add(_valid_day(int(match.group(3)), int(match.group(1)), int(match.group(2))))
    for match in FILE_YMD.finditer(name):
        add(_valid_day(int(match.group(1)), int(match.group(2)), int(match.group(3))))
    for match in FILE_COMPACT.finditer(name):
        add(_valid_day(int(match.group(1)), int(match.group(2)), int(match.group(3))))
    for match in FILE_MONTH.finditer(name):
        year = int(match.group(3)) if match.group(3) else None
        add(_valid_day(year, MONTHS[match.group(1).lower()], int(match.group(2))))
    return found


def name_tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {word for word in words if len(word) > 2 and word not in STOPWORDS and not word.isdigit()}


DATE_WINDOW_DAYS = 3


def _as_date(hit: tuple[int | None, int, int], default_year: int | None) -> date | None:
    year = hit[0] if hit[0] is not None else default_year
    if year is None:
        return None
    try:
        return date(year, hit[1], hit[2])
    except ValueError:
        return None


def days_apart(wanted: tuple[int | None, int, int], hit: tuple[int | None, int, int]) -> int | None:
    left = _as_date(wanted, wanted[0])
    right = _as_date(hit, wanted[0])
    if left is None or right is None:
        return None
    return abs((left - right).days)


def candidates(title: str, names: list[str]) -> list[dict]:
    """Rank S3 names for a tile. Closer dates outrank a name-only match."""
    wanted = title_date(title)
    title_tokens = name_tokens(title)
    dated: list[dict] = []
    named: list[dict] = []
    for name in names:
        hits = filename_dates(name)
        overlap = title_tokens & name_tokens(name)
        if wanted and hits:
            ranked = [
                (distance, hit)
                for hit in hits
                if (distance := days_apart(wanted, hit)) is not None
            ]
            if not ranked:
                continue
            distance, best_hit = min(ranked, key=lambda item: item[0])
            if distance > DATE_WINDOW_DAYS:
                continue
            best_day = _as_date(best_hit, wanted[0])
            if best_day is None:
                continue
            if distance == 0:
                reason = f"date {best_day.isoformat()}"
                score = 100 + len(overlap)
            else:
                unit = "day" if distance == 1 else "days"
                reason = f"date {best_day.isoformat()}, {distance} {unit} apart"
                score = 80 - distance + len(overlap)
            dated.append({"name": name, "reason": reason, "score": score})
            continue
        if overlap:
            named.append({"name": name, "reason": f"name {', '.join(sorted(overlap))}", "score": len(overlap)})
    if dated:
        return sorted(dated, key=lambda item: (-item["score"], item["name"]))[:8]
    return sorted(named, key=lambda item: (-item["score"], item["name"]))[:5]


def list_s3_names() -> list[str]:
    from botocore.exceptions import ClientError, NoCredentialsError

    parsed = urllib.parse.urlparse(list_videos.S3_URI)
    bucket = parsed.netloc
    prefix = parsed.path.lstrip("/")
    if prefix and not prefix.endswith("/"):
        prefix += "/"
    print(f"s3://{bucket}/{prefix}")
    names: list[str] = []
    token = None
    try:
        client = list_videos.s3_client()
        while True:
            kwargs = {"Bucket": bucket, "Prefix": prefix}
            if token:
                kwargs["ContinuationToken"] = token
            response = client.list_objects_v2(**kwargs)
            for item in response.get("Contents") or []:
                key = item.get("Key") or ""
                if key.startswith(prefix) and not key.endswith("/"):
                    names.append(key[len(prefix) :])
            if not response.get("IsTruncated"):
                break
            token = response.get("NextContinuationToken")
    except NoCredentialsError as exc:
        raise SystemExit(
            "AWS credentials were not found. Set AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY."
        ) from exc
    except ClientError as exc:
        raise SystemExit(f"Could not list s3://{bucket}/{prefix}: {exc}") from exc
    names.sort()
    for name in names:
        print(f"  {name}")
    print(f"{len(names)} object(s)")
    return names


def load_page(slug: str, timeout: float) -> tuple[int, str, str, dict[str, str]]:
    auth = list_videos.wordpress_auth()
    if auth is None:
        raise SystemExit("Set WORDPRESS_USER and WORDPRESS_APP_PASSWORD to update links.")
    base, header = auth
    query = urllib.parse.urlencode({"slug": slug, "context": "edit", "status": "any"})
    status, payload = list_videos.wp_json(f"{base}/wp-json/wp/v2/pages?{query}", header, timeout)
    if status in {401, 403}:
        raise SystemExit(f"WordPress rejected the application password (HTTP {status}).")
    if status != 200 or not isinstance(payload, list) or not payload:
        raise SystemExit(f"Could not load the WordPress page {slug!r} (HTTP {status}).")
    page = payload[0]
    content = page.get("content") if isinstance(page.get("content"), dict) else {}
    raw = content.get("raw") or ""
    if not raw:
        raise SystemExit(f"Page {slug!r} has no editable content.")
    return int(page["id"]), raw, base, header


def href_spans(raw: str, href: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    pos = 0
    while True:
        start = raw.find(href, pos)
        if start < 0:
            break
        end = start + len(href)
        if raw[end : end + 1] == "/":
            end += 1
        nxt = raw[end : end + 1]
        if nxt in {"", '"', "'", " ", ">", "\n", "\r", "\t"}:
            spans.append((start, end))
        pos = end
    return spans


def title_needles(title: str) -> list[str]:
    needles: list[str] = []
    hit = title_date(title)
    if hit and hit[0] is not None:
        month = MONTH_NAMES[hit[1]]
        needles.append(f"{month} {hit[2]}, {hit[0]}")
        needles.append(f"{month} {hit[2]}")
    cleaned = plain_text(title)
    if cleaned:
        needles.append(cleaned[:48])
    return needles


def replace_one(raw: str, href: str, title: str, replacement: str) -> str | None:
    """Replace one occurrence. A repeated URL is chosen by the title after that link.

    Image markup sits between the href and the date, so the search runs forward
    until the next copy of the same URL rather than a fixed number of characters.
    """
    spans = href_spans(raw, href)
    if not spans:
        return None
    if len(spans) == 1:
        start, end = spans[0]
        return raw[:start] + replacement + raw[end:]
    needles = [needle for needle in title_needles(title) if needle]
    chosen: tuple[int, int] | None = None
    for index, (start, end) in enumerate(spans):
        window_end = spans[index + 1][0] if index + 1 < len(spans) else end + 8000
        window = html.unescape(raw[start:window_end])
        if any(needle in window for needle in needles):
            chosen = (start, end)
            break
    if chosen is None:
        return None
    start, end = chosen
    return raw[:start] + replacement + raw[end:]


def save_page(base: str, header: dict[str, str], page_id: int, raw: str, timeout: float) -> bool:
    status, body = list_videos.wp_json(
        f"{base}/wp-json/wp/v2/pages/{page_id}",
        header,
        timeout,
        method="POST",
        body={"content": raw},
    )
    if status in {200, 201}:
        return True
    detail = body if isinstance(body, str) else str(body)[:300]
    print(f"wordpress: failed to update page {page_id} HTTP {status} {detail}")
    return False


def ask(prompt: str) -> str:
    try:
        return input(prompt).strip().lower()
    except EOFError:
        print()
        return "q"


def choose(count: int) -> str | int:
    hint = "[m]odify / [s]kip / [q]uit: " if count == 1 else "[m]odify 1, a number, [s]kip, or [q]uit: "
    while True:
        answer = ask(hint)
        if answer in {"q", "quit"}:
            return "q"
        if answer in {"s", "skip", "n"}:
            return "s"
        if answer in {"m", "modify", "y", "yes"} and count >= 1:
            return 1
        if answer.isdigit() and 1 <= int(answer) <= count:
            return int(answer)
        print("Type m, a match number, s, or q.")


def reconcile(links: list[dict], names: list[str], page_id: int, raw: str, base: str, header: dict[str, str], timeout: float) -> int:
    modified = 0
    skipped = 0
    total = len(links)
    for index, item in enumerate(links, start=1):
        matches = candidates(item["title"], names)
        print()
        label = item["title"] or "(no title text on this element)"
        print(f"[{index}/{total}] {label}")
        print(f"  page: {item['page_url']}")
        print(f"  now:  {item['href']}")
        if not matches:
            if title_date(item["title"]):
                print(f"  no S3 file is within {DATE_WINDOW_DAYS} days of this date")
            else:
                print("  no date in the title to match")
            while True:
                answer = ask("[s]kip / [q]uit: ")
                if answer in {"q", "quit"}:
                    print(f"stopped. modified {modified}, skipped {skipped}, left {total - index + 1}.")
                    return 0
                if answer in {"s", "skip", "n"}:
                    break
                print("Type s or q.")
            skipped += 1
            print("skipped")
            continue
        for number, match in enumerate(matches, start=1):
            print(f"  {number}. {match['name']}  ({match['reason']})")
            print(f"     {list_videos.cloudfront_url(match['name'])}")
        choice = choose(len(matches))
        if choice == "q":
            print(f"stopped. modified {modified}, skipped {skipped}, left {total - index + 1}.")
            return 0
        if choice == "s":
            skipped += 1
            print("skipped")
            continue
        chosen = matches[int(choice) - 1]
        replacement = list_videos.cloudfront_url(chosen["name"])
        updated = replace_one(raw, item["href"], item["title"], replacement)
        if updated is None:
            print("could not find this exact link in the page content, skipped")
            skipped += 1
            continue
        if not save_page(base, header, page_id, updated, timeout):
            return 1
        raw = updated
        modified += 1
        print(f"modified -> {replacement}")
    print(f"finished. modified {modified}, skipped {skipped}.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Reconcile StreamYard links on the community news page with S3.")
    parser.add_argument("url", nargs="?", default=NEWS_URL, help="Community news page, or one of its /page/N/ URLs")
    parser.add_argument("--timeout", type=float, default=30.0)
    args = parser.parse_args()

    names = list_s3_names()
    pages = collect_pages(args.url, args.timeout)
    if not pages:
        print("No community news pages could be read.")
        return 1
    links = dedupe_links(pages)
    print(f"{len(links)} StreamYard link(s) on {page_slug(args.url)}")
    if not links:
        print("No StreamYard links to reconcile.")
        return 0
    page_id, raw, base, header = load_page(page_slug(args.url), args.timeout)
    print(f"wordpress page {page_id}")
    return reconcile(links, names, page_id, raw, base, header, args.timeout)


if __name__ == "__main__":
    sys.exit(main())
