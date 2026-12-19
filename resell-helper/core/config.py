"""설정 파일(config/*.yaml)과 .env 읽기."""
from __future__ import annotations

import os
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"

try:  # .env가 있으면 환경변수로 올린다 (없어도 동작)
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
except ImportError:  # pragma: no cover
    pass


def load_yaml(name: str) -> dict:
    with open(CONFIG_DIR / name, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def save_yaml(name: str, data: dict) -> None:
    with open(CONFIG_DIR / name, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def settings() -> dict:
    return load_yaml("settings.yaml")


def keywords() -> dict:
    return load_yaml("keywords.yaml")


def db_path() -> Path:
    p = Path(os.getenv("RESELL_DB_PATH", "data/resell.db"))
    return p if p.is_absolute() else ROOT / p
