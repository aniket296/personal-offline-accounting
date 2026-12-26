"""Unit tests for offline multi-currency FX resolution and automated asset depreciation."""

from __future__ import annotations

from decimal import Decimal

import pytest

from src.models.accounting_models import Account, AccountType, DepreciationMethod, Posting
from tests.conftest import LedgerStack


def test_fx_direct_inverse_cross_and_historical_lookup(ledger_stack: LedgerStack) -> None:
    fx = ledger_stack.fx

    fx.set_rate("EUR", "USD", Decimal("1.080000"), "2026-01-01")
    fx.set_rate("EUR", "USD", Decimal("1.120000"), "2026-03-01")
    fx.set_rate("INR", "USD", Decimal("0.012000"), "2026-01-01")

    # Identity rate
    assert fx.get_rate("USD", "USD", "2026-02-01") == Decimal("1.000000")

    # Historical date lookup picks latest rate <= as_of_date
    assert fx.get_rate("EUR", "USD", "2026-02-15") == Decimal("1.080000")
    assert fx.get_rate("EUR", "USD", "2026-03-15") == Decimal("1.120000")

    # Inverse rate (USD -> EUR)
    usd_to_eur = fx.get_rate("USD", "EUR", "2026-02-15")
    assert usd_to_eur == Decimal("0.925926")

    # Cross-rate via USD pivot (EUR -> INR = (EUR->USD) * (USD->INR))
    eur_to_inr = fx.get_rate("EUR", "INR", "2026-02-15")
    assert eur_to_inr == Decimal("90.000000")

    # Convert helper
    converted, used = fx.convert(Decimal("1000.00"), "EUR", "USD", "2026-03-15")
    assert converted == Decimal("1120.00")
    assert used == Decimal("1.120000")

    # Missing currency pair raises ValueError
    with pytest.raises(ValueError, match="No offline FX rate path"):
        fx.get_rate("JPY", "USD", "2026-03-15")


def test_unrealized_fx_delta_computation(ledger_stack: LedgerStack) -> None:
    db = ledger_stack.db
    fx = ledger_stack.fx
    eng = ledger_stack.accounting

    fx.set_rate("EUR", "USD", Decimal("1.080000"), "2026-01-01")
    fx.set_rate("EUR", "USD", Decimal("1.150000"), "2026-03-01")

    eur_acct = db.create_account(Account(None, "1030", "Assets:EUR Brokerage", AccountType.ASSET, "EUR"))
    eq_acct = db.create_account(Account(None, "3000", "Equity:Opening", AccountType.EQUITY, "USD"))

    eng.validate_and_post_entry(
        "2026-01-05",
        "Deposit EUR",
        [
            Posting(account_id=eur_acct.account_id or 0, currency="EUR", debit=Decimal("10000.00")),
            Posting(account_id=eq_acct.account_id or 0, currency="USD", credit=Decimal("10800.00")),
        ],
    )

    delta = fx.compute_unrealized_fx_delta(eur_acct.account_id or 0, "2026-03-15", "USD")
    assert delta["native_balance"] == Decimal("10000.00")
    assert delta["historical_base"] == Decimal("10800.00")
    assert delta["current_base"] == Decimal("11500.00")
    assert delta["unrealized_gain_loss"] == Decimal("700.00")

    # Statements also revalue and remain strictly balanced
    st = eng.generate_statements(as_of_date="2026-03-15", base_currency="USD")
    assert st.is_trial_balanced is True
    assert st.total_assets == Decimal("11500.00")
    assert st.total_assets == st.total_liabilities + st.total_equity + st.net_income


def test_straight_line_and_declining_balance_schedules_converge_to_salvage(
    ledger_stack: LedgerStack,
) -> None:
    db = ledger_stack.db
    dep = ledger_stack.depreciation

    a_equip = db.create_account(Account(None, "1510", "Assets:Equipment", AccountType.ASSET))
    a_accum = db.create_account(Account(None, "1590", "Assets:Accum Depr", AccountType.ASSET, is_contra=True))
    a_exp = db.create_account(Account(None, "5090", "Expenses:Depr", AccountType.EXPENSE))

    # Straight-Line (non-divisible monthly amount to test final-period penny adjustment)
    sl_asset = dep.register_asset(
        name="Studio Monitor",
        purchase_date="2026-01-01",
        cost=Decimal("1000.00"),
        salvage_value=Decimal("100.00"),
        useful_life_months=7,
        method=DepreciationMethod.STRAIGHT_LINE,
        asset_account_id=a_equip.account_id or 0,
        accum_depr_account_id=a_accum.account_id or 0,
        depr_expense_account_id=a_exp.account_id or 0,
    )
    sl_sched = dep.build_schedule(sl_asset)
    assert len(sl_sched) == 7
    assert sl_sched[-1].ending_book_value == Decimal("100.00")
    assert sl_sched[-1].accumulated_depreciation == Decimal("900.00")

    # Declining-Balance
    db_asset = dep.register_asset(
        name="Delivery Van",
        purchase_date="2026-01-01",
        cost=Decimal("20000.00"),
        salvage_value=Decimal("4000.00"),
        useful_life_months=24,
        method=DepreciationMethod.DECLINING_BALANCE,
        annual_rate_pct=Decimal("25.00"),
        asset_account_id=a_equip.account_id or 0,
        accum_depr_account_id=a_accum.account_id or 0,
        depr_expense_account_id=a_exp.account_id or 0,
    )
    db_sched = dep.build_schedule(db_asset)
    assert len(db_sched) == 24
    assert db_sched[0].depreciation_amount > db_sched[1].depreciation_amount
    assert all(row.ending_book_value >= Decimal("4000.00") for row in db_sched)
    assert db_sched[-1].ending_book_value == Decimal("4000.00")


def test_post_depreciation_and_duplicate_period_protection(ledger_stack: LedgerStack) -> None:
    db = ledger_stack.db
    dep = ledger_stack.depreciation
    eng = ledger_stack.accounting

    a_equip = db.create_account(Account(None, "1510", "Assets:Equipment", AccountType.ASSET))
    a_accum = db.create_account(Account(None, "1590", "Assets:Accum Depr", AccountType.ASSET, is_contra=True))
    a_exp = db.create_account(Account(None, "5090", "Expenses:Depr", AccountType.EXPENSE))

    asset = dep.register_asset(
        name="Short-Life Camera",
        purchase_date="2026-01-01",
        cost=Decimal("600.00"),
        salvage_value=Decimal("0.00"),
        useful_life_months=2,
        method=DepreciationMethod.STRAIGHT_LINE,
        asset_account_id=a_equip.account_id or 0,
        accum_depr_account_id=a_accum.account_id or 0,
        depr_expense_account_id=a_exp.account_id or 0,
    )
    assert asset.asset_id is not None

    e1, u1 = dep.post_next_depreciation_period(asset.asset_id, eng)
    assert e1.is_balanced
    assert e1.reference == f"DEPR-ASSET-{asset.asset_id}-P1"
    assert u1.months_posted == 1
    assert u1.net_book_value == Decimal("300.00")

    e2, u2 = dep.post_next_depreciation_period(asset.asset_id, eng)
    assert e2.is_balanced
    assert u2.months_posted == 2
    assert u2.net_book_value == Decimal("0.00")

    # Attempting to post a 3rd period must raise ValueError
    with pytest.raises(ValueError, match="already fully depreciated"):
        dep.post_next_depreciation_period(asset.asset_id, eng)
