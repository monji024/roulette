import curses
import json
import queue
import shutil
import socket
import subprocess
import sys
import tempfile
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
line_limit = 8192


class ConnectionFailed(Exception):
    pass


def as_int(value, fallback: int = 0) -> int:
    if isinstance(value, bool):
        return fallback
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return fallback
    return fallback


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
        self._file = None
        self.player_id = None
        self.opponent_name = "Opponent"
        self.series = {"1": 0, "2": 0}
        self.players = {}
        self.rounds_seen = 1
        self.active_name = None
        self.active_id = None
        self.feed = []
        self._events = queue.Queue()
        self._reader = None

    def connect(self, host: str, port: int):
        request = "host" if self.mode == "online-host" else "join"
        hello = {"type": request, "room": self.room, "name": self.name}
        if request == "host":
            hello["rule_mode"] = self.rule_mode
            hello["bullets"] = self.bullets

        try:
            sock = socket.create_connection((host, port), timeout=connect_timeout)
        except OSError as exc:
            raise ConnectionFailed(f"Could not reach {host}:{port} ({exc})") from exc
        self.sock = sock

        try:
            sock.settimeout(connect_timeout)
            sock.sendall((json.dumps(hello) + "\n").encode("utf-8"))
            fh = sock.makefile("rb")
            self._file = fh
            raw = fh.readline(line_limit + 1)
            if not raw:
                raise ConnectionFailed("The server closed the connection.")
            if len(raw) > line_limit and not raw.endswith(b"\n"):
                raise ConnectionFailed("Bad reply from the server.")
            try:
                first = json.loads(raw.decode("utf-8").strip())
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                raise ConnectionFailed("Bad reply from the server.") from exc
            if not isinstance(first, dict):
                raise ConnectionFailed("Bad reply from the server.")
            sock.settimeout(None)
            self._events.put(first)
            self._reader = threading.Thread(target=self._read_loop, args=(fh,), daemon=True)
            self._reader.start()
        except ConnectionFailed:
            self.close()
            raise
        except socket.timeout as exc:
            self.close()
            raise ConnectionFailed("The server did not answer in time.") from exc
        except OSError as exc:
            self.close()
            raise ConnectionFailed(f"Connection failed: {exc}") from exc

    def _send(self, msg: dict) -> bool:
        sock = self.sock
        if sock is None:
            return False
        try:
            sock.sendall((json.dumps(msg) + "\n").encode("utf-8"))
            return True
        except OSError:
            return False

    def _read_loop(self, fh):
        try:
            while True:
                try:
                    raw = fh.readline(line_limit + 1)
                except (OSError, ValueError):
                    break
                if not raw:
                    break
                if len(raw) > line_limit and not raw.endswith(b"\n"):
                    break
                try:
                    msg = json.loads(raw.decode("utf-8").strip())
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
                if isinstance(msg, dict):
                    self._events.put(msg)
        finally:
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
        self.rounds_seen = max(1, as_int(snap.get("round"), self.rounds_seen))
        if "rule_mode" in snap:
            self.rule_mode = str(snap.get("rule_mode") or self.rule_mode)
        series = snap.get("series")
        if isinstance(series, dict):
            self.series = {
                key: max(0, as_int(series.get(key), 0))
                for key in ("1", "2")
                if key in series
            }
            for key in ("1", "2"):
                self.series.setdefault(key, 0)
        players = snap.get("players")
        if isinstance(players, dict):
            cleaned = {}
            for key in ("1", "2"):
                entry = players.get(key)
                if isinstance(entry, dict):
                    cleaned[key] = {
                        "name": str(entry.get("name") or "Player"),
                        "alive": bool(entry.get("alive", True)),
                    }
            if cleaned:
                self.players = cleaned
        if "active_name" in snap:
            name = snap.get("active_name")
            self.active_name = str(name) if isinstance(name, str) else None
        if "active_id" in snap:
            raw_id = snap.get("active_id")
            parsed = as_int(raw_id, 0)
            self.active_id = parsed if parsed in (1, 2) and not isinstance(raw_id, bool) else None
        elif "active_name" in snap:
            if self.active_name is None:
                self.active_id = None
            else:
                matches = [key for key, data in self.players.items() if data.get("name") == self.active_name]
                self.active_id = int(matches[0]) if len(matches) == 1 else None
        cylinder = snap.get("cylinder")
        if isinstance(cylinder, dict):
            self.chambers = max(2, as_int(cylinder.get("chambers"), self.chambers))
            self.bullets = max(0, min(self.chambers, as_int(cylinder.get("bullets"), self.bullets)))
        if self.players and self.player_id in (1, 2):
            opp_key = "2" if self.player_id == 1 else "1"
            opp = self.players.get(opp_key)
            if isinstance(opp, dict) and opp.get("name"):
                self.opponent_name = str(opp["name"])

    def _log(self, text: str):
        cleaned = "".join(ch if ch.isprintable() else " " for ch in str(text)).strip()
        if cleaned:
            self.feed.append(cleaned[:140])
            self.feed = self.feed[-20:]

    def _seats(self):
        my_key = str(self.player_id or 1)
        opp_key = "2" if my_key == "1" else "1"
        me = self.players.get(my_key, {"name": self.name})
        opp = self.players.get(opp_key, {"name": self.opponent_name})
        return me, opp

    def _render(self, whisper="", hints=None, flash=None, spin_step=None, modal=None):
        me, opp = self._seats()
        my_name = str(me.get("name", self.name))
        opp_name = str(opp.get("name", self.opponent_name))
        if self.active_id is not None:
            active_is_me = self.active_id == self.player_id
        elif self.active_name:
            active_is_me = self.active_name == my_name and my_name != opp_name
        else:
            active_is_me = None
        self.screen.draw_stage(
            room=self.room,
            round_num=self.rounds_seen,
            rule_mode=self.rule_mode,
            my_name=my_name,
            opp_name=opp_name,
            chambers=self.chambers,
            bullets=self.bullets,
            active_name=self.active_name,
            active_is_me=active_is_me,
            feed=self.feed,
            whisper=whisper,
            hints=hints or [("ESC", "Leave")],
            flash=flash,
            spin_step=spin_step,
            modal=modal,
        )

    def _wait_event(self, draw_fn, animate_idle: bool = False):
        event = self._poll_event()
        if event is not None:
            return event
        draw_fn()
        last_tick = time.monotonic()
        while True:
            event = self._poll_event()
            if event is not None:
                return event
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

    def _show_end(self, title: str, text: str):
        self._wait_any_key(
            lambda: self.screen.draw_notice(title, [text], hints=[("ANY KEY", "Return")])
        )

    def run(self):
        waiting_title = "CONNECTING"
        waiting_lines = [f"Opening door to room '{self.room}'..."]
        in_game = False
        idle_whisper = ""

        def redraw_idle():
            if in_game:
                self._render(
                    whisper=idle_whisper,
                    hints=[("WAIT", f"{self.opponent_name}'s turn"), ("ESC", "Leave")],
                )
            else:
                self.screen.draw_notice(
                    waiting_title, waiting_lines, color=c_red, hints=[("ESC", "Cancel")]
                )

        while True:
            event = self._wait_event(redraw_idle, animate_idle=in_game)
            if event is None:
                return
            self._sync(event)
            etype = event.get("type")

            if etype == "welcome":
                pid = as_int(event.get("player_id"), 0)
                if pid in (1, 2):
                    self.player_id = pid
                self.rule_mode = str(event.get("rule_mode") or self.rule_mode)
                self.chambers = max(2, as_int(event.get("chambers"), self.chambers))
                self.bullets = max(0, min(self.chambers, as_int(event.get("bullets"), self.bullets)))
            elif etype == "room_error":
                message = str(event.get("message") or "Could not join room.")
                self._show_end("ROOM CLOSED", message)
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
                self.screen.draw_notice(
                    "MATCH FOUND",
                    [f"{self.opponent_name} has joined."],
                    hints=[("WAIT", "Starting")],
                )
                time.sleep(0.85)
                in_game = True
            elif etype == "rematch_start":
                self.feed = ["Both players stayed. Reloading the cylinder..."]
                idle_whisper = ""
                in_game = True
            elif etype == "table_closed":
                self._show_end("ROOM CLOSED", "Your opponent left the room.")
                return
            elif etype == "coin_flip":
                starter = str(event.get("starter_name") or "Player")
                self._log(f"{starter} faces the barrel first.")
                self.screen.animate_coin_toss(starter)
                in_game = True
            elif etype == "taunt":
                sender = str(event.get("sender") or "")
                text = str(event.get("text") or "")
                self._log(f'{sender}: "{text}"')
                idle_whisper = f'{sender} whispers: "{text}"'
            elif etype == "cylinder_spin":
                actor = event.get("actor_name")
                actor_name = str(actor) if actor else None
                self.screen.animate_spin(self._render, actor_name=actor_name)
                if actor_name:
                    self._log(f"{actor_name} spun the cylinder.")
                else:
                    self._log("Cylinder loaded and spun.")
                in_game = True
            elif etype == "turn":
                in_game = True
                narration = str(event.get("narration") or "")
                if as_int(event.get("player_id"), 0) == self.player_id:
                    action = self._prompt_turn(
                        can_spin=bool(event.get("can_spin")), whisper=narration
                    )
                    if action is None:
                        return
                    self._send({"type": "action", "action": action})
                    idle_whisper = ""
                else:
                    idle_whisper = f"{self.opponent_name} lifts the revolver..."
            elif etype == "result":
                actor = str(event.get("name") or "?")
                survived = bool(event.get("survived"))
                narration = str(event.get("narration") or "")
                self.screen.animate_pull(self._render, actor, "click" if survived else "bang")
                self._log(f"{actor} - click." if survived else f"{actor} - BANG.")
                idle_whisper = narration
                self._render(whisper=narration)
                time.sleep(0.45)
            elif etype == "opponent_left":
                self._show_end("OPPONENT LEFT", "Your opponent walked away.")
                return
            elif etype == "game_over":
                if not self._finish_match(event):
                    return
                in_game = False
                idle_whisper = ""
                waiting_title = "REMATCH"
                waiting_lines = [f"Waiting for {self.opponent_name} to decide..."]
            elif etype == "_disconnected":
                self._show_end("CONNECTION LOST", "The line went dead.")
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
                event = self._poll_event()
                if event is not None:
                    etype = event.get("type")
                    if etype == "opponent_left":
                        self._show_end("OPPONENT LEFT", "Your opponent walked away.")
                        return None
                    if etype == "table_closed":
                        self._show_end("ROOM CLOSED", "Your opponent left the room.")
                        return None
                    if etype == "_disconnected":
                        self._show_end("CONNECTION LOST", "The line went dead.")
                        return None
                    if etype == "taunt":
                        self._log(f'{event.get("sender", "")}: "{event.get("text", "")}"')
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
        series = event.get("series")
        if isinstance(series, dict):
            for key in ("1", "2"):
                self.series[key] = max(0, as_int(series.get(key), self.series.get(key, 0)))
        raw_winner = event.get("winner_id")
        winner_id = as_int(raw_winner, 0) if raw_winner is not None else None
        has_winner = winner_id in (1, 2)
        reason = str(event.get("reason") or "")
        my_id = self.player_id if self.player_id in (1, 2) else 1
        my_key = str(my_id)
        opp_key = "2" if my_id == 1 else "1"
        my_wins = as_int(self.series.get(my_key), 0)
        opp_wins = as_int(self.series.get(opp_key), 0)
        chambers = max(2, as_int(event.get("chambers"), self.chambers))
        rounds_survived = max(1, as_int(event.get("rounds"), self.rounds_seen))
        won = has_winner and winner_id == my_id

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

        if not has_winner:
            title, color = "MUTUAL ELIMINATION", c_gold
        elif won:
            title, color = "YOU WALKED AWAY", c_green
        else:
            title, color = "DEAD", c_red

        wants_rematch = self.screen.prompt_rematch(
            title=title,
            color=color,
            reason=reason,
            series_text=f"{self.name} {my_wins} - {opp_wins} {self.opponent_name}",
            extra_lines=[],
            died=not won,
        )
        self._send({"type": "rematch", "accept": wants_rematch})
        return wants_rematch

    def close(self):
        sock, fh = self.sock, self._file
        self.sock = None
        self._file = None
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if fh is not None:
            try:
                fh.close()
            except (OSError, ValueError):
                pass
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
        reader = self._reader
        self._reader = None
        if reader is not None and reader is not threading.current_thread():
            reader.join(timeout=0.5)


def wait_for_server(host: str, port: int, timeout: float = 5.0, proc=None, ready_path=None) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is not None:
            return False
        if ready_path is not None and not Path(ready_path).exists():
            time.sleep(0.05)
            continue
        try:
            with socket.create_connection((host, port), timeout=0.3):
                if proc is None or proc.poll() is None:
                    return True
        except OSError:
            pass
        time.sleep(0.05)
    return False


def host_game(win, name: str, room: str, server_address=None, port: int = default_port, rule_mode: str = "open", bullets: int = 1):
    screen = Screen(win)
    local_proc = None
    ready_dir = None
    try:
        if server_address is None:
            screen.draw_notice(
                "STARTING ROOM",
                [f"Opening local server on port {port}..."],
                hints=[("WAIT", "Starting")],
            )
            ready_dir = tempfile.mkdtemp(prefix="roulette_ready_")
            ready_path = Path(ready_dir) / "ready"
            try:
                local_proc = subprocess.Popen(
                    [sys.executable, str(server_script), "--host", "0.0.0.0", "--port", str(port), "--ready-file", str(ready_path)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except OSError:
                local_proc = None
            connect_addr = "127.0.0.1"
            if local_proc is None or not wait_for_server(connect_addr, port, proc=local_proc, ready_path=ready_path):
                if local_proc is not None and local_proc.poll() is None:
                    local_proc.terminate()
                    try:
                        local_proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        local_proc.kill()
                        try:
                            local_proc.wait(timeout=1)
                        except subprocess.TimeoutExpired:
                            pass
                screen.draw_notice(
                    "SERVER ERROR",
                    ["Local server failed to start."],
                    hints=[("ANY KEY", "Return")],
                )
                read_nav_key(win, -1)
                return
        else:
            connect_addr = server_address

        session = OnlineSession(win, name, room, mode="online-host", rule_mode=rule_mode, bullets=bullets)
        try:
            session.connect(connect_addr, port)
            session.run()
        except ConnectionFailed as exc:
            screen.draw_notice(
                "CONNECTION FAILED",
                [str(exc)],
                hints=[("ANY KEY", "Return")],
            )
            read_nav_key(win, -1)
        finally:
            session.close()
    finally:
        if local_proc is not None and local_proc.poll() is None:
            local_proc.terminate()
            try:
                local_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                local_proc.kill()
                try:
                    local_proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
        if ready_dir is not None:
            shutil.rmtree(ready_dir, ignore_errors=True)


def join_game(win, name: str, room: str, server_address: str, port: int = default_port):
    screen = Screen(win)
    session = OnlineSession(win, name, room, mode="online-join")
    try:
        session.connect(server_address, port)
        session.run()
    except ConnectionFailed as exc:
        screen.draw_notice(
            "CONNECTION FAILED",
            [str(exc)],
            hints=[("ANY KEY", "Return")],
        )
        read_nav_key(win, -1)
    finally:
        session.close()
