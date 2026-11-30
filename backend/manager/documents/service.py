"""
Documents for a car (27 Nov 2026): which ones show, making the PDF, saved copies, ZIP, old addresses.

Everything takes the business from the car or the template, and every lookup is filtered by that
business, so one business never reaches another's documents, fields, buttons or saved copies.
"""
import hashlib
import io
import json
import logging
import re
import zipfile
from dataclasses import dataclass

from django.db import IntegrityError, transaction as db_transaction
from django.utils import timezone

from ..models import (
    DocumentButton, DocumentButtonItem, DocumentField, DocumentTemplate, DocumentTemplateFile, SavedDocument,
)
from . import brand_kit_invoice, code_kind, pdf_forms, word_files
from .conditions import matches
from .regions import suggested_region
from .values import (
    SOURCES_BY_KEY, Situation, build_raw_values, data_fingerprint, field_value, missing_sources,
    other_side, situation_for, template_source_keys,
)

logger = logging.getLogger(__name__)

REGIONS = ('germany', 'eu', 'outside_eu')
_CODE_TO_REGION = {'de': 'germany', 'eu': 'eu', 'outside_eu': 'outside_eu'}
_REGION_SOURCES = {'flag.region_germany', 'flag.region_eu', 'flag.region_outside_eu', 'case.region'}
_UNSET = object()


class DocumentError(Exception):
    """A refusal with a code the screen translates, an HTTP status and optional details."""

    def __init__(self, code, status=400, problems=None, **extra):
        super().__init__(code)
        self.code = code
        self.status = status
        self.problems = problems or [code]
        self.extra = extra


# =============================================================================
# Lookups (always by business)
# =============================================================================

def templates_for(business, side=None, active_only=True):
    qs = DocumentTemplate.objects.filter(business=business)
    if side:
        qs = qs.filter(side=side)
    if active_only:
        qs = qs.filter(status='active')
    return qs.order_by('sort_order', 'internal_id')


def get_template(business, internal_id):
    template = DocumentTemplate.objects.filter(business=business, internal_id=internal_id).first()
    if template is None:
        raise DocumentError('not_found', 404)
    return template


def fields_map(business):
    return {f.name: f for f in DocumentField.objects.filter(business=business)}


def normalize_region(region):
    if region in (None, ''):
        return None
    if region not in REGIONS:
        raise DocumentError('bad_region', 400)
    return region


def current_boxes(template):
    """Boxes of the current file: the PDF's own form boxes plus boxes placed in the app (phase 4),
    or the {{placeholders}} of a Word file."""
    if template.kind not in ('pdf_form', 'docx'):
        return []
    current = template.current_file
    if current is None:
        return []
    return list(current.box_names or []) + list(current.placed_boxes or [])


def linked_fields(template, fields):
    """Box name -> field, for the boxes of the current file that have a field."""
    return {b['name']: fields[b['name']] for b in current_boxes(template) if b['name'] in fields}


def unlinked_boxes(template, fields):
    return sorted({b['name'] for b in current_boxes(template)
                   if b['name'] not in fields or fields[b['name']].source not in SOURCES_BY_KEY})


def source_keys(template, fields):
    """App values a document uses (for "fill in first" and the region question)."""
    if template.kind == 'code':
        doc = code_kind.REGISTRY.get(template.code_key or '')
        return list(doc.blocking) if doc else []
    if template.kind == 'brand_kit_invoice':
        return list(brand_kit_invoice.REQUIRED_SOURCES)
    keys = []
    for box in current_boxes(template):  # in the order the boxes appear in the PDF
        field = fields.get(box['name'])
        if field is None:
            continue
        if field.source == 'fixed.template':
            for sub_key in template_source_keys(field.fixed_text):
                if sub_key not in keys:
                    keys.append(sub_key)
            continue
        if field.source not in keys:
            keys.append(field.source)
    return keys


def prompt_fields_for_template(template, fields):
    """User-defined Prompt-at-Print fields referenced by this template (ordered, deduplicated)."""
    if template.kind not in ('pdf_form', 'docx'):
        return []
    found, seen = [], set()
    for box in current_boxes(template):
        field = fields.get(box['name'])
        if field is None or not field.source.startswith('prompt.') or field.name in seen:
            continue
        seen.add(field.name)
        found.append({'name': field.name, 'source': field.source, 'format': field.format})
    return found


def prompt_fields_for(templates, fields):
    """Prompt-at-Print fields across a list of templates (deduplicated by name)."""
    found, seen = [], set()
    for template in templates:
        for item in prompt_fields_for_template(template, fields):
            if item['name'] not in seen:
                seen.add(item['name'])
                found.append(item)
    return found


def needs_region(template, fields):
    if template.region:
        return True
    if template.kind == 'code':
        doc = code_kind.REGISTRY.get(template.code_key or '')
        return bool(doc and doc.needs_region)
    return bool(_REGION_SOURCES & set(source_keys(template, fields)))


def region_options(templates, fields):
    """Which answers the window offers for "where does the car go", in a fixed order.

    A PDF form that depends on the region gets all three. A "code" document gets the answers the
    old window offered (the first dealer's invoice: EU and outside EU), so that dealer sees the same
    question as before. A document with a region condition adds its own region.
    """
    wanted = set()
    for template in templates:
        if template.region:
            wanted.add(template.region)
        if template.kind == 'code':
            doc = code_kind.REGISTRY.get(template.code_key or '')
            if doc and doc.needs_region:
                wanted.update(doc.window_regions)
        elif _REGION_SOURCES & set(source_keys(template, fields)):
            wanted.update(REGIONS)
    return [r for r in REGIONS if r in wanted]


def is_available(template):
    if template.kind == 'code':
        return code_kind.is_available(template.code_key or '')
    if template.kind == 'brand_kit_invoice':
        return True
    if template.kind == 'docx' and not word_files.is_available():
        return False
    return template.current_file is not None


# =============================================================================
# Fingerprints
# =============================================================================

def layout_fingerprint(template, fields):
    """What decides the look: private code, Brand-Kit invoice config, or uploaded file + links."""
    if template.kind == 'code':
        return code_kind.fingerprint()
    if template.kind == 'brand_kit_invoice':
        payload = json.dumps({
            'brand_kit': brand_kit_invoice.brand_kit_fingerprint(template.business),
            'copies': template.copies,
            'labels': template.labels,
        }, sort_keys=True, ensure_ascii=False)
        return 'brand_kit:' + hashlib.sha256(payload.encode('utf-8')).hexdigest()
    current = template.current_file
    links = sorted(
        (name, f.source, f.format, json.dumps(f.case_texts or {}, sort_keys=True, ensure_ascii=False), f.fixed_text)
        for name, f in linked_fields(template, fields).items()
    )
    payload = json.dumps({
        'file': current.sha256 if current else '',
        'placed': (current.placed_boxes or []) if current else [],
        'copies': template.copies,
        'labels': template.labels,
        'links': links,
    }, sort_keys=True, ensure_ascii=False)
    return 'form:' + hashlib.sha256(payload.encode('utf-8')).hexdigest()


# =============================================================================
# Making a PDF
# =============================================================================

def _form_values(template, fields, vehicle, situation, copy_number, invoice_number, prompt_values=None):
    raw = build_raw_values(
        vehicle, situation, copy_number=copy_number, copies=template.copies,
        copy_label=template.labels[copy_number - 1], invoice_number=invoice_number,
    )
    values = {}
    for name, field in linked_fields(template, fields).items():
        source = SOURCES_BY_KEY.get(field.source)
        if source is None:
            continue
        value = field_value(field, raw, situation, prompt_values=prompt_values)
        if source.kind == 'image':
            value = {'image': value} if value else None
        values[name] = value
    return values


def render(request, vehicle, template, situation, *, legacy_region=_UNSET, invoice_number=None,
           copies=None, for_einvoice=False, prompt_values=None):
    """Make the document's PDF (all copies). Returns (pdf bytes, boxes whose value did not fit)."""
    copies = max(copies or template.copies or 1, 1)
    if template.kind == 'code':
        if legacy_region is _UNSET:
            region = code_kind.REGION_TO_CODE.get(situation.region)
        else:
            region = legacy_region
        try:
            pdf = code_kind.call(template.code_key or '', request, vehicle, region=region,
                                 pass_region=True, invoice_number=invoice_number)
        except code_kind.CodeUnavailable as exc:
            raise DocumentError('code_unavailable', 503) from exc
        except code_kind.CodeFailed as exc:
            raise DocumentError('pdf_failed', 500) from exc
        except Exception as exc:
            # The private code crashes on some incomplete cars (for example a sale contract for a car
            # that is not sold yet). Keep the error in the server log, answer "PDF could not be made".
            logger.exception("code document %s failed for car %s", template.code_key, vehicle.internal_id)
            raise DocumentError('pdf_failed', 500) from exc
        # One copy: the generator's bytes untouched, so the PDF is exactly the old one
        return (pdf if copies == 1 else pdf_forms.join([pdf] * copies)), []

    if template.kind == 'brand_kit_invoice':
        extra_notes = [(k, v) for k, v in (prompt_values or {}).items() if v not in (None, '')]
        parts = [
            brand_kit_invoice.render_invoice(
                vehicle, situation, invoice_number=invoice_number,
                copy_label=template.labels[number - 1],
                for_einvoice=for_einvoice, extra_notes=extra_notes,
            )
            for number in range(1, copies + 1)
        ]
        if for_einvoice and len(parts) == 1:
            return parts[0], []
        return pdf_forms.with_title(pdf_forms.join(parts), template.name), []

    current = template.current_file
    if current is None:
        raise DocumentError('no_file', 400)
    fields = fields_map(template.business)
    data = bytes(current.file)
    parts, too_long = [], set()
    for number in range(1, copies + 1):
        values = _form_values(template, fields, vehicle, situation, number, invoice_number,
                              prompt_values=prompt_values)
        if template.kind == 'docx':
            parts.append(_word_to_pdf(word_files.fill(data, values), template))
            continue
        pdf, long_boxes = pdf_forms.fill(data, values, current.placed_boxes)
        parts.append(pdf)
        too_long.update(long_boxes)
    return pdf_forms.with_title(pdf_forms.join(parts), template.name), sorted(too_long)


def _word_to_pdf(docx_bytes, template):
    try:
        return word_files.to_pdf(docx_bytes)
    except word_files.WordUnavailable as exc:
        raise DocumentError('word_unavailable', 503) from exc
    except word_files.WordFailed as exc:
        logger.exception("Word document %s could not be turned into a PDF", template.internal_id)
        raise DocumentError('pdf_failed', 500) from exc


def _saved_state(saved, template, fields, vehicle, situation, prompt_values=None):
    if saved is None:
        return None
    raw = build_raw_values(vehicle, situation)
    return {
        'first_printed_at': saved.first_printed_at,
        'layout_changed': saved.layout_fingerprint != layout_fingerprint(template, fields),
        'data_changed': saved.data_fingerprint != data_fingerprint(raw, situation, prompt_values=prompt_values),
    }


def _save_first_print(request, vehicle, template, fields, situation, pdf, prompt_values=None):
    raw = build_raw_values(vehicle, situation)
    try:
        with db_transaction.atomic():
            SavedDocument.objects.create(
                business=vehicle.business, vehicle=vehicle, template=template, pdf=pdf,
                sha256=hashlib.sha256(pdf).hexdigest(),
                layout_fingerprint=layout_fingerprint(template, fields),
                data_fingerprint=data_fingerprint(raw, situation, prompt_values=prompt_values),
                region=situation.region or '',
                printed_by=request.user if getattr(request.user, 'is_authenticated', False) else None,
            )
    except IntegrityError:
        pass  # printed twice at the same moment: the first one stays


def get_pdf(request, vehicle, template, situation, version=None, *, legacy_region=_UNSET, prompt_values=None):
    """One document for a car, with the saved-copy rules.

    version 'saved' -> the saved original; 'new' -> a fresh PDF (the saved original stays);
    None -> the saved original when nothing changed since, a fresh PDF (saved as the original)
    when it is the first print, or DocumentError 'choose_version' (409) when the layout or data
    changed, so the window can ask which one to print.
    """
    if template.business_id != vehicle.business_id:
        raise DocumentError('not_found', 404)
    fields = fields_map(vehicle.business)
    saved = SavedDocument.objects.filter(
        business=vehicle.business, vehicle=vehicle, template=template).first()

    if version == 'saved':
        if saved is None:
            raise DocumentError('no_saved_copy', 404)
        return bytes(saved.pdf)
    if version not in (None, 'new'):
        raise DocumentError('bad_version', 400)

    if version is None and saved is not None:
        state = _saved_state(saved, template, fields, vehicle, situation, prompt_values=prompt_values)
        if not state['layout_changed'] and not state['data_changed']:
            return bytes(saved.pdf)
        raise DocumentError('choose_version', 409, **{
            'first_printed_at': state['first_printed_at'].isoformat(),
            'layout_changed': state['layout_changed'],
            'data_changed': state['data_changed'],
        })

    pdf, _ = render(request, vehicle, template, situation, legacy_region=legacy_region, prompt_values=prompt_values)
    if saved is None and template.keep_saved_copy:
        _save_first_print(request, vehicle, template, fields, situation, pdf, prompt_values=prompt_values)
    return pdf


# =============================================================================
# What the window shows for a car
# =============================================================================

def _document_payload(template, fields, vehicle, situation, raw, saved_by_template):
    keys = source_keys(template, fields)
    blocking, warnings = missing_sources(keys, raw)
    available = is_available(template)
    return {
        'id': template.internal_id,
        'name': template.name,
        'kind': template.kind,
        'copies': template.copies,
        'is_invoice': template.is_invoice,
        'keep_saved_copy': template.keep_saved_copy,
        'needs_region': needs_region(template, fields),
        'available': available,
        'missing': blocking,
        'warnings': warnings,
        'prompt_fields': prompt_fields_for_template(template, fields),
        'can_generate': available and not blocking,
        'saved': _saved_state(saved_by_template.get(template.pk), template, fields, vehicle, situation),
    }


def documents_for_vehicle(vehicle, side, region=None):
    """Buttons and documents that match the car, each with what is missing and saved-copy state."""
    if side not in ('buy', 'sale'):
        raise DocumentError('bad_side', 400)
    business = vehicle.business
    region = normalize_region(region)
    situation = situation_for(vehicle, side, region)
    fields = fields_map(business)
    templates = list(templates_for(business, side))
    raw = build_raw_values(vehicle, situation)
    saved_by_template = {s.template_id: s for s in SavedDocument.objects.filter(
        business=business, vehicle=vehicle, template__in=templates)}

    matched = [t for t in templates if matches(t, situation)]
    payloads = {t.pk: _document_payload(t, fields, vehicle, situation, raw, saved_by_template) for t in matched}

    buttons = []
    button_qs = DocumentButton.objects.filter(business=business, side=side).prefetch_related('items__template')
    for button in button_qs.order_by('sort_order', 'internal_id'):
        docs = [payloads[item.template_id] for item in button.items.all() if item.template_id in payloads]
        if docs:
            buttons.append({'id': button.internal_id, 'name': button.name, 'documents': docs})
    if not button_qs.exists():
        buttons = [{'id': None, 'name': payloads[t.pk]['name'], 'documents': [payloads[t.pk]]} for t in matched]

    options = region_options(templates, fields)
    # Phase 4: pre-select where the car goes from the buyer's (or seller's) country
    suggested, suggested_from = suggested_region(other_side(vehicle, side), options)
    return {
        'side': side,
        'region': region,
        'needs_region': any(needs_region(t, fields) for t in templates),
        'region_options': options,
        'suggested_region': suggested,
        'suggested_from': suggested_from,
        'situation': {'party_type': situation.party_type, 'tax_case': situation.tax_case},
        'prompt_fields': prompt_fields_for(matched, fields),
        'buttons': buttons,
        'documents': [payloads[t.pk] for t in matched],
    }


# =============================================================================
# ZIP
# =============================================================================

def safe_file_name(text):
    return re.sub(r'[^A-Za-z0-9ÄÖÜäöüß_-]+', '_', text or '').strip('_') or 'Dokument'


def vehicle_zip_name(vehicle):
    safe_make = (vehicle.make_name or "Fahrzeug").replace(" ", "_")
    safe_model = (vehicle.model_name or "").replace(" ", "_")
    return f"{safe_make}_{safe_model}".strip("_") + "_Dokumente.zip"


def make_zip(entries):
    """entries: [(file name, pdf bytes)] -> ZIP bytes."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, pdf in entries:
            zf.writestr(name, pdf)
    return buffer.getvalue()


def documents_zip(request, vehicle, template_ids, region=None, *, prompt_values=None):
    """Fresh PDFs of the chosen documents in one ZIP (first prints are saved, as with one PDF)."""
    entries = []
    for idx, internal_id in enumerate(template_ids, start=1):
        template = get_template(vehicle.business, internal_id)
        if template.status != 'active':
            raise DocumentError('not_found', 404)
        situation = situation_for(vehicle, template.side, normalize_region(region))
        pdf = get_pdf(request, vehicle, template, situation, version='new', prompt_values=prompt_values)
        entries.append((f"{idx:02d}_{safe_file_name(template.name)}.pdf", pdf))
    return make_zip(entries)


# =============================================================================
# The old /vehicles/{id}/pdf/* addresses
# =============================================================================

def code_template(business, code_key):
    return templates_for(business).filter(kind='code', code_key=code_key).first()


def replacement_for(business, code_key):
    """The active document that replaced the business's built-in one for this key (phase 4)."""
    return templates_for(business).filter(
        replaces__business=business, replaces__kind='code', replaces__code_key=code_key).first()


def legacy_pdf(request, vehicle, slug, raw_region=None):
    """What an old address answers: the business's "code" document for it, made fresh like before.

    A business without that document gets 'not_found'. The region is passed through unchanged.
    The first print is still saved when the document keeps a saved copy.
    """
    doc = code_kind.BY_LEGACY_SLUG.get(slug)
    template = code_template(vehicle.business, doc.key) if doc else None
    if template is None and doc is not None:
        # Phase 4: after the switch-over, the document that replaced the built-in one answers
        template = replacement_for(vehicle.business, doc.key)
    if template is None:
        raise DocumentError('not_found', 404)
    region = _CODE_TO_REGION.get(raw_region or '')
    if region is None and doc.needs_region and template.kind != 'code':
        region = 'outside_eu'
    situation = situation_for(vehicle, template.side, region)
    legacy_region = raw_region if (doc.needs_region and template.kind == 'code') else _UNSET
    pdf, _ = render(request, vehicle, template, situation, legacy_region=legacy_region)
    fields = fields_map(vehicle.business)
    if template.keep_saved_copy and not SavedDocument.objects.filter(
            business=vehicle.business, vehicle=vehicle, template=template).exists():
        _save_first_print(request, vehicle, template, fields, situation, pdf)
    return pdf


def legacy_zip(request, vehicle, slugs, raw_region=None):
    """The old ZIP address, with the same file names as before. Unknown names are skipped as before."""
    entries = []
    for idx, slug in enumerate(slugs, start=1):
        doc = code_kind.BY_LEGACY_SLUG.get(slug)
        if doc is None:
            continue
        pdf = legacy_pdf(request, vehicle, slug, raw_region)
        entries.append((f"{idx:02d}_{doc.zip_name}.pdf", pdf))
    return make_zip(entries)


# =============================================================================
# The invoice (used by the e-invoice)
# =============================================================================

def invoice_template(business):
    return templates_for(business, 'sale').filter(is_invoice=True).first()


def invoice_pdf(request, vehicle, number):
    """The business's invoice document, Germany version, printing the given invoice number."""
    template = invoice_template(vehicle.business)
    if template is None:
        raise DocumentError('no_invoice_document', 400)
    situation = situation_for(vehicle, 'sale', 'germany')
    pdf, _ = render(request, vehicle, template, situation, legacy_region='de' if template.kind == 'code' else _UNSET,
                    invoice_number=number, copies=1, for_einvoice=True)
    return pdf


# =============================================================================
# Setting up templates (API and admin)
# =============================================================================

def add_file(template, data, file_name, user):
    """Check, clean and store an uploaded PDF form or Word file as the new current file.

    Boxes placed in the app on the previous version are carried over (phase 4); they can be moved
    afterwards if the new PDF differs. Returns the file.
    """
    if template.kind == 'docx':
        try:
            clean, boxes = word_files.check_upload(data, file_name)
        except word_files.WordFileError as exc:
            raise DocumentError('bad_file', 400, problems=exc.problems) from exc
    elif template.kind == 'pdf_form':
        try:
            clean, boxes = pdf_forms.check_upload(data, file_name)
        except pdf_forms.PdfFormError as exc:
            raise DocumentError('bad_file', 400, problems=exc.problems) from exc
    else:
        raise DocumentError('not_a_pdf_form', 400)
    with db_transaction.atomic():
        last = template.files.order_by('-version').first()
        previous = template.current_file
        template.files.filter(is_current=True).update(is_current=False)
        return DocumentTemplateFile.objects.create(
            template=template, version=(last.version + 1) if last else 1, file=clean,
            file_name=(file_name or '')[:255], size=len(clean), sha256=hashlib.sha256(clean).hexdigest(),
            box_names=boxes, uploaded_by=user if getattr(user, 'is_authenticated', False) else None,
            placed_boxes=list(previous.placed_boxes or []) if (previous and template.kind == 'pdf_form') else [],
            is_current=True,
        )


def set_placed_boxes(template, boxes):
    """Store the boxes placed in the app on the current PDF (phase 4). Raises DocumentError('bad_boxes').

    boxes: [{"name", "type": "text"|"checkbox", "page", "rect": [x1, y1, x2, y2], "font_size",
    "multiline", "align"}] in PDF points. The document goes back to draft if it was active.
    """
    if template.kind != 'pdf_form':
        raise DocumentError('not_a_pdf_form', 400)
    current = template.current_file
    if current is None:
        raise DocumentError('no_file', 400)
    pages = pdf_forms.page_sizes(bytes(current.file))
    clean = []
    for box in boxes:
        try:
            name = str(box.get('name', '')).strip()
            kind = box.get('type', 'text')
            page = int(box.get('page', 0))
            x1, y1, x2, y2 = (float(v) for v in box.get('rect', []))
            font_size = float(box.get('font_size') or 0)
            align = int(box.get('align') or 0)
        except (TypeError, ValueError):
            raise DocumentError('bad_boxes', 400)
        if not name or len(name) > 200 or kind not in ('text', 'checkbox') or not 0 <= page < len(pages):
            raise DocumentError('bad_boxes', 400)
        x1, x2 = sorted((x1, x2))
        y1, y2 = sorted((y1, y2))
        left, bottom, right, top = pages[page]
        if x2 - x1 < 4 or y2 - y1 < 4 or x1 < left - 1 or y1 < bottom - 1 or x2 > right + 1 or y2 > top + 1:
            raise DocumentError('bad_boxes', 400)
        if not 0 <= font_size <= 72 or align not in (0, 1, 2):
            raise DocumentError('bad_boxes', 400)
        clean.append({
            'name': name, 'type': kind, 'page': page,
            'rect': [round(x1, 2), round(y1, 2), round(x2, 2), round(y2, 2)],
            'font': 'Helvetica', 'font_size': font_size, 'multiline': bool(box.get('multiline')),
            'align': align, 'max_len': 0, 'check_char': '', 'placed': True,
        })
    with db_transaction.atomic():
        current.placed_boxes = clean
        current.save(update_fields=['placed_boxes'])
        if template.status == 'active':
            template.status = 'draft'
            template.save(update_fields=['status', 'updated_at'])
    return clean


# =============================================================================
# Switching the first dealer from built-in documents to their own (phase 4)
# =============================================================================

def _replacement_pair(template):
    old = template.replaces
    if old is None or old.business_id != template.business_id or old.kind != 'code' or template.kind == 'code':
        raise DocumentError('no_replacement_target', 400)
    if old.side != template.side:
        raise DocumentError('wrong_side', 400)
    return old


def switch_to_replacement(template, user):
    """The document takes over from the built-in one it replaces: same buttons, invoice mark and
    saved originals; the built-in one is set inactive and kept as a fallback (switch back any time)."""
    old = _replacement_pair(template)
    problems = [p for p in activation_problems(template) if p != 'invoice_not_sale']
    if problems:
        raise DocumentError('cannot_activate', 400, problems=problems)
    with db_transaction.atomic():
        if old.is_invoice:
            old.is_invoice = False
            old.save(update_fields=['is_invoice', 'updated_at'])
            DocumentTemplate.objects.filter(business=template.business, is_invoice=True).exclude(
                pk=template.pk).update(is_invoice=False)
            template.is_invoice = True
        template.keep_saved_copy = template.keep_saved_copy or old.keep_saved_copy
        template.status = 'active'
        template.updated_by = user
        template.save()
        _move_button_items(old, template)
        for saved in SavedDocument.objects.filter(business=template.business, template=old):
            if not SavedDocument.objects.filter(vehicle=saved.vehicle, template=template).exists():
                saved.template = template
                saved.save(update_fields=['template'])
        old.status = 'inactive'
        old.updated_by = user
        old.save(update_fields=['status', 'updated_by', 'updated_at'])
    return template


def switch_back(template, user):
    """Undo switch_to_replacement: the built-in document is active again, with its buttons, invoice
    mark and the saved originals it made."""
    old = _replacement_pair(template)
    with db_transaction.atomic():
        if template.is_invoice:
            template.is_invoice = False
            template.save(update_fields=['is_invoice', 'updated_at'])
            old.is_invoice = True
        old.status = 'active'
        old.updated_by = user
        old.save()
        _move_button_items(template, old)
        for saved in SavedDocument.objects.filter(business=template.business, template=template,
                                                  layout_fingerprint__startswith='code:'):
            if not SavedDocument.objects.filter(vehicle=saved.vehicle, template=old).exists():
                saved.template = old
                saved.save(update_fields=['template'])
        template.status = 'inactive'
        template.updated_by = user
        template.save(update_fields=['status', 'updated_by', 'updated_at'])
    return template


def _move_button_items(source, target):
    for item in DocumentButtonItem.objects.filter(template=source):
        if DocumentButtonItem.objects.filter(button=item.button, template=target).exists():
            item.delete()
        else:
            item.template = target
            item.save(update_fields=['template'])


def rollback(template, version):
    """Make an older upload the current file again."""
    target = template.files.filter(version=version).first()
    if target is None:
        raise DocumentError('not_found', 404)
    with db_transaction.atomic():
        template.files.filter(is_current=True).update(is_current=False)
        target.is_current = True
        target.save(update_fields=['is_current'])
    return target


def activation_problems(template):
    fields = fields_map(template.business)
    problems = []
    if template.kind == 'code':
        if template.code_key not in code_kind.REGISTRY:
            problems.append('unknown_code')
        elif not code_kind.is_available(template.code_key):
            problems.append('code_unavailable')
    elif template.kind == 'brand_kit_invoice':
        if template.side != 'sale':
            problems.append('invoice_not_sale')
    else:
        if template.current_file is None:
            problems.append('no_file')
        elif not current_boxes(template):
            problems.append('no_boxes')  # phase 4: a plain PDF needs boxes placed in the app first
        elif unlinked_boxes(template, fields):
            problems.append('unlinked_boxes')
        if template.kind == 'docx' and not word_files.is_available():
            problems.append('word_unavailable')
    if template.is_invoice and template.side != 'sale' and 'invoice_not_sale' not in problems:
        problems.append('invoice_not_sale')
    return problems


def activate(template, user, *, accepted_legal_attestation=False, require_attestation=False):
    problems = activation_problems(template)
    if problems:
        raise DocumentError('cannot_activate', 400, problems=problems)
    if (
        require_attestation
        and template.kind in ('pdf_form', 'docx')
        and not accepted_legal_attestation
        and not template.legal_attestation_accepted_at
    ):
        raise DocumentError('attestation_required', 400)
    template.status = 'active'
    template.updated_by = user
    update_fields = ['status', 'updated_by', 'updated_at']
    if accepted_legal_attestation and template.kind in ('pdf_form', 'docx'):
        template.legal_attestation_accepted_at = timezone.now()
        template.legal_attestation_by = user if getattr(user, 'is_authenticated', False) else None
        update_fields.extend(['legal_attestation_accepted_at', 'legal_attestation_by'])
    template.save(update_fields=update_fields)
    return template


@dataclass
class PreviewOptions:
    party: str = 'individual'
    region: str = 'germany'
    tax: str = 'normal'


def preview(request, template, options, vehicle=None, *, prompt_values=None):
    """A stamped ("MUSTER") PDF with the sample car, or with one of the business's real cars.

    Returns (pdf bytes, boxes whose value did not fit). Nothing is saved.
    """
    from .samples import sample_vehicle

    if vehicle is None:
        if template.kind == 'code':
            # The private generators read the car from the database, so they need a real one
            raise DocumentError('code_needs_real_car', 400)
        vehicle = sample_vehicle(template.business, party=options.party, tax=options.tax)
        situation = Situation(side=template.side, region=options.region, tax_case=options.tax,
                              party_type=options.party)
    else:
        situation = situation_for(vehicle, template.side, options.region)
    pdf, too_long = render(request, vehicle, template, situation, prompt_values=prompt_values)
    return pdf_forms.with_title(pdf_forms.stamp(pdf), template.name), too_long


def check(template, options):
    """Upload check for the screen: boxes, unlinked boxes, and values too long for their box."""
    from .samples import sample_vehicle

    fields = fields_map(template.business)
    too_long = []
    if template.kind == 'pdf_form' and template.current_file is not None:
        vehicle = sample_vehicle(template.business, party=options.party, tax=options.tax)
        situation = Situation(side=template.side, region=options.region, tax_case=options.tax,
                              party_type=options.party)
        _, too_long = render(None, vehicle, template, situation)
    boxes = current_boxes(template)
    return {
        'boxes': pdf_forms.box_names(boxes),
        'unlinked': unlinked_boxes(template, fields),
        'too_long': too_long,
        'problems': activation_problems(template),
    }
