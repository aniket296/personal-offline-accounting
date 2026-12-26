"""Main Tkinter Personal Offline Double-Entry Accounting Studio coordinator."""

from __future__ import annotations

import queue
import sys
import tkinter as tk
from datetime import date
from decimal import Decimal
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Any, Optional

from src.core.accounting_engine import DoubleEntryAccountingEngine
from src.core.currency_engine import CurrencyEngine
from src.core.demo_seeder import seed_demo_ledger
from src.core.depreciation_engine import DepreciationEngine
from src.core.ledger_db import LedgerDatabase
from src.core.report_exporter import (
    create_encrypted_backup,
    export_general_ledger_csv,
    export_statements_json,
    import_bank_csv,
    restore_encrypted_backup,
)
from src.gui import styles
from src.gui.components.kpi_strip import WealthKpiStrip
from src.gui.components.ledger_tabs import LedgerTabsWorkspace
from src.gui.components.toolbar import StudioToolbar
from src.gui.components.wealth_charts import WealthChartsPanel
from src.models.accounting_models import (
    Account,
    AccountType,
    DepreciationPeriod,
    FinancialStatements,
    Posting,
)
from src.utils.config import AppConfig, load_config
from src.utils.logger import get_status_queue, setup_logger


def _resolve_icon_path() -> Optional[Path]:
    """Locate assets/app_icon.ico in both source and PyInstaller frozen environments."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS) / "assets" / "app_icon.ico")
    project_root = Path(__file__).resolve().parent.parent.parent
    candidates.append(project_root / "assets" / "app_icon.ico")
    for path in candidates:
        if path.exists():
            return path
    return None


class BankCsvAccountPickerDialog(tk.Toplevel):
    """Modal dialog to map Bank, Default Expense, and Default Income accounts for CSV import."""

    def __init__(self, parent: tk.Widget, accounts: list[Account]) -> None:
        super().__init__(parent)
        self.title("Map Accounts for Bank CSV Import")
        self.configure(bg=styles.BG_SURFACE)
        self.resizable(False, False)
        self.transient(parent)
        self.grab_set()

        self.result: Optional[tuple[int, int, int]] = None
        self._label_to_id = {f"{a.code} | {a.name} ({a.currency})": (a.account_id or 0) for a in accounts}

        asset_opts = [f"{a.code} | {a.name} ({a.currency})" for a in accounts if a.account_type == AccountType.ASSET and not a.is_contra]
        exp_opts = [f"{a.code} | {a.name} ({a.currency})" for a in accounts if a.account_type == AccountType.EXPENSE]
        inc_opts = [f"{a.code} | {a.name} ({a.currency})" for a in accounts if a.account_type == AccountType.INCOME]

        body = tk.Frame(self, bg=styles.BG_SURFACE, padx=16, pady=14)
        body.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            body,
            text="Select target accounts for CSV inflows and outflows:",
            bg=styles.BG_SURFACE,
            fg=styles.ACCENT_BRASS,
            font=styles.FONT_SUBTITLE,
        ).pack(anchor="w", pady=(0, 10))

        self.bank_var = tk.StringVar(value=asset_opts[0] if asset_opts else "")
        self.exp_var = tk.StringVar(value=exp_opts[0] if exp_opts else "")
        self.inc_var = tk.StringVar(value=inc_opts[0] if inc_opts else "")

        for lbl, var, opts in (
            ("Bank / Asset Account:", self.bank_var, asset_opts or list(self._label_to_id.keys())),
            ("Default Expense Account (Outflows):", self.exp_var, exp_opts or list(self._label_to_id.keys())),
            ("Default Income Account (Inflows):", self.inc_var, inc_opts or list(self._label_to_id.keys())),
        ):
            tk.Label(body, text=lbl, bg=styles.BG_SURFACE, fg=styles.TEXT_PRIMARY).pack(anchor="w", pady=(4, 2))
            ttk.Combobox(body, textvariable=var, values=opts, state="readonly", width=44).pack(fill=tk.X, pady=(0, 6))

        btns = tk.Frame(body, bg=styles.BG_SURFACE)
        btns.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(btns, text="Cancel", command=self.destroy).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(btns, text="Continue & Select CSV...", style="Primary.TButton", command=self._confirm).pack(side=tk.RIGHT)

    def _confirm(self) -> None:
        b = self._label_to_id.get(self.bank_var.get())
        e = self._label_to_id.get(self.exp_var.get())
        i = self._label_to_id.get(self.inc_var.get())
        if not (b and e and i):
            messagebox.showerror("Account Selection", "Please select all three accounts.", parent=self)
            return
        self.result = (b, e, i)
        self.destroy()


class PersonalAccountingApp(tk.Tk):
    """Top-level High-DPI desktop application coordinating SQLite, engines, and all UI panels."""

    def __init__(self, config: Optional[AppConfig] = None) -> None:
        super().__init__()
        self.config_obj = config or load_config()
        self.logger = setup_logger(
            log_path=self.config_obj.log_path,
            level=self.config_obj.log_level,
        )

        self.title("Personal Offline Double-Entry Accounting Studio")
        self.geometry("1400x900")
        self.minsize(1160, 740)

        icon_path = _resolve_icon_path()
        if icon_path is not None:
            try:
                self.iconbitmap(default=str(icon_path))
            except tk.TclError:
                pass

        styles.apply_obsidian_brass_theme(self)

        # Initialize Core Engines
        self._init_engines()

        self._poll_after_id: Optional[str] = None
        self._build_layout()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.refresh_all()
        self._poll_status_queue()

    def _init_engines(self) -> None:
        self.db = LedgerDatabase(self.config_obj.db_path)
        self.fx_engine = CurrencyEngine(self.db)
        self.accounting_engine = DoubleEntryAccountingEngine(self.db, self.fx_engine)
        self.depr_engine = DepreciationEngine(self.db)

        stored_base = self.db.get_setting("base_currency")
        if not stored_base:
            stored_base = self.config_obj.default_base_currency
            self.db.set_setting("base_currency", stored_base)
        self.base_currency = stored_base.upper()

    def _build_layout(self) -> None:
        # 1. Top Toolbar
        self.toolbar = StudioToolbar(
            self,
            initial_currency=self.base_currency,
            on_seed_demo=self._on_seed_demo,
            on_currency_change=self._on_currency_change,
            on_import_csv=self._on_import_csv,
            on_encrypted_backup=self._on_encrypted_backup,
            on_restore_vault=self._on_restore_vault,
            on_export_ledger_csv=self._on_export_ledger_csv,
            on_export_statements_json=self._on_export_statements_json,
        )
        self.toolbar.pack(fill=tk.X, padx=10, pady=(10, 6))

        # 2. Empty-Vault Welcome Banner (auto-hidden once accounts exist)
        self.empty_banner = tk.Frame(
            self,
            bg="#1A2B22",
            highlightbackground=styles.ACCENT_BRASS,
            highlightthickness=1,
            padx=12,
            pady=6,
        )
        tk.Label(
            self.empty_banner,
            text="Welcome to your 100% Offline Double-Entry Vault! Start clean in 'Chart of Accounts' or explore realistic multi-currency wealth data:",
            bg="#1A2B22",
            fg=styles.TEXT_PRIMARY,
            font=styles.FONT_BODY,
        ).pack(side=tk.LEFT)
        ttk.Button(
            self.empty_banner,
            text="✨ Seed Demo Wealth Ledger",
            style="Primary.TButton",
            command=self._on_seed_demo,
        ).pack(side=tk.RIGHT)

        # 3. 5-Card KPI Strip
        self.kpi_strip = WealthKpiStrip(self)
        self.kpi_strip.pack(fill=tk.X, padx=10, pady=(0, 8))

        # 4. Dual Pure-Tkinter Wealth Charts
        self.wealth_charts = WealthChartsPanel(self, height=205)
        self.wealth_charts.pack(fill=tk.X, padx=10, pady=(0, 8))

        # 5. 5-Tab Personal Ledger Workspace
        self.ledger_tabs = LedgerTabsWorkspace(
            self,
            on_post_entry=self._handle_post_entry,
            on_delete_entry=self._handle_delete_entry,
            on_create_account=self._handle_create_account,
            on_refresh_statements=self._handle_refresh_statements,
            on_save_fx_rate=self._handle_save_fx_rate,
            on_register_asset=self._handle_register_asset,
            on_post_depreciation=self._handle_post_depreciation,
            on_get_asset_schedule=self._handle_get_asset_schedule,
        )
        self.ledger_tabs.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))

        # 6. Status Bar
        status_bar = tk.Frame(
            self,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
            padx=10,
            pady=4,
        )
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)
        self.status_var = tk.StringVar(
            value=f"Vault: {self.config_obj.db_path} | Base: {self.base_currency} | 100% Offline ACID SQLite"
        )
        tk.Label(
            status_bar,
            textvariable=self.status_var,
            bg=styles.BG_SURFACE,
            fg=styles.TEXT_MUTED,
            font=styles.FONT_SMALL,
            anchor="w",
        ).pack(fill=tk.X)

    # ------------------------------------------------------------------
    # Master Refresh
    # ------------------------------------------------------------------
    def _compute_unrealized_fx_rows(self, accounts: list[Account], as_of_date: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for acct in accounts:
            if acct.account_id is None:
                continue
            if acct.account_type not in (AccountType.ASSET, AccountType.LIABILITY):
                continue
            if acct.currency.upper() == self.base_currency:
                continue
            try:
                delta = self.fx_engine.compute_unrealized_fx_delta(
                    acct.account_id, as_of_date, self.base_currency
                )
                if delta["native_balance"] != Decimal("0.00"):
                    rows.append(delta)
            except ValueError:
                continue
        return rows

    def refresh_all(self) -> None:
        accounts = self.db.list_accounts()
        entries = self.db.list_journal_entries()
        fx_rates = self.db.list_fx_rates()
        assets = self.db.list_assets()

        # Toggle welcome banner when vault has no accounts yet
        if not accounts:
            if not self.empty_banner.winfo_ismapped():
                self.empty_banner.pack(fill=tk.X, padx=10, pady=(0, 8), after=self.toolbar)
        else:
            if self.empty_banner.winfo_ismapped():
                self.empty_banner.pack_forget()

        latest_date = max((e.entry_date for e in entries), default=date.today().strftime("%Y-%m-%d"))
        as_of_date = max(latest_date, date.today().strftime("%Y-%m-%d"))

        statements = self.accounting_engine.generate_statements(
            as_of_date=as_of_date,
            base_currency=self.base_currency,
        )
        unrealized_rows = self._compute_unrealized_fx_rows(accounts, as_of_date)

        self.toolbar.set_currency(self.base_currency)
        self.kpi_strip.update_from_statements(statements)
        self.wealth_charts.update_from_statements(statements)
        self.ledger_tabs.refresh_data(
            accounts=accounts,
            entries=entries,
            statements=statements,
            fx_rates=fx_rates,
            unrealized_fx_rows=unrealized_rows,
            assets=assets,
        )

    # ------------------------------------------------------------------
    # Toolbar Actions
    # ------------------------------------------------------------------
    def _on_seed_demo(self) -> None:
        if self.db.list_accounts():
            proceed = messagebox.askyesno(
                "Seed Demo Wealth Ledger",
                "This will replace all existing ledger data with a 4-month multi-currency demo wealth dataset.\n\nProceed?",
            )
            if not proceed:
                return
        summary = seed_demo_ledger(self.db, self.fx_engine, self.accounting_engine, self.depr_engine)
        self.base_currency = "USD"
        self.refresh_all()
        self.logger.info(
            "Seeded Demo Wealth Ledger: %d accounts, %d entries, %d capital assets.",
            summary["accounts_created"],
            summary["entries_posted"],
            summary["assets_registered"],
        )

    def _on_currency_change(self, new_currency: str) -> None:
        target = new_currency.upper().strip()
        if target == self.base_currency:
            return
        try:
            # Verify statements can be computed in target currency before persisting
            entries = self.db.list_journal_entries()
            as_of = max((e.entry_date for e in entries), default=date.today().strftime("%Y-%m-%d"))
            self.accounting_engine.generate_statements(as_of_date=as_of, base_currency=target)
            self.base_currency = target
            self.db.set_setting("base_currency", target)
            self.refresh_all()
            self.logger.info("Switched studio base currency to %s.", target)
        except Exception as exc:
            self.toolbar.set_currency(self.base_currency)
            messagebox.showerror(
                "Base Currency Switch Error",
                f"Cannot switch to {target}: {exc}\n\nAdd the required offline FX rate in Tab 4 first.",
            )

    def _on_import_csv(self) -> None:
        accounts = self.db.list_accounts()
        if len(accounts) < 2:
            messagebox.showwarning("Import Bank CSV", "Create at least two accounts (or Seed Demo Ledger) first.")
            return

        picker = BankCsvAccountPickerDialog(self, accounts)
        self.wait_window(picker)
        if picker.result is None:
            return

        bank_id, exp_id, inc_id = picker.result
        csv_path = filedialog.askopenfilename(
            title="Select Bank Statement CSV",
            filetypes=[("CSV Files", "*.csv"), ("All Files", "*.*")],
        )
        if not csv_path:
            return

        try:
            res = import_bank_csv(csv_path, bank_id, exp_id, inc_id, self.accounting_engine)
            self.refresh_all()
            msg = f"Imported {res['imported_count']} balanced entries ({res['skipped_rows']} skipped)."
            self.logger.info(msg)
            messagebox.showinfo("Bank CSV Import Complete", msg)
        except Exception as exc:
            messagebox.showerror("Bank CSV Import Error", str(exc))

    def _on_encrypted_backup(self) -> None:
        passphrase = simpledialog.askstring(
            "Encrypted Vault Backup",
            "Enter a strong passphrase to encrypt your SQLite vault (PBKDF2-SHA256 + Fernet):",
            show="*",
            parent=self,
        )
        if not passphrase:
            return

        default_name = f"ledger_vault_{date.today().strftime('%Y%m%d')}.vault"
        backup_path = filedialog.asksaveasfilename(
            title="Save Encrypted Vault Backup",
            initialdir=str(self.config_obj.backups_dir),
            initialfile=default_name,
            defaultextension=".vault",
            filetypes=[("Encrypted Vault Backup", "*.vault"), ("All Files", "*.*")],
        )
        if not backup_path:
            return

        try:
            meta = create_encrypted_backup(
                db_path=self.config_obj.db_path,
                backup_path=backup_path,
                passphrase=passphrase,
                iterations=self.config_obj.backup_kdf_iterations,
            )
            self.logger.info("Encrypted vault backup saved (%d bytes) -> %s", meta["bytes_written"], backup_path)
            messagebox.showinfo("Backup Created", f"Encrypted vault saved to:\n{backup_path}")
        except Exception as exc:
            messagebox.showerror("Backup Error", str(exc))

    def _on_restore_vault(self) -> None:
        backup_path = filedialog.askopenfilename(
            title="Select Encrypted Vault Backup (.vault)",
            initialdir=str(self.config_obj.backups_dir),
            filetypes=[("Encrypted Vault Backup", "*.vault"), ("All Files", "*.*")],
        )
        if not backup_path:
            return

        passphrase = simpledialog.askstring(
            "Restore Encrypted Vault",
            "Enter the passphrase used to encrypt this .vault backup:",
            show="*",
            parent=self,
        )
        if not passphrase:
            return

        if not messagebox.askyesno(
            "Confirm Vault Restore",
            "Restoring a backup will replace your current local ledger database.\n\nContinue?",
        ):
            return

        try:
            self.db.close()
            try:
                restore_encrypted_backup(backup_path, self.config_obj.db_path, passphrase)
            finally:
                # Always reopen SQLite connection cleanly even if restore failed
                self._init_engines()
            self.refresh_all()
            self.logger.info("Successfully restored encrypted vault from %s", backup_path)
            messagebox.showinfo("Vault Restored", "Encrypted vault backup restored and loaded successfully.")
        except Exception as exc:
            messagebox.showerror("Restore Failed", str(exc))

    def _on_export_ledger_csv(self) -> None:
        out_path = filedialog.asksaveasfilename(
            title="Export General Ledger CSV",
            initialfile=f"general_ledger_{date.today().strftime('%Y%m%d')}.csv",
            defaultextension=".csv",
            filetypes=[("CSV Files", "*.csv")],
        )
        if not out_path:
            return
        try:
            export_general_ledger_csv(self.db.list_journal_entries(), out_path)
            self.logger.info("Exported General Ledger CSV -> %s", out_path)
            messagebox.showinfo("Export Complete", f"General Ledger exported to:\n{out_path}")
        except Exception as exc:
            messagebox.showerror("Export Error", str(exc))

    def _on_export_statements_json(self) -> None:
        out_path = filedialog.asksaveasfilename(
            title="Export Financial Statements JSON",
            initialfile=f"financial_statements_{date.today().strftime('%Y%m%d')}.json",
            defaultextension=".json",
            filetypes=[("JSON Files", "*.json")],
        )
        if not out_path:
            return
        try:
            entries = self.db.list_journal_entries()
            as_of = max((e.entry_date for e in entries), default=date.today().strftime("%Y-%m-%d"))
            st = self.accounting_engine.generate_statements(as_of_date=as_of, base_currency=self.base_currency)
            export_statements_json(st, self.db.list_assets(), out_path)
            self.logger.info("Exported Financial Statements JSON -> %s", out_path)
            messagebox.showinfo("Export Complete", f"Financial Statements exported to:\n{out_path}")
        except Exception as exc:
            messagebox.showerror("Export Error", str(exc))

    # ------------------------------------------------------------------
    # Tab Workspace Callbacks
    # ------------------------------------------------------------------
    def _handle_post_entry(
        self, entry_date: str, description: str, reference: str, postings: list[Posting]
    ) -> None:
        entry = self.accounting_engine.validate_and_post_entry(
            entry_date=entry_date,
            description=description,
            reference=reference,
            postings=postings,
            base_currency=self.base_currency,
        )
        self.refresh_all()
        self.logger.info("Posted balanced Journal Entry #%s: %s", entry.entry_id, entry.description)

    def _handle_delete_entry(self, entry_id: int) -> None:
        if self.db.delete_journal_entry(entry_id):
            self.refresh_all()
            self.logger.info("Deleted Journal Entry #%d.", entry_id)

    def _handle_create_account(
        self, code: str, name: str, account_type: AccountType, currency: str, is_contra: bool
    ) -> None:
        acct = self.db.create_account(
            Account(
                account_id=None,
                code=code,
                name=name,
                account_type=account_type,
                currency=currency,
                is_contra=is_contra,
            )
        )
        self.refresh_all()
        self.logger.info("Created account %s | %s (%s).", acct.code, acct.name, acct.currency)

    def _handle_refresh_statements(
        self, start_date: Optional[str], as_of_date: Optional[str]
    ) -> FinancialStatements:
        st = self.accounting_engine.generate_statements(
            start_date=start_date,
            as_of_date=as_of_date,
            base_currency=self.base_currency,
        )
        self.kpi_strip.update_from_statements(st)
        self.wealth_charts.update_from_statements(st)
        return st

    def _handle_save_fx_rate(
        self, from_curr: str, to_curr: str, rate_str: str, eff_date: str
    ) -> None:
        fx = self.fx_engine.set_rate(from_curr, to_curr, rate_str, eff_date)
        self.refresh_all()
        self.logger.info(
            "Saved FX rate %s -> %s = %s (effective %s).",
            fx.from_currency,
            fx.to_currency,
            fx.rate,
            fx.effective_date,
        )

    def _handle_register_asset(self, payload: dict[str, Any]) -> None:
        asset = self.depr_engine.register_asset(
            name=payload["name"],
            purchase_date=payload["purchase_date"],
            cost=payload["cost"],
            salvage_value=payload["salvage_value"],
            useful_life_months=payload["useful_life_months"],
            method=payload["method"],
            annual_rate_pct=payload["annual_rate_pct"],
            currency=self.base_currency,
            asset_account_id=payload["asset_account_id"],
            accum_depr_account_id=payload["accum_depr_account_id"],
            depr_expense_account_id=payload["depr_expense_account_id"],
        )
        self.refresh_all()
        self.logger.info("Registered capital asset '%s' (%s).", asset.name, asset.method.value)

    def _handle_post_depreciation(self, asset_id: int) -> None:
        entry, upd = self.depr_engine.post_next_depreciation_period(asset_id, self.accounting_engine)
        self.refresh_all()
        self.logger.info(
            "Posted depreciation %s for '%s' (%d/%d periods).",
            entry.reference,
            upd.name,
            upd.months_posted,
            upd.useful_life_months,
        )

    def _handle_get_asset_schedule(self, asset_id: int) -> list[DepreciationPeriod]:
        asset = self.db.get_asset(asset_id)
        if asset is None:
            return []
        return self.depr_engine.build_schedule(asset)

    # ------------------------------------------------------------------
    # Status Queue & Clean Shutdown
    # ------------------------------------------------------------------
    def _poll_status_queue(self) -> None:
        q = get_status_queue()
        try:
            while True:
                msg = q.get_nowait()
                self.status_var.set(msg)
        except queue.Empty:
            pass
        self._poll_after_id = self.after(400, self._poll_status_queue)

    def _on_close(self) -> None:
        if self._poll_after_id is not None:
            try:
                self.after_cancel(self._poll_after_id)
            except tk.TclError:
                pass
            self._poll_after_id = None
        self.db.close()
        self.destroy()
