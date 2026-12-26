"""Flask web app for cdr_mtn_tv — single process, no threads."""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from flask import (
    Flask,
    abort,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from events_display.render import (  # noqa: E402
    editor_event_sections,
    fetch_events,
    render_events,
)
from menu_display.render import render_menu  # noqa: E402
from menu_format import empty_draft_row, empty_queue_row, parse_abv, parse_price  # noqa: E402
from menu_storage import save_menu_json  # noqa: E402
from paths import load_config, root_path  # noqa: E402

ROLE = os.environ.get("CDR_ROLE", "editor")


def normalize_menu_drafts(menu: dict, layout: dict) -> None:
    draft_count = layout.get("draft_row_count", 14)
    queue_count = layout.get("draft_queue_row_count", 11)
    draft = menu.setdefault("draft", [])
    while len(draft) < draft_count:
        draft.append(empty_draft_row())
    menu["draft"] = draft[:draft_count]
    queue = menu.setdefault("draft_queue", [])
    while len(queue) < queue_count:
        queue.append(empty_queue_row())
    menu["draft_queue"] = queue[:queue_count]


def create_app(role: str = ROLE) -> Flask:
    app = Flask(__name__)
    app.config["CDR_ROLE"] = role
    app.config["TEMPLATES_AUTO_RELOAD"] = True
    config = load_config()
    app.config["CDR_CONFIG"] = config

    @app.template_filter("editor_price")
    def editor_price(value):
        return parse_price(value or "")

    @app.template_filter("editor_abv")
    def editor_abv(value):
        return parse_abv(value or "")

    def role_allows(*allowed: str) -> bool:
        return role in allowed

    @app.route("/")
    def editor():
        if not role_allows("editor"):
            abort(404)
        menu_path = root_path("data", "menu.json")
        with open(menu_path, encoding="utf-8") as f:
            menu = json.load(f)
        layout = config.get("menu_layout", {})
        normalize_menu_drafts(menu, layout)
        tv1_path = root_path(config["output"]["tv1_menu"])
        menu_updated = None
        if menu_path.exists():
            menu_updated = datetime.fromtimestamp(
                menu_path.stat().st_mtime,
            ).strftime("%I:%M %p").lstrip("0")
        return render_template(
            "editor.html",
            menu=menu,
            config=config,
            saved=request.args.get("saved"),
            menu_updated=menu_updated,
            has_preview=tv1_path.exists(),
            preview_ts=int(time.time()),
        )

    @app.route("/save", methods=["POST"])
    def save_menu():
        if not role_allows("editor"):
            abort(404)
        layout = config.get("menu_layout", {})
        menu = {
            "sidebar_left": request.form.get("sidebar_left", ""),
            "sidebar_right": request.form.get("sidebar_right", ""),
            "draft": [],
            "wine": {
                "note": request.form.get("wine_note", ""),
                "items": [],
            },
            "coffee": {
                "price_line": request.form.get("coffee_price_line", ""),
                "subtext": request.form.get("coffee_subtext", ""),
            },
            "tea": {
                "price_line": request.form.get("tea_price_line", ""),
                "varieties": request.form.get("tea_varieties", ""),
            },
            "cooler_note": request.form.get("cooler_note", ""),
            "food": {"items": []},
            "glass_note": request.form.get("glass_note", ""),
            "footer": {
                "half_pour": request.form.get("footer_half_pour", ""),
                "wifi_password": request.form.get("footer_wifi_password", ""),
                "newsletter": request.form.get("footer_newsletter", ""),
            },
        }
        for i in range(layout.get("draft_row_count", 12)):
            draft_row = {
                "name": request.form.get(f"draft_{i}_name", ""),
                "abv": parse_abv(request.form.get(f"draft_{i}_abv", "")),
                "price": parse_price(request.form.get(f"draft_{i}_price", "")),
            }
            if request.form.get(f"draft_{i}_out_of_stock") == "1":
                draft_row["out_of_stock"] = True
            menu["draft"].append(draft_row)
        queue_count = layout.get("draft_queue_row_count", 11)
        menu["draft_queue"] = []
        for i in range(queue_count):
            menu["draft_queue"].append({
                "name": request.form.get(f"queue_{i}_name", ""),
                "abv": parse_abv(request.form.get(f"queue_{i}_abv", "")),
                "price": parse_price(request.form.get(f"queue_{i}_price", "")),
                "notes": request.form.get(f"queue_{i}_notes", "").strip(),
            })
        for i in range(layout.get("wine_row_count", 11)):
            menu["wine"]["items"].append({
                "name": request.form.get(f"wine_{i}_name", ""),
                "price": parse_price(request.form.get(f"wine_{i}_price", "")),
            })
        for i in range(layout.get("food_row_count", 5)):
            menu["food"]["items"].append({
                "name": request.form.get(f"food_{i}_name", ""),
                "subtext": request.form.get(f"food_{i}_subtext", ""),
                "price": parse_price(request.form.get(f"food_{i}_price", "")),
            })

        menu_path = root_path("data", "menu.json")
        save_menu_json(menu_path, menu)
        render_menu(config=config, menu=menu)
        return redirect(url_for("editor", saved="generated"))

    @app.route("/generate", methods=["POST"])
    def generate_menu():
        if not role_allows("editor"):
            abort(404)
        render_menu(config=config)
        return redirect(url_for("editor", saved="generated"))

    @app.route("/events")
    def events_page():
        if not role_allows("editor"):
            abort(404)
        sections = {"this_week": [], "upcoming": [], "streamed": []}
        error = None
        try:
            raw = fetch_events(config["events_api_url"])
            sections = editor_event_sections(raw)
        except Exception as exc:  # noqa: BLE001
            error = str(exc)
        return render_template(
            "events.html",
            sections=sections,
            config=config,
            error=error,
            saved=request.args.get("saved"),
        )

    @app.route("/events/generate", methods=["POST"])
    def generate_events():
        if not role_allows("editor"):
            abort(404)
        render_events(config=config)
        return redirect(url_for("events_page", saved="generated"))

    @app.route("/tv1")
    def tv1_display():
        if not role_allows("tv1"):
            abort(404)
        return render_template(
            "display.html",
            display_name="TV1 Menu",
            image_endpoint=url_for("tv1_image"),
            refresh_seconds=config["display_refresh_seconds"],
        )

    @app.route("/tv2")
    def tv2_display():
        if not role_allows("tv2"):
            abort(404)
        return render_template(
            "display.html",
            display_name="TV2 Events",
            image_endpoint=url_for("tv2_image"),
            refresh_seconds=config["display_refresh_seconds"],
        )

    @app.route("/image/tv1")
    def tv1_image():
        if not role_allows("tv1", "editor"):
            abort(404)
        path = root_path(config["output"]["tv1_menu"])
        if not path.exists():
            abort(404)
        return send_file(path, mimetype="image/jpeg")

    @app.route("/image/tv2")
    def tv2_image():
        if not role_allows("tv2", "editor"):
            abort(404)
        path = root_path(config["output"]["tv2_events"])
        if not path.exists():
            abort(404)
        return send_file(path, mimetype="image/jpeg")

    return app


def main():
    parser = argparse.ArgumentParser(description="cdr_mtn_tv web app")
    parser.add_argument(
        "--role",
        choices=["editor", "tv1", "tv2"],
        default=ROLE,
        help="App role (editor, tv1 display, tv2 display)",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=None)
    args = parser.parse_args()

    config = load_config()
    port = args.port
    if port is None:
        port_key = args.role if args.role != "editor" else "editor"
        if args.role == "tv1":
            port_key = "tv1"
        elif args.role == "tv2":
            port_key = "tv2"
        port = config["ports"][port_key]

    app = create_app(role=args.role)
    app.run(host=args.host, port=port, threaded=False)


if __name__ == "__main__":
    main()
