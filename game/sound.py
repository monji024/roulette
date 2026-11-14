import atexit
import math
import os
import random
import shutil
import struct
import subprocess
import tempfile
import threading
import wave
from pathlib import Path

sample_rate = 22050
assets_dir = Path(__file__).resolve().parent.parent / "assets"
cache_dir = Path(tempfile.gettempdir()) / "roulette_audio"

muted = False
music_proc = None
music_thread = None
music_stop = threading.Event()
music_lock = threading.Lock()
sfx_cache: dict[str, Path] = {}


def find_theme_file() -> Path | None:
    for ext in (".mp3", ".ogg", ".wav"):
        p = assets_dir / f"theme{ext}"
        if p.is_file() and p.stat().st_size > 0:
            return p
    return None


def detect_player(path: Path) -> list[str] | None:
    ext = path.suffix.lower()
    if os.name == "nt":
        if ext == ".wav":
            return ["winsound"]
        for bin_name, cmd in (
            ("ffplay", ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]),
            ("mpv", ["mpv", "--no-video", "--really-quiet"]),
        ):
            if shutil.which(bin_name):
                return cmd
        return None

    if ext == ".wav":
        players = (
            ("paplay", ["paplay"]),
            ("pw-play", ["pw-play"]),
            ("aplay", ["aplay", "-q"]),
            ("afplay", ["afplay"]),
            ("ffplay", ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]),
            ("mpv", ["mpv", "--no-video", "--really-quiet"]),
            ("play", ["play", "-q"]),
        )
    else:
        players = (
            ("ffplay", ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet"]),
            ("mpv", ["mpv", "--no-video", "--really-quiet"]),
            ("mpg123", ["mpg123", "-q"]),
            ("afplay", ["afplay"]),
            ("play", ["play", "-q"]),
            ("cvlc", ["cvlc", "--play-and-exit", "--quiet"]),
        )

    for bin_name, cmd in players:
        if shutil.which(bin_name):
            return cmd
    return None


def write_wav(path: Path, samples: list[float]):
    path.parent.mkdir(parents=True, exist_ok=True)
    peak = max((abs(s) for s in samples), default=1.0)
    scale = 28000.0 / max(1.0, peak)
    buf = bytearray()
    for val in samples:
        s = max(-32767, min(32767, int(val * scale)))
        buf.extend(struct.pack("<h", s))
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(buf))


def synth_click() -> list[float]:
    n = int(sample_rate * 0.16)
    rng = random.Random(13)
    out = [0.0] * n
    for i in range(n):
        t = i / sample_rate
        snap = rng.uniform(-1.0, 1.0) * math.exp(-t * 140.0) * 0.9
        metal = (
            math.sin(2.0 * math.pi * 2150.0 * t) * 0.45
            + math.sin(2.0 * math.pi * 3820.0 * t) * 0.3
        ) * math.exp(-t * 55.0)
        out[i] = snap + metal
    return out


def synth_spin() -> list[float]:
    n = int(sample_rate * 0.85)
    rng = random.Random(42)
    out = [0.0] * n
    ticks = (0.02, 0.05, 0.08, 0.12, 0.17, 0.23, 0.30, 0.38, 0.48, 0.60, 0.74)
    tick_len = int(0.03 * sample_rate)
    for ts in ticks:
        base = int(ts * sample_rate)
        for j in range(tick_len):
            pos = base + j
            if pos >= n:
                break
            lt = j / sample_rate
            out[pos] += (
                rng.uniform(-0.7, 0.7) * math.exp(-lt * 160.0)
                + math.sin(2.0 * math.pi * 2600.0 * lt) * 0.4 * math.exp(-lt * 90.0)
            )
    return out


def synth_bang() -> list[float]:
    n = int(sample_rate * 1.25)
    rng = random.Random(666)
    out = [0.0] * n
    for i in range(n):
        t = i / sample_rate
        f = 32.0 + 95.0 * math.exp(-t * 18.0)
        boom = math.sin(2.0 * math.pi * f * t) * math.exp(-t * 4.5) * 1.1
        crack = rng.uniform(-1.0, 1.0) * math.exp(-t * 16.0) * 1.4
        tail = rng.uniform(-1.0, 1.0) * math.exp(-t * 2.8) * 0.28
        out[i] = boom + crack + tail
    return out


def ensure_assets():
    if sfx_cache:
        return
    theme = find_theme_file()
    if theme:
        sfx_cache["theme"] = theme

    sfx = {
        "click": ("click.wav", synth_click),
        "spin": ("spin_v2.wav", synth_spin),
        "bang": ("bang.wav", synth_bang),
    }
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        for name, (fname, builder) in sfx.items():
            target = cache_dir / fname
            if not target.exists():
                write_wav(target, builder())
            sfx_cache[name] = target
    except OSError:
        pass


def spawn_audio(path: Path):
    cmd = detect_player(path)
    if not cmd or muted:
        return None
    if cmd[0] == "winsound":
        try:
            import winsound
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC)
        except Exception:
            pass
        return None
    try:
        return subprocess.Popen(
            cmd + [str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return None


def loop_worker(path: Path):
    global music_proc
    while not music_stop.is_set() and not muted:
        proc = spawn_audio(path)
        if proc is None:
            return
        with music_lock:
            music_proc = proc
        while not music_stop.is_set() and not muted:
            if proc.poll() is not None:
                break
            music_stop.wait(0.2)
        if proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass
        with music_lock:
            if music_proc is proc:
                music_proc = None


def play_theme():
    global music_thread
    if muted:
        return
    ensure_assets()
    target = find_theme_file() or sfx_cache.get("theme")
    if not target or not target.exists():
        return
    stop_theme()

    cmd = detect_player(target)
    if not cmd:
        return
    if cmd[0] == "winsound":
        try:
            import winsound
            winsound.PlaySound(
                str(target),
                winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_LOOP,
            )
        except Exception:
            pass
        return

    music_stop.clear()
    music_thread = threading.Thread(target=loop_worker, args=(target,), daemon=True)
    music_thread.start()


def stop_theme():
    global music_proc, music_thread
    music_stop.set()
    if os.name == "nt":
        try:
            import winsound
            winsound.PlaySound(None, 0)
        except Exception:
            pass
    with music_lock:
        proc = music_proc
        music_proc = None
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except OSError:
            pass
    music_thread = None


def play_sfx(name: str):
    if muted:
        return
    ensure_assets()
    target = sfx_cache.get(name)
    if target and target.exists():
        spawn_audio(target)


def toggle_mute() -> bool:
    global muted
    muted = not muted
    if muted:
        stop_theme()
    else:
        play_theme()
    return muted


def is_muted() -> bool:
    return muted


atexit.register(stop_theme)
