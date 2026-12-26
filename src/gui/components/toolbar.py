"""Top studio action bar for ledger seeding, currency selection, CSV import, and vault backups."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from src.gui import styles
from src.utils.config import SUPPORTED_CURRENCIES


class StudioToolbar(tk.Frame):
    """Top horizontal action bar with grouped Ledger/Currency and Security/Export controls."""

    def __init__(
        self,
        parent: tk.Widget,
        initial_currency: str,
        on_seed_demo: Callable[[], None],
        on_currency_change: Callable[[str], None],
        on_import_csv: Callable[[], None],
        on_encrypted_backup: Callable[[], None],
        on_restore_vault: Callable[[], None],
        on_export_ledger_csv: Callable[[], None],
        on_export_statements_json: Callable[[], None],
    ) -> None:
        super().__init__(
            parent,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
            padx=12,
            pady=8,
        )
        self._on_currency_change = on_currency_change

        # Left Brand Identity
        brand_frame = tk.Frame(self, bg=styles.BG_SURFACE)
        brand_frame.pack(side=tk.LEFT, padx=(0, 14))

        tk.Label(
            brand_frame,
            text="⚖ PERSONAL OFFLINE LEDGER",
            bg=styles.BG_SURFACE,
            fg=styles.ACCENT_BRASS,
            font=(styles.FONT_FAMILY, 11, "bold"),
        ).pack(anchor="w")
        tk.Label(
            brand_frame,
            text="100% Local ACID Double-Entry Wealth Studio",
            bg=styles.BG_SURFACE,
            fg=styles.TEXT_MUTED,
            font=styles.FONT_SMALL,
        ).pack(anchor="w")

        # Group 1: Ledger & Currency
        grp1 = tk.Frame(self, bg=styles.BG_SURFACE)
        grp1.pack(side=tk.LEFT, padx=6)

        ttk.Button(
            grp1,
            text="✨ Seed Demo Ledger",
            style="Primary.TButton",
            command=on_seed_demo,
        ).pack(side=tk.LEFT, padx=(0, 8))

        tk.Label(
            grp1,
            text="Base:",
            bg=styles.BG_SURFACE,
            fg=styles.TEXT_MUTED,
            font=styles.FONT_BODY,
        ).pack(side=tk.LEFT, padx=(4, 4))

        self.currency_var = tk.StringVar(value=initial_currency)
        self.currency_combo = ttk.Combobox(
            grp1,
            textvariable=self.currency_var,
            values=list(SUPPORTED_CURRENCIES),
            state="readonly",
            width=6,
            font=styles.FONT_MONO_BOLD,
        )
        self.currency_combo.pack(side=tk.LEFT, padx=(0, 8))
        self.currency_combo.bind("<<ComboboxSelected>>", self._handle_currency_selected)

        ttk.Button(
            grp1,
            text="📂 Import Bank CSV...",
            command=on_import_csv,
        ).pack(side=tk.LEFT, padx=(0, 4))

        # Divider
        tk.Frame(self, bg=styles.BORDER, width=1, height=28).pack(side=tk.LEFT, padx=8, fill=tk.Y)

        # Group 2: Vault Security & Exports
        grp2 = tk.Frame(self, bg=styles.BG_SURFACE)
        grp2.pack(side=tk.RIGHT)

        ttk.Button(
            grp2,
            text="🔐 Encrypted Backup",
            command=on_encrypted_backup,
        ).pack(side=tk.LEFT, padx=3)

        ttk.Button(
            grp2,
            text="🔓 Restore Vault",
            command=on_restore_vault,
        ).pack(side=tk.LEFT, padx=3)

        ttk.Button(
            grp2,
            text="📄 Ledger CSV",
            command=on_export_ledger_csv,
        ).pack(side=tk.LEFT, padx=3)

        ttk.Button(
            grp2,
            text="🧾 Statements JSON",
            command=on_export_statements_json,
        ).pack(side=tk.LEFT, padx=(3, 0))

    def _handle_currency_selected(self, _event: tk.Event | None = None) -> None:
        self._on_currency_change(self.currency_var.get())

    def set_currency(self, currency: str) -> None:
        self.currency_var.set(currency.upper())
