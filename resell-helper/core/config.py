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


def save_yaml(name: str, data: dict, header: str = "") -> None:
    with open(CONFIG_DIR / name, "w", encoding="utf-8") as f:
        if header:
            f.write(header.rstrip() + "\n")
        yaml.safe_dump(data, f, allow_unicode=True, sort_keys=False)


def update_setting(section: str, key: str, value) -> None:
    """settings.yaml의 '섹션 > 키' 값 하나만 바꾼다(주석은 그대로 둔다).
    예: update_setting("profit", "min_profit", 15000), update_setting("sites.bunjang", "fee_rate", 0.03)
    """
    path = CONFIG_DIR / "settings.yaml"
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    parts = section.split(".") + [key]
    depth, found = 0, False
    for i, line in enumerate(lines):
        stripped = line.lstrip(" ")
        indent = len(line) - len(stripped)
        if not stripped.strip() or stripped.startswith("#"):
            continue
        if indent < depth * 2 and depth:
            break  # 섹션을 벗어남
        if indent == depth * 2 and stripped.startswith(parts[depth] + ":"):
            if depth == len(parts) - 1:
                head, _, rest = stripped.partition(":")
                comment = ""
                if "#" in rest:
                    val_part, _, c = rest.partition("#")
                    pad = len(val_part) - len(val_part.rstrip())
                    comment = " " * max(pad, 1) + "#" + c.rstrip("\n")
                lines[i] = f"{' ' * indent}{head}: {value}{comment}\n"
                found = True
                break
            depth += 1
    if not found:
        raise KeyError(f"settings.yaml에 {section}.{key} 가 없습니다")
    path.write_text("".join(lines), encoding="utf-8")


def settings() -> dict:
    return load_yaml("settings.yaml")


def keywords() -> dict:
    return load_yaml("keywords.yaml")


def db_path() -> Path:
    p = Path(os.getenv("RESELL_DB_PATH", "data/resell.db"))
    return p if p.is_absolute() else ROOT / p
