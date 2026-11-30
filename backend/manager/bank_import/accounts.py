"""
Bank account rules and the "already handled" list (plan, Parts D and E; phase 4).

A rule says how the bank files of one bank account (a PaymentMethod) are recognised: account numbers / IBANs and words
in the file name. `is_active` switches on automatic import from the desktop app's bank files folder. Rules live on the
server, so every PC of the business uses the same ones.
The import history (BankFileImport) tells the desktop app which files were handled already (by their SHA-256), so two
PCs do not import the same file twice, and records the older files skipped when an account is switched on.
"""

import re
from typing import Iterable, List, Optional

from django.db import IntegrityError, transaction

from manager.models import BankAccountRule, BankFileFormat, BankFileImport

from .detect import split_account_ids
from .rows import BankFileError

MAX_HASHES = 500
SHA256 = re.compile(r"^[0-9a-f]{64}$")


def clean_account_ids(values: Iterable[str]) -> List[str]:
    """Normalised, without duplicates, in the given order."""
    seen = []
    for value in values:
        for account in split_account_ids(value):
            if account not in seen:
                seen.append(account)
    return seen


def clean_name_words(values: Iterable[str]) -> List[str]:
    seen = []
    for value in values:
        for word in (w.strip().lower() for w in re.split(r"[,;\n]", value or "")):
            if word and word not in seen:
                seen.append(word)
    return seen


def format_label(business, format_key: str) -> Optional[str]:
    """The saved CSV format's name for "csv:<id>" (None for the built-in formats)."""
    if not format_key.startswith("csv:"):
        return None
    try:
        saved = BankFileFormat.objects.filter(business=business, id=int(format_key[4:])).first()
    except ValueError:
        return None
    return saved.name if saved else None


def _last_imports(business) -> dict:
    """The latest imported file per payment method (one query)."""
    latest = {}
    for item in BankFileImport.objects.filter(business=business, status='imported', payment_method__isnull=False) \
            .order_by('-imported_at', '-id'):
        latest.setdefault(item.payment_method_id, item)
    return latest


def list_rules(business) -> List[dict]:
    latest = _last_imports(business)
    names = {}
    out = []
    for rule in BankAccountRule.objects.filter(business=business).select_related('payment_method') \
            .order_by('payment_method__name'):
        last = latest.get(rule.payment_method_id)
        last_import = None
        if last is not None:
            if last.format_key not in names:
                names[last.format_key] = format_label(business, last.format_key)
            last_import = {
                "file_name": last.file_name,
                "format_key": last.format_key,
                "format_name": names[last.format_key],
                "source": last.source,
                "imported_at": last.imported_at,
                "created_count": last.created_count,
                "updated_count": last.updated_count,
                "skipped_count": last.skipped_count,
                "error_count": last.error_count,
            }
        out.append({
            "payment_method_id": rule.payment_method_id,
            "payment_method_name": rule.payment_method.name,
            "payment_method_active": rule.payment_method.is_active,
            "account_ids": split_account_ids(rule.account_ids),
            "name_words": clean_name_words([rule.name_words]),
            "is_active": rule.is_active,
            "last_import": last_import,
        })
    return out


def save_rule(business, payment_method, account_ids: Iterable[str], name_words: Iterable[str],
              is_active: bool) -> BankAccountRule:
    """Create or update the rule of this bank account. Switching it on needs at least one way to recognise its files
    (an account number or a name word): refused with code "cannot_recognise"."""
    accounts = clean_account_ids(account_ids)
    words = clean_name_words(name_words)
    if is_active and not (accounts or words):
        raise BankFileError("cannot_recognise",
                            "Add an account number or a word from the file name before switching the account on.")
    defaults = {"account_ids": ", ".join(accounts), "name_words": ", ".join(words), "is_active": is_active}
    try:
        with transaction.atomic():
            rule, _ = BankAccountRule.objects.update_or_create(
                business=business, payment_method=payment_method, defaults=defaults)
    except IntegrityError:
        # Two saves of a new rule at the same moment (e.g. two PCs): the other one created it; update that one
        rule = BankAccountRule.objects.get(business=business, payment_method=payment_method)
        for field, value in defaults.items():
            setattr(rule, field, value)
        rule.save()
    return rule


def handled_hashes(business, hashes: Iterable[str]) -> List[str]:
    """Which of these file fingerprints were imported or skipped in this business already."""
    wanted = [h.lower() for h in hashes if SHA256.match((h or "").lower())][:MAX_HASHES]
    if not wanted:
        return []
    found = set(BankFileImport.objects.filter(business=business, sha256__in=wanted).values_list('sha256', flat=True))
    return [h for h in wanted if h in found]


def record_skipped(business, user, files: Iterable[dict], payment_method_for) -> int:
    """Mark files as handled without importing them (status "skipped"), e.g. the older files of an account that is
    switched on for the first time. `payment_method_for(id)` returns the business's payment method or None.
    Files handled already are left alone. Returns how many were recorded."""
    recorded = 0
    files = list(files)[:MAX_HASHES]
    known = set(handled_hashes(business, [f.get("sha256", "") for f in files]))
    for item in files:
        sha256 = (item.get("sha256") or "").lower()
        if not SHA256.match(sha256) or sha256 in known:
            continue
        BankFileImport.objects.create(
            business=business,
            file_name=(item.get("file_name") or "")[:255],
            sha256=sha256,
            format_key="",
            payment_method=payment_method_for(item.get("payment_method_id")),
            source="folder",
            status="skipped",
            imported_by=user if getattr(user, 'is_authenticated', False) else None,
        )
        known.add(sha256)
        recorded += 1
    return recorded
