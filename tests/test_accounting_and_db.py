"""Unit tests for ACID SQLite vault and exact Decimal double-entry engine."""

from __future__ import annotations

import sqlite3
from decimal import Decimal

import pytest

from src.models.accounting_models import Account, AccountType, JournalEntry, Posting
from tests.conftest import LedgerStack


def test_acid_rollback_prevents_partial_journal_entry(ledger_stack: LedgerStack) -> None:
    db = ledger_stack.db
    checking = db.create_account(Account(None, "1010", "Assets:Checking", AccountType.ASSET))

    # Posting #2 references a non-existent account_id=99999 -> FK constraint triggers rollback
    broken_entry = JournalEntry(
        entry_id=None,
        entry_date="2026-01-10",
        description="Broken FK entry",
        postings=[
            Posting(account_id=checking.account_id or 0, debit=Decimal("500.00"), base_debit=Decimal("500.00")),
            Posting(account_id=99999, credit=Decimal("500.00"), base_credit=Decimal("500.00")),
        ],
    )
    with pytest.raises(sqlite3.IntegrityError):
        db.insert_journal_entry_atomic(broken_entry)

    # Zero partial journal headers or postings should remain
    assert db.list_journal_entries() == []


def test_unbalanced_entry_is_rejected_with_exact_delta(ledger_stack: LedgerStack) -> None:
    db = ledger_stack.db
    eng = ledger_stack.accounting
    chk = db.create_account(Account(None, "1010", "Assets:Checking", AccountType.ASSET))
    eq = db.create_account(Account(None, "3000", "Equity:Opening", AccountType.EQUITY))

    with pytest.raises(ValueError, match="Unbalanced journal entry"):
        eng.validate_and_post_entry(
            entry_date="2026-01-01",
            description="Unbalanced opening",
            postings=[
                Posting(account_id=chk.account_id or 0, debit=Decimal("1000.00")),
                Posting(account_id=eq.account_id or 0, credit=Decimal("999.99")),
            ],
        )

    assert db.list_journal_entries() == []


def test_multi_split_entry_and_balance_sheet_equation(ledger_stack: LedgerStack) -> None:
    db = ledger_stack.db
    eng = ledger_stack.accounting

    chk = db.create_account(Account(None, "1010", "Assets:Checking", AccountType.ASSET))
    eq = db.create_account(Account(None, "3000", "Equity:Opening", AccountType.EQUITY))
    sal = db.create_account(Account(None, "4010", "Income:Salary", AccountType.INCOME))
    tax = db.create_account(Account(None, "5040", "Expenses:Tax", AccountType.EXPENSE))
    cc = db.create_account(Account(None, "2010", "Liabilities:Credit Card", AccountType.LIABILITY))
    food = db.create_account(Account(None, "5020", "Expenses:Groceries", AccountType.EXPENSE))

    # Opening balance
    eng.validate_and_post_entry(
        "2026-01-01",
        "Opening",
        [
            Posting(account_id=chk.account_id or 0, debit=Decimal("5000.00")),
            Posting(account_id=eq.account_id or 0, credit=Decimal("5000.00")),
        ],
    )
    # Multi-split salary
    eng.validate_and_post_entry(
        "2026-01-15",
        "Salary Payroll",
        [
            Posting(account_id=chk.account_id or 0, debit=Decimal("6000.00")),
            Posting(account_id=tax.account_id or 0, debit=Decimal("1500.00")),
            Posting(account_id=sal.account_id or 0, credit=Decimal("7500.00")),
        ],
    )
    # Credit card expense
    eng.validate_and_post_entry(
        "2026-01-20",
        "Supermarket",
        [
            Posting(account_id=food.account_id or 0, debit=Decimal("450.25")),
            Posting(account_id=cc.account_id or 0, credit=Decimal("450.25")),
        ],
    )

    st = eng.generate_statements(as_of_date="2026-01-31")
    assert st.is_trial_balanced is True
    assert st.total_trial_debits == st.total_trial_credits
    assert st.total_assets == Decimal("11000.00")
    assert st.total_liabilities == Decimal("450.25")
    assert st.total_equity == Decimal("5000.00")
    assert st.total_income == Decimal("7500.00")
    assert st.total_expenses == Decimal("1950.25")
    assert st.net_income == Decimal("5549.75")
    assert st.net_worth == Decimal("10549.75")
    assert st.total_assets == st.total_liabilities + st.total_equity + st.net_income


def test_contra_asset_polarity_reduces_total_assets(ledger_stack: LedgerStack) -> None:
    db = ledger_stack.db
    eng = ledger_stack.accounting

    equip = db.create_account(Account(None, "1510", "Assets:Laptop", AccountType.ASSET))
    accum = db.create_account(
        Account(None, "1590", "Assets:Accumulated Depreciation", AccountType.ASSET, is_contra=True)
    )
    eq = db.create_account(Account(None, "3000", "Equity:Opening", AccountType.EQUITY))
    dep_exp = db.create_account(Account(None, "5090", "Expenses:Depreciation", AccountType.EXPENSE))

    assert equip.normal_is_debit is True
    assert accum.normal_is_debit is False

    eng.validate_and_post_entry(
        "2026-01-01",
        "Initial Laptop",
        [
            Posting(account_id=equip.account_id or 0, debit=Decimal("3000.00")),
            Posting(account_id=eq.account_id or 0, credit=Decimal("3000.00")),
        ],
    )
    eng.validate_and_post_entry(
        "2026-01-31",
        "Month 1 Depreciation",
        [
            Posting(account_id=dep_exp.account_id or 0, debit=Decimal("100.00")),
            Posting(account_id=accum.account_id or 0, credit=Decimal("100.00")),
        ],
    )

    st = eng.generate_statements(as_of_date="2026-01-31")
    assert st.is_trial_balanced is True
    assert st.total_assets == Decimal("2900.00")
    assert st.net_income == Decimal("-100.00")
    assert st.total_assets == st.total_liabilities + st.total_equity + st.net_income


def test_income_statement_date_range_filtering(ledger_stack: LedgerStack) -> None:
    db = ledger_stack.db
    eng = ledger_stack.accounting

    chk = db.create_account(Account(None, "1010", "Assets:Checking", AccountType.ASSET))
    sal = db.create_account(Account(None, "4010", "Income:Salary", AccountType.INCOME))
    rent = db.create_account(Account(None, "5010", "Expenses:Rent", AccountType.EXPENSE))

    # January income & rent
    eng.validate_and_post_entry(
        "2026-01-15",
        "Jan Salary",
        [
            Posting(account_id=chk.account_id or 0, debit=Decimal("5000.00")),
            Posting(account_id=sal.account_id or 0, credit=Decimal("5000.00")),
        ],
    )
    eng.validate_and_post_entry(
        "2026-01-20",
        "Jan Rent",
        [
            Posting(account_id=rent.account_id or 0, debit=Decimal("1500.00")),
            Posting(account_id=chk.account_id or 0, credit=Decimal("1500.00")),
        ],
    )
    # February income & rent
    eng.validate_and_post_entry(
        "2026-02-15",
        "Feb Salary",
        [
            Posting(account_id=chk.account_id or 0, debit=Decimal("5200.00")),
            Posting(account_id=sal.account_id or 0, credit=Decimal("5200.00")),
        ],
    )
    eng.validate_and_post_entry(
        "2026-02-20",
        "Feb Rent",
        [
            Posting(account_id=rent.account_id or 0, debit=Decimal("1500.00")),
            Posting(account_id=chk.account_id or 0, credit=Decimal("1500.00")),
        ],
    )

    feb_only = eng.generate_statements(start_date="2026-02-01", as_of_date="2026-02-28")
    assert feb_only.total_income == Decimal("5200.00")
    assert feb_only.total_expenses == Decimal("1500.00")
    assert feb_only.net_income == Decimal("3700.00")
    # Prior-period net income ($3,500) rolls into Equity so Balance Sheet equation holds
    assert feb_only.total_equity == Decimal("3500.00")
    assert feb_only.total_assets == Decimal("7200.00")
    assert feb_only.total_assets == feb_only.total_liabilities + feb_only.total_equity + feb_only.net_income
