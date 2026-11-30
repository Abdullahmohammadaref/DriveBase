"""
MT940 bank statements (SWIFT text format, German banks: DFÜ-Abkommen Anlage 3). Written here, no library.

A file may hold several statements (separated by a line "-"). Fields used:
- :25:  the dealer's account: "BLZ/account number" or an IBAN (own account)
- :60F: / :60M: opening balance; its currency is the statement's currency
- :61:  one booking: value date YYMMDD, optional entry date MMDD, mark C/D/RC/RD (RC/RD are reversals: RC = money
        out, RD = money in), optional funds code letter, amount with comma decimals, type (N + 3 letters), customer
        reference, then "//" + bank reference
- :86:  details of that booking. German structured form: "166?00GUTSCHRIFT?20purpose?21...?30BLZ?31IBAN?32name";
        ?00 booking text, ?20-?29 and ?60-?63 purpose, ?30 BLZ/BIC, ?31 account/IBAN, ?32-?33 name. Any other text
        is taken as the purpose.
Reference: the bank reference after "//"; else the customer reference unless it is NONREF; else "" (counting applies).
"""

import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, List, Optional

from .csv_formats import decode_text, normalise_account
from .rows import BankFile, BankFileError, BankRow

MT940 = "mt940"

TAG = re.compile(r"^:(\d{2}[A-Z]?):(.*)$")
LINE_61 = re.compile(
    r"^(?P<value>\d{6})(?P<entry>\d{4})?(?P<mark>RC|RD|C|D)(?P<funds>[A-Z])?(?P<amount>\d+(?:,\d*)?)"
    r"(?P<type>[NSF][A-Z0-9]{3})(?P<customer>.*?)(?://(?P<bank>.*))?$"
)
STRUCTURED_86 = re.compile(r"^\d{3}([^\w\s])\d{2}")
NO_REFERENCE = {"NONREF", "NOTPROVIDED", "NONE"}


def looks_like_mt940(text: str) -> bool:
    return bool(re.search(r"^:20:", text, re.MULTILINE)) and bool(re.search(r"^:61:", text, re.MULTILINE))


def _blocks(text: str) -> List[List[tuple]]:
    """Statements as lists of (tag, value); a value keeps its continuation lines (joined with newlines)."""
    statements: List[List[tuple]] = []
    current: List[tuple] = []
    for raw in text.splitlines():
        line = raw.rstrip("\r")
        stripped = line.strip()
        # SWIFT envelope lines ("{1:F01...}{2:...}{4:", "-}") and statement separators
        if stripped in ("-", "-}") or stripped.startswith("{"):
            if stripped.startswith("-") and current:
                statements.append(current)
                current = []
            continue
        match = TAG.match(line)
        if match:
            current.append([match.group(1), match.group(2)])
        elif current and stripped:
            current[-1][1] += "\n" + line
    if current:
        statements.append(current)
    return statements


def _yymmdd(value: str) -> date:
    year = int(value[:2])
    return date(2000 + year if year < 80 else 1900 + year, int(value[2:4]), int(value[4:6]))


def _entry_date(value_date: date, mmdd: str) -> date:
    """The entry (booking) date MMDD takes its year from the value date; around New Year it may be the next or
    previous year (value 02.01.2027, entry 1231 -> 31.12.2026)."""
    month, day = int(mmdd[:2]), int(mmdd[2:])
    year = value_date.year
    if month == 12 and value_date.month == 1:
        year -= 1
    elif month == 1 and value_date.month == 12:
        year += 1
    return date(year, month, day)


def _subfields(text: str) -> Optional[Dict[str, str]]:
    """German structured :86: as {"00": ..., "20": ..., ...}, or None when the text is not structured."""
    flat = text.replace("\n", "")
    match = STRUCTURED_86.match(flat)
    if not match:
        return None
    separator = re.escape(match.group(1))
    fields: Dict[str, str] = {}
    for key, value in re.findall(separator + r"(\d{2})((?:(?!" + separator + r"\d{2}).)*)", flat[3:]):
        fields[key] = fields.get(key, "") + value
    return fields


def _details(text: str) -> dict:
    fields = _subfields(text)
    if fields is None:
        purpose = " ".join(" ".join(part.split()) for part in text.splitlines() if part.strip())
        return {"purpose": purpose, "first_line": purpose, "name": "", "iban": "", "booking_text": ""}
    purpose_keys = [f"{n}" for n in range(20, 30)] + [f"{n}" for n in range(60, 64)]
    lines = [fields[k] for k in purpose_keys if fields.get(k)]
    # The bank splits the purpose into 27-character pieces anywhere, also inside words: join them without spaces
    purpose = " ".join("".join(lines).split())
    return {
        "purpose": purpose,
        "first_line": " ".join(lines[0].split()) if lines else "",
        "name": " ".join((fields.get("32", "") + fields.get("33", "")).split()),
        "iban": normalise_account(fields.get("31", "")),
        "booking_text": " ".join(fields.get("00", "").split()),
    }


def _own_account(value: str) -> str:
    """:25: "10020030/1234567890", "10020030/1234567890EUR" or an IBAN -> normalised."""
    account = normalise_account(value.split("\n")[0])
    return re.sub(r"(?<=\d)[A-Z]{3}$", "", account)


def read_mt940(data: bytes, filename: str = "") -> BankFile:
    text = decode_text(data)
    if not looks_like_mt940(text):
        raise BankFileError("unknown_format", "The file is not an MT940 bank statement.")
    if re.search(r"^:34F:", text, re.MULTILINE) and not re.search(r"^:60[FM]:", text, re.MULTILINE):
        raise BankFileError("unknown_format",
                            "MT942 files (bookings of the day, not final) are not supported. Use MT940 or CAMT.")
    bank_file = BankFile(format_key=MT940)
    number = 0
    for statement in _blocks(text):
        account = ""
        currency = "EUR"
        pending: Optional[dict] = None

        def finish(item):
            if item is None:
                return
            details = _details(item.get("details", ""))
            purpose = details["purpose"] or details["booking_text"]
            bank_file.rows.append(BankRow(
                booking_date=item["booking_date"],
                value_date=item["value_date"],
                amount=item["amount"],
                currency=currency,
                name=details["name"],
                iban=details["iban"],
                purpose=purpose,
                purpose_first_line=details["first_line"] or purpose,
                bank_reference=item["reference"],
                own_account=account,
                description=purpose,
                line=item["number"],
            ))

        for tag, value in statement:
            if tag == "25":
                account = _own_account(value)
                if account:
                    bank_file.own_accounts.add(account)
            elif tag in ("60F", "60M") and len(value) >= 10:
                currency = value[7:10].upper()
            elif tag == "61":
                finish(pending)
                pending = None
                number += 1
                first = value.split("\n")[0].strip()
                match = LINE_61.match(first)
                if not match:
                    bank_file.problems.append(f"Booking {number}: Cannot read ':61:{first}'")
                    continue
                try:
                    value_date = _yymmdd(match.group("value"))
                    booking_date = _entry_date(value_date, match.group("entry")) if match.group("entry") else value_date
                except ValueError:
                    bank_file.problems.append(f"Booking {number}: Invalid date '{first[:10]}'")
                    continue
                try:
                    amount = Decimal(match.group("amount").replace(",", ".")).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP)
                except InvalidOperation:
                    bank_file.problems.append(f"Booking {number}: Failed to parse amount '{match.group('amount')}'")
                    continue
                if match.group("mark") in ("D", "RC"):
                    amount = -amount
                bank = (match.group("bank") or "").strip()
                customer = (match.group("customer") or "").strip()
                reference = bank if bank.upper() not in NO_REFERENCE else ""
                if not reference and customer.upper() not in NO_REFERENCE:
                    reference = customer
                pending = {"booking_date": booking_date, "value_date": value_date, "amount": amount,
                           "reference": reference, "number": number}
            elif tag == "86" and pending is not None:
                pending["details"] = value
                finish(pending)
                pending = None
        finish(pending)
    return bank_file
