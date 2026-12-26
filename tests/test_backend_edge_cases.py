"""Deep-coverage backend edge-case tests for SQLite vault, Double-Entry, FX, Depreciation & Crypto."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from src.core.ledger_db import LedgerDatabase
from src.core.report_exporter import (
    create_encrypted_backup,
    import_bank_csv,
    restore_encrypted_backup,
)
from src.models.accounting_models import Account, AccountType, DepreciationMethod, Posting
from tests.conftest import LedgerStack


# ======================================================================
# 1.1 Exact Decimal Double-Entry & ACID SQLite Edge Cases
# ======================================================================
def test_strict_balance_enforcement_and_zero_partial_writes(ledger_stack: LedgerStack) -> None:
    db = ledger_stack.db
    eng = ledger_stack.accounting

    chk = db.create_account(Account(None, "1010", "Assets:Checking", AccountType.ASSET))
    eq = db.create_account(Account(None, "3000", "Equity:Opening", AccountType.EQUITY))
    assert chk.account_id and eq.account_id

    # Unbalanced by 0.01 must raise ValueError containing exact 0.01 delta
    with pytest.raises(ValueError, match=r"0\.01"):
        eng.validate_and_post_entry(
            entry_date="2026-01-10",
            description="Penny off",
            postings=[
                Posting(account_id=chk.account_id, debit=Decimal("100.00")),
                Posting(account_id=eq.account_id, credit=Decimal("99.99")),
            ],
        )

    assert db.list_journal_entries() == []
    # Verify raw postings table also has zero orphan rows
    row = db.connection.execute("SELECT COUNT(*) AS cnt FROM postings").fetchone()
    assert row["cnt"] == 0


@pytest.mark.parametrize(
    "case_name,entry_date,desc,postings_fn",
    [
        ("fewer_than_two_postings", "2026-01-01", "One leg", lambda c, e: [Posting(account_id=c, debit=Decimal("10.00"))]),
        ("negative_amount", "2026-01-01", "Neg", lambda c, e: [Posting(account_id=c, debit=Decimal("-10.00")), Posting(account_id=e, credit=Decimal("-10.00"))]),
        ("both_debit_and_credit_positive", "2026-01-01", "Both sides", lambda c, e: [Posting(account_id=c, debit=Decimal("10.00"), credit=Decimal("5.00")), Posting(account_id=e, credit=Decimal("5.00"))]),
        ("zero_posting", "2026-01-01", "Zero line", lambda c, e: [Posting(account_id=c, debit=Decimal("0.00")), Posting(account_id=e, credit=Decimal("0.00"))]),
        ("invalid_date_format", "01-15-2026", "Bad date", lambda c, e: [Posting(account_id=c, debit=Decimal("10.00")), Posting(account_id=e, credit=Decimal("10.00"))]),
        ("empty_description", "2026-01-01", "   ", lambda c, e: [Posting(account_id=c, debit=Decimal("10.00")), Posting(account_id=e, credit=Decimal("10.00"))]),
        ("nonexistent_account_id", "2026-01-01", "Ghost acct", lambda c, e: [Posting(account_id=c, debit=Decimal("10.00")), Posting(account_id=999999, credit=Decimal("10.00"))]),
    ],
)
def test_invalid_journal_entries_rejected_cleanly(
    ledger_stack: LedgerStack,
    case_name: str,
    entry_date: str,
    desc: str,
    postings_fn,
) -> None:
    db = ledger_stack.db
    eng = ledger_stack.accounting

    chk = db.create_account(Account(None, "1010", "Assets:Checking", AccountType.ASSET))
    eq = db.create_account(Account(None, "3000", "Equity:Opening", AccountType.EQUITY))
    assert chk.account_id and eq.account_id

    with pytest.raises(ValueError):
        eng.validate_and_post_entry(
            entry_date=entry_date,
            description=desc,
            postings=postings_fn(chk.account_id, eq.account_id),
        )

    assert db.list_journal_entries() == [], f"Case {case_name} leaked DB rows"


def test_zero_floating_point_drift_over_300_micro_entries(ledger_stack: LedgerStack) -> None:
    db = ledger_stack.db
    eng = ledger_stack.accounting

    chk = db.create_account(Account(None, "1010", "Assets:Checking", AccountType.ASSET))
    sav = db.create_account(Account(None, "1020", "Assets:Savings", AccountType.ASSET))
    inc = db.create_account(Account(None, "4010", "Income:Micro", AccountType.INCOME))
    assert chk.account_id and sav.account_id and inc.account_id

    for i in range(300):
        eng.validate_and_post_entry(
            entry_date="2026-01-15",
            description=f"Micro Entry #{i + 1}",
            postings=[
                Posting(account_id=chk.account_id, debit=Decimal("0.10")),
                Posting(account_id=sav.account_id, debit=Decimal("0.07")),
                Posting(account_id=inc.account_id, credit=Decimal("0.17")),
            ],
        )

    st = eng.generate_statements(as_of_date="2026-01-31")
    tb_by_code = {row.code: row for row in st.trial_balance}
    assert tb_by_code["1010"].base_balance == Decimal("30.00")
    assert tb_by_code["1020"].base_balance == Decimal("21.00")
    assert tb_by_code["4010"].base_balance == Decimal("51.00")
    assert st.total_assets == Decimal("51.00")
    assert st.is_trial_balanced is True
    assert st.total_assets == st.total_liabilities + st.total_equity + st.net_income


def test_contra_asset_and_fk_cascade_delete_preserve_balance(ledger_stack: LedgerStack) -> None:
    db = ledger_stack.db
    eng = ledger_stack.accounting

    equip = db.create_account(Account(None, "1510", "Assets:Equipment", AccountType.ASSET))
    accum = db.create_account(Account(None, "1590", "Assets:Accum Depr", AccountType.ASSET, is_contra=True))
    eq = db.create_account(Account(None, "3000", "Equity:Opening", AccountType.EQUITY))
    dep_exp = db.create_account(Account(None, "5090", "Expenses:Depreciation", AccountType.EXPENSE))
    assert equip.account_id and accum.account_id and eq.account_id and dep_exp.account_id

    e1 = eng.validate_and_post_entry(
        "2026-01-01",
        "Equip Purchase",
        [
            Posting(account_id=equip.account_id, debit=Decimal("2500.00")),
            Posting(account_id=eq.account_id, credit=Decimal("2500.00")),
        ],
    )
    e2 = eng.validate_and_post_entry(
        "2026-01-31",
        "Monthly Depr",
        [
            Posting(account_id=dep_exp.account_id, debit=Decimal("125.00")),
            Posting(account_id=accum.account_id, credit=Decimal("125.00")),
        ],
    )
    assert e1.entry_id and e2.entry_id

    st_before = eng.generate_statements("2026-01-31")
    assert st_before.total_assets == Decimal("2375.00")
    assert st_before.total_assets - (st_before.total_liabilities + st_before.total_equity + st_before.net_income) == Decimal("0.00")

    # Delete e2 and verify ON DELETE CASCADE removes child postings cleanly
    assert db.delete_journal_entry(e2.entry_id) is True
    orphan = db.connection.execute(
        "SELECT COUNT(*) AS cnt FROM postings WHERE entry_id = ?", (e2.entry_id,)
    ).fetchone()
    assert orphan["cnt"] == 0

    st_after = eng.generate_statements("2026-01-31")
    assert st_after.is_trial_balanced is True
    assert st_after.total_assets == Decimal("2500.00")
    assert st_after.total_assets == st_after.total_liabilities + st_after.total_equity + st_after.net_income


# ======================================================================
# 1.2 Offline Multi-Currency FX & Asset Depreciation Edge Cases
# ======================================================================
def test_fx_historical_date_inverse_cross_and_unrealized_delta(ledger_stack: LedgerStack) -> None:
    db = ledger_stack.db
    fx = ledger_stack.fx
    eng = ledger_stack.accounting

    fx.set_rate("EUR", "USD", Decimal("1.10"), "2026-01-01")
    fx.set_rate("EUR", "USD", Decimal("1.15"), "2026-03-01")
    fx.set_rate("INR", "USD", Decimal("0.012"), "2026-01-01")

    # Historical lookup picks 1.10 on 2026-02-15 (NOT future 1.15)
    assert fx.get_rate("EUR", "USD", "2026-02-15") == Decimal("1.100000")
    # Inverse lookup (USD -> EUR)
    assert fx.get_rate("USD", "EUR", "2026-02-15") == Decimal("0.909091")
    # Cross-rate via USD pivot (EUR -> INR)
    eur_inr = fx.get_rate("EUR", "INR", "2026-02-15")
    assert eur_inr == Decimal("91.666667")

    # Unseeded currency raises ValueError
    with pytest.raises(ValueError, match="No offline FX rate path"):
        fx.get_rate("JPY", "USD", "2026-02-15")

    # Unrealized FX gain/loss: €1,000 funded at 1.10 ($1,100) valued at 1.15 ($1,150) => +$50.00
    eur_brok = db.create_account(Account(None, "1030", "Assets:EUR Brokerage", AccountType.ASSET, "EUR"))
    eq = db.create_account(Account(None, "3000", "Equity:Opening", AccountType.EQUITY, "USD"))
    assert eur_brok.account_id and eq.account_id

    eng.validate_and_post_entry(
        "2026-01-10",
        "Fund EUR Brokerage",
        [
            Posting(account_id=eur_brok.account_id, currency="EUR", debit=Decimal("1000.00")),
            Posting(account_id=eq.account_id, currency="USD", credit=Decimal("1100.00")),
        ],
    )
    delta = fx.compute_unrealized_fx_delta(eur_brok.account_id, "2026-03-15", "USD")
    assert delta["native_balance"] == Decimal("1000.00")
    assert delta["historical_base"] == Decimal("1100.00")
    assert delta["current_base"] == Decimal("1150.00")
    assert delta["unrealized_gain_loss"] == Decimal("50.00")


def test_depreciation_penny_rounding_salvage_floor_and_exhaustion_guard(
    ledger_stack: LedgerStack,
) -> None:
    db = ledger_stack.db
    dep = ledger_stack.depreciation
    eng = ledger_stack.accounting

    a_eq = db.create_account(Account(None, "1510", "Assets:Equipment", AccountType.ASSET))
    a_acc = db.create_account(Account(None, "1590", "Assets:Accum Depr", AccountType.ASSET, is_contra=True))
    a_exp = db.create_account(Account(None, "5090", "Expenses:Depr", AccountType.EXPENSE))
    assert a_eq.account_id and a_acc.account_id and a_exp.account_id

    # Straight-Line penny rounding: $1,000 / 3 = 333.33, 333.33, 333.34
    sl = dep.register_asset(
        name="3-Month Test Rig",
        purchase_date="2026-01-01",
        cost=Decimal("1000.00"),
        salvage_value=Decimal("0.00"),
        useful_life_months=3,
        method=DepreciationMethod.STRAIGHT_LINE,
        asset_account_id=a_eq.account_id,
        accum_depr_account_id=a_acc.account_id,
        depr_expense_account_id=a_exp.account_id,
    )
    assert sl.asset_id is not None
    sch = dep.build_schedule(sl)
    assert [p.depreciation_amount for p in sch] == [
        Decimal("333.33"),
        Decimal("333.33"),
        Decimal("333.34"),
    ]
    assert sch[-1].ending_book_value == Decimal("0.00")

    # Post all 3 periods, then verify 4th raises ValueError with no duplicate entry
    for _ in range(3):
        dep.post_next_depreciation_period(sl.asset_id, eng)
    count_before = len(db.list_journal_entries())
    with pytest.raises(ValueError, match="already fully depreciated"):
        dep.post_next_depreciation_period(sl.asset_id, eng)
    assert len(db.list_journal_entries()) == count_before

    # Declining-Balance salvage floor: 50% annual rate, salvage $500.00
    db_asset = dep.register_asset(
        name="High-Rate Hardware",
        purchase_date="2026-01-01",
        cost=Decimal("1200.00"),
        salvage_value=Decimal("500.00"),
        useful_life_months=36,
        method=DepreciationMethod.DECLINING_BALANCE,
        annual_rate_pct=Decimal("50.00"),
        asset_account_id=a_eq.account_id,
        accum_depr_account_id=a_acc.account_id,
        depr_expense_account_id=a_exp.account_id,
    )
    db_sch = dep.build_schedule(db_asset)
    assert all(p.ending_book_value >= Decimal("500.00") for p in db_sch)
    assert db_sch[-1].ending_book_value == Decimal("500.00")


# ======================================================================
# 1.3 Bank CSV Importer & Encrypted Vault Backup Edge Cases
# ======================================================================
def test_messy_bank_csv_resilience(ledger_stack: LedgerStack, tmp_path: Path) -> None:
    db = ledger_stack.db
    eng = ledger_stack.accounting

    chk = db.create_account(Account(None, "1010", "Assets:Checking", AccountType.ASSET, "USD"))
    exp = db.create_account(Account(None, "5020", "Expenses:General", AccountType.EXPENSE, "USD"))
    inc = db.create_account(Account(None, "4010", "Income:General", AccountType.INCOME, "USD"))
    assert chk.account_id and exp.account_id and inc.account_id

    csv_path = tmp_path / "messy_statement.csv"
    csv_path.write_text(
        "Date,Description,Amount\n"
        '2026-02-01,Client Deposit,"$1,250.50"\n'
        "\n"
        '2026-02-02,Local Expense,"-₹420.00"\n'
        "2026-02-03,Zero Adjustment,0.00\n"
        "not-a-date,Malformed Date Row,55.00\n",
        encoding="utf-8",
    )

    res = import_bank_csv(csv_path, chk.account_id, exp.account_id, inc.account_id, eng)
    assert res["imported_count"] == 2
    assert res["skipped_rows"] >= 2
    assert len(res["errors"]) == 1
    assert "Unrecognized date format" in res["errors"][0]

    st = eng.generate_statements("2026-02-28")
    assert st.is_trial_balanced is True
    assert st.total_income == Decimal("1250.50")
    assert st.total_expenses == Decimal("420.00")


def test_encrypted_vault_tamper_wrong_passphrase_and_bad_header(
    ledger_stack: LedgerStack, tmp_path: Path
) -> None:
    db = ledger_stack.db
    eng = ledger_stack.accounting

    chk = db.create_account(Account(None, "1010", "Assets:Checking", AccountType.ASSET))
    eq = db.create_account(Account(None, "3000", "Equity:Opening", AccountType.EQUITY))
    assert chk.account_id and eq.account_id
    eng.validate_and_post_entry(
        "2026-01-01",
        "Initial Capital",
        [
            Posting(account_id=chk.account_id, debit=Decimal("9876.54")),
            Posting(account_id=eq.account_id, credit=Decimal("9876.54")),
        ],
    )

    vault_path = tmp_path / "secure.vault"
    create_encrypted_backup(ledger_stack.db_path, vault_path, "CorrectHorseBattery!", iterations=10_000)

    # 1. Valid restore matches exact Decimal balance
    restored_path = tmp_path / "restored.db"
    restore_encrypted_backup(vault_path, restored_path, "CorrectHorseBattery!")
    rdb = LedgerDatabase(restored_path)
    try:
        entries = rdb.list_journal_entries()
        assert len(entries) == 1
        assert entries[0].postings[0].debit == Decimal("9876.54")
    finally:
        rdb.close()

    # 2. Wrong passphrase leaves existing target DB untouched
    sentinel_db = tmp_path / "untouched.db"
    sentinel_db.write_bytes(b"SENTINEL_DB_BYTES")
    with pytest.raises(ValueError, match="Invalid passphrase or corrupted vault backup"):
        restore_encrypted_backup(vault_path, sentinel_db, "WrongPassphrase!")
    assert sentinel_db.read_bytes() == b"SENTINEL_DB_BYTES"

    # 3. 1-byte ciphertext tamper rejected cleanly
    raw_bytes = bytearray(vault_path.read_bytes())
    raw_bytes[-5] ^= 0xFF
    tampered_path = tmp_path / "tampered.vault"
    tampered_path.write_bytes(bytes(raw_bytes))
    with pytest.raises(ValueError, match="Invalid passphrase or corrupted vault backup"):
        restore_encrypted_backup(tampered_path, tmp_path / "out1.db", "CorrectHorseBattery!")

    # 4. Bad magic header rejected cleanly
    bad_hdr = tmp_path / "bad_header.vault"
    bad_hdr.write_bytes(b"BAD00" + b"\x00" * 64)
    with pytest.raises(ValueError, match="missing POAV1 header"):
        restore_encrypted_backup(bad_hdr, tmp_path / "out2.db", "CorrectHorseBattery!")
