import secrets
import shutil
import subprocess
import sys
from pathlib import Path

project_root = Path(__file__).resolve().parent.parent
texts_rb = project_root / "scripts" / "texts.rb"
effects_rb = project_root / "scripts" / "effects.rb"

has_ruby = None

fallback_quotes = [
    '"Fortune is a blind gunman; she never looks where the barrel points."',
    '"Six chambers, one verdict. Every click is borrowed time."',
    '"The loudest sound in the room is not the gunshot — it is the silence before it."',
    '"Never ask which chamber holds the brass. Ask if your hand stays steady."',
    '"Fate does not negotiate. It only rotates."',
    '"When the steel touches your temple, every excuse leaves the room."',
    '"Two sit down. Only one stands up to turn off the lamp."',
]

fallback_lines = {
    "INTRO": "A single lamp. Cold iron between two players.",
    "SPIN": "The cylinder spins. Metal whispers against metal.",
    "RESPIN": "You flick the cylinder open and send it spinning into the dark.",
    "PRE_TRIGGER": "Cold iron against warm skin. One decision remains.",
    "SURVIVE": "Click. The hammer falls on an empty chamber.",
    "DEATH": "The chamber was not empty.",
    "OPPONENT_TURN": "Your opponent lifts the revolver.",
    "VICTORY": "The room falls still. You are the only one left standing.",
    "LAST_CHANCE": "Your score was enough. Something was traded so you could keep breathing.",
    "FAREWELL": "The lamp goes dark.",
    "RULES": "Two players. One six-chamber revolver. No odds meter. No undo.",
    "ROOM": "Waiting for the other player to join.",
    "COIN_FLIP": "A silver coin turns under the lamp to decide who goes first.",
}


def ruby_available() -> bool:
    global has_ruby
    if has_ruby is None:
        has_ruby = shutil.which("ruby") is not None
    return has_ruby


def line(category: str) -> str:
    key = category.strip().upper()
    if ruby_available():
        try:
            proc = subprocess.run(
                ["ruby", str(texts_rb), key],
                capture_output=True,
                text=True,
                timeout=5,
                check=True,
            )
            out = proc.stdout.strip()
            if out:
                return out
        except (subprocess.SubprocessError, OSError):
            pass

    if key == "QUOTE":
        return fallback_quotes[secrets.randbelow(len(fallback_quotes))]
    return fallback_lines.get(key, "...")


def random_quote() -> str:
    return line("QUOTE")


def type_effect(text: str, delay: float = 0.02):
    if ruby_available():
        try:
            subprocess.run(
                ["ruby", str(effects_rb), "type", text, str(delay)],
                stdout=sys.stdout,
                stderr=subprocess.DEVNULL,
                timeout=30,
                check=False,
            )
            return
        except (subprocess.SubprocessError, OSError):
            pass
    print(text)
