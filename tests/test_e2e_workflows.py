"""Full-stack End-to-End (E2E) GUI-to-SQLite workflow tests for PersonalAccountingApp."""

from __future__ import annotations

import csv
import gc
import json
import os
from decimal import Decimal
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog

import pytest

from src.core.report_exporter import import_bank_csv
from src.gui.app import PersonalAccountingApp
from src.utils.config import load_config


def _boot_isolated_app(tmp_path: Path) -> PersonalAccountingApp:
    cfg = load_config(override_dir=tmp_path)
    app = PersonalAccountingApp(config=cfg)
    app.withdraw()
    app.update_idletasks()
    return app


def test_e2e_app_boot_and_clean_windows_sqlite_shutdown(tmp_path: Path) -> None:
    app = _boot_isolated_app(tmp_path)
    db_path = app.config_obj.db_path
    try:
        assert app.toolbar is not None
        assert app.kpi_strip is not None
        assert app.wealth_charts is not None
        assert app.ledger_tabs is not None
        assert db_path.exists()
        app.update()
    finally:
        app._on_close()
        gc.collect()

    # On Windows, os.remove() fails with PermissionError if SQLite WAL handles were leaked
    os.remove(db_path)
    assert not db_path.exists()


def test_e2e_seed_demo_ledger_full_studio_sync(tmp_path: Path) -> None:
    app = _boot_isolated_app(tmp_path)
    try:
        app._on_seed_demo()
        app.update()

        # KPI Strip shows positive Net Worth and BALANCED Trial Balance
        nw_text = app.kpi_strip.card_net_worth._value_lbl.cget("text")
        assert nw_text.startswith("$") and nw_text != "$0.00"
        assert "BALANCED" in app.kpi_strip.card_trial_balance._value_lbl.cget("text")

        # WealthCharts drew both charts
        assert len(app.wealth_charts.net_worth_canvas.find_all()) > 5
        assert len(app.wealth_charts.allocation_canvas.find_all()) > 5

        # All 5 tabs populated accurately
        assert len(app.ledger_tabs.register_tree.get_children()) >= 40
        assert len(app.ledger_tabs.accounts_tree.get_children()) == 18
        assert len(app.ledger_tabs.stmt_tree.get_children()) >= 10
        assert len(app.ledger_tabs.fx_tree.get_children()) == 12
        assert len(app.ledger_tabs.fx_delta_tree.get_children()) == 2
        assert len(app.ledger_tabs.assets_tree.get_children()) == 2
        assert len(app.ledger_tabs.sched_tree.get_children()) >= 36
    finally:
        app._on_close()
        gc.collect()


def test_e2e_live_base_currency_switching_usd_to_eur_and_inr(tmp_path: Path) -> None:
    app = _boot_isolated_app(tmp_path)
    try:
        app._on_seed_demo()
        app.update()

        for target_curr, expected_sym in (("EUR", "€"), ("INR", "₹")):
            app.toolbar.currency_var.set(target_curr)
            app.toolbar._handle_currency_selected()
            app.update()

            assert app.base_currency == target_curr
            assert app.db.get_setting("base_currency") == target_curr
            assert expected_sym in app.kpi_strip.card_net_worth._value_lbl.cget("text")
            assert "BALANCED" in app.kpi_strip.card_trial_balance._value_lbl.cget("text")
            assert "EQUATION VERIFIED" in app.ledger_tabs.stmt_footer_lbl.cget("text")
    finally:
        app._on_close()
        gc.collect()


def test_e2e_multisplit_journal_post_and_depreciation_flow(tmp_path: Path) -> None:
    app = _boot_isolated_app(tmp_path)
    try:
        app._on_seed_demo()
        app.update()

        initial_entries = len(app.db.list_journal_entries())
        tabs = app.ledger_tabs

        # Post a 3-split balanced journal entry via Tab 1
        tabs._add_split_row()
        tabs.je_date_var.set("2026-04-29")
        tabs.je_desc_var.set("Bonus Payroll Split")
        tabs.je_ref_var.set("BONUS-04")
        tabs._split_rows[0]["acct_var"].set("1010 | Assets:Bank:Checking (USD)")
        tabs._split_rows[0]["dr_var"].set("1500.00")
        tabs._split_rows[1]["acct_var"].set("5040 | Expenses:Income Tax Withheld (USD)")
        tabs._split_rows[1]["dr_var"].set("500.00")
        tabs._split_rows[2]["acct_var"].set("4010 | Income:Salary (USD)")
        tabs._split_rows[2]["cr_var"].set("2000.00")
        tabs._submit_journal_entry()
        app.update()

        assert len(app.db.list_journal_entries()) == initial_entries + 1
        assert "BALANCED" in app.kpi_strip.card_trial_balance._value_lbl.cget("text")

        # Post next depreciation period on the first demo asset via Tab 5
        assets_before = app.db.list_assets()
        first_asset = assets_before[0]
        assert first_asset.asset_id is not None
        prev_months = first_asset.months_posted
        prev_accum = first_asset.accumulated_depreciation

        first_iid = tabs.assets_tree.get_children()[0]
        tabs.assets_tree.selection_set(first_iid)
        tabs._handle_post_next_depreciation()
        app.update()

        updated_asset = app.db.get_asset(first_asset.asset_id)
        assert updated_asset is not None
        assert updated_asset.months_posted == prev_months + 1
        assert updated_asset.accumulated_depreciation > prev_accum
        assert "BALANCED" in app.kpi_strip.card_trial_balance._value_lbl.cget("text")
    finally:
        app._on_close()
        gc.collect()


def test_e2e_csv_import_exports_and_encrypted_vault_restore_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = _boot_isolated_app(tmp_path)
    try:
        app._on_seed_demo()
        app.update()

        # 1. Import 3-row Bank CSV into Checking
        chk = app.db.get_account_by_code("1010")
        exp = app.db.get_account_by_code("5020")
        inc = app.db.get_account_by_code("4030")
        assert chk and exp and inc and chk.account_id and exp.account_id and inc.account_id

        bank_csv = tmp_path / "e2e_bank.csv"
        bank_csv.write_text(
            "Date,Description,Amount\n"
            "2026-04-28,Bookstore,-45.00\n"
            "2026-04-29,Coffee Roasters,-14.25\n"
            "2026-04-30,Cashback Reward,$30.00\n",
            encoding="utf-8",
        )
        entries_before_csv = len(app.db.list_journal_entries())
        imp = import_bank_csv(bank_csv, chk.account_id, exp.account_id, inc.account_id, app.accounting_engine)
        assert imp["imported_count"] == 3
        app.refresh_all()
        assert len(app.db.list_journal_entries()) == entries_before_csv + 3

        # Capture pre-backup ground truth
        pre_statements = app.accounting_engine.generate_statements(as_of_date="2026-04-30", base_currency="USD")
        pre_entry_count = len(app.db.list_journal_entries())

        # Suppress info dialogs during automated export/backup/restore
        monkeypatch.setattr(messagebox, "showinfo", lambda *a, **kw: None)

        # 2. Export General Ledger CSV & Statements JSON through GUI callbacks
        gl_out = tmp_path / "e2e_gl.csv"
        monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **kw: str(gl_out))
        app._on_export_ledger_csv()
        with gl_out.open("r", encoding="utf-8-sig") as f:
            gl_rows = list(csv.DictReader(f))
        assert len(gl_rows) >= 60
        assert "Base_Debit" in gl_rows[0]

        json_out = tmp_path / "e2e_statements.json"
        monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **kw: str(json_out))
        app._on_export_statements_json()
        parsed_json = json.loads(json_out.read_text(encoding="utf-8"))
        assert Decimal(parsed_json["financial_statements"]["net_worth"]) == pre_statements.net_worth

        # 3. Encrypted .vault backup -> mutate live DB -> restore -> verify identical state
        vault_out = tmp_path / "e2e_backup.vault"
        monkeypatch.setattr(simpledialog, "askstring", lambda *a, **kw: "E2E-Vault-Secret!99")
        monkeypatch.setattr(filedialog, "asksaveasfilename", lambda **kw: str(vault_out))
        app._on_encrypted_backup()
        assert vault_out.exists()

        # Mutate live ledger (clear everything)
        app.db.clear_all_data()
        app.refresh_all()
        assert len(app.db.list_journal_entries()) == 0
        assert app.kpi_strip.card_net_worth._value_lbl.cget("text") == "$0.00"

        # Restore from encrypted .vault
        monkeypatch.setattr(filedialog, "askopenfilename", lambda **kw: str(vault_out))
        monkeypatch.setattr(simpledialog, "askstring", lambda *a, **kw: "E2E-Vault-Secret!99")
        monkeypatch.setattr(messagebox, "askyesno", lambda *a, **kw: True)
        app._on_restore_vault()
        app.update()

        post_statements = app.accounting_engine.generate_statements(as_of_date="2026-04-30", base_currency="USD")
        assert len(app.db.list_journal_entries()) == pre_entry_count
        assert post_statements.net_worth == pre_statements.net_worth
        assert post_statements.total_assets == pre_statements.total_assets
        assert "BALANCED" in app.kpi_strip.card_trial_balance._value_lbl.cget("text")
    finally:
        app._on_close()
        gc.collect()
