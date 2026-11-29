import curses
import json
import queue
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from game.art import cylinder_frames
from game.loss import handle_loss
from game.narrator import random_quote
from game.score import GameResult, ScoreManager
from game.sound import toggle_mute
from game.tui import Screen, c_gold, c_green, c_red, read_nav_key, taunts

server_script = Path(__file__).resolve().parent.parent / "server" / "main.py"
connect_timeout = 10
default_port = 5555


class ConnectionFailed(Exception):
    pass


class OnlineSession:
    def __init__(self, win, name: str, room: str, mode: str, rule_mode: str = "open", bullets: int = 1):
        self.win = win
        self.screen = Screen(win)
        self.name = name
        self.room = room
        self.mode = mode
        self.rule_mode = rule_mode
        self.chambers = 6
        self.bullets = bullets
        self.sock = None
        self.player_id = None
        self.opponent_name = "Opponent"
        self.series = {"1": 0, "2": 0}
        self.players = {}
        self.rounds_seen = 1
        self.active_name = None
        self.feed = []
        self._events = queue.Queue()
        self._reader = None

    def connect(self, host: str, port: int):
        try:
            self.sock = socket.create_connection((host, port), timeout=connect_timeout)
        except OSError as exc:
            raise ConnectionFailed(f"Could not reach {host}:{port} ({exc})") from exc
        self.sock.settimeout(None)

        req = "host" if self.mode == "online-host" else "join"
        hello = {"type": req, "room": self.room, "name": self.name}
        if req == "host":
            hello["rule_mode"] = self.rule_mode
            hello["bullets"] = self.bullets
        self._send(hello)

        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()

    def _send(self, msg: dict):
        if self.sock is None:
            return
        try:
            self.sock.sendall((json.dumps(msg) + "\n").encode("utf-8"))
        except OSError:
            pass

    def _read_loop(self):
        fh = self.sock.makefile("rb")
        while True:
            try:
                raw = fh.readline()
            except OSError:
                break
            if not raw:
                break
            try:
                msg = json.loads(raw.decode("utf-8").strip())
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
            self._events.put(msg)
        self._events.put({"type": "_disconnected"})

    def _poll_event(self):
        try:
            return self._events.get_nowait()
        except queue.Empty:
            return None

    def _sync(self, event: dict):
        snap = event.get("snapshot")
        if not isinstance(snap, dict):
            return
        self.rounds_seen = max(1, int(snap.get("round", self.rounds_seen)))
        if "rule_mode" in snap:
            self.rule_mode = str(snap["rule_mode"])
        if "series" in snap:
            self.series = snap["series"]
        if "players" in snap:
            self.players = snap["players"]
        if "active_name" in snap:
            self.active_name = snap["active_name"]
        cyl = snap.get("cylinder")
        if isinstance(cyl, dict):
            self.chambers = int(cyl.get("chambers", self.chambers))
            self.bullets = int(cyl.get("bullets", self.bullets))

    def _log(self, text: str):
        cleaned = text.strip()
        if cleaned:
            self.feed.append(cleaned)
            self.feed = self.feed[-20:]

    def _seats(self):
        my_key = str(self.player_id or 1)
        opp_key = "2" if my_key == "1" else "1"
        me = self.players.get(my_key, {"name": self.name})
        opp = self.players.get(opp_key, {"name": self.opponent_name})
        return me, opp

    def _render(self, whisper="", hints=None, flash=None, spin_step=None, modal=None):
        me, opp = self._seats()
        self.screen.draw_stage(
            room=self.room,
            round_num=self.rounds_seen,
            rule_mode=self.rule_mode,
            my_name=str(me.get("name", self.name)),
            opp_name=str(opp.get("name", self.opponent_name)),
            chambers=self.chambers,
            bullets=self.bullets,
            active_name=self.active_name,
            feed=self.feed,
            whisper=whisper,
            hints=hints or [("ESC", "Leave")],
            flash=flash,
            spin_step=spin_step,
            modal=modal,
        )

    def _wait_event(self, draw_fn, animate_idle: bool = False):
        draw_fn()
        last_tick = time.monotonic()
        while True:
            ev = self._poll_event()
            if ev is not None:
                return ev
            key = read_nav_key(self.win, 60)
            if key == curses.KEY_RESIZE:
                draw_fn()
            elif key in (ord("m"), ord("M")):
                toggle_mute()
                draw_fn()
            elif key in (27, ord("q"), ord("Q")):
                return None
            elif animate_idle and (time.monotonic() - last_tick) >= 0.18:
                last_tick = time.monotonic()
                self.screen.spin_phase = (self.screen.spin_phase + 1) % len(cylinder_frames)
                draw_fn()

    def _wait_any_key(self, draw_fn):
        while True:
            draw_fn()
            key = read_nav_key(self.win, -1)
            if key == curses.KEY_RESIZE:
                continue
            if key in (ord("m"), ord("M")):
                toggle_mute()
                continue
            return

    def run(self):
        waiting_title = "CONNECTING"
        waiting_lines = [f"Opening door to room '{self.room}'..."]
        in_game = False
        idle_whisper = ""

        def redraw_idle():
            if in_game:
                self._render(whisper=idle_whisper, hints=[("WAIT", f"{self.opponent_name}'s turn"), ("ESC", "Leave")])
            else:
                self.screen.draw_notice(waiting_title, waiting_lines, color=c_red, hints=[("ESC", "Cancel")])

        while True:
            event = self._wait_event(redraw_idle, animate_idle=in_game)
            if event is None:
                return
            self._sync(event)
            etype = event.get("type")

            if etype == "welcome":
                self.player_id = event.get("player_id")
                self.rule_mode = str(event.get("rule_mode", self.rule_mode))
                self.chambers = int(event.get("chambers", self.chambers))
                self.bullets = int(event.get("bullets", self.bullets))
            elif etype == "room_error":
                msg = str(event.get("message", "Could not join room."))
                self._wait_any_key(lambda: self.screen.draw_notice("ROOM CLOSED", [msg], hints=[("ANY KEY", "Return")]))
                return
            elif etype == "waiting_for_opponent":
                in_game = False
                waiting_title = "WAITING FOR CHALLENGER"
                waiting_lines = [
                    f"Room '{self.room}' is open ({self.bullets} live in {self.chambers}).",
                    "Waiting for the other player...",
                    "",
                    random_quote(),
                ]
            elif etype == "opponent_joined":
                self.opponent_name = str(event.get("name") or "Opponent")
                self._log(f"{self.opponent_name} entered the room.")
                self.screen.draw_notice("MATCH FOUND", [f"{self.opponent_name} has joined."], hints=[("WAIT", "Starting")])
                time.sleep(0.85)
                in_game = True
            elif etype == "rematch_start":
                self.feed = ["Both players stayed. Reloading the cylinder..."]
                in_game = True
            elif etype == "table_closed":
                self._wait_any_key(lambda: self.screen.draw_notice("ROOM CLOSED", ["Your opponent left the room."], hints=[("ANY KEY", "Return")]))
                return
            elif etype == "coin_flip":
                starter = str(event.get("starter_name", "Player"))
                self._log(f"{starter} faces the barrel first.")
                self.screen.animate_coin_toss(starter)
                in_game = True
            elif etype == "taunt":
                sender = str(event.get("sender", ""))
                text = str(event.get("text", ""))
                self._log(f'{sender}: "{text}"')
                idle_whisper = f'{sender} whispers: "{text}"'
            elif etype == "cylinder_spin":
                actor = event.get("actor_name")
                self.screen.animate_spin(self._render, actor_name=actor)
                self._log(f"{actor} spun the cylinder." if actor else "Cylinder loaded and spun.")
            elif etype == "turn":
                in_game = True
                narration = str(event.get("narration", ""))
                if event.get("player_id") == self.player_id:
                    action = self._prompt_turn(can_spin=bool(event.get("can_spin", False)), whisper=narration)
                    if action is None:
                        return
                    self._send({"type": "action", "action": action})
                    idle_whisper = ""
                else:
                    idle_whisper = f"{self.opponent_name} lifts the revolver..."
            elif etype == "result":
                actor = str(event.get("name", "?"))
                survived = bool(event.get("survived"))
                narration = str(event.get("narration", ""))
                self.screen.animate_pull(self._render, actor, "click" if survived else "bang")
                self._log(f"{actor} - click." if survived else f"{actor} - BANG.")
                idle_whisper = narration
                self._render(whisper=narration)
                time.sleep(0.45)
            elif etype == "opponent_left":
                self._wait_any_key(lambda: self.screen.draw_notice("OPPONENT LEFT", ["Your opponent walked away."], hints=[("ANY KEY", "Return")]))
                return
            elif etype == "game_over":
                if not self._finish_match(event):
                    return
                in_game = False
                waiting_title = "REMATCH"
                waiting_lines = [f"Waiting for {self.opponent_name} to decide..."]
            elif etype == "_disconnected":
                self._wait_any_key(lambda: self.screen.draw_notice("CONNECTION LOST", ["The line went dead."], hints=[("ANY KEY", "Return")]))
                return

    def _prompt_turn(self, can_spin: bool, whisper: str) -> str | None:
        hints = [("SPACE/ENTER", "Pull")]
        if can_spin:
            hints.append(("S", "Spin"))
        hints.extend([("T", "Whisper"), ("R", "Rules")])

        modal = None
        last_tick = time.monotonic()
        while True:
            self._render(whisper=whisper, hints=hints, modal=modal)
            key = read_nav_key(self.win, 60)
            if key == -1:
                ev = self._poll_event()
                if ev is not None:
                    if ev.get("type") in ("opponent_left", "_disconnected"):
                        self._events.put(ev)
                        return None
                    if ev.get("type") == "taunt":
                        self._log(f'{ev.get("sender", "")}: "{ev.get("text", "")}"')
                if modal is None and (time.monotonic() - last_tick) >= 0.18:
                    last_tick = time.monotonic()
                    self.screen.spin_phase = (self.screen.spin_phase + 1) % len(cylinder_frames)
                continue
            if key == curses.KEY_RESIZE:
                continue
            if modal == "rules":
                if key in (ord("r"), ord("R"), 27, ord(" "), 10, 13):
                    modal = None
                continue
            if modal == "taunt":
                if key in (27, ord("t"), ord("T")):
                    modal = None
                    continue
                for tk, phrase in taunts:
                    if key == ord(tk):
                        self._send({"type": "taunt", "text": phrase})
                        modal = None
                        break
                continue
            if key in (ord("m"), ord("M")):
                toggle_mute()
                continue
            if key in (ord("r"), ord("R")):
                modal = "rules"
            elif key in (ord("t"), ord("T")):
                modal = "taunt"
            elif key in (10, 13, curses.KEY_ENTER, ord(" "), ord("p"), ord("P")):
                return "pull"
            elif can_spin and key in (ord("s"), ord("S")):
                return "spin_pull"
            elif key in (27, ord("q"), ord("Q")):
                return None

    def _finish_match(self, event: dict) -> bool:
        self.series = event.get("series", self.series)
        winner_id = event.get("winner_id")
        reason = str(event.get("reason", ""))
        my_key = str(self.player_id)
        opp_key = "2" if self.player_id == 1 else "1"
        my_wins = int(self.series.get(my_key, 0))
        opp_wins = int(self.series.get(opp_key, 0))
        chambers = int(event.get("chambers", self.chambers))
        rounds_survived = int(event.get("rounds", self.rounds_seen))
        won = winner_id == self.player_id

        result = GameResult(
            won=won,
            rounds_survived=rounds_survived,
            score=0,
            mode=self.mode,
            player_name=self.name,
            room_name=self.room,
            chambers=chambers,
            opponent_name=self.opponent_name,
            used_last_chance=False,
        )
        ScoreManager().record(result)

        if not won:
            handle_loss(self.win, result)

        if winner_id is None:
            title, col = "MUTUAL ELIMINATION", c_gold
        elif won:
            title, col = "YOU WALKED AWAY", c_green
        else:
            title, col = "DEAD", c_red

        wants_rematch = self.screen.prompt_rematch(
            title=title,
            color=col,
            reason=reason,
            series_text=f"{self.name} {my_wins} - {opp_wins} {self.opponent_name}",
            extra_lines=[],
            died=not won,
        )
        self._send({"type": "rematch", "accept": wants_rematch})
        return wants_rematch

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass


def wait_for_server(host: str, port: int, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return True
        except OSError:
            time.sleep(0.1)
    return False


def host_game(win, name: str, room: str, server_address=None, port: int = default_port, rule_mode: str = "open", bullets: int = 1):
    screen = Screen(win)
    local_proc = None
    if server_address is None:
        screen.draw_notice("STARTING ROOM", [f"Opening local server on port {port}..."], hints=[("WAIT", "Starting")])
        local_proc = subprocess.Popen(
            [sys.executable, str(server_script), "--host", "0.0.0.0", "--port", str(port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        connect_addr = "127.0.0.1"
        if not wait_for_server(connect_addr, port):
            if local_proc.poll() is None:
                local_proc.terminate()
            screen.draw_notice("SERVER ERROR", ["Local server failed to start."], hints=[("ANY KEY", "Return")])
            read_nav_key(win, -1)
            return
    else:
        connect_addr = server_address

    session = OnlineSession(win, name, room, mode="online-host", rule_mode=rule_mode, bullets=bullets)
    try:
        session.connect(connect_addr, port)
        session.run()
    except ConnectionFailed as exc:
        screen.draw_notice("CONNECTION FAILED", [str(exc)], hints=[("ANY KEY", "Return")])
        read_nav_key(win, -1)
    finally:
        session.close()
        if local_proc is not None and local_proc.poll() is None:
            local_proc.terminate()
            try:
                local_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                local_proc.kill()


def join_game(win, name: str, room: str, server_address: str, port: int = default_port):
    screen = Screen(win)
    session = OnlineSession(win, name, room, mode="online-join")
    try:
        session.connect(server_address, port)
        session.run()
    except ConnectionFailed as exc:
        screen.draw_notice("CONNECTION FAILED", [str(exc)], hints=[("ANY KEY", "Return")])
        read_nav_key(win, -1)
    finally:
        session.close()
