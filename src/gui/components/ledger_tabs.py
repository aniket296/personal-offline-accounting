"""5-tab personal ledger workspace: Journal, Chart of Accounts, Statements, FX Rates, and Depreciation."""

from __future__ import annotations

import tkinter as tk
from datetime import date
from decimal import Decimal, InvalidOperation
from tkinter import messagebox, ttk
from typing import Any, Callable, Optional

from src.gui import styles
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
)
from src.utils.config import SUPPORTED_CURRENCIES, format_money, quantize_money


def _add_scrollbars(parent: tk.Widget, tree: ttk.Treeview) -> None:
    vsb = ttk.Scrollbar(parent, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=vsb.set)
    tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    vsb.pack(side=tk.RIGHT, fill=tk.Y)


class LedgerTabsWorkspace(ttk.Notebook):
    """5-tab Notebook hosting all double-entry accounting workflows."""

    def __init__(
        self,
        parent: tk.Widget,
        on_post_entry: Callable[[str, str, str, list[Posting]], None],
        on_delete_entry: Callable[[int], None],
        on_create_account: Callable[[str, str, AccountType, str, bool], None],
        on_refresh_statements: Callable[[Optional[str], Optional[str]], FinancialStatements],
        on_save_fx_rate: Callable[[str, str, str, str], None],
        on_register_asset: Callable[[dict[str, Any]], None],
        on_post_depreciation: Callable[[int], None],
        on_get_asset_schedule: Callable[[int], list[DepreciationPeriod]],
    ) -> None:
        super().__init__(parent)
        self._on_post_entry = on_post_entry
        self._on_delete_entry = on_delete_entry
        self._on_create_account = on_create_account
        self._on_refresh_statements = on_refresh_statements
        self._on_save_fx_rate = on_save_fx_rate
        self._on_register_asset = on_register_asset
        self._on_post_depreciation = on_post_depreciation
        self._on_get_asset_schedule = on_get_asset_schedule

        self._accounts: list[Account] = []
        self._account_label_to_id: dict[str, int] = {}
        self._all_entries: list[JournalEntry] = []
        self._base_currency: str = "USD"
        self._split_rows: list[dict[str, Any]] = []
        self._current_statements: Optional[FinancialStatements] = None

        self._build_tab_journal()
        self._build_tab_accounts()
        self._build_tab_statements()
        self._build_tab_fx()
        self._build_tab_depreciation()

    # ==================================================================
    # TAB 1: Journal Entry Composer & General Ledger Register
    # ==================================================================
    def _build_tab_journal(self) -> None:
        tab = tk.Frame(self, bg=styles.BG_CANVAS, padx=8, pady=8)
        self.add(tab, text="📒 Journal Entry & Register")

        # Top Composer Card
        composer = tk.Frame(
            tab,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        composer.pack(fill=tk.X, pady=(0, 8))

        hdr = tk.Frame(composer, bg=styles.BG_SURFACE)
        hdr.pack(fill=tk.X, pady=(0, 6))

        tk.Label(hdr, text="Date (YYYY-MM-DD):", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.je_date_var = tk.StringVar(value=date.today().strftime("%Y-%m-%d"))
        ttk.Entry(hdr, textvariable=self.je_date_var, width=12, style="Mono.TEntry").pack(side=tk.LEFT, padx=(4, 10))

        tk.Label(hdr, text="Description:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.je_desc_var = tk.StringVar()
        ttk.Entry(hdr, textvariable=self.je_desc_var, width=34).pack(side=tk.LEFT, padx=(4, 10))

        tk.Label(hdr, text="Ref:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.je_ref_var = tk.StringVar()
        ttk.Entry(hdr, textvariable=self.je_ref_var, width=14, style="Mono.TEntry").pack(side=tk.LEFT, padx=(4, 10))

        ttk.Button(hdr, text="+ Add Split", command=self._add_split_row).pack(side=tk.LEFT, padx=4)
        ttk.Button(hdr, text="✅ Post Balanced Entry", style="Primary.TButton", command=self._submit_journal_entry).pack(
            side=tk.RIGHT, padx=(6, 0)
        )

        # Splits Header + Dynamic Rows Container
        split_hdr = tk.Frame(composer, bg=styles.BG_SURFACE)
        split_hdr.pack(fill=tk.X)
        for text, w in (("Account", 38), ("Debit", 14), ("Credit", 14), ("Memo", 28)):
            tk.Label(
                split_hdr,
                text=text,
                width=w,
                anchor="w",
                bg=styles.BG_SURFACE,
                fg=styles.ACCENT_BRASS,
                font=styles.FONT_SMALL,
            ).pack(side=tk.LEFT, padx=2)

        self.splits_container = tk.Frame(composer, bg=styles.BG_SURFACE)
        self.splits_container.pack(fill=tk.X, pady=(2, 4))

        # Balance indicator bar
        bal_bar = tk.Frame(composer, bg=styles.BG_SURFACE)
        bal_bar.pack(fill=tk.X, pady=(2, 0))
        self.je_balance_lbl = tk.Label(
            bal_bar,
            text="Debits: 0.00 | Credits: 0.00 — Enter balanced splits",
            bg=styles.BG_SURFACE,
            fg=styles.TEXT_MUTED,
            font=styles.FONT_MONO_BOLD,
            anchor="w",
        )
        self.je_balance_lbl.pack(side=tk.LEFT)

        # Initialize 2 default split rows
        self._add_split_row()
        self._add_split_row()

        # Bottom General Ledger Register
        reg_card = tk.Frame(
            tab,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
            padx=8,
            pady=6,
        )
        reg_card.pack(fill=tk.BOTH, expand=True)

        reg_top = tk.Frame(reg_card, bg=styles.BG_SURFACE)
        reg_top.pack(fill=tk.X, pady=(0, 6))

        tk.Label(
            reg_top,
            text="General Ledger Register",
            bg=styles.BG_SURFACE,
            fg=styles.ACCENT_BRASS,
            font=styles.FONT_SUBTITLE,
        ).pack(side=tk.LEFT)

        tk.Label(reg_top, text="Search:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT, padx=(16, 4))
        self.je_search_var = tk.StringVar()
        self.je_search_var.trace_add("write", lambda *_: self._render_register())
        ttk.Entry(reg_top, textvariable=self.je_search_var, width=28).pack(side=tk.LEFT)

        ttk.Button(
            reg_top,
            text="🗑️ Delete Selected Entry",
            style="Danger.TButton",
            command=self._handle_delete_selected_entry,
        ).pack(side=tk.RIGHT)

        tree_wrap = tk.Frame(reg_card, bg=styles.BG_SURFACE)
        tree_wrap.pack(fill=tk.BOTH, expand=True)

        cols = ("id", "date", "desc", "ref", "account", "native", "base_dr", "base_cr")
        self.register_tree = ttk.Treeview(tree_wrap, columns=cols, show="headings", selectmode="browse")
        headings = [
            ("id", "ID", 52, "center"),
            ("date", "Date", 92, "center"),
            ("desc", "Description", 220, "w"),
            ("ref", "Reference", 110, "w"),
            ("account", "Account", 220, "w"),
            ("native", "Native", 115, "e"),
            ("base_dr", "Base Debit", 115, "e"),
            ("base_cr", "Base Credit", 115, "e"),
        ]
        for cid, label, width, anchor in headings:
            self.register_tree.heading(cid, text=label)
            self.register_tree.column(cid, width=width, anchor=anchor)
        _add_scrollbars(tree_wrap, self.register_tree)

    def _add_split_row(self) -> None:
        if len(self._split_rows) >= 8:
            return
        row_frame = tk.Frame(self.splits_container, bg=styles.BG_SURFACE)
        row_frame.pack(fill=tk.X, pady=1)

        acct_var = tk.StringVar()
        dr_var = tk.StringVar(value="")
        cr_var = tk.StringVar(value="")
        memo_var = tk.StringVar(value="")

        combo = ttk.Combobox(
            row_frame,
            textvariable=acct_var,
            values=list(self._account_label_to_id.keys()),
            state="readonly",
            width=36,
        )
        combo.pack(side=tk.LEFT, padx=2)

        dr_entry = ttk.Entry(row_frame, textvariable=dr_var, width=14, style="Mono.TEntry")
        dr_entry.pack(side=tk.LEFT, padx=2)
        cr_entry = ttk.Entry(row_frame, textvariable=cr_var, width=14, style="Mono.TEntry")
        cr_entry.pack(side=tk.LEFT, padx=2)
        memo_entry = ttk.Entry(row_frame, textvariable=memo_var, width=26)
        memo_entry.pack(side=tk.LEFT, padx=2)

        row_info = {
            "frame": row_frame,
            "combo": combo,
            "acct_var": acct_var,
            "dr_var": dr_var,
            "cr_var": cr_var,
            "memo_var": memo_var,
        }

        if len(self._split_rows) >= 2:
            ttk.Button(
                row_frame,
                text="×",
                width=3,
                command=lambda r=row_info: self._remove_split_row(r),
            ).pack(side=tk.LEFT, padx=2)

        dr_var.trace_add("write", lambda *_: self._update_live_balance())
        cr_var.trace_add("write", lambda *_: self._update_live_balance())
        self._split_rows.append(row_info)

    def _remove_split_row(self, row_info: dict[str, Any]) -> None:
        if len(self._split_rows) <= 2:
            return
        row_info["frame"].destroy()
        self._split_rows.remove(row_info)
        self._update_live_balance()

    def _update_live_balance(self) -> None:
        total_dr = Decimal("0.00")
        total_cr = Decimal("0.00")
        parse_err = False
        for row in self._split_rows:
            for key, is_dr in (("dr_var", True), ("cr_var", False)):
                raw = row[key].get().strip()
                if not raw:
                    continue
                try:
                    val = quantize_money(raw)
                    if is_dr:
                        total_dr += val
                    else:
                        total_cr += val
                except (ValueError, InvalidOperation):
                    parse_err = True

        if parse_err:
            self.je_balance_lbl.configure(
                text="⚠️ Invalid numeric input in split rows",
                fg=styles.ACCENT_AMBER,
            )
            return

        diff = total_dr - total_cr
        if total_dr > Decimal("0.00") and diff == Decimal("0.00"):
            self.je_balance_lbl.configure(
                text=f"⚖️ BALANCED | Debits: {total_dr:,.2f} == Credits: {total_cr:,.2f}",
                fg=styles.ACCENT_EMERALD,
            )
        elif total_dr == Decimal("0.00") and total_cr == Decimal("0.00"):
            self.je_balance_lbl.configure(
                text="Debits: 0.00 | Credits: 0.00 — Enter balanced splits",
                fg=styles.TEXT_MUTED,
            )
        else:
            self.je_balance_lbl.configure(
                text=f"⚠️ OUT OF BALANCE | Debits: {total_dr:,.2f} | Credits: {total_cr:,.2f} | Delta: {diff:+,.2f}",
                fg=styles.ACCENT_ROSE,
            )

    def _submit_journal_entry(self) -> None:
        postings: list[Posting] = []
        try:
            for row in self._split_rows:
                acct_label = row["acct_var"].get().strip()
                dr_raw = row["dr_var"].get().strip()
                cr_raw = row["cr_var"].get().strip()
                memo = row["memo_var"].get().strip()
                if not acct_label and not dr_raw and not cr_raw:
                    continue
                if acct_label not in self._account_label_to_id:
                    raise ValueError("Select a valid account for every non-empty split row.")
                aid = self._account_label_to_id[acct_label]
                dr_val = quantize_money(dr_raw) if dr_raw else Decimal("0.00")
                cr_val = quantize_money(cr_raw) if cr_raw else Decimal("0.00")
                postings.append(Posting(account_id=aid, debit=dr_val, credit=cr_val, memo=memo))

            self._on_post_entry(
                self.je_date_var.get().strip(),
                self.je_desc_var.get().strip(),
                self.je_ref_var.get().strip(),
                postings,
            )
            # Clear composer on success
            self.je_desc_var.set("")
            self.je_ref_var.set("")
            for row in self._split_rows:
                row["dr_var"].set("")
                row["cr_var"].set("")
                row["memo_var"].set("")
            self._update_live_balance()
        except Exception as exc:
            messagebox.showerror("Journal Entry Error", str(exc))

    def _handle_delete_selected_entry(self) -> None:
        sel = self.register_tree.selection()
        if not sel:
            messagebox.showinfo("Delete Entry", "Select a journal entry row in the register first.")
            return
        values = self.register_tree.item(sel[0], "values")
        if not values:
            return
        entry_id = int(values[0])
        if messagebox.askyesno("Confirm Delete", f"Delete Journal Entry #{entry_id} and all its postings?"):
            self._on_delete_entry(entry_id)

    def _render_register(self) -> None:
        self.register_tree.delete(*self.register_tree.get_children())
        query = self.je_search_var.get().strip().lower()

        for entry in reversed(self._all_entries):
            for p in entry.postings:
                haystack = f"{entry.entry_id} {entry.entry_date} {entry.description} {entry.reference} {p.account_name}".lower()
                if query and query not in haystack:
                    continue
                native_amt = p.debit if p.debit > Decimal("0.00") else -p.credit
                self.register_tree.insert(
                    "",
                    "end",
                    values=(
                        entry.entry_id,
                        entry.entry_date,
                        entry.description,
                        entry.reference,
                        p.account_name,
                        format_money(native_amt, p.currency),
                        format_money(p.base_debit, self._base_currency) if p.base_debit > 0 else "",
                        format_money(p.base_credit, self._base_currency) if p.base_credit > 0 else "",
                    ),
                )

    # ==================================================================
    # TAB 2: Chart of Accounts
    # ==================================================================
    def _build_tab_accounts(self) -> None:
        tab = tk.Frame(self, bg=styles.BG_CANVAS, padx=8, pady=8)
        self.add(tab, text="🗂️ Chart of Accounts")

        form = tk.Frame(
            tab,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        form.pack(fill=tk.X, pady=(0, 8))

        tk.Label(form, text="Code:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.acct_code_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.acct_code_var, width=8, style="Mono.TEntry").pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(form, text="Account Name:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.acct_name_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.acct_name_var, width=30).pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(form, text="Type:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.acct_type_var = tk.StringVar(value=AccountType.ASSET.value)
        ttk.Combobox(
            form,
            textvariable=self.acct_type_var,
            values=[t.value for t in AccountType],
            state="readonly",
            width=11,
        ).pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(form, text="Currency:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.acct_curr_var = tk.StringVar(value="USD")
        ttk.Combobox(
            form,
            textvariable=self.acct_curr_var,
            values=list(SUPPORTED_CURRENCIES),
            state="readonly",
            width=6,
        ).pack(side=tk.LEFT, padx=(4, 8))

        self.acct_contra_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(form, text="Contra", variable=self.acct_contra_var).pack(side=tk.LEFT, padx=(4, 10))

        ttk.Button(form, text="+ Create Account", style="Primary.TButton", command=self._submit_account).pack(
            side=tk.RIGHT
        )

        wrap = tk.Frame(
            tab,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
            padx=6,
            pady=6,
        )
        wrap.pack(fill=tk.BOTH, expand=True)

        cols = ("code", "name", "type", "currency", "native_bal", "base_val")
        self.accounts_tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse")
        for cid, label, width, anchor in (
            ("code", "Code", 80, "center"),
            ("name", "Account", 360, "w"),
            ("type", "Type", 120, "center"),
            ("currency", "Currency", 85, "center"),
            ("native_bal", "Native Balance", 150, "e"),
            ("base_val", "Base Value", 150, "e"),
        ):
            self.accounts_tree.heading(cid, text=label)
            self.accounts_tree.column(cid, width=width, anchor=anchor)
        _add_scrollbars(wrap, self.accounts_tree)

    def _submit_account(self) -> None:
        try:
            code = self.acct_code_var.get().strip()
            name = self.acct_name_var.get().strip()
            if not code or not name:
                raise ValueError("Account Code and Name are required.")
            self._on_create_account(
                code,
                name,
                AccountType(self.acct_type_var.get()),
                self.acct_curr_var.get(),
                bool(self.acct_contra_var.get()),
            )
            self.acct_code_var.set("")
            self.acct_name_var.set("")
            self.acct_contra_var.set(False)
        except Exception as exc:
            messagebox.showerror("Create Account Error", str(exc))

    # ==================================================================
    # TAB 3: Financial Statements (Balance Sheet, P&L, Trial Balance)
    # ==================================================================
    def _build_tab_statements(self) -> None:
        tab = tk.Frame(self, bg=styles.BG_CANVAS, padx=8, pady=8)
        self.add(tab, text="📊 Financial Statements")

        ctrl = tk.Frame(
            tab,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        ctrl.pack(fill=tk.X, pady=(0, 8))

        tk.Label(ctrl, text="Report:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.stmt_type_var = tk.StringVar(value="Balance Sheet")
        stmt_combo = ttk.Combobox(
            ctrl,
            textvariable=self.stmt_type_var,
            values=["Balance Sheet", "Income Statement (P&L)", "Trial Balance"],
            state="readonly",
            width=24,
        )
        stmt_combo.pack(side=tk.LEFT, padx=(6, 14))
        stmt_combo.bind("<<ComboboxSelected>>", lambda _e: self._render_statement_view())

        tk.Label(ctrl, text="From (P&L):", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.stmt_from_var = tk.StringVar(value="")
        ttk.Entry(ctrl, textvariable=self.stmt_from_var, width=12, style="Mono.TEntry").pack(side=tk.LEFT, padx=(4, 10))

        tk.Label(ctrl, text="As Of:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.stmt_asof_var = tk.StringVar(value=date.today().strftime("%Y-%m-%d"))
        ttk.Entry(ctrl, textvariable=self.stmt_asof_var, width=12, style="Mono.TEntry").pack(side=tk.LEFT, padx=(4, 10))

        ttk.Button(ctrl, text="🔄 Refresh", style="Primary.TButton", command=self._handle_refresh_statements).pack(
            side=tk.LEFT, padx=4
        )

        wrap = tk.Frame(
            tab,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
            padx=6,
            pady=6,
        )
        wrap.pack(fill=tk.BOTH, expand=True)

        cols = ("code", "section", "account", "col1", "col2")
        self.stmt_tree = ttk.Treeview(wrap, columns=cols, show="headings", selectmode="browse")
        for cid, label, width, anchor in (
            ("code", "Code", 80, "center"),
            ("section", "Category", 130, "w"),
            ("account", "Account / Line Item", 360, "w"),
            ("col1", "Base Debit / Native", 155, "e"),
            ("col2", "Base Credit / Balance", 155, "e"),
        ):
            self.stmt_tree.heading(cid, text=label)
            self.stmt_tree.column(cid, width=width, anchor=anchor)
        _add_scrollbars(wrap, self.stmt_tree)

        self.stmt_footer_lbl = tk.Label(
            tab,
            text="Accounting Equation: Assets = Liabilities + Equity + Net Income",
            bg=styles.BG_SURFACE,
            fg=styles.ACCENT_EMERALD,
            font=styles.FONT_MONO_BOLD,
            anchor="w",
            padx=10,
            pady=6,
        )
        self.stmt_footer_lbl.pack(fill=tk.X, pady=(6, 0))

    def _handle_refresh_statements(self) -> None:
        try:
            start = self.stmt_from_var.get().strip() or None
            as_of = self.stmt_asof_var.get().strip() or None
            self._current_statements = self._on_refresh_statements(start, as_of)
            self._render_statement_view()
        except Exception as exc:
            messagebox.showerror("Statement Error", str(exc))

    def _render_statement_view(self) -> None:
        self.stmt_tree.delete(*self.stmt_tree.get_children())
        st = self._current_statements
        if st is None:
            return

        curr = st.base_currency
        mode = self.stmt_type_var.get()

        if mode == "Trial Balance":
            self.stmt_tree.heading("col1", text="Base Debit")
            self.stmt_tree.heading("col2", text="Base Credit")
            for r in st.trial_balance:
                self.stmt_tree.insert(
                    "",
                    "end",
                    values=(
                        r.code,
                        r.account_type.value,
                        f"{r.name} ({r.currency})",
                        format_money(r.base_debit, curr) if r.base_debit > 0 else "",
                        format_money(r.base_credit, curr) if r.base_credit > 0 else "",
                    ),
                )
            self.stmt_tree.insert(
                "",
                "end",
                values=(
                    "TOTAL",
                    "TRIAL BALANCE",
                    "Sum of Debits vs Credits",
                    format_money(st.total_trial_debits, curr),
                    format_money(st.total_trial_credits, curr),
                ),
            )
        elif mode == "Income Statement (P&L)":
            self.stmt_tree.heading("col1", text="Native Balance")
            self.stmt_tree.heading("col2", text=f"Base ({curr})")
            for r in st.trial_balance:
                if r.account_type == AccountType.INCOME:
                    self.stmt_tree.insert(
                        "",
                        "end",
                        values=(
                            r.code,
                            "Income",
                            r.name,
                            format_money(r.native_balance, r.currency),
                            format_money(r.base_balance, curr),
                        ),
                    )
            self.stmt_tree.insert("", "end", values=("", "SUBTOTAL", "Total Income", "", format_money(st.total_income, curr)))
            for r in st.trial_balance:
                if r.account_type == AccountType.EXPENSE:
                    self.stmt_tree.insert(
                        "",
                        "end",
                        values=(
                            r.code,
                            "Expense",
                            r.name,
                            format_money(r.native_balance, r.currency),
                            format_money(r.base_balance, curr),
                        ),
                    )
            self.stmt_tree.insert("", "end", values=("", "SUBTOTAL", "Total Expenses", "", format_money(st.total_expenses, curr)))
            self.stmt_tree.insert("", "end", values=("NET", "P&L", "Net Income (Income − Expenses)", "", format_money(st.net_income, curr)))
        else:
            # Balance Sheet
            self.stmt_tree.heading("col1", text="Native Balance")
            self.stmt_tree.heading("col2", text=f"Base ({curr})")
            for sect_type, sect_label, sect_total in (
                (AccountType.ASSET, "Assets", st.total_assets),
                (AccountType.LIABILITY, "Liabilities", st.total_liabilities),
                (AccountType.EQUITY, "Equity", st.total_equity),
            ):
                for r in st.trial_balance:
                    if r.account_type == sect_type:
                        signed_base = r.base_debit - r.base_credit if sect_type == AccountType.ASSET else r.base_credit - r.base_debit
                        self.stmt_tree.insert(
                            "",
                            "end",
                            values=(
                                r.code,
                                sect_label,
                                r.name,
                                format_money(r.native_balance, r.currency),
                                format_money(signed_base, curr),
                            ),
                        )
                self.stmt_tree.insert(
                    "",
                    "end",
                    values=("", "TOTAL", f"Total {sect_label}", "", format_money(sect_total, curr)),
                )
            self.stmt_tree.insert(
                "",
                "end",
                values=("", "EARNINGS", "Current Period Net Income", "", format_money(st.net_income, curr)),
            )

        rhs = st.total_liabilities + st.total_equity + st.net_income
        eq_ok = st.total_assets == rhs
        self.stmt_footer_lbl.configure(
            text=(
                f"{'⚖️ EQUATION VERIFIED' if eq_ok else '⚠️ MISMATCH'}  |  "
                f"Assets ({format_money(st.total_assets, curr)}) = "
                f"Liabilities ({format_money(st.total_liabilities, curr)}) + "
                f"Equity ({format_money(st.total_equity, curr)}) + "
                f"Net Income ({format_money(st.net_income, curr)})"
            ),
            fg=styles.ACCENT_EMERALD if eq_ok else styles.ACCENT_ROSE,
        )

    # ==================================================================
    # TAB 4: Multi-Currency FX Rates & Unrealized FX Gain/Loss
    # ==================================================================
    def _build_tab_fx(self) -> None:
        tab = tk.Frame(self, bg=styles.BG_CANVAS, padx=8, pady=8)
        self.add(tab, text="💱 Multi-Currency FX Rates")

        form = tk.Frame(
            tab,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        form.pack(fill=tk.X, pady=(0, 8))

        tk.Label(form, text="From:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.fx_from_var = tk.StringVar(value="EUR")
        ttk.Combobox(form, textvariable=self.fx_from_var, values=list(SUPPORTED_CURRENCIES), state="readonly", width=6).pack(
            side=tk.LEFT, padx=(4, 10)
        )

        tk.Label(form, text="To:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.fx_to_var = tk.StringVar(value="USD")
        ttk.Combobox(form, textvariable=self.fx_to_var, values=list(SUPPORTED_CURRENCIES), state="readonly", width=6).pack(
            side=tk.LEFT, padx=(4, 10)
        )

        tk.Label(form, text="Rate:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.fx_rate_var = tk.StringVar(value="1.100000")
        ttk.Entry(form, textvariable=self.fx_rate_var, width=14, style="Mono.TEntry").pack(side=tk.LEFT, padx=(4, 10))

        tk.Label(form, text="Effective Date:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.fx_date_var = tk.StringVar(value=date.today().strftime("%Y-%m-%d"))
        ttk.Entry(form, textvariable=self.fx_date_var, width=12, style="Mono.TEntry").pack(side=tk.LEFT, padx=(4, 10))

        ttk.Button(form, text="+ Save Rate", style="Primary.TButton", command=self._submit_fx_rate).pack(side=tk.RIGHT)

        split = tk.Frame(tab, bg=styles.BG_CANVAS)
        split.pack(fill=tk.BOTH, expand=True)
        split.columnconfigure(0, weight=1)
        split.columnconfigure(1, weight=2)
        split.rowconfigure(0, weight=1)

        # Left: FX History Table
        left = tk.Frame(split, bg=styles.BG_SURFACE, highlightbackground=styles.BORDER, highlightthickness=1, padx=6, pady=6)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        tk.Label(left, text="Offline Historical FX Rates", bg=styles.BG_SURFACE, fg=styles.ACCENT_BRASS, font=styles.FONT_SUBTITLE, anchor="w").pack(fill=tk.X, pady=(0, 4))

        lw = tk.Frame(left, bg=styles.BG_SURFACE)
        lw.pack(fill=tk.BOTH, expand=True)
        self.fx_tree = ttk.Treeview(lw, columns=("date", "pair", "rate"), show="headings", selectmode="browse")
        for cid, label, width, anchor in (
            ("date", "Effective Date", 105, "center"),
            ("pair", "Pair", 95, "center"),
            ("rate", "Exchange Rate", 120, "e"),
        ):
            self.fx_tree.heading(cid, text=label)
            self.fx_tree.column(cid, width=width, anchor=anchor)
        _add_scrollbars(lw, self.fx_tree)

        # Right: Unrealized FX Gain/Loss Table
        right = tk.Frame(split, bg=styles.BG_SURFACE, highlightbackground=styles.BORDER, highlightthickness=1, padx=6, pady=6)
        right.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        tk.Label(right, text="Unrealized FX Valuation Shifts (Foreign Accounts)", bg=styles.BG_SURFACE, fg=styles.ACCENT_AMBER, font=styles.FONT_SUBTITLE, anchor="w").pack(fill=tk.X, pady=(0, 4))

        rw = tk.Frame(right, bg=styles.BG_SURFACE)
        rw.pack(fill=tk.BOTH, expand=True)
        self.fx_delta_tree = ttk.Treeview(
            rw,
            columns=("acct", "curr", "native", "hist", "curr_val", "delta"),
            show="headings",
            selectmode="browse",
        )
        for cid, label, width, anchor in (
            ("acct", "Account", 210, "w"),
            ("curr", "Curr", 55, "center"),
            ("native", "Native Balance", 120, "e"),
            ("hist", "Historical Cost", 120, "e"),
            ("curr_val", "Mark-to-Market", 120, "e"),
            ("delta", "Unrealized FX", 120, "e"),
        ):
            self.fx_delta_tree.heading(cid, text=label)
            self.fx_delta_tree.column(cid, width=width, anchor=anchor)
        _add_scrollbars(rw, self.fx_delta_tree)

    def _submit_fx_rate(self) -> None:
        try:
            self._on_save_fx_rate(
                self.fx_from_var.get(),
                self.fx_to_var.get(),
                self.fx_rate_var.get().strip(),
                self.fx_date_var.get().strip(),
            )
        except Exception as exc:
            messagebox.showerror("FX Rate Error", str(exc))

    # ==================================================================
    # TAB 5: Capital Asset Depreciation Studio
    # ==================================================================
    def _build_tab_depreciation(self) -> None:
        tab = tk.Frame(self, bg=styles.BG_CANVAS, padx=8, pady=8)
        self.add(tab, text="📉 Asset Depreciation Studio")

        form = tk.Frame(
            tab,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        form.pack(fill=tk.X, pady=(0, 8))

        row1 = tk.Frame(form, bg=styles.BG_SURFACE)
        row1.pack(fill=tk.X, pady=(0, 4))

        tk.Label(row1, text="Asset Name:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.dep_name_var = tk.StringVar()
        ttk.Entry(row1, textvariable=self.dep_name_var, width=22).pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(row1, text="Purchase Date:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.dep_date_var = tk.StringVar(value=date.today().strftime("%Y-%m-%d"))
        ttk.Entry(row1, textvariable=self.dep_date_var, width=11, style="Mono.TEntry").pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(row1, text="Cost:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.dep_cost_var = tk.StringVar(value="2400.00")
        ttk.Entry(row1, textvariable=self.dep_cost_var, width=10, style="Mono.TEntry").pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(row1, text="Salvage:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.dep_salvage_var = tk.StringVar(value="240.00")
        ttk.Entry(row1, textvariable=self.dep_salvage_var, width=9, style="Mono.TEntry").pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(row1, text="Months:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.dep_months_var = tk.StringVar(value="36")
        ttk.Entry(row1, textvariable=self.dep_months_var, width=5, style="Mono.TEntry").pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(row1, text="Method:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.dep_method_var = tk.StringVar(value=DepreciationMethod.STRAIGHT_LINE.value)
        ttk.Combobox(
            row1,
            textvariable=self.dep_method_var,
            values=[m.value for m in DepreciationMethod],
            state="readonly",
            width=16,
        ).pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(row1, text="Rate %:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.dep_rate_var = tk.StringVar(value="20.00")
        ttk.Entry(row1, textvariable=self.dep_rate_var, width=6, style="Mono.TEntry").pack(side=tk.LEFT, padx=(4, 0))

        row2 = tk.Frame(form, bg=styles.BG_SURFACE)
        row2.pack(fill=tk.X)

        tk.Label(row2, text="Asset Acct:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.dep_asset_acct_var = tk.StringVar()
        self.dep_asset_combo = ttk.Combobox(row2, textvariable=self.dep_asset_acct_var, state="readonly", width=24)
        self.dep_asset_combo.pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(row2, text="Accum Depr Acct:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.dep_accum_acct_var = tk.StringVar()
        self.dep_accum_combo = ttk.Combobox(row2, textvariable=self.dep_accum_acct_var, state="readonly", width=24)
        self.dep_accum_combo.pack(side=tk.LEFT, padx=(4, 8))

        tk.Label(row2, text="Depr Expense Acct:", bg=styles.BG_SURFACE, fg=styles.TEXT_MUTED).pack(side=tk.LEFT)
        self.dep_exp_acct_var = tk.StringVar()
        self.dep_exp_combo = ttk.Combobox(row2, textvariable=self.dep_exp_acct_var, state="readonly", width=24)
        self.dep_exp_combo.pack(side=tk.LEFT, padx=(4, 8))

        ttk.Button(row2, text="+ Register Asset", style="Primary.TButton", command=self._submit_asset).pack(side=tk.RIGHT)

        # Lower split: Active Assets (left) & Schedule Preview (right)
        body = tk.Frame(tab, bg=styles.BG_CANVAS)
        body.pack(fill=tk.BOTH, expand=True)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)

        left = tk.Frame(body, bg=styles.BG_SURFACE, highlightbackground=styles.BORDER, highlightthickness=1, padx=6, pady=6)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 5))

        lt = tk.Frame(left, bg=styles.BG_SURFACE)
        lt.pack(fill=tk.X, pady=(0, 4))
        tk.Label(lt, text="Registered Capital Assets", bg=styles.BG_SURFACE, fg=styles.ACCENT_BRASS, font=styles.FONT_SUBTITLE).pack(side=tk.LEFT)
        ttk.Button(
            lt,
            text="⚡ Post Next Period Depreciation",
            style="Emerald.TButton",
            command=self._handle_post_next_depreciation,
        ).pack(side=tk.RIGHT)

        lw = tk.Frame(left, bg=styles.BG_SURFACE)
        lw.pack(fill=tk.BOTH, expand=True)
        self.assets_tree = ttk.Treeview(
            lw,
            columns=("id", "name", "method", "cost", "nbv", "progress"),
            show="headings",
            selectmode="browse",
        )
        for cid, label, width, anchor in (
            ("id", "ID", 40, "center"),
            ("name", "Asset", 160, "w"),
            ("method", "Method", 115, "center"),
            ("cost", "Cost", 95, "e"),
            ("nbv", "Net Book Val", 100, "e"),
            ("progress", "Posted", 70, "center"),
        ):
            self.assets_tree.heading(cid, text=label)
            self.assets_tree.column(cid, width=width, anchor=anchor)
        self.assets_tree.bind("<<TreeviewSelect>>", lambda _e: self._render_selected_asset_schedule())
        _add_scrollbars(lw, self.assets_tree)

        right = tk.Frame(body, bg=styles.BG_SURFACE, highlightbackground=styles.BORDER, highlightthickness=1, padx=6, pady=6)
        right.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        tk.Label(right, text="Period-by-Period Schedule Preview", bg=styles.BG_SURFACE, fg=styles.ACCENT_EMERALD, font=styles.FONT_SUBTITLE, anchor="w").pack(fill=tk.X, pady=(0, 4))

        rw = tk.Frame(right, bg=styles.BG_SURFACE)
        rw.pack(fill=tk.BOTH, expand=True)
        self.sched_tree = ttk.Treeview(
            rw,
            columns=("p", "date", "depr", "accum", "nbv", "status"),
            show="headings",
            selectmode="browse",
        )
        for cid, label, width, anchor in (
            ("p", "P#", 42, "center"),
            ("date", "Date", 92, "center"),
            ("depr", "Depreciation", 100, "e"),
            ("accum", "Accumulated", 105, "e"),
            ("nbv", "Book Value", 105, "e"),
            ("status", "Status", 82, "center"),
        ):
            self.sched_tree.heading(cid, text=label)
            self.sched_tree.column(cid, width=width, anchor=anchor)
        _add_scrollbars(rw, self.sched_tree)

    def _submit_asset(self) -> None:
        try:
            a_lbl = self.dep_asset_acct_var.get()
            acc_lbl = self.dep_accum_acct_var.get()
            exp_lbl = self.dep_exp_acct_var.get()
            if a_lbl not in self._account_label_to_id or acc_lbl not in self._account_label_to_id or exp_lbl not in self._account_label_to_id:
                raise ValueError("Select Asset, Accumulated Depreciation, and Depreciation Expense accounts.")
            self._on_register_asset(
                {
                    "name": self.dep_name_var.get().strip(),
                    "purchase_date": self.dep_date_var.get().strip(),
                    "cost": self.dep_cost_var.get().strip(),
                    "salvage_value": self.dep_salvage_var.get().strip(),
                    "useful_life_months": int(self.dep_months_var.get().strip()),
                    "method": DepreciationMethod(self.dep_method_var.get()),
                    "annual_rate_pct": self.dep_rate_var.get().strip(),
                    "asset_account_id": self._account_label_to_id[a_lbl],
                    "accum_depr_account_id": self._account_label_to_id[acc_lbl],
                    "depr_expense_account_id": self._account_label_to_id[exp_lbl],
                }
            )
            self.dep_name_var.set("")
        except Exception as exc:
            messagebox.showerror("Register Asset Error", str(exc))

    def _handle_post_next_depreciation(self) -> None:
        sel = self.assets_tree.selection()
        if not sel:
            messagebox.showinfo("Post Depreciation", "Select an asset first.")
            return
        values = self.assets_tree.item(sel[0], "values")
        if not values:
            return
        try:
            self._on_post_depreciation(int(values[0]))
        except Exception as exc:
            messagebox.showerror("Depreciation Error", str(exc))

    def _render_selected_asset_schedule(self) -> None:
        self.sched_tree.delete(*self.sched_tree.get_children())
        sel = self.assets_tree.selection()
        if not sel:
            return
        values = self.assets_tree.item(sel[0], "values")
        if not values:
            return
        asset_id = int(values[0])
        periods = self._on_get_asset_schedule(asset_id)
        for p in periods:
            self.sched_tree.insert(
                "",
                "end",
                values=(
                    p.period_number,
                    p.period_date,
                    format_money(p.depreciation_amount, self._base_currency),
                    format_money(p.accumulated_depreciation, self._base_currency),
                    format_money(p.ending_book_value, self._base_currency),
                    "✅ Posted" if p.posted else "⏳ Pending",
                ),
            )

    # ==================================================================
    # Master Data Synchronization
    # ==================================================================
    def refresh_data(
        self,
        accounts: list[Account],
        entries: list[JournalEntry],
        statements: FinancialStatements,
        fx_rates: list[FxRate],
        unrealized_fx_rows: list[dict[str, Any]],
        assets: list[DepreciableAsset],
    ) -> None:
        self._accounts = accounts
        self._all_entries = entries
        self._current_statements = statements
        self._base_currency = statements.base_currency

        self._account_label_to_id = {
            f"{a.code} | {a.name} ({a.currency})": (a.account_id or 0)
            for a in accounts
        }
        all_labels = list(self._account_label_to_id.keys())
        for row in self._split_rows:
            row["combo"]["values"] = all_labels

        # Depreciation account dropdowns
        asset_labels = [f"{a.code} | {a.name} ({a.currency})" for a in accounts if a.account_type == AccountType.ASSET and not a.is_contra]
        contra_labels = [f"{a.code} | {a.name} ({a.currency})" for a in accounts if a.is_contra] or all_labels
        exp_labels = [f"{a.code} | {a.name} ({a.currency})" for a in accounts if a.account_type == AccountType.EXPENSE]

        self.dep_asset_combo["values"] = asset_labels
        self.dep_accum_combo["values"] = contra_labels
        self.dep_exp_combo["values"] = exp_labels
        if asset_labels and not self.dep_asset_acct_var.get():
            self.dep_asset_acct_var.set(asset_labels[0])
        if contra_labels and not self.dep_accum_acct_var.get():
            self.dep_accum_acct_var.set(contra_labels[0])
        if exp_labels and not self.dep_exp_acct_var.get():
            self.dep_exp_acct_var.set(exp_labels[-1])

        # Tab 1: General Ledger Register
        self._render_register()

        # Tab 2: Chart of Accounts
        tb_map = {r.account_id: r for r in statements.trial_balance}
        self.accounts_tree.delete(*self.accounts_tree.get_children())
        for a in accounts:
            tb_row = tb_map.get(a.account_id or -1)
            nat_bal = tb_row.native_balance if tb_row else Decimal("0.00")
            base_bal = tb_row.base_balance if tb_row else Decimal("0.00")
            type_label = f"{a.account_type.value} (Contra)" if a.is_contra else a.account_type.value
            self.accounts_tree.insert(
                "",
                "end",
                values=(
                    a.code,
                    a.name,
                    type_label,
                    a.currency,
                    format_money(nat_bal, a.currency),
                    format_money(base_bal, self._base_currency),
                ),
            )

        # Tab 3: Financial Statements
        self._render_statement_view()

        # Tab 4: FX Rates & Unrealized Deltas
        self.fx_tree.delete(*self.fx_tree.get_children())
        for rate in fx_rates:
            self.fx_tree.insert(
                "",
                "end",
                values=(rate.effective_date, f"{rate.from_currency} → {rate.to_currency}", f"{rate.rate:.6f}"),
            )

        self.fx_delta_tree.delete(*self.fx_delta_tree.get_children())
        for row in unrealized_fx_rows:
            delta_val = row["unrealized_gain_loss"]
            sign_prefix = "+" if delta_val > Decimal("0.00") else ""
            self.fx_delta_tree.insert(
                "",
                "end",
                values=(
                    row["account_name"],
                    row["currency"],
                    format_money(row["native_balance"], row["currency"]),
                    format_money(row["historical_base"], self._base_currency),
                    format_money(row["current_base"], self._base_currency),
                    f"{sign_prefix}{format_money(delta_val, self._base_currency)}",
                ),
            )

        # Tab 5: Assets & Schedule
        prev_sel = self.assets_tree.selection()
        prev_asset_id = None
        if prev_sel:
            vals = self.assets_tree.item(prev_sel[0], "values")
            if vals:
                prev_asset_id = int(vals[0])

        self.assets_tree.delete(*self.assets_tree.get_children())
        reselect_iid = None
        for asset in assets:
            iid = self.assets_tree.insert(
                "",
                "end",
                values=(
                    asset.asset_id,
                    asset.name,
                    asset.method.value,
                    format_money(asset.cost, asset.currency),
                    format_money(asset.net_book_value, asset.currency),
                    f"{asset.months_posted}/{asset.useful_life_months}",
                ),
            )
            if asset.asset_id == prev_asset_id or reselect_iid is None:
                reselect_iid = iid

        if reselect_iid is not None:
            self.assets_tree.selection_set(reselect_iid)
            self._render_selected_asset_schedule()
        else:
            self.sched_tree.delete(*self.sched_tree.get_children())
