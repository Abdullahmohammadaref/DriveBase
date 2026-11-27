"""
German amount in words for documents (27 Nov 2026).

Written here instead of relying on num2words, which writes "einhunderteinstausend" for 101.000
(correct: "einhunderteintausend"). The amount comes in two parts so each dealer can print it their
way: the euros in words and the cents as two digits.

    amount_in_words(Decimal("101500.00"))  -> ("einhunderteintausendfünfhundert", "00")
    amount_in_words(Decimal("12345.67"))   -> ("zwölftausenddreihundertfünfundvierzig", "67")
"""
from decimal import Decimal, ROUND_HALF_UP

_ONES = [
    "null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun",
    "zehn", "elf", "zwölf", "dreizehn", "vierzehn", "fünfzehn", "sechzehn", "siebzehn", "achtzehn", "neunzehn",
]
_TENS = ["", "", "zwanzig", "dreißig", "vierzig", "fünfzig", "sechzig", "siebzig", "achtzig", "neunzig"]


def _below_hundred(n, final):
    """1-99. 'final' = last word of the number: 1 is "eins" there, "ein" in front of more words."""
    if n == 1:
        return "eins" if final else "ein"
    if n < 20:
        return _ONES[n]
    tens, ones = divmod(n, 10)
    if ones == 0:
        return _TENS[tens]
    unit = "ein" if ones == 1 else _ONES[ones]
    return f"{unit}und{_TENS[tens]}"


def _below_thousand(n, final):
    """1-999 as one word."""
    hundreds, rest = divmod(n, 100)
    text = ""
    if hundreds:
        text = ("ein" if hundreds == 1 else _ONES[hundreds]) + "hundert"
    if rest:
        text += _below_hundred(rest, final)
    return text


def number_in_words(n: int) -> str:
    """Whole number 0 - 999.999.999.999 in German words.

    Below a million it is one word ("einhunderteintausendfünfhundert"); millions and billions are
    separate words, as usually written ("eine Million fünfhunderttausend").
    """
    n = int(n)
    if n < 0:
        raise ValueError("negative amounts have no words")
    if n == 0:
        return "null"
    if n >= 10 ** 12:
        raise ValueError("amount too large")

    billions, rest = divmod(n, 10 ** 9)
    millions, rest = divmod(rest, 10 ** 6)
    thousands, units = divmod(rest, 1000)

    parts = []
    if billions:
        parts.append("eine Milliarde" if billions == 1 else f"{_below_thousand(billions, False)} Milliarden")
    if millions:
        parts.append("eine Million" if millions == 1 else f"{_below_thousand(millions, False)} Millionen")
    word = ""
    if thousands:
        word += _below_thousand(thousands, False) + "tausend"
    if units:
        word += _below_thousand(units, True)
    if word:
        parts.append(word)
    return " ".join(parts)


def amount_in_words(amount):
    """(euros in words, cents as two digits) for a money amount. None -> ("", "")."""
    if amount is None or amount == "":
        return "", ""
    value = Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if value < 0:
        raise ValueError("negative amounts have no words")
    euros = int(value)
    cents = int((value - euros) * 100)
    return number_in_words(euros), f"{cents:02d}"
