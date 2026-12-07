import os
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo


def integer(name, default, low, high):
    value = int(os.getenv(name, str(default)))
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return value


@dataclass(frozen=True)
class Config:
    directory: Path
    password: str
    interval: int = 900
    zone: str = "Asia/Shanghai"
    public_svg: bool = False
    svg_time: bool = True
    first_hours: int = 24
    normal_hours: int = 2
    recovery_hours: int = 48
    max_parts: int = 32
    deadline: int = 90
    backoff: tuple = (1800, 3600, 7200)

    @classmethod
    def environment(cls):
        password = os.environ.get("ADMIN_PASSWORD", "")
        if not password.isascii() or len(password) < 24 or not password.isprintable():
            raise ValueError("ADMIN_PASSWORD needs at least 24 printable ASCII characters")
        zone = os.getenv("DISPLAY_TIMEZONE", "Asia/Shanghai")
        ZoneInfo(zone)
        backoff = tuple(int(v) for v in os.getenv("RATE_BACKOFF_SECONDS", "1800,3600,7200").split(","))
        if not all(1 <= v <= 604800 for v in backoff):
            raise ValueError("Invalid RATE_BACKOFF_SECONDS")
        return cls(Path(os.getenv("DATA_DIR", "data")), password,
                   integer("POLL_INTERVAL_SECONDS", 900, 300, 86400), zone,
                   os.getenv("PUBLIC_SVG") == "1", os.getenv("SVG_SHOW_TIME", "1") == "1",
                   integer("FIRST_HOURS", 24, 1, 168), integer("NORMAL_HOURS", 2, 1, 168),
                   integer("RECOVERY_HOURS", 48, 1, 168), integer("MAX_PARTS", 32, 1, 64),
                   integer("ROUND_TIMEOUT_SECONDS", 90, 5, 600), backoff)


@contextmanager
def owner(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != "nt":
        directory.chmod(0o700)
    with (directory / "owner.lock").open("a+b") as stream:
        try:
            if os.name == "nt":
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("Data directory already in use. Run one instance and one worker.") from None
        yield

