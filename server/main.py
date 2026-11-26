#!/usr/bin/env python3
import argparse
import json
import select
import secrets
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
valid_modes = {"open", "classic", "spin"}


@dataclass
class Player:
    player_id: int
    name: str = "Player"
    conn: socket.socket | None = None
    file: object = field(default=None, repr=False)
    wins: int = 0
    alive: bool = True
    send_lock: threading.Lock = field(default_factory=threading.Lock)

    def send(self, msg: dict) -> bool:
        if self.conn is None:
            return False
        try:
            data = (json.dumps(msg) + "\n").encode("utf-8")
            with self.send_lock:
                self.conn.sendall(data)
            return True
        except OSError:
            return False

    def recv_line(self) -> dict | None:
        if self.file is None:
            return None
        try:
            raw = self.file.readline()
        except OSError:
            return None
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8").strip())
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None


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

    def remove(self, name: str):
        with self._lock:
            self._rooms.pop(name, None)


registry = RoomRegistry()


def broadcast(room: Room, msg: dict):
    room.host.send(msg)
    if room.guest is not None:
        room.guest.send(msg)


def series_map(room: Room) -> dict[str, int]:
    res = {"1": room.host.wins}
    if room.guest is not None:
        res["2"] = room.guest.wins
    return res


def player_info(p: Player) -> dict:
    return {"player_id": p.player_id, "name": p.name, "alive": p.alive}


def room_snapshot(room: Room, active_name: str | None = None) -> dict:
    players = {"1": player_info(room.host)}
    if room.guest is not None:
        players["2"] = player_info(room.guest)
    return {
        "round": room.round_number,
        "rule_mode": room.rule_mode,
        "series": series_map(room),
        "players": players,
        "active_name": active_name,
        "cylinder": room.revolver.state(),
    }


def handle_turn(room: Room, player: Player) -> bool:
    if room.rule_mode == "spin":
        room.revolver.spin()
        broadcast(room, {
            "type": "cylinder_spin",
            "actor_name": player.name,
            "narration": line("SPIN"),
            "snapshot": room_snapshot(room, active_name=player.name),
        })

    can_spin = room.rule_mode == "open"
    broadcast(room, {
        "type": "turn",
        "player_id": player.player_id,
        "name": player.name,
        "can_spin": can_spin,
        "narration": line("PRE_TRIGGER"),
        "snapshot": room_snapshot(room, active_name=player.name),
    })

    chosen = "pull"
    while True:
        msg = player.recv_line()
        if msg is None:
            player.alive = False
            broadcast(room, {"type": "opponent_left", "player_id": player.player_id})
            return False
        if msg.get("type") == "taunt":
            text = str(msg.get("text") or "").strip()[:60]
            if text:
                broadcast(room, {
                    "type": "taunt",
                    "sender": player.name,
                    "text": text,
                    "snapshot": room_snapshot(room, active_name=player.name),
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
            "snapshot": room_snapshot(room, active_name=player.name),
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
        "snapshot": room_snapshot(room, active_name=player.name),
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


def resolve_game_over(room: Room):
    host, guest = room.host, room.guest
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
    votes = {}

    def read_vote(p: Player):
        msg = p.recv_line()
        votes[p.player_id] = bool(msg and msg.get("type") == "rematch" and msg.get("accept"))

    t1 = threading.Thread(target=read_vote, args=(room.host,), daemon=True)
    t2 = threading.Thread(target=read_vote, args=(room.guest,), daemon=True)
    t1.start()
    t2.start()
    t1.join(timeout=60)
    t2.join(timeout=60)
    return votes.get(1, False) and votes.get(2, False)


def reset_match(room: Room):
    room.round_number = 0
    room.host.alive = True
    room.guest.alive = True


def run_match(room: Room):
    try:
        while True:
            reset_match(room)
            turn_order = [room.host, room.guest] if secrets.randbelow(2) == 0 else [room.guest, room.host]
            starter = turn_order[0]
            broadcast(room, {
                "type": "coin_flip",
                "starter_id": starter.player_id,
                "starter_name": starter.name,
                "snapshot": room_snapshot(room, active_name=starter.name),
            })

            room.revolver.load(room.bullets)
            broadcast(room, {
                "type": "cylinder_spin",
                "actor_name": None,
                "narration": line("SPIN"),
                "snapshot": room_snapshot(room, active_name=starter.name),
            })

            aborted = False
            while True:
                room.round_number += 1
                for player in turn_order:
                    if not player.alive:
                        continue
                    if not handle_turn(room, player):
                        if room.host.alive and room.guest.alive:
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
        registry.remove(room.name)
        for p in (room.host, room.guest):
            if p and p.conn:
                try:
                    p.conn.close()
                except OSError:
                    pass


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
    return False


def clamp_int(val, default: int, lo: int, hi: int) -> int:
    try:
        parsed = int(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, parsed))


def onboard_connection(conn: socket.socket, addr):
    fh = conn.makefile("rb")
    try:
        raw = fh.readline()
        if not raw:
            conn.close()
            return
        hello = json.loads(raw.decode("utf-8").strip())
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        conn.close()
        return

    msg_type = hello.get("type")
    room_name = str(hello.get("room") or "").strip()
    player_name = str(hello.get("name") or "Player").strip() or "Player"

    if not room_name:
        conn.sendall((json.dumps({"type": "room_error", "message": "A room name is required."}) + "\n").encode())
        conn.close()
        return

    if msg_type == "host":
        rule_mode = str(hello.get("rule_mode") or "open").strip().lower()
        if rule_mode not in valid_modes:
            rule_mode = "open"
        bullets = clamp_int(hello.get("bullets"), 1, 1, default_chambers - 1)
        player = Player(player_id=1, name=player_name, conn=conn, file=fh)
        room = registry.create(room_name, player, rule_mode, default_chambers, bullets)
        if room is None:
            player.send({"type": "room_error", "message": f"Room '{room_name}' already exists."})
            conn.close()
            return

        player.send({
            "type": "welcome",
            "player_id": 1,
            "room": room_name,
            "rule_mode": rule_mode,
            "chambers": default_chambers,
            "bullets": bullets,
        })
        player.send({"type": "waiting_for_opponent"})
        print(f"[server] Room '{room_name}' created by '{player_name}' ({rule_mode}, {bullets}/{default_chambers}) from {addr}")

        if not wait_for_guest(room, conn):
            player.send({"type": "room_error", "message": "No opponent joined in time."})
            registry.remove(room_name)
            try:
                conn.close()
            except OSError:
                pass
        return

    if msg_type == "join":
        player = Player(player_id=2, name=player_name, conn=conn, file=fh)
        room = registry.attach_guest(room_name, player)
        if room is None:
            player.send({"type": "room_error", "message": f"Room '{room_name}' was not found or is already full."})
            conn.close()
            return

        player.send({
            "type": "welcome",
            "player_id": 2,
            "room": room_name,
            "rule_mode": room.rule_mode,
            "chambers": room.chambers,
            "bullets": room.bullets,
        })
        room.host.send({"type": "opponent_joined", "name": player.name})
        player.send({"type": "opponent_joined", "name": room.host.name})
        print(f"[server] '{player_name}' joined room '{room_name}' from {addr}")
        room.ready_event.set()
        threading.Thread(target=run_match, args=(room,), daemon=True).start()
        return

    conn.sendall((json.dumps({"type": "room_error", "message": "Unknown request type."}) + "\n").encode())
    conn.close()


def serve_forever(host: str, port: int):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, port))
    srv.listen(16)
    print(f"[server] ROULETTE server listening on {host}:{port}")
    try:
        while True:
            conn, addr = srv.accept()
            threading.Thread(target=onboard_connection, args=(conn, addr), daemon=True).start()
    finally:
        srv.close()


def main():
    parser = argparse.ArgumentParser(description="ROULETTE multi-room match server")
    parser.add_argument("--host", default="0.0.0.0", help="Bind address")
    parser.add_argument("--port", type=int, default=5555, help="Bind port")
    args = parser.parse_args()
    try:
        serve_forever(args.host, args.port)
    except KeyboardInterrupt:
        print("\n[server] Shutting down.")


if __name__ == "__main__":
    main()
