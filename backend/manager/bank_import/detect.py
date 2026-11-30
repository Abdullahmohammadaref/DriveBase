"""
Which format a bank file is, and which bank account (payment method) it belongs to. One implementation, on the
server (plan, Part C).

Format, in this order: ZIP or XML -> CAMT; text with :20: and :61: lines -> MT940; CSV whose header row matches a saved
format of the business -> that format; CSV with the StarMoney header set -> StarMoney CSV; otherwise unknown CSV.
The format found in the content always wins over what the user or a bank account rule expected.

Bank account, in this order: the account inside the file (CAMT IBAN, MT940 :25:, CSV own-account column) against the
rules' account numbers -> an account number or IBAN in the file name -> a rule's name word in the file name -> the
saved format's linked bank account -> unknown (the user picks; uploads can always override).
IBANs and account numbers are compared without spaces, upper case; an account number also matches an IBAN that ends
with it, and "BLZ/account" (MT940) matches the German IBAN made of them.
"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Iterable, List, Optional, Sequence

from .camt import CAMT, looks_like_camt
from .csv_formats import decode_text, header_is_starmoney, matches_saved_format, normalise_account
from .mt940 import MT940, looks_like_mt940
from .rows import BankFile, STARMONEY_CSV, UNKNOWN_CSV

IBAN = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$")
IBAN_IN_TEXT = re.compile(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}")
DIGITS_IN_TEXT = re.compile(r"(?<!\d)\d{6,}(?!\d)")
MIN_ACCOUNT_DIGITS = 6


def saved_format_key(saved_format) -> str:
    return f"csv:{saved_format.id}"


def detect_format(data: bytes, filename: str = "", saved_formats: Sequence = ()) -> str:
    """"camt", "mt940", "csv:<id>" (a saved format of the business), "starmoney_csv" or "unknown_csv"."""
    if looks_like_camt(data):
        return CAMT
    text = decode_text(data)
    if looks_like_mt940(text):
        return MT940
    for saved in saved_formats:
        if matches_saved_format(data, saved.settings or {}, saved.header_fingerprint):
            return saved_format_key(saved)
    if header_is_starmoney(text):
        return STARMONEY_CSV
    return UNKNOWN_CSV


# ---------------------------------------------------------------------------
# Account numbers
# ---------------------------------------------------------------------------

def split_account_ids(text: str) -> List[str]:
    """"DE89 3704 0044 0532 0130 00, 1234567890" -> ["DE89370400440532013000", "1234567890"]."""
    return [a for a in (normalise_account(part) for part in re.split(r"[,;\n]", text or "")) if a]


def _digits_match(left: str, right: str) -> bool:
    return len(left) >= MIN_ACCOUNT_DIGITS and left.lstrip("0") == right.lstrip("0")


def accounts_match(a: str, b: str) -> bool:
    a, b = normalise_account(a), normalise_account(b)
    if not a or not b:
        return False
    if a == b:
        return True
    for x, y in ((a, b), (b, a)):
        if IBAN.match(x) and not IBAN.match(y):
            if "/" in y:
                blz, _, number = y.partition("/")
                return blz.isdigit() and number.isdigit() and x.endswith(blz + number.zfill(10))
            return y.isdigit() and len(y) >= MIN_ACCOUNT_DIGITS and (x.endswith(y) or x.endswith(y.zfill(10)))
    if "/" in a or "/" in b:
        left = a.rsplit("/", 1)[-1]
        right = b.rsplit("/", 1)[-1]
        same_bank = "/" not in a or "/" not in b or a.split("/")[0] == b.split("/")[0]
        return same_bank and left.isdigit() and right.isdigit() and _digits_match(left, right)
    return False


def accounts_in_file_name(filename: str) -> List[str]:
    """IBANs and account numbers (6+ digits, not a date like 20260305) in a file name."""
    name = (filename or "").upper().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    found = IBAN_IN_TEXT.findall(name)
    for digits in DIGITS_IN_TEXT.findall(name):
        if len(digits) == 8 and _is_date(digits):
            continue
        if not any(digits in iban for iban in found):
            found.append(digits)
    return found


def _is_date(digits: str) -> bool:
    try:
        date(int(digits[:4]), int(digits[4:6]), int(digits[6:]))
        return 1990 <= int(digits[:4]) <= 2100
    except ValueError:
        return False


# ---------------------------------------------------------------------------
# Bank account (payment method)
# ---------------------------------------------------------------------------

@dataclass
class AccountMatch:
    payment_method: Optional[object] = None
    matched_by: str = ""          # file_account | file_name_account | name_word | format | ambiguous | ""
    account: str = ""             # the account id that matched (or the file's own account when unknown)


def _rule_accounts(rule) -> List[str]:
    return split_account_ids(rule.account_ids)


def _single(rules: Sequence, matched_by: str, account: str = "") -> Optional[AccountMatch]:
    methods = {rule.payment_method_id: rule.payment_method for rule in rules}
    if len(methods) == 1:
        return AccountMatch(next(iter(methods.values())), matched_by, account)
    if len(methods) > 1:
        return AccountMatch(None, "ambiguous", account)
    return None


def match_account(rules: Iterable, bank_file: Optional[BankFile], filename: str,
                  format_payment_method=None) -> AccountMatch:
    """Which bank account a file belongs to. `rules`: the business's BankAccountRules (with payment_method)."""
    rules = [r for r in rules if r.payment_method is not None and r.payment_method.is_active]
    own = sorted(bank_file.own_accounts) if bank_file is not None else []

    # 1. The account inside the file
    if own:
        hits = [r for r in rules if any(accounts_match(o, a) for o in own for a in _rule_accounts(r))]
        found = _single(hits, "file_account", own[0])
        if found:
            return found
        # A rule that names other accounts does not fit this file, whatever its file name says
        rules = [r for r in rules if not _rule_accounts(r)]

    # 2. An account number or IBAN in the file name
    in_name = accounts_in_file_name(filename)
    if in_name:
        hits = [r for r in rules if any(accounts_match(n, a) for n in in_name for a in _rule_accounts(r))]
        found = _single(hits, "file_name_account", in_name[0])
        if found:
            return found

    # 3. A name word in the file name
    lowered = (filename or "").lower()
    hits = [r for r in rules
            if any(len(w) >= 2 and w in lowered for w in (x.strip().lower() for x in (r.name_words or "").split(",")))]
    found = _single(hits, "name_word")
    if found:
        return found

    # 4. The saved format's bank account (formats without account information, phase 3)
    if format_payment_method is not None and format_payment_method.is_active:
        return AccountMatch(format_payment_method, "format")

    return AccountMatch(None, "", own[0] if own else "")
