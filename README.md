<div align="center">

# ⚖️ Personal Offline Double-Entry Accounting Software

**100% Local, ACID-Backed Double-Entry Bookkeeping, Multi-Currency FX & Capital Asset Depreciation Studio for Windows 10/11**

[![Windows 10/11](https://img.shields.io/badge/Windows-10%20%2F%2011-0B120F?style=for-the-badge&logo=windows&logoColor=D4AF37)](https://www.microsoft.com/windows)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-0B120F?style=for-the-badge&logo=python&logoColor=10B981)](https://www.python.org/)
[![Exact Decimal](https://img.shields.io/badge/Math-Exact%20Decimal-131E19?style=for-the-badge&color=D4AF37)](#key-features)
[![Multi-Currency FX](https://img.shields.io/badge/FX-Multi--Currency%20Offline-131E19?style=for-the-badge&color=10B981)](#key-features)
[![Vault Encryption](https://img.shields.io/badge/Vault-PBKDF2%20%2B%20Fernet-131E19?style=for-the-badge&color=F59E0B)](#key-features)
[![Zero Telemetry](https://img.shields.io/badge/Privacy-Zero%20Cloud%20Telemetry-0B120F?style=for-the-badge&color=10B981)](#why-this-exists)
[![Packaging](https://img.shields.io/badge/Dist-PyInstaller%20%2B%20Inno%20Setup-131E19?style=for-the-badge&color=D4AF37)](#quickstart-guide)
[![License: MIT](https://img.shields.io/badge/License-MIT-0B120F?style=for-the-badge&color=94A3B8)](pyproject.toml)

</div>

---

## Why This Exists

Modern personal finance apps increasingly lock your most sensitive life data behind mandatory cloud accounts, third-party bank-credential aggregators, recurring monthly subscriptions, and opaque floating-point spreadsheets that drift by pennies over time.

**Personal Offline Double-Entry Accounting Software** restores complete financial sovereignty:

- **100% Offline & Zero Telemetry:** Your entire ledger lives in a single local SQLite database (`~/.personal_offline_ledger/personal_ledger.db`) with zero network calls, zero ads, and permanent local ownership.
- **Institutional Double-Entry Rigor:** Every transaction is validated with Python's exact `decimal.Decimal` arithmetic (never IEEE-754 `float`) and persisted inside ACID SQLite transactions (`WAL` mode + `PRAGMA foreign_keys = ON`). Every commit guarantees `sum(base_debits) == sum(base_credits)` and preserves the fundamental accounting equation: `Assets = Liabilities + Equity + Net Income`.
- **Global & Long-Term Wealth Ready:** Seamlessly tracks foreign-currency bank/brokerage accounts, historical FX rates, unrealized currency valuation shifts, and automated monthly capital asset depreciation.

---

## Key Features

- **Exact `Decimal` Double-Entry Core (`Debits == Credits`):** Rejects unbalanced entries with exact imbalance deltas, supports multi-split journal entries (e.g., gross salary -> net pay + tax withheld), and handles contra-accounts (`Accumulated Depreciation`) with inverted normal polarity.
- **ACID SQLite Vault:** Local `WAL`-mode SQLite database storing canonical decimal strings (`TEXT`) with foreign-key cascading deletes and atomic multi-table writes.
- **Offline Multi-Currency FX Engine:** Supports `USD`, `INR`, `EUR`, `GBP`, `JPY`, `CAD`, `AUD`, and `SGD` per account with dated historical FX rates, automatic direct/inverse/`USD`-pivot cross-rate resolution, live Base Currency switching, and **Unrealized FX Gain/Loss** tracking.
- **Automated Capital Asset Depreciation Studio:** Tracks personal capital assets (laptops, vehicles, studio equipment) using **Straight-Line** or **Declining-Balance** methods, previews period-by-period schedules converging cleanly to salvage value, and posts balanced `Depreciation Expense` / `Accumulated Depreciation` entries in one click with duplicate-period protection.
- **Live Financial Statements:** Real-time **Balance Sheet**, date-filtered **Income Statement (P&L)**, and **Trial Balance** with live accounting equation verification.
- **Pure-Tkinter Wealth Telemetry Charts:** Responsive `tk.Canvas` **Monthly Net Worth Trajectory** and **Asset Allocation Breakdown** charts styled in the bespoke **Deep Obsidian-Emerald & Burnished Brass-Ivory** theme (`#0B120F`, `#131E19`, `#D4AF37`, `#10B981`).
- **Bank CSV Statement Importer:** Maps standard bank CSV files (`Date`, `Description`, `Amount`) directly into balanced double-entry journal transactions.
- **Passphrase-Encrypted `.vault` Backups:** Creates hot SQLite snapshots encrypted with `PBKDF2HMAC` (SHA-256, 480,000 iterations) + `Fernet` (`POAV1` header) and restores them atomically with full SQLite header validation.
- **Forensic Exports & Demo Seeder:** One-click **General Ledger CSV** (`UTF-8-SIG`) and **Financial Statements JSON** exports, plus a one-click **Seed Demo Wealth Ledger** with 4 months of multi-currency transactions and depreciating assets.

---

## Architecture & Directory Structure

```text
personal-offline-accounting/
├── .env.example                       # Isolated local configuration defaults
├── pyproject.toml                     # Package metadata, runtime & dev dependencies
├── requirements.txt                   # Core runtime dependencies
├── run_local.bat                      # One-click Windows local source launcher
├── build_windows.spec                 # PyInstaller standalone .exe specification
├── assets/
│   └── app_icon.ico                   # Multi-resolution Obsidian-Brass vault icon
├── installer/
│   └── setup.iss                      # Inno Setup 6 Windows installer script
├── scripts/
│   ├── generate_icon.py               # Programmatic Pillow multi-size .ico generator
│   ├── build_exe.bat                  # Test + icon + PyInstaller build pipeline
│   └── build_installer.bat            # Full .exe + Inno Setup pipeline (with fallback)
├── src/
│   ├── main.py                        # Windows High-DPI entry point
│   ├── models/
│   │   └── accounting_models.py       # Exact Decimal dataclasses & enums
│   ├── utils/
│   │   ├── config.py                  # Studio paths, env loader & currency formatter
│   │   └── logger.py                  # Rotating file logger & GUI status queue
│   ├── core/
│   │   ├── ledger_db.py               # ACID SQLite WAL vault & schema CRUD
│   │   ├── accounting_engine.py       # Double-entry validator & statements engine
│   │   ├── currency_engine.py         # Historical FX resolver & unrealized FX delta
│   │   ├── depreciation_engine.py     # Straight-Line & Declining-Balance studio
│   │   ├── demo_seeder.py             # 4-month multi-currency demo wealth seeder
│   │   └── report_exporter.py         # Bank CSV import, CSV/JSON export & .vault crypto
│   └── gui/
│       ├── styles.py                  # Deep Obsidian-Emerald & Burnished Brass theme
│       ├── app.py                     # Main studio coordinator & modal dialogs
│       └── components/
│           ├── toolbar.py             # Studio action bar & base currency switcher
│           ├── kpi_strip.py           # 5-card personal wealth KPI telemetry strip
│           ├── wealth_charts.py       # Pure-Tkinter Net Worth & Asset Allocation charts
│           └── ledger_tabs.py         # 5-tab Journal, COA, Statements, FX & Depreciation
└── tests/
    ├── conftest.py                    # Isolated temporary SQLite vault fixture
    ├── test_accounting_and_db.py      # ACID rollback, double-entry & balance sheet tests
    ├── test_currency_and_depreciation.py  # FX cross-rates & depreciation schedule tests
    └── test_reports_and_demo.py       # Seeder, CSV import, export & vault crypto tests
```

---

## Quickstart Guide

### Option 1: Windows Installer (End Users)
1. Download `PersonalOfflineAccounting_Setup.exe` from the **GitHub Releases** page.
2. Run the installer to install into Program Files with Start Menu and optional Desktop shortcuts.
3. Launch **Personal Offline Accounting** and click **✨ Seed Demo Ledger** to explore immediately, or start adding your own accounts.

### Option 2: One-Click Local Source Launcher (`run_local.bat`)
1. Clone this repository:
   ```powershell
   git clone https://github.com/aniket296/personal-offline-accounting.git
   cd personal-offline-accounting
   ```
2. Double-click **`run_local.bat`** (automatically creates `.venv`, installs dependencies, generates the icon if needed, and launches the desktop studio).

### Option 3: Developer Terminal Setup
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m src.main
```

### Option 4: Rebuilding the Standalone `.exe` & Windows Installer
- **Build Standalone `.exe` (`dist\PersonalOfflineAccounting.exe`):**
  ```powershell
  scripts\build_exe.bat
  ```
- **Build Windows Installer (`dist_installer\PersonalOfflineAccounting_Setup.exe`):**
  ```powershell
  scripts\build_installer.bat
  ```
  *(Requires [Inno Setup 6](https://jrsoftware.org/isdl.php); if not installed, the script gracefully completes with the standalone `.exe` ready in `dist\`.)*

---

## Tech Stack & Automated Testing

| Layer | Technology | Purpose |
| :--- | :--- | :--- |
| **Core Language** | Python 3.11+ (`decimal`, `sqlite3`, `csv`, `json`) | Exact monetary math & zero external runtime bloat |
| **Storage Engine** | SQLite 3 (`WAL` mode, `foreign_keys = ON`) | 100% local ACID double-entry persistence |
| **Vault Cryptography** | `cryptography` (`PBKDF2HMAC` SHA-256 + `Fernet`) | Passphrase-protected `.vault` backup & restore |
| **Desktop UI** | Native `tkinter` / `ttk` + pure-Canvas charts | High-DPI Windows 10/11 Obsidian-Brass studio |
| **Asset & Config** | `Pillow`, `python-dotenv` | Multi-resolution `.ico` generation & `.env` config |
| **Testing & Packaging** | `pytest`, `PyInstaller`, Inno Setup 6 | Automated verification & native Windows distribution |

Run the full automated unit test suite anytime:
```powershell
pytest -v
```
