"""
Tests for the accounting exports and the cash book overview (27 Nov 2026).

Money rules checked here: typed amounts include VAT; VAT = gross - gross / (1 + rate);
a car bought without VAT only owes VAT on the margin; totals are per business.
"""
import json
from datetime import date
from decimal import Decimal

from manager import accounting_reports as reports
from manager.models import Transaction, Vehicle, PaymentMethod, CashBookSettings

from .test_setup import BaseTestCase

OCT_FROM, OCT_TO = date(2026, 10, 1), date(2026, 10, 31)


class AccountingTestBase(BaseTestCase):

    def tx(self, amount, day, business=None, **extra):
        fields = dict(business=business or self.business_a, amount=Decimal(amount), date=day,
                      currency="Euro (EUR)", from_or_to="Test", description="row")
        fields.update(extra)
        return Transaction.objects.create(**fields)

    def car(self, business=None, **extra):
        business = business or self.business_a
        fields = dict(
            business=business,
            make=self.make_a if business == self.business_a else self.make_b,
            model=self.model_a if business == self.business_a else self.model_b,
            chassis_number="WBATEST0000000001",
        )
        fields.update(extra)
        return Vehicle.objects.create(**fields)


class VatReportTests(AccountingTestBase):

    def setUp(self):
        self.tx("1190.00", date(2026, 10, 2), tax=Decimal("19"))      # money in, VAT 190
        self.tx("-119.00", date(2026, 10, 3), tax=Decimal("19"))      # money out, VAT 19
        self.tx("-50.00", date(2026, 10, 4))                          # no tax rate typed in
        self.tx("-100.00", date(2026, 10, 5), tax=Decimal("0"))       # 0 %
        self.tx("-999.00", date(2026, 10, 6), tax=Decimal("19"), status="inactive")
        self.tx("-77.00", date(2026, 10, 7), tax=Decimal("19"), currency="US Dollar")
        self.tx("5000.00", date(2026, 10, 8), business=self.business_b, tax=Decimal("19"))
        self.tx("238.00", date(2026, 11, 1), tax=Decimal("19"))       # outside the period

    def test_totals_per_rate(self):
        data = reports.vat_report_data(self.business_a, OCT_FROM, OCT_TO)
        by_rate = {b['rate']: b for b in data['rate_totals']}
        self.assertEqual(by_rate[Decimal("19")]['in_vat'], Decimal("190.00"))
        self.assertEqual(by_rate[Decimal("19")]['in_net'], Decimal("1000.00"))
        self.assertEqual(by_rate[Decimal("19")]['out_vat'], Decimal("-19.00"))
        self.assertEqual(by_rate[Decimal("0")]['out_gross'], Decimal("-100.00"))
        self.assertEqual(by_rate[None]['out_gross'], Decimal("-50.00"))
        self.assertEqual(data['grand']['vat_balance'], Decimal("171.00"))
        self.assertEqual(data['no_rate_count'], 1)
        self.assertEqual(data['other_currency_count'], 1)
        # inactive, other currency, other business and November rows are left out
        self.assertEqual(len(data['rows_in']) + len(data['rows_out']), 4)
        # rows without a rate are listed last
        self.assertIsNone(data['rate_totals'][-1]['rate'])

    def test_csv_and_pdf_endpoints(self):
        self.login_manager_a()
        response = self.client.get("/api/accounting/vat-report?date_from=2026-10-01&date_to=2026-10-31&format=csv")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn("attachment", response["Content-Disposition"])
        body = response.content
        self.assertTrue(body.startswith(b"\xef\xbb\xbf"))
        text = body.decode("utf-8-sig")
        self.assertIn("1190,00", text)
        self.assertIn("190,00", text)
        self.assertNotIn("5000,00", text)  # business B

        response = self.client.get("/api/accounting/vat-report?date_from=2026-10-01&date_to=2026-10-31")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertTrue(b"".join(response.streaming_content).startswith(b"%PDF"))

    def test_period_checks_and_login(self):
        response = self.client.get("/api/accounting/vat-report?date_from=2026-10-01&date_to=2026-10-31")
        self.assertEqual(response.status_code, 401)
        self.login_manager_a()
        response = self.client.get("/api/accounting/vat-report?date_from=2026-11-01&date_to=2026-10-01")
        self.assertEqual(response.status_code, 400)
        response = self.client.get("/api/accounting/vat-report?date_from=2026-10-01&date_to=2026-10-31&format=xls")
        self.assertIn(response.status_code, (400, 422))


class SalesListTests(AccountingTestBase):

    def setUp(self):
        # Bought without VAT, sold at 19 %: VAT only on the margin of 1.000 -> 159,66
        self.margin_car = self.car(
            status="sold", buy_price=Decimal("3000.00"), buy_tax=self.tax_no_tax_a,
            sale_price=Decimal("4000.00"), sale_tax=self.tax_19_a, sale_date=date(2026, 10, 10),
            buyer=self.legal_entity_a,
        )
        # Bought with VAT: full VAT inside the sale price -> 4.000 - 4.000 / 1,19 = 638,66
        self.full_vat_car = self.car(
            status="sold", buy_price=Decimal("3000.00"), buy_tax=self.tax_19_a,
            sale_price=Decimal("4000.00"), sale_tax=self.tax_19_a, sale_date=date(2026, 10, 20),
        )
        self.car(status="sold", sale_price=Decimal("1000.00"), sale_date=date(2026, 11, 2))  # outside
        self.car(status="sold", sale_price=Decimal("1000.00"))                                # no sale date
        self.car(business=self.business_b, status="sold", sale_price=Decimal("9000.00"), sale_date=date(2026, 10, 5))

    def test_margin_and_full_vat(self):
        data = reports.sales_list_data(self.business_a, OCT_FROM, OCT_TO)
        self.assertEqual(len(data['rows']), 2)
        rows = {r['internal_id']: r for r in data['rows']}
        margin = rows[self.margin_car.internal_id]
        self.assertEqual(margin['vat'], Decimal("159.66"))
        self.assertEqual(margin['net'], Decimal("3840.34"))
        self.assertEqual(margin['tax_label'], "Marge 19 %")
        self.assertEqual(margin['buyer'], "AutoHaus Berlin")
        full = rows[self.full_vat_car.internal_id]
        self.assertEqual(full['vat'], Decimal("638.66"))
        self.assertEqual(full['tax_label'], "19 %")
        self.assertEqual(data['totals']['vat'], Decimal("798.32"))
        self.assertEqual(data['totals']['margin_vat'], Decimal("159.66"))
        self.assertEqual(data['totals']['gross'], Decimal("8000.00"))
        self.assertEqual(data['missing_date_count'], 1)

    def test_endpoint_is_per_business(self):
        self.login_manager_b()
        response = self.client.get("/api/accounting/sales-list?date_from=2026-10-01&date_to=2026-10-31&format=csv")
        self.assertEqual(response.status_code, 200)
        text = response.content.decode("utf-8-sig")
        self.assertIn("9000,00", text)
        self.assertNotIn("4000,00", text)


class StockListTests(AccountingTestBase):

    def test_cars_in_stock_on_a_date(self):
        on = date(2026, 12, 31)
        kept = self.car(status="purchased", buy_price=Decimal("1190.00"), buy_tax=self.tax_19_a, buy_date=date(2026, 6, 1))
        sold_later = self.car(status="sold", buy_price=Decimal("500.00"), buy_tax=self.tax_no_tax_a,
                              buy_date=date(2026, 6, 1), sale_date=date(2027, 1, 5))
        self.car(status="sold", buy_price=Decimal("700.00"), buy_date=date(2026, 6, 1), sale_date=date(2026, 11, 1))
        self.car(status="purchased", buy_price=Decimal("800.00"), buy_date=date(2027, 1, 2))
        self.car(status="inactive", buy_price=Decimal("900.00"), buy_date=date(2026, 6, 1))
        self.car(status="sold", buy_price=Decimal("600.00"), buy_date=date(2026, 6, 1))   # sold, no date
        self.car(status="purchased", buy_price=Decimal("400.00"))                         # no buy date
        self.car(business=self.business_b, status="purchased", buy_price=Decimal("300.00"), buy_date=date(2026, 6, 1))

        data = reports.stock_list_data(self.business_a, on)
        ids = {r['internal_id'] for r in data['rows']}
        # the shared fixture car (bought 2024, not sold) is in stock too
        self.assertEqual(ids, {self.vehicle_a.internal_id, kept.internal_id, sold_later.internal_id})
        row = next(r for r in data['rows'] if r['internal_id'] == kept.internal_id)
        self.assertEqual(row['net'], Decimal("1000.00"))
        self.assertEqual(row['vat'], Decimal("190.00"))
        self.assertEqual(row['days'], 213)
        # 25.000 / 1,19 = 21.008,40 + 1.000 + 500
        self.assertEqual(data['totals']['net'], Decimal("22508.40"))
        self.assertEqual(data['missing_buy_date_count'], 1)
        self.assertEqual(data['sold_without_date_count'], 1)

    def test_endpoint_pdf(self):
        self.login_manager_a()
        response = self.client.get("/api/accounting/stock-list?on_date=2026-12-31")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")


class CashBookTests(AccountingTestBase):

    def setUp(self):
        self.bank = PaymentMethod.objects.create(business=self.business_a, name="Sparkasse", is_active=True)
        self.tx("-20.00", date(2026, 9, 30), payment_method=self.payment_method_a)   # before the start date
        self.tx("50.00", date(2026, 10, 2), payment_method=self.payment_method_a)
        self.tx("-30.00", date(2026, 10, 5), method="Cash")                          # older import: text only
        self.tx("-500.00", date(2026, 10, 6), payment_method=self.bank)              # bank, not cash
        self.tx("-40.00", date(2026, 10, 7), payment_method=self.payment_method_a, status="inactive")
        self.tx("70.00", date(2026, 10, 8), business=self.business_b, method="cash")

    def put_settings(self, payload, period="date_from=2026-10-01&date_to=2026-10-31"):
        return self.client.put(f"/api/accounting/cash-book/settings?{period}",
                               data=json.dumps(payload), content_type="application/json")

    def test_guess_and_missing_start_balance(self):
        data = reports.cash_book_data(self.business_a, OCT_FROM, OCT_TO)
        self.assertEqual(data['cash_payment_method']['name'], "Cash")
        self.assertTrue(data['cash_payment_method_guessed'])
        self.assertTrue(data['opening_missing'])
        self.assertEqual(data['start_balance'], Decimal("0.00"))
        self.assertEqual(data['total_in'], Decimal("50.00"))
        self.assertEqual(data['total_out'], Decimal("30.00"))
        self.assertEqual(len(data['days']), 2)

    def test_guess_skips_sparkasse(self):
        self.payment_method_a.name = "Überweisung"
        self.payment_method_a.save()
        method, guessed = reports.resolve_cash_method(self.business_a, None)
        self.assertIsNone(method)

    def test_running_balance_from_start_balance(self):
        self.login_manager_a()
        response = self.put_settings({"cash_payment_method_id": self.payment_method_a.id,
                                      "opening_balance": "100.00", "opening_date": "2026-10-01"})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertFalse(data['cash_payment_method_guessed'])
        self.assertEqual(Decimal(data['start_balance']), Decimal("100.00"))
        self.assertEqual(Decimal(data['end_balance']), Decimal("120.00"))
        self.assertEqual([Decimal(d['end_balance']) for d in data['days']], [Decimal("150.00"), Decimal("120.00")])

        # A period that starts before the start date counts back from it
        response = self.client.get("/api/accounting/cash-book?date_from=2026-09-15&date_to=2026-10-31")
        data = response.json()
        self.assertEqual(Decimal(data['start_balance']), Decimal("120.00"))
        self.assertEqual(Decimal(data['end_balance']), Decimal("120.00"))
        self.assertEqual(data['negative_days'], 0)

        csv_response = self.client.get("/api/accounting/cash-book/export?date_from=2026-10-01&date_to=2026-10-31&format=csv")
        self.assertIn("Endbestand;;50,00;30,00;120,00", csv_response.content.decode("utf-8-sig"))

    def test_settings_checks(self):
        self.login_manager_a()
        response = self.put_settings({"cash_payment_method_id": self.payment_method_b.id})
        self.assertEqual(response.status_code, 404)  # another business's payment method
        response = self.put_settings({"opening_balance": "100.00"})
        self.assertEqual(response.status_code, 400)  # balance without a date
        self.assertFalse(CashBookSettings.objects.filter(business=self.business_a).exists())

    def test_other_business_sees_only_its_rows(self):
        self.login_manager_b()
        response = self.client.get("/api/accounting/cash-book?date_from=2026-10-01&date_to=2026-10-31")
        data = response.json()
        self.assertEqual(Decimal(data['total_in']), Decimal("70.00"))
        self.assertEqual(Decimal(data['total_out']), Decimal("0.00"))
