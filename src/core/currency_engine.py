"""Offline multi-currency historical FX rate engine and unrealized valuation calculator."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from src.core.ledger_db import LedgerDatabase
from src.models.accounting_models import FxRate
from src.utils.config import quantize_money, quantize_rate


def _validate_iso_date(value: str) -> str:
    try:
        parsed = datetime.strptime(value.strip(), "%Y-%m-%d")
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"Invalid effective date {value!r}; expected YYYY-MM-DD.") from exc
    return parsed.strftime("%Y-%m-%d")


class CurrencyEngine:
    """Resolves dated offline FX rates (direct, inverse, USD cross-rate) and unrealized FX shifts."""

    def __init__(self, db: LedgerDatabase) -> None:
        self.db = db

    def set_rate(
        self,
        from_currency: str,
        to_currency: str,
        rate: Decimal | str,
        effective_date: str,
    ) -> FxRate:
        """Validate and upsert a dated offline exchange rate."""
        src = (from_currency or "").upper().strip()
        dst = (to_currency or "").upper().strip()
        if not src or not dst:
            raise ValueError("Source and target currency codes are required.")
        if src == dst:
            raise ValueError("Source and target currencies must differ.")

        q_rate = quantize_rate(rate)
        if q_rate <= Decimal("0"):
            raise ValueError(f"FX rate must be strictly positive; got {rate!r}.")

        norm_date = _validate_iso_date(effective_date)
        fx = FxRate(
            rate_id=None,
            from_currency=src,
            to_currency=dst,
            rate=q_rate,
            effective_date=norm_date,
        )
        return self.db.upsert_fx_rate(fx)

    def _direct_or_inverse_rate(
        self, from_currency: str, to_currency: str, as_of_date: str
    ) -> Optional[Decimal]:
        """Return unquantized direct or inverse Decimal rate to avoid premature rounding in cross-rates."""
        direct = self.db.get_latest_fx_rate(from_currency, to_currency, as_of_date)
        if direct is not None and direct.rate > Decimal("0"):
            return direct.rate

        inverse = self.db.get_latest_fx_rate(to_currency, from_currency, as_of_date)
        if inverse is not None and inverse.rate > Decimal("0"):
            return Decimal("1") / inverse.rate

        return None

    def get_rate(self, from_currency: str, to_currency: str, as_of_date: str) -> Decimal:
        """Resolve an offline FX rate on or before as_of_date (direct -> inverse -> USD pivot)."""
        src = (from_currency or "").upper().strip()
        dst = (to_currency or "").upper().strip()
        if src == dst:
            return Decimal("1.000000")

        norm_date = _validate_iso_date(as_of_date)

        rate = self._direct_or_inverse_rate(src, dst, norm_date)
        if rate is not None:
            return quantize_rate(rate)

        # Cross-rate via USD pivot: (from -> USD) * (USD -> to)
        if src != "USD" and dst != "USD":
            leg1 = self._direct_or_inverse_rate(src, "USD", norm_date)
            leg2 = self._direct_or_inverse_rate("USD", dst, norm_date)
            if leg1 is not None and leg2 is not None:
                return quantize_rate(leg1 * leg2)

        raise ValueError(
            f"No offline FX rate path found for {src} -> {dst} on or before {norm_date}."
        )

    def convert(
        self,
        amount: Decimal | str,
        from_currency: str,
        to_currency: str,
        as_of_date: str,
    ) -> tuple[Decimal, Decimal]:
        """Convert amount from from_currency to to_currency; return (converted_amount, used_rate)."""
        q_amount = quantize_money(amount)
        rate = self.get_rate(from_currency, to_currency, as_of_date)
        converted = quantize_money(q_amount * rate)
        return converted, rate

    def compute_unrealized_fx_delta(
        self,
        account_id: int,
        as_of_date: str,
        base_currency: str,
    ) -> dict:
        """Compare historical base cost basis of a foreign account against mark-to-market base value."""
        norm_date = _validate_iso_date(as_of_date)
        base_curr = (base_currency or "USD").upper().strip()

        account = self.db.get_account(account_id)
        if account is None:
            raise ValueError(f"Account {account_id} does not exist.")

        entries = self.db.list_journal_entries(end_date=norm_date)
        stored_base = (self.db.get_setting("base_currency", "USD") or "USD").upper().strip()

        native_net_dr = Decimal("0.00")
        historical_base_net_dr = Decimal("0.00")

        for entry in entries:
            for p in entry.postings:
                if p.account_id != account_id:
                    continue
                native_net_dr += p.debit - p.credit
                if base_curr == stored_base:
                    historical_base_net_dr += p.base_debit - p.base_credit
                else:
                    hist_rate = self.get_rate(p.currency, base_curr, entry.entry_date)
                    b_dr = quantize_money(p.debit * hist_rate) if p.debit > Decimal("0.00") else Decimal("0.00")
                    b_cr = quantize_money(p.credit * hist_rate) if p.credit > Decimal("0.00") else Decimal("0.00")
                    historical_base_net_dr += b_dr - b_cr

        # Convert signed debit-minus-credit into normal polarity
        sign = Decimal("1") if account.normal_is_debit else Decimal("-1")
        native_balance = quantize_money(native_net_dr * sign)
        historical_base = quantize_money(historical_base_net_dr * sign)

        current_rate = self.get_rate(account.currency, base_curr, norm_date)
        current_base = quantize_money(native_balance * current_rate)

        # For assets (debit-normal): higher current_base is a gain (+).
        # For liabilities (credit-normal): higher current_base is a loss (-).
        if account.normal_is_debit:
            unrealized_gain_loss = quantize_money(current_base - historical_base)
        else:
            unrealized_gain_loss = quantize_money(historical_base - current_base)

        return {
            "account_id": account.account_id,
            "account_name": account.name,
            "currency": account.currency,
            "base_currency": base_curr,
            "current_rate": current_rate,
            "native_balance": native_balance,
            "historical_base": historical_base,
            "current_base": current_base,
            "unrealized_gain_loss": unrealized_gain_loss,
        }
