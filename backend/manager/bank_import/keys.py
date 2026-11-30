"""
Duplicate keys, counting identical rows, and matching a file's rows against the rows already stored.

The key of an imported row is stored in Transaction.datetime (a CharField; the name is historical):
- with a bank reference: the reference; the same reference with another amount: "<ref>|<amount>"
- without: "<date>|<amount>|<name>|<description[:50]>". Identical rows in one file are counted in file order:
  the first keeps exactly that key (so rows stored before 28 Nov 2026 still match), the second gets "<key>|#2",
  the third "<key>|#3", ... (before 28 Nov the second one was dropped: the "two car washes" problem).

Matching, in two passes (each stored row is matched at most once per import):
1. Exact, all rows: a reference finds the row stored under it; a row without a reference finds the row stored under
   its counted key (the first occurrence also under the pre-25-Nov "legacy" key).
2. Rows that pass 1 did not find (29 Nov 2026: rows without a reference too, but those only loosely and only against
   stored rows that have a reference; see pass 2b). Rows with a reference:
   a. the row stored under its date|amount|name|purpose key (also "|#2", "|#3"): rows imported from a file without
      references are recognised once a file has them (as before 28 Nov);
   b. loose: a stored imported row with the same booking date, the same amount and the same normalised name, counted
      the same way. This covers switching formats (StarMoney CSV now, CAMT later: other references, other purpose
      text). Rows typed in by hand (no key) are never matched.
"""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, List, Optional, Sequence

from .rows import BankRow

FOUND = "found"
NEW = "new"
# The same reference twice in one file with the same date, amount, name and purpose: one booking listed twice.
# (Same reference and amount but another date, name or purpose: two bookings, the second keyed "<ref>|#2".)
DUPLICATE = "duplicate"


@dataclass
class Match:
    row: BankRow
    status: str           # FOUND / NEW / DUPLICATE
    key: str              # the key the row is stored under when it is new
    stored: Any = None    # the stored Transaction it matched (FOUND)


def composite_key(row: BankRow) -> str:
    return f"{row.booking_date.isoformat()}|{row.amount}|{row.name}|{row.description[:50]}"


def legacy_key(row: BankRow) -> Optional[str]:
    """The key as the importer before 25 Nov 2026 built it (StarMoney CSV only)."""
    if row.legacy_amount is None:
        return None
    return f"{row.booking_date.isoformat()}|{row.legacy_amount}|{row.name}|{row.description[:50]}"


def counted_key(key: str, occurrence: int) -> str:
    return key if occurrence == 1 else f"{key}|#{occurrence}"


def normalise_name(name: Optional[str]) -> str:
    """Lower case, letters and digits only, first 30 characters ("Müller & Söhne GmbH." -> "müllersöhnegmbh")."""
    return "".join(ch for ch in (name or "").lower() if ch.isalnum())[:30]


def _same_booking(a: BankRow, b: BankRow) -> bool:
    return (a.booking_date, a.amount, a.name, a.description) == (b.booking_date, b.amount, b.name, b.description)


def match_rows(rows: Sequence[BankRow], stored_rows: Sequence[Any]) -> List[Match]:
    """Decide for every row whether it is already stored, new, or listed twice in the file.

    `stored_rows` are the business's Transactions (pk, internal_id, datetime, amount, date, from_or_to are read).
    """
    by_key = {}
    for stored in stored_rows:
        if stored.datetime:
            by_key[stored.datetime] = stored
    claimed = set()

    def take(candidate):
        if candidate is not None and candidate.pk not in claimed:
            claimed.add(candidate.pk)
            return candidate
        return None

    matches: List[Optional[Match]] = [None] * len(rows)
    first_with_reference = {}
    rows_with_key = {}   # reference key -> the different bookings in this file that used it
    occurrences = Counter()
    waiting = []   # rows with a reference that pass 1 did not find
    waiting_without_reference = []   # rows without a reference that pass 1 did not find

    # Pass 1: exact keys
    for i, row in enumerate(rows):
        if row.bank_reference:
            reference = row.bank_reference
            key = reference
            # The amount is a safety check: the same reference with another amount is not the same booking
            # (it is stored under "reference|amount", so both rows are kept).
            same_reference = by_key.get(reference)
            if same_reference is None:
                same_reference = first_with_reference.get(reference)
            if same_reference is not None and same_reference.amount != row.amount:
                key = f"{reference}|{row.amount}"
            first_with_reference.setdefault(reference, row)
            variants = rows_with_key.setdefault(key, [])
            if any(_same_booking(earlier, row) for earlier in variants):
                # One booking listed twice (e.g. two overlapping statements in one ZIP)
                matches[i] = Match(row, DUPLICATE, key)
                continue
            variants.append(row)
            # The bank used the reference for another booking with the same amount: count it like rows without a
            # reference ("<key>|#2"), so both are kept
            key = counted_key(key, len(variants))
            found = take(by_key.get(key))
            matches[i] = Match(row, FOUND if found else NEW, key, found)
            if found is None:
                waiting.append(i)
        else:
            base = composite_key(row)
            occurrences[base] += 1
            occurrence = occurrences[base]
            key = counted_key(base, occurrence)
            found = take(by_key.get(key))
            if found is None and occurrence == 1:
                old = legacy_key(row)
                if old:
                    found = take(by_key.get(old))
            matches[i] = Match(row, FOUND if found else NEW, key, found)
            if found is None:
                waiting_without_reference.append(i)

    # Pass 2a: rows with a new reference, stored earlier under the date|amount|name|purpose key
    still_new = []
    for i in waiting:
        row = matches[i].row
        base = composite_key(row)
        found = take(by_key.get(base))
        if found is None:
            old = legacy_key(row)
            if old:
                found = take(by_key.get(old))
        occurrence = 2
        while found is None and counted_key(base, occurrence) in by_key:
            found = take(by_key[counted_key(base, occurrence)])
            occurrence += 1
        if found is not None:
            matches[i] = Match(row, FOUND, matches[i].key, found)
        else:
            still_new.append(i)

    # Pass 2b: loose (same booking date, amount and name), counted in file order.
    # A row WITH a reference may match any stored imported row. A row WITHOUT a reference only matches a stored row
    # that has a reference (29 Nov 2026, the owner's choice): so switching from CAMT to a CSV without references adds
    # nothing twice, while two rows without references are never glued together (they differ only in the purpose,
    # which the exact pass already compared).
    loose = sorted(still_new + waiting_without_reference)
    if loose:
        groups = defaultdict(list)
        for stored in sorted(stored_rows, key=lambda s: (s.internal_id or 0, s.pk)):
            if stored.datetime and stored.pk not in claimed and stored.date is not None and stored.amount is not None:
                groups[(stored.date, stored.amount, normalise_name(stored.from_or_to))].append(stored)
        for i in loose:
            row = matches[i].row
            group = groups.get((row.booking_date, row.amount, normalise_name(row.name)), [])
            for candidate in list(group):
                if candidate.pk in claimed:
                    group.remove(candidate)
                    continue
                if not row.bank_reference and not has_reference_key(candidate):
                    continue
                group.remove(candidate)
                take(candidate)
                matches[i] = Match(row, FOUND, matches[i].key, candidate)
                break

    return matches


COMPOSITE_KEY = re.compile(r"^\d{4}-\d{2}-\d{2}\|")


def has_reference_key(stored) -> bool:
    """A stored row keyed by a bank reference ("REF-1", "REF-1|-12.00", "REF-1|#2"), not by date|amount|name|purpose."""
    return bool(stored.datetime) and not COMPOSITE_KEY.match(stored.datetime)
