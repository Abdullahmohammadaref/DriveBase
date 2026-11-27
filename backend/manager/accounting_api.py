"""
Accounting API (27 Nov 2026): exports for the tax adviser and the cash book overview.

Thin handlers; the lists are built in accounting_reports.py. Every query is scoped to the user's business.
"""
from datetime import date as DateType
from decimal import Decimal
from typing import List, Optional

from django.http import FileResponse, HttpResponse
from ninja import Router, Schema, Field, Query
from ninja.security import django_auth

from . import accounting_reports as reports
from .models import CashBookSettings, PaymentMethod
from .schemas import ErrorResponse
from .permissions import require_accounting_access
from .transaction_api import log_activity

router = Router(auth=django_auth, tags=["Accounting"])

FORMAT_PATTERN = "^(pdf|csv)$"
MAX_DAYS = 3 * 366 + 1  # three years is plenty for any report and keeps a request small


def _business(request):
    return request.user.business


def _check_period(date_from, date_to):
    if date_from > date_to:
        return "date_from must be on or before date_to"
    if (date_to - date_from).days > MAX_DAYS:
        return "period too long (at most three years)"
    return None


def _send(content, filename, fmt):
    """PDF opens in the browser; CSV downloads."""
    if fmt == 'csv':
        response = HttpResponse(content, content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="{filename}.csv"'
        return response
    response = FileResponse(content, content_type='application/pdf')
    response['Content-Disposition'] = f'inline; filename="{filename}.pdf"'
    return response


def _period_name(date_from, date_to):
    return f"{date_from.isoformat()}_{date_to.isoformat()}"


# =============================================================================
# Exports
# =============================================================================

@router.get("/vat-report", response={400: ErrorResponse})
def vat_report(request, date_from: DateType, date_to: DateType, format: str = Query("pdf", pattern=FORMAT_PATTERN)):
    """VAT overview of the bank rows: net, VAT and gross per row and totals per tax rate."""
    require_accounting_access(request)
    error = _check_period(date_from, date_to)
    if error:
        return 400, {"detail": error}
    business = _business(request)
    data = reports.vat_report_data(business, date_from, date_to)
    name = f"USt-Uebersicht_{_period_name(date_from, date_to)}"
    if format == 'csv':
        return _send(reports.vat_report_csv(data), name, 'csv')
    return _send(reports.vat_report_pdf(business, data), name, 'pdf')


@router.get("/sales-list", response={400: ErrorResponse})
def sales_list(request, date_from: DateType, date_to: DateType, format: str = Query("pdf", pattern=FORMAT_PATTERN)):
    """Cars sold in the period with invoice number, buyer, net, VAT and gross."""
    require_accounting_access(request)
    error = _check_period(date_from, date_to)
    if error:
        return 400, {"detail": error}
    business = _business(request)
    data = reports.sales_list_data(business, date_from, date_to)
    name = f"Verkaufsliste_{_period_name(date_from, date_to)}"
    if format == 'csv':
        return _send(reports.sales_list_csv(data), name, 'csv')
    return _send(reports.sales_list_pdf(business, data), name, 'pdf')


@router.get("/stock-list")
def stock_list(request, on_date: DateType, format: str = Query("pdf", pattern=FORMAT_PATTERN)):
    """Cars bought on or before the date and not yet sold on that date, at buy price."""
    require_accounting_access(request)
    business = _business(request)
    data = reports.stock_list_data(business, on_date)
    name = f"Bestandsliste_{on_date.isoformat()}"
    if format == 'csv':
        return _send(reports.stock_list_csv(data), name, 'csv')
    return _send(reports.stock_list_pdf(business, data), name, 'pdf')


# =============================================================================
# Cash book
# =============================================================================

class CashRowOut(Schema):
    internal_id: Optional[int] = None
    text: str
    category: str
    amount: Decimal
    balance: Decimal
    needs_review: bool


class CashDayOut(Schema):
    date: DateType
    cash_in: Decimal
    cash_out: Decimal
    end_balance: Decimal
    rows: List[CashRowOut]


class CashMethodOut(Schema):
    id: int
    name: str


class CashBookOut(Schema):
    date_from: DateType
    date_to: DateType
    cash_payment_method: Optional[CashMethodOut] = None
    cash_payment_method_guessed: bool
    opening_balance: Optional[Decimal] = None
    opening_date: Optional[DateType] = None
    opening_missing: bool
    start_balance: Decimal
    total_in: Decimal
    total_out: Decimal
    end_balance: Decimal
    negative_days: int
    days: List[CashDayOut]


class CashBookSettingsIn(Schema):
    cash_payment_method_id: Optional[int] = None
    opening_balance: Optional[Decimal] = Field(default=None, max_digits=12, decimal_places=2)
    opening_date: Optional[DateType] = None


@router.get("/cash-book", response={200: CashBookOut, 400: ErrorResponse})
def cash_book(request, date_from: DateType, date_to: DateType):
    require_accounting_access(request)
    error = _check_period(date_from, date_to)
    if error:
        return 400, {"detail": error}
    return 200, reports.cash_book_data(_business(request), date_from, date_to)


@router.get("/cash-book/export", response={400: ErrorResponse})
def cash_book_export(request, date_from: DateType, date_to: DateType, format: str = Query("pdf", pattern=FORMAT_PATTERN)):
    require_accounting_access(request)
    error = _check_period(date_from, date_to)
    if error:
        return 400, {"detail": error}
    business = _business(request)
    data = reports.cash_book_data(business, date_from, date_to)
    name = f"Kassenbuch_{_period_name(date_from, date_to)}"
    if format == 'csv':
        return _send(reports.cash_book_csv(data), name, 'csv')
    return _send(reports.cash_book_pdf(business, data), name, 'pdf')


@router.put("/cash-book/settings", response={200: CashBookOut, 400: ErrorResponse, 404: ErrorResponse})
def update_cash_book_settings(request, payload: CashBookSettingsIn, date_from: DateType, date_to: DateType):
    """Save which payment method means cash and the start balance; returns the cash book for the period."""
    require_accounting_access(request)
    error = _check_period(date_from, date_to)
    if error:
        return 400, {"detail": error}
    business = _business(request)
    method = None
    if payload.cash_payment_method_id is not None:
        method = PaymentMethod.objects.filter(business=business, id=payload.cash_payment_method_id).first()
        if method is None:
            return 404, {"detail": "payment method not found"}
    if (payload.opening_balance is None) != (payload.opening_date is None):
        return 400, {"detail": "opening balance and opening date go together"}

    settings, _ = CashBookSettings.objects.get_or_create(business=business)
    settings.cash_payment_method = method
    settings.opening_balance = payload.opening_balance
    settings.opening_date = payload.opening_date
    settings.save()

    log_activity(request, 'update', 'business_settings', entity_name="Kassenbuch", details={
        'cash_payment_method': method.name if method else None,
        'opening_balance': str(payload.opening_balance) if payload.opening_balance is not None else None,
        'opening_date': payload.opening_date.isoformat() if payload.opening_date else None,
    })
    return 200, reports.cash_book_data(business, date_from, date_to)
