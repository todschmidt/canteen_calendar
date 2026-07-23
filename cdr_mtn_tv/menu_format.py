"""Normalize menu price and ABV values for editor storage and TV display."""


def parse_price(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    if s.startswith("$"):
        s = s[1:].strip()
    return s


def format_price(raw: str) -> str:
    s = parse_price(raw)
    if not s:
        return ""
    return f"${s}"


def parse_abv(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return ""
    if s.endswith("%"):
        s = s[:-1].strip()
    return s


def format_abv(raw: str) -> str:
    s = parse_abv(raw)
    if not s:
        return ""
    try:
        return f"{float(s):.1f}%"
    except ValueError:
        return raw.strip()


def price_sort_value(raw: str) -> float:
    s = parse_price(raw)
    if not s:
        return float("inf")
    try:
        return float(s)
    except ValueError:
        return float("inf")


def is_draft_tail_item(row: dict) -> bool:
    abv = (row.get("abv") or "").strip().lower()
    if "mg" in abv:
        return True
    parsed = parse_abv(abv)
    if not parsed:
        return False
    try:
        return float(parsed) == 0.0
    except ValueError:
        return False


def sort_drafts_for_display(rows: list[dict]) -> list[dict]:
    filled = [row for row in rows if (row.get("name") or "").strip()]
    regular = [row for row in filled if not is_draft_tail_item(row)]
    tail = [row for row in filled if is_draft_tail_item(row)]
    regular.sort(key=lambda row: price_sort_value(row.get("price", "")))
    tail.sort(key=lambda row: price_sort_value(row.get("price", "")))
    return regular + tail


def draft_rows_for_display(rows: list[dict], slot_count: int) -> list[dict]:
    sorted_rows = sort_drafts_for_display(rows)
    if len(sorted_rows) >= slot_count:
        return sorted_rows[:slot_count]
    return sorted_rows + [{}] * (slot_count - len(sorted_rows))


def empty_draft_row() -> dict:
    return {"name": "", "abv": "", "price": ""}


def empty_queue_row() -> dict:
    return {"name": "", "abv": "", "price": "", "notes": ""}


def is_draft_row_blank(row: dict) -> bool:
    return not (row.get("name") or "").strip()


def find_draft_promotion_slot(rows: list[dict]) -> int | None:
    for index, row in enumerate(rows):
        if is_draft_row_blank(row):
            return index
    for index, row in enumerate(rows):
        if row.get("out_of_stock"):
            return index
    return None
