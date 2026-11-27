"""
E-invoice API (27 Nov 2026). Thin handlers; the work is in einvoice.py.

Cars are addressed by their per-business internal_id and e-invoices by their invoice number, never by
database ids. Every query is scoped to the user's business.
"""
from decimal import Decimal
from datetime import date as DateType, datetime
from typing import List, Optional

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from ninja import Router, Schema, Field
from ninja.security import django_auth

from . import einvoice as service
from .models import EInvoice, Vehicle
from .schemas import ErrorResponse
from .permissions import require_accounting_access
from .transaction_api import log_activity

router = Router(auth=django_auth, tags=["E-Invoices"])


class EInvoiceOut(Schema):
    number: str
    kind: str
    issue_date: DateType
    created_at: datetime
    created_by: Optional[str] = None
    buyer_name: str
    tax_category: str
    vat_rate: Optional[Decimal] = None
    net_amount: Decimal
    vat_amount: Decimal
    gross_amount: Decimal
    cancels_number: Optional[str] = None
    cancelled_by_number: Optional[str] = None
    reason: str = ""


class AmountsOut(Schema):
    tax_category: str
    vat_rate: Decimal
    net_amount: Decimal
    vat_amount: Decimal
    gross_amount: Decimal


class EInvoiceStatusOut(Schema):
    e_invoices: List[EInvoiceOut]
    problems: List[str]
    can_issue: bool
    buyer_name: Optional[str] = None
    amounts: Optional[AmountsOut] = None
    # What changed on the car after its open e-invoice was issued: "amounts", "buyer"
    changed_since_issue: List[str] = []


class ProblemResponse(Schema):
    detail: str
    problems: List[str] = []


class IssueIn(Schema):
    confirmed: bool = False


class CancelIn(Schema):
    confirmed: bool = False
    reason: str = Field(default="", max_length=500)


def _vehicle(request, internal_id):
    return get_object_or_404(
        Vehicle.objects.select_related('business', 'buyer', 'buyer__address_city', 'buyer__address_country', 'sale_tax'),
        business=request.user.business, internal_id=internal_id,
    )


def _out(e):
    cancelled_by = getattr(e, 'cancelled_by', None) if e.kind == 'invoice' and e.is_cancelled else None
    return {
        "number": e.number,
        "kind": e.kind,
        "issue_date": e.issue_date,
        "created_at": e.created_at,
        "created_by": e.created_by.get_full_name() or e.created_by.username if e.created_by else None,
        "buyer_name": e.buyer_name,
        "tax_category": e.tax_category,
        "vat_rate": e.vat_rate,
        "net_amount": e.net_amount,
        "vat_amount": e.vat_amount,
        "gross_amount": e.gross_amount,
        "cancels_number": e.cancels.number if e.cancels_id else None,
        "cancelled_by_number": cancelled_by.number if cancelled_by else None,
        "reason": e.reason,
    }


def _status(vehicle):
    problems = service.problems_for(vehicle)
    amounts = None
    if vehicle.sale_price:
        a = service.amounts_for(vehicle)
        amounts = {"tax_category": a.category, "vat_rate": a.rate, "net_amount": a.net,
                   "vat_amount": a.vat, "gross_amount": a.gross}
    docs = vehicle.e_invoices.select_related('cancels', 'created_by').order_by('created_at')
    buyer_name = vehicle.buyer.name if vehicle.buyer else None
    return {
        "e_invoices": [_out(e) for e in docs],
        "problems": problems,
        "can_issue": not problems,
        "buyer_name": buyer_name,
        "amounts": amounts,
        "changed_since_issue": _changed_since_issue(vehicle, amounts, buyer_name),
    }


def _changed_since_issue(vehicle, amounts, buyer_name):
    """27 Nov 2026: the car and its open (not cancelled) e-invoice no longer agree."""
    issued = service.active_invoice(vehicle)
    if not issued:
        return []
    changed = []
    if (not amounts or amounts["tax_category"] != issued.tax_category
            or amounts["gross_amount"] != issued.gross_amount
            or amounts["net_amount"] != issued.net_amount
            or amounts["vat_amount"] != issued.vat_amount):
        changed.append("amounts")
    if (buyer_name or "") != issued.buyer_name:
        changed.append("buyer")
    return changed


def _pdf_response(content, filename, inline=True):
    response = HttpResponse(content, content_type='application/pdf')
    response['Content-Disposition'] = f'{"inline" if inline else "attachment"}; filename="{filename}"'
    return response


@router.get("/vehicles/{internal_id}/e-invoices", response=EInvoiceStatusOut)
def e_invoice_status(request, internal_id: int):
    """The car's e-invoices and whether a new one can be issued (with the reasons if not)."""
    return _status(_vehicle(request, internal_id))


@router.get("/vehicles/{internal_id}/e-invoices/preview", response={400: ProblemResponse})
def e_invoice_preview(request, internal_id: int):
    """Draft PDF marked "ENTWURF". Nothing is stored."""
    vehicle = _vehicle(request, internal_id)
    try:
        pdf = service.preview(request, vehicle)
    except service.EInvoiceError as e:
        return 400, {"detail": "e-invoice not possible", "problems": e.problems}
    return _pdf_response(pdf, f"Entwurf_E-Rechnung_{vehicle.internal_id}.pdf")


@router.post("/vehicles/{internal_id}/e-invoices", response={201: EInvoiceStatusOut, 400: ProblemResponse})
def issue_e_invoice(request, internal_id: int, payload: IssueIn):
    """Issues and stores the e-invoice for good. Needs confirmed=true."""
    require_accounting_access(request)
    vehicle = _vehicle(request, internal_id)
    if not payload.confirmed:
        return 400, {"detail": "confirmation required", "problems": ["not_confirmed"]}
    try:
        invoice = service.issue_invoice(request, vehicle)
    except service.EInvoiceError as e:
        return 400, {"detail": "e-invoice not possible", "problems": e.problems}
    log_activity(request, 'create', 'vehicle', entity_id=vehicle.internal_id, entity_name=str(vehicle), details={
        "en": f"E-invoice {invoice.number} issued ({invoice.gross_amount} EUR)",
        "de": f"E-Rechnung {invoice.number} erstellt ({invoice.gross_amount} EUR)",
    })
    return 201, _status(vehicle)


@router.get("/vehicles/{internal_id}/e-invoices/{number}/download")
def download_e_invoice(request, internal_id: int, number: str):
    """The stored file exactly as issued."""
    vehicle = _vehicle(request, internal_id)
    e = get_object_or_404(EInvoice, business=request.user.business, vehicle=vehicle, number=number)
    prefix = "Stornorechnung" if e.kind == 'cancellation' else "E-Rechnung"
    return _pdf_response(bytes(e.pdf), f"{prefix}_{e.number}.pdf", inline=False)


@router.post("/vehicles/{internal_id}/e-invoices/{number}/cancel", response={201: EInvoiceStatusOut, 400: ProblemResponse})
def cancel_e_invoice(request, internal_id: int, number: str, payload: CancelIn):
    """Cancels an issued e-invoice with a credit note. Needs confirmed=true."""
    require_accounting_access(request)
    vehicle = _vehicle(request, internal_id)
    e = get_object_or_404(EInvoice, business=request.user.business, vehicle=vehicle, number=number)
    if not payload.confirmed:
        return 400, {"detail": "confirmation required", "problems": ["not_confirmed"]}
    try:
        credit = service.issue_cancellation(request, e, payload.reason.strip())
    except service.EInvoiceError as err:
        return 400, {"detail": "cancellation not possible", "problems": err.problems}
    log_activity(request, 'create', 'vehicle', entity_id=vehicle.internal_id, entity_name=str(vehicle), details={
        "en": f"E-invoice {e.number} cancelled with {credit.number}",
        "de": f"E-Rechnung {e.number} storniert mit {credit.number}",
    })
    return 201, _status(vehicle)
