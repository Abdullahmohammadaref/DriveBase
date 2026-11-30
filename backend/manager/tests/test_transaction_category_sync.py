"""
Tests confirming Transaction category_fk / subcategory_fk stay in sync with text fields
across API writes, edits of legacy rows, accounting reports, inactive choices,
tenant isolation, and migration backfill.
"""
import importlib
import json
from datetime import date
from decimal import Decimal

from django.apps import apps

from manager import accounting_reports as reports
from manager.models import Category, Subcategory, Transaction

from .test_setup import BaseTestCase


class TransactionCategorySyncTests(BaseTestCase):

    def setUp(self):
        self.login_manager_a()
        self.cat_phone = Category.objects.create(business=self.business_a, name="Telefon", is_active=True)
        self.sub_mobile = Subcategory.objects.create(
            business=self.business_a, category=self.cat_phone, name="Mobilfunk", is_active=True
        )
        self.sub_other = Subcategory.objects.create(
            business=self.business_a, category=self.category_a, name="Lackierung", is_active=True
        )

    def test_create_by_name_or_id_syncs_fk_and_text(self):
        res = self.client.post(
            "/api/transactions/",
            data=json.dumps({
                "category": "Telefon",
                "subcategory": "Mobilfunk",
                "amount": "-49.99",
                "currency": "Euro (EUR)",
                "tax": "19.00",
                "date": "2026-10-12",
                "method": self.payment_method_a.name,
                "payment_method_id": self.payment_method_a.id,
                "from_or_to": "Telekom",
            }),
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 201, res.content)
        data = res.json()
        self.assertEqual(data["category"], "Telefon")
        self.assertEqual(data["category_id"], self.cat_phone.id)
        self.assertEqual(data["subcategory"], "Mobilfunk")
        self.assertEqual(data["subcategory_id"], self.sub_mobile.id)

        tx = Transaction.objects.get(business=self.business_a, internal_id=data["internal_id"])
        self.assertEqual(tx.category_fk_id, self.cat_phone.id)
        self.assertEqual(tx.subcategory_fk_id, self.sub_mobile.id)

        # Accounting report reflects the exact category/subcategory
        vat = reports.vat_report_data(self.business_a, date(2026, 10, 1), date(2026, 10, 31))
        row = next(r for r in vat["rows_out"] if r["internal_id"] == tx.internal_id)
        self.assertEqual(row["category"], "Telefon / Mobilfunk")

    def test_editing_legacy_row_updates_both_fk_and_accounting_report(self):
        # Reproduce pre-fix seeded DB row: legacy key in text column, real German choice in FK
        tx = Transaction.objects.create(
            business=self.business_a,
            category=self.category_a.name,
            category_fk=self.category_a,
            subcategory=None,
            subcategory_fk=self.subcategory_a,
            amount=Decimal("-119.00"),
            currency="Euro (EUR)",
            tax=Decimal("19"),
            date=date(2026, 10, 15),
            payment_method=self.payment_method_a,
            method=self.payment_method_a.name,
            from_or_to="Werkstatt",
        )
        # Bypass save() sync once to simulate drifted legacy column
        Transaction.objects.filter(pk=tx.pk).update(category="vehicles", subcategory=None)

        # GET serializes authoritative FK labels + IDs for UI dropdown pre-selection
        detail = self.client.get(f"/api/transactions/{tx.internal_id}").json()
        self.assertEqual(detail["category"], self.category_a.name)
        self.assertEqual(detail["category_display"], self.category_a.name)
        self.assertEqual(detail["category_id"], self.category_a.id)
        self.assertEqual(detail["subcategory"], self.subcategory_a.name)
        self.assertEqual(detail["subcategory_id"], self.subcategory_a.id)

        # Edit via form-style name-only PUT changes BOTH FK and report output
        upd = self.client.put(
            f"/api/transactions/{tx.internal_id}",
            data=json.dumps({"category": "Telefon", "subcategory": "Mobilfunk"}),
            content_type="application/json",
        )
        self.assertEqual(upd.status_code, 200, upd.content)
        tx.refresh_from_db()
        self.assertEqual(tx.category_fk_id, self.cat_phone.id)
        self.assertEqual(tx.category, "Telefon")
        self.assertEqual(tx.subcategory_fk_id, self.sub_mobile.id)
        self.assertEqual(tx.subcategory, "Mobilfunk")

        vat = reports.vat_report_data(self.business_a, date(2026, 10, 1), date(2026, 10, 31))
        row = next(r for r in vat["rows_out"] if r["internal_id"] == tx.internal_id)
        self.assertEqual(row["category"], "Telefon / Mobilfunk")

        # Changing category without matching subcategory clears old subcategory_fk
        chg = self.client.put(
            f"/api/transactions/{tx.internal_id}",
            data=json.dumps({"category_id": self.category_a.id}),
            content_type="application/json",
        )
        self.assertEqual(chg.status_code, 200)
        tx.refresh_from_db()
        self.assertEqual(tx.category_fk_id, self.category_a.id)
        self.assertIsNone(tx.subcategory_fk_id)
        self.assertIsNone(tx.subcategory)

        # Passing subcategory from wrong category returns 400
        bad = self.client.put(
            f"/api/transactions/{tx.internal_id}",
            data=json.dumps({"subcategory_id": self.sub_mobile.id}),
            content_type="application/json",
        )
        self.assertEqual(bad.status_code, 400)

    def test_inactive_choices_stay_selectable_and_tenant_isolated(self):
        archived_cat = Category.objects.create(business=self.business_a, name="Alt-Kategorie", is_active=False)
        archived_sub = Subcategory.objects.create(
            business=self.business_a, category=archived_cat, name="Alt-Unterkategorie", is_active=False
        )
        # Default choices hide inactive ones
        base_choices = self.client.get("/api/transactions/choices").json()
        self.assertNotIn(str(archived_cat.id), [c["value"] for c in base_choices["category_choices"]])

        # Passing current_category_id / current_subcategory_id keeps them selectable
        with_cur = self.client.get(f"/api/transactions/choices?current_category_id={archived_cat.id}").json()
        self.assertIn(str(archived_cat.id), [c["value"] for c in with_cur["category_choices"]])

        subs_cur = self.client.get(
            f"/api/transactions/subcategories/{archived_cat.id}?current_subcategory_id={archived_sub.id}"
        ).json()
        self.assertIn(archived_sub.id, [s["id"] for s in subs_cur["subcategories"]])

        # Another business cannot use or probe A's category/subcategory IDs
        cat_b = Category.objects.create(business=self.business_b, name="B-Kategorie")
        self.assertEqual(
            self.client.put(
                f"/api/transactions/{Transaction.objects.create(business=self.business_a, amount=Decimal('10'), date=date(2026, 10, 2), currency='EUR', from_or_to='X').internal_id}",
                data=json.dumps({"category_id": cat_b.id}),
                content_type="application/json",
            ).status_code,
            404,
        )

    def test_backfill_migration_heals_drifted_and_text_only_rows(self):
        mig = importlib.import_module("manager.migrations.0091_sync_transaction_category_fk")

        tx_legacy = Transaction.objects.create(
            business=self.business_a, amount=Decimal("100"), date=date(2026, 10, 1),
            currency="EUR", from_or_to="A",
        )
        Transaction.objects.filter(pk=tx_legacy.pk).update(
            category="car_purchase",
            category_fk=self.category_a,
            subcategory=None,
            subcategory_fk=self.subcategory_a,
        )
        tx_text_only = Transaction.objects.create(
            business=self.business_a, amount=Decimal("50"), date=date(2026, 10, 2),
            currency="EUR", from_or_to="B", category="Telefon", subcategory="Mobilfunk",
        )
        Transaction.objects.filter(pk=tx_text_only.pk).update(category_fk=None, subcategory_fk=None)

        mig.sync_transaction_categories(apps, None)

        tx_legacy.refresh_from_db()
        tx_text_only.refresh_from_db()
        self.assertEqual(tx_legacy.category, self.category_a.name)
        self.assertEqual(tx_legacy.subcategory, self.subcategory_a.name)
        self.assertEqual(tx_text_only.category_fk_id, self.cat_phone.id)
        self.assertEqual(tx_text_only.subcategory_fk_id, self.sub_mobile.id)
