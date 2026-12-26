"""Main Tkinter Personal Offline Double-Entry Accounting Studio window shell."""

from __future__ import annotations

import queue
import sys
import tkinter as tk
from pathlib import Path
from typing import Optional

from src.core.accounting_engine import DoubleEntryAccountingEngine
from src.core.currency_engine import CurrencyEngine
from src.core.depreciation_engine import DepreciationEngine
from src.core.ledger_db import LedgerDatabase
from src.gui import styles
from src.gui.components.kpi_strip import WealthKpiStrip
from src.gui.components.toolbar import StudioToolbar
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


class PersonalAccountingApp(tk.Tk):
    """Top-level High-DPI desktop application for offline double-entry bookkeeping."""

    def __init__(self, config: Optional[AppConfig] = None) -> None:
        super().__init__()
        self.config_obj = config or load_config()
        self.logger = setup_logger(
            log_path=self.config_obj.log_path,
            level=self.config_obj.log_level,
        )

        self.title("Personal Offline Double-Entry Accounting Studio")
        self.geometry("1360x860")
        self.minsize(1120, 720)

        icon_path = _resolve_icon_path()
        if icon_path is not None:
            try:
                self.iconbitmap(default=str(icon_path))
            except tk.TclError:
                pass

        styles.apply_obsidian_brass_theme(self)

        # Core engines
        self.db = LedgerDatabase(self.config_obj.db_path)
        self.fx_engine = CurrencyEngine(self.db)
        self.accounting_engine = DoubleEntryAccountingEngine(self.db, self.fx_engine)
        self.depr_engine = DepreciationEngine(self.db)

        stored_base = self.db.get_setting("base_currency")
        if not stored_base:
            stored_base = self.config_obj.default_base_currency
            self.db.set_setting("base_currency", stored_base)
        self.base_currency = stored_base

        self._build_layout()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.refresh_all()
        self._poll_status_queue()

    def _build_layout(self) -> None:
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

        self.kpi_strip = WealthKpiStrip(self)
        self.kpi_strip.pack(fill=tk.X, padx=10, pady=(0, 8))

        self.workspace_container = tk.Frame(self, bg=styles.BG_CANVAS)
        self.workspace_container.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 6))

        # Status Bar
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
            value=f"Vault: {self.config_obj.db_path} | Base Currency: {self.base_currency} | 100% Offline"
        )
        tk.Label(
            status_bar,
            textvariable=self.status_var,
            bg=styles.BG_SURFACE,
            fg=styles.TEXT_MUTED,
            font=styles.FONT_SMALL,
            anchor="w",
        ).pack(fill=tk.X)

    def refresh_all(self) -> None:
        statements = self.accounting_engine.generate_statements(base_currency=self.base_currency)
        self.kpi_strip.update_from_statements(statements)

    def _on_seed_demo(self) -> None:
        self.status_var.set("Demo seeder ready.")

    def _on_currency_change(self, new_currency: str) -> None:
        self.base_currency = new_currency.upper()
        self.db.set_setting("base_currency", self.base_currency)
        self.refresh_all()

    def _on_import_csv(self) -> None:
        self.status_var.set("CSV importer ready.")

    def _on_encrypted_backup(self) -> None:
        self.status_var.set("Encrypted backup ready.")

    def _on_restore_vault(self) -> None:
        self.status_var.set("Vault restore ready.")

    def _on_export_ledger_csv(self) -> None:
        self.status_var.set("Ledger CSV export ready.")

    def _on_export_statements_json(self) -> None:
        self.status_var.set("Statements JSON export ready.")

    def _poll_status_queue(self) -> None:
        q = get_status_queue()
        try:
            while True:
                msg = q.get_nowait()
                self.status_var.set(msg)
        except queue.Empty:
            pass
        self.after(400, self._poll_status_queue)

    def _on_close(self) -> None:
        self.db.close()
        self.destroy()
