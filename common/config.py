"""Central project configuration.

The module deliberately uses only the Python standard library. It reads an optional
.env file without overwriting variables already supplied by the process environment.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load_env_file(path: Path) -> None:
    """Load simple KEY=VALUE entries from *path* if it exists."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)


def _path_from_env(name: str, default: Path, root: Path) -> Path:
    value = os.getenv(name)
    candidate = Path(value).expanduser() if value else default
    return candidate if candidate.is_absolute() else (root / candidate).resolve()


def _positive_int(name: str, default: int) -> int:
    value = int(os.getenv(name, str(default)))
    if value <= 0:
        raise ValueError(f"{name} must be a positive integer, got {value}")
    return value


def _probability(name: str, default: float) -> float:
    value = float(os.getenv(name, str(default)))
    if not 0.0 <= value <= 1.0:
        raise ValueError(f"{name} must be between 0 and 1, got {value}")
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    """Immutable runtime settings shared by project components."""

    project_root: Path
    raw_data_dir: Path
    processed_data_dir: Path
    reports_dir: Path
    paysim_path: Path
    creditcard_path: Path
    kafka_bootstrap_servers: str
    transactions_raw_topic: str
    transactions_dlq_topic: str
    fraud_alerts_topic: str
    transactions_loadtest_topic: str
    alert_threshold: float
    replay_rate: int
    replay_burst: int
    log_level: str

    def ensure_output_dirs(self) -> None:
        """Create output directories; never changes raw input files."""
        self.processed_data_dir.mkdir(parents=True, exist_ok=True)
        self.reports_dir.mkdir(parents=True, exist_ok=True)


def get_settings(env_file: Path | None = None) -> Settings:
    """Return settings, optionally loading values from a .env file."""
    root = PROJECT_ROOT
    _load_env_file((env_file or root / ".env").resolve())

    raw_dir = _path_from_env("DATA_RAW_DIR", Path("data/raw"), root)
    processed_dir = _path_from_env("DATA_PROCESSED_DIR", Path("data/processed"), root)
    reports_dir = _path_from_env("REPORTS_DIR", Path("reports"), root)

    return Settings(
        project_root=root,
        raw_data_dir=raw_dir,
        processed_data_dir=processed_dir,
        reports_dir=reports_dir,
        paysim_path=_path_from_env(
            "PAYSIM_DATA_PATH",
            raw_dir / "PS_20174392719_1491204439457_log.csv",
            root,
        ),
        creditcard_path=_path_from_env(
            "CREDITCARD_DATA_PATH", raw_dir / "creditcard.csv", root
        ),
        kafka_bootstrap_servers=os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:19092"),
        transactions_raw_topic=os.getenv("KAFKA_TOPIC_RAW", "transactions.raw"),
        transactions_dlq_topic=os.getenv("KAFKA_TOPIC_DLQ", "transactions.dlq"),
        fraud_alerts_topic=os.getenv("KAFKA_TOPIC_ALERTS", "fraud.alerts"),
        transactions_loadtest_topic=os.getenv(
            "KAFKA_TOPIC_LOADTEST", "transactions.loadtest"
        ),
        alert_threshold=_probability("FRAUD_ALERT_THRESHOLD", 0.5),
        replay_rate=_positive_int("REPLAY_RATE", 50),
        replay_burst=_positive_int("REPLAY_BURST", 1),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
    )
