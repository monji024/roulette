#!/usr/bin/env python3
import curses
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("ESCDELAY", "25")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from game.online import default_port, host_game, join_game
from game.score import DATA_DIR, PROJECT_ROOT, ScoreManager
from game.solo import play_solo
from game.sound import play_theme, stop_theme
from game.tui import init_theme, run_form, run_menu, run_rules_screen, run_stats_screen

menu_items = [
    ("1", "Play Solo", "face The Stranger right now"),
    ("2", "Host Room", "host an online 2-player match"),
    ("3", "Join Room", "join a friend's room"),
    ("4", "Rules", "real Russian Roulette laws"),
    ("5", "Record", "survival & death record"),
    ("6", "Quit", "turn off the lamp"),
]


def check_permissions() -> bool:
    for d in (PROJECT_ROOT, DATA_DIR):
        try:
            d.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=d, delete=True):
                pass
        except OSError:
            print(f"Cannot write to {d}. Run ROULETTE from a writable directory.")
            return False
    return True


def parse_port(raw: str) -> int:
    cleaned = raw.strip()
    if cleaned.isdigit():
        val = int(cleaned)
        if 1 <= val <= 65535:
            return val
    return default_port


def validate_port_field(raw) -> str:
    cleaned = str(raw).strip()
    if not cleaned.isdigit():
        return "Port must be a number from 1 to 65535"
    if not (1 <= int(cleaned) <= 65535):
        return "Port must be between 1 and 65535"
    return ""


def validate_host_form(values: dict) -> str:
    err = validate_port_field(values.get("port", ""))
    if err:
        return err
    if values.get("server_mode") == "remote":
        address = str(values.get("address", "")).strip()
        if not address:
            return "Remote IP is required for a remote host"
        if any(ch.isspace() for ch in address):
            return "Remote IP cannot contain spaces"
    return ""


def validate_join_form(values: dict) -> str:
    err = validate_port_field(values.get("port", ""))
    if err:
        return err
    address = str(values.get("address", "")).strip()
    if any(ch.isspace() for ch in address):
        return "Server IP cannot contain spaces"
    return ""


def handle_solo(win):
    fields = [
        {"key": "name", "label": "Your Name", "kind": "text", "default": "Player", "max_len": 18},
        {
            "key": "rule_mode",
            "label": "Rule Set",
            "kind": "choice",
            "default": "open",
            "options": [("open", "Open"), ("classic", "No-Spin"), ("spin", "Spin Each")],
        },
        {
            "key": "bullets",
            "label": "Live Rounds",
            "kind": "choice",
            "default": 1,
            "options": [(1, "1"), (2, "2"), (3, "3"), (4, "4"), (5, "5")],
        },
    ]
    data = run_form(win, "SOLO - THE CELLAR", fields)
    if data is None:
        return
    name = str(data["name"]).strip() or "Player"
    play_solo(win, name, rule_mode=str(data["rule_mode"]), bullets=int(data["bullets"]))


def handle_host(win):
    fields = [
        {"key": "name", "label": "Your Name", "kind": "text", "default": "Player", "max_len": 18},
        {"key": "room", "label": "Room Name", "kind": "text", "default": "cellar", "required": True, "max_len": 20},
        {
            "key": "rule_mode",
            "label": "Rule Set",
            "kind": "choice",
            "default": "open",
            "options": [("open", "Open"), ("classic", "No-Spin"), ("spin", "Spin Each")],
        },
        {
            "key": "bullets",
            "label": "Live Rounds",
            "kind": "choice",
            "default": 1,
            "options": [(1, "1"), (2, "2"), (3, "3"), (4, "4"), (5, "5")],
        },
        {
            "key": "server_mode",
            "label": "Server",
            "kind": "choice",
            "default": "local",
            "options": [("local", "Local"), ("remote", "Remote")],
        },
        {"key": "address", "label": "Remote IP", "kind": "text", "default": "", "placeholder": "blank for local", "max_len": 32},
        {"key": "port", "label": "Port", "kind": "text", "default": str(default_port), "max_len": 5},
    ]
    data = run_form(win, "HOST A ROOM", fields, validate=validate_host_form)
    if data is None:
        return
    name = str(data["name"]).strip() or "Player"
    room = str(data["room"]).strip() or "cellar"
    port = parse_port(str(data["port"]))
    address = str(data["address"]).strip() if data["server_mode"] == "remote" else None
    host_game(
        win,
        name,
        room,
        server_address=address,
        port=port,
        rule_mode=str(data["rule_mode"]),
        bullets=int(data["bullets"]),
    )


def handle_join(win):
    fields = [
        {"key": "name", "label": "Your Name", "kind": "text", "default": "Player", "max_len": 18},
        {"key": "room", "label": "Room Name", "kind": "text", "default": "cellar", "required": True, "max_len": 20},
        {"key": "address", "label": "Server IP", "kind": "text", "default": "127.0.0.1", "required": True, "max_len": 32},
        {"key": "port", "label": "Port", "kind": "text", "default": str(default_port), "max_len": 5},
    ]
    data = run_form(win, "JOIN A ROOM", fields, validate=validate_join_form)
    if data is None:
        return
    name = str(data["name"]).strip() or "Player"
    room = str(data["room"]).strip() or "cellar"
    address = str(data["address"]).strip()
    port = parse_port(str(data["port"]))
    join_game(win, name, room, address, port=port)


def app(win):
    init_theme()
    win.keypad(True)
    play_theme()
    run_rules_screen(win)
    while True:
        choice = run_menu(win, menu_items)
        if choice == "1":
            handle_solo(win)
        elif choice == "2":
            handle_host(win)
        elif choice == "3":
            handle_join(win)
        elif choice == "4":
            run_rules_screen(win)
        elif choice == "5":
            run_stats_screen(win, ScoreManager().summary())
        elif choice == "6":
            return


def main():
    if not check_permissions():
        sys.exit(1)
    try:
        curses.wrapper(app)
    except KeyboardInterrupt:
        pass
    finally:
        stop_theme()


if __name__ == "__main__":
    main()
