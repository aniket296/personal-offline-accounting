"""Strongly-typed Decimal domain models for double-entry bookkeeping."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any, Optional


class AccountType(str, Enum):
    """Standard five-pillar double-entry account classification."""

    ASSET = "Asset"
    LIABILITY = "Liability"
    EQUITY = "Equity"
    INCOME = "Income"
    EXPENSE = "Expense"

    @property
    def is_debit_normal(self) -> bool:
        """Return True for debit-normal account types (Asset, Expense)."""
        return self in (AccountType.ASSET, AccountType.EXPENSE)


class DepreciationMethod(str, Enum):
    """Supported capital asset depreciation calculation methods."""

    STRAIGHT_LINE = "Straight-Line"
    DECLINING_BALANCE = "Declining-Balance"


@dataclass
class Account:
    """Chart of Accounts entry supporting multi-currency and contra polarity."""

    account_id: Optional[int]
    code: str
    name: str
    account_type: AccountType
    currency: str = "USD"
    parent_id: Optional[int] = None
    is_contra: bool = False
    active: bool = True

    @property
    def normal_is_debit(self) -> bool:
        """Return effective normal balance side, inverting when is_contra=True."""
        base_normal = self.account_type.is_debit_normal
        return (not base_normal) if self.is_contra else base_normal

    def to_dict(self) -> dict[str, Any]:
        return {
            "account_id": self.account_id,
            "code": self.code,
            "name": self.name,
            "account_type": self.account_type.value,
            "currency": self.currency,
            "parent_id": self.parent_id,
            "is_contra": self.is_contra,
            "active": self.active,
            "normal_is_debit": self.normal_is_debit,
        }


@dataclass
class Posting:
    """Single debit or credit line inside a JournalEntry."""

    posting_id: Optional[int] = None
    entry_id: Optional[int] = None
    account_id: int = 0
    account_name: str = ""
    currency: str = "USD"
    debit: Decimal = Decimal("0.00")
    credit: Decimal = Decimal("0.00")
    fx_rate: Decimal = Decimal("1.000000")
    base_debit: Decimal = Decimal("0.00")
    base_credit: Decimal = Decimal("0.00")
    memo: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "posting_id": self.posting_id,
            "entry_id": self.entry_id,
            "account_id": self.account_id,
            "account_name": self.account_name,
            "currency": self.currency,
            "debit": str(self.debit),
            "credit": str(self.credit),
            "fx_rate": str(self.fx_rate),
            "base_debit": str(self.base_debit),
            "base_credit": str(self.base_credit),
            "memo": self.memo,
        }


@dataclass
class JournalEntry:
    """Balanced multi-split double-entry transaction."""

    entry_id: Optional[int]
    entry_date: str
    description: str
    reference: str = ""
    postings: list[Posting] = field(default_factory=list)
    created_at: str = ""

    @property
    def total_base_debits(self) -> Decimal:
        return sum((p.base_debit for p in self.postings), Decimal("0.00"))

    @property
    def total_base_credits(self) -> Decimal:
        return sum((p.base_credit for p in self.postings), Decimal("0.00"))

    @property
    def is_balanced(self) -> bool:
        return (
            len(self.postings) >= 2
            and self.total_base_debits > Decimal("0.00")
            and self.total_base_debits == self.total_base_credits
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "entry_id": self.entry_id,
            "entry_date": self.entry_date,
            "description": self.description,
            "reference": self.reference,
            "created_at": self.created_at,
            "total_base_debits": str(self.total_base_debits),
            "total_base_credits": str(self.total_base_credits),
            "is_balanced": self.is_balanced,
            "postings": [p.to_dict() for p in self.postings],
        }


@dataclass
class FxRate:
    """Dated offline exchange rate between two ISO currencies."""

    rate_id: Optional[int]
    from_currency: str
    to_currency: str
    rate: Decimal
    effective_date: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "rate_id": self.rate_id,
            "from_currency": self.from_currency,
            "to_currency": self.to_currency,
            "rate": str(self.rate),
            "effective_date": self.effective_date,
        }


@dataclass
class DepreciableAsset:
    """Personal capital asset tracked for automated periodic depreciation."""

    asset_id: Optional[int]
    name: str
    purchase_date: str
    cost: Decimal
    salvage_value: Decimal
    useful_life_months: int
    method: DepreciationMethod
    annual_rate_pct: Decimal = Decimal("20.00")
    currency: str = "USD"
    asset_account_id: int = 0
    accum_depr_account_id: int = 0
    depr_expense_account_id: int = 0
    months_posted: int = 0
    accumulated_depreciation: Decimal = Decimal("0.00")

    @property
    def net_book_value(self) -> Decimal:
        nbv = self.cost - self.accumulated_depreciation
        return nbv if nbv >= self.salvage_value else self.salvage_value

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset_id": self.asset_id,
            "name": self.name,
            "purchase_date": self.purchase_date,
            "cost": str(self.cost),
            "salvage_value": str(self.salvage_value),
            "useful_life_months": self.useful_life_months,
            "method": self.method.value,
            "annual_rate_pct": str(self.annual_rate_pct),
            "currency": self.currency,
            "asset_account_id": self.asset_account_id,
            "accum_depr_account_id": self.accum_depr_account_id,
            "depr_expense_account_id": self.depr_expense_account_id,
            "months_posted": self.months_posted,
            "accumulated_depreciation": str(self.accumulated_depreciation),
            "net_book_value": str(self.net_book_value),
        }


@dataclass
class DepreciationPeriod:
    """Single monthly row in an asset's depreciation schedule."""

    period_number: int
    period_date: str
    depreciation_amount: Decimal
    accumulated_depreciation: Decimal
    ending_book_value: Decimal
    posted: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "period_number": self.period_number,
            "period_date": self.period_date,
            "depreciation_amount": str(self.depreciation_amount),
            "accumulated_depreciation": str(self.accumulated_depreciation),
            "ending_book_value": str(self.ending_book_value),
            "posted": self.posted,
        }


@dataclass
class TrialBalanceRow:
    """Account balance row in the Trial Balance report."""

    account_id: int
    code: str
    name: str
    account_type: AccountType
    currency: str
    native_balance: Decimal
    base_debit: Decimal
    base_credit: Decimal
    base_balance: Decimal

    def to_dict(self) -> dict[str, Any]:
        return {
            "account_id": self.account_id,
            "code": self.code,
            "name": self.name,
            "account_type": self.account_type.value,
            "currency": self.currency,
            "native_balance": str(self.native_balance),
            "base_debit": str(self.base_debit),
            "base_credit": str(self.base_credit),
            "base_balance": str(self.base_balance),
        }


@dataclass
class FinancialStatements:
    """Aggregated Trial Balance, Balance Sheet, Income Statement, and wealth telemetry."""

    as_of_date: str
    base_currency: str
    trial_balance: list[TrialBalanceRow]
    total_trial_debits: Decimal
    total_trial_credits: Decimal
    is_trial_balanced: bool
    total_assets: Decimal
    total_liabilities: Decimal
    total_equity: Decimal
    total_income: Decimal
    total_expenses: Decimal
    net_income: Decimal
    net_worth: Decimal
    asset_breakdown: dict[str, Decimal] = field(default_factory=dict)
    monthly_net_worth: list[tuple[str, Decimal]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "as_of_date": self.as_of_date,
            "base_currency": self.base_currency,
            "trial_balance": [row.to_dict() for row in self.trial_balance],
            "total_trial_debits": str(self.total_trial_debits),
            "total_trial_credits": str(self.total_trial_credits),
            "is_trial_balanced": self.is_trial_balanced,
            "total_assets": str(self.total_assets),
            "total_liabilities": str(self.total_liabilities),
            "total_equity": str(self.total_equity),
            "total_income": str(self.total_income),
            "total_expenses": str(self.total_expenses),
            "net_income": str(self.net_income),
            "net_worth": str(self.net_worth),
            "asset_breakdown": {k: str(v) for k, v in self.asset_breakdown.items()},
            "monthly_net_worth": [[m, str(v)] for m, v in self.monthly_net_worth],
        }
