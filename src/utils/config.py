"""Application configuration, studio directory management, and exact Decimal currency helpers."""

from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from dotenv import load_dotenv

SUPPORTED_CURRENCIES: tuple[str, ...] = (
    "USD",
    "INR",
    "EUR",
    "GBP",
    "JPY",
    "CAD",
    "AUD",
    "SGD",
)

CURRENCY_SYMBOLS: dict[str, str] = {
    "USD": "$",
    "INR": "₹",
    "EUR": "€",
    "GBP": "£",
    "JPY": "¥",
    "CAD": "C$",
    "AUD": "A$",
    "SGD": "S$",
}

MONEY_QUANT = Decimal("0.01")
FX_RATE_QUANT = Decimal("0.000001")


def quantize_money(value: Decimal | str | int) -> Decimal:
    """Convert and quantize a monetary amount to 2 decimal places (ROUND_HALF_UP).

    Raises ValueError if value is a float or cannot be parsed as a Decimal.
    """
    if isinstance(value, float):
        raise ValueError("Floating-point inputs are disallowed for monetary values; pass Decimal or str.")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, AttributeError) as exc:
        raise ValueError(f"Invalid monetary value: {value!r}") from exc
    return dec.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def quantize_rate(value: Decimal | str | int) -> Decimal:
    """Convert and quantize an FX rate to 6 decimal places (ROUND_HALF_UP)."""
    if isinstance(value, float):
        raise ValueError("Floating-point inputs are disallowed for FX rates; pass Decimal or str.")
    try:
        dec = value if isinstance(value, Decimal) else Decimal(str(value).strip())
    except (InvalidOperation, AttributeError) as exc:
        raise ValueError(f"Invalid FX rate value: {value!r}") from exc
    return dec.quantize(FX_RATE_QUANT, rounding=ROUND_HALF_UP)


def format_money(amount: Decimal | str | int, currency: str = "USD") -> str:
    """Format a Decimal amount with its currency symbol and thousands separators.

    Examples:
        Decimal("12450") with "USD" -> "$12,450.00"
        Decimal("-1250.5") with "INR" -> "-₹1,250.50"
    """
    q = quantize_money(amount)
    code = (currency or "USD").upper()
    symbol = CURRENCY_SYMBOLS.get(code, f"{code} ")
    sign = "-" if q < Decimal("0.00") else ""
    abs_val = abs(q)
    return f"{sign}{symbol}{abs_val:,.2f}"


@dataclass(frozen=True)
class AppConfig:
    """Resolved runtime configuration for the local offline ledger studio."""

    studio_dir: Path
    db_path: Path
    backups_dir: Path
    log_path: Path
    log_level: str
    default_base_currency: str
    decimal_places: int
    backup_kdf_iterations: int


def get_studio_dir(override_dir: Path | None = None) -> Path:
    """Ensure and return the local studio directory (~/.personal_offline_ledger/)."""
    base = override_dir if override_dir is not None else (Path.home() / ".personal_offline_ledger")
    base.mkdir(parents=True, exist_ok=True)
    (base / "backups").mkdir(parents=True, exist_ok=True)
    return base


def load_config(override_dir: Path | None = None) -> AppConfig:
    """Load environment configuration safely from .env and ensure local studio paths."""
    load_dotenv(override=False)

    studio_dir = get_studio_dir(override_dir)
    db_filename = os.getenv("LEDGER_DB_FILENAME", "personal_ledger.db").strip() or "personal_ledger.db"
    log_level = os.getenv("APP_LOG_LEVEL", "INFO").strip().upper() or "INFO"

    base_curr = os.getenv("DEFAULT_BASE_CURRENCY", "USD").strip().upper()
    if base_curr not in SUPPORTED_CURRENCIES:
        base_curr = "USD"

    try:
        decimal_places = int(os.getenv("DECIMAL_PLACES", "2"))
    except ValueError:
        decimal_places = 2

    try:
        kdf_iterations = int(os.getenv("BACKUP_KDF_ITERATIONS", "480000"))
        if kdf_iterations < 100_000:
            kdf_iterations = 480_000
    except ValueError:
        kdf_iterations = 480_000

    return AppConfig(
        studio_dir=studio_dir,
        db_path=studio_dir / db_filename,
        backups_dir=studio_dir / "backups",
        log_path=studio_dir / "app.log",
        log_level=log_level,
        default_base_currency=base_curr,
        decimal_places=decimal_places,
        backup_kdf_iterations=kdf_iterations,
    )
