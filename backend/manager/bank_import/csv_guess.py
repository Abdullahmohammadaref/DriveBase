"""
Guessing the settings of a CSV bank file nobody has taught yet (plan, Part B, rules 1-11).

No machine learning: fixed rules, and everything is a suggestion the user checks on the teach screen.
1. Encoding: UTF-8 (with or without BOM), else CP1252.
2. Separator: ; , tab |  - the right one gives the same number of columns on (nearly) every line.
3. Header row: the first row whose cells are mostly text, followed by rows with dates or amounts
   (some banks put a few account lines above the table).
4. Date columns: every value parses in one date format. Two date columns: header words decide which is the booking
   date and which the value date.
5. Money columns: every value is a number (only currency signs around it). Decimal mark: the last separator with
   1-2 digits after it ("1.234,56" -> comma). Only "1.234"-like values: one question with that example.
6. Two money columns with a value in only one of them per row: money in / money out (header words decide, the user
   can swap).
7. A column of only S/H, D/C, +/- (Soll/Haben, Debit/Credit): sign column for an unsigned amount column.
8. Name and purpose: text columns, header words help; several purpose columns are joined; otherwise the column with
   the longest texts is the purpose.
9. Bank reference: values all different, never empty, not a date or amount.
10. Own account: one repeated IBAN / account number.
11. Currency: a column of 3-letter codes.
"""

import re
from collections import Counter
from typing import List, Optional

from .csv_formats import SEPARATORS, csv_rows, money_parts, normalise_account, parse_date_as
from .rows import BankFileError

SAMPLE_ROWS = 500
RAW_ROWS = 15
DATE_ORDER = ["dd.mm.yyyy", "dd.mm.yy", "yyyy-mm-dd", "dd/mm/yyyy", "mm/dd/yyyy"]

VALUE_DATE_WORDS = ["valuta", "wert", "value"]
AMOUNT_WORDS = ["betrag", "amount", "umsatz", "summe"]
IN_WORDS = ["haben", "eingang", "gutschrift", "credit", "einnahme", "einzahlung", "zufluss", "@in"]
OUT_WORDS = ["soll", "ausgang", "lastschrift", "debit", "ausgabe", "auszahlung", "abfluss", "@out"]
BALANCE_WORDS = ["saldo", "balance", "kontostand"]
NAME_WORDS = ["name", "empfaenger", "auftraggeber", "beguenstigter", "payee", "absender", "zahlungspflichtiger",
              "counterparty", "partner"]
PURPOSE_WORDS = ["verwendungszweck", "buchungstext", "purpose", "reference", "betreff", "beschreibung",
                 "description", "details", "memo", "vorgang", "@text"]
REFERENCE_WORDS = ["camttxid", "txid", "transaktions-id", "transaktionsid", "transaction id", "buchungs-id",
                   "buchungsreferenz", "bankreferenz", "bank reference", "referenznummer", "@id"]
OWN_ACCOUNT_WORDS = ["auftragskonto", "kontonummer", "@konto", "@account"]
CURRENCY_WORDS = ["waehrung", "currency", "whrg"]
SIGN_PAIRS = [("S", "H"), ("D", "C"), ("-", "+"), ("SOLL", "HABEN"), ("DEBIT", "CREDIT"), ("DBIT", "CRDT")]

IBAN_LIKE = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{10,30}$")
BIC_LIKE = re.compile(r"^[A-Z]{6}[A-Z0-9]{2}([A-Z0-9]{3})?$")


def _norm(header: str) -> str:
    h = (header or "").strip().lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        h = h.replace(a, b)
    return h


def _has(header: str, words: List[str]) -> bool:
    """Substring match; a word starting with "@" must be a whole word ("in", "id", "konto")."""
    for word in words:
        if word.startswith("@"):
            if re.search(rf"(?<![a-z]){re.escape(word[1:])}(?![a-z])", header):
                return True
        elif word in header:
            return True
    return False


def _kind(cell: str) -> str:
    cell = cell.strip()
    if not cell:
        return "empty"
    if any(parse_date_as(cell, f) for f in DATE_ORDER):
        return "date"
    if money_parts(cell):
        return "money"
    return "text"


def _decode(data: bytes):
    try:
        return data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace"), "cp1252"


def _guess_separator(text: str):
    best = None
    for separator in SEPARATORS:
        try:
            rows = csv_rows(text, separator, limit=200)
        except BankFileError:
            continue
        counts = [len(r) for r in rows if any(c.strip() for c in r)]
        if not counts:
            continue
        mode = Counter(counts).most_common(1)[0][0]
        if mode < 2:
            continue
        region = counts[counts.index(mode):]
        share = sum(1 for c in region if c == mode) / len(region)
        score = (round(share, 2), mode)
        if best is None or score > best[0]:
            best = (score, separator, mode)
    return (best[1], best[2]) if best else (";", 1)


def _guess_header_row(rows: List[List[str]], width: int) -> int:
    for i, row in enumerate(rows[:20]):
        if len(row) != width:
            continue
        kinds = [_kind(c) for c in row]
        filled = [k for k in kinds if k != "empty"]
        if len(filled) < max(2, 0.6 * width):
            continue
        if sum(1 for k in filled if k == "text") / len(filled) < 0.8:
            continue
        following = [r for r in rows[i + 1:i + 6] if any(c.strip() for c in r)]
        with_numbers = sum(1 for r in following if any(_kind(c) in ("date", "money") for c in r))
        if following and with_numbers >= max(1, len(following) // 2):
            return i
    return next((i for i, row in enumerate(rows[:20]) if len(row) == width), 0)


def _body(value: str) -> str:
    parts = money_parts(value)
    return parts[1] if parts else ""


def _is_zero(value: str) -> bool:
    return not value.strip() or bool(re.fullmatch(r"[0.,]+", _body(value) or "x"))


def _decimal_mark(values: List[str]):
    """(mark, example of an ambiguous value or None)."""
    votes = Counter()
    ambiguous = None
    for value in values:
        body = _body(value)
        if "." in body and "," in body:
            votes[body[max(body.rfind("."), body.rfind(","))]] += 1
        elif "." in body or "," in body:
            separator = "." if "." in body else ","
            after = len(body) - body.rfind(separator) - 1
            if body.count(separator) > 1:
                votes["," if separator == "." else "."] += 1   # "1.234.567": dots are thousands
            elif after in (1, 2):
                votes[separator] += 1
            elif after == 3 and ambiguous is None:
                ambiguous = value
    if votes:
        return votes.most_common(1)[0][0], None
    return ",", ambiguous


def guess_format(data: bytes) -> dict:
    """{"settings": {...}, "headers": [...], "raw_rows": [[...]], "question": None | {"kind", "example"}}."""
    text, encoding = _decode(data)
    separator, width = _guess_separator(text)
    rows = csv_rows(text, separator, limit=SAMPLE_ROWS)
    header_row = _guess_header_row(rows, width) if rows else 0
    headers = [c.strip() for c in rows[header_row]] if rows else []
    data_rows = [r for r in rows[header_row + 1:] if any(c.strip() for c in r)]
    count = len(headers)
    values = [[(r[j].strip() if j < len(r) else "") for r in data_rows] for j in range(count)]
    filled = [[v for v in column if v] for column in values]
    names = [_norm(h) for h in headers]
    used = set()

    # 10. Own account: one repeated IBAN / account number
    def own_account_like(j):
        vals = {normalise_account(v) for v in filled[j]}
        if len(vals) != 1:
            return False
        only = next(iter(vals))
        return bool(IBAN_LIKE.match(only)) or bool(re.fullmatch(r"(\d{8}/)?\d{6,12}", only))

    own = [j for j in range(count) if filled[j] and own_account_like(j)]
    own_account = next((j for j in own if _has(names[j], OWN_ACCOUNT_WORDS)), own[0] if own else None)
    if own_account is not None:
        used.add(own_account)

    # 7. Sign column
    sign_column, sign_out = None, []
    for j in range(count):
        if j in used or not filled[j]:
            continue
        upper = {v.upper() for v in filled[j]}
        pair = next((p for p in SIGN_PAIRS if upper <= set(p)), None)
        if pair:
            sign_column, sign_out = j, [pair[0]]
            used.add(j)
            break

    # 11. Currency
    currency = next((j for j in range(count) if j not in used and filled[j]
                     and all(re.fullmatch(r"[A-Za-z]{3}", v) for v in filled[j])), None)
    if currency is not None:
        used.add(currency)

    # 4. Date columns
    date_formats = {j: [f for f in DATE_ORDER if all(parse_date_as(v, f) for v in filled[j])]
                    for j in range(count) if j not in used and filled[j]}
    date_columns = [j for j, formats in date_formats.items() if formats]
    value_columns = [j for j in date_columns if _has(names[j], VALUE_DATE_WORDS)]
    booking_candidates = [j for j in date_columns if j not in value_columns]
    booking_date = booking_candidates[0] if booking_candidates else (date_columns[0] if date_columns else None)
    date_format = date_formats[booking_date][0] if booking_date is not None else "dd.mm.yyyy"
    value_date = next((j for j in value_columns + date_columns
                       if j != booking_date and date_format in date_formats[j]), None)
    used.update(j for j in (booking_date, value_date) if j is not None)
    used.update(date_columns)   # other date columns are not text either

    # 5. Money columns (a running balance is never the amount)
    def money_like(j):
        if j in used or not filled[j] or not all(money_parts(v) for v in filled[j]):
            return False
        bodies = [_body(v) for v in filled[j]]
        if all(b.isdigit() and len(b) >= 6 for b in bodies):
            return False   # account numbers, references
        # Amounts carry a decimal or thousands separator or a sign; plain counts ("1", "2") do not
        looks_like_money = sum(1 for v, b in zip(filled[j], bodies) if re.search(r"[.,]\d+$", b)
                               or money_parts(v)[0] == "-")
        hinted = _has(names[j], AMOUNT_WORDS + IN_WORDS + OUT_WORDS)
        return hinted or looks_like_money >= len(bodies) / 2

    money = [j for j in range(count) if money_like(j)]
    balances = [j for j in money if _has(names[j], BALANCE_WORDS)]
    used.update(balances)
    money = [j for j in money if j not in balances]

    amount_mode, amount, money_in, money_out = "signed", None, None, None
    ins = [j for j in money if _has(names[j], IN_WORDS)]
    outs = [j for j in money if _has(names[j], OUT_WORDS) and j not in ins]

    def exclusive(a, b):
        return all(_is_zero(values[a][r]) != _is_zero(values[b][r]) for r in range(len(data_rows)))

    if ins and outs:
        amount_mode, money_in, money_out = "in_out", ins[0], outs[0]
    elif len(money) >= 2 and not any(_has(names[j], AMOUNT_WORDS) for j in money):
        pair = next(((a, b) for i, a in enumerate(money) for b in money[i + 1:] if exclusive(a, b)), None)
        if pair:
            a, b = pair
            negative = [j for j in pair if filled[j] and all(money_parts(v)[0] == "-" for v in filled[j]
                                                             if not _is_zero(v))]
            if a in ins or b in outs:
                money_in, money_out = a, b
            elif negative and negative[0] == a:
                money_in, money_out = b, a
            elif negative:
                money_in, money_out = a, b
            else:
                money_out, money_in = a, b   # "Soll;Haben" / "Debit;Credit": money out comes first
            amount_mode = "in_out"
    if amount_mode == "signed":
        # "Betrag" beats "Lastschrift Ursprungsbetrag": a header that starts with the word, then the shortest
        hinted = sorted((j for j in money if _has(names[j], AMOUNT_WORDS)),
                        key=lambda j: (not any(names[j].startswith(w) for w in AMOUNT_WORDS), len(names[j]), j))
        amount = hinted[0] if hinted else (money[0] if money else None)
        if amount is not None and sign_column is not None and not any(
                money_parts(v)[0] == "-" for v in filled[amount]):
            amount_mode = "sign_column"
    money_used = [j for j in (amount, money_in, money_out) if j is not None]
    used.update(money_used)
    used.update(money)

    decimal_mark, ambiguous = _decimal_mark([v for j in money_used for v in filled[j]])

    # 8. Name and purpose; 9. Bank reference
    def skip_text(j):
        vals = filled[j]
        if not vals:
            return True
        ibans = sum(1 for v in vals if IBAN_LIKE.match(normalise_account(v)) or BIC_LIKE.match(v.strip().upper()))
        return ibans >= 0.8 * len(vals)

    text_columns = [j for j in range(count) if j not in used and not skip_text(j)]

    def reference_like(j):
        vals = values[j]
        if len(vals) < 3 or any(not v for v in vals) or len(set(vals)) != len(vals):
            return False
        token = all(" " not in v and len(v) <= 40 for v in vals)
        digits = sum(1 for v in vals if any(ch.isdigit() for ch in v)) >= len(vals) / 2
        return token and digits

    bank_reference = next((j for j in text_columns if _has(names[j], REFERENCE_WORDS)), None)
    if bank_reference is None:
        bank_reference = next((j for j in text_columns if reference_like(j)
                               and not _has(names[j], NAME_WORDS + PURPOSE_WORDS)), None)
    if bank_reference is not None:
        text_columns.remove(bank_reference)

    name = next((j for j in text_columns if _has(names[j], NAME_WORDS)), None)
    purpose = [j for j in text_columns if j != name and _has(names[j], PURPOSE_WORDS)]
    if not purpose:
        rest = [j for j in text_columns if j != name]
        if rest:
            purpose = [max(rest, key=lambda j: sum(len(v) for v in filled[j]) / max(1, len(filled[j])))]
    if name is None:
        name = next((j for j in text_columns if j not in purpose), None)

    settings = {
        "encoding": encoding,
        "separator": separator,
        "header_row": header_row,
        "date_format": date_format,
        "decimal_mark": decimal_mark,
        "amount_mode": amount_mode,
        "sign_out_values": sign_out if amount_mode == "sign_column" else [],
        "columns": {
            "booking_date": booking_date,
            "value_date": value_date,
            "amount": amount,
            "money_in": money_in,
            "money_out": money_out,
            "sign": sign_column if amount_mode == "sign_column" else None,
            "name": name,
            "purpose": purpose,
            "bank_reference": bank_reference,
            "own_account": own_account,
            "currency": currency,
        },
    }
    question: Optional[dict] = {"kind": "decimal_mark", "example": ambiguous} if ambiguous else None
    return {"settings": settings, "headers": headers, "raw_rows": rows[:RAW_ROWS], "question": question}
