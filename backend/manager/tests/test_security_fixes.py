"""
Tests for the fixes from the full app check of 27 Nov 2026 (.agents/artifacts/full-audit/REPORT.md):
A2 employee access switches, A3 login attempt limits, A5 data export, A6 German date,
B1 email link needs a click, B4 branch delete, B5 e-invoice edge cases, B6 CSV formulas,
B8 address choices of another dealer.
"""
import io
import json
import zipfile
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.core.cache import caches
from django.db.models import ProtectedError
from django.test import RequestFactory, override_settings
from django.utils import timezone

from manager import accounting_reports
from manager.auth_api import create_auth_request, get_client_ip
from manager.delete_helpers import check_entity_dependencies
from manager.models import (
    ActivityLog, AuthActionRequest, City, Country, EInvoice, LegalEntity, User, Vehicle,
)

from .test_setup import BaseTestCase


class EmployeeAccessTests(BaseTestCase):
    """A2: the two employee switches are checked by the server."""

    def setUp(self):
        self.plain = User.objects.create_user(
            username="plain_employee", password="testpass123", email="plain@test.com",
            business=self.business_a, is_manager=False,
            transactions_access=False, legal_entities_access=False,
        )

    def login_plain(self):
        self.client.force_login(self.plain)

    def test_no_transactions_access_blocks_every_transaction_endpoint(self):
        self.login_plain()
        tx = self.transaction_a.internal_id
        for url in ["/api/transactions/", "/api/transactions/choices", "/api/transactions/next-id",
                    f"/api/transactions/{tx}", "/api/transactions/export-pdf", f"/api/transactions/{tx}/pdf"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        new_tx = {"amount": "10", "date": "2026-11-27", "from_or_to": "Test"}
        response = self.client.post("/api/transactions/", data=json.dumps(new_tx), content_type="application/json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.delete(f"/api/transactions/{tx}").status_code, 403)

    def test_car_detail_has_no_bank_rows_without_access(self):
        self.login_plain()
        response = self.client.get(f"/api/vehicles/{self.vehicle_a.internal_id}")
        self.assertEqual(response.status_code, 200)  # the car itself stays visible
        self.assertEqual(response.json().get("transactions", []), [])

    def test_employee_with_access_still_works(self):
        self.login_employee_a()  # both switches on
        self.assertEqual(self.client.get("/api/transactions/").status_code, 200)
        self.assertEqual(self.client.get("/api/legal-entities").status_code, 200)

    def test_no_people_access_blocks_list_and_edit_but_not_new_buyer(self):
        self.login_plain()
        le = self.legal_entity_a.internal_id
        self.assertEqual(self.client.get("/api/legal-entities").status_code, 403)
        self.assertEqual(self.client.get(f"/api/legal-entities/{le}").status_code, 403)
        response = self.client.patch(f"/api/legal-entities/{le}", data=json.dumps({"name": "X"}),
                                     content_type="application/json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.client.delete(f"/api/legal-entities/{le}").status_code, 403)
        # The car form can still add a new buyer
        new_buyer = {"name": "Neu Kunde", "type": "individual", "address_street": "Weg",
                     "address_street_number": "1", "address_postal_code": "10115"}
        response = self.client.post("/api/legal-entities", data=json.dumps(new_buyer), content_type="application/json")
        self.assertEqual(response.status_code, 201)

    def test_accounting_needs_the_accounting_switch(self):
        self.login_employee_a()  # transactions and people switches on, accounting off
        for url in ["/api/accounting/cash-book?date_from=2026-01-01&date_to=2026-12-31",
                    "/api/accounting/vat-report?date_from=2026-01-01&date_to=2026-12-31&format=csv",
                    "/api/accounting/stock-list?on_date=2026-11-27&format=csv"]:
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.login_manager_a()
        response = self.client.get("/api/accounting/cash-book?date_from=2026-01-01&date_to=2026-12-31")
        self.assertEqual(response.status_code, 200)
        # The manager switches it on for this employee
        self.plain.accounting_access = True
        self.plain.save()
        self.login_plain()
        response = self.client.get("/api/accounting/cash-book?date_from=2026-01-01&date_to=2026-12-31")
        self.assertEqual(response.status_code, 200)
        base = f"/api/vehicles/{self.vehicle_a.internal_id}/e-invoices"
        response = self.client.post(base, data=json.dumps({"confirmed": True}), content_type="application/json")
        self.assertEqual(response.status_code, 400)  # allowed now; refused only because this car is not sold

    def test_manager_sets_the_switches_in_settings(self):
        self.login_manager_a()
        payload = {"legal_entities_access": True, "accounting_access": True}
        response = self.client.put(f"/api/settings/users/{self.plain.id}", data=json.dumps(payload),
                                   content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["accounting_access"])
        self.plain.refresh_from_db()
        self.assertTrue(self.plain.legal_entities_access)
        self.assertTrue(self.plain.accounting_access)
        self.assertFalse(self.plain.transactions_access)

    def test_e_invoice_issue_and_cancel_need_the_accounting_switch(self):
        self.login_employee_a()
        base = f"/api/vehicles/{self.vehicle_a.internal_id}/e-invoices"
        self.assertEqual(self.client.get(base).status_code, 200)  # looking is fine
        response = self.client.post(base, data=json.dumps({"confirmed": True}), content_type="application/json")
        self.assertEqual(response.status_code, 403)
        response = self.client.post(f"{base}/R-1/cancel", data=json.dumps({"confirmed": True}),
                                    content_type="application/json")
        self.assertEqual(response.status_code, 403)

    def test_activity_log_and_dashboard_hide_bank_data(self):
        ActivityLog.objects.create(business=self.business_a, user=self.manager_a, action="create",
                                   entity_type="transaction", entity_id=1, entity_name="TX 1")
        ActivityLog.objects.create(business=self.business_a, user=self.manager_a, action="create",
                                   entity_type="vehicle", entity_id=1, entity_name="Car 1")
        self.login_plain()
        logs = self.client.get("/api/activity-logs").json()
        types = {log["entity_type"] for log in logs.get("logs", logs.get("items", []))}
        self.assertNotIn("transaction", types)
        self.assertIn("vehicle", types)
        dashboard = self.client.get("/api/dashboard/").json()
        self.assertEqual(dashboard["total_transactions"], 0)

    def test_auth_me_reports_both_switches(self):
        self.login_plain()
        user = self.client.get("/api/auth/me").json()["user"]
        self.assertFalse(user["transactions_access"])
        self.assertFalse(user["legal_entities_access"])
        self.assertFalse(user["accounting_access"])


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend", EMAIL_FROM="noreply@example.com")
class LoginLimitTests(BaseTestCase):
    """A3: password guessing is stopped after a few tries."""

    def setUp(self):
        caches['ratelimit'].clear()

    def login(self, password, username="manager_a", ip="198.51.100.1"):
        return self.client.post("/api/auth/request-login", content_type="application/json", HTTP_X_REAL_IP=ip,
                                data=json.dumps({"username": username, "password": password, "login_type": "manager"}))

    def test_five_wrong_passwords_block_the_account(self):
        for _ in range(5):
            self.assertEqual(self.login("wrong").status_code, 400)
        # Even the right password is refused now, and no email goes out
        response = self.login("testpass123")
        self.assertEqual(response.status_code, 429)
        self.assertEqual(len(mail.outbox), 0)
        # Another account is not affected
        User.objects.create_user(username="manager_c", password="testpass123", email="c@test.com",
                                 business=self.business_a, is_manager=True)
        self.assertEqual(self.login("testpass123", username="manager_c").status_code, 200)

    def test_many_wrong_logins_from_one_address_are_blocked(self):
        for i in range(20):
            self.login("wrong", username=f"nobody{i}", ip="203.0.113.9")
        self.assertEqual(self.login("testpass123", ip="203.0.113.9").status_code, 429)
        self.assertEqual(self.login("testpass123", ip="203.0.113.10").status_code, 200)

    def test_right_password_clears_the_wrong_count(self):
        for _ in range(4):
            self.login("wrong")
        self.assertEqual(self.login("testpass123").status_code, 200)
        for _ in range(4):
            self.assertEqual(self.login("wrong").status_code, 400)

    def test_password_reset_emails_are_limited(self):
        def reset():
            return self.client.post("/api/auth/request-password-reset", content_type="application/json",
                                    HTTP_X_REAL_IP="198.51.100.2", data=json.dumps({"username": "manager_a"}))
        for _ in range(3):
            self.assertEqual(reset().status_code, 200)
        self.assertEqual(reset().status_code, 429)
        self.assertEqual(len(mail.outbox), 3)

    def test_client_ip_ignores_a_typed_forwarded_for(self):
        request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR="1.2.3.4, 198.51.100.7")
        self.assertEqual(get_client_ip(request), "198.51.100.7")
        request.META["HTTP_X_REAL_IP"] = "198.51.100.8"
        self.assertEqual(get_client_ip(request), "198.51.100.8")


class ApproveLinkTests(BaseTestCase):
    """B1: opening the email link does not approve; the button does."""

    def test_opening_the_link_only_shows_a_button(self):
        req = create_auth_request(self.manager_a, "manager_login")
        url = f"/api/auth/approve/{req.approval_token}"
        page = self.client.get(url)
        self.assertEqual(page.status_code, 200)
        self.assertIn(b'<form method="post">', page.content)
        req.refresh_from_db()
        self.assertEqual(req.status, "pending")

        done = self.client.post(url)
        self.assertIn(b'data-status="success"', done.content)
        req.refresh_from_db()
        self.assertEqual(req.status, "approved")

    def test_expired_and_used_links_show_no_button(self):
        req = create_auth_request(self.manager_a, "manager_login")
        AuthActionRequest.objects.filter(pk=req.pk).update(expires_at=timezone.now() - timedelta(minutes=1))
        page = self.client.get(f"/api/auth/approve/{req.approval_token}")
        self.assertNotIn(b"<form", page.content)
        self.assertIn(b'data-status="expired"', page.content)
        self.assertNotIn(b"<form", self.client.get("/api/auth/approve/not-a-token").content)


class DataExportTests(BaseTestCase):
    """A5: the manager's own data download works."""

    def test_export_data_returns_a_zip(self):
        self.login_manager_a()
        response = self.client.get("/api/settings/business/export-data")
        self.assertEqual(response.status_code, 200)
        content = b"".join(response.streaming_content) if response.streaming else response.content
        names = zipfile.ZipFile(io.BytesIO(content)).namelist()
        self.assertTrue(any(name.startswith("data/") for name in names))


class GermanDateTests(BaseTestCase):
    """A6: "today" is the German date, also between midnight and 2 am."""

    def test_days_on_stock_use_the_german_date(self):
        car = Vehicle.objects.get(pk=self.vehicle_a.pk)
        car.buy_date = date(2026, 11, 27)
        # 23:30 UTC on 27 Nov is 00:30 on 28 Nov in Germany
        with patch("django.utils.timezone.now", return_value=datetime(2026, 11, 27, 23, 30, tzinfo=dt_timezone.utc)):
            self.assertEqual(car.active_for, 1)


class BranchDeleteTests(BaseTestCase):
    """B4: a branch with cars cannot be deleted."""

    def test_branch_with_cars_is_protected(self):
        with self.assertRaises(ProtectedError):
            self.branch_a.delete()
        self.assertTrue(Vehicle.objects.filter(pk=self.vehicle_a.pk).exists())


class EInvoiceEdgeTests(BaseTestCase):
    """B5: a car with an e-invoice is only deactivated; changes after the e-invoice are reported."""

    def setUp(self):
        self.login_manager_a()
        self.car = Vehicle.objects.create(
            business=self.business_a, make=self.make_a, model=self.model_a, status="sold",
            chassis_number="WBATEST0000000077", buy_price=Decimal("10000.00"), buy_tax=self.tax_19_a,
            buy_date=date(2026, 10, 1), sale_price=Decimal("11900.00"), sale_tax=self.tax_19_a,
            sale_date=date(2026, 11, 10), buyer=self.legal_entity_a,
        )
        EInvoice.objects.create(
            business=self.business_a, vehicle=self.car, kind="invoice", number="Rng-9001",
            issue_date=date(2026, 11, 10), buyer_name=self.legal_entity_a.name, tax_category="S",
            vat_rate=Decimal("19"), net_amount=Decimal("10000.00"), vat_amount=Decimal("1900.00"),
            gross_amount=Decimal("11900.00"), pdf=b"%PDF-1.4", sha256="0" * 64,
        )
        self.status_url = f"/api/vehicles/{self.car.internal_id}/e-invoices"

    def test_car_with_e_invoice_cannot_be_hard_deleted(self):
        self.car.status = "reserved"
        self.car.save()
        check = check_entity_dependencies(self.business_a, "vehicle", self.car.internal_id)
        self.assertFalse(check["can_hard_delete"])
        response = self.client.delete(f"/api/vehicles/{self.car.internal_id}")
        self.assertLess(response.status_code, 500)
        self.assertTrue(Vehicle.objects.filter(pk=self.car.pk).exists())

    def test_changes_after_issue_are_reported(self):
        self.assertEqual(self.client.get(self.status_url).json()["changed_since_issue"], [])
        other = LegalEntity.objects.create(
            business=self.business_a, internal_id=98, name="Andere GmbH", type="company",
            address_street="Weg", address_street_number=3, address_postal_code="10115",
            tax_identification_number="DE999999999",
        )
        Vehicle.objects.filter(pk=self.car.pk).update(sale_price=Decimal("12500.00"), buyer=other)
        self.assertEqual(self.client.get(self.status_url).json()["changed_since_issue"], ["amounts", "buyer"])


class CsvFormulaTests(BaseTestCase):
    """B6: text that Excel would run as a formula gets an apostrophe; numbers stay numbers."""

    def test_csv_safe(self):
        self.assertEqual(accounting_reports.csv_safe('=HYPERLINK("http://x")'), '\'=HYPERLINK("http://x")')
        self.assertEqual(accounting_reports.csv_safe("@SUM(A1)"), "'@SUM(A1)")
        self.assertEqual(accounting_reports.csv_safe("-1234,56"), "-1234,56")
        self.assertEqual(accounting_reports.csv_safe("Miete Mai"), "Miete Mai")

    def test_csv_file_is_escaped(self):
        content = accounting_reports.to_csv(["Text", "Betrag"], [["=1+1", "-5,00"]]).decode("utf-8-sig")
        self.assertIn("'=1+1;-5,00", content)


class AddressOwnerTests(BaseTestCase):
    """B8: a person or company cannot use another dealer's city or country."""

    def setUp(self):
        self.login_manager_a()

    def test_create_with_other_dealers_city_is_refused(self):
        payload = {"name": "Fremd GmbH", "type": "individual", "address_street": "Weg", "address_street_number": "1",
                   "address_postal_code": "10115", "address_city_id": self.city_munich_b.id}
        response = self.client.post("/api/legal-entities", data=json.dumps(payload), content_type="application/json")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(LegalEntity.objects.filter(name="Fremd GmbH").exists())

    def test_update_with_other_dealers_country_is_refused(self):
        url = f"/api/legal-entities/{self.legal_entity_a.internal_id}"
        response = self.client.patch(url, data=json.dumps({"address_country_id": self.country_de_b.id}),
                                     content_type="application/json")
        self.assertEqual(response.status_code, 400)
        response = self.client.patch(url, data=json.dumps({"address_city_id": self.city_munich.id}),
                                     content_type="application/json")
        self.assertEqual(response.status_code, 200)
