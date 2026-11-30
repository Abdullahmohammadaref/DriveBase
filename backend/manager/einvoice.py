"""
E-invoices for sales to German companies (27 Nov 2026).

An e-invoice is the normal invoice PDF (the private "Germany" version of the RECHNUNG) with the
invoice data attached inside as ZUGFeRD / Factur-X XML, profile EN 16931. The XML is the legally
relevant part, so it is built from the same numbers the PDF prints and checked against the official
schema before anything is stored.

Rules the user agreed on:
- only for sold cars bought by a German company (domestic B2B is where e-invoices are required);
- a preview first, marked "ENTWURF", never stored;
- issuing needs an explicit confirmation and stores the exact file forever (EInvoice rows can never
  be changed or deleted);
- a mistake is fixed with a cancellation (credit note, type 381, pointing to the invoice) and then a
  new invoice with a new number.

Money is Decimal; the typed sale price includes VAT: net = gross / (1 + rate), VAT = gross - net.
"""
import hashlib
import io
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction as db_transaction
from django.utils import timezone

from .models import EInvoice, Vehicle

CENT = Decimal('0.01')
MARGIN_TEXT = "Gebrauchtgegenstand / Sonderregelung (§ 25a UStG)"
GERMANY_NAMES = {"germany", "deutschland", "de", "bundesrepublik deutschland", "allemagne", "almanya"}


class EInvoiceError(Exception):
    """Raised with a list of problem codes the screen translates."""

    def __init__(self, problems):
        super().__init__(", ".join(problems))
        self.problems = problems


@dataclass
class Amounts:
    category: str          # 'S' standard rate, 'E' margin scheme (no VAT shown)
    rate: Decimal          # percent; 0 for 'E'
    net: Decimal
    vat: Decimal
    gross: Decimal


# =============================================================================
# Checks and numbers
# =============================================================================

def _is_germany(country):
    return bool(country) and country.name.strip().lower() in GERMANY_NAMES


def active_invoice(vehicle):
    """The car's issued invoice that is not cancelled, or None."""
    return (EInvoice.objects.filter(vehicle=vehicle, kind='invoice', cancelled_by__isnull=True)
            .order_by('-created_at').first())


def problems_for(vehicle):
    """Problem codes that stop an e-invoice for this car (empty list = ready)."""
    problems = []
    business = vehicle.business
    if vehicle.status != 'sold':
        problems.append('not_sold')
    buyer = vehicle.buyer
    if not buyer:
        problems.append('no_buyer')
    else:
        if buyer.type != 'company':
            problems.append('buyer_not_company')
        if not _is_germany(buyer.address_country):
            problems.append('buyer_not_germany')
        if not (buyer.address_street and buyer.address_postal_code and buyer.address_city):
            problems.append('buyer_address_incomplete')
    if not vehicle.sale_price or vehicle.sale_price <= 0:
        problems.append('no_sale_price')
    if not vehicle.sale_date:
        problems.append('no_sale_date')
    if not (business.ust_id_nr or business.tax_id):
        problems.append('seller_tax_id_missing')
    if not (business.address_street and business.address_postal_code and business.address_city):
        problems.append('seller_address_incomplete')
    # 27 Nov 2026 (dealer documents): the PDF is the business's own document marked "is the invoice"
    from .documents.service import invoice_template
    if invoice_template(business) is None:
        problems.append('no_invoice_document')
    if active_invoice(vehicle):
        problems.append('already_issued')
    return problems


def amounts_for(vehicle):
    """The numbers the Germany invoice prints: with VAT taken out of the typed price, or margin scheme."""
    gross = Decimal(str(vehicle.sale_price)).quantize(CENT)
    tax = vehicle.sale_tax
    if tax and not tax.is_no_tax and tax.percentage:
        rate = Decimal(str(tax.percentage))
        net = (gross / (1 + rate / 100)).quantize(CENT, rounding=ROUND_HALF_UP)
        return Amounts('S', rate, net, gross - net, gross)
    return Amounts('E', Decimal('0'), gross, Decimal('0.00'), gross)


def vehicle_line_text(vehicle):
    parts = [str(vehicle)]
    if vehicle.chassis_number:
        parts.append(f"FIN {vehicle.chassis_number}")
    if vehicle.first_registration_date:
        parts.append(f"EZ {vehicle.first_registration_date.strftime('%m/%Y')}")
    if vehicle.kilometer:
        parts.append(f"{vehicle.kilometer:,} km".replace(",", "."))
    return ", ".join(parts)


def _delivery_date(vehicle):
    return vehicle.sale_delivery_collection_date or vehicle.sale_date


# =============================================================================
# XML (ZUGFeRD / Factur-X, profile EN 16931)
# =============================================================================

def build_xml(vehicle, number, issue_date, amounts, kind='invoice', original=None):
    """The invoice data as XML, checked against the Factur-X EN 16931 schema (raises if invalid)."""
    from drafthorse.models.accounting import ApplicableTradeTax
    from drafthorse.models.document import Document
    from drafthorse.models.party import TaxRegistration
    from drafthorse.models.payment import PaymentTerms
    from drafthorse.models.tradelines import LineItem

    business = vehicle.business
    buyer = vehicle.buyer
    doc = Document()
    doc.context.guideline_parameter.id = "urn:cen.eu:en16931:2017"
    doc.header.id = number
    doc.header.type_code = "381" if kind == 'cancellation' else "380"
    doc.header.issue_date_time = issue_date

    seller = doc.trade.agreement.seller
    seller.name = business.name
    seller.address.line_one = " ".join(p for p in [business.address_street or "", business.address_street_number or ""] if p)
    seller.address.postcode = business.address_postal_code or ""
    seller.address.city_name = business.address_city or ""
    seller.address.country_id = "DE"
    if business.ust_id_nr:
        seller.tax_registrations.add(TaxRegistration(id=("VA", business.ust_id_nr.replace(" ", ""))))
    if business.tax_id:
        seller.tax_registrations.add(TaxRegistration(id=("FC", business.tax_id.strip())))

    b = doc.trade.agreement.buyer
    b.name = buyer.name
    b.address.line_one = f"{buyer.address_street} {buyer.address_street_number or ''}".strip()
    b.address.postcode = buyer.address_postal_code or ""
    b.address.city_name = buyer.address_city.name if buyer.address_city else ""
    b.address.country_id = "DE"
    vat_id = (buyer.tax_identification_number or "").replace(" ", "").upper()
    if len(vat_id) > 2 and vat_id[:2].isalpha():
        b.tax_registrations.add(TaxRegistration(id=("VA", vat_id)))

    delivery = _delivery_date(vehicle)
    if delivery:
        doc.trade.delivery.event.occurrence = delivery

    settlement = doc.trade.settlement
    settlement.currency_code = "EUR"
    if kind == 'cancellation' and original is not None:
        settlement.invoice_referenced_document.issuer_assigned_id = original.number
        settlement.invoice_referenced_document.issue_date_time = original.issue_date
    if business.bank_iban:
        from drafthorse.models.payment import PaymentMeans
        means = PaymentMeans()
        means.type_code = "58"  # SEPA credit transfer
        means.payee_account.iban = business.bank_iban.replace(" ", "")
        if business.bank_bic_swift:
            means.payee_institution.bic = business.bank_bic_swift.replace(" ", "")
        settlement.payment_means.add(means)
    terms = PaymentTerms()
    terms.description = "Zahlbar sofort ohne Abzug." if kind == 'invoice' else "Gutschrift zur Stornierung."
    terms.due = issue_date
    settlement.terms.add(terms)

    tax = ApplicableTradeTax()
    tax.calculated_amount = amounts.vat
    tax.basis_amount = amounts.net
    tax.type_code = "VAT"
    tax.category_code = amounts.category
    tax.rate_applicable_percent = amounts.rate
    if amounts.category == 'E':
        tax.exemption_reason = MARGIN_TEXT
    settlement.trade_tax.add(tax)

    total = settlement.monetary_summation
    total.line_total = amounts.net
    total.charge_total = Decimal("0.00")
    total.allowance_total = Decimal("0.00")
    total.tax_basis_total = amounts.net
    total.tax_total = (amounts.vat, "EUR")
    total.grand_total = amounts.gross
    total.due_amount = amounts.gross

    li = LineItem()
    li.document.line_id = "1"
    li.product.seller_assigned_id = str(vehicle.internal_id)
    li.product.name = vehicle_line_text(vehicle)
    li.agreement.net.amount = amounts.net
    li.delivery.billed_quantity = (Decimal("1.0000"), "C62")
    li.settlement.trade_tax.type_code = "VAT"
    li.settlement.trade_tax.category_code = amounts.category
    li.settlement.trade_tax.rate_applicable_percent = amounts.rate
    li.settlement.monetary_summation.total_amount = amounts.net
    doc.trade.items.add(li)

    return doc.serialize(schema="FACTUR-X_EN16931")


# =============================================================================
# PDF
# =============================================================================

def invoice_pdf(request, vehicle, number):
    """The Germany version of the invoice, as bytes, printing the given number.

    27 Nov 2026 (dealer documents): made from the business's document marked "is the invoice".
    For the first dealer that is the "code" document calling the private generator exactly as
    before (region='de', invoice_number=number); a business without one gets 'no_invoice_document'.
    """
    from .documents.service import DocumentError, invoice_pdf as document_invoice_pdf

    try:
        return document_invoice_pdf(request, vehicle, number)
    except DocumentError as exc:
        raise EInvoiceError(['no_invoice_document' if exc.code == 'no_invoice_document' else 'pdf_failed']) from exc


def cancellation_pdf(vehicle, number, issue_date, amounts, original, reason):
    """A plain one-page credit note that cancels an issued e-invoice (not one of the legal templates)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    from reportlab.pdfgen import canvas

    from .accounting_reports import fmt_eur, fmt_date

    business = vehicle.business
    buyer = vehicle.buyer
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    c.setTitle(f"Stornorechnung {number}")
    width, height = A4
    left, y = 2 * cm, height - 2.2 * cm

    c.setFont("Helvetica-Bold", 10)
    c.drawString(left, y, business.name)
    c.setFont("Helvetica", 9)
    c.drawString(left, y - 13, f"{business.address_street or ''} {business.address_street_number or ''}".strip())
    c.drawString(left, y - 25, f"{business.address_postal_code or ''} {business.address_city or ''}".strip())
    ids = " · ".join(p for p in [f"USt-IdNr. {business.ust_id_nr}" if business.ust_id_nr else "",
                                 f"Steuernummer {business.tax_id}" if business.tax_id else ""] if p)
    c.drawString(left, y - 37, ids)

    y -= 80
    c.setFont("Helvetica", 9)
    c.drawString(left, y, buyer.name)
    c.drawString(left, y - 12, f"{buyer.address_street} {buyer.address_street_number or ''}".strip())
    c.drawString(left, y - 24, f"{buyer.address_postal_code} {buyer.address_city.name if buyer.address_city else ''}".strip())

    y -= 60
    c.setFont("Helvetica-Bold", 14)
    c.drawString(left, y, "STORNORECHNUNG")
    c.setFont("Helvetica", 9)
    c.drawRightString(width - left, y, f"Nr. {number} · Datum {fmt_date(issue_date)}")
    y -= 18
    c.drawString(left, y, f"Storniert die Rechnung Nr. {original.number} vom {fmt_date(original.issue_date)} vollständig.")
    if reason:
        y -= 13
        c.drawString(left, y, f"Grund: {reason[:110]}")

    y -= 30
    c.setFont("Helvetica-Bold", 9)
    c.drawString(left, y, "Fahrzeug")
    c.setFont("Helvetica", 9)
    c.drawString(left + 3 * cm, y, vehicle_line_text(vehicle)[:95])

    rows = [("Netto", amounts.net)]
    if amounts.category == 'S':
        rows.append((f"zzgl. {amounts.rate.normalize():f} % MwSt.".replace(".", ","), amounts.vat))
    rows.append(("Gutschrift gesamt", amounts.gross))
    y -= 30
    for label, value in rows:
        c.setFont("Helvetica-Bold" if label.startswith("Gutschrift") else "Helvetica", 10)
        c.drawString(width - left - 9 * cm, y, label)
        c.drawRightString(width - left, y, f"-{fmt_eur(value)}")
        y -= 15
    if amounts.category == 'E':
        y -= 6
        c.setFont("Helvetica-Bold", 9)
        c.drawString(left, y, MARGIN_TEXT)

    c.setFont("Helvetica", 7.5)
    c.setFillGray(0.4)
    c.drawString(left, 1.5 * cm, f"{business.name} · {business.address_city or ''} · erstellt am {fmt_date(issue_date)}")
    c.save()
    return buffer.getvalue()


def with_draft_mark(pdf_bytes):
    """Puts a large "ENTWURF" across every page of a preview."""
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    mark = io.BytesIO()
    c = canvas.Canvas(mark, pagesize=A4)
    c.saveState()
    c.setFillColorRGB(0.85, 0.1, 0.1, alpha=0.18)
    c.translate(A4[0] / 2, A4[1] / 2)
    c.rotate(45)
    c.setFont("Helvetica-Bold", 90)
    c.drawCentredString(0, 0, "ENTWURF")
    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(0, -40, "Vorschau – keine gültige Rechnung")
    c.restoreState()
    c.save()
    mark_page = PdfReader(io.BytesIO(mark.getvalue())).pages[0]

    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(pdf_bytes)).pages:
        page.merge_page(mark_page)
        writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _attach(pdf_bytes, xml_bytes):
    """27 Nov 2026: adds the sRGB colour profile first (strict PDF/A-3), then the XML and the PDF/A-3 marker."""
    import logging
    from drafthorse.pdf import attach_xml
    from .pdfa import add_srgb_output_intent, check as pdfa_check, fonts_available

    result = attach_xml(add_srgb_output_intent(pdf_bytes), xml_bytes)
    if fonts_available():
        problems = pdfa_check(result)
        if problems:
            logging.getLogger(__name__).warning("E-invoice PDF/A-3 check reported: %s", problems)
    return result


def _invoice_pdf_strict(request, vehicle, number):
    """The invoice drawn with its fonts built into the file (pdfa.embedded_helvetica)."""
    from .pdfa import embedded_helvetica
    with embedded_helvetica():
        return invoice_pdf(request, vehicle, number)


# =============================================================================
# Actions
# =============================================================================

def preview(request, vehicle):
    """Draft PDF with "ENTWURF"; nothing is stored. Raises EInvoiceError with problem codes."""
    problems = [p for p in problems_for(vehicle) if p != 'already_issued']
    if problems:
        raise EInvoiceError(problems)
    number = vehicle.sale_invoice_number or "Rng-ENTWURF"
    # Building the XML also checks the data against the official schema before he confirms
    build_xml(vehicle, number, timezone.localdate(), amounts_for(vehicle))
    return with_draft_mark(_invoice_pdf_strict(request, vehicle, number))


def _next_free_number(business, wanted=None):
    if wanted and not EInvoice.objects.filter(business=business, number=wanted).exists():
        return wanted
    return Vehicle.next_sale_invoice_number(business)


def issue_invoice(request, vehicle):
    """Creates and stores the e-invoice. The car's own invoice number is used the first time."""
    problems = problems_for(vehicle)
    if problems:
        raise EInvoiceError(problems)
    business = vehicle.business
    with db_transaction.atomic():
        if not vehicle.sale_invoice_number:
            # An older car without a number gets one now; only this field is written
            vehicle.sale_invoice_number = Vehicle.next_sale_invoice_number(business)
            Vehicle.objects.filter(pk=vehicle.pk).update(sale_invoice_number=vehicle.sale_invoice_number)
        number = _next_free_number(business, vehicle.sale_invoice_number)
        issue_date = timezone.localdate()
        amounts = amounts_for(vehicle)
        xml = build_xml(vehicle, number, issue_date, amounts)
        pdf = _attach(_invoice_pdf_strict(request, vehicle, number), xml)
        return EInvoice.objects.create(
            business=business, vehicle=vehicle, kind='invoice', number=number, issue_date=issue_date,
            created_by=request.user, buyer_name=vehicle.buyer.name, tax_category=amounts.category,
            vat_rate=amounts.rate if amounts.category == 'S' else None,
            net_amount=amounts.net, vat_amount=amounts.vat, gross_amount=amounts.gross,
            pdf=pdf, sha256=hashlib.sha256(pdf).hexdigest(),
        )


def issue_cancellation(request, invoice, reason=""):
    """Cancels an issued e-invoice with a credit note for the same amounts and a new number."""
    if invoice.kind != 'invoice':
        raise EInvoiceError(['not_an_invoice'])
    if invoice.is_cancelled:
        raise EInvoiceError(['already_cancelled'])
    vehicle = invoice.vehicle
    with db_transaction.atomic():
        number = _next_free_number(invoice.business)
        issue_date = timezone.localdate()
        amounts = Amounts(invoice.tax_category, invoice.vat_rate or Decimal('0'),
                          invoice.net_amount, invoice.vat_amount, invoice.gross_amount)
        xml = build_xml(vehicle, number, issue_date, amounts, kind='cancellation', original=invoice)
        from .pdfa import embedded_helvetica
        with embedded_helvetica():
            credit_note = cancellation_pdf(vehicle, number, issue_date, amounts, invoice, reason)
        pdf = _attach(credit_note, xml)
        return EInvoice.objects.create(
            business=invoice.business, vehicle=vehicle, kind='cancellation', number=number,
            issue_date=issue_date, created_by=request.user, buyer_name=invoice.buyer_name,
            tax_category=invoice.tax_category, vat_rate=invoice.vat_rate,
            net_amount=invoice.net_amount, vat_amount=invoice.vat_amount, gross_amount=invoice.gross_amount,
            cancels=invoice, reason=reason[:500], pdf=pdf, sha256=hashlib.sha256(pdf).hexdigest(),
        )
