"""What every bank file parser produces, whatever the format."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import List, Optional, Set


# Format keys (also stored in the import history from phase 2 on)
STARMONEY_CSV = "starmoney_csv"
UNKNOWN_CSV = "unknown_csv"


@dataclass
class BankRow:
    """One booking as the bank shows it."""

    booking_date: date
    amount: Decimal                       # signed: + money in, - money out; rounded to cents
    value_date: Optional[date] = None
    currency: str = ""                    # 3-letter code; "" = the file does not say (the business's EUR label is used)
    name: str = ""                        # the other side
    iban: str = ""                        # the other side's IBAN or account number, or ""
    purpose: str = ""                     # all purpose lines joined with a space
    purpose_first_line: str = ""
    bank_reference: str = ""              # the bank's own booking reference, or ""
    own_account: str = ""                 # IBAN / account number of the dealer's account, or ""
    # What is saved in Transaction.description and used in the duplicate key (description[:50]).
    # StarMoney CSV: purpose line 1 (as before 28 Nov 2026, so stored keys still match); other formats: purpose.
    description: str = ""
    # StarMoney CSV only: the amount as the parser before 25 Nov 2026 read it ("-50.5", "1.234"), to recognise
    # rows that were keyed that way. None for every other format.
    legacy_amount: Optional[Decimal] = None
    line: int = 0                         # row number in the file, for messages


@dataclass
class BankFile:
    format_key: str
    rows: List[BankRow] = field(default_factory=list)
    own_accounts: Set[str] = field(default_factory=set)
    problems: List[str] = field(default_factory=list)   # row-level messages ("Row 3: Invalid date 'abc'")


class BankFileError(Exception):
    """The file as a whole cannot be read. `code` is stable for the API, `detail` is the message."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail
