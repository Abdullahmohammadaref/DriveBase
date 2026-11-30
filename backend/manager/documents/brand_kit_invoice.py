"""
Shared Brand-Kit invoice engine (ReportLab Platypus + strict PDF/A-3).

Renders a clean, flowable German vehicle sales invoice for any SaaS tenant without per-dealer
Python code. Reads dealer identity and bank details from Business, branding from DocumentBrandKit,
and VAT/margin figures aligned with einvoice.amounts_for() so visual PDFs match ZUGFeRD EN 16931 XML.
"""
import hashlib
import io
import json
import re
from decimal import Decimal

from django.utils import timezone

from ..accounting_reports import fmt_date, fmt_eur
from ..einvoice import MARGIN_TEXT, amounts_for
from ..models import DocumentBrandKit
from ..pdf_helpers import get_vehicle_display_name
from ..pdfa import embedded_helvetica
from . import pdf_forms
from .values import _logo_path
from .words import amount_in_words

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
DEFAULT_ACCENT = "#1E293B"
LETTERHEAD_MAX_BYTES = 5 * 1024 * 1024

# Source keys declaring which car/sale/region info must exist before rendering
REQUIRED_SOURCES = (
    "sale.price_gross",
    "sale.date",
    "sale.payment_method",
    "buyer.name",
    "flag.region_germany",
)


def brand_kit_for(business):
    """Return existing DocumentBrandKit or an unsaved default instance (never mutates DB on read)."""
    kit = DocumentBrandKit.objects.filter(business=business).first()
    if kit is not None:
        return kit
    return DocumentBrandKit(business=business, accent_color=DEFAULT_ACCENT, footer_text="")


def brand_kit_fingerprint(business):
    """Deterministic hash of business invoice identity and Brand-Kit config."""
    kit = brand_kit_for(business)
    payload = json.dumps({
        "name": business.name or "",
        "street": f"{business.address_street or ''} {business.address_street_number or ''}".strip(),
        "postal": business.address_postal_code or "",
        "city": business.address_city or "",
        "country": business.address_country or "",
        "phone": business.telephone_number or "",
        "fax": business.fax_number or "",
        "email": business.email or "",
        "tax_id": business.tax_id or "",
        "ust_id": business.ust_id_nr or "",
        "director": business.managing_director or "",
        "court": business.court_district or "",
        "reg": business.court_registration_number or "",
        "bank": business.bank_name or "",
        "iban": business.bank_iban or "",
        "bic": business.bank_bic_swift or "",
        "logo": str(getattr(business, "logo", "") or ""),
        "accent_color": kit.accent_color or DEFAULT_ACCENT,
        "footer_text": kit.footer_text or "",
        "letterhead_sha256": kit.letterhead_sha256 or "",
        "use_physical_stationery": bool(kit.use_physical_stationery),
    }, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def validate_accent_color(value):
    text = (value or "").strip()
    if not text:
        return DEFAULT_ACCENT
    if not HEX_COLOR_RE.match(text):
        raise ValueError("bad_color")
    return text.upper()


def clean_letterhead_upload(data, file_name=""):
    """Validate and sanitize uploaded letterhead (PDF or PNG/JPEG).

    Images are re-encoded with Pillow (security rule B7) so no embedded payload survives and so
    ReportLab can embed them cleanly inside PDF/A-3 e-invoices. Single-page PDFs have scripts
    stripped and are overlaid on normal invoice prints.
    Returns (clean_bytes, mime_type, sha256_hex).
    """
    if not data:
        raise ValueError("empty")
    if len(data) > LETTERHEAD_MAX_BYTES:
        raise ValueError("too_big")
    if data.lstrip()[:5] == b"%PDF-":
        clean, _ = pdf_forms.check_upload(data, file_name)
        if pdf_forms.page_count(clean) < 1:
            raise ValueError("unreadable")
        return clean, "application/pdf", hashlib.sha256(clean).hexdigest()

    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as img:
            fmt = (img.format or "").upper()
            if fmt not in ("PNG", "JPEG", "JPG", "WEBP"):
                raise ValueError("bad_letterhead_type")
            out = io.BytesIO()
            if img.mode in ("RGBA", "LA") or (fmt == "PNG" and "transparency" in img.info):
                img.convert("RGBA").save(out, format="PNG")
                mime = "image/png"
            else:
                img.convert("RGB").save(out, format="JPEG", quality=92)
                mime = "image/jpeg"
            clean = out.getvalue()
            return clean, mime, hashlib.sha256(clean).hexdigest()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("bad_letterhead_type") from exc


def _hex_to_color(hex_value):
    from reportlab.lib import colors

    clean = hex_value if HEX_COLOR_RE.match(hex_value or "") else DEFAULT_ACCENT
    return colors.HexColor(clean)


def _xml_escape(text):
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _tax_notice(situation, amounts):
    """German statutory invoice tax notice matching vehicle region and tax state."""
    if amounts.category == "S":
        return ""
    if situation.region == "eu":
        if situation.party_type == "company":
            return (
                "NETTO-EXPORT-PREIS · Steuerfreie innergemeinschaftliche Lieferung gem. "
                "§ 4 Nr. 1b i.V.m. § 6a UStG."
            )
        return MARGIN_TEXT
    if situation.region == "outside_eu":
        return (
            "NETTO-EXPORT-PREIS · Steuerfreie Ausfuhrlieferung gem. "
            "§ 4 Nr. 1a i.V.m. § 6 UStG."
        )
    return (
        f"{MARGIN_TEXT} · Differenzbesteuerung, kein gesonderter Umsatzsteuerausweis."
    )


def _join_parts(sep, parts):
    return sep.join(str(p).strip() for p in parts if p not in (None, "") and str(p).strip())


def _business_footer_lines(business, kit):
    lines = []
    if (kit.footer_text or "").strip():
        lines.extend(line.strip() for line in kit.footer_text.splitlines() if line.strip())
    else:
        row1 = _join_parts(" · ", [
            business.name,
            _join_parts(" ", [business.address_street, business.address_street_number]),
            _join_parts(" ", [business.address_postal_code, business.address_city]),
        ])
        row2 = _join_parts(" · ", [
            f"Tel: {business.telephone_number}" if business.telephone_number else "",
            f"E-Mail: {business.email}" if business.email else "",
            f"USt-IdNr.: {business.ust_id_nr}" if business.ust_id_nr else "",
            f"St.-Nr.: {business.tax_id}" if business.tax_id else "",
        ])
        row3 = _join_parts(" · ", [
            f"Bank: {business.bank_name}" if business.bank_name else "",
            f"IBAN: {business.bank_iban}" if business.bank_iban else "",
            f"BIC: {business.bank_bic_swift}" if business.bank_bic_swift else "",
            _join_parts(" ", [business.court_district, business.court_registration_number]),
        ])
        lines.extend([r for r in (row1, row2, row3) if r])
    return lines[:4]


def _apply_pdf_letterhead(content_pdf, letterhead_pdf):
    """Merge single-page PDF letterhead underneath each generated invoice page."""
    from pypdf import PdfReader, PdfWriter

    bg_pages = PdfReader(io.BytesIO(letterhead_pdf)).pages
    if not bg_pages:
        return content_pdf
    writer = PdfWriter()
    for index, page in enumerate(PdfReader(io.BytesIO(content_pdf)).pages):
        bg = bg_pages[index if index < len(bg_pages) else 0]
        # Merge foreground invoice onto cloned background page
        bg_writer = PdfWriter()
        bg_writer.add_page(bg)
        merged = bg_writer.pages[0]
        merged.merge_page(page)
        writer.add_page(merged)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def render_invoice(vehicle, situation, *, invoice_number=None, copy_label="",
                   for_einvoice=False, extra_notes=None):
    """Render one complete invoice PDF as bytes using ReportLab Platypus flowables."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    business = vehicle.business
    buyer = vehicle.buyer
    kit = brand_kit_for(business)
    accent = _hex_to_color(kit.accent_color)

    # Strict e-invoices must stay self-contained (never skip dealer identity or embed non-PDF/A PDFs)
    skip_branding = bool(kit.use_physical_stationery and not for_einvoice)
    has_pdf_letterhead = bool(kit.letterhead_file and kit.letterhead_mime == "application/pdf" and not for_einvoice)
    has_image_letterhead = bool(
        kit.letterhead_file and (kit.letterhead_mime or "").startswith("image/") and not skip_branding
    )

    issue_date = timezone.localdate()
    number = invoice_number or vehicle.sale_invoice_number or "ENTWURF"
    amounts = amounts_for(vehicle)
    notice = _tax_notice(situation, amounts)
    delivery = vehicle.sale_delivery_collection_date or issue_date

    left_margin = 20 * mm
    right_margin = 18 * mm
    top_margin = 34 * mm if (has_pdf_letterhead or skip_branding) else 22 * mm
    bottom_margin = 28 * mm

    footer_lines = _business_footer_lines(business, kit) if not skip_branding else []
    logo_path = _logo_path(business) if not (skip_branding or has_image_letterhead or has_pdf_letterhead) else ""

    def _draw_chrome(canvas, doc):
        canvas.saveState()
        page_w, page_h = A4
        if has_image_letterhead:
            try:
                from reportlab.lib.utils import ImageReader
                img_reader = ImageReader(io.BytesIO(bytes(kit.letterhead_file)))
                canvas.drawImage(img_reader, 0, 0, width=page_w, height=page_h,
                                 preserveAspectRatio=True, anchor="c", mask="auto")
            except Exception:
                pass
        if not skip_branding and not has_pdf_letterhead and not has_image_letterhead:
            # Top accent bar
            canvas.setFillColor(accent)
            canvas.rect(0, page_h - 4 * mm, page_w, 4 * mm, stroke=0, fill=1)
        if footer_lines:
            canvas.setStrokeColor(colors.HexColor("#E2E8F0"))
            canvas.setLineWidth(0.5)
            canvas.line(left_margin, bottom_margin - 4 * mm, page_w - right_margin, bottom_margin - 4 * mm)
            canvas.setFillColor(colors.HexColor("#475569"))
            canvas.setFont("Helvetica", 7.5)
            y = bottom_margin - 8 * mm
            for line in footer_lines:
                canvas.drawString(left_margin, y, line[:135])
                y -= 3.5 * mm
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.setFont("Helvetica", 7.5)
        canvas.drawRightString(page_w - right_margin, 10 * mm, f"Seite {doc.page}")
        canvas.restoreState()

    with embedded_helvetica():
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(
            buffer, pagesize=A4,
            leftMargin=left_margin, rightMargin=right_margin,
            topMargin=top_margin, bottomMargin=bottom_margin,
            title=f"Rechnung {number}",
        )
        content_width = A4[0] - left_margin - right_margin
        base = getSampleStyleSheet()
        styles = {
            "normal": ParagraphStyle("InvNormal", parent=base["Normal"], fontName="Helvetica", fontSize=9.5, leading=13, textColor=colors.HexColor("#0F172A")),
            "muted": ParagraphStyle("InvMuted", parent=base["Normal"], fontName="Helvetica", fontSize=8, leading=11, textColor=colors.HexColor("#475569")),
            "bold": ParagraphStyle("InvBold", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=9.5, leading=13, textColor=colors.HexColor("#0F172A")),
            "heading": ParagraphStyle("InvHead", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=accent),
            "right": ParagraphStyle("InvRight", parent=base["Normal"], fontName="Helvetica", fontSize=9.5, leading=13, alignment=2, textColor=colors.HexColor("#0F172A")),
            "right_bold": ParagraphStyle("InvRightBold", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=10.5, leading=14, alignment=2, textColor=accent),
            "notice": ParagraphStyle("InvNotice", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=9, leading=13, textColor=colors.HexColor("#0F172A")),
        }

        story = []

        # Seller header band (omitted if printing onto pre-printed stationery or custom image/PDF letterhead)
        if not (skip_branding or has_pdf_letterhead or has_image_letterhead):
            seller_lines = [f"<b>{_xml_escape(business.name)}</b>"]
            addr = _join_parts(" ", [business.address_street, business.address_street_number])
            city_line = _join_parts(" ", [business.address_postal_code, business.address_city])
            if addr or city_line:
                seller_lines.append(_xml_escape(_join_parts(", ", [addr, city_line])))
            contact = _join_parts(" · ", [
                f"Tel. {business.telephone_number}" if business.telephone_number else "",
                f"E-Mail {business.email}" if business.email else "",
            ])
            if contact:
                seller_lines.append(_xml_escape(contact))
            left_cell = Paragraph("<br/>".join(seller_lines), styles["muted"])

            if logo_path:
                try:
                    from reportlab.platypus import Image as RLImage
                    logo_el = RLImage(logo_path, width=36 * mm, height=16 * mm, kind="proportional")
                    logo_el.hAlign = "RIGHT"
                except Exception:
                    logo_el = Paragraph("", styles["normal"])
            else:
                logo_el = Paragraph("", styles["normal"])

            header_tbl = Table([[left_cell, logo_el]], colWidths=[content_width - 42 * mm, 42 * mm])
            header_tbl.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ]))
            story.append(header_tbl)
            story.append(Spacer(1, 4 * mm))

        # Recipient + Invoice metadata side-by-side
        buyer_lines = []
        if buyer:
            buyer_lines.append(f"<b>{_xml_escape(buyer.name)}</b>")
            b_street = _join_parts(" ", [buyer.address_street, buyer.address_street_number])
            if b_street:
                buyer_lines.append(_xml_escape(b_street))
            b_city = _join_parts(" ", [
                buyer.address_postal_code,
                buyer.address_city.name if hasattr(buyer.address_city, "name") else buyer.address_city,
            ])
            if b_city:
                buyer_lines.append(_xml_escape(b_city))
            b_country = buyer.address_country.name if hasattr(buyer.address_country, "name") else buyer.address_country
            if b_country:
                buyer_lines.append(_xml_escape(b_country))
            if buyer.tax_identification_number:
                buyer_lines.append(_xml_escape(f"USt-IdNr.: {buyer.tax_identification_number}"))
        else:
            buyer_lines.append("—")

        meta_rows = [
            ("Rechnungs-Nr.:", str(number)),
            ("Rechnungsdatum:", fmt_date(issue_date)),
            ("Lieferdatum:", fmt_date(delivery)),
            ("Fahrzeug-Nr.:", str(vehicle.internal_id)),
        ]
        if vehicle.sale_payment_method:
            meta_rows.append(("Zahlungsart:", vehicle.sale_payment_method.name))
        if copy_label:
            meta_rows.append(("Ausfertigung:", copy_label))

        meta_table = Table(
            [[Paragraph(_xml_escape(k), styles["muted"]), Paragraph(f"<b>{_xml_escape(v)}</b>", styles["right"])]
             for k, v in meta_rows],
            colWidths=[28 * mm, 42 * mm],
        )
        meta_table.setStyle(TableStyle([
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 1.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
        ]))

        top_block = Table(
            [[Paragraph("<br/>".join(buyer_lines), styles["normal"]), meta_table]],
            colWidths=[content_width - 72 * mm, 72 * mm],
        )
        top_block.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ]))
        story.append(top_block)
        story.append(Spacer(1, 8 * mm))

        story.append(Paragraph("RECHNUNG", styles["heading"]))
        story.append(Spacer(1, 4 * mm))

        # Flowable vehicle position table
        specs = [
            f"<b>{_xml_escape(get_vehicle_display_name(vehicle))}</b>",
        ]
        detail_parts = []
        if vehicle.chassis_number:
            detail_parts.append(f"FIN: {vehicle.chassis_number}")
        if vehicle.first_registration_date:
            detail_parts.append(f"EZ: {vehicle.first_registration_date.strftime('%m/%Y')}")
        if vehicle.kilometer is not None:
            detail_parts.append(f"Laufleistung: {vehicle.kilometer:,} km".replace(",", "."))
        if vehicle.color:
            detail_parts.append(f"Farbe: {vehicle.color.name}")
        if vehicle.fuel_type:
            detail_parts.append(f"Kraftstoff: {vehicle.fuel_type.name}")
        if vehicle.power_kw:
            detail_parts.append(f"Leistung: {vehicle.power_kw} kW")
        if vehicle.hu_date:
            detail_parts.append(f"HU/AU: {vehicle.hu_date}")
        if detail_parts:
            specs.append(_xml_escape(" · ".join(detail_parts)))
        if vehicle.damage_type and vehicle.damage_type.name:
            specs.append(_xml_escape(f"Hinweise / Schäden: {vehicle.damage_type.name}"))

        line_net_str = fmt_eur(amounts.net if amounts.category == "S" else amounts.gross)
        pos_table = Table(
            [
                [
                    Paragraph("<b>Pos.</b>", styles["bold"]),
                    Paragraph("<b>Fahrzeug / Beschreibung</b>", styles["bold"]),
                    Paragraph("<b>Betrag</b>", styles["right"]),
                ],
                [
                    Paragraph("1", styles["normal"]),
                    Paragraph("<br/>".join(specs), styles["normal"]),
                    Paragraph(line_net_str, styles["right"]),
                ],
            ],
            colWidths=[12 * mm, content_width - 48 * mm, 36 * mm],
            repeatRows=1,
        )
        pos_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
            ("LINEABOVE", (0, 0), (-1, 0), 1.0, accent),
            ("LINEBELOW", (0, 0), (-1, 0), 0.75, colors.HexColor("#CBD5E1")),
            ("LINEBELOW", (0, -1), (-1, -1), 0.75, colors.HexColor("#CBD5E1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(pos_table)
        story.append(Spacer(1, 5 * mm))

        # Totals summary aligned right
        total_rows = []
        if amounts.category == "S":
            rate_str = f"{Decimal(amounts.rate).normalize():f}".replace(".", ",")
            total_rows.append([Paragraph("Nettobetrag", styles["normal"]), Paragraph(fmt_eur(amounts.net), styles["right"])])
            total_rows.append([Paragraph(f"zzgl. {rate_str} % MwSt.", styles["normal"]), Paragraph(fmt_eur(amounts.vat), styles["right"])])
        total_rows.append([Paragraph("<b>Gesamtbetrag</b>", styles["bold"]), Paragraph(fmt_eur(amounts.gross), styles["right_bold"])])

        totals_tbl = Table(
            total_rows,
            colWidths=[48 * mm, 36 * mm],
            hAlign="RIGHT",
        )
        totals_tbl.setStyle(TableStyle([
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("LINEABOVE", (0, -1), (-1, -1), 1.0, accent),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(totals_tbl)

        words, cents = amount_in_words(amounts.gross)
        if words:
            story.append(Spacer(1, 2 * mm))
            story.append(Paragraph(
                _xml_escape(f"In Worten: {words} Euro und {cents} Cent"),
                styles["muted"],
            ))

        if notice:
            story.append(Spacer(1, 5 * mm))
            story.append(Paragraph(_xml_escape(notice), styles["notice"]))

        # Flowable extra notes / prompt-at-print remarks
        notes = [
            f"{k}: {'Ja' if v is True else 'Nein' if v is False else v}"
            for k, v in (extra_notes or [])
            if v not in (None, "")
        ]
        if notes:
            story.append(Spacer(1, 5 * mm))
            story.append(Paragraph("<b>Besondere Vereinbarungen / Hinweise:</b>", styles["bold"]))
            for note in notes:
                story.append(Paragraph(_xml_escape(note), styles["normal"]))

        story.append(Spacer(1, 6 * mm))
        bank_parts = " · ".join(p for p in [
            f"Bank: {business.bank_name}" if business.bank_name else "",
            f"IBAN: {business.bank_iban}" if business.bank_iban else "",
            f"BIC: {business.bank_bic_swift}" if business.bank_bic_swift else "",
        ] if p)
        story.append(Paragraph(
            _xml_escape(
                "Zahlungsbedingungen: Zahlbar sofort ohne Abzug."
                + (f" Bankverbindung: {bank_parts}" if bank_parts else "")
            ),
            styles["muted"],
        ))
        if copy_label:
            story.append(Spacer(1, 2 * mm))
            story.append(Paragraph(_xml_escape(f"Hinweis: {copy_label}"), styles["muted"]))

        doc.build(story, onFirstPage=_draw_chrome, onLaterPages=_draw_chrome)
        result = buffer.getvalue()

    if has_pdf_letterhead:
        result = _apply_pdf_letterhead(result, bytes(kit.letterhead_file))
    return result
