"""One-click realistic multi-currency personal wealth ledger demo seeder."""

from __future__ import annotations

from decimal import Decimal

from src.core.accounting_engine import DoubleEntryAccountingEngine
from src.core.currency_engine import CurrencyEngine
from src.core.depreciation_engine import DepreciationEngine
from src.core.ledger_db import LedgerDatabase
from src.models.accounting_models import (
    Account,
    AccountType,
    DepreciationMethod,
    Posting,
)


def seed_demo_ledger(
    db: LedgerDatabase,
    fx_engine: CurrencyEngine,
    accounting_engine: DoubleEntryAccountingEngine,
    depr_engine: DepreciationEngine,
) -> dict[str, int]:
    """Reset the vault and populate 4 months of realistic multi-currency personal wealth data."""
    db.clear_all_data()
    db.set_setting("base_currency", "USD")

    # 1. Chart of Accounts
    acct_specs = [
        # Assets
        ("1010", "Assets:Bank:Checking", AccountType.ASSET, "USD", False),
        ("1020", "Assets:Bank:High-Yield Savings", AccountType.ASSET, "USD", False),
        ("1030", "Assets:Investments:Global Brokerage (EUR)", AccountType.ASSET, "EUR", False),
        ("1040", "Assets:Bank:India NRE Savings (INR)", AccountType.ASSET, "INR", False),
        ("1510", "Assets:Capital:Computer Equipment", AccountType.ASSET, "USD", False),
        ("1520", "Assets:Capital:Personal Vehicle", AccountType.ASSET, "USD", False),
        ("1590", "Assets:Capital:Accumulated Depreciation", AccountType.ASSET, "USD", True),
        # Liabilities
        ("2010", "Liabilities:Credit Card", AccountType.LIABILITY, "USD", False),
        ("2020", "Liabilities:Auto Loan", AccountType.LIABILITY, "USD", False),
        # Equity
        ("3000", "Equity:Opening Balances", AccountType.EQUITY, "USD", False),
        # Income
        ("4010", "Income:Salary", AccountType.INCOME, "USD", False),
        ("4020", "Income:Consulting (EUR)", AccountType.INCOME, "EUR", False),
        ("4030", "Income:Dividend & Interest", AccountType.INCOME, "USD", False),
        # Expenses
        ("5010", "Expenses:Housing & Rent", AccountType.EXPENSE, "USD", False),
        ("5020", "Expenses:Groceries & Dining", AccountType.EXPENSE, "USD", False),
        ("5030", "Expenses:Utilities & Internet", AccountType.EXPENSE, "USD", False),
        ("5040", "Expenses:Income Tax Withheld", AccountType.EXPENSE, "USD", False),
        ("5090", "Expenses:Depreciation Expense", AccountType.EXPENSE, "USD", False),
    ]

    accounts: dict[str, Account] = {}
    for code, name, atype, curr, is_contra in acct_specs:
        acct = db.create_account(
            Account(
                account_id=None,
                code=code,
                name=name,
                account_type=atype,
                currency=curr,
                is_contra=is_contra,
            )
        )
        accounts[code] = acct

    def aid(code: str) -> int:
        val = accounts[code].account_id
        assert val is not None
        return val

    # 2. Historical FX Rates across 4 months (EUR->USD, INR->USD, GBP->USD, plus extra currencies)
    fx_schedule = [
        ("EUR", "USD", "1.080000", "2026-01-01"),
        ("INR", "USD", "0.012000", "2026-01-01"),
        ("GBP", "USD", "1.260000", "2026-01-01"),
        ("EUR", "USD", "1.095000", "2026-02-01"),
        ("INR", "USD", "0.011900", "2026-02-01"),
        ("GBP", "USD", "1.275000", "2026-02-01"),
        ("EUR", "USD", "1.110000", "2026-03-01"),
        ("INR", "USD", "0.012100", "2026-03-01"),
        ("GBP", "USD", "1.285000", "2026-03-01"),
        ("EUR", "USD", "1.125000", "2026-04-01"),
        ("INR", "USD", "0.012200", "2026-04-01"),
        ("GBP", "USD", "1.290000", "2026-04-01"),
    ]
    for src, dst, rate_str, eff_date in fx_schedule:
        fx_engine.set_rate(src, dst, Decimal(rate_str), eff_date)

    entries_posted = 0

    def post(entry_date: str, desc: str, ref: str, lines: list[Posting]) -> None:
        nonlocal entries_posted
        accounting_engine.validate_and_post_entry(
            entry_date=entry_date,
            description=desc,
            reference=ref,
            postings=lines,
            base_currency="USD",
        )
        entries_posted += 1

    # 3. Opening Balances (2026-01-01)
    # Checking $14,500 + Savings $32,000 + EUR Brokerage €10,000 ($10,800) + INR NRE ₹500,000 ($6,000)
    # Total Opening Assets = $63,300; Credit Card $1,200; Net Opening Equity = $62,100
    post(
        "2026-01-01",
        "Opening Personal Wealth Balances",
        "OPEN-2026",
        [
            Posting(account_id=aid("1010"), currency="USD", debit=Decimal("14500.00")),
            Posting(account_id=aid("1020"), currency="USD", debit=Decimal("32000.00")),
            Posting(account_id=aid("1030"), currency="EUR", debit=Decimal("10000.00")),
            Posting(account_id=aid("1040"), currency="INR", debit=Decimal("500000.00")),
            Posting(account_id=aid("2010"), currency="USD", credit=Decimal("1200.00")),
            Posting(account_id=aid("3000"), currency="USD", credit=Decimal("62100.00")),
        ],
    )

    # Capital Purchases in January 2026
    post(
        "2026-01-05",
        "Purchase Workstation Laptop Pro",
        "CAP-LAPTOP-01",
        [
            Posting(account_id=aid("1510"), currency="USD", debit=Decimal("3600.00")),
            Posting(account_id=aid("1010"), currency="USD", credit=Decimal("3600.00")),
        ],
    )
    post(
        "2026-01-10",
        "Purchase Personal Sedan ($5,000 down + $20,000 Auto Loan)",
        "CAP-SEDAN-01",
        [
            Posting(account_id=aid("1520"), currency="USD", debit=Decimal("25000.00")),
            Posting(account_id=aid("1010"), currency="USD", credit=Decimal("5000.00")),
            Posting(account_id=aid("2020"), currency="USD", credit=Decimal("20000.00")),
        ],
    )

    # 4 Months of Recurring Personal Cashflows (Jan - Apr 2026)
    monthly_cycles = [
        ("2026-01", "8500.00", "2125.00", "2200.00", "680.00", "195.00", "450.00", "145.00"),
        ("2026-02", "8500.00", "2125.00", "2200.00", "720.00", "190.00", "450.00", "152.00"),
        ("2026-03", "8800.00", "2200.00", "2200.00", "640.00", "185.00", "450.00", "160.00"),
        ("2026-04", "8800.00", "2200.00", "2200.00", "710.00", "192.00", "450.00", "168.00"),
    ]

    for ym, gross_sal, tax_wh, rent, groceries, utils, loan_pmt, interest in monthly_cycles:
        net_sal = Decimal(gross_sal) - Decimal(tax_wh)
        # Multi-split Salary entry (Checking + Tax Withheld = Gross Salary)
        post(
            f"{ym}-15",
            f"Monthly Salary Payroll ({ym})",
            f"PAY-{ym}",
            [
                Posting(account_id=aid("1010"), currency="USD", debit=net_sal, memo="Net take-home pay"),
                Posting(account_id=aid("5040"), currency="USD", debit=Decimal(tax_wh), memo="Federal/State tax"),
                Posting(account_id=aid("4010"), currency="USD", credit=Decimal(gross_sal), memo="Gross salary"),
            ],
        )
        # Rent & Utilities
        post(
            f"{ym}-18",
            f"Monthly Rent & Utilities ({ym})",
            f"HOUS-{ym}",
            [
                Posting(account_id=aid("5010"), currency="USD", debit=Decimal(rent)),
                Posting(account_id=aid("5030"), currency="USD", debit=Decimal(utils)),
                Posting(account_id=aid("1010"), currency="USD", credit=Decimal(rent) + Decimal(utils)),
            ],
        )
        # Groceries on Credit Card
        post(
            f"{ym}-22",
            f"Groceries & Dining ({ym})",
            f"CC-{ym}",
            [
                Posting(account_id=aid("5020"), currency="USD", debit=Decimal(groceries)),
                Posting(account_id=aid("2010"), currency="USD", credit=Decimal(groceries)),
            ],
        )
        # Pay down Credit Card & Auto Loan + Savings Transfer
        post(
            f"{ym}-25",
            f"Debt Payments & Savings Allocation ({ym})",
            f"PMT-{ym}",
            [
                Posting(account_id=aid("2010"), currency="USD", debit=Decimal(groceries), memo="Pay CC statement"),
                Posting(account_id=aid("2020"), currency="USD", debit=Decimal(loan_pmt), memo="Auto loan principal"),
                Posting(account_id=aid("1020"), currency="USD", debit=Decimal("1200.00"), memo="High-yield transfer"),
                Posting(
                    account_id=aid("1010"),
                    currency="USD",
                    credit=Decimal(groceries) + Decimal(loan_pmt) + Decimal("1200.00"),
                ),
            ],
        )
        # Monthly Savings Interest
        post(
            f"{ym}-28",
            f"High-Yield Savings Interest ({ym})",
            f"INT-{ym}",
            [
                Posting(account_id=aid("1020"), currency="USD", debit=Decimal(interest)),
                Posting(account_id=aid("4030"), currency="USD", credit=Decimal(interest)),
            ],
        )

    # Multi-Currency EUR Consulting Invoices (in Feb & Apr 2026)
    post(
        "2026-02-20",
        "European Advisory Retainer (EUR)",
        "INV-EU-01",
        [
            Posting(account_id=aid("1030"), currency="EUR", debit=Decimal("2000.00")),
            Posting(account_id=aid("4020"), currency="EUR", credit=Decimal("2000.00")),
        ],
    )
    post(
        "2026-04-12",
        "European Architecture Audit (EUR)",
        "INV-EU-02",
        [
            Posting(account_id=aid("1030"), currency="EUR", debit=Decimal("1500.00")),
            Posting(account_id=aid("4020"), currency="EUR", credit=Decimal("1500.00")),
        ],
    )

    # 4. Register 2 Depreciable Capital Assets & post initial depreciation periods
    laptop = depr_engine.register_asset(
        name="Workstation Laptop Pro",
        purchase_date="2026-01-05",
        cost=Decimal("3600.00"),
        salvage_value=Decimal("360.00"),
        useful_life_months=36,
        method=DepreciationMethod.STRAIGHT_LINE,
        asset_account_id=aid("1510"),
        accum_depr_account_id=aid("1590"),
        depr_expense_account_id=aid("5090"),
        currency="USD",
    )
    sedan = depr_engine.register_asset(
        name="Personal Sedan",
        purchase_date="2026-01-10",
        cost=Decimal("25000.00"),
        salvage_value=Decimal("5000.00"),
        useful_life_months=60,
        method=DepreciationMethod.DECLINING_BALANCE,
        annual_rate_pct=Decimal("20.00"),
        asset_account_id=aid("1520"),
        accum_depr_account_id=aid("1590"),
        depr_expense_account_id=aid("5090"),
        currency="USD",
    )

    depr_periods_posted = 0
    for asset_obj in (laptop, sedan):
        assert asset_obj.asset_id is not None
        for _ in range(3):
            depr_engine.post_next_depreciation_period(asset_obj.asset_id, accounting_engine)
            depr_periods_posted += 1

    return {
        "accounts_created": len(accounts),
        "fx_rates_created": len(fx_schedule),
        "entries_posted": entries_posted + depr_periods_posted,
        "assets_registered": 2,
        "depreciation_periods_posted": depr_periods_posted,
    }
