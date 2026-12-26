"""High-volume 1,000-entry (3,000 postings) multi-currency stress benchmark."""

from __future__ import annotations

import csv
import json
import time
from decimal import Decimal
from pathlib import Path

from src.core.ledger_db import LedgerDatabase
from src.core.report_exporter import (
    create_encrypted_backup,
    export_general_ledger_csv,
    export_statements_json,
    restore_encrypted_backup,
)
from src.models.accounting_models import Account, AccountType, Posting
from tests.conftest import LedgerStack


def test_1000_multisplit_multicurrency_stress_pipeline(
    ledger_stack: LedgerStack, tmp_path: Path
) -> None:
    t0 = time.perf_counter()
    db = ledger_stack.db
    fx = ledger_stack.fx
    eng = ledger_stack.accounting

    # Multi-currency Chart of Accounts (USD, EUR, INR)
    usd_chk = db.create_account(Account(None, "1010", "Assets:USD Checking", AccountType.ASSET, "USD"))
    eur_brok = db.create_account(Account(None, "1030", "Assets:EUR Brokerage", AccountType.ASSET, "EUR"))
    inr_nre = db.create_account(Account(None, "1040", "Assets:INR NRE", AccountType.ASSET, "INR"))
    usd_cc = db.create_account(Account(None, "2010", "Liabilities:Credit Card", AccountType.LIABILITY, "USD"))
    usd_eq = db.create_account(Account(None, "3000", "Equity:Opening", AccountType.EQUITY, "USD"))
    usd_inc = db.create_account(Account(None, "4010", "Income:Salary", AccountType.INCOME, "USD"))
    eur_inc = db.create_account(Account(None, "4020", "Income:EU Consulting", AccountType.INCOME, "EUR"))
    inr_inc = db.create_account(Account(None, "4030", "Income:India Interest", AccountType.INCOME, "INR"))
    usd_exp = db.create_account(Account(None, "5010", "Expenses:Living", AccountType.EXPENSE, "USD"))
    usd_tax = db.create_account(Account(None, "5040", "Expenses:Tax", AccountType.EXPENSE, "USD"))

    assert all(
        a.account_id is not None
        for a in (usd_chk, eur_brok, inr_nre, usd_cc, usd_eq, usd_inc, eur_inc, inr_inc, usd_exp, usd_tax)
    )

    # Seed historical FX rates across 12 months
    for month in range(1, 13):
        eff = f"2026-{month:02d}-01"
        eur_rate = Decimal("1.080000") + Decimal("0.005000") * Decimal(month - 1)
        inr_rate = Decimal("0.011800") + Decimal("0.000100") * Decimal(month - 1)
        fx.set_rate("EUR", "USD", eur_rate, eff)
        fx.set_rate("INR", "USD", inr_rate, eff)

    # Post 1,000 multi-split entries (3 postings each = 3,000 postings total) spanning 12 months
    for idx in range(1000):
        month = (idx % 12) + 1
        day = (idx % 28) + 1
        entry_date = f"2026-{month:02d}-{day:02d}"
        bucket = idx % 3

        if bucket == 0:
            # 3-split USD payroll
            eng.validate_and_post_entry(
                entry_date=entry_date,
                description=f"Payroll Split #{idx}",
                reference=f"STRESS-{idx}",
                postings=[
                    Posting(account_id=usd_chk.account_id or 0, currency="USD", debit=Decimal("80.00")),
                    Posting(account_id=usd_tax.account_id or 0, currency="USD", debit=Decimal("20.00")),
                    Posting(account_id=usd_inc.account_id or 0, currency="USD", credit=Decimal("100.00")),
                ],
            )
        elif bucket == 1:
            # 3-split EUR consulting
            eng.validate_and_post_entry(
                entry_date=entry_date,
                description=f"EUR Consulting #{idx}",
                reference=f"STRESS-{idx}",
                postings=[
                    Posting(account_id=eur_brok.account_id or 0, currency="EUR", debit=Decimal("50.00")),
                    Posting(account_id=eur_inc.account_id or 0, currency="EUR", credit=Decimal("30.00")),
                    Posting(account_id=eur_inc.account_id or 0, currency="EUR", credit=Decimal("20.00")),
                ],
            )
        else:
            # 3-split INR & USD living/CC
            eng.validate_and_post_entry(
                entry_date=entry_date,
                description=f"Mixed Expense & INR #{idx}",
                reference=f"STRESS-{idx}",
                postings=[
                    Posting(account_id=inr_nre.account_id or 0, currency="INR", debit=Decimal("1000.00")),
                    Posting(account_id=inr_inc.account_id or 0, currency="INR", credit=Decimal("1000.00")),
                    Posting(account_id=usd_exp.account_id or 0, currency="USD", debit=Decimal("15.00")),
                    Posting(account_id=usd_cc.account_id or 0, currency="USD", credit=Decimal("15.00")),
                ],
            )

    entries = db.list_journal_entries()
    assert len(entries) == 1000
    total_postings = sum(len(e.postings) for e in entries)
    assert total_postings >= 3000

    # Generate statements
    st = eng.generate_statements(as_of_date="2026-12-31", base_currency="USD")
    assert st.is_trial_balanced is True
    assert st.total_trial_debits == st.total_trial_credits
    assert st.total_assets == st.total_liabilities + st.total_equity + st.net_income
    assert len(st.monthly_net_worth) == 12

    # Export CSV & JSON and verify round-trip parsing
    gl_csv = tmp_path / "stress_gl.csv"
    export_general_ledger_csv(entries, gl_csv)
    with gl_csv.open("r", encoding="utf-8-sig") as f:
        csv_rows = list(csv.DictReader(f))
    assert len(csv_rows) == total_postings

    st_json = tmp_path / "stress_statements.json"
    export_statements_json(st, db.list_assets(), st_json)
    parsed_json = json.loads(st_json.read_text(encoding="utf-8"))
    assert parsed_json["financial_statements"]["is_trial_balanced"] is True
    assert len(parsed_json["financial_statements"]["monthly_net_worth"]) == 12

    # Encrypted backup & restore round-trip
    vault_file = tmp_path / "stress.vault"
    create_encrypted_backup(ledger_stack.db_path, vault_file, "StressPass!2026", iterations=10_000)
    restored_db_path = tmp_path / "stress_restored.db"
    restore_encrypted_backup(vault_file, restored_db_path, "StressPass!2026")

    rdb = LedgerDatabase(restored_db_path)
    try:
        assert len(rdb.list_journal_entries()) == 1000
    finally:
        rdb.close()

    elapsed = time.perf_counter() - t0
    assert elapsed < 4.0, f"Stress pipeline took {elapsed:.2f}s (budget < 4.0s)"
