"""Settings, read from the .env file next to the program (the same file the EFG SDK reads)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import shutil
import sys

CODE = Path(__file__).resolve().parent.parent


def _home() -> Path:
    """Where your settings, robo and history live.

    Installed app: %LOCALAPPDATA%\\RoboTrader (kept when you update or reinstall).
    Unzipped folder: the folder itself. ROBO_HOME overrides both.
    """
    if os.environ.get("ROBO_HOME"):
        return Path(os.environ["ROBO_HOME"])
    if getattr(sys, "frozen", False):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "RoboTrader"
    return CODE


def _bootstrap(home: Path) -> None:
    """First start of the installed app: create the data folder with the default files."""
    home.mkdir(parents=True, exist_ok=True)
    bundle = Path(getattr(sys, "_MEIPASS", CODE)) / "defaults"
    for name in (".env.example", "stocks.txt"):
        src = bundle / name
        if src.exists() and not (home / name).exists():
            shutil.copy(src, home / name)
    if not (home / ".env").exists() and (home / ".env.example").exists():
        shutil.copy(home / ".env.example", home / ".env")


HOME = _home()
if HOME != CODE:
    _bootstrap(HOME)


def _load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        raise SystemExit(f"Setting {name} in .env must be a number.")


@dataclass
class Settings:
    mode: str
    paper: bool
    robo_file: Path
    stocks_file: Path
    budget: float
    max_order: float
    max_day: float
    max_orders_day: int
    min_order: float
    buffer_pct: float
    approval_minutes: float
    tg_token: str
    tg_chat: str
    history_years: int

    @property
    def telegram(self) -> bool:
        return bool(self.tg_token and self.tg_chat)


def load() -> Settings:
    _load_env(HOME / ".env")
    mode = os.environ.get("MODE", "auto").strip().lower()
    if mode not in ("approve", "auto"):
        raise SystemExit("MODE in .env must be approve or auto.")
    return Settings(
        mode=mode,
        paper=os.environ.get("EFG_PAPER_TRADING", "true").strip().lower() == "true",
        robo_file=HOME / os.environ.get("ROBO_FILE", "robo.json"),
        stocks_file=HOME / os.environ.get("STOCKS_FILE", "stocks.txt"),
        budget=_num("BUDGET_EGP", 10000),
        max_order=_num("MAX_ORDER_EGP", 1000),
        max_day=_num("MAX_DAY_EGP", 5000),
        max_orders_day=int(_num("MAX_ORDERS_PER_DAY", 6)),
        min_order=_num("MIN_ORDER_EGP", 300),
        buffer_pct=_num("PRICE_BUFFER_PCT", 0.5),
        approval_minutes=_num("APPROVAL_MINUTES", 20),
        tg_token=os.environ.get("TELEGRAM_BOT_TOKEN", "").strip(),
        tg_chat=os.environ.get("TELEGRAM_CHAT_ID", "").strip(),
        history_years=int(_num("HISTORY_YEARS", 6)),
    )
