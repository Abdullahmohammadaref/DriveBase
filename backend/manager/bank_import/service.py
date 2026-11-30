"""
Import a bank file: parse -> match -> save.

The saving code moved here unchanged from transaction_api.import_transactions_csv on 28 Nov 2026: new rows get
status "review_required" and the payment method's name in Transaction.method, currency labels "Name (CODE)" (missing
currencies are created), new rows are numbered inside the atomic block (B9), rows found again only get their method
updated, and one activity log entry is written for the whole import (System when it is an automatic sync).
What changed: identical rows are counted instead of dropped, and a row with a new bank reference can match a stored
row loosely (see keys.py).
"""

import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import date
from typing import List, Optional

from django.db import transaction as db_transaction
from django.db.models import Max

from django.db import IntegrityError

from manager.models import ActivityLog, BankAccountRule, BankFileFormat, BankFileImport, Currency, Transaction

from .camt import CAMT, read_camt
from .csv_formats import (
    csv_rows, decode_text, decode_with, header_fingerprint, header_of, read_csv_with_settings, read_starmoney_csv,
)
from .csv_guess import RAW_ROWS, guess_format
from .detect import AccountMatch, detect_format, match_account
from .keys import DUPLICATE, FOUND, NEW, match_rows
from .mt940 import MT940, read_mt940
from .rows import BankFile, BankFileError, STARMONEY_CSV, UNKNOWN_CSV

logger = logging.getLogger(__name__)

PREVIEW_ROWS = 10
MAX_PROBLEMS_SHOWN = 20


@dataclass
class ImportOutcome:
    format_key: str
    created_count: int = 0
    updated_count: int = 0
    skipped_count: int = 0
    error_count: int = 0
    error_details: List[str] = field(default_factory=list)
    message: str = ""
    payment_method_id: Optional[int] = None
    payment_method_name: Optional[str] = None


def file_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def business_formats(business) -> List[BankFileFormat]:
    return list(BankFileFormat.objects.filter(business=business).select_related('payment_method'))


def _saved(format_key: str, saved_formats) -> Optional[BankFileFormat]:
    return next((f for f in saved_formats if f"csv:{f.id}" == format_key), None)


def parse_file(data: bytes, filename: str = "", saved_formats=(), format_key: Optional[str] = None) -> BankFile:
    """Read a bank file in whatever format it is. Raises BankFileError when it cannot be read.

    `saved_formats`: the business's taught CSV formats (recognised by their header row).
    """
    format_key = format_key or detect_format(data, filename, saved_formats)
    if format_key == CAMT:
        return read_camt(data, filename)
    if format_key == MT940:
        return read_mt940(data, filename)
    saved = _saved(format_key, saved_formats)
    if saved is not None:
        return read_csv_with_settings(data, saved.settings, format_key)
    # STARMONEY_CSV or UNKNOWN_CSV: an unknown CSV is refused by the StarMoney reader with the same message as
    # before ("unknown_format"); the upload window then opens the teach screen.
    return read_starmoney_csv(decode_text(data))


def business_rules(business):
    return list(BankAccountRule.objects.filter(business=business).select_related('payment_method'))


def find_account(business, bank_file: Optional[BankFile], filename: str, saved_format=None) -> AccountMatch:
    format_payment_method = saved_format.payment_method if saved_format is not None else None
    return match_account(business_rules(business), bank_file, filename, format_payment_method)


def _preview_rows(rows) -> List[dict]:
    return [{
        "booking_date": r.booking_date,
        "amount": r.amount,
        "currency": r.currency or "EUR",
        "name": r.name,
        "purpose": r.purpose,
        "bank_reference": r.bank_reference,
    } for r in rows[:PREVIEW_ROWS]]


def last_import(business, sha256: str) -> Optional[BankFileImport]:
    """The latest time this exact file was imported or skipped in this business."""
    return BankFileImport.objects.filter(business=business, sha256=sha256).order_by('-imported_at', '-id').first()


@dataclass
class InspectResult:
    file_name: str
    sha256: str
    format_key: str
    row_count: int = 0
    first_date: Optional[date] = None
    last_date: Optional[date] = None
    own_accounts: List[str] = field(default_factory=list)
    payment_method_id: Optional[int] = None
    payment_method_name: Optional[str] = None
    matched_by: str = ""
    already_imported: bool = False
    last_imported_at: Optional[object] = None
    new_count: int = 0          # rows that are not in the app yet
    known_count: int = 0        # rows that are in the app already
    preview: List[dict] = field(default_factory=list)
    problems: List[str] = field(default_factory=list)
    problem_count: int = 0
    format_id: Optional[int] = None       # a saved CSV format
    format_name: Optional[str] = None
    guess: Optional[dict] = None          # unknown CSV: the suggested settings for the teach screen


def inspect(business, filename: str, data: bytes) -> InspectResult:
    """What the file is, whose account it is, and what an import would do. Saves nothing.

    Raises BankFileError for files that cannot be read at all (a broken ZIP, an XML that is no bank statement...).
    An unknown CSV is not an error here: format_key is "unknown_csv", `guess` holds the suggested settings, and the
    preview shows the rows as those settings would read them.
    """
    sha256 = file_sha256(data)
    saved_formats = business_formats(business)
    format_key = detect_format(data, filename, saved_formats)
    result = InspectResult(file_name=filename, sha256=sha256, format_key=format_key)
    saved = _saved(format_key, saved_formats)
    if saved is not None:
        result.format_id, result.format_name = saved.id, saved.name

    bank_file = None
    if format_key == UNKNOWN_CSV:
        result.guess = guess_format(data)
        try:
            # The rows as the guessed settings read them (not used for matching: nothing is known yet)
            guessed = read_csv_with_settings(data, result.guess["settings"], UNKNOWN_CSV)
            result.preview = _preview_rows(guessed.rows)
            result.row_count = len(guessed.rows)
            result.problems = guessed.problems[:MAX_PROBLEMS_SHOWN]
            result.problem_count = len(guessed.problems)
        except BankFileError as e:
            result.problems = [e.detail]
            result.problem_count = 1
    else:
        bank_file = parse_file(data, filename, saved_formats, format_key)

    match = find_account(business, bank_file, filename, saved)
    if match.payment_method is not None:
        result.payment_method_id = match.payment_method.id
        result.payment_method_name = match.payment_method.name
    result.matched_by = match.matched_by

    previous = last_import(business, sha256)
    result.already_imported = previous is not None
    result.last_imported_at = previous.imported_at if previous else None

    if bank_file is not None:
        rows = bank_file.rows
        result.row_count = len(rows)
        result.own_accounts = sorted(bank_file.own_accounts)
        if rows:
            dates = [r.booking_date for r in rows]
            result.first_date, result.last_date = min(dates), max(dates)
        matches = match_rows(rows, _stored_rows(business))
        result.new_count = sum(1 for m in matches if m.status == NEW)
        result.known_count = len(matches) - result.new_count
        result.preview = _preview_rows(rows)
        result.problems = bank_file.problems[:MAX_PROBLEMS_SHOWN]
        result.problem_count = len(bank_file.problems)
    return result


def preview_settings(data: bytes, settings: dict) -> dict:
    """The teach screen's live preview: the file's first rows as the given settings split them, and the rows as they
    would be saved. Settings that cannot read the file yet give problems, not an error (the user is still choosing).
    """
    text = decode_with(data, settings.get("encoding", "auto"))
    raw_rows = csv_rows(text, settings.get("separator", ";"), limit=RAW_ROWS)
    header_row = int(settings.get("header_row", 0))
    headers = [c.strip() for c in raw_rows[header_row]] if header_row < len(raw_rows) else []
    out = {"headers": headers, "raw_rows": raw_rows, "rows": [], "row_count": 0, "problems": [],
           "problem_count": 0, "own_accounts": []}
    try:
        bank_file = read_csv_with_settings(data, settings, UNKNOWN_CSV)
    except BankFileError as e:
        out["problems"] = [e.detail]
        out["problem_count"] = 1
        return out
    out.update(rows=_preview_rows(bank_file.rows), row_count=len(bank_file.rows),
               problems=bank_file.problems[:MAX_PROBLEMS_SHOWN], problem_count=len(bank_file.problems),
               own_accounts=sorted(bank_file.own_accounts))
    return out


def create_format(*, business, user, data: bytes, name: str, settings: dict, payment_method=None) -> BankFileFormat:
    """Save a taught CSV format. The header row of `data` (read with `settings`) is its fingerprint.

    Refused when the settings read no row ("no_rows") or the business already has a format for this header row
    ("format_exists"). `payment_method`: the bank account for files of a format without an own-account column.
    """
    bank_file = read_csv_with_settings(data, settings, UNKNOWN_CSV)
    if not bank_file.rows:
        raise BankFileError("no_rows", "These settings read no booking from the file.")
    headers = header_of(data, settings)
    fingerprint = header_fingerprint(headers)
    if BankFileFormat.objects.filter(business=business, header_fingerprint=fingerprint).exists():
        raise BankFileError("format_exists", "A format for files with this header row is saved already.")
    try:
        return BankFileFormat.objects.create(
            business=business,
            name=(name or "").strip()[:100] or "CSV",
            header_fingerprint=fingerprint,
            headers=headers,
            settings=settings,
            payment_method=payment_method,
            created_by=user if getattr(user, 'is_authenticated', False) else None,
        )
    except IntegrityError:
        raise BankFileError("format_exists", "A format for files with this header row is saved already.")


def import_file(*, business, user, data: bytes, filename: str, payment_method=None,
                method_name: Optional[str] = None, source: str = "upload",
                is_auto_sync: bool = False) -> ImportOutcome:
    """Import one bank file into the business. Raises BankFileError for files that cannot be read or saved.

    The bank account: `payment_method` (chosen by the user) wins; else `method_name` as given (the old endpoint's
    fallback for a method that is not an id); else the account found from the file (Part C). No account at all:
    refused with code "unknown_account".
    `method_name` is stored in Transaction.method (the payment method's name, as before).
    `source` ("upload" | "folder") is recorded in the import history.
    """
    saved_formats = business_formats(business)
    format_key = detect_format(data, filename, saved_formats)
    bank_file = parse_file(data, filename, saved_formats, format_key)
    if payment_method is None and not method_name:
        match = find_account(business, bank_file, filename, _saved(format_key, saved_formats))
        if match.payment_method is None:
            raise BankFileError("unknown_account",
                                "The bank account of this file is not known. Choose the bank account.")
        payment_method = match.payment_method
    if payment_method is not None:
        method_name = payment_method.name
    history = BankFileImport(
        business=business,
        file_name=(filename or '')[:255],
        sha256=file_sha256(data),
        format_key=bank_file.format_key,
        payment_method=payment_method,
        source=source if source in ('upload', 'folder') else 'upload',
        status='imported',
        imported_by=user if getattr(user, 'is_authenticated', False) else None,
    )
    outcome = save_bank_file(business=business, user=user, bank_file=bank_file, filename=filename,
                             method_name=method_name, is_auto_sync=is_auto_sync, history=history)
    outcome.payment_method_id = payment_method.id if payment_method is not None else None
    outcome.payment_method_name = method_name
    return outcome


def _stored_rows(business):
    """All stored rows of this business; only the fields the matching reads."""
    return list(
        Transaction.objects.filter(business=business)
        .only('id', 'internal_id', 'datetime', 'method', 'amount', 'date', 'from_or_to')
    )


def save_bank_file(*, business, user, bank_file: BankFile, filename: str, method_name: Optional[str],
                   is_auto_sync: bool = False, history: Optional[BankFileImport] = None) -> ImportOutcome:
    # =========================================================================
    # OPTIMIZATION: Pre-load data into memory (avoid N queries)
    # =========================================================================

    # Pre-load all existing currencies for this business into a dict: {code: "Name (Code)"}
    currency_cache = {}
    for c in Currency.objects.filter(business=business, is_active=True):
        currency_cache[c.code.upper()] = f"{c.name} ({c.code})"

    # Build hardcoded currency name lookup from Transaction.CURRENCY_CHOICES
    hardcoded_currencies = {}
    if hasattr(Transaction, 'CURRENCY_CHOICES'):
        for name, code in Transaction.CURRENCY_CHOICES:
            hardcoded_currencies[code] = name

    # Track currencies that need to be created
    currencies_to_create = {}  # {code: Currency object}

    def get_currency_label(code: str) -> str:
        """Get currency label from cache or prepare for creation."""
        if not code:
            return currency_cache.get('EUR', 'EUR')

        code = str(code).strip().upper()

        # Check cache first
        if code in currency_cache:
            return currency_cache[code]

        # Check if we're already planning to create this currency
        if code in currencies_to_create:
            c = currencies_to_create[code]
            return f"{c.name} ({c.code})"

        # Need to create - prepare the object (will bulk create later)
        currency_name = hardcoded_currencies.get(code, code)
        new_currency = Currency(
            business=business,
            name=currency_name,
            code=code,
            is_active=True
        )
        currencies_to_create[code] = new_currency

        # Return the label we'll use
        label = f"{currency_name} ({code})"
        currency_cache[code] = label  # Add to cache for future lookups in same batch
        return label

    matches = match_rows(bank_file.rows, _stored_rows(business))

    # =========================================================================
    # Process rows: sort into to_create and to_update lists
    # =========================================================================

    transactions_to_create = []
    transactions_to_update = []  # Existing DB transactions that need method updated
    created_count = 0
    updated_count = 0
    skipped_count = 0
    error_details = list(bank_file.problems)
    error_count = len(error_details)

    for match in matches:
        row = match.row
        try:
            currency_label = get_currency_label(row.currency)
            if match.status == DUPLICATE:
                skipped_count += 1
            elif match.status == FOUND:
                existing_tx = match.stored
                # DUPLICATE FOUND — update the method field on the existing record
                # IMPORTANT: method is NOT part of the key, so re-importing with a different payment method
                # updates existing records
                if existing_tx.method != method_name:
                    existing_tx.method = method_name
                    transactions_to_update.append(existing_tx)
                    updated_count += 1
                else:
                    # Same method, nothing to change
                    skipped_count += 1
            else:
                # NEW TRANSACTION — prepare for bulk_create (numbered inside the atomic block below)
                transactions_to_create.append(Transaction(
                    business=business,
                    status="review_required",
                    datetime=match.key,
                    method=method_name,  # Use resolved PaymentMethod name, not ID
                    amount=row.amount,
                    date=row.booking_date,
                    description=row.description,
                    currency=currency_label,
                    from_or_to=row.name,
                    tax=None,
                    category=None,
                    subcategory=None,
                    vehicle=None,
                    internal_comments='',
                ))
                created_count += 1
        except Exception as e:
            logger.warning("Bank import: row %s skipped: %s", row.line, e)
            error_details.append(f"Row {row.line}: {str(e)}")
            error_count += 1

    # =========================================================================
    # Bulk create + bulk update in atomic transaction
    # =========================================================================

    try:
        with db_transaction.atomic():
            # First, create any new currencies
            if currencies_to_create:
                Currency.objects.bulk_create(list(currencies_to_create.values()))

            # Bulk CREATE new transactions in batches of 1000
            if transactions_to_create:
                # 27 Nov 2026 (B9): number the new rows here, inside the transaction (SQLite holds the write
                # lock from its start), so a car or bank row saved during the import cannot take the same number
                highest = Transaction.objects.filter(business=business).aggregate(m=Max('internal_id'))['m'] or 0
                for offset, new_tx in enumerate(transactions_to_create, start=1):
                    new_tx.internal_id = highest + offset
                batch_size = 1000
                for i in range(0, len(transactions_to_create), batch_size):
                    batch = transactions_to_create[i:i + batch_size]
                    Transaction.objects.bulk_create(batch)

            # Bulk UPDATE existing transactions' method in batches of 1000
            if transactions_to_update:
                batch_size = 1000
                for i in range(0, len(transactions_to_update), batch_size):
                    batch = transactions_to_update[i:i + batch_size]
                    Transaction.objects.bulk_update(batch, ['method'])

            # Import history (28 Nov 2026), saved together with the rows
            if history is not None:
                history.created_count = created_count
                history.updated_count = updated_count
                history.skipped_count = skipped_count
                history.error_count = error_count
                history.save()

    except Exception as e:
        logger.exception("Bank import: saving the rows failed")
        raise BankFileError("save_failed", f"Failed to save transactions: {str(e)}")

    # Build result message
    parts = []
    if created_count > 0:
        parts.append(f"{created_count} created")
    if updated_count > 0:
        parts.append(f"{updated_count} updated (method)")
    if skipped_count > 0:
        parts.append(f"{skipped_count} unchanged")
    if error_count > 0:
        parts.append(f"{error_count} errors")

    message = f"Import completed: {', '.join(parts) if parts else 'no changes'}"
    if error_count > 0 and error_details[:5]:
        message += f". First errors: {'; '.join(error_details[:5])}"

    if created_count > 0 or updated_count > 0:
        _log_import(business=business, user=user, filename=filename, method_name=method_name,
                    is_auto_sync=is_auto_sync, created_count=created_count, updated_count=updated_count,
                    skipped_count=skipped_count, error_count=error_count, format_key=bank_file.format_key)

    return ImportOutcome(
        format_key=bank_file.format_key,
        created_count=created_count,
        updated_count=updated_count,
        skipped_count=skipped_count,
        error_count=error_count,
        error_details=error_details,
        message=message,
    )


def _log_import(*, business, user, filename, method_name, is_auto_sync, created_count, updated_count,
                skipped_count, error_count, format_key=STARMONEY_CSV):
    """Activity Logging (distinguishes System vs User).

    Every format is logged as a bank file import (29 Nov 2026, the owner's choice; before, StarMoney CSV files were
    logged as "StarMoney Import" / "StarMoney Auto-Sync"). `format_key` is kept in the details.
    """
    try:
        # If automated background sync, record under System (user=None). Otherwise use current user.
        log_user = None if is_auto_sync else user
        file_display_name = filename or 'bank file'
        log_entity_name = (f"Bank file auto-import: {method_name}" if is_auto_sync
                           else f"Bank file import: {method_name}")
        source = "bank_file_auto_import" if is_auto_sync else "bank_file_manual_import"
        actor_name = "System" if is_auto_sync else (getattr(log_user, 'username', 'User') if log_user else "System")

        log_details = {
            "en": f"{actor_name} imported {created_count} new transaction(s) ({skipped_count} skipped/duplicate, {updated_count} updated) from {file_display_name} for {method_name}.",
            "de": f"{actor_name} hat {created_count} neue Transaktion(en) ({skipped_count} übersprungen/Duplikat, {updated_count} aktualisiert) aus {file_display_name} für {method_name} importiert.",
            "source": source,
            "format": format_key,
            "file": file_display_name,
            "bank": method_name,
            "created": created_count,
            "updated": updated_count,
            "skipped": skipped_count,
            "errors": error_count,
        }

        ActivityLog.objects.create(
            business=business,
            user=log_user,
            action='create',
            entity_type='transaction',
            entity_id=None,
            entity_name=log_entity_name,
            details=json.dumps(log_details, ensure_ascii=False)
        )
    except Exception as log_ex:
        logger.warning("Bank import: activity log not saved: %s", log_ex)
