"""
The first dealer's setup as data (27 Nov 2026): the six existing documents as kind "code", and the
same buttons the "Generate Documents" window shows today.

    Buy:  Kaufvertrag (Ankauf)                       -> purchase contract
    Sale: Kaufvertrag (Verkauf)                      -> sales agreement + identity check
          Quittung / Rechnung                        -> receipt (the invoice) + identity check
          Verbindliche Bestellung                    -> binding order
    The sale contract is a document without a button (the link in the vehicles table uses it).

Names are the German labels the dealer sees today; they are the dealer's own data from now on.
The invoice is marked "is the invoice" (the e-invoice uses it) and "keep a saved copy". It still
takes the EU / outside EU answer, so the window keeps asking for this dealer.

Running it again changes nothing that is already right (documents are found by their code key,
buttons by side and name).
"""
import io

from django.db import transaction as db_transaction

from ..models import DocumentBrandKit, DocumentButton, DocumentButtonItem, DocumentField, DocumentTemplate
from . import service

DOCUMENTS = [
    # code key, name, side, order, is the invoice / keep a saved copy
    ('buy_contract', 'Kaufvertrag (Ankauf)', 'buy', 10, False),
    ('sale_agreement', 'Kaufvertrag (Verkauf)', 'sale', 20, False),
    ('identity_check', 'Identitätsprüfung', 'sale', 30, False),
    ('receipt', 'Quittung / Rechnung', 'sale', 40, True),
    ('binding_order', 'Verbindliche Bestellung', 'sale', 50, False),
    ('sale_contract', 'Kaufvertrag Verkauf (Tabelle)', 'sale', 60, False),
]

BUTTONS = [
    ('buy', 'Kaufvertrag (Ankauf)', 10, ['buy_contract']),
    ('sale', 'Kaufvertrag (Verkauf)', 20, ['sale_agreement', 'identity_check']),
    ('sale', 'Quittung / Rechnung', 30, ['receipt', 'identity_check']),
    ('sale', 'Verbindliche Bestellung', 40, ['binding_order']),
]


def setup_code_documents(business, user=None):
    """Create or correct the first dealer's documents and buttons. Returns a list of what changed."""
    changes = []
    with db_transaction.atomic():
        templates = {}
        for code_key, name, side, order, is_invoice in DOCUMENTS:
            template = DocumentTemplate.objects.filter(business=business, kind='code', code_key=code_key).first()
            wanted = {
                'name': name, 'side': side, 'sort_order': order, 'copies': 1, 'copy_labels': '',
                'party_type': None, 'region': None, 'tax_case': None,
                'is_invoice': is_invoice, 'keep_saved_copy': is_invoice, 'status': 'active',
            }
            if is_invoice:
                # Only one invoice per business: a different document marked as invoice loses the mark
                others = DocumentTemplate.objects.filter(business=business, is_invoice=True)
                if template is not None:
                    others = others.exclude(pk=template.pk)
                for other in others:
                    other.is_invoice = False
                    other.save(update_fields=['is_invoice', 'updated_at'])
                    changes.append(f"'{other.name}' is no longer the invoice")
            if template is None:
                template = DocumentTemplate.objects.create(
                    business=business, kind='code', code_key=code_key, created_by=user, updated_by=user, **wanted)
                changes.append(f"document '{name}' created")
            else:
                diff = [k for k, v in wanted.items() if getattr(template, k) != v]
                if diff:
                    for key in diff:
                        setattr(template, key, wanted[key])
                    template.updated_by = user
                    template.save()
                    changes.append(f"document '{name}' corrected ({', '.join(diff)})")
            templates[code_key] = template

        for side, name, order, keys in BUTTONS:
            button = DocumentButton.objects.filter(business=business, side=side, name=name).first()
            if button is None:
                button = DocumentButton.objects.create(business=business, side=side, name=name, sort_order=order)
                changes.append(f"button '{name}' created")
            elif button.sort_order != order:
                button.sort_order = order
                button.save(update_fields=['sort_order'])
                changes.append(f"button '{name}' order corrected")
            current = [item.template.code_key for item in button.items.select_related('template').order_by('sort_order', 'id')]
            if current != keys:
                button.items.all().delete()
                for position, key in enumerate(keys):
                    DocumentButtonItem.objects.create(button=button, template=templates[key], sort_order=position)
                changes.append(f"button '{name}' documents set")
    return changes


_STARTER_FIELDS = [
    ('Käufer Name', 'buyer.name', ''),
    ('Käufer Straße', 'buyer.street_and_number', ''),
    ('Käufer PLZ', 'buyer.postal_code', ''),
    ('Käufer Ort', 'buyer.city', ''),
    ('Fahrzeug Modell', 'car.full_name', ''),
    ('Fahrgestellnummer (FIN)', 'car.vin', ''),
    ('Erstzulassung', 'car.first_registration', 'short'),
    ('Kilometerstand', 'car.km', 'grouped'),
    ('Verkaufspreis', 'sale.price_gross', ''),
    ('Rechnungsnummer', 'sale.invoice_number', ''),
    ('Datum', 'sale.date', 'short'),
    ('Zusatzhinweis', 'prompt.text', ''),
]


def _build_diagnostic_test_pdf():
    """Unusable non-legal fillable PDF showing managers how fields & Prompt-at-Print boxes fill."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import mm
    from reportlab.pdfgen import canvas as rl_canvas

    buffer = io.BytesIO()
    width, height = A4
    c = rl_canvas.Canvas(buffer, pagesize=A4)
    c.setTitle("Testvorlage - Nicht für Verkauf")

    # Prominent non-contract warning banner + diagonal watermark
    c.setFillColor(colors.HexColor("#FEF2F2"))
    c.rect(20 * mm, height - 30 * mm, width - 40 * mm, 16 * mm, stroke=1, fill=1)
    c.setFillColor(colors.HexColor("#B91C1C"))
    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(width / 2, height - 20 * mm, "TESTVORLAGE - KEIN RECHTSGÜLTIGER VERTRAG")
    c.setFont("Helvetica", 8.5)
    c.drawCentredString(
        width / 2, height - 26 * mm,
        "Nur zur Prüfung der Feldbelegung. Vor dem Live-Einsatz eigene geprüfte PDF/Word-Vorlagen hochladen.",
    )

    c.setFillColor(colors.HexColor("#0F172A"))
    c.setFont("Helvetica-Bold", 14)
    c.drawString(20 * mm, height - 44 * mm, "Testblatt: Datenübernahme prüfen")

    rows = [
        ("Käufer Name", "Käufer Name", 62),
        ("Fahrzeug Modell", "Fahrzeug Modell", 78),
        ("Fahrgestellnummer (FIN)", "Fahrgestellnummer (FIN)", 94),
        ("Erstzulassung", "Erstzulassung", 110),
        ("Kilometerstand", "Kilometerstand", 126),
        ("Verkaufspreis (€)", "Verkaufspreis", 142),
        ("Datum", "Datum", 158),
        ("Freies Feld (Beim Drucken abfragen)", "Zusatzhinweis", 174),
    ]
    acro = c.acroForm
    for label, field_name, y_mm in rows:
        y_pt = height - y_mm * mm
        c.setFillColor(colors.HexColor("#334155"))
        c.setFont("Helvetica-Bold", 9)
        c.drawString(20 * mm, y_pt + 2, f"{label}:")
        acro.textfield(
            name=field_name,
            tooltip=field_name,
            x=85 * mm,
            y=y_pt - 3,
            width=105 * mm,
            height=18,
            borderWidth=0.5,
            borderColor=colors.HexColor("#CBD5E1"),
            fillColor=colors.HexColor("#F8FAFC"),
            fontName="Helvetica",
            fontSize=10,
        )

    c.saveState()
    c.setFillColorRGB(0.85, 0.1, 0.1, alpha=0.14)
    c.translate(width / 2, height / 2 - 40)
    c.rotate(38)
    c.setFont("Helvetica-Bold", 34)
    c.drawCentredString(0, 0, "NICHT FÜR VERKAUF")
    c.restoreState()
    c.save()
    return buffer.getvalue()


def seed_saas_starter_documents(business, user=None):
    """Provision Brand Kit, ready Brand-Kit Invoice, starter fields and diagnostic test sheet for new managers.

    Never overwrites or clones templates for businesses that already have documents.
    """
    created = []
    with db_transaction.atomic():
        _, kit_created = DocumentBrandKit.objects.get_or_create(
            business=business, defaults={'accent_color': '#1E293B', 'updated_by': user},
        )
        if kit_created:
            created.append('brand_kit')

        for name, source, fmt in _STARTER_FIELDS:
            if not DocumentField.objects.filter(business=business, name=name).exists():
                DocumentField.objects.create(business=business, name=name, source=source, format=fmt)

        if DocumentTemplate.objects.filter(business=business).exists():
            return created

        invoice = DocumentTemplate.objects.create(
            business=business, name='Rechnung', side='sale', kind='brand_kit_invoice',
            sort_order=10, is_invoice=True, keep_saved_copy=True, status='active',
            created_by=user, updated_by=user,
        )
        created.append('brand_kit_invoice')

        button = DocumentButton.objects.create(business=business, name='Rechnung', side='sale', sort_order=10)
        DocumentButtonItem.objects.create(button=button, template=invoice, sort_order=0)

        # Plainly unusable sample form (kept in draft so live sales only show real documents)
        test_tpl = DocumentTemplate.objects.create(
            business=business, name='Testvorlage (Nicht für Verkauf)', side='sale', kind='pdf_form',
            sort_order=90, status='draft', created_by=user, updated_by=user,
        )
        service.add_file(test_tpl, _build_diagnostic_test_pdf(), 'testvorlage.pdf', user)
        created.append('diagnostic_test_sheet')
    return created
