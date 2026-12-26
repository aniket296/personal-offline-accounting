"""Automated capital asset depreciation studio (Straight-Line & Declining-Balance)."""

from __future__ import annotations

import calendar
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from src.core.ledger_db import LedgerDatabase
from src.models.accounting_models import (
    DepreciableAsset,
    DepreciationMethod,
    DepreciationPeriod,
    JournalEntry,
    Posting,
)
from src.utils.config import quantize_money

if TYPE_CHECKING:
    from src.core.accounting_engine import DoubleEntryAccountingEngine


def _add_months(iso_date: str, months: int) -> str:
    """Add calendar months to a YYYY-MM-DD date, clamping to the last valid day of the target month."""
    dt = datetime.strptime(iso_date.strip(), "%Y-%m-%d")
    total_months = (dt.year * 12 + (dt.month - 1)) + months
    year = total_months // 12
    month = (total_months % 12) + 1
    last_day = calendar.monthrange(year, month)[1]
    day = min(dt.day, last_day)
    return f"{year:04d}-{month:02d}-{day:02d}"


class DepreciationEngine:
    """Tracks capital assets, computes monthly schedules, and posts balanced depreciation entries."""

    def __init__(self, db: LedgerDatabase) -> None:
        self.db = db

    def register_asset(
        self,
        name: str,
        purchase_date: str,
        cost: Decimal | str,
        salvage_value: Decimal | str,
        useful_life_months: int,
        method: DepreciationMethod,
        asset_account_id: int,
        accum_depr_account_id: int,
        depr_expense_account_id: int,
        annual_rate_pct: Decimal | str = Decimal("20.00"),
        currency: str = "USD",
    ) -> DepreciableAsset:
        """Validate capital asset parameters and persist in SQLite."""
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Asset name cannot be empty.")

        try:
            norm_date = datetime.strptime(purchase_date.strip(), "%Y-%m-%d").strftime("%Y-%m-%d")
        except (ValueError, AttributeError) as exc:
            raise ValueError(f"Invalid purchase date {purchase_date!r}; expected YYYY-MM-DD.") from exc

        q_cost = quantize_money(cost)
        q_salvage = quantize_money(salvage_value)
        q_rate = quantize_money(annual_rate_pct)

        if q_cost <= Decimal("0.00"):
            raise ValueError("Asset cost must be greater than zero.")
        if q_salvage < Decimal("0.00") or q_salvage >= q_cost:
            raise ValueError("Salvage value must satisfy 0 <= salvage_value < cost.")
        if int(useful_life_months) < 1:
            raise ValueError("Useful life must be at least 1 month.")
        if method == DepreciationMethod.DECLINING_BALANCE and (
            q_rate <= Decimal("0.00") or q_rate > Decimal("100.00")
        ):
            raise ValueError("Declining-Balance annual rate % must be in (0, 100].")

        for label, aid in (
            ("asset", asset_account_id),
            ("accumulated depreciation", accum_depr_account_id),
            ("depreciation expense", depr_expense_account_id),
        ):
            if self.db.get_account(aid) is None:
                raise ValueError(f"Referenced {label} account_id {aid} does not exist.")

        asset = DepreciableAsset(
            asset_id=None,
            name=clean_name,
            purchase_date=norm_date,
            cost=q_cost,
            salvage_value=q_salvage,
            useful_life_months=int(useful_life_months),
            method=method,
            annual_rate_pct=q_rate,
            currency=currency.upper().strip(),
            asset_account_id=asset_account_id,
            accum_depr_account_id=accum_depr_account_id,
            depr_expense_account_id=depr_expense_account_id,
            months_posted=0,
            accumulated_depreciation=Decimal("0.00"),
        )
        return self.db.create_asset(asset)

    def build_schedule(self, asset: DepreciableAsset) -> list[DepreciationPeriod]:
        """Build complete period-by-period monthly depreciation schedule."""
        schedule: list[DepreciationPeriod] = []
        book_value = quantize_money(asset.cost)
        salvage = quantize_money(asset.salvage_value)
        depreciable_base = quantize_money(book_value - salvage)
        accumulated = Decimal("0.00")
        n_months = asset.useful_life_months

        straight_monthly = quantize_money(depreciable_base / Decimal(n_months))
        monthly_db_factor = (asset.annual_rate_pct / Decimal("100")) / Decimal("12")

        for period in range(1, n_months + 1):
            period_date = _add_months(asset.purchase_date, period)
            remaining = quantize_money(book_value - salvage)

            if remaining <= Decimal("0.00"):
                depr = Decimal("0.00")
            elif asset.method == DepreciationMethod.STRAIGHT_LINE:
                if period == n_months:
                    depr = remaining
                else:
                    depr = min(straight_monthly, remaining)
            else:
                # Declining-Balance: cap at salvage_value, absorb remainder on final period
                if period == n_months:
                    depr = remaining
                else:
                    raw = quantize_money(book_value * monthly_db_factor)
                    depr = min(raw, remaining)

            accumulated = quantize_money(accumulated + depr)
            book_value = quantize_money(book_value - depr)

            schedule.append(
                DepreciationPeriod(
                    period_number=period,
                    period_date=period_date,
                    depreciation_amount=depr,
                    accumulated_depreciation=accumulated,
                    ending_book_value=book_value,
                    posted=(period <= asset.months_posted),
                )
            )

        return schedule

    def post_next_depreciation_period(
        self,
        asset_id: int,
        accounting_engine: "DoubleEntryAccountingEngine",
    ) -> tuple[JournalEntry, DepreciableAsset]:
        """Post the next unposted monthly depreciation journal entry with duplicate-period protection."""
        asset = self.db.get_asset(asset_id)
        if asset is None:
            raise ValueError(f"Depreciable asset {asset_id} does not exist.")

        if asset.months_posted >= asset.useful_life_months or asset.net_book_value <= asset.salvage_value:
            raise ValueError(
                f"Asset '{asset.name}' is already fully depreciated "
                f"({asset.months_posted}/{asset.useful_life_months} periods posted)."
            )

        next_period_num = asset.months_posted + 1
        ref_code = f"DEPR-ASSET-{asset_id}-P{next_period_num}"

        # Guard against duplicate posting even if journal entries were modified manually
        existing_entries = self.db.list_journal_entries()
        if any(e.reference == ref_code for e in existing_entries):
            raise ValueError(f"Depreciation period {next_period_num} ({ref_code}) was already posted.")

        schedule = self.build_schedule(asset)
        period = schedule[next_period_num - 1]

        if period.depreciation_amount <= Decimal("0.00"):
            raise ValueError(
                f"Asset '{asset.name}' has zero remaining depreciable amount for period {next_period_num}."
            )

        entry = accounting_engine.validate_and_post_entry(
            entry_date=period.period_date,
            description=f"Monthly Depreciation ({asset.method.value}) - {asset.name} [P{next_period_num}/{asset.useful_life_months}]",
            reference=ref_code,
            postings=[
                Posting(
                    account_id=asset.depr_expense_account_id,
                    currency=asset.currency,
                    debit=period.depreciation_amount,
                    memo=f"{asset.name} period {next_period_num}",
                ),
                Posting(
                    account_id=asset.accum_depr_account_id,
                    currency=asset.currency,
                    credit=period.depreciation_amount,
                    memo=f"Accumulated depreciation for {asset.name}",
                ),
            ],
        )

        new_accum = quantize_money(asset.accumulated_depreciation + period.depreciation_amount)
        updated_asset = self.db.update_asset_depreciation(
            asset_id=asset_id,
            months_posted=next_period_num,
            accumulated_depreciation=new_accum,
        )
        return entry, updated_asset
