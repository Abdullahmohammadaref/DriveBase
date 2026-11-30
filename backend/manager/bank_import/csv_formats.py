"""
CSV bank files.

Phase 1: the built-in format "StarMoney CSV" (moved here unchanged from transaction_api.import_transactions_csv on
28 Nov 2026), plus the German/English number and date readers. Saved formats and the guessing rules come in phase 3.

StarMoney export format:
- Encoding: UTF-8 (with or without BOM), or ANSI/CP1252
- Delimiter: semicolon (;)
- Decimal: comma (,) e.g. 1.000,00 or -50,50; thousand separator: dot (.)
- Columns (German headers, first match wins), e.g. Buchungstag, Begünstigter/Absender - Name, Betrag,
  Betrag - Währung, Verwendungszweckzeile 1, and the bank's booking ID camtTxId
"""

import csv
import hashlib
import io
import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import List, Optional

import pandas

from .rows import BankFile, BankFileError, BankRow, STARMONEY_CSV

logger = logging.getLogger(__name__)

# Dynamic column mapping to support all StarMoney formats (Standard Umsätze & Giro Individual / CAMT)
DATE_COLUMNS = ['Buchungstag', 'Buchungsdatum', 'Valutadatum', 'Wertstellungsdatum', 'Datum']
VALUE_DATE_COLUMNS = ['Valutadatum', 'Wertstellungsdatum']
AMOUNT_COLUMNS = ['Betrag', 'Betrag (EUR)', 'Umsatz']
CURRENCY_COLUMNS = ['Betrag - Währung', 'Währungbetrag', 'Währung', 'Currency']
NAME_COLUMNS = ['Begünstigter/Absender - Name', 'Name', 'Payee', 'Remitter', 'Begünstigter', 'Absender']
PURPOSE_COLUMNS = ['Verwendungszweckzeile 1', 'Verwendungszweck', 'Buchungstext', 'Vorgang']
IBAN_COLUMNS = ['Begünstigter/Absender - IBAN', 'Begünstigter/Absender - Kontonummer', 'IBAN Begünstigter/Absender']
OWN_ACCOUNT_COLUMNS = ['IBAN Auftragskonto', 'Auftragskonto', 'Kontonummer Auftragskonto', 'Kontonummer']
# The bank's own booking ID (StarMoney 'camtTxId', e.g. 2025-09-09-04.31.22.123456: date and time to the
# microsecond). When present it is the duplicate key, like the original importer in views.py. Any letter case.
BANK_ID_COLUMN = 'camttxid'
PURPOSE_LINE = re.compile(r'^Verwendungszweckzeile\s*(\d+)$')

THOUSANDS_DOTS = re.compile(r'^\d{1,3}(\.\d{3})+$')


def decode_text(data: bytes) -> str:
    """UTF-8 with BOM, else UTF-8, else CP1252 (German ANSI)."""
    try:
        try:
            return data.decode('utf-8-sig')
        except UnicodeDecodeError:
            try:
                return data.decode('utf-8')
            except UnicodeDecodeError:
                return data.decode('cp1252')
    except Exception:
        raise BankFileError("unreadable_file", "Please upload a valid CSV file (UTF-8 or ANSI/CP1252 encoded).")


def parse_german_amount(amount_str, legacy: bool = False) -> Decimal:
    """Parse German / StarMoney currency format to Decimal.

    legacy=True reproduces the parser used before 25 Nov 2026 (no thousands-dot rule, no rounding
    to cents); it is only used to recognise rows that were imported and keyed by that parser.
    """
    if not amount_str or pandas.isna(amount_str):
        return Decimal('0')
    try:
        s = str(amount_str).strip().strip('\'"')
        is_negative = s.startswith('-') or s.startswith('–') or s.startswith('—')
        s = s.lstrip('-–— ')
        s = s.replace('€', '').replace('EUR', '').replace('$', '').strip()
        if s.startswith('-') or s.startswith('–') or s.startswith('—'):
            is_negative = True
            s = s.lstrip('-–— ')
        if '.' in s and ',' in s:
            if s.rfind(',') > s.rfind('.'):
                # German standard: 1.234,56 (dot thousands, comma decimal)
                s = s.replace('.', '').replace(',', '.')
            else:
                # English / CAMT format: 1,234.56 (comma thousands, dot decimal)
                s = s.replace(',', '')
        elif ',' in s:
            s = s.replace(',', '.')
        elif not legacy and THOUSANDS_DOTS.match(s):
            # "1.234" / "-12.500": German thousands dots without decimals (no euro amount has 3 decimals)
            s = s.replace('.', '')
        result = Decimal(s)
        if not legacy:
            # Always two decimals, so "50,5" and "50,50" give the same amount and the same duplicate key
            result = result.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        return -result if is_negative else result
    except (InvalidOperation, ValueError):
        return Decimal('0')


def parse_german_date(date_str) -> Optional[date]:
    """Parse date format (YYYY-MM-DD or DD.MM.YYYY or DD/MM/YYYY). None if it is not a real date.

    Before 28 Nov 2026 this returned the ISO text without checking it, so "32.13.2026" failed the whole import
    when saving; now that row is reported as an invalid date and the other rows are imported.
    """
    if not date_str or pandas.isna(date_str):
        return None
    try:
        s = str(date_str).strip().strip('\'"')
        if '-' in s:
            parts = s.split('-')
            if len(parts) == 3:
                return date(int(parts[0]), int(parts[1]), int(parts[2]))
        if '.' in s:
            parts = s.split('.')
            if len(parts) == 3:
                year = '20' + parts[2] if len(parts[2]) == 2 and int(parts[2]) < 50 else parts[2]
                return date(int(year), int(parts[1]), int(parts[0]))
        if '/' in s:
            parts = s.split('/')
            if len(parts) == 3:
                year = '20' + parts[2] if len(parts[2]) == 2 and int(parts[2]) < 50 else parts[2]
                return date(int(year), int(parts[1]), int(parts[0]))
        return None
    except (ValueError, IndexError):
        return None


def normalise_account(value: str) -> str:
    """IBAN / account number without spaces, upper case."""
    return re.sub(r'\s+', '', value or '').upper()


def _first(columns: dict, names):
    return next((columns[n] for n in names if n in columns), None)


def header_is_starmoney(text: str) -> bool:
    """The StarMoney header set: a date column and an amount column from the lists above (semicolons)."""
    try:
        header = next(csv.reader(io.StringIO(text), delimiter=';'), [])
    except csv.Error:
        return False
    names = {h.strip() for h in header}
    return any(n in names for n in DATE_COLUMNS) and any(n in names for n in AMOUNT_COLUMNS)


def _cell(row, column) -> str:
    value = row.get(column) if column is not None else None
    return str(value).strip() if value is not None and pandas.notna(value) else ''


def read_starmoney_csv(text: str) -> BankFile:
    """Read a StarMoney CSV export. Refuses (BankFileError) a file without a date and an amount column."""
    # Parse CSV with pandas (semicolon delimiter)
    try:
        data_table = pandas.read_csv(io.StringIO(text), sep=';', dtype=str)
        data_table = data_table.reset_index(drop=True)
    except Exception as e:
        raise BankFileError("unreadable_file", f"Failed to parse CSV: {str(e)}")

    # Stripped header -> the column as pandas names it
    cols = {str(c).strip(): c for c in data_table.columns}
    date_col = _first(cols, DATE_COLUMNS)
    amount_col = _first(cols, AMOUNT_COLUMNS)
    currency_col = _first(cols, CURRENCY_COLUMNS)
    from_or_to_col = _first(cols, NAME_COLUMNS)
    desc_col = _first(cols, PURPOSE_COLUMNS)
    iban_col = _first(cols, IBAN_COLUMNS)
    own_account_col = _first(cols, OWN_ACCOUNT_COLUMNS)
    value_date_col = next((cols[n] for n in VALUE_DATE_COLUMNS if n in cols and cols[n] != date_col), None)
    bank_id_col = next((cols[c] for c in cols if c.lower() == BANK_ID_COLUMN), None)
    purpose_line_cols = sorted(
        ((int(m.group(1)), cols[c]) for c in cols for m in [PURPOSE_LINE.match(c)] if m), key=lambda x: x[0])

    if not date_col or not amount_col:
        raise BankFileError(
            "unknown_format",
            f"CSV file is missing essential transaction columns. Found columns: "
            f"{', '.join(str(c) for c in data_table.columns[:10])}. Expected at least Date ('Buchungstag' or "
            f"'Buchungsdatum') and Amount ('Betrag')."
        )

    bank_file = BankFile(format_key=STARMONEY_CSV)
    for index, row in data_table.iterrows():
        line = index + 2
        try:
            date_str = row.get(date_col, '')
            amount_str = row.get(amount_col, '')
            parsed_date = parse_german_date(date_str)
            parsed_amount = parse_german_amount(amount_str)

            # Validate
            if not parsed_date:
                bank_file.problems.append(f"Row {line}: Invalid date '{date_str}'")
                continue
            if parsed_amount == Decimal('0') and amount_str and str(amount_str).strip() not in ['0', '0,00', '0.00']:
                bank_file.problems.append(f"Row {line}: Failed to parse amount '{amount_str}'")
                continue

            # No currency column: "EUR"; an empty cell: "" (the business's own EUR label, as before)
            currency = _cell(row, currency_col).upper() if currency_col is not None else 'EUR'
            description = _cell(row, desc_col)
            lines = [_cell(row, c) for _, c in purpose_line_cols] or [description]
            own_account = normalise_account(_cell(row, own_account_col))
            if own_account:
                bank_file.own_accounts.add(own_account)

            bank_file.rows.append(BankRow(
                booking_date=parsed_date,
                value_date=parse_german_date(row.get(value_date_col)) if value_date_col is not None else None,
                amount=parsed_amount,
                currency=currency,
                name=_cell(row, from_or_to_col),
                iban=normalise_account(_cell(row, iban_col)),
                purpose=' '.join(x for x in lines if x),
                purpose_first_line=description,
                bank_reference=_cell(row, bank_id_col),
                own_account=own_account,
                description=description,
                legacy_amount=parse_german_amount(amount_str, legacy=True),
                line=line,
            ))
        except Exception as e:
            logger.warning("Bank import: row %s skipped: %s", line, e)
            bank_file.problems.append(f"Row {line}: {str(e)}")
    return bank_file


# =============================================================================
# Any CSV, read by settings (phase 3): saved formats and the teach screen's live preview
# =============================================================================
#
# settings = {
#   "encoding": "auto" | "utf-8" | "cp1252",
#   "separator": ";" | "," | "\t" | "|",
#   "header_row": 0,                         # index of the header row (rows above it are ignored)
#   "date_format": one of DATE_FORMATS,
#   "decimal_mark": "," | ".",
#   "amount_mode": "signed" | "in_out" | "sign_column",
#   "sign_out_values": ["S", "D", "-", ...], # sign_column mode: values that mean money out (upper case)
#   "columns": {"booking_date": 0, "value_date": None, "amount": 3, "money_in": None, "money_out": None,
#               "sign": None, "name": 2, "purpose": [4, 5], "bank_reference": None, "own_account": None,
#               "currency": None},
# }

SEPARATORS = [";", ",", "\t", "|"]
ENCODINGS = ["auto", "utf-8", "cp1252"]
AMOUNT_MODES = ["signed", "in_out", "sign_column"]
DATE_FORMATS = {
    "dd.mm.yyyy": (re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$"), "dmy"),
    "dd.mm.yy": (re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{2})$"), "dmy"),
    "yyyy-mm-dd": (re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T].*)?$"), "ymd"),
    "dd/mm/yyyy": (re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$"), "dmy"),
    "mm/dd/yyyy": (re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$"), "mdy"),
}
SINGLE_COLUMNS = ["booking_date", "value_date", "amount", "money_in", "money_out", "sign", "name",
                  "bank_reference", "own_account", "currency"]
CURRENCY_TOKENS = re.compile(r"(EUR|USD|CHF|GBP|€|\$|£)", re.IGNORECASE)
MONEY_TEXT = re.compile(r"^([+-]?)(\d[\d.,]*)(-?)$")
SPACES_IN_AMOUNT = re.compile("[\\s ’']")


def parse_date_as(value: str, date_format: str) -> Optional[date]:
    pattern, order = DATE_FORMATS[date_format]
    match = pattern.match((value or "").strip())
    if not match:
        return None
    a, b, c = (int(x) for x in match.groups()[:3])
    if order == "dmy":
        day, month, year = a, b, c
    elif order == "mdy":
        month, day, year = a, b, c
    else:
        year, month, day = a, b, c
    if year < 100:
        year += 2000 if year < 80 else 1900
    try:
        return date(year, month, day)
    except ValueError:
        return None


def money_parts(value: str):
    """("-", "1.234,56") for "-1.234,56 €", "1.234,56-" or "EUR -1.234,56"; None if it is not an amount.
    Only currency signs/codes may surround the number: "Rechnung 4711" is not an amount."""
    s = CURRENCY_TOKENS.sub("", (value or "")).replace("−", "-").replace("–", "-").replace("—", "-")
    s = SPACES_IN_AMOUNT.sub("", s)
    match = MONEY_TEXT.match(s)
    if not match:
        return None
    if match.group(1) == "-" and match.group(3) == "-":
        return None
    sign = "-" if (match.group(1) == "-" or match.group(3) == "-") else ""
    return sign, match.group(2)


def parse_money_as(value: str, decimal_mark: str) -> Optional[Decimal]:
    parts = money_parts(value)
    if parts is None:
        return None
    sign, body = parts
    thousands = "." if decimal_mark == "," else ","
    whole, _, fraction = body.partition(decimal_mark)
    groups = whole.split(thousands)
    # Thousands groups must be real ones: "1.234,56" yes, "1.234.56" (with decimal mark ",") no
    if decimal_mark in fraction or thousands in fraction or any(len(g) != 3 for g in groups[1:]) \
            or not (1 <= len(groups[0]) <= (3 if len(groups) > 1 else 15)):
        return None
    body = "".join(groups) + ("." + fraction if fraction else "")
    if body.endswith("."):
        return None
    try:
        amount = Decimal(body).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return None
    return -amount if sign else amount


def decode_with(data: bytes, encoding: str) -> str:
    if encoding == "cp1252":
        return data.decode("cp1252", errors="replace")
    if encoding == "utf-8":
        try:
            return data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise BankFileError("unreadable_file", "The file is not UTF-8. Choose another encoding.")
    return decode_text(data)


def csv_rows(text: str, separator: str, limit: Optional[int] = None) -> List[List[str]]:
    reader = csv.reader(io.StringIO(text), delimiter=separator)
    rows = []
    try:
        for row in reader:
            rows.append(row)
            if limit is not None and len(rows) >= limit:
                break
    except csv.Error as e:
        raise BankFileError("unreadable_file", f"Failed to parse CSV: {e}")
    return rows


def header_fingerprint(cells: List[str]) -> str:
    normalised = "\x1f".join(" ".join(c.split()).lower() for c in cells)
    return hashlib.sha256(normalised.encode("utf-8")).hexdigest()


def validate_settings(settings: dict, column_count: int) -> None:
    """Raises BankFileError("invalid_settings") when the settings cannot read this file."""
    def bad(message):
        raise BankFileError("invalid_settings", message)

    if settings.get("separator") not in SEPARATORS:
        bad("Unknown separator.")
    if settings.get("encoding", "auto") not in ENCODINGS:
        bad("Unknown encoding.")
    if settings.get("date_format") not in DATE_FORMATS:
        bad("Unknown date format.")
    if settings.get("decimal_mark") not in (",", "."):
        bad("Unknown decimal mark.")
    mode = settings.get("amount_mode")
    if mode not in AMOUNT_MODES:
        bad("Unknown amount mode.")
    columns = settings.get("columns") or {}
    for key in SINGLE_COLUMNS:
        index = columns.get(key)
        if index is not None and not (0 <= index < column_count):
            bad(f"Column for {key} is outside the table.")
    for index in columns.get("purpose") or []:
        if not (0 <= index < column_count):
            bad("A purpose column is outside the table.")
    if columns.get("booking_date") is None:
        bad("Choose the booking date column.")
    if mode in ("signed", "sign_column") and columns.get("amount") is None:
        bad("Choose the amount column.")
    if mode == "in_out" and (columns.get("money_in") is None or columns.get("money_out") is None):
        bad("Choose the money in and money out columns.")
    if mode == "sign_column" and (columns.get("sign") is None or not settings.get("sign_out_values")):
        bad("Choose the sign column and the value that means money out.")


def read_csv_with_settings(data: bytes, settings: dict, format_key: str) -> BankFile:
    text = decode_with(data, settings.get("encoding", "auto"))
    rows = csv_rows(text, settings.get("separator", ";"))
    header_row = int(settings.get("header_row", 0))
    if header_row >= len(rows):
        raise BankFileError("invalid_settings", "The header row is below the end of the file.")
    validate_settings(settings, len(rows[header_row]))
    columns = settings["columns"]
    date_format = settings["date_format"]
    decimal_mark = settings["decimal_mark"]
    mode = settings["amount_mode"]
    out_values = {v.strip().upper() for v in settings.get("sign_out_values") or []}

    bank_file = BankFile(format_key=format_key)
    for index in range(header_row + 1, len(rows)):
        cells = rows[index]
        line = index + 1
        if not any(c.strip() for c in cells):
            continue

        def cell(key_or_index):
            i = columns.get(key_or_index) if isinstance(key_or_index, str) else key_or_index
            return cells[i].strip() if i is not None and i < len(cells) else ""

        date_raw = cell("booking_date")
        if not date_raw and not any(cell(k) for k in ("amount", "money_in", "money_out")):
            continue   # a blank or footer line
        booking_date = parse_date_as(date_raw, date_format)
        if booking_date is None:
            bank_file.problems.append(f"Row {line}: Invalid date '{date_raw}'")
            continue

        if mode == "in_out":
            money_in, money_out = cell("money_in"), cell("money_out")
            parsed_in = parse_money_as(money_in, decimal_mark) if money_in else Decimal("0.00")
            parsed_out = parse_money_as(money_out, decimal_mark) if money_out else Decimal("0.00")
            if parsed_in is None or parsed_out is None or not (money_in or money_out):
                bank_file.problems.append(f"Row {line}: Failed to parse amount '{money_in or money_out}'")
                continue
            amount = abs(parsed_in) - abs(parsed_out)
        else:
            raw = cell("amount")
            amount = parse_money_as(raw, decimal_mark)
            if amount is None:
                bank_file.problems.append(f"Row {line}: Failed to parse amount '{raw}'")
                continue
            if mode == "sign_column":
                amount = -abs(amount) if cell("sign").upper() in out_values else abs(amount)

        purpose_lines = [p for p in (cell(i) for i in columns.get("purpose") or []) if p]
        purpose = " ".join(" ".join(purpose_lines).split())
        own_account = normalise_account(cell("own_account"))
        if own_account:
            bank_file.own_accounts.add(own_account)
        currency = cell("currency").upper()
        value_date = None
        if columns.get("value_date") is not None:
            value_date = parse_date_as(cell("value_date"), date_format)
        bank_file.rows.append(BankRow(
            booking_date=booking_date,
            value_date=value_date,
            amount=amount,
            currency=currency if re.fullmatch(r"[A-Z]{3}", currency) else "",
            name=" ".join(cell("name").split()),
            purpose=purpose,
            purpose_first_line=purpose_lines[0] if purpose_lines else "",
            bank_reference=cell("bank_reference"),
            own_account=own_account,
            description=purpose,
            line=line,
        ))
    return bank_file


def header_of(data: bytes, settings: dict) -> List[str]:
    text = decode_with(data, settings.get("encoding", "auto"))
    header_row = int(settings.get("header_row", 0))
    rows = csv_rows(text, settings.get("separator", ";"), limit=header_row + 1)
    if header_row >= len(rows):
        raise BankFileError("invalid_settings", "The header row is below the end of the file.")
    return [c.strip() for c in rows[header_row]]


def matches_saved_format(data: bytes, settings: dict, fingerprint: str) -> bool:
    try:
        return header_fingerprint(header_of(data, settings)) == fingerprint
    except BankFileError:
        return False
