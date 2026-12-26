"""ACID-compliant local SQLite vault for double-entry accounting."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Optional

from src.models.accounting_models import (
    Account,
    AccountType,
    DepreciableAsset,
    DepreciationMethod,
    FxRate,
    JournalEntry,
    Posting,
)


class LedgerDatabase:
    """SQLite storage engine using WAL mode, foreign keys, and canonical Decimal TEXT columns."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path))
        self._conn.row_factory = sqlite3.Row
        self._configure_pragmas()
        self._init_schema()

    @property
    def connection(self) -> sqlite3.Connection:
        """Expose underlying SQLite connection for hot backups."""
        return self._conn

    def _configure_pragmas(self) -> None:
        self._conn.execute("PRAGMA journal_mode = WAL;")
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._conn.execute("PRAGMA synchronous = NORMAL;")

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    account_id   INTEGER PRIMARY KEY AUTOINCREMENT,
                    code         TEXT NOT NULL UNIQUE,
                    name         TEXT NOT NULL UNIQUE,
                    account_type TEXT NOT NULL,
                    currency     TEXT NOT NULL DEFAULT 'USD',
                    parent_id    INTEGER NULL REFERENCES accounts(account_id),
                    is_contra    INTEGER NOT NULL DEFAULT 0,
                    active       INTEGER NOT NULL DEFAULT 1
                );

                CREATE TABLE IF NOT EXISTS journal_entries (
                    entry_id    INTEGER PRIMARY KEY AUTOINCREMENT,
                    entry_date  TEXT NOT NULL,
                    description TEXT NOT NULL,
                    reference   TEXT NOT NULL DEFAULT '',
                    created_at  TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS postings (
                    posting_id  INTEGER PRIMARY KEY AUTOINCREMENT,
                    entry_id    INTEGER NOT NULL REFERENCES journal_entries(entry_id) ON DELETE CASCADE,
                    account_id  INTEGER NOT NULL REFERENCES accounts(account_id),
                    currency    TEXT NOT NULL,
                    debit       TEXT NOT NULL,
                    credit      TEXT NOT NULL,
                    fx_rate     TEXT NOT NULL,
                    base_debit  TEXT NOT NULL,
                    base_credit TEXT NOT NULL,
                    memo        TEXT NOT NULL DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS fx_rates (
                    rate_id        INTEGER PRIMARY KEY AUTOINCREMENT,
                    from_currency  TEXT NOT NULL,
                    to_currency    TEXT NOT NULL,
                    rate           TEXT NOT NULL,
                    effective_date TEXT NOT NULL,
                    UNIQUE(from_currency, to_currency, effective_date)
                );

                CREATE TABLE IF NOT EXISTS depreciable_assets (
                    asset_id                 INTEGER PRIMARY KEY AUTOINCREMENT,
                    name                     TEXT NOT NULL,
                    purchase_date            TEXT NOT NULL,
                    cost                     TEXT NOT NULL,
                    salvage_value            TEXT NOT NULL,
                    useful_life_months       INTEGER NOT NULL,
                    method                   TEXT NOT NULL,
                    annual_rate_pct          TEXT NOT NULL,
                    currency                 TEXT NOT NULL,
                    asset_account_id         INTEGER NOT NULL REFERENCES accounts(account_id),
                    accum_depr_account_id    INTEGER NOT NULL REFERENCES accounts(account_id),
                    depr_expense_account_id  INTEGER NOT NULL REFERENCES accounts(account_id),
                    months_posted            INTEGER NOT NULL DEFAULT 0,
                    accumulated_depreciation TEXT NOT NULL DEFAULT '0.00'
                );

                CREATE TABLE IF NOT EXISTS app_settings (
                    key   TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_entries_date ON journal_entries(entry_date);
                CREATE INDEX IF NOT EXISTS idx_postings_entry ON postings(entry_id);
                CREATE INDEX IF NOT EXISTS idx_postings_account ON postings(account_id);
                CREATE INDEX IF NOT EXISTS idx_fx_lookup ON fx_rates(from_currency, to_currency, effective_date);
                """
            )

    # ------------------------------------------------------------------
    # Accounts CRUD
    # ------------------------------------------------------------------
    def create_account(self, account: Account) -> Account:
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO accounts (code, name, account_type, currency, parent_id, is_contra, active)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    account.code.strip(),
                    account.name.strip(),
                    account.account_type.value,
                    account.currency.upper().strip(),
                    account.parent_id,
                    1 if account.is_contra else 0,
                    1 if account.active else 0,
                ),
            )
            account.account_id = cur.lastrowid
        return account

    def _row_to_account(self, row: sqlite3.Row) -> Account:
        return Account(
            account_id=int(row["account_id"]),
            code=row["code"],
            name=row["name"],
            account_type=AccountType(row["account_type"]),
            currency=row["currency"],
            parent_id=row["parent_id"],
            is_contra=bool(row["is_contra"]),
            active=bool(row["active"]),
        )

    def list_accounts(self, include_inactive: bool = False) -> list[Account]:
        query = "SELECT * FROM accounts"
        if not include_inactive:
            query += " WHERE active = 1"
        query += " ORDER BY code ASC, name ASC"
        rows = self._conn.execute(query).fetchall()
        return [self._row_to_account(r) for r in rows]

    def get_account(self, account_id: int) -> Optional[Account]:
        row = self._conn.execute(
            "SELECT * FROM accounts WHERE account_id = ?", (account_id,)
        ).fetchone()
        return self._row_to_account(row) if row else None

    def get_account_by_code(self, code: str) -> Optional[Account]:
        row = self._conn.execute(
            "SELECT * FROM accounts WHERE code = ?", (code.strip(),)
        ).fetchone()
        return self._row_to_account(row) if row else None

    # ------------------------------------------------------------------
    # Journal Entries & Postings (ACID)
    # ------------------------------------------------------------------
    def insert_journal_entry_atomic(self, entry: JournalEntry) -> JournalEntry:
        created_at = entry.created_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO journal_entries (entry_date, description, reference, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (entry.entry_date, entry.description.strip(), entry.reference.strip(), created_at),
            )
            entry_id = int(cur.lastrowid)
            entry.entry_id = entry_id
            entry.created_at = created_at

            for posting in entry.postings:
                p_cur = self._conn.execute(
                    """
                    INSERT INTO postings (
                        entry_id, account_id, currency, debit, credit,
                        fx_rate, base_debit, base_credit, memo
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        entry_id,
                        posting.account_id,
                        posting.currency.upper(),
                        str(posting.debit),
                        str(posting.credit),
                        str(posting.fx_rate),
                        str(posting.base_debit),
                        str(posting.base_credit),
                        posting.memo.strip(),
                    ),
                )
                posting.posting_id = int(p_cur.lastrowid)
                posting.entry_id = entry_id
        return entry

    def list_journal_entries(
        self,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> list[JournalEntry]:
        clauses: list[str] = []
        params: list[str] = []
        if start_date:
            clauses.append("entry_date >= ?")
            params.append(start_date)
        if end_date:
            clauses.append("entry_date <= ?")
            params.append(end_date)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        entry_rows = self._conn.execute(
            f"SELECT * FROM journal_entries {where} ORDER BY entry_date ASC, entry_id ASC",
            params,
        ).fetchall()

        if not entry_rows:
            return []

        entry_ids = [int(r["entry_id"]) for r in entry_rows]
        placeholders = ",".join("?" for _ in entry_ids)
        posting_rows = self._conn.execute(
            f"""
            SELECT p.*, a.name AS account_name
            FROM postings p
            JOIN accounts a ON a.account_id = p.account_id
            WHERE p.entry_id IN ({placeholders})
            ORDER BY p.posting_id ASC
            """,
            entry_ids,
        ).fetchall()

        postings_by_entry: dict[int, list[Posting]] = {eid: [] for eid in entry_ids}
        for pr in posting_rows:
            postings_by_entry[int(pr["entry_id"])].append(
                Posting(
                    posting_id=int(pr["posting_id"]),
                    entry_id=int(pr["entry_id"]),
                    account_id=int(pr["account_id"]),
                    account_name=pr["account_name"],
                    currency=pr["currency"],
                    debit=Decimal(pr["debit"]),
                    credit=Decimal(pr["credit"]),
                    fx_rate=Decimal(pr["fx_rate"]),
                    base_debit=Decimal(pr["base_debit"]),
                    base_credit=Decimal(pr["base_credit"]),
                    memo=pr["memo"],
                )
            )

        entries: list[JournalEntry] = []
        for er in entry_rows:
            eid = int(er["entry_id"])
            entries.append(
                JournalEntry(
                    entry_id=eid,
                    entry_date=er["entry_date"],
                    description=er["description"],
                    reference=er["reference"],
                    postings=postings_by_entry.get(eid, []),
                    created_at=er["created_at"],
                )
            )
        return entries

    def delete_journal_entry(self, entry_id: int) -> bool:
        with self._conn:
            cur = self._conn.execute(
                "DELETE FROM journal_entries WHERE entry_id = ?", (entry_id,)
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # FX Rates CRUD
    # ------------------------------------------------------------------
    def upsert_fx_rate(self, fx_rate: FxRate) -> FxRate:
        from_c = fx_rate.from_currency.upper().strip()
        to_c = fx_rate.to_currency.upper().strip()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO fx_rates (from_currency, to_currency, rate, effective_date)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(from_currency, to_currency, effective_date)
                DO UPDATE SET rate = excluded.rate
                """,
                (from_c, to_c, str(fx_rate.rate), fx_rate.effective_date),
            )
            row = self._conn.execute(
                """
                SELECT rate_id FROM fx_rates
                WHERE from_currency = ? AND to_currency = ? AND effective_date = ?
                """,
                (from_c, to_c, fx_rate.effective_date),
            ).fetchone()
            if row:
                fx_rate.rate_id = int(row["rate_id"])
        fx_rate.from_currency = from_c
        fx_rate.to_currency = to_c
        return fx_rate

    def _row_to_fx_rate(self, row: sqlite3.Row) -> FxRate:
        return FxRate(
            rate_id=int(row["rate_id"]),
            from_currency=row["from_currency"],
            to_currency=row["to_currency"],
            rate=Decimal(row["rate"]),
            effective_date=row["effective_date"],
        )

    def list_fx_rates(self) -> list[FxRate]:
        rows = self._conn.execute(
            """
            SELECT * FROM fx_rates
            ORDER BY effective_date DESC, from_currency ASC, to_currency ASC
            """
        ).fetchall()
        return [self._row_to_fx_rate(r) for r in rows]

    def get_latest_fx_rate(
        self, from_currency: str, to_currency: str, as_of_date: str
    ) -> Optional[FxRate]:
        row = self._conn.execute(
            """
            SELECT * FROM fx_rates
            WHERE from_currency = ? AND to_currency = ? AND effective_date <= ?
            ORDER BY effective_date DESC
            LIMIT 1
            """,
            (from_currency.upper().strip(), to_currency.upper().strip(), as_of_date),
        ).fetchone()
        return self._row_to_fx_rate(row) if row else None

    # ------------------------------------------------------------------
    # Depreciable Assets CRUD
    # ------------------------------------------------------------------
    def create_asset(self, asset: DepreciableAsset) -> DepreciableAsset:
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO depreciable_assets (
                    name, purchase_date, cost, salvage_value, useful_life_months,
                    method, annual_rate_pct, currency,
                    asset_account_id, accum_depr_account_id, depr_expense_account_id,
                    months_posted, accumulated_depreciation
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    asset.name.strip(),
                    asset.purchase_date,
                    str(asset.cost),
                    str(asset.salvage_value),
                    int(asset.useful_life_months),
                    asset.method.value,
                    str(asset.annual_rate_pct),
                    asset.currency.upper().strip(),
                    asset.asset_account_id,
                    asset.accum_depr_account_id,
                    asset.depr_expense_account_id,
                    int(asset.months_posted),
                    str(asset.accumulated_depreciation),
                ),
            )
            asset.asset_id = int(cur.lastrowid)
        return asset

    def _row_to_asset(self, row: sqlite3.Row) -> DepreciableAsset:
        return DepreciableAsset(
            asset_id=int(row["asset_id"]),
            name=row["name"],
            purchase_date=row["purchase_date"],
            cost=Decimal(row["cost"]),
            salvage_value=Decimal(row["salvage_value"]),
            useful_life_months=int(row["useful_life_months"]),
            method=DepreciationMethod(row["method"]),
            annual_rate_pct=Decimal(row["annual_rate_pct"]),
            currency=row["currency"],
            asset_account_id=int(row["asset_account_id"]),
            accum_depr_account_id=int(row["accum_depr_account_id"]),
            depr_expense_account_id=int(row["depr_expense_account_id"]),
            months_posted=int(row["months_posted"]),
            accumulated_depreciation=Decimal(row["accumulated_depreciation"]),
        )

    def list_assets(self) -> list[DepreciableAsset]:
        rows = self._conn.execute(
            "SELECT * FROM depreciable_assets ORDER BY purchase_date ASC, asset_id ASC"
        ).fetchall()
        return [self._row_to_asset(r) for r in rows]

    def get_asset(self, asset_id: int) -> Optional[DepreciableAsset]:
        row = self._conn.execute(
            "SELECT * FROM depreciable_assets WHERE asset_id = ?", (asset_id,)
        ).fetchone()
        return self._row_to_asset(row) if row else None

    def update_asset_depreciation(
        self, asset_id: int, months_posted: int, accumulated_depreciation: Decimal
    ) -> DepreciableAsset:
        with self._conn:
            self._conn.execute(
                """
                UPDATE depreciable_assets
                SET months_posted = ?, accumulated_depreciation = ?
                WHERE asset_id = ?
                """,
                (int(months_posted), str(accumulated_depreciation), asset_id),
            )
        updated = self.get_asset(asset_id)
        if updated is None:
            raise ValueError(f"Asset {asset_id} not found after update.")
        return updated

    # ------------------------------------------------------------------
    # App Settings & Lifecycle
    # ------------------------------------------------------------------
    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        row = self._conn.execute(
            "SELECT value FROM app_settings WHERE key = ?", (key,)
        ).fetchone()
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO app_settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def clear_all_data(self) -> None:
        with self._conn:
            self._conn.execute("DELETE FROM postings;")
            self._conn.execute("DELETE FROM journal_entries;")
            self._conn.execute("DELETE FROM depreciable_assets;")
            self._conn.execute("DELETE FROM fx_rates;")
            self._conn.execute("DELETE FROM accounts;")
            self._conn.execute("DELETE FROM app_settings;")

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
