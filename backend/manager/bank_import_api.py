"""
Bank files API (plan: .agents/artifacts/bank-file-import/BANK_FILE_IMPORT_PLAN.md, Part E). Mounted at /api/bank-files.

- POST   /bank-files/inspect            what the file is, whose account, what an import would do (saves nothing);
                                        an unknown CSV comes with guessed settings for the teach screen
- POST   /bank-files/import             import it (format from the content; bank account from the file unless the
                                        user chooses one); recorded in the import history
- GET    /bank-files/formats            saved CSV formats
- POST   /bank-files/formats            save a taught CSV format (file + name + settings [+ bank account])
- PATCH  /bank-files/formats/{id}       rename it / change its bank account
- DELETE /bank-files/formats/{id}       delete it (imported rows stay)
- POST   /bank-files/formats/preview    the teach screen's live preview (file + settings)
- GET    /bank-files/accounts           bank account rules, each with its last import (phase 4)
- PUT    /bank-files/accounts/{pm_id}   create/update the rule of a bank account (payment method)
- DELETE /bank-files/accounts/{pm_id}   delete it
- POST   /bank-files/handled            which of these file fingerprints (SHA-256) were handled already
- POST   /bank-files/skip               mark files as handled without importing them
All endpoints: transactions access, scoped to the user's business (another business's ids give 404). The logic lives
in manager/bank_import/.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional

from django.shortcuts import get_object_or_404
from ninja import Field, File, Form, Router, Schema
from ninja.files import UploadedFile
from ninja.security import django_auth
from pydantic import ValidationError

from .bank_import import accounts, service
from .bank_import.rows import BankFileError
from .models import BankAccountRule, BankFileFormat, PaymentMethod
from .permissions import require_transactions_access
from .schemas import ErrorResponse, SuccessResponse

router = Router(auth=django_auth, tags=["Bank files"])

MAX_FILE_BYTES = 50 * 1024 * 1024


class BankFileErrorResponse(Schema):
    """A file that cannot be imported. `code`: unreadable_file, unknown_format, unknown_account, unsafe_xml,
    zip_too_big, file_too_big, save_failed, invalid_settings, no_rows, format_exists."""
    detail: str
    code: str


class CsvColumns(Schema):
    """Column numbers (0 = first column) of each role; None = not in the file."""
    booking_date: Optional[int] = None
    value_date: Optional[int] = None
    amount: Optional[int] = None
    money_in: Optional[int] = None
    money_out: Optional[int] = None
    sign: Optional[int] = None
    name: Optional[int] = None
    purpose: List[int] = []
    bank_reference: Optional[int] = None
    own_account: Optional[int] = None
    currency: Optional[int] = None


class CsvSettings(Schema):
    encoding: Literal["auto", "utf-8", "cp1252"] = "auto"
    separator: Literal[";", ",", "\t", "|"] = ";"
    header_row: int = Field(0, ge=0, le=50)
    date_format: Literal["dd.mm.yyyy", "dd.mm.yy", "yyyy-mm-dd", "dd/mm/yyyy", "mm/dd/yyyy"] = "dd.mm.yyyy"
    decimal_mark: Literal[",", "."] = ","
    amount_mode: Literal["signed", "in_out", "sign_column"] = "signed"
    sign_out_values: List[str] = []
    columns: CsvColumns = CsvColumns()


class GuessQuestion(Schema):
    kind: str
    example: str


class CsvGuess(Schema):
    settings: CsvSettings
    headers: List[str]
    raw_rows: List[List[str]]
    question: Optional[GuessQuestion] = None


class BankFilePreviewRow(Schema):
    booking_date: date
    amount: Decimal
    currency: str
    name: str
    purpose: str
    bank_reference: str


class BankFileInspectResponse(Schema):
    file_name: str
    sha256: str
    format_key: str
    format_id: Optional[int] = None
    format_name: Optional[str] = None
    row_count: int
    first_date: Optional[date] = None
    last_date: Optional[date] = None
    own_accounts: List[str]
    payment_method_id: Optional[int] = None
    payment_method_name: Optional[str] = None
    matched_by: str
    already_imported: bool
    last_imported_at: Optional[datetime] = None
    new_count: int
    known_count: int
    preview: List[BankFilePreviewRow]
    problems: List[str]
    problem_count: int
    guess: Optional[CsvGuess] = None


class BankFileImportResponse(Schema):
    """Same fields as the old ImportTransactionsResponse, plus what was used."""
    success: bool
    message: str
    created_count: int = 0
    updated_count: int = 0
    skipped_count: int = 0
    error_count: int = 0
    format_key: str
    payment_method_id: Optional[int] = None
    payment_method_name: Optional[str] = None


class SettingsPreviewResponse(Schema):
    headers: List[str]
    raw_rows: List[List[str]]
    rows: List[BankFilePreviewRow]
    row_count: int
    problems: List[str]
    problem_count: int
    own_accounts: List[str]


class BankFileFormatOut(Schema):
    id: int
    name: str
    headers: List[str]
    settings: CsvSettings
    payment_method_id: Optional[int] = None
    payment_method_name: Optional[str] = None
    created_at: datetime


class BankFileFormatPatch(Schema):
    name: Optional[str] = None
    # Sent as null: the format no longer has a bank account
    payment_method_id: Optional[int] = None


class LastImport(Schema):
    file_name: str
    format_key: str
    format_name: Optional[str] = None
    source: str
    imported_at: datetime
    created_count: int
    updated_count: int
    skipped_count: int
    error_count: int


class BankAccountRuleOut(Schema):
    payment_method_id: int
    payment_method_name: str
    payment_method_active: bool
    account_ids: List[str]
    name_words: List[str]
    is_active: bool
    last_import: Optional[LastImport] = None


class BankAccountRuleIn(Schema):
    account_ids: List[str] = []
    name_words: List[str] = []
    # Desktop bank files folder: import new files of this account automatically
    is_active: bool = False


class HandledIn(Schema):
    sha256: List[str] = Field(default_factory=list, max_length=accounts.MAX_HASHES)


class HandledOut(Schema):
    handled: List[str]


class SkippedFile(Schema):
    sha256: str
    file_name: str = ""
    payment_method_id: Optional[int] = None


class SkipIn(Schema):
    files: List[SkippedFile] = Field(default_factory=list, max_length=accounts.MAX_HASHES)


class SkipOut(Schema):
    recorded: int


def _read(upload: UploadedFile) -> bytes:
    if upload.size is not None and upload.size > MAX_FILE_BYTES:
        raise BankFileError("file_too_big", f"The file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    try:
        return upload.read()
    except Exception:
        raise BankFileError("unreadable_file", "The file cannot be read.")


def _settings(raw: str) -> dict:
    try:
        return CsvSettings.model_validate_json(raw).model_dump()
    except ValidationError:
        raise BankFileError("invalid_settings", "The format settings are not valid.")


def _payment_method(business, payment_method_id: Optional[int]):
    """The business's active payment method, or None when no id is given. Another business's id: 404."""
    if payment_method_id is None:
        return None
    return get_object_or_404(PaymentMethod, business=business, id=payment_method_id, is_active=True)


def _format_out(saved: BankFileFormat) -> dict:
    return {
        "id": saved.id,
        "name": saved.name,
        "headers": saved.headers or [],
        "settings": saved.settings or {},
        "payment_method_id": saved.payment_method_id,
        "payment_method_name": saved.payment_method.name if saved.payment_method else None,
        "created_at": saved.created_at,
    }


def _error(e: BankFileError):
    return 400, BankFileErrorResponse(detail=e.detail, code=e.code)


@router.post("/inspect", response={200: BankFileInspectResponse, 400: BankFileErrorResponse})
def inspect_bank_file(request, file: UploadedFile = File(...)):
    require_transactions_access(request)
    try:
        result = service.inspect(request.user.business, file.name or "", _read(file))
    except BankFileError as e:
        return _error(e)
    return 200, result.__dict__


@router.post("/import", response={200: BankFileImportResponse, 400: BankFileErrorResponse, 404: ErrorResponse})
def import_bank_file(
    request,
    file: UploadedFile = File(...),
    payment_method_id: Optional[int] = Form(None),
    source: Literal["upload", "folder"] = Form("upload"),
    is_auto_sync: bool = Form(False),
):
    require_transactions_access(request)
    business = request.user.business
    payment_method = _payment_method(business, payment_method_id)
    try:
        outcome = service.import_file(
            business=business,
            user=request.user,
            data=_read(file),
            filename=file.name or "",
            payment_method=payment_method,
            source=source,
            is_auto_sync=is_auto_sync,
        )
    except BankFileError as e:
        return _error(e)
    return 200, BankFileImportResponse(
        success=True,
        message=outcome.message,
        created_count=outcome.created_count,
        updated_count=outcome.updated_count,
        skipped_count=outcome.skipped_count,
        error_count=outcome.error_count,
        format_key=outcome.format_key,
        payment_method_id=outcome.payment_method_id,
        payment_method_name=outcome.payment_method_name,
    )


@router.get("/formats", response=List[BankFileFormatOut])
def list_formats(request):
    require_transactions_access(request)
    formats = BankFileFormat.objects.filter(business=request.user.business).select_related('payment_method')
    return [_format_out(f) for f in formats]


@router.post("/formats/preview", response={200: SettingsPreviewResponse, 400: BankFileErrorResponse})
def preview_format(request, file: UploadedFile = File(...), settings: str = Form(...)):
    require_transactions_access(request)
    try:
        return 200, service.preview_settings(_read(file), _settings(settings))
    except BankFileError as e:
        return _error(e)


@router.post("/formats", response={201: BankFileFormatOut, 400: BankFileErrorResponse, 404: ErrorResponse})
def create_format(
    request,
    file: UploadedFile = File(...),
    name: str = Form(...),
    settings: str = Form(...),
    payment_method_id: Optional[int] = Form(None),
):
    require_transactions_access(request)
    business = request.user.business
    payment_method = _payment_method(business, payment_method_id)
    try:
        saved = service.create_format(business=business, user=request.user, data=_read(file), name=name,
                                      settings=_settings(settings), payment_method=payment_method)
    except BankFileError as e:
        return _error(e)
    return 201, _format_out(saved)


@router.patch("/formats/{format_id}", response={200: BankFileFormatOut, 404: ErrorResponse})
def update_format(request, format_id: int, payload: BankFileFormatPatch):
    require_transactions_access(request)
    business = request.user.business
    saved = get_object_or_404(BankFileFormat, business=business, id=format_id)
    if payload.name is not None and payload.name.strip():
        saved.name = payload.name.strip()[:100]
    if "payment_method_id" in payload.model_fields_set:
        saved.payment_method = _payment_method(business, payload.payment_method_id)
    saved.save()
    return 200, _format_out(saved)


@router.delete("/formats/{format_id}", response={200: SuccessResponse, 404: ErrorResponse})
def delete_format(request, format_id: int):
    """Imported rows are not touched; files of this format are "unknown" again until it is taught again."""
    require_transactions_access(request)
    saved = get_object_or_404(BankFileFormat, business=request.user.business, id=format_id)
    saved.delete()
    return 200, SuccessResponse(success=True)


@router.get("/accounts", response=List[BankAccountRuleOut])
def list_account_rules(request):
    require_transactions_access(request)
    return accounts.list_rules(request.user.business)


@router.put("/accounts/{payment_method_id}",
            response={200: BankAccountRuleOut, 400: BankFileErrorResponse, 404: ErrorResponse})
def save_account_rule(request, payment_method_id: int, payload: BankAccountRuleIn):
    require_transactions_access(request)
    business = request.user.business
    payment_method = _payment_method(business, payment_method_id)
    try:
        accounts.save_rule(business, payment_method, payload.account_ids, payload.name_words, payload.is_active)
    except BankFileError as e:
        return _error(e)
    saved = next(r for r in accounts.list_rules(business) if r["payment_method_id"] == payment_method.id)
    return 200, saved


@router.delete("/accounts/{payment_method_id}", response={200: SuccessResponse, 404: ErrorResponse})
def delete_account_rule(request, payment_method_id: int):
    """The bank account itself and its imported rows stay; only how its files are recognised is forgotten."""
    require_transactions_access(request)
    rule = get_object_or_404(BankAccountRule, business=request.user.business, payment_method_id=payment_method_id)
    rule.delete()
    return 200, SuccessResponse(success=True)


@router.post("/handled", response=HandledOut)
def handled_files(request, payload: HandledIn):
    require_transactions_access(request)
    return {"handled": accounts.handled_hashes(request.user.business, payload.sha256)}


@router.post("/skip", response=SkipOut)
def skip_files(request, payload: SkipIn):
    require_transactions_access(request)
    business = request.user.business

    def payment_method_for(payment_method_id):
        if payment_method_id is None:
            return None
        return PaymentMethod.objects.filter(business=business, id=payment_method_id).first()

    recorded = accounts.record_skipped(business, request.user, [f.model_dump() for f in payload.files],
                                       payment_method_for)
    return {"recorded": recorded}
