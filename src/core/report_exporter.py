"""Bank CSV importer, General Ledger CSV/JSON exporters, and PBKDF2+Fernet vault backups."""

from __future__ import annotations

import base64
import csv
import json
import os
import re
import sqlite3
import struct
import tempfile
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from src.core.accounting_engine import DoubleEntryAccountingEngine
from src.models.accounting_models import (
    DepreciableAsset,
    FinancialStatements,
    JournalEntry,
    Posting,
)
from src.utils.config import quantize_money

VAULT_MAGIC = b"POAV1"
SQLITE_HEADER = b"SQLite format 3\x00"
_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y")


def _parse_csv_date(raw: str) -> str:
    text = (raw or "").strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format: {raw!r}")


def _parse_csv_amount(raw: str) -> Decimal:
    text = (raw or "").strip()
    if not text:
        raise ValueError("Empty amount field.")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1].strip()
    # Strip currency symbols, spaces, and thousands commas
    cleaned = re.sub(r"[^\d.\-+]", "", text)
    if not cleaned:
        raise ValueError(f"Cannot parse amount: {raw!r}")
    try:
        dec = Decimal(cleaned)
    except InvalidOperation as exc:
        raise ValueError(f"Invalid numeric amount: {raw!r}") from exc
    if negative and dec > Decimal("0"):
        dec = -dec
    return quantize_money(dec)


def import_bank_csv(
    csv_path: str | Path,
    bank_account_id: int,
    default_expense_account_id: int,
    default_income_account_id: int,
    accounting_engine: DoubleEntryAccountingEngine,
) -> dict[str, Any]:
    """Import a standard bank CSV (Date, Description, Amount) into balanced journal entries."""
    path = Path(csv_path)
    if not path.exists():
        raise FileNotFoundError(f"Bank CSV file not found: {path}")

    bank_acct = accounting_engine.db.get_account(bank_account_id)
    if bank_acct is None:
        raise ValueError(f"Bank account_id {bank_account_id} does not exist.")

    imported_count = 0
    skipped_rows = 0
    errors: list[str] = []

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            return {"imported_count": 0, "skipped_rows": 0, "errors": ["CSV file has no header row."]}

        # Case-insensitive column lookup
        field_map = {name.strip().lower(): name for name in reader.fieldnames if name}
        date_col = field_map.get("date") or field_map.get("transaction date") or field_map.get("posted date")
        desc_col = field_map.get("description") or field_map.get("memo") or field_map.get("payee")
        amt_col = field_map.get("amount") or field_map.get("value")

        if not (date_col and desc_col and amt_col):
            raise ValueError(
                "CSV must contain 'Date', 'Description', and 'Amount' columns."
            )

        for row_idx, row in enumerate(reader, start=2):
            if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
                skipped_rows += 1
                continue
            try:
                iso_date = _parse_csv_date(row.get(date_col, ""))
                desc = (row.get(desc_col) or "").strip() or "Bank CSV Transaction"
                amount = _parse_csv_amount(row.get(amt_col, ""))
                if amount == Decimal("0.00"):
                    skipped_rows += 1
                    continue

                if amount > Decimal("0.00"):
                    postings = [
                        Posting(account_id=bank_account_id, currency=bank_acct.currency, debit=amount),
                        Posting(account_id=default_income_account_id, currency=bank_acct.currency, credit=amount),
                    ]
                else:
                    abs_amt = abs(amount)
                    postings = [
                        Posting(account_id=default_expense_account_id, currency=bank_acct.currency, debit=abs_amt),
                        Posting(account_id=bank_account_id, currency=bank_acct.currency, credit=abs_amt),
                    ]

                accounting_engine.validate_and_post_entry(
                    entry_date=iso_date,
                    description=desc,
                    reference=f"CSV-ROW-{row_idx}",
                    postings=postings,
                )
                imported_count += 1
            except Exception as exc:
                skipped_rows += 1
                errors.append(f"Row {row_idx}: {exc}")

    return {
        "imported_count": imported_count,
        "skipped_rows": skipped_rows,
        "errors": errors,
    }


def export_general_ledger_csv(entries: list[JournalEntry], csv_path: str | Path) -> Path:
    """Export all journal entries and postings to a UTF-8-SIG CSV file."""
    target = Path(csv_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    headers = [
        "Entry_ID",
        "Date",
        "Reference",
        "Description",
        "Account",
        "Currency",
        "Native_Debit",
        "Native_Credit",
        "FX_Rate",
        "Base_Debit",
        "Base_Credit",
        "Memo",
    ]

    with target.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(headers)
        for entry in entries:
            for p in entry.postings:
                writer.writerow(
                    [
                        entry.entry_id,
                        entry.entry_date,
                        entry.reference,
                        entry.description,
                        p.account_name or str(p.account_id),
                        p.currency,
                        str(p.debit),
                        str(p.credit),
                        str(p.fx_rate),
                        str(p.base_debit),
                        str(p.base_credit),
                        p.memo,
                    ]
                )
    return target


def export_statements_json(
    statements: FinancialStatements,
    assets: list[DepreciableAsset],
    json_path: str | Path,
) -> Path:
    """Export structured financial statements and capital assets to JSON."""
    target = Path(json_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "financial_statements": statements.to_dict(),
        "depreciable_assets": [a.to_dict() for a in assets],
    }

    with target.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
    return target


def _derive_fernet_key(passphrase: str, salt: bytes, iterations: int) -> bytes:
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=iterations,
    )
    return base64.urlsafe_b64encode(kdf.derive(passphrase.encode("utf-8")))


def create_encrypted_backup(
    db_path: str | Path,
    backup_path: str | Path,
    passphrase: str,
    iterations: int = 480000,
) -> dict[str, Any]:
    """Create a hot SQLite snapshot and encrypt it with PBKDF2-HMAC-SHA256 + Fernet."""
    if not passphrase or not passphrase.strip():
        raise ValueError("Passphrase cannot be empty.")

    src_path = Path(db_path)
    if not src_path.exists():
        raise FileNotFoundError(f"Database file not found: {src_path}")

    dst_path = Path(backup_path)
    dst_path.parent.mkdir(parents=True, exist_ok=True)

    # Hot-backup SQLite database safely even while WAL is active
    tmp_fd, tmp_name = tempfile.mkstemp(suffix=".db", dir=str(dst_path.parent))
    os.close(tmp_fd)
    try:
        src_conn = sqlite3.connect(str(src_path))
        dst_conn = sqlite3.connect(tmp_name)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        raw_db_bytes = Path(tmp_name).read_bytes()
    finally:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)

    salt = os.urandom(16)
    key = _derive_fernet_key(passphrase, salt, iterations)
    ciphertext = Fernet(key).encrypt(raw_db_bytes)

    blob = VAULT_MAGIC + salt + struct.pack(">I", iterations) + ciphertext
    dst_path.write_bytes(blob)

    return {
        "backup_path": str(dst_path),
        "bytes_written": len(blob),
        "iterations": iterations,
    }


def restore_encrypted_backup(
    backup_path: str | Path,
    target_db_path: str | Path,
    passphrase: str,
) -> dict[str, Any]:
    """Decrypt a .vault backup and atomically restore it to target_db_path."""
    if not passphrase or not passphrase.strip():
        raise ValueError("Passphrase cannot be empty.")

    src_backup = Path(backup_path)
    if not src_backup.exists():
        raise FileNotFoundError(f"Vault backup not found: {src_backup}")

    blob = src_backup.read_bytes()
    header_len = len(VAULT_MAGIC) + 16 + 4
    if len(blob) <= header_len or blob[: len(VAULT_MAGIC)] != VAULT_MAGIC:
        raise ValueError("Invalid vault backup file format (missing POAV1 header).")

    offset = len(VAULT_MAGIC)
    salt = blob[offset : offset + 16]
    offset += 16
    (iterations,) = struct.unpack(">I", blob[offset : offset + 4])
    offset += 4
    ciphertext = blob[offset:]

    key = _derive_fernet_key(passphrase, salt, iterations)
    try:
        plaintext = Fernet(key).decrypt(ciphertext)
    except InvalidToken as exc:
        raise ValueError("Invalid passphrase or corrupted vault backup") from exc

    if not plaintext.startswith(SQLITE_HEADER):
        raise ValueError("Decrypted payload is not a valid SQLite database.")

    target = Path(target_db_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    tmp_fd, tmp_name = tempfile.mkstemp(suffix=".db.restore", dir=str(target.parent))
    os.close(tmp_fd)
    try:
        Path(tmp_name).write_bytes(plaintext)
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise

    # Remove stale WAL/SHM sidecars if present
    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{target}{suffix}")
        if sidecar.exists():
            try:
                sidecar.unlink()
            except OSError:
                pass

    return {
        "target_db_path": str(target),
        "restored_bytes": len(plaintext),
    }
