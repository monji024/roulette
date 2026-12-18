import curses
import os
import time
from game.art import bang, blood_drip, cylinder_frames, logo, skull
from game.narrator import line, random_quote
from game.sound import is_muted, play_sfx, toggle_mute

rule_names = {
    "open": "OPEN",
    "classic": "NO-SPIN CLASSIC",
    "spin": "SPIN EVERY TURN",
}

taunts = [
    ("1", "Your hand is shaking."),
    ("2", "Spin it. I dare you."),
    ("3", "Count the clicks."),
    ("4", "See you on the other side."),
]

c_normal = 1
c_red = 2
c_gold = 3
c_green = 4
c_dim = 5
c_inv_red = 6
c_inv_white = 7
c_blood = 8


def init_theme():
    try:
        curses.set_escdelay(25)
    except AttributeError:
        pass
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    curses.noecho()
    curses.cbreak()
    if curses.has_colors():
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(c_normal, curses.COLOR_WHITE, -1)
        curses.init_pair(c_red, curses.COLOR_RED, -1)
        curses.init_pair(c_gold, curses.COLOR_YELLOW, -1)
        curses.init_pair(c_green, curses.COLOR_GREEN, -1)
        curses.init_pair(c_dim, curses.COLOR_WHITE, -1)
        curses.init_pair(c_inv_red, curses.COLOR_WHITE, curses.COLOR_RED)
        curses.init_pair(c_inv_white, curses.COLOR_BLACK, curses.COLOR_WHITE)
        curses.init_pair(c_blood, curses.COLOR_RED, curses.COLOR_RED)


def pair(idx: int, extra: int = 0) -> int:
    if curses.has_colors():
        return curses.color_pair(idx) | extra
    return extra


def sync_terminal_size(win):
    try:
        sz = os.get_terminal_size()
        h, w = win.getmaxyx()
        if sz.lines != h or sz.columns != w:
            curses.resizeterm(sz.lines, sz.columns)
            win.clear()
    except (OSError, curses.error):
        curses.update_lines_cols()


def safe_add(win, y: int, x: int, text: str, attr: int = 0):
    max_y, max_x = win.getmaxyx()
    if y < 0 or y >= max_y or x >= max_x:
        return
    text = "".join(ch if ch.isprintable() else " " for ch in str(text))
    if x < 0:
        text = text[-x:]
        x = 0
    limit = max_x - x - 1
    if limit <= 0:
        return
    try:
        win.addstr(y, x, text[:limit], attr)
    except curses.error:
        pass


def draw_box(win, top: int, left: int, height: int, width: int, attr: int = 0, title: str = ""):
    if height < 3 or width < 4:
        return
    horiz = "═" * (width - 2)
    safe_add(win, top, left, "╔" + horiz + "╗", attr)
    safe_add(win, top + height - 1, left, "╚" + horiz + "╝", attr)
    for row in range(top + 1, top + height - 1):
        safe_add(win, row, left, "║", attr)
        safe_add(win, row, left + width - 1, "║", attr)
    if title and len(title) + 6 < width:
        label = f"╣ {title} ╠"
        tx = left + (width - len(label)) // 2
        safe_add(win, top, tx, label, attr | curses.A_BOLD)


def draw_inner_box(win, top: int, left: int, height: int, width: int, attr: int = 0, title: str = ""):
    if height < 3 or width < 4:
        return
    horiz = "─" * (width - 2)
    safe_add(win, top, left, "╭" + horiz + "╮", attr)
    safe_add(win, top + height - 1, left, "╰" + horiz + "╯", attr)
    for row in range(top + 1, top + height - 1):
        safe_add(win, row, left, "│", attr)
        safe_add(win, row, left + width - 1, "│", attr)
    if title and len(title) + 4 < width:
        label = f" {title} "
        tx = left + (width - len(label)) // 2
        safe_add(win, top, tx, label, attr | curses.A_BOLD)


def draw_sep(win, y: int, left: int, width: int, attr: int = 0):
    if width < 3:
        return
    safe_add(win, y, left, "╠" + ("─" * (width - 2)) + "╣", attr)


def draw_centered(win, y: int, left: int, width: int, text: str, attr: int = 0):
    clipped = text[: max(0, width)]
    x = left + max(0, (width - len(clipped)) // 2)
    safe_add(win, y, x, clipped, attr)


def draw_footer(win, hints: list[tuple[str, str]]):
    max_y, max_x = win.getmaxyx()
    y = max_y - 1
    sound_tag = ("M", "Sound:OFF" if is_muted() else "Sound:ON")
    all_hints = hints + [sound_tag]
    total_len = sum(len(k) + len(v) + 5 for k, v in all_hints)
    x = max(1, (max_x - total_len) // 2)
    for key, label in all_hints:
        if x + len(key) + 3 >= max_x:
            break
        safe_add(win, y, x, f" {key} ", pair(c_inv_red, curses.A_BOLD))
        x += len(key) + 2
        safe_add(win, y, x, f" {label}  ", pair(c_normal))
        x += len(label) + 3


def too_small(win, min_h: int = 16, min_w: int = 46) -> bool:
    sync_terminal_size(win)
    h, w = win.getmaxyx()
    if h >= min_h and w >= min_w:
        return False
    win.erase()
    draw_centered(win, h // 2 - 1, 0, w, f"Terminal too small ({w}x{h})", pair(c_red, curses.A_BOLD))
    draw_centered(win, h // 2, 0, w, f"Resize to at least {min_w}x{min_h}", pair(c_dim, curses.A_DIM))
    win.noutrefresh()
    curses.doupdate()
    return True


def read_nav_key(win, timeout_ms: int = -1) -> int:
    win.keypad(True)
    win.timeout(timeout_ms)
    try:
        key = win.getch()
    except curses.error:
        return -1
    if key == curses.KEY_RESIZE:
        sync_terminal_size(win)
        return curses.KEY_RESIZE

    if key == 27:
        win.timeout(25)
        nxt = win.getch()
        if nxt == -1:
            win.timeout(timeout_ms)
            return 27
        if nxt in (ord("["), ord("O")):
            code = win.getch()
            win.timeout(timeout_ms)
            arrows = {
                ord("A"): curses.KEY_UP,
                ord("B"): curses.KEY_DOWN,
                ord("C"): curses.KEY_RIGHT,
                ord("D"): curses.KEY_LEFT,
            }
            if code in arrows:
                return arrows[code]
            while code != -1 and not (0x40 <= code <= 0x7E):
                win.timeout(25)
                code = win.getch()
                win.timeout(timeout_ms)
            return 27
        curses.ungetch(nxt)
        win.timeout(timeout_ms)
        return 27
    return key


def run_rules_screen(win):
    curses.flushinp()
    quote = random_quote()
    rules = [
        ("6 CHAMBERS", "One revolver. 1 to 5 live rounds. Cryptographic fate."),
        ("NO ODDS BAR", "No percentages. No scores. Only cold iron and clicks."),
        ("OPEN MODE", "Pull the trigger directly, or spin the cylinder first."),
        ("NO-SPIN", "Spin once at start. Every empty click narrows the room."),
        ("SPIN MODE", "Cylinder spins before every single pull."),
        ("ONE LIFE", "No points. No second chances. Pull and accept fate."),
    ]
    while True:
        if not too_small(win, 17, 48):
            h, w = win.getmaxyx()
            win.erase()
            bw = min(76, w - 2)
            bh = min(19, h - 2)
            top = max(0, (h - bh - 1) // 2)
            left = max(0, (w - bw) // 2)
            draw_box(win, top, left, bh, bw, pair(c_red), "THE BLOOD COVENANT")
            row = top + 2
            for label, desc in rules:
                if row >= top + bh - 4:
                    break
                safe_add(win, row, left + 3, f"▓ {label:<12}", pair(c_red, curses.A_BOLD))
                safe_add(win, row, left + 18, desc[: max(0, bw - 21)], pair(c_normal))
                row += 1
            draw_sep(win, top + bh - 3, left, bw, pair(c_red, curses.A_DIM))
            draw_centered(win, top + bh - 2, left + 2, bw - 4, quote, pair(c_gold))
            draw_footer(win, [("ANY KEY", "Enter The Room")])
            win.noutrefresh()
            curses.doupdate()

        key = read_nav_key(win, -1)
        if key == curses.KEY_RESIZE:
            continue
        if key in (ord("m"), ord("M")):
            toggle_mute()
            continue
        return


def run_menu(win, items: list[tuple[str, str, str]]) -> str:
    curses.flushinp()
    selected = 0
    quote = random_quote()
    hotkeys = {ord(k): k for k, _, _ in items}

    while True:
        if not too_small(win, 16, 46):
            h, w = win.getmaxyx()
            win.erase()
            bw = min(76, w - 2)
            show_logo = h >= 24 and bw >= 72
            bh = min(22 if show_logo else 14, h - 2)
            top = max(0, (h - bh - 1) // 2)
            left = max(0, (w - bw) // 2)

            draw_box(win, top, left, bh, bw, pair(c_red), "ROULETTE")
            y = top + 1
            if show_logo:
                logo_w = len(logo[0])
                logo_x = left + max(1, (bw - logo_w) // 2)
                for ln in logo:
                    safe_add(win, y, logo_x, ln, pair(c_red, curses.A_BOLD))
                    y += 1
                safe_add(win, y, logo_x, blood_drip[:logo_w], pair(c_red, curses.A_DIM))
                y += 1
                draw_centered(win, y, left + 2, bw - 4, quote, pair(c_gold))
                y += 1
                draw_sep(win, y, left, bw, pair(c_red, curses.A_DIM))
                y += 2
            else:
                draw_centered(win, y, left + 1, bw - 2, "▓▒░  R O U L E T T E  ░▒▓", pair(c_red, curses.A_BOLD))
                y += 1
                draw_centered(win, y, left + 2, bw - 4, "six chambers. one truth. no undo.", pair(c_dim, curses.A_DIM))
                y += 2

            for idx, (k, label, desc) in enumerate(items):
                if y >= top + bh - 1:
                    break
                if idx == selected:
                    safe_add(win, y, left + 4, "▓", pair(c_red, curses.A_BOLD))
                    safe_add(win, y, left + 6, f" [{k}] {label:<14} ", pair(c_inv_red, curses.A_BOLD))
                    if bw >= 58:
                        safe_add(win, y, left + 28, desc[: max(0, bw - 31)], pair(c_normal))
                else:
                    safe_add(win, y, left + 6, f" [{k}] {label:<14} ", pair(c_normal))
                    if bw >= 58:
                        safe_add(win, y, left + 28, desc[: max(0, bw - 31)], pair(c_dim, curses.A_DIM))
                y += 1

            draw_footer(win, [("UP/DOWN", "Move"), ("ENTER", "Select"), ("1-6", "Pick"), ("Q", "Quit")])
            win.noutrefresh()
            curses.doupdate()

        key = read_nav_key(win, -1)
        if key == curses.KEY_RESIZE:
            continue
        if key in (ord("m"), ord("M")):
            toggle_mute()
            continue
        if key in (ord("q"), ord("Q"), 27):
            return items[-1][0]
        if key in (curses.KEY_UP, ord("k"), ord("K"), ord("w"), ord("W")):
            selected = (selected - 1) % len(items)
        elif key in (curses.KEY_DOWN, ord("j"), ord("J"), ord("s"), ord("S")):
            selected = (selected + 1) % len(items)
        elif key in (10, 13, curses.KEY_ENTER, ord(" ")):
            return items[selected][0]
        elif key in hotkeys:
            return hotkeys[key]


def run_form(win, title: str, fields: list[dict], validate=None) -> dict | None:
    curses.flushinp()
    values = {f["key"]: f["default"] for f in fields}
    cursor = 0
    error_text = ""

    while True:
        if not too_small(win, 15, 56):
            h, w = win.getmaxyx()
            win.erase()
            bw = min(70, w - 2)
            bh = min(len(fields) + 8, h - 2)
            top = max(0, (h - bh - 1) // 2)
            left = max(0, (w - bw) // 2)

            draw_box(win, top, left, bh, bw, pair(c_red), title)
            y = top + 2

            for idx, field in enumerate(fields):
                if y >= top + bh - 3:
                    break
                active = idx == cursor
                fkey = field["key"]
                val = values[fkey]
                prefix = "▓ " if active else "  "
                label_attr = pair(c_red, curses.A_BOLD) if active else pair(c_dim, curses.A_DIM)
                safe_add(win, y, left + 3, f"{prefix}{field['label']:<13}", label_attr)

                vx = left + 20
                if field["kind"] == "choice":
                    for opt_val, opt_label in field["options"]:
                        if opt_val == val:
                            st = pair(c_inv_red, curses.A_BOLD) if active else pair(c_inv_white)
                        else:
                            st = pair(c_dim, curses.A_DIM)
                        tag = f" {opt_label} "
                        safe_add(win, y, vx, tag, st)
                        vx += len(tag) + 1
                else:
                    shown = str(val)
                    if active:
                        safe_add(win, y, vx, shown + "█", pair(c_normal, curses.A_BOLD))
                    elif shown:
                        safe_add(win, y, vx, shown, pair(c_normal))
                    else:
                        safe_add(win, y, vx, str(field.get("placeholder", "")), pair(c_dim, curses.A_DIM))
                y += 1

            y += 1
            submit_attr = pair(c_inv_red, curses.A_BOLD) if cursor == len(fields) else pair(c_normal)
            submit_y = min(y, top + bh - 2)
            draw_centered(win, submit_y, left + 2, bw - 4, "  START  ", submit_attr)

            if error_text:
                error_y = min(submit_y + 1, top + bh - 2)
                draw_centered(win, error_y, left + 2, bw - 4, f" {error_text} ", pair(c_inv_red, curses.A_BOLD))

            draw_footer(win, [("UP/DOWN", "Field"), ("LEFT/RIGHT", "Option"), ("ENTER", "Next"), ("ESC", "Back")])
            win.noutrefresh()
            curses.doupdate()

        key = read_nav_key(win, -1)
        error_text = ""
        if key == curses.KEY_RESIZE:
            continue
        if key == 27:
            return None
        if key == curses.KEY_UP:
            cursor = (cursor - 1) % (len(fields) + 1)
        elif key in (curses.KEY_DOWN, 9):
            cursor = (cursor + 1) % (len(fields) + 1)
        elif cursor == len(fields):
            if key in (10, 13, curses.KEY_ENTER, ord(" ")):
                missing = [f["label"] for f in fields if f.get("required") and not str(values[f["key"]]).strip()]
                if missing:
                    error_text = f"{missing[0]} is required"
                else:
                    if validate is not None:
                        error_text = validate(values) or ""
                    if not error_text:
                        return values
        else:
            field = fields[cursor]
            fkey = field["key"]
            if field["kind"] == "choice":
                opts = [o[0] for o in field["options"]]
                pos = opts.index(values[fkey]) if values[fkey] in opts else 0
                if key in (curses.KEY_LEFT, ord("h"), ord("H"), ord("a"), ord("A")):
                    values[fkey] = opts[(pos - 1) % len(opts)]
                elif key in (curses.KEY_RIGHT, ord("l"), ord("L"), ord("d"), ord("D"), ord(" ")):
                    values[fkey] = opts[(pos + 1) % len(opts)]
                elif key in (10, 13, curses.KEY_ENTER):
                    cursor += 1
            else:
                if key in (10, 13, curses.KEY_ENTER):
                    cursor += 1
                elif key in (curses.KEY_BACKSPACE, 127, 8):
                    values[fkey] = str(values[fkey])[:-1]
                elif 32 <= key <= 126:
                    max_len = int(field.get("max_len", 32))
                    if len(str(values[fkey])) < max_len:
                        values[fkey] = str(values[fkey]) + chr(key)


def run_stats_screen(win, stats: dict):
    curses.flushinp()
    total = int(stats["total_games"])
    wins = int(stats["wins"])
    losses = int(stats["losses"])
    rate = f"{(wins / total) * 100:.1f}%" if total > 0 else "-"
    recent = stats["history"][-6:][::-1]

    while True:
        if not too_small(win, 16, 64):
            h, w = win.getmaxyx()
            win.erase()
            bw = min(72, w - 2)
            bh = min(18, h - 2)
            top = max(0, (h - bh - 1) // 2)
            left = max(0, (w - bw) // 2)
            draw_box(win, top, left, bh, bw, pair(c_red), "BLOOD LEDGER")

            y = top + 2
            safe_add(win, y, left + 4, f"Matches: {total}", pair(c_normal, curses.A_BOLD))
            safe_add(win, y, left + 22, f"Survived: {wins} ({rate})", pair(c_green, curses.A_BOLD))
            safe_add(win, y, left + 47, f"Fallen: {losses}", pair(c_red, curses.A_BOLD))
            y += 2
            draw_sep(win, y, left, bw, pair(c_red, curses.A_DIM))
            y += 1

            if recent:
                safe_add(win, y, left + 4, f"{'VERDICT':<10} {'ROOM':<18} {'OPPONENT':<18}", pair(c_dim, curses.A_DIM))
                y += 1
                for entry in recent:
                    if y >= top + bh - 1:
                        break
                    if not isinstance(entry, dict):
                        continue
                    res = str(entry.get("result", "-")).upper()
                    st = pair(c_green, curses.A_BOLD) if res == "WIN" else pair(c_red, curses.A_BOLD)
                    safe_add(win, y, left + 4, f"{res:<10}", st)
                    room_str = str(entry.get("room_name", "-"))[:17]
                    opp_str = str(entry.get("opponent_name", "-"))[:17]
                    safe_add(win, y, left + 15, f"{room_str:<18} {opp_str:<18}", pair(c_normal))
                    y += 1
            else:
                draw_centered(win, y + 1, left + 2, bw - 4, "No blood spilled yet.", pair(c_dim, curses.A_DIM))

            draw_footer(win, [("ANY KEY", "Return")])
            win.noutrefresh()
            curses.doupdate()

        key = read_nav_key(win, -1)
        if key == curses.KEY_RESIZE:
            continue
        if key in (ord("m"), ord("M")):
            toggle_mute()
            continue
        return


def draw_revolver(win, top: int, left: int, width: int, height: int, flash: str | None = None, spin_step: int = 0):
    phase = spin_step % len(cylinder_frames)
    c0, c1, c2, c3 = cylinder_frames[phase]

    if flash == "cock":
        hammer_top = "  /___/ (( "
        trigger_a = r"      / /#####\(  \ /      ))"
        trigger_b = r"     / /#######|\  /(     //"
    elif flash in ("bang", "click"):
        hammer_top = "    __/`(( "
        trigger_a = r"      / /#####\(   /       ))"
        trigger_b = r"     / /#######|\ /(      //"
    else:
        hammer_top = "  .__/`((  "
        trigger_a = r"      / /#####\(  \  /     ))"
        trigger_b = r"     / /#######|\  \(     //"

    if height < 17 or width < 62:
        art = [
            "        ,_______________________________/7_",
            f"     __/| {c0} |_____________________|",
            f"   .`(( | {c1} | (/))__________=.",
            f"     `~)| {c2} |  /-----------_/",
            f"       `| {c3} | /",
            "        / ______ ______/",
            "       / /####\\( \\ /  ))",
            "      / /######|\\___//",
            "     / /#######||",
            "     \\ \\######//",
            "      `--|_|--`",
        ]
        cyl_rows = {1, 2, 3, 4}
        cyl_s, cyl_e = 10, 22
        muzzle_row, muzzle_col = 1, 43
    else:
        art = [
            "            ,__________________________________________/7_",
            "           |-_______------. `\\                            |",
            f"       _,/ | {c0} |___\\___________________________|",
            f"{hammer_top}| {c1} | (/))_______________=.",
            f"     `~) \\ | {c2} |   /----------------_/",
            f"       `__y| {c3} |  /",
            "       / ________ _________/",
            trigger_a,
            trigger_b,
            "    / /########|.\\_______/`",
            "   / /###(\\)###||`------``",
            "  / /##########||",
            " ( (###########||",
            "  \\ \\####(/)###))",
            "   \\ \\########//",
            "    `---|_|---`",
        ]
        cyl_rows = {2, 3, 4, 5}
        cyl_s, cyl_e = 13, 25
        muzzle_row, muzzle_col = 1, 59

    art_w = max(len(r) for r in art)
    recoil = -2 if flash == "bang" else 0
    gx = left + max(0, (width - art_w) // 2) + recoil
    gy = top + max(0, (height - len(art)) // 2)

    body_attr = (
        pair(c_red, curses.A_BOLD) if flash == "bang"
        else pair(c_normal, curses.A_BOLD) if flash == "click"
        else pair(c_normal)
    )
    cyl_attr = (
        pair(c_red, curses.A_BOLD) if flash == "bang"
        else pair(c_gold, curses.A_BOLD) if flash == "cock"
        else pair(c_gold) if phase % 2 == 0
        else pair(c_red, curses.A_BOLD)
    )

    for idx, row_text in enumerate(art):
        y = gy + idx
        if idx in cyl_rows:
            safe_add(win, y, gx, row_text[:cyl_s], body_attr)
            safe_add(win, y, gx + cyl_s, row_text[cyl_s:cyl_e], cyl_attr)
            safe_add(win, y, gx + cyl_e, row_text[cyl_e:], body_attr)
        else:
            safe_add(win, y, gx, row_text, body_attr)

    if flash == "bang":
        fx = gx + muzzle_col
        safe_add(win, gy + muzzle_row - 1, fx, "  ░▒▓*", pair(c_gold, curses.A_BOLD))
        safe_add(win, gy + muzzle_row, fx, "══▓█▓▒░", pair(c_red, curses.A_BOLD))
        safe_add(win, gy + muzzle_row + 1, fx, "  ░▒▓*", pair(c_gold, curses.A_BOLD))


class Screen:
    def __init__(self, win):
        self.win = win
        self.spin_phase = 0

    def draw_notice(self, title: str, lines: list[str], color: int = c_red, hints=None, show_skull: bool = False):
        if too_small(self.win, 14, 46):
            return
        h, w = self.win.getmaxyx()
        self.win.erase()
        bw = min(72, w - 2)
        extra_h = len(skull) + 1 if (show_skull and h >= 22) else 0
        bh = min(len(lines) + 6 + extra_h, h - 2)
        top = max(0, (h - bh - 1) // 2)
        left = max(0, (w - bw) // 2)
        draw_box(self.win, top, left, bh, bw, pair(color), title)
        y = top + 2
        if show_skull and h >= 22:
            for ln in skull:
                draw_centered(self.win, y, left + 2, bw - 4, ln, pair(color, curses.A_BOLD))
                y += 1
            y += 1
        for text in lines:
            if y >= top + bh - 1:
                break
            draw_centered(self.win, y, left + 2, bw - 4, text, pair(c_normal))
            y += 1
        draw_footer(self.win, hints or [("ESC", "Leave")])
        self.win.noutrefresh()
        curses.doupdate()

    def draw_stage(
        self,
        room: str,
        round_num: int,
        rule_mode: str,
        my_name: str,
        opp_name: str,
        chambers: int,
        bullets: int,
        active_name: str | None,
        feed: list[str],
        whisper: str,
        hints: list[tuple[str, str]],
        flash: str | None = None,
        spin_step: int | None = None,
        modal: str | None = None,
        active_is_me: bool | None = None,
    ):
        if too_small(self.win, 20, 50):
            return
        h, w = self.win.getmaxyx()
        self.win.erase()

        usable_w = min(76, w - 4)
        pad_x = max(2, (w - usable_w) // 2)

        mode_label = rule_names.get(rule_mode, rule_mode)
        header = f"▓ {room}  │  round {max(1, round_num)}  │  {bullets}/{chambers} live"
        budget = max(0, usable_w - len(mode_label) - 2)
        safe_add(self.win, 1, pad_x, header[:budget] if len(header) > budget else header, pair(c_red, curses.A_BOLD))
        safe_add(self.win, 1, pad_x + usable_w - len(mode_label), mode_label, pair(c_dim, curses.A_DIM))

        if active_is_me is None:
            my_turn = active_name == my_name
            opp_turn = active_name == opp_name
        else:
            has_active = active_name is not None
            my_turn = has_active and active_is_me
            opp_turn = has_active and not active_is_me
        my_str = f"{'▸ ' if my_turn else '  '}{my_name[:16]}"
        opp_str = f"{opp_name[:16]}{' ◂' if opp_turn else '  '}"

        safe_add(self.win, 2, pad_x, my_str, pair(c_normal, curses.A_BOLD) if my_turn else pair(c_dim, curses.A_DIM))
        draw_centered(self.win, 2, pad_x, usable_w, "VS", pair(c_dim, curses.A_DIM))
        safe_add(self.win, 2, pad_x + usable_w - len(opp_str), opp_str, pair(c_normal, curses.A_BOLD) if opp_turn else pair(c_dim, curses.A_DIM))

        stage_top = 4
        stage_h = max(10, h - 9)

        if modal == "rules":
            mw = min(58, usable_w - 4)
            mx = pad_x + (usable_w - mw) // 2
            my = stage_top + max(0, (stage_h - 7) // 2)
            draw_inner_box(self.win, my, mx, 7, mw, pair(c_red), "RULES (R / ESC)")
            mini = [
                "SPACE/ENTER : pull the trigger",
                "S           : spin cylinder then pull (Open)",
                "T           : whisper taunt",
                "M           : mute / unmute audio",
                "ESC / Q     : leave",
            ]
            for i, ln in enumerate(mini):
                safe_add(self.win, my + 1 + i, mx + 2, ln[: mw - 4], pair(c_normal))
        elif modal == "taunt":
            mw = min(52, usable_w - 4)
            mx = pad_x + (usable_w - mw) // 2
            my = stage_top + max(0, (stage_h - 7) // 2)
            draw_inner_box(self.win, my, mx, 7, mw, pair(c_gold), "WHISPER (1-4 / ESC)")
            for i, (tk, phrase) in enumerate(taunts):
                safe_add(self.win, my + 1 + i, mx + 3, f'[{tk}] "{phrase}"'[: mw - 5], pair(c_normal))
        else:
            step = self.spin_phase if spin_step is None else spin_step
            draw_revolver(self.win, stage_top, pad_x, usable_w, stage_h, flash=flash, spin_step=step)

        log_y = h - 5
        recent = feed[-2:] if feed else ["Six chambers. Cold steel."]
        for idx, entry in enumerate(recent):
            st = pair(c_normal) if idx == len(recent) - 1 else pair(c_dim, curses.A_DIM)
            draw_centered(self.win, log_y + idx, pad_x, usable_w, f"▸ {entry}", st)
        if whisper:
            draw_centered(self.win, h - 3, pad_x, usable_w, whisper, pair(c_gold))

        draw_footer(self.win, hints)
        self.win.noutrefresh()
        curses.doupdate()

    def prompt_password(self, prompt_text: str = "Enter password :", error: str = "") -> str:
        curses.flushinp()
        buf = ""
        while True:
            if not too_small(self.win, 14, 46):
                h, w = self.win.getmaxyx()
                self.win.erase()
                bw = min(56, w - 4)
                bh = 10
                top = max(0, (h - bh - 1) // 2)
                left = max(0, (w - bw) // 2)
                draw_box(self.win, top, left, bh, bw, pair(c_red, curses.A_BOLD), "DEAD")
                draw_centered(self.win, top + 2, left + 2, bw - 4, prompt_text.strip(), pair(c_normal, curses.A_BOLD))

                masked = ("*" * len(buf)) + "█"
                field_w = min(32, bw - 8)
                fx = left + (bw - field_w) // 2
                safe_add(self.win, top + 4, fx, "[" + masked[: field_w - 2].ljust(field_w - 2) + "]", pair(c_gold, curses.A_BOLD))

                if error:
                    draw_centered(self.win, top + 6, left + 2, bw - 4, error, pair(c_red, curses.A_BOLD))

                draw_footer(self.win, [("ENTER", "Submit"), ("BACKSPACE", "Erase")])
                self.win.noutrefresh()
                curses.doupdate()

            key = read_nav_key(self.win, -1)
            if key == curses.KEY_RESIZE:
                continue
            if key in (10, 13, curses.KEY_ENTER):
                return buf
            if key in (curses.KEY_BACKSPACE, 127, 8):
                buf = buf[:-1]
            elif 32 <= key <= 126 and len(buf) < 64:
                buf += chr(key)

    def animate_coin_toss(self, starter_name: str):
        for sym in ("│", "╱", "─", "╲", "│", "╱", "─", "╲"):
            self.draw_notice("COIN TOSS", [f"  {sym}  ", "A silver coin turns under the lamp..."], color=c_gold, hints=[("WAIT", "Flipping")])
            time.sleep(0.07)
        self.draw_notice("FIRST TURN", [f"{starter_name} faces the barrel first."], color=c_red, hints=[("WAIT", "Loading")])
        time.sleep(0.8)
        curses.flushinp()

    def animate_spin(self, render_fn, actor_name: str | None):
        play_sfx("spin")
        delays = (0.025, 0.025, 0.03, 0.03, 0.035, 0.04, 0.05, 0.06, 0.075, 0.095, 0.12)
        note = f"{actor_name} spins the cylinder..." if actor_name else "Spinning the cylinder..."
        for wait in delays:
            self.spin_phase = (self.spin_phase + 1) % len(cylinder_frames)
            render_fn(whisper=note, spin_step=self.spin_phase)
            time.sleep(wait)
        render_fn(whisper="The cylinder snaps shut.", spin_step=self.spin_phase)
        time.sleep(0.22)
        curses.flushinp()

    def animate_pull(self, render_fn, actor_name: str, outcome: str):
        render_fn(whisper=f"{actor_name} presses cold steel to their temple...", flash="cock", spin_step=self.spin_phase)
        time.sleep(0.5)
        self.spin_phase = (self.spin_phase + 1) % len(cylinder_frames)
        if outcome == "click":
            play_sfx("click")
            render_fn(whisper="... click. Empty chamber.", flash="click", spin_step=self.spin_phase)
            time.sleep(0.6)
        else:
            play_sfx("bang")
            curses.beep()
            h, w = self.win.getmaxyx()
            for _ in range(2):
                self.win.erase()
                bw = min(68, w - 2)
                bh = min(12, h - 2)
                top = max(0, (h - bh) // 2)
                left = max(0, (w - bw) // 2)
                draw_box(self.win, top, left, bh, bw, pair(c_red, curses.A_BOLD))
                for i, ln in enumerate(bang):
                    draw_centered(self.win, top + 3 + i, left + 1, bw - 2, ln, pair(c_red, curses.A_BOLD))
                self.win.noutrefresh()
                curses.doupdate()
                time.sleep(0.12)
                self.win.erase()
                self.win.noutrefresh()
                curses.doupdate()
                time.sleep(0.07)
            render_fn(whisper=f"BANG! {actor_name} drew the live round.", flash="bang", spin_step=self.spin_phase)
            time.sleep(0.85)
        curses.flushinp()

    def prompt_rematch(self, title: str, color: int, reason: str, series_text: str, extra_lines: list[str], died: bool = False) -> bool:
        curses.flushinp()
        lines = [reason, "", f"Series: {series_text}", ""] + extra_lines + [line("FAREWELL")]
        while True:
            self.draw_notice(
                title,
                lines,
                color=color,
                hints=[("Y / ENTER", "Play Again"), ("N / ESC", "Walk Away")],
                show_skull=died,
            )
            key = read_nav_key(self.win, -1)
            if key == curses.KEY_RESIZE:
                continue
            if key in (ord("m"), ord("M")):
                toggle_mute()
                continue
            if key in (ord("y"), ord("Y"), 10, 13, curses.KEY_ENTER, ord(" ")):
                return True
            if key in (ord("n"), ord("N"), ord("q"), ord("Q"), 27):
                return False
