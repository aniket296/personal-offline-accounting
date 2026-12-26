"""Unit tests for demo wealth seeder, bank CSV importer, exporters, and encrypted backups."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

import pytest

from src.core.demo_seeder import seed_demo_ledger
from src.core.ledger_db import LedgerDatabase
from src.core.report_exporter import (
    create_encrypted_backup,
    export_general_ledger_csv,
    export_statements_json,
    import_bank_csv,
    restore_encrypted_backup,
)
from tests.conftest import LedgerStack


def test_seed_demo_ledger_produces_balanced_multicurrency_statements(
    ledger_stack: LedgerStack,
) -> None:
    summary = seed_demo_ledger(
        ledger_stack.db,
        ledger_stack.fx,
        ledger_stack.accounting,
        ledger_stack.depreciation,
    )
    assert summary["accounts_created"] == 18
    assert summary["assets_registered"] == 2
    assert summary["depreciation_periods_posted"] == 6

    st_usd = ledger_stack.accounting.generate_statements(as_of_date="2026-04-30", base_currency="USD")
    assert st_usd.is_trial_balanced is True
    assert st_usd.total_assets == st_usd.total_liabilities + st_usd.total_equity + st_usd.net_income
    assert len(st_usd.monthly_net_worth) == 4
    assert len(st_usd.asset_breakdown) >= 4

    # Switching base currency to EUR keeps trial balance and accounting equation strictly balanced
    st_eur = ledger_stack.accounting.generate_statements(as_of_date="2026-04-30", base_currency="EUR")
    assert st_eur.base_currency == "EUR"
    assert st_eur.is_trial_balanced is True
    assert st_eur.total_assets == st_eur.total_liabilities + st_eur.total_equity + st_eur.net_income


def test_bank_csv_importer_posts_balanced_inflows_and_outflows(
    ledger_stack: LedgerStack, tmp_path: Path
) -> None:
    seed_demo_ledger(
        ledger_stack.db,
        ledger_stack.fx,
        ledger_stack.accounting,
        ledger_stack.depreciation,
    )
    chk = ledger_stack.db.get_account_by_code("1010")
    exp = ledger_stack.db.get_account_by_code("5020")
    inc = ledger_stack.db.get_account_by_code("4030")
    assert chk and exp and inc

    csv_file = tmp_path / "statement.csv"
    csv_file.write_text(
        "Date,Description,Amount\n"
        "2026-04-29,Artisan Coffee Shop,-18.75\n"
        "04/30/2026,Dividend Payout,$142.50\n"
        "2026-04-30,Zero Row,0.00\n"
        "bad-date,Broken Row,10.00\n",
        encoding="utf-8",
    )

    result = import_bank_csv(
        csv_file,
        bank_account_id=chk.account_id or 0,
        default_expense_account_id=exp.account_id or 0,
        default_income_account_id=inc.account_id or 0,
        accounting_engine=ledger_stack.accounting,
    )
    assert result["imported_count"] == 2
    assert result["skipped_rows"] == 2
    assert len(result["errors"]) == 1

    st = ledger_stack.accounting.generate_statements(as_of_date="2026-04-30")
    assert st.is_trial_balanced is True


def test_general_ledger_csv_and_statements_json_exports(
    ledger_stack: LedgerStack, tmp_path: Path
) -> None:
    seed_demo_ledger(
        ledger_stack.db,
        ledger_stack.fx,
        ledger_stack.accounting,
        ledger_stack.depreciation,
    )
    entries = ledger_stack.db.list_journal_entries()
    st = ledger_stack.accounting.generate_statements(as_of_date="2026-04-30")
    assets = ledger_stack.db.list_assets()

    gl_csv = tmp_path / "general_ledger.csv"
    export_general_ledger_csv(entries, gl_csv)
    assert gl_csv.exists()
    with gl_csv.open("r", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) >= 20
    assert "Base_Debit" in rows[0] and "FX_Rate" in rows[0]

    st_json = tmp_path / "statements.json"
    export_statements_json(st, assets, st_json)
    assert st_json.exists()
    data = json.loads(st_json.read_text(encoding="utf-8"))
    assert data["financial_statements"]["is_trial_balanced"] is True
    assert Decimal(data["financial_statements"]["net_worth"]) == st.net_worth
    assert len(data["depreciable_assets"]) == 2


def test_encrypted_vault_backup_and_restore_valid_and_wrong_passphrase(
    ledger_stack: LedgerStack, tmp_path: Path
) -> None:
    seed_demo_ledger(
        ledger_stack.db,
        ledger_stack.fx,
        ledger_stack.accounting,
        ledger_stack.depreciation,
    )
    original_entries = len(ledger_stack.db.list_journal_entries())

    vault_file = tmp_path / "personal_vault.vault"
    meta = create_encrypted_backup(
        db_path=ledger_stack.db_path,
        backup_path=vault_file,
        passphrase="StrongOfflinePassword!2026",
        iterations=100_000,
    )
    assert vault_file.exists()
    assert meta["bytes_written"] > 100

    # Wrong passphrase must fail cleanly
    with pytest.raises(ValueError, match="Invalid passphrase or corrupted vault backup"):
        restore_encrypted_backup(
            backup_path=vault_file,
            target_db_path=tmp_path / "wrong.db",
            passphrase="WrongPassword!",
        )

    # Valid passphrase restores an intact SQLite database
    restored_db_path = tmp_path / "restored.db"
    res = restore_encrypted_backup(
        backup_path=vault_file,
        target_db_path=restored_db_path,
        passphrase="StrongOfflinePassword!2026",
    )
    assert res["restored_bytes"] > 0

    restored_db = LedgerDatabase(restored_db_path)
    try:
        assert len(restored_db.list_journal_entries()) == original_entries
        assert len(restored_db.list_accounts()) == 18
    finally:
        restored_db.close()
