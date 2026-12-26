"""Automated Tkinter/TTK component tests for Toolbar, KPI Strip, Wealth Charts, and 5-Tab Workspace."""

from __future__ import annotations

import gc
import tkinter as tk
from decimal import Decimal
from tkinter import messagebox, ttk
from typing import Any

import pytest

from src.gui import styles
from src.gui.components.kpi_strip import WealthKpiStrip
from src.gui.components.ledger_tabs import LedgerTabsWorkspace
from src.gui.components.toolbar import StudioToolbar
from src.gui.components.wealth_charts import WealthChartsPanel
from src.models.accounting_models import (
    Account,
    AccountType,
    DepreciableAsset,
    DepreciationMethod,
    DepreciationPeriod,
    FinancialStatements,
    FxRate,
    JournalEntry,
    Posting,
    TrialBalanceRow,
)


def _find_buttons(widget: tk.Widget) -> list[ttk.Button]:
    found: list[ttk.Button] = []
    for child in widget.winfo_children():
        if isinstance(child, ttk.Button):
            found.append(child)
        found.extend(_find_buttons(child))
    return found


def _make_statements(
    net_worth: Decimal = Decimal("0.00"),
    assets: Decimal = Decimal("0.00"),
    liabilities: Decimal = Decimal("0.00"),
    equity: Decimal = Decimal("0.00"),
    income: Decimal = Decimal("0.00"),
    expenses: Decimal = Decimal("0.00"),
    is_balanced: bool = True,
    currency: str = "USD",
    monthly: list[tuple[str, Decimal]] | None = None,
    breakdown: dict[str, Decimal] | None = None,
    trial_rows: list[TrialBalanceRow] | None = None,
) -> FinancialStatements:
    tb = trial_rows or []
    total_dr = sum((r.base_debit for r in tb), Decimal("0.00"))
    total_cr = sum((r.base_credit for r in tb), Decimal("0.00"))
    if not is_balanced and total_dr == total_cr:
        total_dr += Decimal("10.00")
    return FinancialStatements(
        as_of_date="2026-04-30",
        base_currency=currency,
        trial_balance=tb,
        total_trial_debits=total_dr,
        total_trial_credits=total_cr,
        is_trial_balanced=is_balanced,
        total_assets=assets,
        total_liabilities=liabilities,
        total_equity=equity,
        total_income=income,
        total_expenses=expenses,
        net_income=income - expenses,
        net_worth=net_worth,
        asset_breakdown=breakdown or {},
        monthly_net_worth=monthly or [],
    )


# ======================================================================
# 2.1 Toolbar & Wealth KPI Strip
# ======================================================================
def test_toolbar_renders_all_controls_and_invokes_callbacks() -> None:
    root = tk.Tk()
    root.withdraw()
    try:
        styles.apply_obsidian_brass_theme(root)
        calls: list[str] = []

        toolbar = StudioToolbar(
            root,
            initial_currency="USD",
            on_seed_demo=lambda: calls.append("seed"),
            on_currency_change=lambda c: calls.append(f"curr:{c}"),
            on_import_csv=lambda: calls.append("import_csv"),
            on_encrypted_backup=lambda: calls.append("backup"),
            on_restore_vault=lambda: calls.append("restore"),
            on_export_ledger_csv=lambda: calls.append("ledger_csv"),
            on_export_statements_json=lambda: calls.append("stmt_json"),
        )
        toolbar.pack(fill=tk.X)
        root.update_idletasks()

        buttons = _find_buttons(toolbar)
        assert len(buttons) == 6
        for btn in buttons:
            btn.invoke()

        toolbar.currency_var.set("EUR")
        toolbar._handle_currency_selected()

        assert set(calls) == {
            "seed",
            "import_csv",
            "backup",
            "restore",
            "ledger_csv",
            "stmt_json",
            "curr:EUR",
        }
    finally:
        root.destroy()
        gc.collect()


def test_kpi_strip_updates_across_empty_positive_negative_and_imbalance_states() -> None:
    root = tk.Tk()
    root.withdraw()
    try:
        styles.apply_obsidian_brass_theme(root)
        kpi = WealthKpiStrip(root)
        kpi.pack(fill=tk.X)
        root.update_idletasks()

        # 1. Empty state
        kpi.update_from_statements(_make_statements())
        assert kpi.card_net_worth._value_lbl.cget("text") == "$0.00"
        assert "BALANCED" in kpi.card_trial_balance._value_lbl.cget("text")

        # 2. Positive net worth & positive income
        kpi.update_from_statements(
            _make_statements(
                net_worth=Decimal("45000.00"),
                assets=Decimal("50000.00"),
                liabilities=Decimal("5000.00"),
                equity=Decimal("40000.00"),
                income=Decimal("8000.00"),
                expenses=Decimal("3000.00"),
                is_balanced=True,
                breakdown={"Assets:Checking": Decimal("50000.00")},
            )
        )
        assert kpi.card_net_worth._value_lbl.cget("text") == "$45,000.00"
        assert kpi.card_net_income._value_lbl.cget("fg") == styles.ACCENT_EMERALD

        # 3. Negative net worth / negative net income
        kpi.update_from_statements(
            _make_statements(
                net_worth=Decimal("-2500.00"),
                assets=Decimal("1500.00"),
                liabilities=Decimal("4000.00"),
                equity=Decimal("0.00"),
                income=Decimal("500.00"),
                expenses=Decimal("3000.00"),
                is_balanced=True,
            )
        )
        assert kpi.card_net_worth._value_lbl.cget("text") == "-$2,500.00"
        assert kpi.card_net_income._value_lbl.cget("fg") == styles.ACCENT_ROSE

        # 4. Out-of-balance alert
        kpi.update_from_statements(_make_statements(is_balanced=False))
        assert "IMBALANCE" in kpi.card_trial_balance._value_lbl.cget("text")
        assert kpi.card_trial_balance._value_lbl.cget("fg") == styles.ACCENT_ROSE
        root.update_idletasks()
    finally:
        root.destroy()
        gc.collect()


# ======================================================================
# 2.2 Pure-Tkinter Net Worth & Asset Allocation Canvas Charts
# ======================================================================
def test_wealth_charts_render_all_edge_cases_and_resize_events() -> None:
    root = tk.Tk()
    root.withdraw()
    try:
        styles.apply_obsidian_brass_theme(root)
        charts = WealthChartsPanel(root, height=220)
        charts.pack(fill=tk.BOTH, expand=True)
        root.update_idletasks()

        scenarios = [
            # 1. Empty series
            ([], {}),
            # 2. Single-month point
            ([("2026-01", Decimal("5000.00"))], {"Assets:Checking": Decimal("5000.00")}),
            # 3. Flat equal-value series
            (
                [("2026-01", Decimal("1200.00")), ("2026-02", Decimal("1200.00"))],
                {"Assets:Checking": Decimal("1200.00")},
            ),
            # 4. Negative-to-positive series
            (
                [
                    ("2026-01", Decimal("-2500.00")),
                    ("2026-02", Decimal("0.00")),
                    ("2026-03", Decimal("4000.00")),
                ],
                {
                    "Assets:Bank:Checking": Decimal("2500.00"),
                    "Assets:Investments:Brokerage": Decimal("1500.00"),
                },
            ),
        ]

        for monthly, breakdown in scenarios:
            charts.update_from_statements(_make_statements(monthly=monthly, breakdown=breakdown))
            assert len(charts.net_worth_canvas.find_all()) > 0
            assert len(charts.allocation_canvas.find_all()) > 0

        # Simulate extreme narrow (width=1) and wide (width=900, height=220) <Configure> resize events
        for w, h in ((1, 220), (900, 220)):
            charts.net_worth_canvas.configure(width=w, height=h)
            charts.allocation_canvas.configure(width=w, height=h)
            root.update_idletasks()
            charts._draw_net_worth_chart()
            charts._draw_allocation_chart()
            assert len(charts.net_worth_canvas.find_all()) > 0
            assert len(charts.allocation_canvas.find_all()) > 0
    finally:
        root.destroy()
        gc.collect()


# ======================================================================
# 2.3 5-Tab Personal Ledger Workspace
# ======================================================================
def test_ledger_tabs_all_five_tabs_interactions_and_callbacks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root = tk.Tk()
    root.withdraw()
    try:
        styles.apply_obsidian_brass_theme(root)
        events: dict[str, list[Any]] = {
            "post": [],
            "delete": [],
            "create_acct": [],
            "save_fx": [],
            "register_asset": [],
            "post_depr": [],
        }

        accounts = [
            Account(1, "1010", "Assets:Checking", AccountType.ASSET, "USD"),
            Account(2, "1590", "Assets:Accumulated Depreciation", AccountType.ASSET, "USD", is_contra=True),
            Account(3, "2010", "Liabilities:Credit Card", AccountType.LIABILITY, "USD"),
            Account(4, "3000", "Equity:Opening", AccountType.EQUITY, "USD"),
            Account(5, "4010", "Income:Salary", AccountType.INCOME, "USD"),
            Account(6, "5090", "Expenses:Depreciation", AccountType.EXPENSE, "USD"),
        ]
        tb_rows = [
            TrialBalanceRow(1, "1010", "Assets:Checking", AccountType.ASSET, "USD", Decimal("1000.00"), Decimal("1000.00"), Decimal("0.00"), Decimal("1000.00")),
            TrialBalanceRow(2, "1590", "Assets:Accumulated Depreciation", AccountType.ASSET, "USD", Decimal("100.00"), Decimal("0.00"), Decimal("100.00"), Decimal("100.00")),
            TrialBalanceRow(4, "3000", "Equity:Opening", AccountType.EQUITY, "USD", Decimal("1000.00"), Decimal("0.00"), Decimal("1000.00"), Decimal("1000.00")),
            TrialBalanceRow(6, "5090", "Expenses:Depreciation", AccountType.EXPENSE, "USD", Decimal("100.00"), Decimal("100.00"), Decimal("0.00"), Decimal("100.00")),
        ]
        st = _make_statements(
            net_worth=Decimal("900.00"),
            assets=Decimal("900.00"),
            liabilities=Decimal("0.00"),
            equity=Decimal("1000.00"),
            income=Decimal("0.00"),
            expenses=Decimal("100.00"),
            is_balanced=True,
            trial_rows=tb_rows,
        )
        entries = [
            JournalEntry(
                10,
                "2026-01-01",
                "Opening Deposit",
                "REF-10",
                [
                    Posting(1, 10, 1, "Assets:Checking", "USD", Decimal("1000.00"), Decimal("0.00"), Decimal("1.000000"), Decimal("1000.00"), Decimal("0.00")),
                    Posting(2, 10, 4, "Equity:Opening", "USD", Decimal("0.00"), Decimal("1000.00"), Decimal("1.000000"), Decimal("0.00"), Decimal("1000.00")),
                ],
            )
        ]
        fx_rates = [FxRate(1, "EUR", "USD", Decimal("1.100000"), "2026-01-01")]
        unrealized = [
            {
                "account_name": "Assets:EUR Brokerage",
                "currency": "EUR",
                "native_balance": Decimal("1000.00"),
                "historical_base": Decimal("1100.00"),
                "current_base": Decimal("1150.00"),
                "unrealized_gain_loss": Decimal("50.00"),
            }
        ]
        assets = [
            DepreciableAsset(
                1,
                "Workstation Laptop",
                "2026-01-01",
                Decimal("3000.00"),
                Decimal("300.00"),
                36,
                DepreciationMethod.STRAIGHT_LINE,
                asset_account_id=1,
                accum_depr_account_id=2,
                depr_expense_account_id=6,
                months_posted=1,
                accumulated_depreciation=Decimal("75.00"),
            )
        ]
        schedule = [
            DepreciationPeriod(1, "2026-02-01", Decimal("75.00"), Decimal("75.00"), Decimal("2925.00"), posted=True),
            DepreciationPeriod(2, "2026-03-01", Decimal("75.00"), Decimal("150.00"), Decimal("2850.00"), posted=False),
        ]

        tabs = LedgerTabsWorkspace(
            root,
            on_post_entry=lambda d, desc, ref, ps: events["post"].append((d, desc, ref, ps)),
            on_delete_entry=lambda eid: events["delete"].append(eid),
            on_create_account=lambda c, n, t, curr, contra: events["create_acct"].append((c, n, t, curr, contra)),
            on_refresh_statements=lambda s, e: st,
            on_save_fx_rate=lambda f, t, r, dt: events["save_fx"].append((f, t, r, dt)),
            on_register_asset=lambda p: events["register_asset"].append(p),
            on_post_depreciation=lambda aid: events["post_depr"].append(aid),
            on_get_asset_schedule=lambda aid: schedule,
        )
        tabs.pack(fill=tk.BOTH, expand=True)
        tabs.refresh_data(accounts, entries, st, fx_rates, unrealized, assets)
        root.update_idletasks()

        # Tab 1: Add 3rd split, test unbalanced vs balanced live indicator, post, search & delete
        tabs._add_split_row()
        assert len(tabs._split_rows) == 3

        tabs.je_date_var.set("2026-02-01")
        tabs.je_desc_var.set("3-Split Salary")
        tabs.je_ref_var.set("PAY-02")
        tabs._split_rows[0]["acct_var"].set("1010 | Assets:Checking (USD)")
        tabs._split_rows[0]["dr_var"].set("800.00")
        tabs._split_rows[1]["acct_var"].set("5090 | Expenses:Depreciation (USD)")
        tabs._split_rows[1]["dr_var"].set("100.00")
        tabs._split_rows[2]["acct_var"].set("4010 | Income:Salary (USD)")
        tabs._split_rows[2]["cr_var"].set("850.00")
        assert "OUT OF BALANCE" in tabs.je_balance_lbl.cget("text")

        tabs._split_rows[2]["cr_var"].set("900.00")
        assert "BALANCED" in tabs.je_balance_lbl.cget("text")

        tabs._submit_journal_entry()
        assert len(events["post"]) == 1
        assert len(events["post"][0][3]) == 3

        # Search register & delete selected entry
        tabs.je_search_var.set("Opening")
        assert len(tabs.register_tree.get_children()) == 2
        tabs.je_search_var.set("NoSuchEntry")
        assert len(tabs.register_tree.get_children()) == 0
        tabs.je_search_var.set("")
        first_row = tabs.register_tree.get_children()[0]
        tabs.register_tree.selection_set(first_row)
        monkeypatch.setattr(messagebox, "askyesno", lambda *a, **kw: True)
        tabs._handle_delete_selected_entry()
        assert events["delete"] == [10]

        # Tab 2: Chart of Accounts (all 5 types + contra rendered, create callback)
        assert len(tabs.accounts_tree.get_children()) == 6
        tabs.acct_code_var.set("1050")
        tabs.acct_name_var.set("Assets:Cash")
        tabs.acct_type_var.set("Asset")
        tabs.acct_curr_var.set("USD")
        tabs.acct_contra_var.set(False)
        tabs._submit_account()
        assert events["create_acct"] == [("1050", "Assets:Cash", AccountType.ASSET, "USD", False)]

        # Tab 3: Switch between Balance Sheet, Income Statement (P&L), and Trial Balance
        for mode in ("Balance Sheet", "Income Statement (P&L)", "Trial Balance"):
            tabs.stmt_type_var.set(mode)
            tabs._render_statement_view()
            assert len(tabs.stmt_tree.get_children()) > 0
        assert "EQUATION VERIFIED" in tabs.stmt_footer_lbl.cget("text")

        # Tab 4: FX Rates & Unrealized FX Gain/Loss
        assert len(tabs.fx_tree.get_children()) == 1
        assert len(tabs.fx_delta_tree.get_children()) == 1
        tabs.fx_from_var.set("GBP")
        tabs.fx_to_var.set("USD")
        tabs.fx_rate_var.set("1.280000")
        tabs.fx_date_var.set("2026-04-01")
        tabs._submit_fx_rate()
        assert events["save_fx"] == [("GBP", "USD", "1.280000", "2026-04-01")]

        # Tab 5: Asset Depreciation Studio (schedule preview, register & post callbacks)
        assert len(tabs.assets_tree.get_children()) == 1
        assert len(tabs.sched_tree.get_children()) == 2
        tabs._handle_post_next_depreciation()
        assert events["post_depr"] == [1]

        tabs.dep_name_var.set("Studio Desk")
        tabs.dep_date_var.set("2026-02-01")
        tabs.dep_cost_var.set("1200.00")
        tabs.dep_salvage_var.set("100.00")
        tabs.dep_months_var.set("24")
        tabs._submit_asset()
        assert len(events["register_asset"]) == 1
        assert events["register_asset"][0]["name"] == "Studio Desk"
    finally:
        root.destroy()
        gc.collect()
