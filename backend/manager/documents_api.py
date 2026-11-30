"""
Dealer documents API (27 Nov 2026). Thin handlers; the work is in manager/documents/.

Documents, fields and buttons are addressed by their per-business internal_id, template files by
their version number, never by database ids. Every query is scoped to request.user.business, so
another business's documents simply do not exist ("not found").

Who may do what:
- any user of the business: list the documents for a car and make the PDFs;
- managers and superusers: see the setup (documents, fields, buttons), preview, download templates;
- changing the setup (upload, activate, edit, delete): only superusers in phases 1-2. Set
  SETUP_BY_MANAGERS = True in phase 3 to let managers do it. "Code" documents: superusers only.
  (Phase 3, 27 Nov 2026: switched on; managers set up their own business's documents in the
  business settings page.)
"""
import json
from datetime import datetime
from typing import Dict, List, Literal, Optional

from django.db import IntegrityError, transaction as db_transaction
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from ninja import File, Query, Router, Schema, Field
from ninja.errors import HttpError
from ninja.files import UploadedFile
from ninja.security import django_auth

from .documents import brand_kit_invoice, code_kind, pdf_forms, regions, service
from .documents.service import DocumentError, PreviewOptions
from .documents.values import CASES, SOURCES_BY_KEY, situation_for, sources_payload
from .models import (
    DocumentBrandKit, DocumentButton, DocumentButtonItem, DocumentField, DocumentTemplate, Vehicle,
)
from .permissions import is_manager
from .transaction_api import log_activity

router = Router(auth=django_auth, tags=["Documents"])

SETUP_BY_MANAGERS = True

Side = Literal['buy', 'sale']
Party = Literal['individual', 'company']
Region = Literal['germany', 'eu', 'outside_eu']
TaxCase = Literal['normal', 'margin', 'none']


# =============================================================================
# Schemas
# =============================================================================

class TemplateIn(Schema):
    name: str = Field(..., min_length=1, max_length=200)
    side: Side = 'sale'
    kind: Literal['pdf_form', 'code', 'docx', 'brand_kit_invoice'] = 'pdf_form'
    code_key: Optional[str] = None
    # Phase 4: the built-in document this one replaces (administrator only; ignored for others)
    replaces_id: Optional[int] = None
    party_type: Optional[Party] = None
    region: Optional[Region] = None
    tax_case: Optional[TaxCase] = None
    copies: int = Field(1, ge=1, le=20)
    copy_labels: str = Field('', max_length=2000)
    sort_order: int = 0
    is_invoice: bool = False
    keep_saved_copy: bool = False
    status: Optional[Literal['draft', 'inactive']] = None


class BrandKitIn(Schema):
    accent_color: str = '#1E293B'
    footer_text: str = Field('', max_length=2000)
    use_physical_stationery: bool = False


class BrandKitOut(Schema):
    accent_color: str
    footer_text: str
    use_physical_stationery: bool
    has_letterhead: bool
    letterhead_file_name: str
    letterhead_mime: str
    updated_at: Optional[datetime] = None


class FileOut(Schema):
    version: int
    file_name: str
    size: int
    uploaded_at: datetime
    is_current: bool


class TemplateOut(Schema):
    id: int
    name: str
    side: str
    kind: str
    code_key: Optional[str] = None
    party_type: Optional[str] = None
    region: Optional[str] = None
    tax_case: Optional[str] = None
    copies: int
    copy_labels: str
    sort_order: int
    is_invoice: bool
    keep_saved_copy: bool
    status: str
    boxes: List[str] = []
    unlinked: List[str] = []
    problems: List[str] = []
    files: List[FileOut] = []
    saved_copies: int = 0
    replaces_id: Optional[int] = None
    replaces_name: Optional[str] = None
    legal_attestation_accepted_at: Optional[datetime] = None
    placed_boxes: List[dict] = []


class PlacedBoxIn(Schema):
    name: str = Field(..., min_length=1, max_length=200)
    type: Literal['text', 'checkbox'] = 'text'
    page: int = Field(0, ge=0)
    rect: List[float] = Field(..., min_length=4, max_length=4)
    font_size: float = Field(0, ge=0, le=72)
    multiline: bool = False
    align: int = Field(0, ge=0, le=2)


class PlacedBoxesIn(Schema):
    boxes: List[PlacedBoxIn] = []


class CountryRegionIn(Schema):
    name: str = Field(..., min_length=1, max_length=100)
    region: Optional[Region] = None


class FieldIn(Schema):
    name: str = Field(..., min_length=1, max_length=200)
    source: str
    format: str = ''
    case_texts: Dict[str, str] = {}
    fixed_text: str = Field('', max_length=5000)


class FieldOut(Schema):
    id: int
    name: str
    source: str
    format: str
    case_texts: Dict[str, str]
    fixed_text: str


class ButtonIn(Schema):
    name: str = Field(..., min_length=1, max_length=200)
    side: Side = 'sale'
    sort_order: int = 0
    document_ids: List[int] = []


class ButtonDocOut(Schema):
    id: int
    name: str


class ButtonOut(Schema):
    id: int
    name: str
    side: str
    sort_order: int
    documents: List[ButtonDocOut]


class RollbackIn(Schema):
    version: int


# =============================================================================
# Helpers
# =============================================================================

def _error(exc: DocumentError):
    return JsonResponse({"detail": exc.code, "problems": exc.problems, **exc.extra}, status=exc.status)


def _business(request):
    return request.user.business


def _require_setup_read(request):
    if not is_manager(request.user):
        raise HttpError(403, "Only managers can see the document setup.")


def _require_setup_write(request):
    if not (request.user.is_superuser or (SETUP_BY_MANAGERS and is_manager(request.user))):
        raise HttpError(403, "Only the administrator can change documents for now.")


def _vehicle(request, internal_id):
    return get_object_or_404(
        Vehicle.objects.select_related(
            'business', 'buyer', 'buyer__address_city', 'buyer__address_country',
            'seller', 'seller__address_city', 'seller__address_country', 'buy_tax', 'sale_tax',
            'make', 'model', 'body_type', 'color', 'fuel_type', 'damage_type',
            'buy_payment_method', 'sale_payment_method',
        ),
        business=_business(request), internal_id=internal_id,
    )


def _template(request, internal_id):
    return get_object_or_404(DocumentTemplate, business=_business(request), internal_id=internal_id)


def _writable_template(request, internal_id):
    """A document the user may change: of their own business; "code" documents only for superusers."""
    template = _template(request, internal_id)
    if template.kind == 'code' and not request.user.is_superuser:
        raise HttpError(403, "Only the administrator can set up code documents.")
    return template


def _template_out(template):
    fields = service.fields_map(template.business)
    return {
        "id": template.internal_id,
        "name": template.name,
        "side": template.side,
        "kind": template.kind,
        "code_key": template.code_key,
        "party_type": template.party_type,
        "region": template.region,
        "tax_case": template.tax_case,
        "copies": template.copies,
        "copy_labels": template.copy_labels,
        "sort_order": template.sort_order,
        "is_invoice": template.is_invoice,
        "keep_saved_copy": template.keep_saved_copy,
        "status": template.status,
        "boxes": sorted({b['name'] for b in service.current_boxes(template)}),
        "unlinked": service.unlinked_boxes(template, fields),
        "problems": service.activation_problems(template),
        "files": [
            {"version": f.version, "file_name": f.file_name, "size": f.size,
             "uploaded_at": f.uploaded_at, "is_current": f.is_current}
            for f in template.files.order_by('-version')
        ],
        "saved_copies": template.saved_copies.count(),
        "replaces_id": template.replaces.internal_id if template.replaces_id else None,
        "replaces_name": template.replaces.name if template.replaces_id else None,
        "legal_attestation_accepted_at": template.legal_attestation_accepted_at,
        "placed_boxes": list(template.current_file.placed_boxes or [])
        if template.kind == 'pdf_form' and template.current_file else [],
    }


def _field_out(field):
    return {"id": field.internal_id, "name": field.name, "source": field.source, "format": field.format,
            "case_texts": field.case_texts or {}, "fixed_text": field.fixed_text}


def _button_out(button):
    return {
        "id": button.internal_id, "name": button.name, "side": button.side, "sort_order": button.sort_order,
        "documents": [{"id": item.template.internal_id, "name": item.template.name}
                      for item in button.items.select_related('template').order_by('sort_order', 'id')],
    }


def _pdf(content, filename, inline=True):
    response = HttpResponse(content, content_type='application/pdf')
    response['Content-Disposition'] = f'{"inline" if inline else "attachment"}; filename="{filename}"'
    return response


def _log(request, action, name, en, de):
    log_activity(request, action, 'business_settings', entity_name=name[:200], details={"en": en, "de": de})


def _check_template_payload(request, payload, template=None):
    if payload.kind == 'code' or (template and template.kind == 'code'):
        if not request.user.is_superuser:
            raise HttpError(403, "Only the administrator can set up code documents.")
        if payload.kind == 'code' and payload.code_key not in code_kind.REGISTRY:
            raise HttpError(400, "unknown_code")
    if template and template.kind != payload.kind:
        raise HttpError(400, "kind_cannot_change")
    if (payload.is_invoice or payload.kind == 'brand_kit_invoice') and payload.side != 'sale':
        raise HttpError(400, "invoice_not_sale")


def _parse_prompts(raw):
    if not raw:
        return None
    if len(raw) > 32768:
        raise HttpError(400, "bad_prompts")
    try:
        data = json.loads(raw)
    except ValueError:
        raise HttpError(400, "bad_prompts")
    if not isinstance(data, dict):
        raise HttpError(400, "bad_prompts")
    return {str(k): v for k, v in data.items() if isinstance(v, (str, bool, int, float)) or v is None}


def _brand_kit_out(kit):
    return {
        "accent_color": kit.accent_color or brand_kit_invoice.DEFAULT_ACCENT,
        "footer_text": kit.footer_text or "",
        "use_physical_stationery": bool(kit.use_physical_stationery),
        "has_letterhead": bool(kit.letterhead_file),
        "letterhead_file_name": kit.letterhead_file_name or "",
        "letterhead_mime": kit.letterhead_mime or "",
        "updated_at": kit.updated_at if kit.pk else None,
    }


def _replaces_target(request, payload, template):
    """The built-in document to replace, for administrators; managers keep whatever is set."""
    if not request.user.is_superuser:
        return template.replaces if template else None
    if payload.replaces_id is None:
        return None
    target = DocumentTemplate.objects.filter(
        business=_business(request), internal_id=payload.replaces_id, kind='code').first()
    if target is None:
        raise HttpError(400, "no_replacement_target")
    return target


def _apply_template(template, payload, user):
    template.name = payload.name.strip()
    template.side = payload.side
    template.kind = payload.kind
    template.code_key = payload.code_key if payload.kind == 'code' else None
    template.party_type = payload.party_type
    template.region = payload.region
    template.tax_case = payload.tax_case
    template.copies = payload.copies
    template.copy_labels = payload.copy_labels
    template.sort_order = payload.sort_order
    template.is_invoice = payload.is_invoice
    template.keep_saved_copy = payload.keep_saved_copy
    if payload.status:
        template.status = payload.status
    template.updated_by = user


def _save_template(template):
    try:
        with db_transaction.atomic():
            template.save()
    except IntegrityError:
        raise HttpError(400, "invoice_already_set")


def _preview_options(party, region, tax):
    return PreviewOptions(party=party or 'individual', region=region or 'germany', tax=tax or 'normal')


# =============================================================================
# Documents for a car (any user of the business)
# =============================================================================

@router.get("/vehicles/{internal_id}/documents")
def vehicle_documents(request, internal_id: int, side: Side = Query(...), region: Optional[Region] = Query(None)):
    """Buttons and documents that match the car, with what is missing, the region question and saved copies."""
    vehicle = _vehicle(request, internal_id)
    try:
        return service.documents_for_vehicle(vehicle, side, region)
    except DocumentError as exc:
        return _error(exc)


@router.get("/vehicles/{internal_id}/documents/zip")
def vehicle_documents_zip(request, internal_id: int, ids: str = Query(...), region: Optional[Region] = Query(None),
                          prompts: Optional[str] = Query(None)):
    """Fresh PDFs of the chosen documents (ids = document ids, comma separated) in one ZIP."""
    vehicle = _vehicle(request, internal_id)
    prompt_values = _parse_prompts(prompts)
    try:
        template_ids = [int(part) for part in ids.split(",") if part.strip()]
    except ValueError:
        raise HttpError(400, "bad_ids")
    try:
        content = service.documents_zip(request, vehicle, template_ids, region, prompt_values=prompt_values)
    except DocumentError as exc:
        return _error(exc)
    response = HttpResponse(content, content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="{service.vehicle_zip_name(vehicle)}"'
    return response


@router.get("/vehicles/{internal_id}/documents/{template_id}/pdf")
def vehicle_document_pdf(request, internal_id: int, template_id: int, region: Optional[Region] = Query(None),
                         version: Optional[Literal['saved', 'new']] = Query(None),
                         prompts: Optional[str] = Query(None)):
    """One document for the car. Without version: the saved original if nothing changed, else 409."""
    vehicle = _vehicle(request, internal_id)
    template = get_object_or_404(DocumentTemplate, business=vehicle.business, internal_id=template_id, status='active')
    prompt_values = _parse_prompts(prompts)
    try:
        situation = situation_for(vehicle, template.side, service.normalize_region(region))
        pdf = service.get_pdf(request, vehicle, template, situation, version, prompt_values=prompt_values)
    except DocumentError as exc:
        return _error(exc)
    return _pdf(pdf, f"{service.safe_file_name(template.name)}_{vehicle.internal_id}.pdf")


# =============================================================================
# Templates (setup)
# =============================================================================

@router.get("/document-templates", response=List[TemplateOut])
def list_templates(request, side: Optional[Side] = None):
    _require_setup_read(request)
    qs = service.templates_for(_business(request), side, active_only=False)
    return [_template_out(t) for t in qs]


@router.post("/document-templates", response={201: TemplateOut})
def create_template(request, payload: TemplateIn):
    _require_setup_write(request)
    _check_template_payload(request, payload)
    template = DocumentTemplate(business=_business(request), created_by=request.user, status='draft')
    _apply_template(template, payload, request.user)
    template.replaces = _replaces_target(request, payload, None)
    template.status = 'draft'
    _save_template(template)
    _log(request, 'create', template.name, f"Document '{template.name}' created",
         f"Dokument '{template.name}' angelegt")
    return 201, _template_out(template)


@router.get("/document-templates/{template_id}", response=TemplateOut)
def get_template(request, template_id: int):
    _require_setup_read(request)
    return _template_out(_template(request, template_id))


@router.put("/document-templates/{template_id}", response=TemplateOut)
def update_template(request, template_id: int, payload: TemplateIn):
    _require_setup_write(request)
    template = _template(request, template_id)
    _check_template_payload(request, payload, template)
    _apply_template(template, payload, request.user)
    template.replaces = _replaces_target(request, payload, template)
    _save_template(template)
    _log(request, 'update', template.name, f"Document '{template.name}' changed",
         f"Dokument '{template.name}' geändert")
    return _template_out(template)


@router.delete("/document-templates/{template_id}")
def delete_template(request, template_id: int):
    """Deletes a document. One with saved copies cannot be deleted: set it to inactive instead."""
    _require_setup_write(request)
    template = _writable_template(request, template_id)
    if template.saved_copies.exists():
        raise HttpError(400, "has_saved_copies")
    name = template.name
    template.delete()
    _log(request, 'delete', name, f"Document '{name}' deleted", f"Dokument '{name}' gelöscht")
    return {"success": True}


@router.post("/document-templates/{template_id}/file", response=TemplateOut)
def upload_template_file(request, template_id: int, file: UploadedFile = File(...)):
    """Uploads a PDF form as the new current file. The document goes back to draft until activated."""
    _require_setup_write(request)
    template = _writable_template(request, template_id)
    data = file.read(pdf_forms.MAX_BYTES + 1)
    try:
        version = service.add_file(template, data, file.name, request.user)
    except DocumentError as exc:
        return _error(exc)
    if template.status == 'active':
        template.status = 'draft'
        template.save(update_fields=['status', 'updated_at'])
    _log(request, 'update', template.name, f"New file for document '{template.name}' (version {version.version})",
         f"Neue Datei für Dokument '{template.name}' (Version {version.version})")
    return _template_out(template)


@router.get("/document-templates/{template_id}/file")
def download_template_file(request, template_id: int, version: Optional[int] = None):
    """The uploaded template file (managers only; employees cannot download templates)."""
    _require_setup_read(request)
    template = _template(request, template_id)
    files = template.files.all()
    stored = files.filter(version=version).first() if version else files.filter(is_current=True).first()
    if stored is None:
        raise HttpError(404, "not_found")
    return _pdf(bytes(stored.file), stored.file_name or f"{service.safe_file_name(template.name)}.pdf", inline=False)


@router.post("/document-templates/{template_id}/activate", response=TemplateOut)
def activate_template(request, template_id: int):
    _require_setup_write(request)
    template = _writable_template(request, template_id)
    accepted = False
    if 'application/json' in (request.content_type or '').lower() and request.body.strip():
        try:
            body = json.loads(request.body.decode('utf-8'))
        except (UnicodeDecodeError, ValueError):
            raise HttpError(400, "invalid")
        if not isinstance(body, dict):
            raise HttpError(400, "invalid")
        accepted = bool(body.get('accepted_legal_attestation'))
    try:
        service.activate(
            template, request.user,
            accepted_legal_attestation=accepted,
            require_attestation=True,
        )
    except DocumentError as exc:
        return _error(exc)
    _log(request, 'status_change', template.name, f"Document '{template.name}' activated",
         f"Dokument '{template.name}' aktiviert")
    return _template_out(template)


@router.post("/document-templates/{template_id}/rollback", response=TemplateOut)
def rollback_template(request, template_id: int, payload: RollbackIn):
    """Makes an older upload current again. The document goes back to draft until activated."""
    _require_setup_write(request)
    template = _writable_template(request, template_id)
    try:
        service.rollback(template, payload.version)
    except DocumentError as exc:
        return _error(exc)
    if template.status == 'active':
        template.status = 'draft'
        template.save(update_fields=['status', 'updated_at'])
    _log(request, 'update', template.name, f"Document '{template.name}' back to version {payload.version}",
         f"Dokument '{template.name}' zurück auf Version {payload.version}")
    return _template_out(template)


@router.get("/document-templates/{template_id}/preview")
def preview_template(request, template_id: int, party: Optional[Party] = None, region: Optional[Region] = None,
                     tax: Optional[TaxCase] = None, vehicle: Optional[int] = None,
                     prompts: Optional[str] = Query(None)):
    """Stamped "MUSTER" preview with the sample car, or with one of the business's own cars."""
    _require_setup_read(request)
    template = _template(request, template_id)
    car = _vehicle(request, vehicle) if vehicle else None
    prompt_values = _parse_prompts(prompts)
    try:
        pdf, _ = service.preview(request, template, _preview_options(party, region, tax), car,
                                 prompt_values=prompt_values)
    except DocumentError as exc:
        return _error(exc)
    return _pdf(pdf, f"Muster_{service.safe_file_name(template.name)}.pdf")


@router.get("/document-templates/{template_id}/check")
def check_template(request, template_id: int, party: Optional[Party] = None, region: Optional[Region] = None,
                   tax: Optional[TaxCase] = None):
    """Boxes, unlinked boxes, values too long for their box (sample car), and activation problems."""
    _require_setup_read(request)
    template = _template(request, template_id)
    try:
        return service.check(template, _preview_options(party, region, tax))
    except DocumentError as exc:
        return _error(exc)


# =============================================================================
# Phase 4: boxes placed in the app, switching the first dealer over
# =============================================================================

@router.get("/document-templates/{template_id}/pages")
def template_pages(request, template_id: int):
    """Page sizes of the current PDF in points ([left, bottom, right, top] per page)."""
    _require_setup_read(request)
    template = _template(request, template_id)
    current = template.current_file if template.kind == 'pdf_form' else None
    if current is None:
        raise HttpError(404, "no_file")
    return {"pages": pdf_forms.page_sizes(bytes(current.file))}


@router.put("/document-templates/{template_id}/boxes", response=TemplateOut)
def save_placed_boxes(request, template_id: int, payload: PlacedBoxesIn):
    """Boxes placed in the app on top of the PDF. The document goes back to draft if it was active."""
    _require_setup_write(request)
    template = _writable_template(request, template_id)
    try:
        boxes = service.set_placed_boxes(template, [b.dict() for b in payload.boxes])
    except DocumentError as exc:
        return _error(exc)
    _log(request, 'update', template.name, f"{len(boxes)} boxes placed on document '{template.name}'",
         f"{len(boxes)} Boxen auf Dokument '{template.name}' platziert")
    return _template_out(template)


def _require_superuser(request):
    if not request.user.is_superuser:
        raise HttpError(403, "Only the administrator can switch built-in documents.")


@router.post("/document-templates/{template_id}/switch", response=TemplateOut)
def switch_to_replacement(request, template_id: int):
    """This document takes over from the built-in one it replaces (administrator only)."""
    _require_superuser(request)
    template = _template(request, template_id)
    try:
        service.switch_to_replacement(template, request.user)
    except DocumentError as exc:
        return _error(exc)
    _log(request, 'status_change', template.name, f"Document '{template.name}' replaces the built-in one",
         f"Dokument '{template.name}' ersetzt das eingebaute")
    return _template_out(template)


@router.post("/document-templates/{template_id}/switch-back", response=TemplateOut)
def switch_back(request, template_id: int):
    """The built-in document is used again (administrator only)."""
    _require_superuser(request)
    template = _template(request, template_id)
    try:
        service.switch_back(template, request.user)
    except DocumentError as exc:
        return _error(exc)
    _log(request, 'status_change', template.name, f"Built-in document used again instead of '{template.name}'",
         f"Eingebautes Dokument wieder statt '{template.name}'")
    return _template_out(template)


@router.get("/document-countries")
def list_country_regions(request):
    """The business's countries with where a car goes when sold there (own mark, or a guess)."""
    _require_setup_read(request)
    return regions.countries_with_regions(_business(request))


@router.put("/document-countries")
def set_country_region(request, payload: CountryRegionIn):
    """Mark one of the business's countries as Germany, EU or outside the EU (empty = guess)."""
    _require_setup_write(request)
    if not regions.set_country_region(_business(request), payload.name, payload.region):
        raise HttpError(404, "not_found")
    _log(request, 'update', payload.name, f"Country '{payload.name}': {payload.region or 'automatic'}",
         f"Land '{payload.name}': {payload.region or 'automatisch'}")
    return {"success": True}


# =============================================================================
# Fields
# =============================================================================

def _validate_field(payload):
    source = SOURCES_BY_KEY.get(payload.source)
    if source is None:
        raise HttpError(400, "unknown_source")
    if payload.format and payload.format not in source.formats:
        raise HttpError(400, "bad_format")
    allowed = {'true', 'false'} if source.kind == 'bool' else set(CASES.get(source.key, ()))
    if any(key not in allowed for key in payload.case_texts):
        raise HttpError(400, "bad_case")


def _field_in_active_use(field):
    """True when an active document has a box or Word marker with this field's name."""
    for template in service.templates_for(field.business, active_only=True).filter(kind__in=('pdf_form', 'docx')):
        if any(b['name'] == field.name for b in service.current_boxes(template)):
            return True
    return False


# =============================================================================
# Brand Kit (invoice branding & stationery)
# =============================================================================

@router.get("/document-brand-kit", response=BrandKitOut)
def get_brand_kit(request):
    _require_setup_read(request)
    return _brand_kit_out(brand_kit_invoice.brand_kit_for(_business(request)))


@router.put("/document-brand-kit", response=BrandKitOut)
def update_brand_kit(request, payload: BrandKitIn):
    _require_setup_write(request)
    try:
        color = brand_kit_invoice.validate_accent_color(payload.accent_color)
    except ValueError as exc:
        raise HttpError(400, str(exc)) from exc
    kit, _ = DocumentBrandKit.objects.get_or_create(business=_business(request))
    kit.accent_color = color
    kit.footer_text = payload.footer_text
    kit.use_physical_stationery = payload.use_physical_stationery
    kit.updated_by = request.user
    kit.save()
    _log(request, 'update', "Brand Kit", "Invoice Brand Kit updated", "Rechnungs-Briefpapier aktualisiert")
    return _brand_kit_out(kit)


@router.post("/document-brand-kit/letterhead", response=BrandKitOut)
def upload_brand_kit_letterhead(request, file: UploadedFile = File(...)):
    _require_setup_write(request)
    data = file.read(brand_kit_invoice.LETTERHEAD_MAX_BYTES + 1)
    try:
        clean, mime, digest = brand_kit_invoice.clean_letterhead_upload(data, file.name or '')
    except pdf_forms.PdfFormError as exc:
        return JsonResponse({"detail": "bad_file", "problems": exc.problems}, status=400)
    except ValueError as exc:
        return JsonResponse({"detail": "bad_file", "problems": [str(exc)]}, status=400)
    kit, _ = DocumentBrandKit.objects.get_or_create(business=_business(request))
    kit.letterhead_file = clean
    kit.letterhead_file_name = (file.name or 'letterhead')[:255]
    kit.letterhead_mime = mime
    kit.letterhead_sha256 = digest
    kit.updated_by = request.user
    kit.save()
    _log(request, 'update', "Brand Kit", "Letterhead uploaded", "Briefpapier hochgeladen")
    return _brand_kit_out(kit)


@router.get("/document-brand-kit/letterhead")
def download_brand_kit_letterhead(request):
    _require_setup_read(request)
    kit = brand_kit_invoice.brand_kit_for(_business(request))
    if not kit.letterhead_file:
        raise HttpError(404, "not_found")
    resp = HttpResponse(bytes(kit.letterhead_file), content_type=kit.letterhead_mime or 'application/octet-stream')
    resp['Content-Disposition'] = f'attachment; filename="{service.safe_file_name(kit.letterhead_file_name or "letterhead")}"'
    return resp


@router.delete("/document-brand-kit/letterhead", response=BrandKitOut)
def delete_brand_kit_letterhead(request):
    _require_setup_write(request)
    kit, _ = DocumentBrandKit.objects.get_or_create(business=_business(request))
    kit.letterhead_file = None
    kit.letterhead_file_name = ""
    kit.letterhead_mime = ""
    kit.letterhead_sha256 = ""
    kit.updated_by = request.user
    kit.save()
    _log(request, 'delete', "Brand Kit", "Letterhead removed", "Briefpapier entfernt")
    return _brand_kit_out(kit)


@router.get("/document-fields/sources")
def list_sources(request):
    """The fixed list of app values a field can be linked to."""
    return sources_payload()


@router.get("/document-fields", response=List[FieldOut])
def list_fields(request):
    _require_setup_read(request)
    return [_field_out(f) for f in DocumentField.objects.filter(business=_business(request)).order_by('name')]


@router.post("/document-fields", response={201: FieldOut})
def create_field(request, payload: FieldIn):
    _require_setup_write(request)
    _validate_field(payload)
    field = DocumentField(business=_business(request), name=payload.name, source=payload.source,
                          format=payload.format, case_texts=payload.case_texts, fixed_text=payload.fixed_text)
    try:
        with db_transaction.atomic():
            field.save()
    except IntegrityError:
        raise HttpError(400, "name_taken")
    _log(request, 'create', field.name, f"Field '{field.name}' created", f"Feld '{field.name}' angelegt")
    return 201, _field_out(field)


@router.put("/document-fields/{field_id}", response=FieldOut)
def update_field(request, field_id: int, payload: FieldIn):
    _require_setup_write(request)
    _validate_field(payload)
    field = get_object_or_404(DocumentField, business=_business(request), internal_id=field_id)
    if payload.name.strip() != field.name and _field_in_active_use(field):
        raise HttpError(400, "field_in_use")
    field.name, field.source, field.format = payload.name, payload.source, payload.format
    field.case_texts, field.fixed_text = payload.case_texts, payload.fixed_text
    try:
        with db_transaction.atomic():
            field.save()
    except IntegrityError:
        raise HttpError(400, "name_taken")
    _log(request, 'update', field.name, f"Field '{field.name}' changed", f"Feld '{field.name}' geändert")
    return _field_out(field)


@router.delete("/document-fields/{field_id}")
def delete_field(request, field_id: int):
    _require_setup_write(request)
    field = get_object_or_404(DocumentField, business=_business(request), internal_id=field_id)
    if _field_in_active_use(field):
        raise HttpError(400, "field_in_use")
    name = field.name
    field.delete()
    _log(request, 'delete', name, f"Field '{name}' deleted", f"Feld '{name}' gelöscht")
    return {"success": True}


# =============================================================================
# Buttons
# =============================================================================

def _button_templates(request, payload):
    templates = []
    for internal_id in payload.document_ids:
        template = DocumentTemplate.objects.filter(business=_business(request), internal_id=internal_id).first()
        if template is None:
            raise HttpError(404, "not_found")
        if template.side != payload.side:
            raise HttpError(400, "wrong_side")
        if template not in templates:
            templates.append(template)
    return templates


def _save_button(button, payload, templates):
    with db_transaction.atomic():
        button.name, button.side, button.sort_order = payload.name.strip(), payload.side, payload.sort_order
        button.save()
        button.items.all().delete()
        for order, template in enumerate(templates):
            DocumentButtonItem.objects.create(button=button, template=template, sort_order=order)


@router.get("/document-buttons", response=List[ButtonOut])
def list_buttons(request):
    _require_setup_read(request)
    qs = DocumentButton.objects.filter(business=_business(request)).order_by('side', 'sort_order', 'internal_id')
    return [_button_out(b) for b in qs]


@router.post("/document-buttons", response={201: ButtonOut})
def create_button(request, payload: ButtonIn):
    _require_setup_write(request)
    templates = _button_templates(request, payload)
    button = DocumentButton(business=_business(request))
    _save_button(button, payload, templates)
    _log(request, 'create', button.name, f"Button '{button.name}' created", f"Schaltfläche '{button.name}' angelegt")
    return 201, _button_out(button)


@router.put("/document-buttons/{button_id}", response=ButtonOut)
def update_button(request, button_id: int, payload: ButtonIn):
    _require_setup_write(request)
    button = get_object_or_404(DocumentButton, business=_business(request), internal_id=button_id)
    templates = _button_templates(request, payload)
    _save_button(button, payload, templates)
    _log(request, 'update', button.name, f"Button '{button.name}' changed", f"Schaltfläche '{button.name}' geändert")
    return _button_out(button)


@router.delete("/document-buttons/{button_id}")
def delete_button(request, button_id: int):
    _require_setup_write(request)
    button = get_object_or_404(DocumentButton, business=_business(request), internal_id=button_id)
    name = button.name
    button.delete()
    _log(request, 'delete', name, f"Button '{name}' deleted", f"Schaltfläche '{name}' gelöscht")
    return {"success": True}
