"""Environment-driven configuration.

All paths and secrets come from the environment (or a local .env) so the same code
runs on the Windows dev box and the Linux LXC without edits.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

# Load .env from the repo root if present. Real prod secrets come from systemd's
# EnvironmentFile=/etc/kora/env, so a missing .env is fine.
load_dotenv()


def _path(env_value: str) -> Path:
    """Resolve a possibly-relative data dir against the repo root, not the CWD."""
    p = Path(env_value).expanduser()
    if not p.is_absolute():
        p = (Path(__file__).resolve().parent.parent / p).resolve()
    return p


@dataclass(frozen=True)
class Config:
    token: str
    host: str
    port: int
    data_dir: Path
    timezone: str
    llm_mode: str          # "mock" | "ollama"
    ollama_url: str
    ollama_model: str
    ntfy_url: str
    ntfy_topic: str
    ntfy_token: str

    @property
    def db_path(self) -> Path:
        return self.data_dir / "notes.db"

    @property
    def raw_log_path(self) -> Path:
        return self.data_dir / "raw_capture_log.jsonl"

    @property
    def failed_queue_path(self) -> Path:
        return self.data_dir / "failed_queue.jsonl"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"


def load_config() -> Config:
    data_dir = _path(os.getenv("KORA_DATA_DIR", "./data"))
    return Config(
        token=os.getenv("KORA_TOKEN", "dev-local-token-change-me"),
        host=os.getenv("KORA_HOST", "127.0.0.1"),
        port=int(os.getenv("KORA_PORT", "8000")),
        data_dir=data_dir,
        timezone=os.getenv("KORA_TIMEZONE", "Europe/London"),
        llm_mode=os.getenv("KORA_LLM_MODE", "mock").lower(),
        ollama_url=os.getenv("OLLAMA_URL", "http://127.0.0.1:11434"),
        ollama_model=os.getenv("OLLAMA_MODEL", "qwen2.5:7b"),
        ntfy_url=os.getenv("NTFY_URL", "http://127.0.0.1"),
        ntfy_topic=os.getenv("NTFY_TOPIC", "kora-briefs"),
        ntfy_token=os.getenv("NTFY_TOKEN", ""),
    )


# Single shared instance.
config = load_config()
