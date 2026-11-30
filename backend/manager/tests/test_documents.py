"""
Dealer documents (27 Nov 2026, plan in .agents/artifacts/document-templates/plan.md), phase 1.

Covers the plan's test list: tenant isolation (business B gets 404 for everything of business A),
the old addresses, the e-invoice through "is the invoice", amount in words, conditions, upload
checks, copies and labels, saved copies, and Decimal money that matches the car's own net and VAT.
The "code" documents call the private generators (pdf_generators), like the other PDF tests.
"""
import io
import json
import zipfile
from datetime import date
from decimal import Decimal
from unittest import mock

import pypdf
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as rl_canvas

from manager.documents import code_kind, pdf_forms
from manager.documents.service import (
    DocumentError, add_file, documents_for_vehicle, get_pdf, legacy_pdf,
)
from manager.documents.setup import setup_code_documents
from manager.documents.values import build_raw_values, situation_for, tax_case
from manager.documents.words import amount_in_words, number_in_words
from manager.models import (
    DocumentButton, DocumentField, DocumentTemplate, LegalEntity, SavedDocument, Vehicle,
)

from .test_setup import BaseTestCase, needs_private_pdfs

User = get_user_model()


# =============================================================================
# Helpers
# =============================================================================

def make_form(boxes, pages=1, title="Testformular"):
    """A small fillable PDF. boxes: (name, kind, x, y, w, h, extra) with kind 'text' or 'checkbox'."""
    buffer = io.BytesIO()
    c = rl_canvas.Canvas(buffer, pagesize=A4)
    for page in range(pages):
        c.setFont("Helvetica", 12)
        c.drawString(72, 800, f"{title} Seite {page + 1}")
        for name, kind, x, y, w, h, extra in boxes:
            if extra.get('page', 0) != page:
                continue
            if kind == 'checkbox':
                c.acroForm.checkbox(name=name, x=x, y=y, size=w)
            else:
                c.acroForm.textfield(
                    name=name, x=x, y=y, width=w, height=h, fontName='Helvetica',
                    fontSize=extra.get('size', 10), borderWidth=0,
                    fieldFlags='multiline' if extra.get('multiline') else '',
                )
        c.showPage()
    c.save()
    return buffer.getvalue()


def pdf_text(content):
    return "\n".join(page.extract_text() or "" for page in pypdf.PdfReader(io.BytesIO(content)).pages)


def page_count(content):
    return len(pypdf.PdfReader(io.BytesIO(content)).pages)


def text_box(name, y, w=300, **extra):
    return (name, 'text', 100, y, w, 16, extra)


def upload(name, data):
    return SimpleUploadedFile(name, data, content_type='application/pdf')


class DocumentsBase(BaseTestCase):
    """Business A has a sold car with all values; superusers per business set up documents."""

    def setUp(self):
        self.root_a = User.objects.create_superuser(
            username='root_a', password='x', email='root_a@test.com', business=self.business_a)
        self.root_b = User.objects.create_superuser(
            username='root_b', password='x', email='root_b@test.com', business=self.business_b)
        self.car = Vehicle.objects.create(
            business=self.business_a, internal_id=500, make=self.make_a, model=self.model_a,
            body_type=self.body_type_a, color=self.color_a, fuel_type=self.fuel_type_a, status='sold',
            chassis_number='WBATEST0000000500', kilometer=86500, power_kw=110,
            first_registration_date=date(2019, 3, 15),
            buy_price=Decimal('10000.00'), buy_tax=self.tax_19_a, buy_date=date(2026, 10, 1),
            buy_payment_method=self.payment_method_a, seller=self.legal_entity_a,
            sale_price=Decimal('11900.00'), sale_tax=self.tax_19_a, sale_date=date(2026, 11, 10),
            sale_payment_method=self.payment_method_a, buyer=self.legal_entity_a,
        )

    def form_template(self, business=None, name='Kaufvertrag', boxes=None, fields=None, status='active', **kw):
        """A PDF form document with its fields linked, activated unless status says otherwise."""
        business = business or self.business_a
        boxes = boxes or [text_box('Käufer Name', 700), text_box('Preis', 670)]
        fields = fields if fields is not None else {'Käufer Name': 'buyer.name', 'Preis': 'sale.price_gross'}
        for field_name, source in fields.items():
            DocumentField.objects.get_or_create(business=business, name=field_name, defaults={'source': source})
        pages = kw.pop('pages', 1)
        template = DocumentTemplate.objects.create(business=business, name=name, side=kw.pop('side', 'sale'), **kw)
        add_file(template, make_form(boxes, pages=pages), 'form.pdf', self.root_a)
        template.status = status
        template.save()
        return template

    def req(self, user=None):
        request = RequestFactory().get('/')
        request.user = user or self.manager_a
        return request


# =============================================================================
# Amount in words
# =============================================================================

class AmountInWordsTests(SimpleTestCase):

    def test_numbers_that_used_to_go_wrong(self):
        self.assertEqual(amount_in_words(Decimal('101500.00')), ('einhunderteintausendfünfhundert', '00'))
        self.assertEqual(amount_in_words(Decimal('201000')), ('zweihunderteintausend', '00'))
        self.assertEqual(amount_in_words(Decimal('301001')), ('dreihunderteintausendeins', '00'))
        self.assertEqual(number_in_words(2101000), 'zwei Millionen einhunderteintausend')

    def test_common_amounts(self):
        self.assertEqual(amount_in_words(Decimal('1000000')), ('eine Million', '00'))
        self.assertEqual(amount_in_words(Decimal('0.99')), ('null', '99'))
        self.assertEqual(amount_in_words(Decimal('12345.67')), ('zwölftausenddreihundertfünfundvierzig', '67'))
        self.assertEqual(amount_in_words(Decimal('9500')), ('neuntausendfünfhundert', '00'))
        self.assertEqual(amount_in_words(Decimal('21000')), ('einundzwanzigtausend', '00'))
        self.assertEqual(amount_in_words(Decimal('1')), ('eins', '00'))
        self.assertEqual(amount_in_words(Decimal('1001')), ('eintausendeins', '00'))
        self.assertEqual(amount_in_words(Decimal('253999.99')),
                         ('zweihundertdreiundfünfzigtausendneunhundertneunundneunzig', '99'))

    def test_cents_round_half_up_and_empty(self):
        self.assertEqual(amount_in_words(Decimal('10.005')), ('zehn', '01'))
        self.assertEqual(amount_in_words(None), ('', ''))
        with self.assertRaises(ValueError):
            amount_in_words(Decimal('-1'))


# =============================================================================
# Values: Decimal money from the car's own properties
# =============================================================================

class ValuesTests(DocumentsBase):

    def test_money_is_decimal_and_matches_the_car(self):
        raw = build_raw_values(self.car, situation_for(self.car, 'sale', 'germany'))
        for key in ('sale.price_gross', 'sale.price_net', 'sale.vat', 'buy.price_gross', 'buy.price_net', 'buy.vat'):
            self.assertIsInstance(raw[key], Decimal, key)
        self.assertEqual(raw['sale.price_net'], self.car.sale_price_net)
        self.assertEqual(raw['sale.vat'], self.car.sale_price_taxes)
        self.assertEqual(raw['sale.price_net'] + raw['sale.vat'], Decimal('11900.00'))
        self.assertEqual(raw['buy.price_net'], self.car.buy_price_net)
        self.assertEqual(raw['buy.vat'], self.car.buy_price_taxes)
        self.assertEqual(raw['sale.price_in_words'], 'elftausendneunhundert')
        self.assertEqual(raw['sale.cents'], '00')

    def test_margin_car_has_vat_only_on_the_margin(self):
        self.car.buy_tax = self.tax_no_tax_a
        self.car.save()
        situation = situation_for(self.car, 'sale', 'germany')
        self.assertEqual(situation.tax_case, 'margin')
        raw = build_raw_values(self.car, situation)
        # margin 1.900 -> VAT 1.900 - 1.900/1,19 = 303,36
        self.assertEqual(raw['sale.vat'], Decimal('303.36'))
        self.assertEqual(raw['sale.vat'], self.car.sale_price_taxes)
        self.assertTrue(raw['flag.tax_margin'])

    def test_formats(self):
        field = DocumentField(business=self.business_a, name='x', source='sale.price_gross')
        from manager.documents.values import field_value
        situation = situation_for(self.car, 'sale', 'eu')
        raw = build_raw_values(self.car, situation)
        self.assertEqual(field_value(field, raw, situation), '11.900,00')
        field.source, field.format = 'car.first_registration', 'long'
        self.assertEqual(field_value(field, raw, situation), '15. März 2019')
        field.format = 'month_year'
        self.assertEqual(field_value(field, raw, situation), '03/2019')
        field.source, field.format = 'car.km', ''
        self.assertEqual(field_value(field, raw, situation), '86.500')
        field.source = 'car.power_ps'
        self.assertEqual(field_value(field, raw, situation), '150')
        field.source, field.case_texts = 'case.region', {'eu': 'Innergemeinschaftliche Lieferung'}
        self.assertEqual(field_value(field, raw, situation), 'Innergemeinschaftliche Lieferung')


# =============================================================================
# Conditions
# =============================================================================

class ConditionsTests(DocumentsBase):

    def names(self, side='sale', region=None):
        return [d['name'] for d in documents_for_vehicle(self.car, side, region)['documents']]

    def test_tax_cases(self):
        self.assertEqual(tax_case(self.car, 'sale'), 'normal')
        self.car.buy_tax = self.tax_no_tax_a
        self.assertEqual(tax_case(self.car, 'sale'), 'margin')
        self.car.sale_tax = self.tax_no_tax_a
        self.assertEqual(tax_case(self.car, 'sale'), 'none')
        self.car.sale_tax = None
        self.assertEqual(tax_case(self.car, 'sale'), 'none')

    def test_documents_follow_party_region_and_tax(self):
        self.form_template(name='Immer')
        self.form_template(name='Nur Firma', party_type='company')
        self.form_template(name='Nur privat', party_type='individual')
        self.form_template(name='Ausfuhr', region='outside_eu')
        self.form_template(name='Differenz', tax_case='margin')
        # legal_entity_a is a company, the car is sold with normal VAT
        self.assertEqual(self.names(), ['Immer', 'Nur Firma'])
        self.assertEqual(self.names(region='outside_eu'), ['Immer', 'Nur Firma', 'Ausfuhr'])
        self.assertEqual(self.names(region='eu'), ['Immer', 'Nur Firma'])

        private = LegalEntity.objects.create(
            business=self.business_a, name='Max Muster', type='individual', address_street='Weg',
            address_street_number=1, address_postal_code='10115', address_city=self.city_berlin)
        self.car.buyer = private
        self.car.buy_tax = self.tax_no_tax_a
        self.car.save()
        self.assertEqual(self.names(region='germany'), ['Immer', 'Nur privat', 'Differenz'])

    def test_region_question_only_when_a_document_needs_it(self):
        self.form_template(name='Immer')
        data = documents_for_vehicle(self.car, 'sale')
        self.assertFalse(data['needs_region'])
        self.assertEqual(data['region_options'], [])
        self.form_template(name='Ausfuhr', region='outside_eu')
        data = documents_for_vehicle(self.car, 'sale')
        self.assertTrue(data['needs_region'])
        self.assertEqual(data['region_options'], ['outside_eu'])
        self.form_template(name='Hinweis', boxes=[text_box('Lieferhinweis', 700)],
                           fields={'Lieferhinweis': 'case.region'})
        self.assertEqual(documents_for_vehicle(self.car, 'sale')['region_options'], ['germany', 'eu', 'outside_eu'])

    def test_missing_values_block_and_buttons_hide(self):
        template = self.form_template(
            name='Brief', boxes=[text_box('Briefnummer', 700)],
            fields={'Briefnummer': 'car.registration_document_number'})
        button = DocumentButton.objects.create(business=self.business_a, name='Brief drucken', side='sale')
        button.items.create(template=template)
        doc = documents_for_vehicle(self.car, 'sale')['documents'][0]
        self.assertEqual(doc['missing'], ['car.registration_document_number'])
        self.assertFalse(doc['can_generate'])
        self.car.motor_vehicle_registration_number = 'AB123'
        self.car.save()
        data = documents_for_vehicle(self.car, 'sale')
        self.assertTrue(data['documents'][0]['can_generate'])
        self.assertEqual([b['name'] for b in data['buttons']], ['Brief drucken'])
        template.party_type = 'individual'  # no longer matches the company buyer
        template.save()
        self.assertEqual(documents_for_vehicle(self.car, 'sale')['buttons'], [])

    def test_business_without_buttons_gets_one_per_document(self):
        self.form_template(name='Eins')
        self.form_template(name='Zwei')
        self.assertEqual([b['name'] for b in documents_for_vehicle(self.car, 'sale')['buttons']], ['Eins', 'Zwei'])

    def test_business_without_documents_has_none(self):
        data = documents_for_vehicle(self.vehicle_b, 'sale')
        self.assertEqual(data['documents'], [])
        self.assertEqual(data['buttons'], [])


# =============================================================================
# Uploading PDF forms
# =============================================================================

class UploadTests(DocumentsBase):

    def setUp(self):
        super().setUp()
        self.client.force_login(self.root_a)
        self.template = DocumentTemplate.objects.create(business=self.business_a, name='Vertrag', side='sale')
        self.url = f"/api/document-templates/{self.template.internal_id}"

    def post_file(self, data, name='f.pdf'):
        return self.client.post(f"{self.url}/file", {'file': upload(name, data)})

    def test_not_a_pdf(self):
        res = self.post_file(b'hello, this is text', 'f.txt')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['problems'], ['not_pdf'])

    def test_too_big(self):
        with mock.patch.object(pdf_forms, 'MAX_BYTES', 1000):
            res = self.post_file(make_form([text_box('A', 700)]))
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['problems'], ['too_big'])

    def test_no_boxes(self):
        buffer = io.BytesIO()
        c = rl_canvas.Canvas(buffer)
        c.drawString(100, 700, "Kein Formular")
        c.save()
        # Phase 4: a PDF without boxes is accepted (boxes can be placed in the app), but cannot be activated
        res = self.post_file(buffer.getvalue())
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['problems'], ['no_boxes'])
        self.assertEqual(self.client.post(f"{self.url}/activate").json()['problems'], ['no_boxes'])

    def test_upload_lists_boxes_and_unlinked_blocks_activation(self):
        DocumentField.objects.create(business=self.business_a, name='Käufer Name', source='buyer.name')
        res = self.post_file(make_form([text_box('Käufer Name', 700), text_box('Kennzeichen', 670)]))
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data['boxes'], ['Kennzeichen', 'Käufer Name'])
        self.assertEqual(data['unlinked'], ['Kennzeichen'])
        res = self.client.post(f"{self.url}/activate")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['problems'], ['unlinked_boxes'])
        # Picking a value for the new box name creates the field, then activation works
        res = self.client.post("/api/document-fields", data=json.dumps(
            {'name': 'Kennzeichen', 'source': 'car.license_plate'}), content_type='application/json')
        self.assertEqual(res.status_code, 201)
        # Without legal attestation, pdf_form activation is refused
        res = self.client.post(f"{self.url}/activate")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()['detail'], 'attestation_required')
        res = self.client.post(f"{self.url}/activate", data=json.dumps({'accepted_legal_attestation': True}),
                               content_type='application/json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['status'], 'active')
        self.assertIsNotNone(res.json()['legal_attestation_accepted_at'])

    def test_scripts_are_removed(self):
        writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(make_form([text_box('A', 700)]))))
        writer.add_js("app.alert('hallo');")
        writer._root_object[pypdf.generic.NameObject('/OpenAction')] = pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject('/S'): pypdf.generic.NameObject('/JavaScript'),
            pypdf.generic.NameObject('/JS'): pypdf.generic.TextStringObject("app.alert('x');"),
        })
        out = io.BytesIO()
        writer.write(out)
        self.assertTrue(pdf_forms.has_scripts(out.getvalue()))
        res = self.post_file(out.getvalue())
        self.assertEqual(res.status_code, 200)
        stored = bytes(self.template.current_file.file)
        self.assertFalse(pdf_forms.has_scripts(stored))

    def test_rollback_and_new_upload_returns_to_draft(self):
        DocumentField.objects.create(business=self.business_a, name='A', source='buyer.name')
        self.post_file(make_form([text_box('A', 700)]))
        self.client.post(f"{self.url}/activate", data=json.dumps({'accepted_legal_attestation': True}),
                         content_type='application/json')
        self.post_file(make_form([text_box('A', 600)]))
        self.template.refresh_from_db()
        self.assertEqual(self.template.status, 'draft')
        self.assertEqual(self.template.current_file.version, 2)
        res = self.client.post(f"{self.url}/rollback", data=json.dumps({'version': 1}),
                               content_type='application/json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.template.current_file.version, 1)
        self.assertTrue(any(f['is_current'] and f['version'] == 1 for f in res.json()['files']))

    def test_managers_set_up_their_documents_and_employees_cannot_see_the_setup(self):
        # Phase 3 (27 Nov 2026): managers upload, link and activate their own business's documents
        self.client.force_login(self.manager_a)
        self.assertEqual(self.client.get("/api/document-templates").status_code, 200)
        DocumentField.objects.create(business=self.business_a, name='A', source='buyer.name')
        self.assertEqual(self.post_file(make_form([text_box('A', 700)])).status_code, 200)
        self.assertEqual(self.client.post(
            f"{self.url}/activate", data=json.dumps({'accepted_legal_attestation': True}),
            content_type='application/json',
        ).status_code, 200)
        res = self.client.post("/api/document-templates", data=json.dumps({'name': 'Rechnung', 'side': 'sale'}),
                               content_type='application/json')
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.json()['status'], 'draft')
        self.client.force_login(self.employee_a)
        self.assertEqual(self.client.get("/api/document-templates").status_code, 403)
        self.assertEqual(self.client.get(f"{self.url}/file").status_code, 403)
        self.assertEqual(self.post_file(make_form([text_box('A', 700)])).status_code, 403)
        self.assertEqual(self.client.post("/api/document-fields", data=json.dumps(
            {'name': 'B', 'source': 'buyer.name'}), content_type='application/json').status_code, 403)

    def test_code_documents_stay_administrator_only(self):
        setup_code_documents(self.business_a)
        code = DocumentTemplate.objects.get(business=self.business_a, code_key='buy_contract')
        url = f"/api/document-templates/{code.internal_id}"
        self.client.force_login(self.manager_a)
        self.assertEqual(self.client.get(url).status_code, 200)
        body = json.dumps({'name': 'x', 'side': 'buy', 'kind': 'code', 'code_key': 'buy_contract'})
        self.assertEqual(self.client.put(url, data=body, content_type='application/json').status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.assertEqual(self.client.post(f"{url}/activate").status_code, 403)
        self.assertEqual(self.client.post(f"{url}/rollback", data=json.dumps({'version': 1}),
                                          content_type='application/json').status_code, 403)
        res = self.client.post("/api/document-templates", data=json.dumps(
            {'name': 'x', 'side': 'sale', 'kind': 'code', 'code_key': 'receipt'}), content_type='application/json')
        self.assertEqual(res.status_code, 403)
        self.assertTrue(DocumentTemplate.objects.filter(pk=code.pk).exists())


# =============================================================================
# Filling, copies, labels, preview
# =============================================================================

class FillTests(DocumentsBase):

    def test_values_are_filled_and_form_is_flat(self):
        template = self.form_template()
        pdf = get_pdf(self.req(), self.car, template, situation_for(self.car, 'sale', None), 'new')
        text = pdf_text(pdf)
        self.assertIn('AutoHaus Berlin', text)
        self.assertIn('11.900,00', text)
        reader = pypdf.PdfReader(io.BytesIO(pdf))
        self.assertNotIn('/AcroForm', reader.trailer['/Root'])
        self.assertIsNone(reader.pages[0].get('/Annots'))
        self.assertEqual(reader.metadata.title, 'Kaufvertrag')  # viewers show the document's name

    def test_copies_and_labels(self):
        template = self.form_template(
            boxes=[text_box('Exemplar', 700), text_box('Käufer Name', 670)],
            fields={'Exemplar': 'print.copy_label', 'Käufer Name': 'buyer.name'},
            copies=2, copy_labels="Exemplar Käufer\nExemplar Verkäufer", pages=2,
        )
        template.copies = 2
        template.save()
        pdf = get_pdf(self.req(), self.car, template, situation_for(self.car, 'sale', None), 'new')
        self.assertEqual(page_count(pdf), 2 * 2)  # pages x copies
        pages = [p.extract_text() for p in pypdf.PdfReader(io.BytesIO(pdf)).pages]
        self.assertIn('Exemplar Käufer', pages[0])
        self.assertIn('Exemplar Verkäufer', pages[2])

    def test_tick_box_and_too_long_warning(self):
        template = self.form_template(
            boxes=[('Firma', 'checkbox', 100, 700, 12, 12, {}), text_box('Worte', 670, w=60)],
            fields={'Firma': 'flag.buyer_is_company', 'Worte': 'sale.price_in_words'},
        )
        self.client.force_login(self.manager_a)
        res = self.client.get(f"/api/document-templates/{template.internal_id}/check")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['too_long'], ['Worte'])

    def test_preview_is_stamped_with_sample_car(self):
        template = self.form_template()
        self.client.force_login(self.manager_a)
        res = self.client.get(f"/api/document-templates/{template.internal_id}/preview?party=company&tax=margin")
        self.assertEqual(res.status_code, 200)
        text = pdf_text(res.content)
        self.assertIn('MUSTER', text)
        self.assertIn('Muster GmbH', text)
        self.assertIn('12.345,67', text)
        self.assertFalse(SavedDocument.objects.exists())


# =============================================================================
# Saved copies
# =============================================================================

class SavedCopyTests(DocumentsBase):

    def setUp(self):
        super().setUp()
        self.template = self.form_template(keep_saved_copy=True)
        self.client.force_login(self.manager_a)
        self.url = f"/api/vehicles/{self.car.internal_id}/documents/{self.template.internal_id}/pdf"

    def test_first_print_saves_and_same_layout_returns_saved_bytes(self):
        first = self.client.get(self.url)
        self.assertEqual(first.status_code, 200)
        saved = SavedDocument.objects.get(vehicle=self.car, template=self.template)
        self.assertEqual(bytes(saved.pdf), first.content)
        again = self.client.get(self.url)
        self.assertEqual(again.content, first.content)
        state = self.client.get(f"/api/vehicles/{self.car.internal_id}/documents?side=sale").json()
        self.assertEqual(state['documents'][0]['saved']['layout_changed'], False)
        self.assertEqual(state['documents'][0]['saved']['data_changed'], False)

    def test_changed_template_asks_and_new_does_not_overwrite(self):
        first = self.client.get(self.url).content
        add_file(self.template, make_form([text_box('Käufer Name', 600), text_box('Preis', 570)]), 'v2.pdf',
                 self.root_a)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()['detail'], 'choose_version')
        self.assertTrue(res.json()['layout_changed'])
        self.assertFalse(res.json()['data_changed'])
        self.assertEqual(self.client.get(f"{self.url}?version=saved").content, first)
        new = self.client.get(f"{self.url}?version=new")
        self.assertEqual(new.status_code, 200)
        self.assertNotEqual(new.content, first)
        self.assertEqual(bytes(SavedDocument.objects.get(template=self.template).pdf), first)

    def test_changed_data_is_reported(self):
        self.client.get(self.url)
        Vehicle.objects.filter(pk=self.car.pk).update(sale_price=Decimal('11500.00'))
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, 409)
        self.assertTrue(res.json()['data_changed'])
        self.assertFalse(res.json()['layout_changed'])

    @needs_private_pdfs
    def test_code_fingerprint_change_counts_as_new_layout(self):
        setup_code_documents(self.business_a)
        invoice = DocumentTemplate.objects.get(business=self.business_a, code_key='receipt')
        url = f"/api/vehicles/{self.car.internal_id}/documents/{invoice.internal_id}/pdf?region=eu"
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.get(url).status_code, 200)
        with mock.patch.object(code_kind, 'fingerprint', return_value='code:deployed-new-version'):
            res = self.client.get(url)
        self.assertEqual(res.status_code, 409)
        self.assertTrue(res.json()['layout_changed'])


# =============================================================================
# The first dealer: "code" documents, old addresses, e-invoice
# =============================================================================

class CodeDocumentTests(DocumentsBase):

    def setUp(self):
        super().setUp()
        self.client.force_login(self.manager_a)

    def test_setup_creates_todays_documents_and_buttons_and_can_run_twice(self):
        changes = setup_code_documents(self.business_a)
        self.assertTrue(changes)
        self.assertEqual(setup_code_documents(self.business_a), [])
        data = documents_for_vehicle(self.car, 'sale', 'eu')
        self.assertEqual([b['name'] for b in data['buttons']],
                         ['Kaufvertrag (Verkauf)', 'Quittung / Rechnung', 'Verbindliche Bestellung'])
        self.assertEqual([d['name'] for d in data['buttons'][1]['documents']],
                         ['Quittung / Rechnung', 'Identitätsprüfung'])
        self.assertTrue(data['needs_region'])
        # Same question as the old window: EU or outside EU
        self.assertEqual(data['region_options'], ['eu', 'outside_eu'])
        buy = documents_for_vehicle(self.car, 'buy')
        self.assertEqual([b['name'] for b in buy['buttons']], ['Kaufvertrag (Ankauf)'])
        self.assertFalse(buy['needs_region'])
        self.assertEqual(buy['region_options'], [])

    def test_fill_in_first_list_is_the_old_four_fields_in_the_old_order(self):
        setup_code_documents(self.business_a)
        Vehicle.objects.filter(pk=self.car.pk).update(
            sale_price=None, sale_date=None, sale_payment_method=None, buyer=None)
        self.car.refresh_from_db()
        doc = documents_for_vehicle(self.car, 'sale')['documents'][0]
        self.assertFalse(doc['can_generate'])
        self.assertEqual(doc['missing'], ['sale.price_gross', 'sale.date', 'sale.payment_method', 'buyer.name'])
        invoice = DocumentTemplate.objects.get(business=self.business_a, is_invoice=True)
        self.assertEqual(invoice.code_key, 'receipt')
        self.assertTrue(invoice.keep_saved_copy)

    @needs_private_pdfs
    def test_old_addresses_are_unchanged_for_the_first_dealer(self):
        setup_code_documents(self.business_a)
        module = code_kind._module()
        request = self.req()
        for doc in code_kind.REGISTRY.values():
            res = self.client.get(f"/api/vehicles/{self.car.internal_id}/pdf/{doc.legacy_slug}")
            self.assertEqual(res.status_code, 200, doc.legacy_slug)
            self.assertEqual(res['Content-Type'], 'application/pdf')
            kwargs = {'region': None} if doc.needs_region else {}
            old = getattr(module, doc.function)(request, self.business_a.name, self.car.internal_id, **kwargs).content
            self.assertEqual(pdf_text(res.content), pdf_text(old), doc.legacy_slug)
            self.assertEqual(page_count(res.content), page_count(old), doc.legacy_slug)

    @needs_private_pdfs
    def test_old_zip_keeps_file_names(self):
        setup_code_documents(self.business_a)
        res = self.client.get(f"/api/vehicles/{self.car.internal_id}/pdf/download-zip?docs=receipt,identity-check")
        self.assertEqual(res.status_code, 200)
        names = zipfile.ZipFile(io.BytesIO(res.content)).namelist()
        self.assertEqual(names, ['01_Quittung.pdf', '02_Identitaetspruefung.pdf'])

    def test_old_addresses_404_without_code_documents(self):
        self.client.force_login(self.manager_b)
        for doc in code_kind.REGISTRY.values():
            res = self.client.get(f"/api/vehicles/{self.vehicle_b.internal_id}/pdf/{doc.legacy_slug}")
            self.assertEqual(res.status_code, 404, doc.legacy_slug)
        res = self.client.get(f"/api/vehicles/{self.vehicle_b.internal_id}/pdf/download-zip?docs=receipt")
        self.assertEqual(res.status_code, 404)

    def test_missing_private_files_say_not_available(self):
        setup_code_documents(self.business_a)
        with mock.patch.object(code_kind, '_module', side_effect=code_kind.CodeUnavailable('gone')):
            res = self.client.get(f"/api/vehicles/{self.car.internal_id}/pdf/buy-contract")
            self.assertEqual(res.status_code, 503)
            data = documents_for_vehicle(self.car, 'buy')
        self.assertFalse(data['documents'][0]['available'])
        self.assertFalse(data['documents'][0]['can_generate'])

    def test_crash_in_private_code_is_a_clean_error(self):
        setup_code_documents(self.business_a)
        fake = mock.Mock()
        fake.generate_vehicle_buy_contract_pdf.side_effect = AttributeError("'NoneType' has no strftime")
        with mock.patch.object(code_kind, '_module', return_value=fake):
            res = self.client.get(f"/api/vehicles/{self.car.internal_id}/pdf/buy-contract")
        self.assertEqual(res.status_code, 500)
        self.assertEqual(res.json()['detail'], 'pdf_failed')

    @needs_private_pdfs
    def test_e_invoice_uses_the_invoice_document(self):
        from manager import einvoice
        b = self.business_a
        b.ust_id_nr = 'DE111111111'
        b.address_street, b.address_postal_code, b.address_city = 'Hauptstraße', '10115', 'Berlin'
        b.save()
        self.assertIn('no_invoice_document', einvoice.problems_for(self.car))
        setup_code_documents(b)
        self.assertNotIn('no_invoice_document', einvoice.problems_for(self.car))
        request = self.req()
        new = einvoice.invoice_pdf(request, self.car, 'Rng-0500')
        old = code_kind._module().generate_receipt_verkaufvertrag_pdf(
            request, b.name, self.car.internal_id, region='de', invoice_number='Rng-0500').content
        self.assertEqual(pdf_text(new), pdf_text(old))
        self.assertIn('Rng-0500', pdf_text(new))


# =============================================================================
# Tenant isolation: business B gets 404 for everything of business A
# =============================================================================

class IsolationTests(DocumentsBase):

    def setUp(self):
        super().setUp()
        setup_code_documents(self.business_a)
        self.form = self.form_template(keep_saved_copy=True)
        self.field = DocumentField.objects.get(business=self.business_a, name='Käufer Name')
        self.button = DocumentButton.objects.filter(business=self.business_a).first()
        # A prints once, so a saved copy exists
        self.client.force_login(self.manager_a)
        self.assertEqual(self.client.get(
            f"/api/vehicles/{self.car.internal_id}/documents/{self.form.internal_id}/pdf").status_code, 200)
        self.assertTrue(SavedDocument.objects.filter(business=self.business_a).exists())
        # B: superuser (may change setup) of its own business
        self.client.force_login(self.root_b)

    def test_templates_of_a_do_not_exist_for_b(self):
        t = f"/api/document-templates/{self.form.internal_id}"
        body = json.dumps({'name': 'x', 'side': 'sale'})
        self.assertEqual(self.client.get(t).status_code, 404)
        self.assertEqual(self.client.put(t, data=body, content_type='application/json').status_code, 404)
        self.assertEqual(self.client.delete(t).status_code, 404)
        self.assertEqual(self.client.post(f"{t}/file", {'file': upload('f.pdf', make_form([text_box('A', 700)]))})
                         .status_code, 404)
        self.assertEqual(self.client.get(f"{t}/file").status_code, 404)
        self.assertEqual(self.client.post(f"{t}/activate").status_code, 404)
        self.assertEqual(self.client.post(f"{t}/rollback", data=json.dumps({'version': 1}),
                                          content_type='application/json').status_code, 404)
        self.assertEqual(self.client.get(f"{t}/preview").status_code, 404)
        self.assertEqual(self.client.get(f"{t}/check").status_code, 404)
        self.assertEqual(self.client.get("/api/document-templates").json(), [])

    def test_fields_and_buttons_of_a_do_not_exist_for_b(self):
        f = f"/api/document-fields/{self.field.internal_id}"
        body = json.dumps({'name': 'x', 'source': 'buyer.name'})
        self.assertEqual(self.client.put(f, data=body, content_type='application/json').status_code, 404)
        self.assertEqual(self.client.delete(f).status_code, 404)
        self.assertEqual(self.client.get("/api/document-fields").json(), [])
        b = f"/api/document-buttons/{self.button.internal_id}"
        body = json.dumps({'name': 'x', 'side': 'sale', 'document_ids': []})
        self.assertEqual(self.client.put(b, data=body, content_type='application/json').status_code, 404)
        self.assertEqual(self.client.delete(b).status_code, 404)
        self.assertEqual(self.client.get("/api/document-buttons").json(), [])
        # B cannot put A's document into its own button
        body = json.dumps({'name': 'x', 'side': 'sale', 'document_ids': [self.form.internal_id]})
        self.assertEqual(self.client.post("/api/document-buttons", data=body,
                                          content_type='application/json').status_code, 404)

    def test_cars_documents_and_saved_copies_of_a_are_unreachable_for_b(self):
        a_car = f"/api/vehicles/{self.car.internal_id}"  # internal_id 500 exists only in A
        self.assertEqual(self.client.get(f"{a_car}/documents?side=sale").status_code, 404)
        self.assertEqual(self.client.get(f"{a_car}/documents/{self.form.internal_id}/pdf?version=saved")
                         .status_code, 404)
        self.assertEqual(self.client.get(f"{a_car}/documents/zip?ids={self.form.internal_id}").status_code, 404)
        b_car = f"/api/vehicles/{self.vehicle_b.internal_id}"
        # A's document ids on B's own car: not found (also A's "code" documents)
        code_id = DocumentTemplate.objects.get(business=self.business_a, code_key='buy_contract').internal_id
        for template_id in (self.form.internal_id, code_id):
            self.assertEqual(self.client.get(f"{b_car}/documents/{template_id}/pdf?version=new").status_code, 404)
            self.assertEqual(self.client.get(f"{b_car}/documents/{template_id}/pdf?version=saved").status_code, 404)
            self.assertEqual(self.client.get(f"{b_car}/documents/zip?ids={template_id}").status_code, 404)
        self.assertEqual(self.client.get(f"{b_car}/documents?side=sale").json()['documents'], [])
        # And the old addresses: B has no "code" documents
        self.assertEqual(self.client.get(f"{b_car}/pdf/receipt").status_code, 404)

    def test_service_refuses_a_template_of_another_business(self):
        with self.assertRaises(DocumentError) as ctx:
            get_pdf(self.req(self.manager_b), self.vehicle_b, self.form,
                    situation_for(self.vehicle_b, 'sale', None), 'new')
        self.assertEqual(ctx.exception.status, 404)
        with self.assertRaises(DocumentError):
            legacy_pdf(self.req(self.manager_b), self.vehicle_b, 'receipt')
