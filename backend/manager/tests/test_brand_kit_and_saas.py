"""
Tests for SaaS Brand-Kit invoices, onboarding seeder, Prompt-at-Print fields,
template/bool formatting, PDF form font/color support, Word hardening, and legal attestation.
"""
import io
import json
import urllib.parse
import zipfile
from datetime import date
from decimal import Decimal

import pypdf
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from django.utils import timezone
from PIL import Image

from manager import einvoice, pdfa
from manager.documents import brand_kit_invoice, pdf_forms, service, word_files
from manager.documents.setup import seed_saas_starter_documents
from manager.documents.values import situation_for
from manager.models import (
    AuthActionRequest,
    Business,
    DocumentBrandKit,
    DocumentButton,
    DocumentField,
    DocumentTemplate,
    EInvoice,
    LegalEntity,
    SavedDocument,
    User,
    Vehicle,
)

from .test_documents import DocumentsBase, make_form, pdf_text, text_box
from .test_documents_phase4 import make_docx


def _png_bytes(color=(20, 60, 120)):
    buf = io.BytesIO()
    Image.new("RGB", (120, 40), color).save(buf, format="PNG")
    return buf.getvalue()


def _pdf_with_js_bytes():
    from reportlab.pdfgen import canvas as rl_canvas

    raw = io.BytesIO()
    c = rl_canvas.Canvas(raw)
    c.drawString(50, 750, "Briefkopf")
    c.showPage()
    c.save()
    reader = pypdf.PdfReader(io.BytesIO(raw.getvalue()))
    writer = pypdf.PdfWriter()
    writer.append_pages_from_reader(reader)
    writer.add_js("app.alert('xss');")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _form_with_rgb_and_arial_black():
    from pypdf.generic import ArrayObject, DictionaryObject, FloatObject, NameObject, NumberObject, TextStringObject
    from reportlab.pdfgen import canvas as rl_canvas

    raw = io.BytesIO()
    c = rl_canvas.Canvas(raw)
    c.drawString(40, 780, "Header")
    c.showPage()
    c.save()

    reader = pypdf.PdfReader(io.BytesIO(raw.getvalue()))
    writer = pypdf.PdfWriter()
    writer.append_pages_from_reader(reader)
    page = writer.pages[0]
    w1 = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"),
        NameObject("/Subtype"): NameObject("/Widget"),
        NameObject("/FT"): NameObject("/Tx"),
        NameObject("/T"): TextStringObject("TitelFett"),
        NameObject("/Rect"): ArrayObject([FloatObject(40), FloatObject(700), FloatObject(350), FloatObject(730)]),
        NameObject("/DA"): TextStringObject("/ArialBlack 12 Tf 0 0 0 rg"),
    })
    w2 = DictionaryObject({
        NameObject("/Type"): NameObject("/Annot"),
        NameObject("/Subtype"): NameObject("/Widget"),
        NameObject("/FT"): NameObject("/Tx"),
        NameObject("/T"): TextStringObject("HelleZeile"),
        NameObject("/Rect"): ArrayObject([FloatObject(40), FloatObject(650), FloatObject(350), FloatObject(670)]),
        NameObject("/DA"): TextStringObject("/Helv 10 Tf 0.960784 0.960784 0.960784 rg"),
    })
    page[NameObject("/Annots")] = ArrayObject([writer._add_object(w1), writer._add_object(w2)])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


class BrandKitTests(DocumentsBase):

    def setUp(self):
        super().setUp()
        b = self.business_a
        b.address_street = "Hauptstraße"
        b.address_street_number = "10"
        b.address_postal_code = "10115"
        b.address_city = "Berlin"
        b.ust_id_nr = "DE111111111"
        b.tax_id = "20/333/30093"
        b.bank_name = "Musterbank"
        b.bank_iban = "DE89370400440532013000"
        b.bank_bic_swift = "COBADEFFXXX"
        b.save()
        self.invoice_tpl = DocumentTemplate.objects.create(
            business=b,
            name="Rechnung",
            side="sale",
            kind="brand_kit_invoice",
            status="active",
            is_invoice=True,
            keep_saved_copy=True,
        )

    def test_brand_kit_crud_and_letterhead_sanitization(self):
        self.client.force_login(self.root_a)
        res = self.client.get("/api/document-brand-kit")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["accent_color"], "#1E293B")
        self.assertFalse(res.json()["has_letterhead"])

        bad = self.client.put(
            "/api/document-brand-kit",
            data=json.dumps({"accent_color": "#ZZZZZZ", "footer_text": "", "use_physical_stationery": False}),
            content_type="application/json",
        )
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(bad.json()["detail"], "bad_color")

        ok = self.client.put(
            "/api/document-brand-kit",
            data=json.dumps({
                "accent_color": "#0F766E",
                "footer_text": "Zeile 1\nZeile 2",
                "use_physical_stationery": True,
            }),
            content_type="application/json",
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.json()["accent_color"], "#0F766E")
        self.assertTrue(ok.json()["use_physical_stationery"])

        # Opaque PNG upload is re-encoded cleanly (JPEG or PNG) without keeping original metadata
        up_png = self.client.post(
            "/api/document-brand-kit/letterhead",
            {"file": SimpleUploadedFile("bg.png", _png_bytes(), content_type="image/png")},
        )
        self.assertEqual(up_png.status_code, 200)
        self.assertIn(up_png.json()["letterhead_mime"], ("image/jpeg", "image/png"))
        dl = self.client.get("/api/document-brand-kit/letterhead")
        self.assertEqual(dl.status_code, 200)
        self.assertTrue(dl.content.startswith(b"\xff\xd8") or dl.content.startswith(b"\x89PNG"))

        # PDF with embedded JS has scripts stripped on upload
        up_pdf = self.client.post(
            "/api/document-brand-kit/letterhead",
            {"file": SimpleUploadedFile("bg.pdf", _pdf_with_js_bytes(), content_type="application/pdf")},
        )
        self.assertEqual(up_pdf.status_code, 200)
        self.assertEqual(up_pdf.json()["letterhead_mime"], "application/pdf")
        kit = DocumentBrandKit.objects.get(business=self.business_a)
        reader = pypdf.PdfReader(io.BytesIO(bytes(kit.letterhead_file)))
        names = reader.trailer["/Root"].get("/Names")
        self.assertTrue(names is None or "/JavaScript" not in names.get_object())

        # Bad upload rejected
        bad_up = self.client.post(
            "/api/document-brand-kit/letterhead",
            {"file": SimpleUploadedFile("evil.exe", b"MZ\x90\x00", content_type="application/octet-stream")},
        )
        self.assertEqual(bad_up.status_code, 400)
        self.assertEqual(bad_up.json()["detail"], "bad_file")
        self.assertIn("bad_letterhead_type", bad_up.json()["problems"])

        # Tenant isolation: business B has its own brand kit and gets 404 on A's letterhead
        self.client.force_login(self.root_b)
        self.assertEqual(self.client.get("/api/document-brand-kit/letterhead").status_code, 404)
        self.assertEqual(self.client.get("/api/document-brand-kit").json()["accent_color"], "#1E293B")
        self.client.force_login(self.root_a)

        # Delete removes letterhead
        self.assertEqual(self.client.delete("/api/document-brand-kit/letterhead").status_code, 200)
        kit.refresh_from_db()
        self.assertFalse(bool(kit.letterhead_file))

        # RBAC: employee denied write access
        self.client.force_login(self.employee_a)
        self.assertEqual(self.client.put(
            "/api/document-brand-kit",
            data=json.dumps({"accent_color": "#1E293B", "footer_text": "", "use_physical_stationery": False}),
            content_type="application/json",
        ).status_code, 403)
        self.assertEqual(self.client.delete("/api/document-brand-kit/letterhead").status_code, 403)

    def test_regions_tax_notices_stationery_and_strict_pdfa(self):
        # Configure physical stationery and custom PDF letterhead
        kit, _ = DocumentBrandKit.objects.get_or_create(business=self.business_a)
        kit.use_physical_stationery = True
        kit.letterhead_file = _pdf_with_js_bytes()
        kit.letterhead_mime = "application/pdf"
        kit.footer_text = "STATIONERY_FOOTER_TOKEN"
        kit.save()

        # Margin-tax car (bought 0%, sold 0%) across germany / eu (company vs individual) / outside_eu
        self.car.buy_tax = self.tax_no_tax_a
        self.car.sale_tax = self.tax_no_tax_a
        self.car.save()

        de_pdf, _ = service.render(self.req(), self.car, self.invoice_tpl, situation_for(self.car, "sale", "germany"))
        de_txt = pdf_text(de_pdf)
        self.assertIn("25a UStG", de_txt)
        # Stationery omits custom footer and keeps blank letterhead background on regular print
        self.assertNotIn("STATIONERY_FOOTER_TOKEN", de_txt)
        self.assertIn("Briefkopf", de_txt)

        eu_pdf, _ = service.render(self.req(), self.car, self.invoice_tpl, situation_for(self.car, "sale", "eu"))
        self.assertIn("6a UStG", pdf_text(eu_pdf))

        out_pdf, _ = service.render(self.req(), self.car, self.invoice_tpl, situation_for(self.car, "sale", "outside_eu"))
        self.assertIn("Ausfuhrlieferung", pdf_text(out_pdf))

        # EU private buyer falls back to § 25a UStG (never zero-rated B2B § 6a)
        priv = LegalEntity.objects.create(
            business=self.business_a, internal_id=77, name="Privat Kunde", type="individual",
            address_street="Ring", address_street_number=5, address_postal_code="10115",
            address_city=self.city_berlin, address_country=self.country_de_a,
        )
        self.car.buyer = priv
        self.car.save()
        eu_priv, _ = service.render(self.req(), self.car, self.invoice_tpl, situation_for(self.car, "sale", "eu"))
        eu_priv_txt = pdf_text(eu_priv)
        self.assertIn("25a UStG", eu_priv_txt)
        self.assertNotIn("6a UStG", eu_priv_txt)

        # Normal 19% VAT corporate buyer + strict e-invoice PDF/A check (self-contained, ignores stationery!)
        self.car.buyer = self.legal_entity_a
        self.car.buy_tax = self.tax_19_a
        self.car.sale_tax = self.tax_19_a
        self.car.save()
        self.client.force_login(self.manager_a)
        res = self.client.post(
            f"/api/vehicles/{self.car.internal_id}/e-invoices",
            data=json.dumps({"confirmed": True}),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 201, res.content)
        inv = EInvoice.objects.get(vehicle=self.car)
        inv_txt = pdf_text(bytes(inv.pdf))
        self.assertIn("STATIONERY_FOOTER_TOKEN", inv_txt)
        self.assertNotIn("Briefkopf", inv_txt)
        self.assertIn("10.000,00", inv_txt)
        self.assertIn("1.900,00", inv_txt)
        if pdfa.fonts_available():
            self.assertEqual(pdfa.check(bytes(inv.pdf)), [])

    def test_brand_kit_invoice_handles_long_flowable_notes(self):
        long_note = "\n".join(f"Zusatzklausel Nr. {i}: Garantieausschluss und Übergabebedingungen." for i in range(1, 55))
        DocumentField.objects.create(business=self.business_a, name="Notiz", source="prompt.text")
        pdf, _ = service.render(
            self.req(), self.car, self.invoice_tpl,
            situation_for(self.car, "sale", "germany"),
            prompt_values={"Notiz": long_note},
        )
        self.assertGreaterEqual(len(pypdf.PdfReader(io.BytesIO(pdf)).pages), 2)
        self.assertIn("Zusatzklausel Nr. 54", pdf_text(pdf))


class PdfFormExtensionAndPromptTests(DocumentsBase):

    def test_template_formats_bool_cases_and_arial_black_da_colors(self):
        b = self.business_a
        b.address_city = "Berlin"
        b.save()
        DocumentField.objects.create(
            business=b, name="TitelFett", source="fixed.template",
            fixed_text="{{buy.date:en_long|N/A}} · {{car.km:plain}} km · {{buy.vat_rate:decimal}}%",
        )
        DocumentField.objects.create(
            business=b, name="HelleZeile", source="flag.buyer_has_vat_id_line",
            case_texts={"true": "USt-IdNr.: {{buyer.tax_number|}}", "false": ""},
        )
        tpl = DocumentTemplate.objects.create(business=b, name="Farbe & Schrift", side="sale", kind="pdf_form")
        raw_form = _form_with_rgb_and_arial_black()
        service.add_file(tpl, raw_form, "form.pdf", self.root_a)
        boxes = {box["name"]: box for box in pdf_forms.read_boxes(pypdf.PdfReader(io.BytesIO(raw_form)))}
        self.assertEqual(boxes["TitelFett"]["font"], "Arial-Black")
        self.assertAlmostEqual(boxes["HelleZeile"]["color"][0], 0.960784, places=3)

        pdf, too_long = service.render(self.req(), self.car, tpl, situation_for(self.car, "sale", None))
        self.assertEqual(too_long, [])
        txt = pdf_text(pdf)
        self.assertIn("October 1, 2026 · 86500 km · 19.00%", txt)
        self.assertIn("USt-IdNr.: DE123456789", txt)

    def test_prompt_fields_in_pdf_zip_and_saved_fingerprint(self):
        DocumentField.objects.create(business=self.business_a, name="Garantie", source="prompt.text")
        DocumentField.objects.create(business=self.business_a, name="Übergabetag", source="prompt.date", format="short")
        DocumentField.objects.create(business=self.business_a, name="Winterreifen", source="prompt.bool")
        tpl = self.form_template(
            boxes=[
                text_box("Käufer Name", 720),
                text_box("Garantie", 690),
                text_box("Übergabetag", 660),
                ("Winterreifen", "checkbox", 100, 620, 12, 12, {}),
            ],
            fields={},
            keep_saved_copy=True,
        )
        self.client.force_login(self.manager_a)
        listing = self.client.get(f"/api/vehicles/{self.car.internal_id}/documents?side=sale").json()
        self.assertEqual([p["name"] for p in listing["prompt_fields"]], ["Garantie", "Übergabetag", "Winterreifen"])

        prompts_1 = json.dumps({"Garantie": "12 Monate", "Übergabetag": "2026-12-01", "Winterreifen": True})
        q1 = urllib.parse.quote(prompts_1)
        pdf_res = self.client.get(f"/api/vehicles/{self.car.internal_id}/documents/{tpl.internal_id}/pdf?prompts={q1}")
        self.assertEqual(pdf_res.status_code, 200)
        txt = pdf_text(pdf_res.content)
        self.assertIn("12 Monate", txt)
        self.assertIn("01.12.2026", txt)

        # Saved copy matches same prompt values, but flags data_changed when prompt inputs change
        self.assertEqual(
            self.client.get(f"/api/vehicles/{self.car.internal_id}/documents/{tpl.internal_id}/pdf?prompts={q1}").status_code,
            200,
        )
        prompts_2 = json.dumps({"Garantie": "24 Monate", "Übergabetag": "2026-12-01", "Winterreifen": False})
        q2 = urllib.parse.quote(prompts_2)
        changed = self.client.get(f"/api/vehicles/{self.car.internal_id}/documents/{tpl.internal_id}/pdf?prompts={q2}")
        self.assertEqual(changed.status_code, 409)
        self.assertTrue(changed.json()["data_changed"])

        zip_res = self.client.get(f"/api/vehicles/{self.car.internal_id}/documents/zip?ids={tpl.internal_id}&prompts={q2}")
        self.assertEqual(zip_res.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(zip_res.content)) as zf:
            first_pdf = zf.read(zf.namelist()[0])
            self.assertIn("24 Monate", pdf_text(first_pdf))

    def test_activation_legal_attestation_enforcement(self):
        tpl = self.form_template(status="draft")
        self.client.force_login(self.root_a)
        no_ack = self.client.post(f"/api/document-templates/{tpl.internal_id}/activate")
        self.assertEqual(no_ack.status_code, 400)
        self.assertEqual(no_ack.json()["detail"], "attestation_required")

        ok = self.client.post(
            f"/api/document-templates/{tpl.internal_id}/activate",
            data=json.dumps({"accepted_legal_attestation": True}),
            content_type="application/json",
        )
        self.assertEqual(ok.status_code, 200)
        tpl.refresh_from_db()
        self.assertEqual(tpl.status, "active")
        self.assertIsNotNone(tpl.legal_attestation_accepted_at)

        # Brand-kit invoice activates without legal attestation
        inv = DocumentTemplate.objects.create(business=self.business_a, name="Rechnung", side="sale", kind="brand_kit_invoice")
        inv_ok = self.client.post(f"/api/document-templates/{inv.internal_id}/activate")
        self.assertEqual(inv_ok.status_code, 200)


class WordHardeningTests(SimpleTestCase):

    def test_rejects_excessive_entries_external_rels_and_embeddings(self):
        # Too many entries (> MAX_ZIP_ENTRIES)
        many = io.BytesIO()
        with zipfile.ZipFile(many, "w") as zf:
            zf.writestr("word/document.xml", b"<w:document/>")
            for i in range(word_files.MAX_ZIP_ENTRIES + 5):
                zf.writestr(f"word/extra_{i}.xml", b"<x/>")
        with self.assertRaises(word_files.WordFileError) as ctx:
            word_files.check_upload(many.getvalue())
        self.assertIn("too_big", ctx.exception.problems)

        # External target in .rels
        ext = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(make_docx())) as src, zipfile.ZipFile(ext, "w") as dst:
            for item in src.infolist():
                if item.filename != "word/_rels/document.xml.rels":
                    dst.writestr(item, src.read(item.filename))
            dst.writestr(
                "word/_rels/document.xml.rels",
                b'<Relationships><Relationship Id="r1" Target="https://evil.example/a" TargetMode="External"/></Relationships>',
            )
        with self.assertRaises(word_files.WordFileError) as ctx:
            word_files.check_upload(ext.getvalue())
        self.assertIn("external_links", ctx.exception.problems)

        # Embedded payload
        emb = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(make_docx())) as src, zipfile.ZipFile(emb, "w") as dst:
            for item in src.infolist():
                dst.writestr(item, src.read(item.filename))
            dst.writestr("word/embeddings/payload.bin", b"binary")
        with self.assertRaises(word_files.WordFileError) as ctx:
            word_files.check_upload(emb.getvalue())
        self.assertIn("external_links", ctx.exception.problems)


class SaasOnboardingTests(DocumentsBase):

    def test_seeder_creates_brand_kit_invoice_test_sheet_and_is_idempotent(self):
        created = seed_saas_starter_documents(self.business_a, user=self.root_a)
        self.assertTrue(created)
        self.assertTrue(DocumentBrandKit.objects.filter(business=self.business_a).exists())
        inv = DocumentTemplate.objects.get(business=self.business_a, kind="brand_kit_invoice", is_invoice=True)
        self.assertEqual(inv.status, "active")
        self.assertTrue(inv.keep_saved_copy)
        self.assertTrue(DocumentButton.objects.filter(business=self.business_a, name="Rechnung").exists())

        test_sheet = DocumentTemplate.objects.get(business=self.business_a, name="Testvorlage (Nicht für Verkauf)")
        self.assertEqual(test_sheet.status, "draft")
        self.assertEqual(test_sheet.kind, "pdf_form")
        txt = pdf_text(bytes(test_sheet.current_file.file))
        self.assertIn("NICHT FÜR VERKAUF", txt.upper())

        # Second call does not duplicate anything
        self.assertEqual(seed_saas_starter_documents(self.business_a, user=self.root_a), [])
        self.assertEqual(DocumentTemplate.objects.filter(business=self.business_a).count(), 2)

    def test_manager_activation_triggers_saas_starter_seeding(self):
        biz = Business.objects.create(name="Neues Autohaus GmbH")
        pending_manager = User.objects.create_user(
            username="new_mgr", email="new@example.com", password="pass",
            business=biz, is_manager=True, is_active=False,
        )
        req = AuthActionRequest.objects.create(
            user=pending_manager,
            action_type="admin_activate",
            approval_token="tok-admin-activate-test",
            expires_at=timezone.now() + timezone.timedelta(hours=1),
        )
        res = self.client.post(f"/api/auth/approve/{req.approval_token}")
        self.assertEqual(res.status_code, 200)
        pending_manager.refresh_from_db()
        self.assertTrue(pending_manager.is_active)
        self.assertTrue(DocumentBrandKit.objects.filter(business=biz).exists())
        self.assertTrue(DocumentTemplate.objects.filter(business=biz, kind="brand_kit_invoice", status="active").exists())
        self.assertTrue(DocumentTemplate.objects.filter(business=biz, kind="pdf_form", status="draft").exists())
