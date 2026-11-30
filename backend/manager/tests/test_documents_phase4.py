"""
Dealer documents, phase 4 (27 Nov 2026): EU flag on countries and the region suggestion, boxes
placed in the app, switching the first dealer from built-in documents to their own, Word files.
"""
from .test_setup import needs_private_pdfs
import io
import json
import unittest
import zipfile

from django.test import SimpleTestCase

from manager.documents import word_files
from manager.documents.regions import guess_region, set_country_region
from manager.documents.service import (
    DocumentError, add_file, documents_for_vehicle, invoice_template, legacy_pdf, set_placed_boxes,
    switch_back, switch_to_replacement,
)
from manager.documents.setup import setup_code_documents
from manager.documents.values import situation_for
from manager.models import (
    Country, DocumentButtonItem, DocumentField, DocumentTemplate, LegalEntity, SavedDocument,
)

from .test_documents import DocumentsBase, make_form, pdf_text, text_box, upload


def plain_pdf(text="Kaufvertrag ohne Boxen"):
    from reportlab.pdfgen import canvas as rl_canvas
    buffer = io.BytesIO()
    c = rl_canvas.Canvas(buffer)
    c.drawString(72, 780, text)
    c.drawString(72, 740, "Käufer:")
    c.save()
    return buffer.getvalue()


def make_docx():
    """A Word template with a split placeholder, a condition, a table and a header."""
    from docx import Document

    document = Document()
    document.sections[0].header.paragraphs[0].text = "Firma: {{Firma Name}}"
    p = document.add_paragraph("Käufer: ")
    p.add_run("{{Käu")
    p.add_run("fer Name}}").bold = True
    document.add_paragraph("{{wenn Ist Firma}}")
    document.add_paragraph("Der Käufer kauft als Unternehmer.")
    document.add_paragraph("{{sonst}}")
    document.add_paragraph("Der Käufer kauft als Privatperson.")
    document.add_paragraph("{{ende}}")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Preis"
    table.cell(0, 1).text = "{{Preis}} EUR"
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def docx_text(data):
    from docx import Document
    document = Document(io.BytesIO(data))
    parts = [p.text for p in document.paragraphs]
    parts += [c.text for t in document.tables for row in t.rows for c in row.cells]
    parts += [p.text for p in document.sections[0].header.paragraphs]
    return "\n".join(parts)


# =============================================================================
# EU flag on countries
# =============================================================================

class RegionGuessTests(SimpleTestCase):

    def test_names(self):
        self.assertEqual(guess_region("Deutschland"), "germany")
        self.assertEqual(guess_region(" germany "), "germany")
        self.assertEqual(guess_region("Österreich"), "eu")
        self.assertEqual(guess_region("Netherlands"), "eu")
        self.assertEqual(guess_region("Schweiz"), "outside_eu")
        self.assertEqual(guess_region("Türkei"), "outside_eu")
        self.assertEqual(guess_region("Vereinigte Staaten von Amerika"), "outside_eu")
        self.assertIsNone(guess_region(""))


class RegionSuggestionTests(DocumentsBase):

    def test_first_dealer_german_buyer_counts_as_eu(self):
        setup_code_documents(self.business_a)
        data = documents_for_vehicle(self.car, 'sale')
        self.assertEqual(data['region_options'], ['eu', 'outside_eu'])
        self.assertEqual(data['suggested_region'], 'eu')  # buyer in Germany, window has no "Germany"
        self.assertEqual(data['suggested_from'], 'Germany')

    def test_own_mark_wins_over_the_guess(self):
        setup_code_documents(self.business_a)
        austria = Country.objects.create(business=self.business_a, name="Österreich")
        buyer = LegalEntity.objects.create(
            business=self.business_a, name='Kunde AT', type='individual', address_street='Weg',
            address_street_number=1, address_postal_code='1010', address_country=austria)
        self.car.buyer = buyer
        self.car.save()
        self.assertEqual(documents_for_vehicle(self.car, 'sale')['suggested_region'], 'eu')  # guessed
        self.assertTrue(set_country_region(self.business_a, "Österreich", "outside_eu"))
        self.assertEqual(documents_for_vehicle(self.car, 'sale')['suggested_region'], 'outside_eu')
        self.assertTrue(set_country_region(self.business_a, "Österreich", None))  # back to the guess
        self.assertEqual(documents_for_vehicle(self.car, 'sale')['suggested_region'], 'eu')

    def test_api_lists_and_sets_only_own_countries(self):
        Country.objects.create(business=self.business_a, name="Österreich")
        self.client.force_login(self.manager_a)
        rows = self.client.get("/api/document-countries").json()
        self.assertIn({"name": "Österreich", "region": None, "guess": "eu"}, rows)
        res = self.client.put("/api/document-countries", data=json.dumps({"name": "Österreich", "region": "outside_eu"}),
                              content_type="application/json")
        self.assertEqual(res.status_code, 200)
        # Business B has no "Österreich": not found, and A's mark is untouched
        self.client.force_login(self.manager_b)
        res = self.client.put("/api/document-countries", data=json.dumps({"name": "Österreich", "region": "eu"}),
                              content_type="application/json")
        self.assertEqual(res.status_code, 404)
        self.assertNotIn("Österreich", [r["name"] for r in self.client.get("/api/document-countries").json()])
        self.client.force_login(self.manager_a)
        rows = self.client.get("/api/document-countries").json()
        self.assertIn({"name": "Österreich", "region": "outside_eu", "guess": "eu"}, rows)


# =============================================================================
# Boxes placed in the app
# =============================================================================

class PlacedBoxTests(DocumentsBase):

    def setUp(self):
        super().setUp()
        self.template = DocumentTemplate.objects.create(business=self.business_a, name='Ohne Boxen', side='sale')
        self.url = f"/api/document-templates/{self.template.internal_id}"
        self.client.force_login(self.manager_a)

    def boxes(self, boxes):
        return self.client.put(f"{self.url}/boxes", data=json.dumps({"boxes": boxes}), content_type="application/json")

    def test_plain_pdf_is_accepted_and_boxes_placed_in_the_app_are_filled(self):
        res = self.client.post(f"{self.url}/file", {'file': upload('plain.pdf', plain_pdf())})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['boxes'], [])
        self.assertIn('no_boxes', res.json()['problems'])
        pages = self.client.get(f"{self.url}/pages").json()['pages']
        self.assertEqual(len(pages), 1)
        res = self.boxes([{"name": "Käufer Name", "page": 0, "rect": [130, 730, 400, 750]}])
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['boxes'], ['Käufer Name'])
        self.assertEqual(res.json()['unlinked'], ['Käufer Name'])
        DocumentField.objects.create(business=self.business_a, name='Käufer Name', source='buyer.name')
        self.assertEqual(self.client.post(
            f"{self.url}/activate", data=json.dumps({'accepted_legal_attestation': True}),
            content_type='application/json',
        ).status_code, 200)
        pdf = self.client.get(f"/api/vehicles/{self.car.internal_id}/documents/{self.template.internal_id}/pdf").content
        self.assertIn('AutoHaus Berlin', pdf_text(pdf))

    def test_bad_boxes_are_refused(self):
        self.client.post(f"{self.url}/file", {'file': upload('plain.pdf', plain_pdf())})
        self.assertEqual(self.boxes([{"name": "A", "page": 3, "rect": [10, 10, 100, 30]}]).status_code, 400)
        self.assertEqual(self.boxes([{"name": "A", "page": 0, "rect": [10, 10, 9000, 30]}]).status_code, 400)
        self.assertEqual(self.boxes([{"name": "A", "page": 0, "rect": [10, 10, 11, 11]}]).status_code, 400)

    def test_placed_boxes_follow_a_new_upload_and_change_the_layout(self):
        add_file(self.template, plain_pdf(), 'v1.pdf', self.root_a)
        set_placed_boxes(self.template, [{"name": "Preis", "page": 0, "rect": [130, 700, 300, 720]}])
        add_file(self.template, plain_pdf("Version 2"), 'v2.pdf', self.root_a)
        self.assertEqual([b['name'] for b in self.template.current_file.placed_boxes], ['Preis'])

    def test_other_business_cannot_place_boxes(self):
        add_file(self.template, plain_pdf(), 'v1.pdf', self.root_a)
        self.client.force_login(self.root_b)
        self.assertEqual(self.boxes([{"name": "A", "page": 0, "rect": [130, 700, 300, 720]}]).status_code, 404)
        self.assertEqual(self.client.get(f"{self.url}/pages").status_code, 404)


# =============================================================================
# Switching the first dealer to their own documents
# =============================================================================

class SwitchTests(DocumentsBase):

    def setUp(self):
        super().setUp()
        setup_code_documents(self.business_a)
        self.receipt = DocumentTemplate.objects.get(business=self.business_a, code_key='receipt')
        self.form = self.form_template(name='Rechnung (eigenes PDF)', status='draft', replaces=self.receipt)
        # The built-in invoice already saved an original for this car
        self.client.force_login(self.manager_a)
        self.client.get(f"/api/vehicles/{self.car.internal_id}/pdf/receipt?region=eu")
        self.assertTrue(SavedDocument.objects.filter(template=self.receipt).exists())

    @needs_private_pdfs
    def test_switch_and_switch_back(self):
        switch_to_replacement(self.form, self.root_a)
        self.receipt.refresh_from_db()
        self.form.refresh_from_db()
        self.assertEqual(self.receipt.status, 'inactive')
        self.assertEqual(self.form.status, 'active')
        self.assertEqual(invoice_template(self.business_a), self.form)
        self.assertTrue(DocumentButtonItem.objects.filter(template=self.form, button__name='Quittung / Rechnung').exists())
        self.assertFalse(DocumentButtonItem.objects.filter(template=self.receipt).exists())
        self.assertTrue(SavedDocument.objects.filter(template=self.form).exists())
        # The old address now answers with the new document
        pdf = legacy_pdf(self.req(), self.car, 'receipt', 'eu')
        self.assertIn('AutoHaus Berlin', pdf_text(pdf))

        switch_back(self.form, self.root_a)
        self.receipt.refresh_from_db()
        self.form.refresh_from_db()
        self.assertEqual(self.receipt.status, 'active')
        self.assertEqual(self.form.status, 'inactive')
        self.assertEqual(invoice_template(self.business_a), self.receipt)
        self.assertTrue(DocumentButtonItem.objects.filter(template=self.receipt, button__name='Quittung / Rechnung').exists())
        self.assertTrue(SavedDocument.objects.filter(template=self.receipt).exists())

    @needs_private_pdfs
    def test_only_the_administrator_switches(self):
        url = f"/api/document-templates/{self.form.internal_id}/switch"
        self.assertEqual(self.client.post(url).status_code, 403)
        self.client.force_login(self.root_a)
        self.assertEqual(self.client.post(url).status_code, 200)
        self.client.force_login(self.root_b)
        self.assertEqual(self.client.post(f"/api/document-templates/{self.form.internal_id}/switch-back").status_code, 404)

    @needs_private_pdfs
    def test_switch_needs_a_ready_document(self):
        DocumentField.objects.filter(business=self.business_a, name='Preis').delete()
        with self.assertRaises(DocumentError) as ctx:
            switch_to_replacement(self.form, self.root_a)
        self.assertIn('unlinked_boxes', ctx.exception.problems)


# =============================================================================
# Word files
# =============================================================================

class WordFileTests(SimpleTestCase):

    def test_markers_are_found_also_when_split(self):
        _, markers = word_files.check_upload(make_docx(), 'v.docx')
        self.assertEqual([(m['name'], m['type']) for m in markers], [
            ('Käufer Name', 'text'), ('Ist Firma', 'condition'), ('Preis', 'text'), ('Firma Name', 'text'),
        ])

    def test_fill_replaces_values_and_shows_one_branch(self):
        values = {'Käufer Name': 'Max Mustermann', 'Ist Firma': False, 'Preis': '12.345,67', 'Firma Name': 'Autohaus'}
        text = docx_text(word_files.fill(make_docx(), values))
        self.assertIn('Käufer: Max Mustermann', text)
        self.assertIn('12.345,67 EUR', text)
        self.assertIn('Firma: Autohaus', text)
        self.assertIn('als Privatperson', text)
        self.assertNotIn('als Unternehmer', text)
        self.assertNotIn('{{', text)
        values['Ist Firma'] = True
        text = docx_text(word_files.fill(make_docx(), values))
        self.assertIn('als Unternehmer', text)
        self.assertNotIn('als Privatperson', text)

    def test_bad_uploads(self):
        for data, problem in ((b'not a zip', 'not_docx'), (b'', 'empty')):
            with self.assertRaises(word_files.WordFileError) as ctx:
                word_files.check_upload(data)
            self.assertEqual(ctx.exception.problems, [problem])
        buffer = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(make_docx())) as source, zipfile.ZipFile(buffer, 'w') as target:
            for item in source.infolist():
                target.writestr(item, source.read(item.filename))
            target.writestr('word/vbaProject.bin', b'macro')
        with self.assertRaises(word_files.WordFileError) as ctx:
            word_files.check_upload(buffer.getvalue())
        self.assertEqual(ctx.exception.problems, ['macros'])


class WordDocumentTests(DocumentsBase):

    def setUp(self):
        super().setUp()
        self.template = DocumentTemplate.objects.create(business=self.business_a, name='Vertrag (Word)', side='sale',
                                                        kind='docx')
        add_file(self.template, make_docx(), 'vertrag.docx', self.root_a)
        for name, source in (('Käufer Name', 'buyer.name'), ('Ist Firma', 'flag.buyer_is_company'),
                             ('Preis', 'sale.price_gross'), ('Firma Name', 'dealer.name')):
            DocumentField.objects.create(business=self.business_a, name=name, source=source)

    def test_boxes_are_the_placeholders(self):
        self.client.force_login(self.manager_a)
        data = self.client.get(f"/api/document-templates/{self.template.internal_id}").json()
        self.assertEqual(data['boxes'], ['Firma Name', 'Ist Firma', 'Käufer Name', 'Preis'])
        self.assertEqual(data['unlinked'], [])

    @unittest.skipUnless(word_files.is_available(), "LibreOffice is not installed here")
    def test_word_document_becomes_a_pdf(self):
        self.template.status = 'active'
        self.template.save()
        self.client.force_login(self.manager_a)
        res = self.client.get(f"/api/vehicles/{self.car.internal_id}/documents/{self.template.internal_id}/pdf")
        self.assertEqual(res.status_code, 200)
        text = pdf_text(res.content)
        self.assertIn('AutoHaus Berlin', text)
        self.assertIn('11.900,00 EUR', text)
        self.assertIn('Unternehmer', text)  # legal_entity_a is a company

    def test_word_unavailable_is_a_clean_refusal(self):
        from unittest import mock
        self.template.status = 'active'
        self.template.save()
        with mock.patch.object(word_files, 'soffice_path', return_value=None):
            self.assertIn('word_unavailable', self.client_problems())
            doc = documents_for_vehicle(self.car, 'sale')['documents'][0]
            self.assertFalse(doc['available'])

    def client_problems(self):
        from manager.documents.service import activation_problems
        return activation_problems(self.template)
