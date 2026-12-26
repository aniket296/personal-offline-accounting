"""Pure-Tkinter Canvas visualizations for Monthly Net Worth Trajectory and Asset Allocation."""

from __future__ import annotations

import tkinter as tk
from decimal import Decimal

from src.gui import styles
from src.models.accounting_models import FinancialStatements
from src.utils.config import CURRENCY_SYMBOLS, format_money

_BAR_PALETTE = [
    styles.ACCENT_EMERALD,
    styles.ACCENT_BRASS,
    styles.ACCENT_CYAN,
    "#34D399",
    "#FBBF24",
    "#60A5FA",
]


def _compact_axis_label(val: float, currency: str) -> str:
    sym = CURRENCY_SYMBOLS.get(currency.upper(), "")
    sign = "-" if val < 0 else ""
    av = abs(val)
    if av >= 1_000_000:
        return f"{sign}{sym}{av / 1_000_000:.1f}M"
    if av >= 1_000:
        return f"{sign}{sym}{av / 1_000:.1f}k"
    return f"{sign}{sym}{av:.0f}"


class WealthChartsPanel(tk.Frame):
    """Side-by-side responsive tk.Canvas charts for Net Worth Trajectory & Asset Allocation."""

    def __init__(self, parent: tk.Widget, height: int = 215) -> None:
        super().__init__(parent, bg=styles.BG_CANVAS)
        self.columnconfigure(0, weight=1, uniform="chart")
        self.columnconfigure(1, weight=1, uniform="chart")

        self._base_currency: str = "USD"
        self._monthly_net_worth: list[tuple[str, Decimal]] = []
        self._asset_breakdown: dict[str, Decimal] = {}

        # Left Card: Monthly Net Worth Trajectory
        left_card = tk.Frame(
            self,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        left_card.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        tk.Label(
            left_card,
            text="📈 Monthly Net Worth Trajectory",
            bg=styles.BG_SURFACE,
            fg=styles.ACCENT_BRASS,
            font=styles.FONT_SUBTITLE,
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))

        self.net_worth_canvas = tk.Canvas(
            left_card,
            bg=styles.BG_INPUT,
            highlightthickness=0,
            height=height,
        )
        self.net_worth_canvas.pack(fill=tk.BOTH, expand=True)
        self.net_worth_canvas.bind("<Configure>", lambda _e: self._draw_net_worth_chart())

        # Right Card: Asset Allocation Breakdown
        right_card = tk.Frame(
            self,
            bg=styles.BG_SURFACE,
            highlightbackground=styles.BORDER,
            highlightthickness=1,
            padx=10,
            pady=8,
        )
        right_card.grid(row=0, column=1, sticky="nsew", padx=(5, 0))
        tk.Label(
            right_card,
            text="🏦 Asset Allocation Breakdown",
            bg=styles.BG_SURFACE,
            fg=styles.ACCENT_EMERALD,
            font=styles.FONT_SUBTITLE,
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))

        self.allocation_canvas = tk.Canvas(
            right_card,
            bg=styles.BG_INPUT,
            highlightthickness=0,
            height=height,
        )
        self.allocation_canvas.pack(fill=tk.BOTH, expand=True)
        self.allocation_canvas.bind("<Configure>", lambda _e: self._draw_allocation_chart())

    def update_from_statements(self, statements: FinancialStatements) -> None:
        self._base_currency = statements.base_currency
        self._monthly_net_worth = list(statements.monthly_net_worth)
        self._asset_breakdown = dict(statements.asset_breakdown)
        self._draw_net_worth_chart()
        self._draw_allocation_chart()

    def _draw_net_worth_chart(self) -> None:
        c = self.net_worth_canvas
        c.delete("all")
        w = max(c.winfo_width(), 320)
        h = max(c.winfo_height(), 160)

        if not self._monthly_net_worth:
            c.create_text(
                w / 2,
                h / 2,
                text="No monthly ledger history yet.\nPost journal entries or click '✨ Seed Demo Ledger'.",
                fill=styles.TEXT_MUTED,
                font=styles.FONT_BODY,
                justify="center",
            )
            return

        pad_l, pad_r, pad_t, pad_b = 68, 24, 22, 32
        plot_w = max(w - pad_l - pad_r, 40)
        plot_h = max(h - pad_t - pad_b, 40)

        vals = [float(v) for _, v in self._monthly_net_worth]
        min_v = min(vals)
        max_v = max(vals)

        # Safely pad flat or single-value series to avoid division by zero
        if max_v == min_v:
            delta = max(abs(max_v) * 0.15, 100.0)
            y_min = min_v - delta
            y_max = max_v + delta
        else:
            margin = (max_v - min_v) * 0.14
            y_min = min_v - margin
            y_max = max_v + margin

        y_span = y_max - y_min if (y_max - y_min) > 0 else 1.0

        def map_y(v: float) -> float:
            return pad_t + plot_h * (1.0 - (v - y_min) / y_span)

        # Horizontal gridlines & Y-axis labels
        grid_steps = 4
        for step in range(grid_steps + 1):
            frac = step / grid_steps
            y_val = y_min + y_span * frac
            gy = map_y(y_val)
            c.create_line(pad_l, gy, w - pad_r, gy, fill=styles.BORDER, dash=(2, 4))
            c.create_text(
                pad_l - 8,
                gy,
                text=_compact_axis_label(y_val, self._base_currency),
                fill=styles.TEXT_MUTED,
                font=styles.FONT_SMALL,
                anchor="e",
            )

        # Zero baseline if visible inside range
        if y_min < 0.0 < y_max:
            zy = map_y(0.0)
            c.create_line(pad_l, zy, w - pad_r, zy, fill=styles.ACCENT_ROSE, width=1, dash=(4, 3))

        # Compute plot points
        n = len(self._monthly_net_worth)
        points: list[tuple[float, float, str, Decimal]] = []
        for idx, (ym, dec_val) in enumerate(self._monthly_net_worth):
            if n == 1:
                px = pad_l + plot_w / 2.0
            else:
                px = pad_l + (plot_w * idx) / (n - 1)
            py = map_y(float(dec_val))
            points.append((px, py, ym, dec_val))

        # Subtle area polygon under line when >= 2 points
        if n >= 2:
            base_y = pad_t + plot_h
            poly_coords: list[float] = [points[0][0], base_y]
            for px, py, _, _ in points:
                poly_coords.extend([px, py])
            poly_coords.extend([points[-1][0], base_y])
            c.create_polygon(
                poly_coords,
                fill="#1E281B",
                outline="",
            )

            line_coords: list[float] = []
            for px, py, _, _ in points:
                line_coords.extend([px, py])
            c.create_line(
                line_coords,
                fill=styles.ACCENT_BRASS,
                width=2.5,
                smooth=True if n >= 3 else False,
            )

        # Data markers, value badges, and X-axis month labels
        for idx, (px, py, ym, dec_val) in enumerate(points):
            c.create_oval(
                px - 5, py - 5, px + 5, py + 5,
                fill=styles.ACCENT_BRASS,
                outline=styles.BG_CANVAS,
                width=2,
            )
            # Show value above point for first, last, or when <= 6 points
            if n <= 6 or idx in (0, n - 1):
                c.create_text(
                    px,
                    max(py - 12, 10),
                    text=_compact_axis_label(float(dec_val), self._base_currency),
                    fill=styles.TEXT_PRIMARY,
                    font=(styles.FONT_MONO, 8, "bold"),
                )
            # X-axis month label
            if n <= 8 or idx % max(1, n // 6) == 0 or idx == n - 1:
                c.create_text(
                    px,
                    h - 12,
                    text=ym,
                    fill=styles.TEXT_MUTED,
                    font=styles.FONT_SMALL,
                )

    def _draw_allocation_chart(self) -> None:
        c = self.allocation_canvas
        c.delete("all")
        w = max(c.winfo_width(), 320)
        h = max(c.winfo_height(), 160)

        positive_assets = [
            (name, val) for name, val in self._asset_breakdown.items() if val > Decimal("0.00")
        ]
        if not positive_assets:
            c.create_text(
                w / 2,
                h / 2,
                text="No positive asset balances to chart.",
                fill=styles.TEXT_MUTED,
                font=styles.FONT_BODY,
                justify="center",
            )
            return

        positive_assets.sort(key=lambda item: item[1], reverse=True)
        top_items = positive_assets[:6]
        total_val = sum((v for _, v in positive_assets), Decimal("0.00"))
        if total_val <= Decimal("0.00"):
            return

        pad_l, pad_r, pad_t, pad_b = 12, 14, 10, 10
        row_count = len(top_items)
        avail_h = max(h - pad_t - pad_b, 80)
        row_h = avail_h / max(row_count, 1)
        bar_max_w = max(w - pad_l - pad_r, 80)

        for idx, (full_name, val) in enumerate(top_items):
            y0 = pad_t + idx * row_h
            pct = float((val / total_val) * Decimal("100"))
            short_name = full_name.split(":")[-1] if ":" in full_name else full_name
            if len(short_name) > 26:
                short_name = short_name[:25] + "…"

            color = _BAR_PALETTE[idx % len(_BAR_PALETTE)]

            # Top label row: Account Name (left) + Formatted Value & Share % (right)
            c.create_text(
                pad_l,
                y0 + 7,
                text=short_name,
                fill=styles.TEXT_PRIMARY,
                font=styles.FONT_SMALL,
                anchor="w",
            )
            c.create_text(
                w - pad_r,
                y0 + 7,
                text=f"{format_money(val, self._base_currency)} ({pct:.1f}%)",
                fill=styles.TEXT_MUTED,
                font=(styles.FONT_MONO, 8),
                anchor="e",
            )

            # Bar track & fill
            bar_y0 = y0 + 16
            bar_y1 = min(y0 + row_h - 6, bar_y0 + 11)
            c.create_rectangle(
                pad_l, bar_y0, pad_l + bar_max_w, bar_y1,
                fill=styles.BG_SURFACE,
                outline=styles.BORDER,
                width=1,
            )
            fill_w = max(4.0, bar_max_w * (pct / 100.0))
            c.create_rectangle(
                pad_l, bar_y0, pad_l + fill_w, bar_y1,
                fill=color,
                outline="",
            )
