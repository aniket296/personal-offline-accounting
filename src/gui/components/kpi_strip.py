"""5-card personal wealth KPI strip displaying Net Worth, Assets, Liabilities, Net Income, and Trial Balance."""

from __future__ import annotations

import tkinter as tk
from decimal import Decimal

from src.gui import styles
from src.models.accounting_models import FinancialStatements
from src.utils.config import format_money


class KpiCard(tk.Frame):
    """Single elevated metric card with top accent stripe, title, value, and sub-caption."""

    def __init__(self, parent: tk.Widget, title: str, accent_color: str) -> None:
        super().__init__(
            parent,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
        )
        self._stripe = tk.Frame(self, bg=accent_color, height=3)
        self._stripe.pack(fill=tk.X, side=tk.TOP)

        body = tk.Frame(self, bg=styles.BG_SURFACE, padx=12, pady=8)
        body.pack(fill=tk.BOTH, expand=True)

        self._title_lbl = tk.Label(
            body,
            text=title.upper(),
            bg=styles.BG_SURFACE,
            fg=styles.TEXT_MUTED,
            font=styles.FONT_KPI_LABEL,
            anchor="w",
        )
        self._title_lbl.pack(fill=tk.X)

        self._value_lbl = tk.Label(
            body,
            text="$0.00",
            bg=styles.BG_SURFACE,
            fg=accent_color,
            font=styles.FONT_KPI_VALUE,
            anchor="w",
        )
        self._value_lbl.pack(fill=tk.X, pady=(4, 2))

        self._sub_lbl = tk.Label(
            body,
            text="",
            bg=styles.BG_SURFACE,
            fg=styles.TEXT_MUTED,
            font=styles.FONT_SMALL,
            anchor="w",
        )
        self._sub_lbl.pack(fill=tk.X)

    def set_metric(self, value_text: str, sub_text: str = "", color: str | None = None) -> None:
        self._value_lbl.configure(text=value_text)
        self._sub_lbl.configure(text=sub_text)
        if color:
            self._value_lbl.configure(fg=color)
            self._stripe.configure(bg=color)


class WealthKpiStrip(tk.Frame):
    """Horizontal 5-card KPI telemetry strip."""

    def __init__(self, parent: tk.Widget) -> None:
        super().__init__(parent, bg=styles.BG_CANVAS)

        for col in range(5):
            self.columnconfigure(col, weight=1, uniform="kpi")

        self.card_net_worth = KpiCard(self, "Net Worth", styles.ACCENT_BRASS)
        self.card_assets = KpiCard(self, "Total Assets", styles.ACCENT_EMERALD)
        self.card_liabilities = KpiCard(self, "Total Liabilities", styles.ACCENT_ROSE)
        self.card_net_income = KpiCard(self, "Net Income (P&L)", styles.ACCENT_EMERALD)
        self.card_trial_balance = KpiCard(self, "Trial Balance", styles.ACCENT_EMERALD)

        cards = [
            self.card_net_worth,
            self.card_assets,
            self.card_liabilities,
            self.card_net_income,
            self.card_trial_balance,
        ]
        for idx, card in enumerate(cards):
            pad_l = 0 if idx == 0 else 5
            pad_r = 0 if idx == len(cards) - 1 else 5
            card.grid(row=0, column=idx, sticky="nsew", padx=(pad_l, pad_r))

    def update_from_statements(self, statements: FinancialStatements) -> None:
        curr = statements.base_currency
        self.card_net_worth.set_metric(
            format_money(statements.net_worth, curr),
            f"Assets − Liabilities ({curr})",
            styles.ACCENT_BRASS,
        )
        self.card_assets.set_metric(
            format_money(statements.total_assets, curr),
            f"{len(statements.asset_breakdown)} active asset accounts",
            styles.ACCENT_EMERALD,
        )
        self.card_liabilities.set_metric(
            format_money(statements.total_liabilities, curr),
            f"Equity: {format_money(statements.total_equity, curr)}",
            styles.ACCENT_ROSE,
        )

        inc_color = (
            styles.ACCENT_EMERALD
            if statements.net_income >= Decimal("0.00")
            else styles.ACCENT_ROSE
        )
        self.card_net_income.set_metric(
            format_money(statements.net_income, curr),
            f"In {format_money(statements.total_income, curr)} | Out {format_money(statements.total_expenses, curr)}",
            inc_color,
        )

        if statements.is_trial_balanced:
            self.card_trial_balance.set_metric(
                "⚖️ BALANCED",
                f"Dr/Cr: {format_money(statements.total_trial_debits, curr)}",
                styles.ACCENT_EMERALD,
            )
        else:
            delta = statements.total_trial_debits - statements.total_trial_credits
            self.card_trial_balance.set_metric(
                "⚠️ IMBALANCE",
                f"Delta: {format_money(delta, curr)}",
                styles.ACCENT_ROSE,
            )
