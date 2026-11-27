"""
Tests for the items approved on 27 Nov 2026:
- repairs count in profit without VAT (expense entries carry a tax rate), the same on the vehicles
  page and the dashboard;
- a car gets its invoice number as soon as it is created, and numbers only go up.
"""
import json
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from manager.models import Vehicle, VehicleExpenseEarning, TaxPercentage

from .test_setup import BaseTestCase


class RepairsInProfitTests(BaseTestCase):

    def setUp(self):
        self.login_manager_a()
        # Bought 11.900 gross (10.000 net), sold 14.280 gross (12.000 net), both 19 %
        self.car = Vehicle.objects.create(
            business=self.business_a, make=self.make_a, model=self.model_a, status="sold",
            buy_price=Decimal("11900.00"), buy_tax=self.tax_19_a, buy_date=date(2026, 1, 10),
            sale_price=Decimal("14280.00"), sale_tax=self.tax_19_a, sale_date=date(2026, 2, 10),
        )

    def add_entry(self, amount, tax=None, kind="expense"):
        payload = {"type": kind, "amount": amount, "category_id": self.category_a.id,
                   "subcategory_id": self.subcategory_a.id}
        if tax is not None:
            payload["tax_id"] = tax.id
        return self.client.post(f"/api/vehicles/{self.car.internal_id}/expenses-earnings",
                                data=json.dumps(payload), content_type="application/json")

    def summary_profit(self):
        res = self.client.get("/api/vehicles?status=sold")
        return Decimal(str(res.json()["financial_summary"]["net_difference"]))

    def dashboard_profit(self):
        from manager import dashboard_api
        return Decimal(str(dashboard_api.get_dashboard(SimpleNamespace(user=self.manager_a)).total_profit))

    def test_repair_counts_without_vat(self):
        res = self.add_entry("119.00", tax=self.tax_19_a)
        self.assertEqual(res.status_code, 201, res.content)
        body = res.json()
        self.assertEqual(Decimal(str(body["net_amount"])), Decimal("100.00"))
        self.assertEqual(body["tax_id"], self.tax_19_a.id)
        # 12.000 - 10.000 - 100
        self.assertEqual(self.summary_profit(), Decimal("1900.00"))
        self.assertEqual(self.dashboard_profit(), Decimal("1900.00"))

    def test_entry_without_rate_counts_as_typed_and_earnings_add(self):
        self.add_entry("50.00")                                   # no rate: counts 50
        self.add_entry("238.00", tax=self.tax_19_a, kind="earning")  # +200 without VAT
        self.assertEqual(self.summary_profit(), Decimal("2150.00"))
        self.assertEqual(self.dashboard_profit(), Decimal("2150.00"))

    def test_rate_can_be_set_and_cleared_later(self):
        entry_id = self.add_entry("119.00").json()["id"]
        url = f"/api/vehicles/{self.car.internal_id}/expenses-earnings/{entry_id}"
        res = self.client.patch(url, data=json.dumps({"tax_id": self.tax_19_a.id}), content_type="application/json")
        self.assertEqual(Decimal(str(res.json()["net_amount"])), Decimal("100.00"))
        res = self.client.patch(url, data=json.dumps({"amount": "238.00"}), content_type="application/json")
        self.assertEqual(res.json()["tax_id"], self.tax_19_a.id)  # left out = unchanged
        res = self.client.patch(url, data=json.dumps({"tax_id": None}), content_type="application/json")
        self.assertIsNone(res.json()["tax_id"])
        self.assertEqual(Decimal(str(res.json()["net_amount"])), Decimal("238.00"))

    def test_other_business_rate_is_refused(self):
        res = self.add_entry("119.00", tax=self.tax_19_b)
        self.assertEqual(res.status_code, 404)
        self.assertFalse(VehicleExpenseEarning.objects.filter(vehicle=self.car).exists())

    def test_rate_used_by_an_entry_keeps_its_percentage(self):
        rate = TaxPercentage.objects.create(business=self.business_a, name="7 %", percentage=Decimal("7.00"))
        self.add_entry("107.00", tax=rate)
        res = self.client.patch(f"/api/choices/tax_percentage/{rate.id}",
                                data=json.dumps({"name": "7 %", "percentage": 5}), content_type="application/json")
        self.assertEqual(res.status_code, 400, res.content)
        rate.refresh_from_db()
        self.assertEqual(rate.percentage, Decimal("7.00"))


class InvoiceNumberAtCreationTests(BaseTestCase):

    def new_car(self):
        return Vehicle.objects.create(business=self.business_a, make=self.make_a, model=self.model_a, status="purchased")

    def test_new_car_gets_a_number_at_once_and_keeps_it(self):
        car = self.new_car()
        self.assertTrue(car.sale_invoice_number)
        first = car.sale_invoice_number
        car.description = "changed"
        car.save()
        car.refresh_from_db()
        self.assertEqual(car.sale_invoice_number, first)

    def test_numbers_only_go_up_after_a_delete(self):
        a, b = self.new_car(), self.new_car()
        top = int(b.sale_invoice_number.split("-")[1])
        b.delete()  # the highest number is gone; it is not given out again
        c = self.new_car()
        self.assertEqual(int(c.sale_invoice_number.split("-")[1]), top + 1)
        self.assertNotEqual(c.sale_invoice_number, a.sale_invoice_number)
