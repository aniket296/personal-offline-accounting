"""Deep Obsidian-Emerald & Burnished Brass-Ivory theme configuration for Tkinter/TTK."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

# Bespoke Studio Palette
BG_CANVAS = "#0B120F"      # Deep Obsidian-Emerald Canvas
BG_SURFACE = "#131E19"     # Elevated Panel / Card Surface
BG_INPUT = "#0F1915"       # Input & Treeview Row Surface
BG_ALT_ROW = "#16241E"     # Subtle Alternate Row Tint
BORDER = "#23352D"         # Structural Border / Divider

ACCENT_BRASS = "#D4AF37"   # Primary Brand Accent / Wealth Highlights & Primary Actions
ACCENT_BRASS_HOVER = "#E5C354"
ACCENT_EMERALD = "#10B981" # Assets, Income & Balanced Trial Balance
ACCENT_AMBER = "#F59E0B"   # FX Shifts / Pending Depreciation Warning Badge
ACCENT_ROSE = "#FB7185"    # Liabilities, Expenses & Out-Of-Balance Alert
ACCENT_CYAN = "#38BDF8"    # Secondary chart series tone

TEXT_PRIMARY = "#F5F5F0"   # Warm Ivory
TEXT_MUTED = "#94A3B8"     # Muted Slate

FONT_FAMILY = "Segoe UI"
FONT_MONO = "Consolas"

FONT_TITLE = (FONT_FAMILY, 13, "bold")
FONT_SUBTITLE = (FONT_FAMILY, 10, "bold")
FONT_BODY = (FONT_FAMILY, 9)
FONT_SMALL = (FONT_FAMILY, 8)
FONT_KPI_LABEL = (FONT_FAMILY, 8, "bold")
FONT_KPI_VALUE = (FONT_MONO, 14, "bold")
FONT_MONO_BODY = (FONT_MONO, 9)
FONT_MONO_BOLD = (FONT_MONO, 9, "bold")


def apply_obsidian_brass_theme(root: tk.Tk) -> ttk.Style:
    """Configure the clam ttk theme with the Deep Obsidian-Emerald & Burnished Brass palette."""
    root.configure(bg=BG_CANVAS)

    # Option database for native dropdown popups & menus
    root.option_add("*TCombobox*Listbox.background", BG_SURFACE)
    root.option_add("*TCombobox*Listbox.foreground", TEXT_PRIMARY)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT_BRASS)
    root.option_add("*TCombobox*Listbox.selectForeground", BG_CANVAS)

    style = ttk.Style(root)
    style.theme_use("clam")

    style.configure(
        ".",
        background=BG_CANVAS,
        foreground=TEXT_PRIMARY,
        bordercolor=BORDER,
        darkcolor=BG_SURFACE,
        lightcolor=BG_SURFACE,
        troughcolor=BG_CANVAS,
        focuscolor=ACCENT_BRASS,
        font=FONT_BODY,
    )

    # Frames
    style.configure("TFrame", background=BG_CANVAS)
    style.configure("Card.TFrame", background=BG_SURFACE, relief="flat")
    style.configure("Toolbar.TFrame", background=BG_SURFACE)

    # Labels
    style.configure("TLabel", background=BG_CANVAS, foreground=TEXT_PRIMARY, font=FONT_BODY)
    style.configure("Card.TLabel", background=BG_SURFACE, foreground=TEXT_PRIMARY, font=FONT_BODY)
    style.configure("Muted.TLabel", background=BG_SURFACE, foreground=TEXT_MUTED, font=FONT_SMALL)
    style.configure("Section.TLabel", background=BG_SURFACE, foreground=ACCENT_BRASS, font=FONT_SUBTITLE)
    style.configure("Status.TLabel", background=BG_SURFACE, foreground=TEXT_MUTED, font=FONT_SMALL)

    # Buttons
    style.configure(
        "TButton",
        background=BG_ALT_ROW,
        foreground=TEXT_PRIMARY,
        bordercolor=BORDER,
        borderwidth=1,
        padding=(10, 5),
        font=FONT_BODY,
    )
    style.map(
        "TButton",
        background=[("active", BORDER), ("pressed", BG_CANVAS)],
        foreground=[("disabled", TEXT_MUTED)],
    )

    style.configure(
        "Primary.TButton",
        background=ACCENT_BRASS,
        foreground=BG_CANVAS,
        bordercolor=ACCENT_BRASS,
        borderwidth=1,
        padding=(12, 5),
        font=(FONT_FAMILY, 9, "bold"),
    )
    style.map(
        "Primary.TButton",
        background=[("active", ACCENT_BRASS_HOVER), ("pressed", "#B5932A")],
        foreground=[("disabled", BG_SURFACE)],
    )

    style.configure(
        "Emerald.TButton",
        background=ACCENT_EMERALD,
        foreground=BG_CANVAS,
        bordercolor=ACCENT_EMERALD,
        borderwidth=1,
        padding=(10, 5),
        font=(FONT_FAMILY, 9, "bold"),
    )
    style.map(
        "Emerald.TButton",
        background=[("active", "#34D399"), ("pressed", "#059669")],
    )

    style.configure(
        "Danger.TButton",
        background="#3B1A22",
        foreground=ACCENT_ROSE,
        bordercolor=ACCENT_ROSE,
        borderwidth=1,
        padding=(10, 5),
        font=FONT_BODY,
    )
    style.map(
        "Danger.TButton",
        background=[("active", "#55222E")],
    )

    # Inputs (Entry & Combobox)
    style.configure(
        "TEntry",
        fieldbackground=BG_INPUT,
        foreground=TEXT_PRIMARY,
        insertcolor=ACCENT_BRASS,
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        padding=(6, 4),
    )
    style.configure(
        "Mono.TEntry",
        fieldbackground=BG_INPUT,
        foreground=TEXT_PRIMARY,
        insertcolor=ACCENT_BRASS,
        bordercolor=BORDER,
        font=FONT_MONO_BODY,
        padding=(6, 4),
    )
    style.configure(
        "TCombobox",
        fieldbackground=BG_INPUT,
        background=BG_ALT_ROW,
        foreground=TEXT_PRIMARY,
        arrowcolor=ACCENT_BRASS,
        bordercolor=BORDER,
        padding=(6, 4),
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", BG_INPUT)],
        foreground=[("readonly", TEXT_PRIMARY)],
        selectbackground=[("readonly", BG_INPUT)],
        selectforeground=[("readonly", TEXT_PRIMARY)],
    )

    style.configure(
        "TCheckbutton",
        background=BG_SURFACE,
        foreground=TEXT_PRIMARY,
        font=FONT_BODY,
    )
    style.map(
        "TCheckbutton",
        background=[("active", BG_SURFACE)],
        foreground=[("active", ACCENT_BRASS)],
    )

    # Notebook Tabs
    style.configure(
        "TNotebook",
        background=BG_CANVAS,
        bordercolor=BORDER,
        tabmargins=[2, 4, 2, 0],
    )
    style.configure(
        "TNotebook.Tab",
        background=BG_SURFACE,
        foreground=TEXT_MUTED,
        bordercolor=BORDER,
        padding=(14, 7),
        font=(FONT_FAMILY, 9, "bold"),
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", BG_ALT_ROW), ("active", BORDER)],
        foreground=[("selected", ACCENT_BRASS), ("active", TEXT_PRIMARY)],
    )

    # Treeview
    style.configure(
        "Treeview",
        background=BG_INPUT,
        foreground=TEXT_PRIMARY,
        fieldbackground=BG_INPUT,
        bordercolor=BORDER,
        rowheight=25,
        font=FONT_MONO_BODY,
    )
    style.configure(
        "Treeview.Heading",
        background=BG_SURFACE,
        foreground=ACCENT_BRASS,
        bordercolor=BORDER,
        relief="flat",
        font=(FONT_FAMILY, 9, "bold"),
        padding=(6, 5),
    )
    style.map(
        "Treeview",
        background=[("selected", "#243B31")],
        foreground=[("selected", TEXT_PRIMARY)],
    )
    style.map(
        "Treeview.Heading",
        background=[("active", BORDER)],
    )

    # Scrollbars
    style.configure(
        "Vertical.TScrollbar",
        background=BG_SURFACE,
        troughcolor=BG_CANVAS,
        bordercolor=BORDER,
        arrowcolor=TEXT_MUTED,
    )
    style.configure(
        "Horizontal.TScrollbar",
        background=BG_SURFACE,
        troughcolor=BG_CANVAS,
        bordercolor=BORDER,
        arrowcolor=TEXT_MUTED,
    )

    return style
