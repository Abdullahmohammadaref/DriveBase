"""
Dashboard stock and month numbers (27 Nov 2026, NEXT-STEPS 3.7):
money tied up in stock, cars over the target days, this month vs last month.
"""
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from manager.models import Vehicle, VehicleExpenseEarning

from .test_setup import BaseTestCase

TODAY = date(2026, 11, 20)


class DashboardNumbersTests(BaseTestCase):

    def car(self, **extra):
        fields = dict(business=self.business_a, make=self.make_a, model=self.model_a)
        fields.update(extra)
        return Vehicle.objects.create(**fields)

    def dashboard(self):
        from manager import dashboard_api
        with mock.patch.object(dashboard_api, "timezone") as tz:
            tz.now.return_value = datetime(TODAY.year, TODAY.month, TODAY.day, 12, tzinfo=dt_timezone.utc)
            tz.localdate.return_value = TODAY
            return dashboard_api.get_dashboard(SimpleNamespace(user=self.manager_a))

    def setUp(self):
        self.business_a.target_days_on_stock = 45
        self.business_a.save()
        # The shared fixture car (bought 2024, 25.000 gross at 19 %) is in stock and long overdue
        self.fresh = self.car(status="purchased", buy_price=Decimal("1190.00"), buy_tax=self.tax_19_a,
                              buy_date=TODAY - timedelta(days=10))
        self.old = self.car(status="ready_for_sale", buy_price=Decimal("2000.00"), buy_tax=self.tax_no_tax_a,
                            buy_date=TODAY - timedelta(days=60))
        VehicleExpenseEarning.objects.create(
            business=self.business_a, vehicle=self.old, category=self.category_a, subcategory=self.subcategory_a,
            type="expense", amount=Decimal("119.00"), tax=self.tax_19_a,
        )
        # Sold this month: profit 12.000 - 10.000 = 2.000; sold last month: 1.000
        self.car(status="sold", buy_price=Decimal("11900.00"), buy_tax=self.tax_19_a, buy_date=date(2026, 10, 1),
                 sale_price=Decimal("14280.00"), sale_tax=self.tax_19_a, sale_date=date(2026, 11, 5))
        self.car(status="sold", buy_price=Decimal("11900.00"), buy_tax=self.tax_19_a, buy_date=date(2026, 9, 1),
                 sale_price=Decimal("13090.00"), sale_tax=self.tax_19_a, sale_date=date(2026, 10, 15))
        self.car(status="inactive", buy_price=Decimal("5000.00"), buy_date=TODAY - timedelta(days=200))

    def test_money_in_stock(self):
        d = self.dashboard()
        # fixture 21.008,40 + fresh 1.000 + old 2.000 + repair 100 (without VAT)
        self.assertEqual(d.stock_capital.vehicle_count, 3)
        self.assertEqual(Decimal(str(d.stock_capital.net)), Decimal("24108.40"))
        self.assertEqual(Decimal(str(d.stock_capital.gross)), Decimal("28309.00"))

    def test_cars_over_target_days(self):
        d = self.dashboard()
        self.assertEqual(d.overdue.target_days, 45)
        ids = [v.internal_id for v in d.overdue.vehicles]
        self.assertEqual(ids, [self.vehicle_a.internal_id, self.old.internal_id])  # oldest first
        self.assertEqual(d.overdue.count, 2)
        old_row = d.overdue.vehicles[1]
        self.assertEqual(old_row.days_on_stock, 60)
        self.assertEqual(Decimal(str(old_row.cost_net)), Decimal("2100.00"))

    def test_this_month_vs_last_month(self):
        d = self.dashboard()
        self.assertEqual(d.this_month.month, "2026-11")
        self.assertEqual(d.this_month.vehicles_sold, 1)
        self.assertEqual(Decimal(str(d.this_month.profit)), Decimal("2000.00"))
        self.assertEqual(d.last_month.month, "2026-10")
        self.assertEqual(Decimal(str(d.last_month.profit)), Decimal("1000.00"))
