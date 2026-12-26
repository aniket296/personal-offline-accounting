"""Exact Decimal double-entry accounting engine and financial statements generator."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from src.core.ledger_db import LedgerDatabase
from src.models.accounting_models import (
    Account,
    AccountType,
    FinancialStatements,
    JournalEntry,
    Posting,
    TrialBalanceRow,
)
from src.utils.config import quantize_money, quantize_rate

if TYPE_CHECKING:
    from src.core.currency_engine import CurrencyEngine


def _validate_iso_date(value: str) -> str:
    """Validate YYYY-MM-DD date format and return normalized string."""
    try:
        parsed = datetime.strptime(value.strip(), "%Y-%m-%d")
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"Invalid date {value!r}; expected YYYY-MM-DD.") from exc
    return parsed.strftime("%Y-%m-%d")


class DoubleEntryAccountingEngine:
    """Enforces strict Decimal double-entry invariants and builds financial statements."""

    def __init__(
        self,
        db: LedgerDatabase,
        fx_engine: Optional["CurrencyEngine"] = None,
    ) -> None:
        self.db = db
        self.fx_engine = fx_engine

    def _resolve_rate(
        self, from_currency: str, to_currency: str, as_of_date: str
    ) -> Decimal:
        src = from_currency.upper().strip()
        dst = to_currency.upper().strip()
        if src == dst:
            return Decimal("1.000000")
        if self.fx_engine is None:
            raise ValueError(
                f"Cannot convert {src} -> {dst} without an attached CurrencyEngine."
            )
        return quantize_rate(self.fx_engine.get_rate(src, dst, as_of_date))

    def validate_and_post_entry(
        self,
        entry_date: str,
        description: str,
        postings: list[Posting],
        reference: str = "",
        base_currency: Optional[str] = None,
    ) -> JournalEntry:
        """Validate double-entry balance and commit atomically to the SQLite vault."""
        norm_date = _validate_iso_date(entry_date)
        clean_desc = (description or "").strip()
        if not clean_desc:
            raise ValueError("Journal entry description cannot be empty.")
        if len(postings) < 2:
            raise ValueError("A double-entry journal entry requires at least 2 postings.")

        target_base = (
            base_currency or self.db.get_setting("base_currency", "USD") or "USD"
        ).upper().strip()

        normalized_postings: list[Posting] = []
        total_base_debits = Decimal("0.00")
        total_base_credits = Decimal("0.00")

        for idx, p in enumerate(postings, start=1):
            account = self.db.get_account(p.account_id)
            if account is None:
                raise ValueError(f"Posting #{idx}: account_id {p.account_id} does not exist.")

            debit = quantize_money(p.debit)
            credit = quantize_money(p.credit)

            if debit < Decimal("0.00") or credit < Decimal("0.00"):
                raise ValueError(f"Posting #{idx} ({account.name}): negative amounts are forbidden.")
            if (debit > Decimal("0.00") and credit > Decimal("0.00")) or (
                debit == Decimal("0.00") and credit == Decimal("0.00")
            ):
                raise ValueError(
                    f"Posting #{idx} ({account.name}): specify strictly one positive side (debit OR credit)."
                )

            posting_currency = (p.currency or account.currency).upper().strip()
            rate = self._resolve_rate(posting_currency, target_base, norm_date)

            base_debit = quantize_money(debit * rate) if debit > Decimal("0.00") else Decimal("0.00")
            base_credit = quantize_money(credit * rate) if credit > Decimal("0.00") else Decimal("0.00")

            total_base_debits += base_debit
            total_base_credits += base_credit

            normalized_postings.append(
                Posting(
                    account_id=account.account_id or p.account_id,
                    account_name=account.name,
                    currency=posting_currency,
                    debit=debit,
                    credit=credit,
                    fx_rate=rate,
                    base_debit=base_debit,
                    base_credit=base_credit,
                    memo=(p.memo or "").strip(),
                )
            )

        if total_base_debits <= Decimal("0.00"):
            raise ValueError("Journal entry total must be greater than zero.")

        if total_base_debits != total_base_credits:
            delta = total_base_debits - total_base_credits
            raise ValueError(
                f"Unbalanced journal entry: base debits ({total_base_debits}) != "
                f"base credits ({total_base_credits}), delta = {delta:+}"
            )

        entry = JournalEntry(
            entry_id=None,
            entry_date=norm_date,
            description=clean_desc,
            reference=(reference or "").strip(),
            postings=normalized_postings,
        )
        return self.db.insert_journal_entry_atomic(entry)

    def _compute_posting_base_amounts(
        self,
        posting: Posting,
        entry_date: str,
        stored_base: str,
        target_base: str,
    ) -> tuple[Decimal, Decimal]:
        """Return (base_debit, base_credit) in target_base currency."""
        if target_base == stored_base:
            return posting.base_debit, posting.base_credit

        # Convert posting's native amount into target_base at entry_date
        rate = self._resolve_rate(posting.currency, target_base, entry_date)
        b_deb = (
            quantize_money(posting.debit * rate)
            if posting.debit > Decimal("0.00")
            else Decimal("0.00")
        )
        b_cred = (
            quantize_money(posting.credit * rate)
            if posting.credit > Decimal("0.00")
            else Decimal("0.00")
        )
        return b_deb, b_cred

    def generate_statements(
        self,
        as_of_date: Optional[str] = None,
        start_date: Optional[str] = None,
        base_currency: Optional[str] = None,
    ) -> FinancialStatements:
        """Compute Trial Balance, Balance Sheet, Income Statement, and wealth telemetry."""
        resolved_as_of = _validate_iso_date(as_of_date) if as_of_date else date.today().strftime("%Y-%m-%d")
        resolved_start = _validate_iso_date(start_date) if start_date else None
        stored_base = (self.db.get_setting("base_currency", "USD") or "USD").upper().strip()
        target_base = (base_currency or stored_base).upper().strip()

        accounts = self.db.list_accounts(include_inactive=True)
        account_map: dict[int, Account] = {
            a.account_id: a for a in accounts if a.account_id is not None
        }
        entries = self.db.list_journal_entries(end_date=resolved_as_of)

        # Accumulators per account_id (signed as debit - credit)
        native_net_dr: dict[int, Decimal] = {aid: Decimal("0.00") for aid in account_map}
        hist_base_net_dr: dict[int, Decimal] = {aid: Decimal("0.00") for aid in account_map}

        # Period-specific P&L accumulators when start_date is given
        period_income_net_cr: Decimal = Decimal("0.00")
        period_expense_net_dr: Decimal = Decimal("0.00")
        prior_pnl_net_cr: Decimal = Decimal("0.00")

        # Track distinct YYYY-MM months for Net Worth Trajectory
        month_end_dates: dict[str, str] = {}

        for entry in entries:
            ym = entry.entry_date[:7]
            if ym not in month_end_dates or entry.entry_date > month_end_dates[ym]:
                month_end_dates[ym] = entry.entry_date

            # When converting an entry into a different target_base, handle tiny 0.01 rounding
            # differences on multi-currency entries by tracking entry-level balance cleanly.
            entry_b_debits = Decimal("0.00")
            entry_b_credits = Decimal("0.00")
            computed_lines: list[tuple[Posting, Decimal, Decimal]] = []

            for p in entry.postings:
                b_deb, b_cred = self._compute_posting_base_amounts(
                    p, entry.entry_date, stored_base, target_base
                )
                entry_b_debits += b_deb
                entry_b_credits += b_cred
                computed_lines.append((p, b_deb, b_cred))

            # Absorb any 1-cent FX cross-conversion rounding diff on the last posting so trial balance stays exact
            rounding_diff = entry_b_debits - entry_b_credits
            if rounding_diff != Decimal("0.00") and computed_lines:
                last_p, last_deb, last_cred = computed_lines[-1]
                if last_cred > Decimal("0.00"):
                    last_cred = last_cred + rounding_diff
                else:
                    last_deb = last_deb - rounding_diff
                computed_lines[-1] = (last_p, last_deb, last_cred)

            for p, b_deb, b_cred in computed_lines:
                aid = p.account_id
                if aid not in account_map:
                    continue
                acct = account_map[aid]
                native_net_dr[aid] += p.debit - p.credit
                hist_base_net_dr[aid] += b_deb - b_cred

                if acct.account_type == AccountType.INCOME:
                    cr_delta = b_cred - b_deb
                    if resolved_start is None or entry.entry_date >= resolved_start:
                        period_income_net_cr += cr_delta
                    else:
                        prior_pnl_net_cr += cr_delta
                elif acct.account_type == AccountType.EXPENSE:
                    dr_delta = b_deb - b_cred
                    if resolved_start is None or entry.entry_date >= resolved_start:
                        period_expense_net_dr += dr_delta
                    else:
                        prior_pnl_net_cr -= dr_delta

        # Revalue foreign Asset & Liability accounts at latest FX rate <= resolved_as_of
        fx_translation_adjustment_cr = Decimal("0.00")
        trial_rows: list[TrialBalanceRow] = []

        total_assets = Decimal("0.00")
        total_liabilities = Decimal("0.00")
        total_equity = Decimal("0.00")
        asset_breakdown: dict[str, Decimal] = {}

        for acct in accounts:
            assert acct.account_id is not None
            aid = acct.account_id
            nat_dr = native_net_dr[aid]
            hist_dr = hist_base_net_dr[aid]

            if nat_dr == Decimal("0.00") and hist_dr == Decimal("0.00"):
                continue

            effective_base_dr = hist_dr
            if (
                acct.account_type in (AccountType.ASSET, AccountType.LIABILITY)
                and acct.currency.upper() != target_base
                and self.fx_engine is not None
            ):
                try:
                    cur_rate = self._resolve_rate(acct.currency, target_base, resolved_as_of)
                    revalued_dr = quantize_money(nat_dr * cur_rate)
                    fx_delta = revalued_dr - hist_dr
                    if fx_delta != Decimal("0.00"):
                        effective_base_dr = revalued_dr
                        # Revaluation gain (asset increases or liability decreases) is a Credit to Equity
                        fx_translation_adjustment_cr += fx_delta
                except ValueError:
                    effective_base_dr = hist_dr

            # Native balance signed according to normal polarity
            native_balance = nat_dr if acct.normal_is_debit else -nat_dr
            base_balance = effective_base_dr if acct.normal_is_debit else -effective_base_dr

            b_debit = effective_base_dr if effective_base_dr > Decimal("0.00") else Decimal("0.00")
            b_credit = -effective_base_dr if effective_base_dr < Decimal("0.00") else Decimal("0.00")

            trial_rows.append(
                TrialBalanceRow(
                    account_id=aid,
                    code=acct.code,
                    name=acct.name,
                    account_type=acct.account_type,
                    currency=acct.currency,
                    native_balance=quantize_money(native_balance),
                    base_debit=quantize_money(b_debit),
                    base_credit=quantize_money(b_credit),
                    base_balance=quantize_money(base_balance),
                )
            )

            if acct.account_type == AccountType.ASSET:
                # Contra-assets (e.g. Accumulated Depreciation) have negative effective_base_dr,
                # so summing effective_base_dr yields exact Net Assets.
                total_assets += effective_base_dr
                if not acct.is_contra and effective_base_dr > Decimal("0.00"):
                    asset_breakdown[acct.name] = quantize_money(effective_base_dr)
            elif acct.account_type == AccountType.LIABILITY:
                total_liabilities += -effective_base_dr
            elif acct.account_type == AccountType.EQUITY:
                total_equity += -effective_base_dr

        # If unrealized FX revaluation shifted Asset/Liability balances, include the FX
        # Translation Reserve in Equity and Trial Balance so Debits == Credits holds strictly.
        if fx_translation_adjustment_cr != Decimal("0.00"):
            total_equity += fx_translation_adjustment_cr
            fx_deb = (
                -fx_translation_adjustment_cr
                if fx_translation_adjustment_cr < Decimal("0.00")
                else Decimal("0.00")
            )
            fx_cred = (
                fx_translation_adjustment_cr
                if fx_translation_adjustment_cr > Decimal("0.00")
                else Decimal("0.00")
            )
            trial_rows.append(
                TrialBalanceRow(
                    account_id=0,
                    code="3990",
                    name="Equity:Unrealized FX Translation Reserve",
                    account_type=AccountType.EQUITY,
                    currency=target_base,
                    native_balance=quantize_money(fx_translation_adjustment_cr),
                    base_debit=quantize_money(fx_deb),
                    base_credit=quantize_money(fx_cred),
                    base_balance=quantize_money(fx_translation_adjustment_cr),
                )
            )

        # Roll prior-period P&L into retained earnings when a start_date filter is active
        if resolved_start is not None:
            total_equity += prior_pnl_net_cr

        total_trial_debits = sum((r.base_debit for r in trial_rows), Decimal("0.00"))
        total_trial_credits = sum((r.base_credit for r in trial_rows), Decimal("0.00"))
        is_trial_balanced = total_trial_debits == total_trial_credits

        total_income = quantize_money(period_income_net_cr)
        total_expenses = quantize_money(period_expense_net_dr)
        net_income = quantize_money(total_income - total_expenses)
        total_assets = quantize_money(total_assets)
        total_liabilities = quantize_money(total_liabilities)
        total_equity = quantize_money(total_equity)
        net_worth = quantize_money(total_assets - total_liabilities)

        monthly_net_worth = self._compute_monthly_net_worth(
            entries, account_map, sorted(month_end_dates.keys()), stored_base, target_base
        )

        return FinancialStatements(
            as_of_date=resolved_as_of,
            base_currency=target_base,
            trial_balance=trial_rows,
            total_trial_debits=quantize_money(total_trial_debits),
            total_trial_credits=quantize_money(total_trial_credits),
            is_trial_balanced=is_trial_balanced,
            total_assets=total_assets,
            total_liabilities=total_liabilities,
            total_equity=total_equity,
            total_income=total_income,
            total_expenses=total_expenses,
            net_income=net_income,
            net_worth=net_worth,
            asset_breakdown=asset_breakdown,
            monthly_net_worth=monthly_net_worth,
        )

    def _compute_monthly_net_worth(
        self,
        entries: list[JournalEntry],
        account_map: dict[int, Account],
        months: list[str],
        stored_base: str,
        target_base: str,
    ) -> list[tuple[str, Decimal]]:
        """Compute cumulative Net Worth (Assets - Liabilities) at the end of each distinct month."""
        if not months:
            return []

        result: list[tuple[str, Decimal]] = []
        running_native: dict[int, Decimal] = {aid: Decimal("0.00") for aid in account_map}
        running_hist_base: dict[int, Decimal] = {aid: Decimal("0.00") for aid in account_map}

        entry_idx = 0
        n_entries = len(entries)

        for ym in months:
            while entry_idx < n_entries and entries[entry_idx].entry_date[:7] <= ym:
                entry = entries[entry_idx]
                for p in entry.postings:
                    aid = p.account_id
                    if aid not in account_map:
                        continue
                    b_deb, b_cred = self._compute_posting_base_amounts(
                        p, entry.entry_date, stored_base, target_base
                    )
                    running_native[aid] += p.debit - p.credit
                    running_hist_base[aid] += b_deb - b_cred
                entry_idx += 1

            month_cutoff = f"{ym}-31"
            assets_sum = Decimal("0.00")
            liab_sum = Decimal("0.00")

            for aid, acct in account_map.items():
                if acct.account_type not in (AccountType.ASSET, AccountType.LIABILITY):
                    continue
                nat = running_native[aid]
                val = running_hist_base[aid]
                if (
                    nat != Decimal("0.00")
                    and acct.currency.upper() != target_base
                    and self.fx_engine is not None
                ):
                    try:
                        rate = self._resolve_rate(acct.currency, target_base, month_cutoff)
                        val = quantize_money(nat * rate)
                    except ValueError:
                        pass

                if acct.account_type == AccountType.ASSET:
                    assets_sum += val
                else:
                    liab_sum += -val

            result.append((ym, quantize_money(assets_sum - liab_sum)))

        return result
