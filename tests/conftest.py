"""Shared pytest fixtures for isolated SQLite ledger vault testing."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import pytest

from src.core.accounting_engine import DoubleEntryAccountingEngine
from src.core.currency_engine import CurrencyEngine
from src.core.depreciation_engine import DepreciationEngine
from src.core.ledger_db import LedgerDatabase


@dataclass
class LedgerStack:
    """Pre-wired offline accounting stack backed by an isolated temporary SQLite file."""

    db_path: Path
    db: LedgerDatabase
    fx: CurrencyEngine
    accounting: DoubleEntryAccountingEngine
    depreciation: DepreciationEngine


@pytest.fixture()
def ledger_stack(tmp_path: Path) -> Iterator[LedgerStack]:
    """Yield a fresh isolated SQLite ledger stack and close cleanly on teardown."""
    db_path = tmp_path / "test_ledger.db"
    db = LedgerDatabase(db_path)
    db.set_setting("base_currency", "USD")
    fx = CurrencyEngine(db)
    accounting = DoubleEntryAccountingEngine(db, fx)
    depreciation = DepreciationEngine(db)

    try:
        yield LedgerStack(
            db_path=db_path,
            db=db,
            fx=fx,
            accounting=accounting,
            depreciation=depreciation,
        )
    finally:
        db.close()
