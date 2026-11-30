"""
Accounting exports for the tax adviser and the cash book overview (27 Nov 2026).

Three lists plus the cash book, each as data (for the screen), CSV (for the tax adviser's program)
and PDF (to read and print):

1. VAT overview of the bank rows: every row with tax rate, net, VAT and gross, and totals per rate.
2. Sales list: the cars sold in the period with invoice number, buyer, net, VAT and gross.
   VAT follows Vehicle.sale_price_net (only the margin is taxed when the car was bought without VAT).
3. Stock list: the cars bought on or before a date and not yet sold on that date, at buy price.
4. Cash book: the cash rows per day with a running balance from a typed start balance.

All money is Decimal. Typed amounts include VAT: net = gross / (1 + rate), VAT = gross - net.
These are generic report tables, not the legal documents in pdf_generators/.
"""
import csv
import io
import re
from collections import OrderedDict
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Q
from django.utils import timezone

from .models import Transaction, Vehicle, PaymentMethod, CashBookSettings

CENT = Decimal('0.01')
ZERO = Decimal('0.00')


# =============================================================================
# Formatting
# =============================================================================

def money(value):
    """Decimal rounded to cents (None stays None)."""
    if value is None:
        return None
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def fmt_eur(value):
    """German money text for the PDF: 1.234,56 €"""
    if value is None:
        return ""
    text = f"{money(value):,.2f}"  # 1,234.56
    return text.replace(",", "X").replace(".", ",").replace("X", ".") + " €"


def fmt_num(value):
    """German number for the CSV without thousands dots: 1234,56"""
    if value is None:
        return ""
    return f"{money(value):.2f}".replace(".", ",")


def fmt_date(value):
    return value.strftime("%d.%m.%Y") if value else ""


def fmt_rate(rate):
    """19.00 -> '19 %', 7.50 -> '7,5 %', None -> ''"""
    if rate is None:
        return ""
    text = f"{Decimal(rate).normalize():f}".replace(".", ",")
    return f"{text} %"


def split_gross(gross, rate):
    """(net, vat) inside a gross amount at a percentage rate. No rate or 0 % -> (gross, 0)."""
    gross = money(gross)
    if gross is None:
        return None, None
    if not rate:
        return gross, ZERO
    net = (gross / (1 + Decimal(rate) / 100)).quantize(CENT, rounding=ROUND_HALF_UP)
    return net, gross - net


def transaction_text(tx):
    parts = [p.strip() for p in (tx.from_or_to or "", tx.description or "") if p and p.strip()]
    return " – ".join(parts)


def transaction_category(tx):
    cat = tx.category_fk.name if tx.category_fk_id else (tx.get_category_display() if tx.category else "")
    sub = tx.subcategory_fk.name if tx.subcategory_fk_id else (tx.subcategory or "")
    if cat and sub:
        return f"{cat} / {sub}"
    return cat


def vehicle_name(vehicle):
    return str(vehicle) if vehicle else ""


# =============================================================================
# 1. VAT overview of the bank rows
# =============================================================================

def vat_report_data(business, date_from, date_to):
    from .transaction_api import euro_rows_only

    base = Transaction.objects.filter(business=business, date__gte=date_from, date__lte=date_to)
    active = base.exclude(status='inactive')
    euro = euro_rows_only(active)
    other_currency_count = active.count() - euro.count()

    rows_in, rows_out = [], []
    totals = {}  # rate key -> sums; None = no rate typed in

    qs = euro.exclude(amount__isnull=True).exclude(amount=0).select_related(
        'category_fk', 'subcategory_fk', 'vehicle', 'vehicle__make', 'vehicle__model', 'vehicle__body_type'
    ).order_by('date', 'internal_id')

    for tx in qs:
        rate = Decimal(tx.tax) if tx.tax is not None else None
        net, vat = split_gross(tx.amount, rate)
        row = {
            'date': tx.date,
            'internal_id': tx.internal_id,
            'text': transaction_text(tx),
            'category': transaction_category(tx),
            'vehicle': vehicle_name(tx.vehicle),
            'rate': rate,
            'net': net,
            'vat': vat,
            'gross': money(tx.amount),
            'needs_review': tx.status == 'review_required',
        }
        key = rate.normalize() if rate is not None else None
        bucket = totals.setdefault(key, {
            'rate': rate, 'in_net': ZERO, 'in_vat': ZERO, 'in_gross': ZERO,
            'out_net': ZERO, 'out_vat': ZERO, 'out_gross': ZERO, 'count': 0,
        })
        bucket['count'] += 1
        side = 'in' if row['gross'] > 0 else 'out'
        bucket[f'{side}_net'] += net
        bucket[f'{side}_vat'] += vat
        bucket[f'{side}_gross'] += row['gross']
        (rows_in if side == 'in' else rows_out).append(row)

    # Rates in order, rows without a rate last
    rate_totals = [totals[k] for k in sorted((k for k in totals if k is not None))]
    if None in totals:
        rate_totals.append(totals[None])

    def total(field):
        return sum((b[field] for b in rate_totals), ZERO)

    grand = {f: total(f) for f in ('in_net', 'in_vat', 'in_gross', 'out_net', 'out_vat', 'out_gross')}
    # VAT received minus VAT paid; money out is negative, so its VAT is negative too
    grand['vat_balance'] = grand['in_vat'] + grand['out_vat']

    return {
        'date_from': date_from,
        'date_to': date_to,
        'rows_in': rows_in,
        'rows_out': rows_out,
        'rate_totals': rate_totals,
        'grand': grand,
        'no_rate_count': totals[None]['count'] if None in totals else 0,
        'review_count': sum(1 for r in rows_in + rows_out if r['needs_review']),
        'other_currency_count': other_currency_count,
    }


VAT_CSV_HEADER = ['Datum', 'Nr.', 'Text', 'Kategorie', 'Fahrzeug', 'Steuersatz', 'Netto', 'MwSt.', 'Brutto', 'Geprüft']


def vat_report_csv(data):
    ordered = sorted(data['rows_in'] + data['rows_out'], key=lambda r: (r['date'], r['internal_id'] or 0))
    rows = [[
        fmt_date(r['date']), r['internal_id'] or "", r['text'], r['category'], r['vehicle'],
        fmt_rate(r['rate']) if r['rate'] is not None else "kein Satz",
        fmt_num(r['net']), fmt_num(r['vat']), fmt_num(r['gross']),
        "nein" if r['needs_review'] else "ja",
    ] for r in ordered]
    return to_csv(VAT_CSV_HEADER, rows)


# =============================================================================
# 2. Sales list
# =============================================================================

def sale_tax_label(vehicle):
    tax = vehicle.sale_tax
    if not tax or tax.is_no_tax or not tax.percentage:
        return "ohne MwSt."
    if vehicle.buy_price is not None and vehicle.buy_has_no_vat:
        return f"Marge {fmt_rate(tax.percentage)}"
    return fmt_rate(tax.percentage)


def _invoice_sort_key(row):
    digits = re.findall(r'\d+', row['invoice_number'] or "")
    return (0, int(digits[-1])) if digits else (1, 0)


def sales_list_data(business, date_from, date_to):
    sold = Vehicle.objects.filter(business=business, status='sold')
    qs = sold.filter(sale_date__gte=date_from, sale_date__lte=date_to).select_related(
        'make', 'model', 'body_type', 'buyer', 'sale_tax', 'buy_tax'
    )
    rows = []
    for v in qs:
        rows.append({
            'invoice_number': v.sale_invoice_number or "",
            'sale_date': v.sale_date,
            'internal_id': v.internal_id,
            'buyer': v.buyer.name if v.buyer else "",
            'vehicle': vehicle_name(v),
            'vin': v.chassis_number or "",
            'tax_label': sale_tax_label(v),
            'net': money(v.sale_price_net),
            'vat': money(v.sale_price_taxes),
            'gross': money(v.sale_price),
        })
    rows.sort(key=lambda r: (_invoice_sort_key(r), r['sale_date']))

    def total(field):
        return sum((r[field] or ZERO for r in rows), ZERO)

    margin_vat = sum((r['vat'] or ZERO for r in rows if r['tax_label'].startswith("Marge")), ZERO)
    return {
        'date_from': date_from,
        'date_to': date_to,
        'rows': rows,
        'totals': {'net': total('net'), 'vat': total('vat'), 'gross': total('gross'),
                   'margin_vat': margin_vat, 'regular_vat': total('vat') - margin_vat},
        'missing_date_count': sold.filter(sale_date__isnull=True).count(),
        'missing_price_count': sum(1 for r in rows if r['gross'] is None),
        'missing_invoice_count': sum(1 for r in rows if not r['invoice_number']),
    }


SALES_CSV_HEADER = ['Rechnungsnr.', 'Verkaufsdatum', 'Fahrzeug-Nr.', 'Käufer', 'Fahrzeug', 'FIN', 'Steuer', 'Netto', 'MwSt.', 'Brutto']


def sales_list_csv(data):
    rows = [[
        r['invoice_number'], fmt_date(r['sale_date']), r['internal_id'] or "", r['buyer'], r['vehicle'], r['vin'],
        r['tax_label'], fmt_num(r['net']), fmt_num(r['vat']), fmt_num(r['gross']),
    ] for r in data['rows']]
    return to_csv(SALES_CSV_HEADER, rows)


# =============================================================================
# 3. Stock list on a date
# =============================================================================

def stock_list_data(business, on_date):
    cars = Vehicle.objects.filter(business=business).exclude(status='inactive')
    in_stock = cars.filter(buy_date__lte=on_date).filter(
        Q(sale_date__gt=on_date) | (Q(sale_date__isnull=True) & ~Q(status='sold'))
    ).select_related('make', 'model', 'body_type', 'buy_tax').order_by('buy_date', 'internal_id')

    rows = []
    for v in in_stock:
        net = money(v.buy_price_net)
        gross = money(v.buy_price)
        rows.append({
            'internal_id': v.internal_id,
            'vehicle': vehicle_name(v),
            'vin': v.chassis_number or "",
            'buy_date': v.buy_date,
            'days': (on_date - v.buy_date).days,
            'net': net,
            'vat': (gross - net) if gross is not None and net is not None else None,
            'gross': gross,
        })

    def total(field):
        return sum((r[field] or ZERO for r in rows), ZERO)

    return {
        'on_date': on_date,
        'rows': rows,
        'totals': {'net': total('net'), 'vat': total('vat'), 'gross': total('gross')},
        'missing_buy_date_count': cars.filter(buy_date__isnull=True).count(),
        'sold_without_date_count': cars.filter(status='sold', sale_date__isnull=True, buy_date__lte=on_date).count(),
        'missing_price_count': sum(1 for r in rows if r['gross'] is None),
    }


STOCK_CSV_HEADER = ['Fahrzeug-Nr.', 'Fahrzeug', 'FIN', 'Kaufdatum', 'Tage im Bestand', 'Einkauf netto', 'MwSt.', 'Einkauf brutto']


def stock_list_csv(data):
    rows = [[
        r['internal_id'] or "", r['vehicle'], r['vin'], fmt_date(r['buy_date']), r['days'],
        fmt_num(r['net']), fmt_num(r['vat']), fmt_num(r['gross']),
    ] for r in data['rows']]
    return to_csv(STOCK_CSV_HEADER, rows)


# =============================================================================
# 4. Cash book overview
# =============================================================================

CASH_NAME_PATTERN = r'^(bar|cash|kasse)'  # 'Barzahlung', 'Cash', 'Kasse'; not 'Sparkasse'


def get_cash_book_settings(business):
    settings = CashBookSettings.objects.filter(business=business).select_related('cash_payment_method').first()
    return settings


def resolve_cash_method(business, settings):
    """The payment method that means cash: the one picked on the cash book page, else a guess by name."""
    if settings and settings.cash_payment_method_id:
        return settings.cash_payment_method, False
    guess = PaymentMethod.objects.filter(
        business=business, is_active=True, name__iregex=CASH_NAME_PATTERN
    ).order_by('id').first()
    return guess, guess is not None


def cash_rows(business, method):
    """Active euro bank rows paid in cash. Older imports keep the method as text, so match that too."""
    from .transaction_api import euro_rows_only

    text_names = ['cash']
    match = Q()
    if method:
        match |= Q(payment_method=method)
        text_names.append(method.name)
    text_match = Q()
    for name in text_names:
        text_match |= Q(method__iexact=name)
    match |= Q(payment_method__isnull=True) & text_match
    qs = Transaction.objects.filter(business=business, date__isnull=False, amount__isnull=False).exclude(status='inactive')
    return euro_rows_only(qs).filter(match)


def _sum_amounts(qs):
    return sum((money(t.amount) for t in qs), ZERO)


def cash_book_data(business, date_from, date_to):
    settings = get_cash_book_settings(business)
    method, guessed = resolve_cash_method(business, settings)
    rows_qs = cash_rows(business, method)

    opening_balance = settings.opening_balance if settings else None
    opening_date = settings.opening_date if settings else None
    opening_missing = opening_balance is None or opening_date is None

    if opening_missing:
        start_balance = ZERO
    elif date_from >= opening_date:
        start_balance = money(opening_balance) + _sum_amounts(rows_qs.filter(date__gte=opening_date, date__lt=date_from))
    else:
        start_balance = money(opening_balance) - _sum_amounts(rows_qs.filter(date__gte=date_from, date__lt=opening_date))

    period = rows_qs.filter(date__gte=date_from, date__lte=date_to).select_related(
        'category_fk', 'subcategory_fk'
    ).order_by('date', 'internal_id')

    days = OrderedDict()
    balance = start_balance
    total_in = total_out = ZERO
    for tx in period:
        amount = money(tx.amount)
        day = days.setdefault(tx.date, {'date': tx.date, 'rows': [], 'cash_in': ZERO, 'cash_out': ZERO})
        balance += amount
        if amount > 0:
            day['cash_in'] += amount
            total_in += amount
        else:
            day['cash_out'] += -amount
            total_out += -amount
        day['rows'].append({
            'internal_id': tx.internal_id,
            'text': transaction_text(tx),
            'category': transaction_category(tx),
            'amount': amount,
            'balance': balance,
            'needs_review': tx.status == 'review_required',
        })
        day['end_balance'] = balance

    day_list = list(days.values())
    return {
        'date_from': date_from,
        'date_to': date_to,
        'cash_payment_method': {'id': method.id, 'name': method.name} if method else None,
        'cash_payment_method_guessed': guessed,
        'opening_balance': money(opening_balance),
        'opening_date': opening_date,
        'opening_missing': opening_missing,
        'start_balance': start_balance,
        'total_in': total_in,
        'total_out': total_out,
        'end_balance': balance,
        'negative_days': sum(1 for d in day_list if d['end_balance'] < 0),
        'days': day_list,
    }


CASH_CSV_HEADER = ['Datum', 'Nr.', 'Text', 'Kategorie', 'Einnahme', 'Ausgabe', 'Bestand']


def cash_book_csv(data):
    rows = [['', '', 'Anfangsbestand', '', '', '', fmt_num(data['start_balance'])]]
    for day in data['days']:
        for r in day['rows']:
            rows.append([
                fmt_date(day['date']), r['internal_id'] or "", r['text'], r['category'],
                fmt_num(r['amount']) if r['amount'] > 0 else "",
                fmt_num(-r['amount']) if r['amount'] < 0 else "",
                fmt_num(r['balance']),
            ])
    rows.append(['', '', 'Endbestand', '', fmt_num(data['total_in']), fmt_num(data['total_out']), fmt_num(data['end_balance'])])
    return to_csv(CASH_CSV_HEADER, rows)


# =============================================================================
# CSV and PDF output
# =============================================================================

FORMULA_START = ('=', '+', '-', '@', '\t', '\r')
CSV_NUMBER = re.compile(r'^[-+]?\d+(,\d+)?$')


def csv_safe(value):
    """27 Nov 2026: text starting with = + - @ would run as a formula in Excel (a bank text could do that).
    Such text gets a leading apostrophe; plain numbers like -1234,56 stay numbers."""
    if isinstance(value, str) and value.startswith(FORMULA_START) and not CSV_NUMBER.match(value):
        return "'" + value
    return value


def to_csv(header, rows):
    """Semicolon CSV with a byte order mark, so German Excel opens it with the right columns and umlauts."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=';', quoting=csv.QUOTE_MINIMAL, lineterminator='\r\n')
    writer.writerow(header)
    writer.writerows([csv_safe(cell) for cell in row] for row in rows)
    return buffer.getvalue().encode('utf-8-sig')


def period_text(date_from, date_to):
    return f"{fmt_date(date_from)} – {fmt_date(date_to)}"


def _pdf_doc(buffer, title):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.units import cm
    from reportlab.platypus import SimpleDocTemplate

    return SimpleDocTemplate(
        buffer, pagesize=landscape(A4), title=title,
        leftMargin=1.2 * cm, rightMargin=1.2 * cm, topMargin=1.2 * cm, bottomMargin=1.4 * cm,
    )


def _styles():
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

    base = getSampleStyleSheet()
    return {
        'title': ParagraphStyle('t', parent=base['Heading1'], fontName='Helvetica-Bold', fontSize=14, spaceAfter=2),
        'sub': ParagraphStyle('s', parent=base['Normal'], fontName='Helvetica', fontSize=8.5, textColor='#555555'),
        'h2': ParagraphStyle('h', parent=base['Heading2'], fontName='Helvetica-Bold', fontSize=10.5, spaceBefore=8, spaceAfter=4),
        'cell': ParagraphStyle('c', parent=base['Normal'], fontName='Helvetica', fontSize=7.5, leading=9),
        'note': ParagraphStyle('n', parent=base['Normal'], fontName='Helvetica', fontSize=8, leading=10, textColor='#333333'),
        'warn': ParagraphStyle('w', parent=base['Normal'], fontName='Helvetica-Bold', fontSize=8, leading=10, textColor='#B45309'),
    }


def _esc(text):
    return (str(text) if text is not None else "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _header(business, title, subtitle, styles):
    from reportlab.platypus import Paragraph, Spacer

    address = ", ".join(p for p in [
        " ".join(p for p in [business.address_street or "", business.address_street_number or ""] if p),
        " ".join(p for p in [business.address_postal_code or "", business.address_city or ""] if p),
    ] if p)
    created = timezone.localdate().strftime("%d.%m.%Y")
    line = " · ".join(p for p in [_esc(business.name), _esc(address), f"erstellt am {created}"] if p)
    return [Paragraph(_esc(title), styles['title']), Paragraph(_esc(subtitle), styles['sub']),
            Paragraph(line, styles['sub']), Spacer(1, 8)]


def _table(header, rows, col_widths, numeric_cols, styles, total_rows=0, highlight=None):
    """A dense table. Text cells wrap; the last `total_rows` rows are bold."""
    from reportlab.lib import colors
    from reportlab.platypus import Paragraph, Table, TableStyle

    data = [header]
    for row in rows:
        data.append([
            cell if i in numeric_cols else Paragraph(_esc(cell), styles['cell'])
            for i, cell in enumerate(row)
        ])
    table = Table(data, colWidths=col_widths, repeatRows=1)
    commands = [
        ('FONT', (0, 0), (-1, 0), 'Helvetica-Bold', 7.5),
        ('FONT', (0, 1), (-1, -1), 'Helvetica', 7.5),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#EEF2F7')),
        ('LINEBELOW', (0, 0), (-1, 0), 0.6, colors.HexColor('#94A3B8')),
        ('LINEBELOW', (0, 1), (-1, -1), 0.25, colors.HexColor('#E2E8F0')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('TOPPADDING', (0, 0), (-1, -1), 2),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]
    for col in numeric_cols:
        commands.append(('ALIGN', (col, 0), (col, -1), 'RIGHT'))
    if total_rows:
        commands += [
            ('FONT', (0, -total_rows), (-1, -1), 'Helvetica-Bold', 7.5),
            ('LINEABOVE', (0, -total_rows), (-1, -total_rows), 0.8, colors.HexColor('#475569')),
            ('BACKGROUND', (0, -total_rows), (-1, -1), colors.HexColor('#F8FAFC')),
        ]
    for row_index in (highlight or []):
        commands.append(('TEXTCOLOR', (0, row_index + 1), (-1, row_index + 1), colors.HexColor('#B91C1C')))
    table.setStyle(TableStyle(commands))
    return table


def _page_number(canvas, doc):
    from reportlab.lib.units import cm

    canvas.saveState()
    canvas.setFont('Helvetica', 7)
    canvas.setFillGray(0.45)
    canvas.drawRightString(doc.pagesize[0] - 1.2 * cm, 0.7 * cm, f"Seite {doc.page}")
    canvas.drawString(1.2 * cm, 0.7 * cm, doc.title)
    canvas.restoreState()


def _build(title, story):
    buffer = io.BytesIO()
    doc = _pdf_doc(buffer, title)
    doc.build(story, onFirstPage=_page_number, onLaterPages=_page_number)
    buffer.seek(0)
    return buffer


def _notes(lines, styles):
    from reportlab.platypus import Paragraph, Spacer

    out = [Spacer(1, 6)]
    for text, warn in lines:
        out.append(Paragraph(_esc(text), styles['warn' if warn else 'note']))
    return out


def vat_report_pdf(business, data):
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph

    s = _styles()
    title = "Umsatzsteuer-Übersicht (Bankbuchungen)"
    story = _header(business, title, f"Zeitraum {period_text(data['date_from'], data['date_to'])}", s)

    # Totals per rate first: that is the page the tax adviser needs
    story.append(Paragraph("Summen je Steuersatz", s['h2']))
    rate_rows = []
    for b in data['rate_totals']:
        rate_rows.append([
            fmt_rate(b['rate']) if b['rate'] is not None else "kein Satz eingetragen", str(b['count']),
            fmt_eur(b['in_net']), fmt_eur(b['in_vat']), fmt_eur(b['in_gross']),
            fmt_eur(-b['out_net']), fmt_eur(-b['out_vat']), fmt_eur(-b['out_gross']),
        ])
    g = data['grand']
    rate_rows.append(["Summe", str(len(data['rows_in']) + len(data['rows_out'])),
                      fmt_eur(g['in_net']), fmt_eur(g['in_vat']), fmt_eur(g['in_gross']),
                      fmt_eur(-g['out_net']), fmt_eur(-g['out_vat']), fmt_eur(-g['out_gross'])])
    story.append(_table(
        ["Steuersatz", "Zeilen", "Einnahmen netto", "MwSt. erhalten", "Einnahmen brutto",
         "Ausgaben netto", "MwSt. bezahlt", "Ausgaben brutto"],
        rate_rows, [4.2 * cm, 1.4 * cm] + [3.5 * cm] * 6, set(range(1, 8)), s, total_rows=1,
    ))
    story.append(Paragraph(
        f"MwSt. erhalten minus MwSt. bezahlt: <b>{fmt_eur(g['vat_balance'])}</b>", s['note']))

    notes = [("MwSt. je Zeile aus dem eingetragenen Steuersatz berechnet; die Beträge enthalten die MwSt.", False),
             ("Autos, die ohne MwSt. gekauft wurden: Beim Verkauf zählt nur die MwSt. auf die Marge. "
              "Die richtige MwSt. dieser Verkäufe steht in der Verkaufsliste, nicht in dieser Übersicht.", False)]
    if data['no_rate_count']:
        notes.append((f"{data['no_rate_count']} Zeilen haben keinen Steuersatz. Bitte in den Transaktionen nachtragen; "
                      "bis dahin zählen sie nur brutto.", True))
    if data['review_count']:
        notes.append((f"{data['review_count']} Zeilen sind noch nicht geprüft.", True))
    if data['other_currency_count']:
        notes.append((f"{data['other_currency_count']} Zeilen in anderer Währung sind nicht enthalten.", True))
    story += _notes(notes, s)

    widths = [1.9 * cm, 1.2 * cm, 9.0 * cm, 4.4 * cm, 1.8 * cm, 2.6 * cm, 2.3 * cm, 2.6 * cm]
    header = ["Datum", "Nr.", "Text", "Kategorie", "Satz", "Netto", "MwSt.", "Brutto"]
    for label, rows, sign in (("Einnahmen", data['rows_in'], 1), ("Ausgaben", data['rows_out'], -1)):
        story.append(Paragraph(f"{label} ({len(rows)})", s['h2']))
        if not rows:
            story.append(Paragraph("Keine Zeilen.", s['note']))
            continue
        body = [[
            fmt_date(r['date']), str(r['internal_id'] or ""), r['text'], r['category'],
            fmt_rate(r['rate']) if r['rate'] is not None else "–",
            fmt_eur(sign * r['net']), fmt_eur(sign * r['vat']), fmt_eur(sign * r['gross']),
        ] for r in rows]
        body.append(["", "", "Summe", "", "",
                     fmt_eur(sum((sign * r['net'] for r in rows), ZERO)),
                     fmt_eur(sum((sign * r['vat'] for r in rows), ZERO)),
                     fmt_eur(sum((sign * r['gross'] for r in rows), ZERO))])
        story.append(_table(header, body, widths, {1, 4, 5, 6, 7}, s, total_rows=1))
    return _build(title, story)


def sales_list_pdf(business, data):
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph

    s = _styles()
    title = "Verkaufsliste"
    story = _header(business, title, f"Verkaufsdatum {period_text(data['date_from'], data['date_to'])} · "
                                     f"{len(data['rows'])} Fahrzeuge", s)
    t = data['totals']
    body = [[
        r['invoice_number'] or "–", fmt_date(r['sale_date']), r['buyer'], r['vehicle'], r['vin'], r['tax_label'],
        fmt_eur(r['net']), fmt_eur(r['vat']), fmt_eur(r['gross']),
    ] for r in data['rows']]
    body.append(["Summe", "", "", "", "", "", fmt_eur(t['net']), fmt_eur(t['vat']), fmt_eur(t['gross'])])
    story.append(_table(
        ["Rechnungsnr.", "Datum", "Käufer", "Fahrzeug", "FIN", "Steuer", "Netto", "MwSt.", "Brutto"],
        body, [2.4 * cm, 1.9 * cm, 4.4 * cm, 5.0 * cm, 3.4 * cm, 2.2 * cm, 2.6 * cm, 2.3 * cm, 2.6 * cm],
        {6, 7, 8}, s, total_rows=1,
    ))
    notes = [(f"Davon MwSt. normal: {fmt_eur(t['regular_vat'])} · MwSt. auf die Marge: {fmt_eur(t['margin_vat'])}", False),
             ("„Marge“: Auto ohne MwSt. gekauft; MwSt. nur auf Verkaufspreis minus Einkaufspreis, bei Verlust 0.", False)]
    if data['missing_date_count']:
        notes.append((f"{data['missing_date_count']} verkaufte Fahrzeuge haben kein Verkaufsdatum und fehlen in dieser Liste.", True))
    if data['missing_invoice_count']:
        notes.append((f"{data['missing_invoice_count']} Fahrzeuge in dieser Liste haben keine Rechnungsnummer.", True))
    if data['missing_price_count']:
        notes.append((f"{data['missing_price_count']} Fahrzeuge in dieser Liste haben keinen Verkaufspreis.", True))
    story += _notes(notes, s)
    return _build(title, story)


def stock_list_pdf(business, data):
    from reportlab.lib.units import cm

    s = _styles()
    title = "Bestandsliste"
    story = _header(business, title, f"Bestand am {fmt_date(data['on_date'])} · {len(data['rows'])} Fahrzeuge", s)
    t = data['totals']
    body = [[
        str(r['internal_id'] or ""), r['vehicle'], r['vin'], fmt_date(r['buy_date']), str(r['days']),
        fmt_eur(r['net']), fmt_eur(r['vat']), fmt_eur(r['gross']),
    ] for r in data['rows']]
    body.append(["", "Summe", "", "", "", fmt_eur(t['net']), fmt_eur(t['vat']), fmt_eur(t['gross'])])
    story.append(_table(
        ["Nr.", "Fahrzeug", "FIN", "Kaufdatum", "Tage", "Einkauf netto", "MwSt.", "Einkauf brutto"],
        body, [1.3 * cm, 7.6 * cm, 4.0 * cm, 2.2 * cm, 1.4 * cm, 3.2 * cm, 2.8 * cm, 3.2 * cm],
        {0, 4, 5, 6, 7}, s, total_rows=1,
    ))
    notes = [(f"Im Bestand: gekauft bis zum {fmt_date(data['on_date'])} und an diesem Tag noch nicht verkauft.", False)]
    if data['missing_buy_date_count']:
        notes.append((f"{data['missing_buy_date_count']} Fahrzeuge haben kein Kaufdatum und fehlen in dieser Liste.", True))
    if data['sold_without_date_count']:
        notes.append((f"{data['sold_without_date_count']} verkaufte Fahrzeuge haben kein Verkaufsdatum und fehlen in dieser Liste.", True))
    if data['missing_price_count']:
        notes.append((f"{data['missing_price_count']} Fahrzeuge in dieser Liste haben keinen Einkaufspreis.", True))
    story += _notes(notes, s)
    return _build(title, story)


def cash_book_pdf(business, data):
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph

    s = _styles()
    title = "Kassenbuch (Übersicht)"
    method = data['cash_payment_method']['name'] if data['cash_payment_method'] else "–"
    story = _header(business, title, f"Zeitraum {period_text(data['date_from'], data['date_to'])} · "
                                     f"Zahlungsart: {method}", s)
    body = [["", "", "Anfangsbestand", "", "", "", fmt_eur(data['start_balance'])]]
    negative = []
    for day in data['days']:
        for r in day['rows']:
            body.append([
                fmt_date(day['date']), str(r['internal_id'] or ""), r['text'], r['category'],
                fmt_eur(r['amount']) if r['amount'] > 0 else "",
                fmt_eur(-r['amount']) if r['amount'] < 0 else "",
                fmt_eur(r['balance']),
            ])
            if r['balance'] < 0:
                negative.append(len(body) - 1)
    body.append(["", "", "Endbestand", "", fmt_eur(data['total_in']), fmt_eur(data['total_out']), fmt_eur(data['end_balance'])])
    story.append(_table(
        ["Datum", "Nr.", "Text", "Kategorie", "Einnahme", "Ausgabe", "Bestand"],
        body, [2.0 * cm, 1.2 * cm, 10.5 * cm, 4.6 * cm, 2.7 * cm, 2.7 * cm, 2.9 * cm],
        {1, 4, 5, 6}, s, total_rows=1, highlight=negative,
    ))
    notes = [("Übersicht aus den Bankzeilen mit dieser Zahlungsart. Kein unveränderbares Kassenbuch im Sinne der GoBD.", False)]
    if data['opening_missing']:
        notes.append(("Kein Anfangsbestand eingetragen: der Bestand beginnt bei 0.", True))
    if data['negative_days']:
        notes.append((f"An {data['negative_days']} Tagen ist die Kasse im Minus. Fehlt eine Einnahme?", True))
    story += _notes(notes, s)
    return _build(title, story)
