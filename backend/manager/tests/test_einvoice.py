"""
E-invoices (27 Nov 2026): preview, issue with confirmation, stored for good, cancellation, margin scheme.
Uses the private invoice PDF (pdf_generators), like the other PDF tests.
"""
import io
import json
from datetime import date
from decimal import Decimal

import pypdf

from manager.models import EInvoice, Vehicle, LegalEntity

from .test_setup import BaseTestCase, needs_private_pdfs


def pdf_text(content):
    return "".join(page.extract_text() or "" for page in pypdf.PdfReader(io.BytesIO(content)).pages)


def embedded_xml(content):
    attachments = pypdf.PdfReader(io.BytesIO(content)).attachments
    assert "factur-x.xml" in attachments, list(attachments)
    return attachments["factur-x.xml"][0].decode("utf-8")


class EInvoiceTests(BaseTestCase):

    def setUp(self):
        b = self.business_a
        b.ust_id_nr = "DE111111111"
        b.address_street, b.address_street_number = "Hauptstraße", "1"
        b.address_postal_code, b.address_city = "10115", "Berlin"
        b.save()
        # 27 Nov 2026 (dealer documents): the e-invoice PDF is the business's "is the invoice"
        # document; business A gets the first dealer's setup, whose invoice calls the private code
        from manager.documents.setup import setup_code_documents
        setup_code_documents(b)
        self.login_manager_a()
        # legal_entity_a is a company in Berlin, Germany, with VAT ID DE123456789
        self.car = Vehicle.objects.create(
            business=b, make=self.make_a, model=self.model_a, status="sold", chassis_number="WBATEST0000000009",
            buy_price=Decimal("10000.00"), buy_tax=self.tax_19_a, buy_date=date(2026, 10, 1),
            sale_price=Decimal("11900.00"), sale_tax=self.tax_19_a, sale_date=date(2026, 11, 10),
            buyer=self.legal_entity_a,
        )
        self.base = f"/api/vehicles/{self.car.internal_id}/e-invoices"

    def issue(self, confirmed=True):
        return self.client.post(self.base, data=json.dumps({"confirmed": confirmed}), content_type="application/json")

    def test_status_says_ready(self):
        data = self.client.get(self.base).json()
        self.assertEqual(data["problems"], [])
        self.assertTrue(data["can_issue"])
        self.assertEqual(Decimal(data["amounts"]["net_amount"]), Decimal("10000.00"))
        self.assertEqual(Decimal(data["amounts"]["vat_amount"]), Decimal("1900.00"))

    def test_private_buyer_and_unsold_car_are_refused(self):
        private = LegalEntity.objects.create(
            business=self.business_a, internal_id=99, name="Max Muster", type="individual",
            address_street="Weg", address_street_number=2, address_postal_code="10115",
            address_city=self.city_berlin, address_country=self.country_de_a,
        )
        self.car.buyer = private
        self.car.status = "reserved"
        self.car.save()
        problems = self.client.get(self.base).json()["problems"]
        self.assertIn("not_sold", problems)
        self.assertIn("buyer_not_company", problems)
        self.assertEqual(self.issue().status_code, 400)
        self.assertFalse(EInvoice.objects.exists())

    @needs_private_pdfs
    def test_preview_is_marked_and_not_stored(self):
        res = self.client.get(f"{self.base}/preview")
        self.assertEqual(res.status_code, 200)
        self.assertIn("ENTWURF", pdf_text(res.content))
        self.assertFalse(EInvoice.objects.exists())

    @needs_private_pdfs
    def test_issue_needs_confirmation_then_stores_file_with_data(self):
        res = self.issue(confirmed=False)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["problems"], ["not_confirmed"])

        res = self.issue()
        self.assertEqual(res.status_code, 201, res.content)
        invoice = EInvoice.objects.get()
        self.assertEqual(invoice.number, self.car.sale_invoice_number)
        self.assertEqual(invoice.tax_category, "S")
        xml = embedded_xml(bytes(invoice.pdf))
        self.assertIn(f"<ram:ID>{invoice.number}</ram:ID>", xml)
        self.assertIn("<ram:TypeCode>380</ram:TypeCode>", xml)
        self.assertIn("<ram:TaxBasisTotalAmount>10000.00</ram:TaxBasisTotalAmount>", xml)
        self.assertIn('<ram:TaxTotalAmount currencyID="EUR">1900.00</ram:TaxTotalAmount>', xml)
        self.assertIn("<ram:GrandTotalAmount>11900.00</ram:GrandTotalAmount>", xml)
        self.assertIn('schemeID="VA">DE123456789', xml)  # buyer VAT ID

        # The download is the stored file, byte for byte
        res = self.client.get(f"{self.base}/{invoice.number}/download")
        self.assertEqual(res.content, bytes(invoice.pdf))

        # Only one valid e-invoice per car
        self.assertEqual(self.issue().json()["problems"], ["already_issued"])

    @needs_private_pdfs
    def test_issued_e_invoice_cannot_be_changed_or_deleted(self):
        self.issue()
        invoice = EInvoice.objects.get()
        invoice.gross_amount = Decimal("1.00")
        with self.assertRaises(ValueError):
            invoice.save()
        with self.assertRaises(ValueError):
            invoice.delete()

    @needs_private_pdfs
    def test_cancel_then_issue_a_new_one(self):
        self.issue()
        first = EInvoice.objects.get()
        url = f"{self.base}/{first.number}/cancel"
        self.assertEqual(self.client.post(url, data=json.dumps({"confirmed": False}),
                                          content_type="application/json").status_code, 400)
        res = self.client.post(url, data=json.dumps({"confirmed": True, "reason": "Falscher Preis"}),
                               content_type="application/json")
        self.assertEqual(res.status_code, 201, res.content)
        credit = EInvoice.objects.get(kind="cancellation")
        self.assertNotEqual(credit.number, first.number)
        self.assertEqual(credit.cancels, first)
        xml = embedded_xml(bytes(credit.pdf))
        self.assertIn("<ram:TypeCode>381</ram:TypeCode>", xml)
        self.assertIn(f"<ram:IssuerAssignedID>{first.number}</ram:IssuerAssignedID>", xml)
        self.assertIn("STORNORECHNUNG", pdf_text(bytes(credit.pdf)))

        # Cancelled: a new e-invoice is possible and gets a new number
        self.assertEqual(self.issue().status_code, 201)
        newest = EInvoice.objects.filter(kind="invoice").order_by("-created_at").first()
        self.assertNotIn(newest.number, {first.number, credit.number})
        # A cancelled invoice cannot be cancelled twice
        res = self.client.post(url, data=json.dumps({"confirmed": True}), content_type="application/json")
        self.assertEqual(res.json()["problems"], ["already_cancelled"])

    @needs_private_pdfs
    def test_margin_scheme_car(self):
        self.car.sale_tax = self.tax_no_tax_a
        self.car.save()
        self.assertEqual(self.issue().status_code, 201)
        invoice = EInvoice.objects.get()
        self.assertEqual(invoice.tax_category, "E")
        self.assertEqual(invoice.vat_amount, Decimal("0.00"))
        xml = embedded_xml(bytes(invoice.pdf))
        self.assertIn("<ram:CategoryCode>E</ram:CategoryCode>", xml)
        self.assertIn("§ 25a UStG", xml)
        text = pdf_text(bytes(invoice.pdf))
        self.assertIn("25a", text)
        self.assertNotIn("Ausfuhrlieferung", text)
        self.assertNotIn("innergemeinschaftliche", text)

    @needs_private_pdfs
    def test_other_business_cannot_see_or_download(self):
        self.issue()
        invoice = EInvoice.objects.get()
        self.client.logout()
        self.login_manager_b()
        self.assertEqual(self.client.get(self.base).status_code, 404)
        self.assertEqual(self.client.get(f"{self.base}/{invoice.number}/download").status_code, 404)


def text_positions(content):
    """Every piece of text on page 1 with where it starts (x, y rounded to 0.1 pt)."""
    found = []

    def visit(text, cm, tm, font_dict, font_size):
        if text.strip():
            found.append((text.strip(), round(tm[4] * cm[0] + cm[4], 1), round(tm[5] * cm[3] + cm[5], 1)))

    pypdf.PdfReader(io.BytesIO(content)).pages[0].extract_text(visitor_text=visit)
    return found


@needs_private_pdfs
class StrictPdfaTests(BaseTestCase):
    """27 Nov 2026 ("Your yes needed" 9): e-invoices have their fonts built in and an sRGB colour profile."""

    # Same car and login as EInvoiceTests, without running its tests a second time
    setUp = EInvoiceTests.setUp
    issue = EInvoiceTests.issue

    def test_issued_files_have_built_in_fonts(self):
        from manager import pdfa
        if not pdfa.fonts_available():
            self.skipTest("Liberation Sans fonts are not installed on this machine")
        self.assertEqual(self.issue().status_code, 201)
        invoice = EInvoice.objects.get()
        self.assertEqual(pdfa.check(bytes(invoice.pdf)), [])
        url = f"{self.base}/{invoice.number}/cancel"
        self.client.post(url, data=json.dumps({"confirmed": True}), content_type="application/json")
        credit = EInvoice.objects.get(kind="cancellation")
        self.assertEqual(pdfa.check(bytes(credit.pdf)), [])

    def test_nothing_moves_on_the_page(self):
        from manager import einvoice, pdfa
        if not pdfa.fonts_available():
            self.skipTest("Liberation Sans fonts are not installed on this machine")
        request = self.client.get(self.base).wsgi_request
        request.user = self.manager_a
        before = einvoice.invoice_pdf(request, self.car, "Rng-0001")
        with pdfa.embedded_helvetica():
            after = einvoice.invoice_pdf(request, self.car, "Rng-0001")
        old, new = text_positions(before), text_positions(after)
        # Same texts in the same order; each starts within half a point (0.18 mm) of where it was
        self.assertEqual([t for t, _, _ in old], [t for t, _, _ in new])
        largest_shift = max(max(abs(a[1] - b[1]), abs(a[2] - b[2])) for a, b in zip(old, new))
        self.assertLessEqual(largest_shift, 0.5)
        # and the normal documents are back to the standard font afterwards
        self.assertTrue(any(p.startswith("font_not_embedded") for p in pdfa.check(einvoice.invoice_pdf(request, self.car, "Rng-0001"))))
