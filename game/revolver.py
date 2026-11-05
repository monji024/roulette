import secrets
from dataclasses import dataclass, field


class RevolverError(Exception):
    pass


@dataclass
class Revolver:
    chamber_count: int = 6
    bullet_count: int = 1
    chambers: list[bool] = field(default_factory=list, repr=False)
    position: int = field(default=0, repr=False)
    empty_clicks: int = field(default=0, repr=False)
    fired: bool = field(default=False, repr=False)

    def __post_init__(self):
        if self.chamber_count < 2:
            raise RevolverError("a revolver needs at least 2 chambers")
        if not (1 <= self.bullet_count < self.chamber_count):
            raise RevolverError("bullet count must be between 1 and chamber_count - 1")

    def _shuffle_rounds(self, count: int) -> list[bool]:
        slots = [True] * count + [False] * (self.chamber_count - count)
        for i in range(len(slots) - 1, 0, -1):
            j = secrets.randbelow(i + 1)
            slots[i], slots[j] = slots[j], slots[i]
        return slots

    def load(self, bullets: int | None = None):
        count = self.bullet_count if bullets is None else bullets
        if not (1 <= count < self.chamber_count):
            raise RevolverError("bullet count must be between 1 and chamber_count - 1")
        self.bullet_count = count
        self.chambers = self._shuffle_rounds(count)
        self.position = 0
        self.empty_clicks = 0
        self.fired = False

    def spin(self):
        if not self.chambers or self.fired:
            self.load(self.bullet_count)
            return
        remaining = sum(self.chambers)
        if remaining <= 0:
            self.load(self.bullet_count)
            return
        self.chambers = self._shuffle_rounds(remaining)
        self.position = 0
        self.empty_clicks = 0
        self.fired = False

    def pull_trigger(self) -> bool:
        if not self.chambers:
            raise RevolverError("cannot pull trigger before loading")
        if self.fired:
            raise RevolverError("round already fired; reload first")
        hit = self.chambers[self.position]
        if hit:
            self.chambers[self.position] = False
            self.fired = True
        else:
            self.empty_clicks += 1
        self.position = (self.position + 1) % self.chamber_count
        return hit

    def is_ready(self) -> bool:
        return bool(self.chambers) and not self.fired and any(self.chambers)

    def state(self) -> dict[str, int]:
        live = sum(self.chambers) if self.chambers else self.bullet_count
        return {
            "chambers": self.chamber_count,
            "bullets": live,
            "clicks": self.empty_clicks,
        }
