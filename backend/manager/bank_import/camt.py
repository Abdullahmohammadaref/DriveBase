"""
CAMT bank statements (ISO 20022 camt.053 "BkToCstmrStmt" and camt.052 "BkToCstmrAcctRpt"), as XML or inside a ZIP.

Elements are matched by local name, so every namespace version (001.02 ... 001.13) works.
One BankRow per <Ntry> (one booking as the bank shows it); only booked entries (status BOOK, or no status).

Safety: a parser that never resolves entities or loads anything from the network, documents with a DOCTYPE are
refused, and a ZIP may hold at most MAX_ZIP_FILES files and MAX_ZIP_BYTES unpacked in total.
"""

import io
import re
import zipfile
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Iterable, List, Optional

from lxml import etree

from .csv_formats import normalise_account
from .rows import BankFile, BankFileError, BankRow

CAMT = "camt"

MAX_ZIP_FILES = 200
MAX_ZIP_BYTES = 50 * 1024 * 1024

# Containers of the statements/reports in camt.053 / camt.052
DOCUMENT_ROOTS = {"BkToCstmrStmt": "Stmt", "BkToCstmrAcctRpt": "Rpt"}
BOOKED = {"", "BOOK"}
# Placeholders some banks write instead of a reference
NO_REFERENCE = {"NONREF", "NOTPROVIDED", "NONE", "N/A", "NA"}

ZIP_MAGIC = b"PK\x03\x04"


def _parser():
    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, remove_comments=True,
                           load_dtd=False, dtd_validation=False)


def _local(el) -> str:
    tag = el.tag
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def _child(el, *path):
    """The first element down a path of local names, or None."""
    for name in path:
        if el is None:
            return None
        el = next((c for c in el if _local(c) == name), None)
    return el


def _children(el, name) -> List:
    return [c for c in el if _local(c) == name] if el is not None else []


def _text(el, *path) -> str:
    found = _child(el, *path) if path else el
    if found is None or found.text is None:
        return ""
    return " ".join(found.text.split())


def _first_text(el, name) -> str:
    """Text of the first descendant with this local name (any depth)."""
    if el is None:
        return ""
    for d in el.iter():
        if _local(d) == name and d.text and d.text.strip():
            return " ".join(d.text.split())
    return ""


def _date(el) -> Optional[date]:
    """<Dt>2026-03-05</Dt> or <DtTm>2026-03-05T10:00:00</DtTm> inside el."""
    raw = _text(el, "Dt") or _text(el, "DtTm")[:10]
    try:
        return date.fromisoformat(raw[:10]) if raw else None
    except ValueError:
        return None


def _account(acct) -> str:
    """IBAN, or the other account id, of an <Acct>/<DbtrAcct>/<CdtrAcct> element."""
    if acct is None:
        return ""
    return normalise_account(_text(acct, "Id", "IBAN") or _text(acct, "Id", "Othr", "Id"))


def _reference(value: str) -> str:
    value = (value or "").strip()
    return "" if value.upper() in NO_REFERENCE else value


def looks_like_camt(data: bytes) -> bool:
    """A ZIP or any XML file. Whether it really is a camt.052/053 statement is checked when it is read, so an
    XML that is something else gets a clear message instead of being read as a CSV file."""
    if data[:4] == ZIP_MAGIC:
        return True
    head = data[:64].lstrip(b"\xef\xbb\xbf").lstrip()
    return head.startswith(b"<") or head.startswith(b"\xff\xfe<") or head.startswith(b"\xfe\xff\x00<")


def xml_documents(data: bytes, filename: str = "") -> List[bytes]:
    """The XML files in `data`: the file itself, or each .xml inside a ZIP (zip-bomb guarded)."""
    if data[:4] != ZIP_MAGIC:
        return [data]
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise BankFileError("unreadable_file", "The ZIP file cannot be opened.")
    members = [i for i in archive.infolist() if not i.is_dir()]
    if len(members) > MAX_ZIP_FILES:
        raise BankFileError("zip_too_big", f"The ZIP file holds more than {MAX_ZIP_FILES} files.")
    documents = []
    total = 0
    for info in members:
        name = info.filename.replace("\\", "/")
        if not name.lower().endswith(".xml") or name.startswith("__MACOSX/") or "/." in f"/{name}":
            continue
        if info.flag_bits & 0x1:
            raise BankFileError("unreadable_file", "The ZIP file is password protected.")
        remaining = MAX_ZIP_BYTES - total
        try:
            with archive.open(info) as member:
                content = member.read(remaining + 1)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError):
            raise BankFileError("unreadable_file", f"'{name}' in the ZIP file cannot be read.")
        total += len(content)
        if total > MAX_ZIP_BYTES:
            raise BankFileError("zip_too_big",
                                f"The ZIP file holds more than {MAX_ZIP_BYTES // (1024 * 1024)} MB of data.")
        documents.append(content)
    if not documents:
        raise BankFileError("unknown_format", "The ZIP file holds no CAMT (XML) bank statement.")
    return documents


def _parse_document(content: bytes):
    if re.search(rb"<!DOCTYPE|<!ENTITY", content[:65536], re.IGNORECASE):
        raise BankFileError("unsafe_xml", "XML files with a DOCTYPE or ENTITY declaration are not accepted.")
    try:
        root = etree.fromstring(content, _parser())
    except etree.XMLSyntaxError as e:
        raise BankFileError("unreadable_file", f"The XML file cannot be read: {e}")
    tree = root.getroottree()
    if tree.docinfo.doctype or tree.docinfo.internalDTD is not None:
        raise BankFileError("unsafe_xml", "XML files with a DOCTYPE or ENTITY declaration are not accepted.")
    return root


def _statements(root) -> Iterable:
    """Each <Stmt> (camt.053) or <Rpt> (camt.052) of a document."""
    found = False
    container = root if _local(root) in DOCUMENT_ROOTS else next(
        (c for c in root if _local(c) in DOCUMENT_ROOTS), None)
    if container is not None:
        for statement in _children(container, DOCUMENT_ROOTS[_local(container)]):
            found = True
            yield statement
    if not found:
        raise BankFileError("unknown_format", "The XML file is not a CAMT bank statement (camt.052 or camt.053).")


def _party_name(parties, role: str) -> str:
    """Name of Dbtr/Cdtr (001.02: Dbtr/Nm; 001.08+: Dbtr/Pty/Nm), else of UltmtDbtr/UltmtCdtr."""
    for name in (role, f"Ultmt{role}"):
        party = _child(parties, name)
        if party is None:
            continue
        found = _text(party, "Nm") or _text(party, "Pty", "Nm")
        if found:
            return found
    return ""


def _entry_row(entry, statement_account: str, statement_currency: str, line: int, problems: List[str]):
    status = _text(entry, "Sts", "Cd") or _text(entry, "Sts", "Prtry") or _text(entry, "Sts")
    if status.upper() not in BOOKED:
        return None

    amount_el = _child(entry, "Amt")
    try:
        amount = Decimal((amount_el.text or "").strip()).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (AttributeError, InvalidOperation):
        problems.append(f"Entry {line}: Failed to parse amount '{_text(entry, 'Amt')}'")
        return None
    indicator = _text(entry, "CdtDbtInd").upper()
    if indicator == "DBIT":
        amount = -amount
    elif indicator != "CRDT":
        problems.append(f"Entry {line}: Missing credit/debit mark")
        return None

    booking_date = _date(_child(entry, "BookgDt"))
    value_date = _date(_child(entry, "ValDt"))
    if booking_date is None:
        booking_date = value_date
    if booking_date is None:
        problems.append(f"Entry {line}: Invalid date")
        return None

    details = [tx for d in _children(entry, "NtryDtls") for tx in _children(d, "TxDtls")]
    reference = _reference(_text(entry, "AcctSvcrRef"))
    if not reference:
        reference = next((r for r in (_reference(_text(tx, "Refs", "AcctSvcrRef")) for tx in details) if r), "")
    if not reference:
        reference = _reference(_text(entry, "NtryRef"))

    # The other side: the debtor of money coming in, the creditor of money going out
    role = "Dbtr" if amount > 0 else "Cdtr"
    name = ""
    iban = ""
    lines: List[str] = []
    for tx in details:
        parties = _child(tx, "RltdPties")
        if not name:
            name = _party_name(parties, role)
        if not iban:
            iban = _account(_child(parties, f"{role}Acct"))
        remittance = _child(tx, "RmtInf")
        lines.extend(t for t in (_text(u) for u in _children(remittance, "Ustrd")) if t)
    if not lines:
        lines.extend(t for t in (_first_text(_child(tx, "RmtInf"), "Ref") for tx in details) if t)
    if not lines:
        extra = _text(entry, "AddtlNtryInf")
        if extra:
            lines.append(extra)
    purpose = " ".join(lines)

    currency = ((amount_el.get("Ccy") if amount_el is not None else "") or statement_currency or "EUR").upper()
    return BankRow(
        booking_date=booking_date,
        value_date=value_date,
        amount=amount,
        currency=currency,
        name=name,
        iban=iban,
        purpose=purpose,
        purpose_first_line=lines[0] if lines else "",
        bank_reference=reference,
        own_account=statement_account,
        description=purpose,
        line=line,
    )


def read_camt(data: bytes, filename: str = "") -> BankFile:
    bank_file = BankFile(format_key=CAMT)
    line = 0
    for content in xml_documents(data, filename):
        root = _parse_document(content)
        for statement in _statements(root):
            acct = _child(statement, "Acct")
            account = _account(acct)
            if account:
                bank_file.own_accounts.add(account)
            currency = _text(acct, "Ccy")
            for entry in _children(statement, "Ntry"):
                line += 1
                row = _entry_row(entry, account, currency, line, bank_file.problems)
                if row is not None:
                    bank_file.rows.append(row)
    return bank_file
