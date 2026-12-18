#!/usr/bin/env python3
import argparse
import json
import secrets
import select
import socket
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from game.narrator import line
from game.revolver import Revolver

default_chambers = 6
room_join_timeout = 300
handshake_timeout = 10
line_limit = 8192
valid_modes = {"open", "classic", "spin"}


def clean_text(raw, limit: int, fallback: str = "") -> str:
    if raw is None:
        return fallback
    text = "".join(ch if ch.isprintable() else " " for ch in str(raw)).strip()
    if not text:
        return fallback
    return text[:limit]


def clamp_int(raw, fallback: int, low: int, high: int) -> int:
    if isinstance(raw, bool):
        return fallback
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return fallback
    return max(low, min(high, value))


def read_message(fh) -> dict | None:
    try:
        raw = fh.readline(line_limit + 1)
    except (OSError, ValueError):
        return None
    if not raw:
        return None
    if len(raw) > line_limit and not raw.endswith(b"\n"):
        return None
    try:
        msg = json.loads(raw.decode("utf-8").strip())
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return msg if isinstance(msg, dict) else None


@dataclass
class Player:
    player_id: int
    name: str = "Player"
    conn: socket.socket | None = None
    file: object = field(default=None, repr=False)
    wins: int = 0
    alive: bool = True
    send_lock: threading.Lock = field(default_factory=threading.Lock)
    left: bool = False

    def send(self, msg: dict) -> bool:
        conn = self.conn
        if conn is None:
            return False
        data = (json.dumps(msg) + "\n").encode("utf-8")
        try:
            with self.send_lock:
                conn.sendall(data)
            return True
        except OSError:
            return False

    def recv_line(self) -> dict | None:
        if self.file is None:
            return None
        return read_message(self.file)

    def close(self) -> None:
        fh, conn = self.file, self.conn
        self.file = None
        self.conn = None
        if conn is not None:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        if fh is not None:
            try:
                fh.close()
            except (OSError, ValueError):
                pass
        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass


@dataclass
class Room:
    name: str
    host: Player
    rule_mode: str = "open"
    chambers: int = default_chambers
    bullets: int = 1
    guest: Player | None = None
    ready_event: threading.Event = field(default_factory=threading.Event)
    revolver: Revolver = field(init=False)
    round_number: int = 0

    def __post_init__(self):
        self.revolver = Revolver(chamber_count=self.chambers, bullet_count=self.bullets)


class RoomRegistry:
    def __init__(self):
        self._rooms: dict[str, Room] = {}
        self._lock = threading.Lock()

    def create(self, name: str, host: Player, rule_mode: str, chambers: int, bullets: int) -> Room | None:
        with self._lock:
            if name in self._rooms:
                return None
            room = Room(name=name, host=host, rule_mode=rule_mode, chambers=chambers, bullets=bullets)
            self._rooms[name] = room
            return room

    def attach_guest(self, name: str, guest: Player) -> Room | None:
        with self._lock:
            room = self._rooms.get(name)
            if room is None or room.guest is not None:
                return None
            room.guest = guest
            return room

    def remove(self, name: str, room: Room | None = None) -> bool:
        with self._lock:
            existing = self._rooms.get(name)
            if existing is None or (room is not None and existing is not room):
                return False
            del self._rooms[name]
            return True

    def remove_waiting(self, name: str, room: Room) -> bool:
        with self._lock:
            existing = self._rooms.get(name)
            if existing is room and room.guest is None and not room.ready_event.is_set():
                del self._rooms[name]
                return True
            return False


registry = RoomRegistry()


def broadcast(room: Room, msg: dict) -> None:
    room.host.send(msg)
    if room.guest is not None:
        room.guest.send(msg)


def series_map(room: Room) -> dict[str, int]:
    res = {"1": room.host.wins}
    if room.guest is not None:
        res["2"] = room.guest.wins
    return res


def player_info(player: Player) -> dict:
    return {"player_id": player.player_id, "name": player.name, "alive": player.alive}


def room_snapshot(room: Room, active_name: str | None = None, active_id: int | None = None) -> dict:
    players = {"1": player_info(room.host)}
    if room.guest is not None:
        players["2"] = player_info(room.guest)
    return {
        "round": room.round_number,
        "rule_mode": room.rule_mode,
        "series": series_map(room),
        "players": players,
        "active_name": active_name,
        "active_id": active_id,
        "cylinder": room.revolver.state(),
    }


def handle_turn(room: Room, player: Player) -> bool:
    if room.rule_mode == "spin":
        room.revolver.spin()
        broadcast(room, {
            "type": "cylinder_spin",
            "actor_name": player.name,
            "narration": line("SPIN"),
            "snapshot": room_snapshot(room, player.name, player.player_id),
        })

    can_spin = room.rule_mode == "open"
    broadcast(room, {
        "type": "turn",
        "player_id": player.player_id,
        "name": player.name,
        "can_spin": can_spin,
        "narration": line("PRE_TRIGGER"),
        "snapshot": room_snapshot(room, player.name, player.player_id),
    })

    chosen = "pull"
    while True:
        msg = player.recv_line()
        if msg is None:
            player.alive = False
            player.left = True
            broadcast(room, {"type": "opponent_left", "player_id": player.player_id})
            return False
        if msg.get("type") == "taunt":
            text = clean_text(msg.get("text"), 60)
            if text:
                broadcast(room, {
                    "type": "taunt",
                    "sender": player.name,
                    "text": text,
                    "snapshot": room_snapshot(room, player.name, player.player_id),
                })
            continue
        chosen = str(msg.get("action") or "pull").strip().lower()
        break

    if chosen == "spin_pull" and can_spin:
        room.revolver.spin()
        broadcast(room, {
            "type": "cylinder_spin",
            "actor_name": player.name,
            "narration": line("RESPIN"),
            "snapshot": room_snapshot(room, player.name, player.player_id),
        })

    is_hit = room.revolver.pull_trigger()
    survived = not is_hit
    if survived:
        narration = line("SURVIVE")
    else:
        player.alive = False
        narration = line("DEATH")

    broadcast(room, {
        "type": "result",
        "player_id": player.player_id,
        "name": player.name,
        "survived": survived,
        "narration": narration,
        "snapshot": room_snapshot(room, player.name, player.player_id),
    })

    if not player.alive:
        return False

    if not room.revolver.is_ready():
        room.revolver.load(room.bullets)
        broadcast(room, {
            "type": "cylinder_spin",
            "actor_name": None,
            "narration": line("SPIN"),
            "snapshot": room_snapshot(room),
        })

    return player.alive


def resolve_game_over(room: Room) -> None:
    host, guest = room.host, room.guest
    if guest is None:
        return
    if not host.alive and guest.alive:
        guest.wins += 1
        winner_id, reason = 2, f"{host.name} drew the live chamber"
    elif not guest.alive and host.alive:
        host.wins += 1
        winner_id, reason = 1, f"{guest.name} drew the live chamber"
    else:
        winner_id, reason = None, "mutual elimination"

    broadcast(room, {
        "type": "game_over",
        "winner_id": winner_id,
        "reason": reason,
        "series": series_map(room),
        "chambers": room.chambers,
        "rounds": room.round_number,
    })


def await_rematch(room: Room) -> bool:
    votes: dict[int, bool] = {}
    lock = threading.Lock()
    done = threading.Event()

    def read_vote(player: Player):
        msg = player.recv_line()
        accept = bool(msg and msg.get("type") == "rematch" and msg.get("accept"))
        with lock:
            votes[player.player_id] = accept
            complete = len(votes) == 2 or not accept
        if complete:
            done.set()

    threads = [
        threading.Thread(target=read_vote, args=(room.host,), daemon=True),
        threading.Thread(target=read_vote, args=(room.guest,), daemon=True),
    ]
    for thread in threads:
        thread.start()
    done.wait(timeout=60)
    with lock:
        return votes.get(1, False) and votes.get(2, False)


def reset_match(room: Room) -> None:
    room.round_number = 0
    room.host.alive = True
    room.host.left = False
    if room.guest is not None:
        room.guest.alive = True
        room.guest.left = False


def run_match(room: Room) -> None:
    try:
        while True:
            reset_match(room)
            turn_order = [room.host, room.guest]
            if secrets.randbelow(2) == 1:
                turn_order.reverse()
            starter = turn_order[0]

            broadcast(room, {
                "type": "coin_flip",
                "starter_id": starter.player_id,
                "starter_name": starter.name,
                "snapshot": room_snapshot(room, starter.name, starter.player_id),
            })

            room.revolver.load(room.bullets)
            broadcast(room, {
                "type": "cylinder_spin",
                "actor_name": None,
                "narration": line("SPIN"),
                "snapshot": room_snapshot(room, starter.name, starter.player_id),
            })

            aborted = False
            while True:
                room.round_number += 1
                for player in turn_order:
                    if not player.alive:
                        continue
                    if not handle_turn(room, player):
                        if player.left or room.host.left or room.guest.left:
                            aborted = True
                        break
                if not room.host.alive or not room.guest.alive or aborted:
                    break

            if aborted:
                break
            resolve_game_over(room)
            if not await_rematch(room):
                broadcast(room, {"type": "table_closed"})
                break
            broadcast(room, {"type": "rematch_start", "snapshot": room_snapshot(room)})
    finally:
        registry.remove(room.name, room)
        room.host.close()
        if room.guest is not None:
            room.guest.close()


def host_still_connected(conn: socket.socket) -> bool:
    try:
        readable, _, _ = select.select([conn], [], [], 0.0)
        if not readable:
            return True
        return len(conn.recv(1, socket.MSG_PEEK)) > 0
    except OSError:
        return False


def wait_for_guest(room: Room, conn: socket.socket) -> bool:
    deadline = time.monotonic() + room_join_timeout
    while time.monotonic() < deadline:
        if room.ready_event.wait(timeout=0.3):
            return True
        if not host_still_connected(conn):
            return False
    return room.ready_event.is_set()


def close_socket(fh, conn: socket.socket) -> None:
    if fh is not None:
        try:
            fh.close()
        except (OSError, ValueError):
            pass
    try:
        conn.close()
    except OSError:
        pass


def onboard_connection(conn: socket.socket, addr) -> None:
    fh = None
    try:
        conn.settimeout(handshake_timeout)
        fh = conn.makefile("rb")
        hello = read_message(fh)
        if hello is None:
            raise ConnectionError
        conn.settimeout(None)
    except (OSError, ConnectionError):
        close_socket(fh, conn)
        return

    msg_type = hello.get("type")
    room_name = clean_text(hello.get("room"), 24)
    player_name = clean_text(hello.get("name"), 18, "Player")

    if not room_name:
        try:
            conn.sendall((json.dumps({"type": "room_error", "message": "A room name is required."}) + "\n").encode())
        except OSError:
            pass
        close_socket(fh, conn)
        return

    if msg_type == "host":
        rule_mode = str(hello.get("rule_mode") or "open").strip().lower()
        if rule_mode not in valid_modes:
            rule_mode = "open"
        bullets = clamp_int(hello.get("bullets"), 1, 1, default_chambers - 1)
        host = Player(player_id=1, name=player_name, conn=conn, file=fh)
        room = registry.create(room_name, host, rule_mode, default_chambers, bullets)
        if room is None:
            host.send({"type": "room_error", "message": f"Room '{room_name}' already exists."})
            host.close()
            return

        host.send({
            "type": "welcome",
            "player_id": 1,
            "room": room_name,
            "rule_mode": rule_mode,
            "chambers": default_chambers,
            "bullets": bullets,
        })
        host.send({"type": "waiting_for_opponent"})
        print(f"[server] Room '{room_name}' created by '{player_name}' ({rule_mode}, {bullets}/{default_chambers}) from {addr}", flush=True)

        if wait_for_guest(room, conn):
            return
        if registry.remove_waiting(room_name, room):
            host.send({"type": "room_error", "message": "No opponent joined in time."})
            host.close()
        return

    if msg_type == "join":
        guest = Player(player_id=2, name=player_name, conn=conn, file=fh)
        room = registry.attach_guest(room_name, guest)
        if room is None:
            guest.send({"type": "room_error", "message": f"Room '{room_name}' was not found or is already full."})
            guest.close()
            return

        guest.send({
            "type": "welcome",
            "player_id": 2,
            "room": room_name,
            "rule_mode": room.rule_mode,
            "chambers": room.chambers,
            "bullets": room.bullets,
        })
        guest.send({"type": "opponent_joined", "name": room.host.name})
        room.host.send({"type": "opponent_joined", "name": guest.name})
        print(f"[server] '{player_name}' joined room '{room_name}' from {addr}", flush=True)
        room.ready_event.set()
        threading.Thread(target=run_match, args=(room,), daemon=True).start()
        return

    try:
        conn.sendall((json.dumps({"type": "room_error", "message": "Unknown request type."}) + "\n").encode())
    except OSError:
        pass
    close_socket(fh, conn)


def serve_forever(host: str, port: int, ready_file: str | None = None) -> None:
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        srv.bind((host, port))
        srv.listen(16)
    except OSError:
        srv.close()
        raise
    print(f"[server] ROULETTE server listening on {host}:{port}", flush=True)
    if ready_file:
        try:
            Path(ready_file).write_text("ready\n", encoding="utf-8")
        except OSError:
            pass
    try:
        while True:
            conn, addr = srv.accept()
            threading.Thread(target=onboard_connection, args=(conn, addr), daemon=True).start()
    except KeyboardInterrupt:
        print("\n[server] Shutting down.")
    finally:
        srv.close()


def main():
    parser = argparse.ArgumentParser(description="ROULETTE multi-room match server")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address")
    parser.add_argument("--port", type=int, default=5555, help="Bind port")
    parser.add_argument("--ready-file", default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    try:
        serve_forever(args.host, args.port, ready_file=args.ready_file)
    except OSError as exc:
        print(f"[server] Could not bind {args.host}:{args.port}: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
