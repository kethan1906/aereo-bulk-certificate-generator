"""Application configuration.

Settings are read from environment variables so nothing is hard-coded,
but every value has a sensible default so the project runs with zero setup.
"""

import os
from dataclasses import dataclass, field
from pathlib import Path

# Project root = the folder that contains the "app" package.
BASE_DIR = Path(__file__).resolve().parents[2]


def _default_database_url() -> str:
    return os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'certificates.db'}")


def _default_generated_dir() -> Path:
    return Path(os.getenv("GENERATED_DIR", str(BASE_DIR / "generated")))


def _default_max_recipients() -> int:
    raw = os.getenv("MAX_RECIPIENTS_PER_JOB", "1000")
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"MAX_RECIPIENTS_PER_JOB must be an integer, got {raw!r}") from exc
    if value < 1:
        raise ValueError("MAX_RECIPIENTS_PER_JOB must be at least 1")
    return value


@dataclass(frozen=True)
class Settings:
    """Immutable settings object. Tests create their own instance."""

    database_url: str = field(default_factory=_default_database_url)
    generated_dir: Path = field(default_factory=_default_generated_dir)
    # Upper bound for one request. Keeps a single job's size predictable.
    max_recipients_per_job: int = field(default_factory=_default_max_recipients)


settings = Settings()
