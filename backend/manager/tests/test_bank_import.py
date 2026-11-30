"""
Bank file import (plan: .agents/artifacts/bank-file-import/BANK_FILE_IMPORT_PLAN.md).

Phase 3 (28 Nov 2026): CsvGuessTests, SavedFormatTests.
Phase 2 (28 Nov 2026): CamtTests, Mt940Tests, DetectionTests, AccountRecognitionTests, BankFileEndpointTests.

Phase 1 (28 Nov 2026):
- StarMoneySameAsBeforeTests pins the results of the importer as it was before the bank_import package. These
  tests were run against the old importer first and passed; they must keep passing unchanged.
- CountingTests: identical rows without a bank reference are counted ("#2", "#3") instead of dropped.
- LooseMatchTests: a row whose bank reference is new matches a stored row with the same booking date, amount and
  name (this covers switching formats, e.g. StarMoney CSV now and CAMT later).

The sample files are written by hand. No real dealer data.
"""

import io
import json
import zipfile
from datetime import date
from decimal import Decimal
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile

from manager.models import (
    ActivityLog, BankAccountRule, BankFileFormat, BankFileImport, Currency, PaymentMethod, Transaction,
)
from manager.bank_import import camt as camt_module
from manager.bank_import.csv_formats import parse_money_as, read_csv_with_settings
from manager.bank_import.csv_guess import guess_format
from manager.bank_import.detect import accounts_in_file_name, accounts_match, detect_format, match_account
from manager.bank_import.keys import normalise_name
from manager.bank_import.rows import BankFile, BankFileError
from manager.bank_import.service import parse_file
from .test_setup import BaseTestCase

User = get_user_model()
D = Decimal

HEADER = "Buchungstag;Begünstigter/Absender - Name;Betrag;Betrag - Währung;Verwendungszweckzeile 1\n"
HEADER_ID = "Buchungstag;Begünstigter/Absender - Name;Betrag;Betrag - Währung;Verwendungszweckzeile 1;camtTxId\n"
LONG_STEM = "SVWZ+Ueberweisung Fahrzeugtransport laut Vereinbarung vom Maerz "


class ImportTestBase(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.login_manager_a()
        self.sparkasse = PaymentMethod.objects.create(business=self.business_a, name="Sparkasse")

    def post(self, body, method=None, name="bank.csv", encoding="utf-8"):
        data = body.encode(encoding) if isinstance(body, str) else body
        return self.client.post("/api/transactions/import/csv/", {
            "transactions_file": SimpleUploadedFile(name, data, content_type="text/csv"),
            "method": str(method if method is not None else self.sparkasse.id),
        })

    def ok(self, body, **kwargs):
        res = self.post(body, **kwargs)
        self.assertEqual(res.status_code, 200, res.content)
        return res.json()

    def rows(self, business=None):
        """Imported rows (the setup's own transaction is left out), in number order."""
        return list(
            Transaction.objects.filter(business=business or self.business_a)
            .exclude(pk=self.transaction_a.pk)
            .order_by("internal_id")
            .values_list("datetime", "date", "amount", "from_or_to", "description", "currency", "method", "status")
        )

    def keys(self, business=None):
        return [r[0] for r in self.rows(business)]

    def stored(self, key, day, amount, name, description="", method="Sparkasse"):
        """A row as an earlier import stored it."""
        return Transaction.objects.create(
            business=self.business_a, datetime=key, date=day, amount=D(amount), from_or_to=name,
            description=description, method=method, currency="Euro (EUR)", status="review_required",
        )


class StarMoneySameAsBeforeTests(ImportTestBase):
    """Results of the importer before 28 Nov 2026. Do not change the expected values."""

    def test_rows_keys_and_labels(self):
        body = HEADER + (
            "05.03.2026;Telekom GmbH;-49,99;EUR;Rechnung 4711\n"
            "6.3.2026;Kunde Meier;1.234,56;EUR;Anzahlung BMW X5\n"
            "07.03.26;Shell;-12.500;EUR;Tanken\n"
            "08.03.2026;US Partner;100,00;USD;Invoice 9\n"
            f"09.03.2026;Spedition Nord;-450,00;EUR;{LONG_STEM}VIN 11111\n"
            "10.03.2026;;-3,50;;Kontofuehrung\n"
            "2026-03-11;Kunde Ost;1,234.56;EUR;Rest\n"
        )
        result = self.ok(body)
        self.assertEqual(
            (result["created_count"], result["updated_count"], result["error_count"]), (7, 0, 0))
        self.assertEqual(result["message"], "Import completed: 7 created")
        long_purpose = f"{LONG_STEM}VIN 11111"
        self.assertEqual(self.rows(), [
            ("2026-03-05|-49.99|Telekom GmbH|Rechnung 4711", date(2026, 3, 5), D("-49.99"), "Telekom GmbH",
             "Rechnung 4711", "Euro (EUR)", "Sparkasse", "review_required"),
            ("2026-03-06|1234.56|Kunde Meier|Anzahlung BMW X5", date(2026, 3, 6), D("1234.56"), "Kunde Meier",
             "Anzahlung BMW X5", "Euro (EUR)", "Sparkasse", "review_required"),
            ("2026-03-07|-12500.00|Shell|Tanken", date(2026, 3, 7), D("-12500.00"), "Shell",
             "Tanken", "Euro (EUR)", "Sparkasse", "review_required"),
            ("2026-03-08|100.00|US Partner|Invoice 9", date(2026, 3, 8), D("100.00"), "US Partner",
             "Invoice 9", "US Dollar (USD)", "Sparkasse", "review_required"),
            (f"2026-03-09|-450.00|Spedition Nord|{long_purpose[:50]}", date(2026, 3, 9), D("-450.00"),
             "Spedition Nord", long_purpose, "Euro (EUR)", "Sparkasse", "review_required"),
            ("2026-03-10|-3.50||Kontofuehrung", date(2026, 3, 10), D("-3.50"), "",
             "Kontofuehrung", "Euro (EUR)", "Sparkasse", "review_required"),
            ("2026-03-11|1234.56|Kunde Ost|Rest", date(2026, 3, 11), D("1234.56"), "Kunde Ost",
             "Rest", "Euro (EUR)", "Sparkasse", "review_required"),
        ])
        self.assertTrue(Currency.objects.filter(business=self.business_a, code="USD", name="US Dollar").exists())

    def test_new_rows_are_numbered_after_the_highest_number(self):
        highest = Transaction.objects.filter(business=self.business_a).order_by("-internal_id")[0].internal_id
        self.ok(HEADER + "05.03.2026;A;-1,00;EUR;a\n05.03.2026;B;-2,00;EUR;b\n")
        numbers = list(Transaction.objects.filter(business=self.business_a, datetime__isnull=False)
                       .order_by("internal_id").values_list("internal_id", flat=True))
        self.assertEqual(numbers, [(highest or 0) + 1, (highest or 0) + 2])

    def test_importing_the_same_file_twice_adds_nothing(self):
        body = HEADER + "05.03.2026;A;-1,00;EUR;a\n06.03.2026;B;2,00;EUR;b\n"
        self.ok(body)
        again = self.ok(body)
        self.assertEqual((again["created_count"], again["updated_count"]), (0, 0))
        self.assertEqual(again["message"], "Import completed: 2 unchanged")
        self.assertEqual(len(self.rows()), 2)

    def test_reimport_with_another_payment_method_updates_the_method(self):
        body = HEADER + "05.03.2026;A;-1,00;EUR;a\n06.03.2026;B;2,00;EUR;b\n"
        self.ok(body)
        again = self.ok(body, method=self.payment_method_a.id)
        self.assertEqual((again["created_count"], again["updated_count"]), (0, 2))
        self.assertEqual(again["message"], "Import completed: 2 updated (method)")
        self.assertEqual({r[6] for r in self.rows()}, {"Cash"})

    def test_method_that_is_not_an_id_is_stored_as_given(self):
        self.ok(HEADER + "05.03.2026;A;-1,00;EUR;a\n", method="volksbank")
        self.assertEqual(self.rows()[0][6], "volksbank")

    def test_bank_id_is_the_key(self):
        body = HEADER_ID + (
            "10.03.2026;A;-10,00;EUR;x;2026-03-10-08.00.00.000001\n"
            "10.03.2026;A;-10,00;EUR;x;2026-03-10-08.00.00.000002\n"
            "10.03.2026;B;-20,00;EUR;y;2026-03-10-08.00.00.000003\n"
        )
        self.assertEqual(self.ok(body)["created_count"], 3)
        self.assertEqual(self.keys(), [
            "2026-03-10-08.00.00.000001", "2026-03-10-08.00.00.000002", "2026-03-10-08.00.00.000003"])
        self.assertEqual(self.ok(body)["created_count"], 0)

    def test_same_bank_id_with_another_amount_is_kept_under_id_and_amount(self):
        self.ok(HEADER_ID + "10.03.2026;A;-10,00;EUR;x;ID-1\n")
        self.assertEqual(self.ok(HEADER_ID + "10.03.2026;A;-12,00;EUR;x;ID-1\n")["created_count"], 1)
        self.assertEqual(self.keys(), ["ID-1", "ID-1|-12.00"])

    def test_same_bank_id_twice_in_one_file_is_one_booking(self):
        result = self.ok(HEADER_ID + "10.03.2026;A;-10,00;EUR;x;ID-1\n10.03.2026;A;-10,00;EUR;x;ID-1\n")
        self.assertEqual(result["created_count"], 1)
        self.assertEqual(result["message"], "Import completed: 1 created, 1 unchanged")

    def test_rows_stored_under_the_old_key_are_found_by_a_file_with_bank_ids(self):
        self.ok(HEADER + "10.03.2026;A;-10,00;EUR;x\n")
        result = self.ok(HEADER_ID + "10.03.2026;A;-10,00;EUR;x;ID-1\n", method=self.payment_method_a.id)
        self.assertEqual((result["created_count"], result["updated_count"]), (0, 1))
        self.assertEqual(self.keys(), ["2026-03-10|-10.00|A|x"])

    def test_rows_keyed_by_the_parser_before_25_nov_are_found(self):
        self.stored("2026-03-05|1.234|Payee|p", date(2026, 3, 5), "1234.00", "Payee", "p")
        self.stored("2026-03-05|-50.5|Payee|q", date(2026, 3, 5), "-50.50", "Payee", "q")
        result = self.ok(HEADER + "05.03.2026;Payee;1.234;EUR;p\n05.03.2026;Payee;-50,5;EUR;q\n")
        self.assertEqual(result["created_count"], 0)

    def test_bad_rows_are_reported_and_the_rest_imported(self):
        body = HEADER + (
            "05.03.2026;A;-1,00;EUR;a\n"
            "abc;B;-2,00;EUR;b\n"
            "06.03.2026;C;x,yz;EUR;c\n"
        )
        result = self.ok(body)
        self.assertEqual((result["created_count"], result["error_count"]), (1, 2))
        self.assertEqual(
            result["message"],
            "Import completed: 1 created, 2 errors. First errors: Row 3: Invalid date 'abc'; "
            "Row 4: Failed to parse amount 'x,yz'")

    def test_file_without_date_or_amount_column_is_refused(self):
        res = self.post("Foo;Bar\n1;2\n")
        self.assertEqual(res.status_code, 400)
        self.assertTrue(res.json()["detail"].startswith("CSV file is missing essential transaction columns."))

    def test_windows_encoded_file(self):
        self.ok(HEADER + "05.03.2026;Müller & Söhne;-5,00;EUR;Gebühr\n", encoding="cp1252")
        self.assertEqual(self.rows()[0][3:5], ("Müller & Söhne", "Gebühr"))

    def test_activity_log_for_a_manual_import(self):
        self.ok(HEADER + "05.03.2026;A;-1,00;EUR;a\n", name="sparkasse_maerz.csv")
        log = ActivityLog.objects.filter(business=self.business_a, entity_type="transaction").latest("id")
        # 29 Nov 2026: every format is logged as a bank file import (was "StarMoney Import: Sparkasse")
        self.assertEqual(log.entity_name, "Bank file import: Sparkasse")
        self.assertEqual(log.user, self.manager_a)
        self.assertIn("sparkasse_maerz.csv", log.details)

    def test_rows_go_to_the_importing_business_only(self):
        self.ok(HEADER + "05.03.2026;A;-1,00;EUR;a\n")
        self.client.logout()
        self.login_manager_b()
        self.ok(HEADER + "05.03.2026;A;-1,00;EUR;a\n", method=self.payment_method_b.id)
        self.assertEqual(self.keys(self.business_b), ["2026-03-05|-1.00|A|a"])
        self.assertEqual(self.rows(self.business_b)[0][5], "Euro (EUR)")
        self.assertEqual(len(self.rows()), 1)

    def test_employee_without_transactions_access_gets_403(self):
        User.objects.create_user(username="no_tx", password="testpass123", business=self.business_a,
                                 is_manager=False, transactions_access=False)
        self.client.logout()
        self.client.login(username="no_tx", password="testpass123")
        self.assertEqual(self.post(HEADER + "05.03.2026;A;-1,00;EUR;a\n").status_code, 403)
        self.assertEqual(self.rows(), [])


class CountingTests(ImportTestBase):
    """Identical rows without a bank reference: keep both ("Your yes needed" item 5, audit checks D4/D5)."""

    def test_two_identical_rows_are_both_kept(self):
        row = "05.03.2026;Waschpark;-12,00;EUR;Autowaesche\n"
        self.assertEqual(self.ok(HEADER + row + row)["created_count"], 2)
        self.assertEqual(self.keys(), [
            "2026-03-05|-12.00|Waschpark|Autowaesche", "2026-03-05|-12.00|Waschpark|Autowaesche|#2"])

    def test_three_identical_rows_get_numbers_2_and_3(self):
        row = "05.03.2026;Waschpark;-12,00;EUR;Autowaesche\n"
        self.ok(HEADER + row * 3)
        self.assertEqual([k.rsplit("|", 1)[-1] for k in self.keys()], ["Autowaesche", "#2", "#3"])

    def test_importing_the_same_file_again_adds_nothing(self):
        row = "05.03.2026;Waschpark;-12,00;EUR;Autowaesche\n"
        self.ok(HEADER + row + row)
        again = self.ok(HEADER + row + row)
        self.assertEqual((again["created_count"], again["updated_count"]), (0, 0))
        self.assertEqual(len(self.rows()), 2)

    def test_rows_stored_before_counting_are_not_added_again(self):
        # Before 28 Nov the second identical row was dropped, so the app holds the first row only.
        self.stored("2026-03-05|-12.00|Waschpark|Autowaesche", date(2026, 3, 5), "-12.00", "Waschpark",
                    "Autowaesche")
        row = "05.03.2026;Waschpark;-12,00;EUR;Autowaesche\n"
        self.assertEqual(self.ok(HEADER + row)["created_count"], 0)
        self.assertEqual(self.ok(HEADER + row + row)["created_count"], 1)
        self.assertEqual(self.ok(HEADER + row + row)["created_count"], 0)

    def test_payments_differing_only_late_in_the_purpose_are_both_kept(self):
        body = HEADER + (
            f"05.03.2026;Spedition Nord;-450,00;EUR;{LONG_STEM}VIN 11111\n"
            f"05.03.2026;Spedition Nord;-450,00;EUR;{LONG_STEM}VIN 22222\n"
        )
        self.assertEqual(self.ok(body)["created_count"], 2)
        self.assertEqual(self.ok(body)["created_count"], 0)
        self.assertEqual([r[4][-5:] for r in self.rows()], ["11111", "22222"])


class LooseMatchTests(ImportTestBase):
    """A new bank reference with the same day, amount and name as a stored row is the same booking."""

    def test_booking_with_a_new_reference_matches_the_stored_row(self):
        self.stored("OLD-REF-1", date(2026, 3, 5), "-49.99", "Telekom GmbH", "Rechnung 4711")
        result = self.ok(HEADER_ID + "05.03.2026;TELEKOM GMBH;-49,99;EUR;RE 4711 Kd 99;NEW-1\n",
                         method=self.payment_method_a.id)
        self.assertEqual((result["created_count"], result["updated_count"]), (0, 1))
        self.assertEqual(self.keys(), ["OLD-REF-1"])

    def test_rows_stored_without_reference_match_too(self):
        self.ok(HEADER + "05.03.2026;Telekom GmbH;-49,99;EUR;Rechnung 4711\n")
        result = self.ok(HEADER_ID + "05.03.2026;Telekom GmbH;-49,99;EUR;Rechnung 4711 Kundennr 99;NEW-1\n")
        self.assertEqual(result["created_count"], 0)

    def test_identical_bookings_are_counted(self):
        self.stored("OLD-1", date(2026, 3, 5), "-12.00", "Waschpark", "Autowaesche")
        self.stored("OLD-2", date(2026, 3, 5), "-12.00", "Waschpark", "Autowaesche")
        row = "05.03.2026;Waschpark;-12,00;EUR;Autowaesche;"
        self.assertEqual(self.ok(HEADER_ID + row + "NEW-1\n" + row + "NEW-2\n")["created_count"], 0)
        self.assertEqual(self.ok(HEADER_ID + row + "NEW-1\n" + row + "NEW-2\n" + row + "NEW-3\n")["created_count"], 1)
        self.assertEqual(sorted(self.keys()), ["NEW-3", "OLD-1", "OLD-2"])

    def test_a_stored_row_matched_by_its_reference_is_not_matched_again(self):
        self.stored("REF-A", date(2026, 3, 5), "-12.00", "Waschpark", "Autowaesche")
        row = "05.03.2026;Waschpark;-12,00;EUR;Autowaesche;"
        self.assertEqual(self.ok(HEADER_ID + row + "REF-B\n" + row + "REF-A\n")["created_count"], 1)
        self.assertEqual(sorted(self.keys()), ["REF-A", "REF-B"])

    def test_a_csv_without_references_after_camt_adds_nothing(self):
        # 29 Nov 2026 (owner's choice): a row without a reference matches a stored row that has one
        self.stored("CAMT-REF-1", date(2026, 3, 5), "-49.99", "Telekom GmbH", "Rechnung 4711 Kundennr 99")
        result = self.ok(HEADER + "05.03.2026;Telekom GmbH;-49,99;EUR;Rechnung 4711\n")
        self.assertEqual(result["created_count"], 0)
        self.assertEqual(self.keys(), ["CAMT-REF-1"])

    def test_rows_without_references_are_never_glued_together(self):
        # Same day, amount and name, but another purpose and no references on either side: two bookings
        self.ok(HEADER + "05.03.2026;Waschpark;-12,00;EUR;Autowaesche\n")
        self.assertEqual(self.ok(HEADER + "05.03.2026;Waschpark;-12,00;EUR;Innenreinigung\n")["created_count"], 1)
        self.assertEqual(len(self.rows()), 2)

    def test_rows_typed_in_by_hand_are_never_matched(self):
        Transaction.objects.create(business=self.business_a, date=date(2026, 3, 5), amount=D("-49.99"),
                                   from_or_to="Telekom GmbH", method="cash")
        result = self.ok(HEADER_ID + "05.03.2026;Telekom GmbH;-49,99;EUR;Rechnung;NEW-1\n")
        self.assertEqual(result["created_count"], 1)

    def test_other_day_amount_or_name_is_another_booking(self):
        self.stored("OLD-1", date(2026, 3, 5), "-49.99", "Telekom GmbH")
        body = HEADER_ID + (
            "06.03.2026;Telekom GmbH;-49,99;EUR;r;NEW-1\n"
            "05.03.2026;Telekom GmbH;-49,98;EUR;r;NEW-2\n"
            "05.03.2026;Vodafone GmbH;-49,99;EUR;r;NEW-3\n"
        )
        self.assertEqual(self.ok(body)["created_count"], 3)

    def test_name_normalising(self):
        self.assertEqual(normalise_name("  Müller & Söhne GmbH. "), "müllersöhnegmbh")
        self.assertEqual(len(normalise_name("A" * 50)), 30)


# =============================================================================
# Phase 2: CAMT, MT940, detection, bank account recognition, inspect/import endpoints, history
# =============================================================================

OWN_IBAN = "DE89370400440532013000"

CAMT_053_V2 = f"""<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02">
 <BkToCstmrStmt>
  <GrpHdr><MsgId>M1</MsgId><CreDtTm>2026-03-06T08:00:00</CreDtTm></GrpHdr>
  <Stmt>
   <Id>S1</Id>
   <Acct><Id><IBAN>{OWN_IBAN}</IBAN></Id><Ccy>EUR</Ccy></Acct>
   <Ntry>
    <Amt Ccy="EUR">49.99</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts>BOOK</Sts>
    <BookgDt><Dt>2026-03-05</Dt></BookgDt><ValDt><Dt>2026-03-04</Dt></ValDt>
    <AcctSvcrRef>REF-0001</AcctSvcrRef>
    <NtryDtls><TxDtls>
     <RltdPties><Dbtr><Nm>Autohaus Test</Nm></Dbtr><Cdtr><Nm>Telekom GmbH</Nm></Cdtr>
      <CdtrAcct><Id><IBAN>DE02 1203 0000 0000 2020 51</IBAN></Id></CdtrAcct></RltdPties>
     <RmtInf><Ustrd>Rechnung 4711</Ustrd><Ustrd>Kundennr 99</Ustrd></RmtInf>
    </TxDtls></NtryDtls>
   </Ntry>
   <Ntry>
    <Amt Ccy="EUR">1234.56</Amt><CdtDbtInd>CRDT</CdtDbtInd><Sts>BOOK</Sts>
    <BookgDt><Dt>2026-03-06</Dt></BookgDt>
    <NtryDtls><TxDtls><Refs><AcctSvcrRef>TX-REF-2</AcctSvcrRef></Refs>
     <RltdPties><Dbtr><Nm>Kunde Meier</Nm></Dbtr><Cdtr><Nm>Autohaus Test</Nm></Cdtr></RltdPties>
     <RmtInf><Ustrd>Anzahlung BMW X5</Ustrd></RmtInf></TxDtls></NtryDtls>
   </Ntry>
   <Ntry>
    <Amt Ccy="EUR">10.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts>PDNG</Sts>
    <BookgDt><Dt>2026-03-06</Dt></BookgDt><AcctSvcrRef>REF-PENDING</AcctSvcrRef>
   </Ntry>
   <Ntry>
    <Amt Ccy="EUR">300.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts>BOOK</Sts>
    <BookgDt><Dt>2026-03-06</Dt></BookgDt><AcctSvcrRef>REF-0003</AcctSvcrRef>
    <NtryDtls>
     <TxDtls><RltdPties><Cdtr><Nm>Lieferant A</Nm></Cdtr></RltdPties><RmtInf><Ustrd>Teil 1</Ustrd></RmtInf></TxDtls>
     <TxDtls><RltdPties><Cdtr><Nm>Lieferant B</Nm></Cdtr></RltdPties><RmtInf><Ustrd>Teil 2</Ustrd></RmtInf></TxDtls>
    </NtryDtls>
   </Ntry>
   <Ntry>
    <NtryRef>NREF-9</NtryRef>
    <Amt Ccy="EUR">3.50</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts>BOOK</Sts>
    <BookgDt><Dt>2026-03-06</Dt></BookgDt>
    <AddtlNtryInf>Kontofuehrung</AddtlNtryInf>
   </Ntry>
  </Stmt>
 </BkToCstmrStmt>
</Document>
"""

CAMT_053_V8 = """<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08">
 <BkToCstmrStmt>
  <GrpHdr><MsgId>M2</MsgId><CreDtTm>2026-03-08T08:00:00</CreDtTm></GrpHdr>
  <Stmt>
   <Id>S2</Id>
   <Acct><Id><Othr><Id>1234567890</Id></Othr></Id></Acct>
   <Ntry>
    <Amt Ccy="USD">100.00</Amt><CdtDbtInd>CRDT</CdtDbtInd><Sts><Cd>BOOK</Cd></Sts>
    <BookgDt><DtTm>2026-03-07T10:15:00+01:00</DtTm></BookgDt><AcctSvcrRef>R8-1</AcctSvcrRef>
    <NtryDtls><TxDtls><RltdPties><Dbtr><Pty><Nm>US Partner Inc</Nm></Pty></Dbtr></RltdPties>
     <RmtInf><Ustrd>Invoice 9</Ustrd></RmtInf></TxDtls></NtryDtls>
   </Ntry>
   <Ntry>
    <Amt Ccy="EUR">20.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts><Cd>BOOK</Cd></Sts>
    <BookgDt><Dt>2026-03-07</Dt></BookgDt>
    <NtryDtls><TxDtls><RltdPties><Cdtr><Pty><Nm></Nm></Pty></Cdtr><UltmtCdtr><Nm>Endempfaenger AG</Nm></UltmtCdtr>
     </RltdPties></TxDtls></NtryDtls>
   </Ntry>
   <Ntry>
    <Amt Ccy="EUR">5.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts><Cd>INFO</Cd></Sts>
    <BookgDt><Dt>2026-03-07</Dt></BookgDt>
   </Ntry>
  </Stmt>
 </BkToCstmrStmt>
</Document>
"""

CAMT_052 = f"""<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.052.001.02">
 <BkToCstmrAcctRpt>
  <GrpHdr><MsgId>M3</MsgId><CreDtTm>2026-03-09T12:00:00</CreDtTm></GrpHdr>
  <Rpt>
   <Id>R1</Id>
   <Acct><Id><IBAN>{OWN_IBAN}</IBAN></Id></Acct>
   <Ntry><Amt Ccy="EUR">12.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts>BOOK</Sts><BookgDt><Dt>2026-03-09</Dt></BookgDt>
    <NtryDtls><TxDtls><RltdPties><Cdtr><Nm>Waschpark</Nm></Cdtr></RltdPties></TxDtls></NtryDtls></Ntry>
   <Ntry><Amt Ccy="EUR">12.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts>PDNG</Sts><BookgDt><Dt>2026-03-09</Dt></BookgDt></Ntry>
  </Rpt>
 </BkToCstmrAcctRpt>
</Document>
"""

MT940_TEXT = (
    ":20:STARTUMSE\r\n"
    ":25:37040044/0532013000\r\n"
    ":28C:00001/001\r\n"
    ":60F:C260304EUR1000,00\r\n"
    ":61:2603050305DR49,99NMSCNONREF//BANKREF001\r\n"
    ":86:177?00SEPA UEBERWEISUNG?20EREF+NOTPROVIDED ?21SVWZ+Rechnung 4711 Kundenn\r\n"
    "r 99?30COBADEFFXXX?31DE02 1203 0000 0000 2020 51?32Telekom GmbH\r\n"
    ":61:260306CR1234,56NTRFKREF123\r\n"
    ":86:166?00GUTSCHRIFT?20Anzahlung BMW X5?32Kunde?33 Meier\r\n"
    ":61:2603060306RD12,00NMSCNONREF\r\n"
    ":86:Rueckbuchung Lastschrift\r\n"
    "ohne Struktur\r\n"
    ":62F:C260306EUR2196,57\r\n"
    "-\r\n"
    ":20:STARTUMSE\r\n"
    f":25:{OWN_IBAN}\r\n"
    ":28C:00002/001\r\n"
    ":60F:C261231EUR100,00\r\n"
    ":61:2701021231DR5,00NMSCNONREF//BANKREF002\r\n"
    ":86:805?00ENTGELT?20Kontofuehrung\r\n"
    ":61:261231RC7,00NMSCNONREF\r\n"
    ":86:Storno\r\n"
    ":62F:C270102EUR88,00\r\n"
    "-\r\n"
)

STARMONEY_ONE_ROW = (HEADER + "05.03.2026;A;-1,00;EUR;a\n").encode()


def zip_of(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return buffer.getvalue()


class CamtTests(BaseTestCase):
    def test_camt_053_version_02(self):
        bank_file = parse_file(CAMT_053_V2.encode(), "auszug.xml")
        self.assertEqual(bank_file.format_key, "camt")
        self.assertEqual(bank_file.own_accounts, {OWN_IBAN})
        rows = bank_file.rows
        self.assertEqual(len(rows), 4, "the pending entry must be left out")
        self.assertEqual([r.amount for r in rows], [D("-49.99"), D("1234.56"), D("-300.00"), D("-3.50")])
        self.assertEqual([r.bank_reference for r in rows], ["REF-0001", "TX-REF-2", "REF-0003", "NREF-9"])
        self.assertEqual([r.name for r in rows], ["Telekom GmbH", "Kunde Meier", "Lieferant A", ""])
        self.assertEqual([r.description for r in rows],
                         ["Rechnung 4711 Kundennr 99", "Anzahlung BMW X5", "Teil 1 Teil 2", "Kontofuehrung"])
        self.assertEqual(rows[0].purpose_first_line, "Rechnung 4711")
        self.assertEqual((rows[0].booking_date, rows[0].value_date), (date(2026, 3, 5), date(2026, 3, 4)))
        self.assertEqual(rows[0].iban, "DE02120300000000202051")
        self.assertEqual({r.currency for r in rows}, {"EUR"})

    def test_camt_053_version_08(self):
        rows = parse_file(CAMT_053_V8.encode(), "auszug.xml").rows
        self.assertEqual(len(rows), 2, "the INFO entry must be left out")
        self.assertEqual((rows[0].booking_date, rows[0].amount, rows[0].currency, rows[0].name),
                         (date(2026, 3, 7), D("100.00"), "USD", "US Partner Inc"))
        self.assertEqual((rows[1].name, rows[1].bank_reference), ("Endempfaenger AG", ""))
        self.assertEqual(rows[0].own_account, "1234567890")

    def test_camt_052_report(self):
        rows = parse_file(CAMT_052.encode(), "report.xml").rows
        self.assertEqual([(r.amount, r.name) for r in rows], [(D("-12.00"), "Waschpark")])

    def test_zip_with_two_xml_files(self):
        data = zip_of({"a/auszug1.xml": CAMT_053_V2, "auszug2.xml": CAMT_053_V8, "readme.txt": "x",
                       "__MACOSX/._auszug1.xml": "junk"})
        bank_file = parse_file(data, "auszuege.zip")
        self.assertEqual(len(bank_file.rows), 6)
        self.assertEqual(bank_file.own_accounts, {OWN_IBAN, "1234567890"})

    def test_zip_with_too_many_files_is_refused(self):
        data = zip_of({f"f{i}.xml": "<a/>" for i in range(camt_module.MAX_ZIP_FILES + 1)})
        with self.assertRaises(BankFileError) as caught:
            parse_file(data, "many.zip")
        self.assertEqual(caught.exception.code, "zip_too_big")

    def test_zip_bomb_is_refused(self):
        data = zip_of({"big.xml": "<a>" + "0" * 5000 + "</a>"})
        with mock.patch.object(camt_module, "MAX_ZIP_BYTES", 1000):
            with self.assertRaises(BankFileError) as caught:
                parse_file(data, "bomb.zip")
        self.assertEqual(caught.exception.code, "zip_too_big")

    def test_xml_with_entities_is_refused(self):
        evil = ('<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol"><!ENTITY lol2 "&lol;&lol;&lol;">]>'
                '<Document><BkToCstmrStmt><Stmt><Ntry><AddtlNtryInf>&lol2;</AddtlNtryInf></Ntry></Stmt>'
                '</BkToCstmrStmt></Document>')
        with self.assertRaises(BankFileError) as caught:
            parse_file(evil.encode(), "evil.xml")
        self.assertEqual(caught.exception.code, "unsafe_xml")

    def test_xml_that_is_no_bank_statement(self):
        with self.assertRaises(BankFileError) as caught:
            parse_file(b'<?xml version="1.0"?><Invoice><ID>1</ID></Invoice>', "rechnung.xml")
        self.assertEqual(caught.exception.code, "unknown_format")

    def test_broken_zip(self):
        with self.assertRaises(BankFileError) as caught:
            parse_file(b"PK\x03\x04broken", "x.zip")
        self.assertEqual(caught.exception.code, "unreadable_file")


class Mt940Tests(BaseTestCase):
    def test_rows(self):
        bank_file = parse_file(MT940_TEXT.encode("cp1252"), "umsaetze.sta")
        self.assertEqual(bank_file.format_key, "mt940")
        self.assertEqual(bank_file.own_accounts, {"37040044/0532013000", OWN_IBAN})
        rows = bank_file.rows
        self.assertEqual([(r.booking_date, r.amount) for r in rows], [
            (date(2026, 3, 5), D("-49.99")),
            (date(2026, 3, 6), D("1234.56")),
            (date(2026, 3, 6), D("12.00")),     # RD: a reversed debit is money in
            (date(2026, 12, 31), D("-5.00")),  # value date 02.01.2027, entry date 31.12. of the year before
            (date(2026, 12, 31), D("-7.00")),  # RC: a reversed credit is money out
        ])
        self.assertEqual([r.bank_reference for r in rows], ["BANKREF001", "KREF123", "", "BANKREF002", ""])
        self.assertEqual([r.name for r in rows], ["Telekom GmbH", "Kunde Meier", "", "", ""])
        self.assertEqual(rows[0].description, "EREF+NOTPROVIDED SVWZ+Rechnung 4711 Kundennr 99")
        self.assertEqual(rows[0].iban, "DE02120300000000202051")
        self.assertEqual(rows[2].description, "Rueckbuchung Lastschrift ohne Struktur")
        self.assertEqual(rows[3].description, "Kontofuehrung")
        self.assertEqual(rows[4].own_account, OWN_IBAN)

    def test_mt942_is_refused(self):
        text = ":20:X\n:25:37040044/0532013000\n:34F:EURD0,\n:61:260305D1,00NMSCNONREF\n:86:x\n"
        with self.assertRaises(BankFileError) as caught:
            parse_file(text.encode(), "heute.sta")
        self.assertEqual(caught.exception.code, "unknown_format")


class DetectionTests(BaseTestCase):
    def test_format_order(self):
        self.assertEqual(detect_format(CAMT_053_V2.encode()), "camt")
        self.assertEqual(detect_format(zip_of({"a.xml": CAMT_052})), "camt")
        self.assertEqual(detect_format(MT940_TEXT.encode()), "mt940")
        self.assertEqual(detect_format(STARMONEY_ONE_ROW), "starmoney_csv")
        self.assertEqual(detect_format(b"Date,Amount,Payee\n2026-03-05,-1.00,A\n"), "unknown_csv")

    def test_the_content_wins_over_the_file_name(self):
        self.assertEqual(parse_file(MT940_TEXT.encode(), "export.csv").format_key, "mt940")
        self.assertEqual(parse_file(STARMONEY_ONE_ROW, "x.xml").format_key, "starmoney_csv")

    def test_account_numbers(self):
        self.assertTrue(accounts_match("DE89 3704 0044 0532 0130 00", OWN_IBAN))
        self.assertTrue(accounts_match(OWN_IBAN, "532013000"))
        self.assertTrue(accounts_match(OWN_IBAN, "37040044/0532013000"))
        self.assertTrue(accounts_match("37040044/0532013000", "532013000"))
        self.assertFalse(accounts_match(OWN_IBAN, "13000"))
        self.assertFalse(accounts_match(OWN_IBAN, "DE02120300000000202051"))
        self.assertFalse(accounts_match("37040044/0532013000", "12030000/0532013000"))
        self.assertEqual(accounts_in_file_name(f"umsaetze_{OWN_IBAN}_20260305.xml"), [OWN_IBAN])
        self.assertEqual(accounts_in_file_name("Konto_0532013000_2026-03.csv"), ["0532013000"])


class AccountRecognitionTests(ImportTestBase):
    def setUp(self):
        super().setUp()
        self.volksbank = PaymentMethod.objects.create(business=self.business_a, name="Volksbank")
        self.camt = parse_file(CAMT_053_V2.encode(), "auszug.xml")

    def rule(self, method, account_ids="", name_words=""):
        return BankAccountRule.objects.create(business=self.business_a, payment_method=method,
                                              account_ids=account_ids, name_words=name_words)

    def match(self, bank_file, filename, format_payment_method=None):
        rules = BankAccountRule.objects.filter(business=self.business_a).select_related("payment_method")
        return match_account(rules, bank_file, filename, format_payment_method)

    def test_account_inside_the_file(self):
        self.rule(self.sparkasse, account_ids="DE89 3704 0044 0532 0130 00", name_words="volksbank")
        self.rule(self.volksbank, name_words="volksbank")
        found = self.match(self.camt, "volksbank.xml")
        self.assertEqual((found.payment_method, found.matched_by), (self.sparkasse, "file_account"))

    def test_mt940_bank_code_and_account_number(self):
        self.rule(self.sparkasse, account_ids="532013000")
        mt940 = parse_file(MT940_TEXT.encode(), "x.sta")
        self.assertEqual(self.match(mt940, "x.sta").payment_method, self.sparkasse)

    def test_account_number_in_the_file_name(self):
        self.rule(self.sparkasse, account_ids="0532013000")
        found = self.match(parse_file(STARMONEY_ONE_ROW, "x.csv"), "Umsaetze_0532013000.csv")
        self.assertEqual((found.payment_method, found.matched_by), (self.sparkasse, "file_name_account"))

    def test_name_word_in_the_file_name(self):
        self.rule(self.volksbank, name_words="vb, volksbank")
        found = self.match(parse_file(STARMONEY_ONE_ROW, "x.csv"), "Export_Volksbank_Maerz.csv")
        self.assertEqual((found.payment_method, found.matched_by), (self.volksbank, "name_word"))

    def test_a_rule_for_other_accounts_does_not_win_by_its_name_word(self):
        self.rule(self.volksbank, account_ids="DE02120300000000202051", name_words="auszug")
        found = self.match(self.camt, "auszug.xml")
        self.assertIsNone(found.payment_method)
        self.assertEqual(found.account, OWN_IBAN)

    def test_saved_format_link(self):
        found = self.match(parse_file(STARMONEY_ONE_ROW, "x.csv"), "x.csv", format_payment_method=self.volksbank)
        self.assertEqual((found.payment_method, found.matched_by), (self.volksbank, "format"))

    def test_unknown_and_ambiguous(self):
        self.assertIsNone(self.match(self.camt, "auszug.xml").payment_method)
        self.rule(self.sparkasse, name_words="bank")
        self.rule(self.volksbank, name_words="export")
        found = self.match(BankFile(format_key="starmoney_csv"), "bank_export.csv")
        self.assertEqual((found.payment_method, found.matched_by), (None, "ambiguous"))

    def test_inactive_payment_method_is_ignored(self):
        self.rule(self.volksbank, account_ids=OWN_IBAN)
        self.volksbank.is_active = False
        self.volksbank.save()
        self.assertIsNone(self.match(self.camt, "auszug.xml").payment_method)


class BankFileEndpointTests(ImportTestBase):
    def upload(self, path, data, name, **fields):
        return self.client.post(f"/api/bank-files/{path}", {
            "file": SimpleUploadedFile(name, data, content_type="application/octet-stream"), **fields})

    def test_inspect_a_camt_file(self):
        res = self.upload("inspect", CAMT_053_V2.encode(), "auszug.xml")
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertEqual((body["format_key"], body["row_count"], body["new_count"], body["known_count"]),
                         ("camt", 4, 4, 0))
        self.assertEqual(body["own_accounts"], [OWN_IBAN])
        self.assertEqual((body["payment_method_id"], body["already_imported"]), (None, False))
        self.assertEqual((body["first_date"], body["last_date"]), ("2026-03-05", "2026-03-06"))
        self.assertEqual(body["preview"][0]["name"], "Telekom GmbH")
        self.assertEqual(D(str(body["preview"][0]["amount"])), D("-49.99"))
        self.assertEqual(self.rows(), [], "inspect must not save anything")

    def test_inspect_an_unknown_csv(self):
        res = self.upload("inspect", b"Date,Amount\n2026-03-05,-1.00\n", "bank.csv")
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        # Phase 3: an unknown CSV comes with guessed settings and the rows as they would read it
        self.assertEqual((body["format_key"], body["row_count"], body["new_count"]), ("unknown_csv", 1, 0))
        self.assertEqual(body["guess"]["settings"]["columns"]["amount"], 1)

    def test_inspect_an_unreadable_file(self):
        res = self.upload("inspect", b"PK\x03\x04broken", "x.zip")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["code"], "unreadable_file")

    def test_import_without_a_known_bank_account_is_refused(self):
        res = self.upload("import", CAMT_053_V2.encode(), "auszug.xml")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.json()["code"], "unknown_account")
        self.assertEqual(self.rows(), [])
        self.assertFalse(BankFileImport.objects.exists())

    def test_import_with_a_chosen_bank_account_and_history(self):
        res = self.upload("import", CAMT_053_V2.encode(), "auszug.xml", payment_method_id=self.sparkasse.id)
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertEqual((body["created_count"], body["format_key"], body["payment_method_name"]),
                         (4, "camt", "Sparkasse"))
        self.assertEqual(self.keys(), ["REF-0001", "TX-REF-2", "REF-0003", "NREF-9"])
        self.assertEqual(self.rows()[0][4], "Rechnung 4711 Kundennr 99")
        history = BankFileImport.objects.get(business=self.business_a)
        self.assertEqual((history.format_key, history.payment_method, history.source, history.status,
                          history.created_count, history.imported_by, history.file_name),
                         ("camt", self.sparkasse, "upload", "imported", 4, self.manager_a, "auszug.xml"))
        log = ActivityLog.objects.filter(business=self.business_a, entity_type="transaction").latest("id")
        self.assertEqual(log.entity_name, "Bank file import: Sparkasse")

        again = self.upload("inspect", CAMT_053_V2.encode(), "copy.xml").json()
        self.assertEqual((again["already_imported"], again["new_count"], again["known_count"]), (True, 0, 4))
        second = self.upload("import", CAMT_053_V2.encode(), "copy.xml", payment_method_id=self.sparkasse.id)
        self.assertEqual(second.json()["created_count"], 0)

    def test_import_finds_the_bank_account_by_its_rule(self):
        BankAccountRule.objects.create(business=self.business_a, payment_method=self.sparkasse,
                                       account_ids="DE89 3704 0044 0532 0130 00")
        inspected = self.upload("inspect", MT940_TEXT.encode(), "umsaetze.sta").json()
        self.assertEqual((inspected["payment_method_name"], inspected["matched_by"]), ("Sparkasse", "file_account"))
        res = self.upload("import", MT940_TEXT.encode(), "umsaetze.sta", source="folder", is_auto_sync="true")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(res.json()["created_count"], 5)
        self.assertEqual({r[6] for r in self.rows()}, {"Sparkasse"})
        self.assertEqual(BankFileImport.objects.get().source, "folder")
        log = ActivityLog.objects.filter(business=self.business_a, entity_type="transaction").latest("id")
        self.assertEqual((log.entity_name, log.user), ("Bank file auto-import: Sparkasse", None))

    def test_the_old_endpoint_takes_camt_files_too(self):
        result = self.ok(CAMT_053_V2.encode(), name="auszug.xml")
        self.assertEqual(result["created_count"], 4)
        self.assertEqual(BankFileImport.objects.get().payment_method, self.sparkasse)

    def test_switching_from_starmoney_csv_to_camt_adds_nothing(self):
        self.ok(HEADER_ID + (
            "05.03.2026;Telekom GmbH;-49,99;EUR;Rechnung 4711;2026-03-05-10.00.00.000001\n"
            "06.03.2026;Kunde Meier;1.234,56;EUR;Anzahlung BMW X5;2026-03-06-10.00.00.000002\n"
            "06.03.2026;Lieferant A;-300,00;EUR;Teil 1;2026-03-06-10.00.00.000003\n"
            "06.03.2026;;-3,50;EUR;Kontofuehrung;2026-03-06-10.00.00.000004\n"
        ))
        res = self.upload("import", CAMT_053_V2.encode(), "auszug.xml", payment_method_id=self.sparkasse.id)
        self.assertEqual((res.json()["created_count"], res.json()["updated_count"]), (0, 0))
        self.assertEqual(len(self.rows()), 4)

    def test_a_reused_reference_for_another_booking_is_kept(self):
        body = HEADER_ID + (
            "05.03.2026;A;-10,00;EUR;x;BANKREF\n"
            "05.03.2026;B;-10,00;EUR;y;BANKREF\n"
            "05.03.2026;B;-10,00;EUR;y;BANKREF\n"
        )
        self.assertEqual(self.ok(body)["created_count"], 2)
        self.assertEqual(self.keys(), ["BANKREF", "BANKREF|#2"])
        self.assertEqual(self.ok(body)["created_count"], 0)

    def test_another_business_cannot_see_or_use_anything(self):
        BankAccountRule.objects.create(business=self.business_a, payment_method=self.sparkasse,
                                       account_ids=OWN_IBAN)
        self.upload("import", CAMT_053_V2.encode(), "auszug.xml")
        self.client.logout()
        self.login_manager_b()
        inspected = self.upload("inspect", CAMT_053_V2.encode(), "auszug.xml").json()
        self.assertEqual((inspected["already_imported"], inspected["payment_method_id"], inspected["new_count"]),
                         (False, None, 4))
        res = self.upload("import", CAMT_053_V2.encode(), "auszug.xml", payment_method_id=self.sparkasse.id)
        self.assertEqual(res.status_code, 404)
        self.assertEqual(self.rows(self.business_b), [])
        self.assertEqual(BankFileImport.objects.filter(business=self.business_b).count(), 0)

    def test_employee_without_transactions_access_gets_403(self):
        User.objects.create_user(username="no_tx2", password="testpass123", business=self.business_a,
                                 is_manager=False, transactions_access=False)
        self.client.logout()
        self.client.login(username="no_tx2", password="testpass123")
        self.assertEqual(self.upload("inspect", CAMT_053_V2.encode(), "a.xml").status_code, 403)
        self.assertEqual(self.upload("import", CAMT_053_V2.encode(), "a.xml",
                                     payment_method_id=self.sparkasse.id).status_code, 403)


# =============================================================================
# Phase 3: any CSV (guessing rules, reading by settings, saved formats, preview)
# =============================================================================

CSV_WITH_LINES_ABOVE = (
    "Kontoinhaber;Autohaus Test\n"
    "IBAN;DE89370400440532013000\n"
    "Zeitraum;01.03.2026 - 31.03.2026\n"
    "\n"
    "Buchungsdatum;Wertstellung;Empfänger;Verwendungszweck;Betrag;Währung\n"
    "05.03.2026;05.03.2026;Telekom GmbH;Rechnung 4711;-49,99;EUR\n"
    "06.03.2026;07.03.2026;Kunde Meier;Anzahlung BMW X5;1.234,56;EUR\n"
    "06.03.2026;06.03.2026;Shell;Tanken;-60,00;EUR\n"
)
CSV_ENGLISH = (
    "Date,Payee,Memo,Amount,Transaction ID\n"
    "2026-03-05,Telekom GmbH,\"Invoice 4711, March\",-49.99,TX-1001\n"
    "2026-03-06,Kunde Meier,Deposit,\"1,234.56\",TX-1002\n"
    "2026-03-07,Shell,Fuel,-60.00,TX-1003\n"
)
CSV_SOLL_HABEN = (
    "Auftragskonto;Buchungstag;Auftraggeber/Empfänger;Buchungstext;Soll;Haben\n"
    f"{OWN_IBAN};05.03.2026;Telekom GmbH;Rechnung 4711;49,99;\n"
    f"{OWN_IBAN};06.03.2026;Kunde Meier;Anzahlung;;1.234,56\n"
)
CSV_SIGN_COLUMN = (
    "Datum;Name;Zweck;Betrag;S/H\n"
    "05.03.2026;Telekom GmbH;Rechnung;49,99;S\n"
    "06.03.2026;Kunde Meier;Anzahlung;1.234,56;H\n"
)
CSV_TRAILING_MINUS = (
    "Valuta;Buchung;Text;Umsatz in EUR\n"
    "05.03.26;05.03.26;Tanken;60,00-\n"
    "06.03.26;06.03.26;Gutschrift;100,00\n"
)


def amounts_of(data, settings):
    return [r.amount for r in read_csv_with_settings(data, settings, "test").rows]


class CsvGuessTests(BaseTestCase):
    def test_semicolon_german_numbers_with_lines_above_the_table(self):
        guess = guess_format(CSV_WITH_LINES_ABOVE.encode())
        s, c = guess["settings"], guess["settings"]["columns"]
        self.assertEqual((s["separator"], s["header_row"], s["date_format"], s["decimal_mark"], s["amount_mode"]),
                         (";", 4, "dd.mm.yyyy", ",", "signed"))
        self.assertEqual((c["booking_date"], c["value_date"], c["name"], c["purpose"], c["amount"], c["currency"]),
                         (0, 1, 2, [3], 4, 5))
        self.assertIsNone(guess["question"])
        self.assertEqual(guess["headers"][2], "Empfänger")
        self.assertEqual(amounts_of(CSV_WITH_LINES_ABOVE.encode(), s), [D("-49.99"), D("1234.56"), D("-60.00")])

    def test_comma_english_numbers_and_a_reference_column(self):
        guess = guess_format(CSV_ENGLISH.encode())
        s, c = guess["settings"], guess["settings"]["columns"]
        self.assertEqual((s["separator"], s["date_format"], s["decimal_mark"]), (",", "yyyy-mm-dd", "."))
        self.assertEqual((c["name"], c["purpose"], c["amount"], c["bank_reference"]), (1, [2], 3, 4))
        rows = read_csv_with_settings(CSV_ENGLISH.encode(), s, "test").rows
        self.assertEqual([r.amount for r in rows], [D("-49.99"), D("1234.56"), D("-60.00")])
        self.assertEqual((rows[0].purpose, rows[0].bank_reference), ("Invoice 4711, March", "TX-1001"))

    def test_money_in_and_money_out_columns(self):
        guess = guess_format(CSV_SOLL_HABEN.encode())
        s, c = guess["settings"], guess["settings"]["columns"]
        self.assertEqual((s["amount_mode"], c["money_out"], c["money_in"], c["own_account"]), ("in_out", 4, 5, 0))
        self.assertEqual(amounts_of(CSV_SOLL_HABEN.encode(), s), [D("-49.99"), D("1234.56")])

    def test_sign_column(self):
        s = guess_format(CSV_SIGN_COLUMN.encode())["settings"]
        self.assertEqual((s["amount_mode"], s["columns"]["sign"], s["sign_out_values"]), ("sign_column", 4, ["S"]))
        self.assertEqual(amounts_of(CSV_SIGN_COLUMN.encode(), s), [D("-49.99"), D("1234.56")])

    def test_trailing_minus_and_two_digit_years(self):
        s = guess_format(CSV_TRAILING_MINUS.encode())["settings"]
        self.assertEqual((s["date_format"], s["columns"]["booking_date"], s["columns"]["value_date"]),
                         ("dd.mm.yy", 1, 0))
        rows = read_csv_with_settings(CSV_TRAILING_MINUS.encode(), s, "test").rows
        self.assertEqual([(r.booking_date, r.amount) for r in rows],
                         [(date(2026, 3, 5), D("-60.00")), (date(2026, 3, 6), D("100.00"))])

    def test_only_thousands_like_amounts_ask_one_question(self):
        guess = guess_format("Datum;Partner;Info;Betrag\n05.03.2026;A;x;1.234\n06.03.2026;B;y;2.500\n".encode())
        self.assertEqual(guess["question"], {"kind": "decimal_mark", "example": "1.234"})
        self.assertEqual(guess["settings"]["decimal_mark"], ",")

    def test_windows_encoding(self):
        guess = guess_format(CSV_WITH_LINES_ABOVE.encode("cp1252"))
        self.assertEqual(guess["settings"]["encoding"], "cp1252")
        self.assertEqual(guess["headers"][2], "Empfänger")

    def test_amount_reading(self):
        self.assertEqual(parse_money_as("1.234,56 €", ","), D("1234.56"))
        self.assertEqual(parse_money_as("EUR -1,234.56", "."), D("-1234.56"))
        self.assertEqual(parse_money_as("60,00-", ","), D("-60.00"))
        self.assertIsNone(parse_money_as("Rechnung 4711", ","))
        self.assertIsNone(parse_money_as("1.234.56", ","))


class SavedFormatTests(ImportTestBase):
    def upload(self, path, data, filename="bank.csv", **fields):
        return self.client.post(f"/api/bank-files/{path}", {
            "file": SimpleUploadedFile(filename, data, content_type="text/csv"), **fields})

    def teach(self, data, name="Postbank", **fields):
        settings = self.upload("inspect", data).json()["guess"]["settings"]
        return self.upload("formats", data, name=name, settings=json.dumps(settings), **fields)

    def test_inspect_an_unknown_csv_comes_with_guesses_and_preview(self):
        body = self.upload("inspect", CSV_WITH_LINES_ABOVE.encode()).json()
        self.assertEqual(body["format_key"], "unknown_csv")
        self.assertEqual(body["guess"]["settings"]["header_row"], 4)
        self.assertEqual(len(body["guess"]["raw_rows"]), 8)
        self.assertEqual((body["row_count"], body["preview"][1]["name"]), (3, "Kunde Meier"))
        self.assertEqual(D(str(body["preview"][1]["amount"])), D("1234.56"))

    def test_live_preview_follows_the_settings(self):
        settings = self.upload("inspect", CSV_WITH_LINES_ABOVE.encode()).json()["guess"]["settings"]
        settings["decimal_mark"] = "."
        body = self.upload("formats/preview", CSV_WITH_LINES_ABOVE.encode(), settings=json.dumps(settings)).json()
        self.assertEqual(body["headers"][4], "Betrag")
        # "-49,99" read with a decimal point is no amount: every row is reported, none is guessed
        self.assertEqual((body["rows"], body["problem_count"]), ([], 3))
        self.assertEqual(body["problems"][0], "Row 6: Failed to parse amount '-49,99'")
        settings["decimal_mark"] = ","
        body = self.upload("formats/preview", CSV_WITH_LINES_ABOVE.encode(), settings=json.dumps(settings)).json()
        self.assertEqual(D(str(body["rows"][0]["amount"])), D("-49.99"))
        settings["columns"]["booking_date"] = None
        body = self.upload("formats/preview", CSV_WITH_LINES_ABOVE.encode(), settings=json.dumps(settings)).json()
        self.assertEqual((body["rows"], body["problems"]), ([], ["Choose the booking date column."]))

    def test_a_saved_format_recognises_the_next_file_with_the_same_header(self):
        res = self.teach(CSV_WITH_LINES_ABOVE.encode(), payment_method_id=self.sparkasse.id)
        self.assertEqual(res.status_code, 201, res.content)
        format_id = res.json()["id"]
        self.assertEqual(res.json()["headers"][2], "Empfänger")

        next_month = CSV_WITH_LINES_ABOVE.replace("05.03.2026", "05.04.2026").replace("Tanken", "Waesche")
        inspected = self.upload("inspect", next_month.encode(), "april.csv").json()
        self.assertEqual((inspected["format_key"], inspected["format_id"], inspected["format_name"]),
                         (f"csv:{format_id}", format_id, "Postbank"))
        self.assertEqual((inspected["payment_method_name"], inspected["matched_by"]), ("Sparkasse", "format"))
        self.assertIsNone(inspected["guess"])

        res = self.upload("import", next_month.encode(), "april.csv")
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual((res.json()["created_count"], res.json()["format_key"]), (3, f"csv:{format_id}"))
        self.assertEqual(self.rows()[0][3:5], ("Telekom GmbH", "Rechnung 4711"))
        self.assertEqual(BankFileImport.objects.get().format_key, f"csv:{format_id}")
        self.assertEqual(self.upload("import", next_month.encode(), "again.csv").json()["created_count"], 0)

    def test_the_old_endpoint_reads_saved_formats(self):
        self.teach(CSV_ENGLISH.encode())
        self.assertEqual(self.ok(CSV_ENGLISH.encode(), name="export.csv")["created_count"], 3)
        self.assertEqual(self.keys(), ["TX-1001", "TX-1002", "TX-1003"])

    def test_own_account_column_finds_the_bank_account_by_rule(self):
        BankAccountRule.objects.create(business=self.business_a, payment_method=self.sparkasse, account_ids=OWN_IBAN)
        self.teach(CSV_SOLL_HABEN.encode())
        inspected = self.upload("inspect", CSV_SOLL_HABEN.encode()).json()
        self.assertEqual((inspected["own_accounts"], inspected["matched_by"]), ([OWN_IBAN], "file_account"))

    def test_refusals(self):
        self.assertEqual(self.teach(CSV_ENGLISH.encode()).status_code, 201)
        again = self.upload("formats", CSV_ENGLISH.encode(), name="again",
                            settings=json.dumps(guess_format(CSV_ENGLISH.encode())["settings"]))
        self.assertEqual((again.status_code, again.json()["code"]), (400, "format_exists"))
        settings = guess_format(CSV_SIGN_COLUMN.encode())["settings"]
        settings["date_format"] = "yyyy-mm-dd"
        no_rows = self.upload("formats", CSV_SIGN_COLUMN.encode(), name="x", settings=json.dumps(settings))
        self.assertEqual((no_rows.status_code, no_rows.json()["code"]), (400, "no_rows"))
        broken = self.upload("formats", CSV_SIGN_COLUMN.encode(), name="x", settings='{"separator": "#"}')
        self.assertEqual((broken.status_code, broken.json()["code"]), (400, "invalid_settings"))

    def test_rename_unlink_and_delete(self):
        format_id = self.teach(CSV_ENGLISH.encode(), payment_method_id=self.sparkasse.id).json()["id"]
        res = self.client.patch(f"/api/bank-files/formats/{format_id}", data=json.dumps({"name": "Revolut"}),
                                content_type="application/json")
        self.assertEqual((res.json()["name"], res.json()["payment_method_id"]), ("Revolut", self.sparkasse.id))
        res = self.client.patch(f"/api/bank-files/formats/{format_id}",
                                data=json.dumps({"payment_method_id": None}), content_type="application/json")
        self.assertIsNone(res.json()["payment_method_id"])
        self.upload("import", CSV_ENGLISH.encode(), payment_method_id=self.sparkasse.id)
        self.assertEqual(self.client.delete(f"/api/bank-files/formats/{format_id}").status_code, 200)
        self.assertEqual(len(self.rows()), 3, "deleting a format keeps the imported rows")
        self.assertEqual(self.upload("inspect", CSV_ENGLISH.encode()).json()["format_key"], "unknown_csv")

    def test_another_business_cannot_see_or_change_formats(self):
        format_id = self.teach(CSV_ENGLISH.encode()).json()["id"]
        self.client.logout()
        self.login_manager_b()
        self.assertEqual(self.client.get("/api/bank-files/formats").json(), [])
        self.assertEqual(self.upload("inspect", CSV_ENGLISH.encode()).json()["format_key"], "unknown_csv")
        res = self.client.patch(f"/api/bank-files/formats/{format_id}", data=json.dumps({"name": "x"}),
                                content_type="application/json")
        self.assertEqual(res.status_code, 404)
        self.assertEqual(self.client.delete(f"/api/bank-files/formats/{format_id}").status_code, 404)
        self.assertTrue(BankFileFormat.objects.filter(id=format_id, name="Postbank").exists())
        settings = guess_format(CSV_SIGN_COLUMN.encode())["settings"]
        res = self.upload("formats", CSV_SIGN_COLUMN.encode(), name="x", settings=json.dumps(settings),
                          payment_method_id=self.sparkasse.id)
        self.assertEqual(res.status_code, 404, "another business's bank account")

    def test_employee_without_transactions_access_gets_403(self):
        User.objects.create_user(username="no_tx3", password="testpass123", business=self.business_a,
                                 is_manager=False, transactions_access=False)
        self.client.logout()
        self.client.login(username="no_tx3", password="testpass123")
        self.assertEqual(self.client.get("/api/bank-files/formats").status_code, 403)
        self.assertEqual(self.upload("formats/preview", CSV_ENGLISH.encode(), settings="{}").status_code, 403)


# =============================================================================
# Phase 4: bank account rules, "already handled" and "skip" for the desktop bank files folder
# =============================================================================

class BankAccountRuleTests(ImportTestBase):
    def put(self, payment_method_id, **body):
        return self.client.put(f"/api/bank-files/accounts/{payment_method_id}", data=json.dumps(body),
                               content_type="application/json")

    def post_json(self, path, body):
        return self.client.post(f"/api/bank-files/{path}", data=json.dumps(body), content_type="application/json")

    def import_camt(self):
        return self.client.post("/api/bank-files/import", {
            "file": SimpleUploadedFile("auszug.xml", CAMT_053_V2.encode()), "payment_method_id": self.sparkasse.id,
            "source": "folder", "is_auto_sync": "true"})

    def test_create_update_and_list_a_rule(self):
        self.assertEqual(self.client.get("/api/bank-files/accounts").json(), [])
        res = self.put(self.sparkasse.id, account_ids=["DE89 3704 0044 0532 0130 00, 0532013000"],
                       name_words=["Sparkasse", " spk ", "sparkasse"])
        self.assertEqual(res.status_code, 200, res.content)
        body = res.json()
        self.assertEqual((body["account_ids"], body["name_words"], body["is_active"], body["last_import"]),
                         ([OWN_IBAN, "0532013000"], ["sparkasse", "spk"], False, None))
        self.assertEqual(self.put(self.sparkasse.id, account_ids=[OWN_IBAN], is_active=True).json()["is_active"], True)
        rules = self.client.get("/api/bank-files/accounts").json()
        self.assertEqual([(r["payment_method_name"], r["account_ids"], r["name_words"]) for r in rules],
                         [("Sparkasse", [OWN_IBAN], [])])
        self.assertEqual(BankAccountRule.objects.filter(business=self.business_a).count(), 1)

    def test_two_saves_of_a_new_rule_at_the_same_moment(self):
        # Found in the desktop test (28 Nov 2026): the second save failed with a 500. Now it updates the rule the
        # other save created.
        from django.db import IntegrityError
        BankAccountRule.objects.create(business=self.business_a, payment_method=self.sparkasse, account_ids="1")
        with mock.patch.object(BankAccountRule.objects, "update_or_create", side_effect=IntegrityError("unique")):
            res = self.put(self.sparkasse.id, account_ids=[OWN_IBAN], is_active=True)
        self.assertEqual(res.status_code, 200, res.content)
        rule = BankAccountRule.objects.get(payment_method=self.sparkasse)
        self.assertEqual((rule.account_ids, rule.is_active), (OWN_IBAN, True))

    def test_switching_on_needs_a_way_to_recognise_the_files(self):
        res = self.put(self.sparkasse.id, is_active=True)
        self.assertEqual((res.status_code, res.json()["code"]), (400, "cannot_recognise"))
        self.assertFalse(BankAccountRule.objects.exists())

    def test_last_import_per_bank_account(self):
        self.put(self.sparkasse.id, account_ids=[OWN_IBAN], is_active=True)
        self.import_camt()
        last = self.client.get("/api/bank-files/accounts").json()[0]["last_import"]
        self.assertEqual((last["file_name"], last["format_key"], last["source"], last["created_count"]),
                         ("auszug.xml", "camt", "folder", 4))

    def test_handled_and_skip(self):
        import hashlib
        imported = hashlib.sha256(CAMT_053_V2.encode()).hexdigest()
        older = hashlib.sha256(b"an older export").hexdigest()
        self.import_camt()
        res = self.post_json("handled", {"sha256": [imported, older, "not-a-hash"]})
        self.assertEqual(res.json(), {"handled": [imported]})

        res = self.post_json("skip", {"files": [{"sha256": older, "file_name": "alt.xml",
                                                 "payment_method_id": self.sparkasse.id},
                                                {"sha256": imported, "file_name": "auszug.xml"}]})
        self.assertEqual(res.json(), {"recorded": 1}, "a file handled already is not recorded again")
        skipped = BankFileImport.objects.get(sha256=older)
        self.assertEqual((skipped.status, skipped.source, skipped.payment_method), ("skipped", "folder", self.sparkasse))
        self.assertEqual(self.post_json("handled", {"sha256": [older]}).json(), {"handled": [older]})
        self.assertEqual(self.post_json("skip", {"files": [{"sha256": older}]}).json(), {"recorded": 0})

    def test_delete_a_rule_keeps_the_bank_account(self):
        self.put(self.sparkasse.id, name_words=["sparkasse"])
        self.assertEqual(self.client.delete(f"/api/bank-files/accounts/{self.sparkasse.id}").status_code, 200)
        self.assertEqual(self.client.get("/api/bank-files/accounts").json(), [])
        self.assertTrue(PaymentMethod.objects.filter(id=self.sparkasse.id).exists())

    def test_another_business_cannot_see_or_change_rules(self):
        import hashlib
        self.put(self.sparkasse.id, account_ids=[OWN_IBAN], is_active=True)
        self.import_camt()
        self.client.logout()
        self.login_manager_b()
        self.assertEqual(self.client.get("/api/bank-files/accounts").json(), [])
        self.assertEqual(self.put(self.sparkasse.id, name_words=["x"]).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/bank-files/accounts/{self.sparkasse.id}").status_code, 404)
        sha = hashlib.sha256(CAMT_053_V2.encode()).hexdigest()
        self.assertEqual(self.post_json("handled", {"sha256": [sha]}).json(), {"handled": []})
        self.post_json("skip", {"files": [{"sha256": sha, "payment_method_id": self.sparkasse.id}]})
        self.assertIsNone(BankFileImport.objects.get(business=self.business_b).payment_method,
                          "another business's bank account is never linked")
        self.assertTrue(BankAccountRule.objects.get(payment_method=self.sparkasse).is_active)

    def test_employee_without_transactions_access_gets_403(self):
        User.objects.create_user(username="no_tx4", password="testpass123", business=self.business_a,
                                 is_manager=False, transactions_access=False)
        self.client.logout()
        self.client.login(username="no_tx4", password="testpass123")
        self.assertEqual(self.client.get("/api/bank-files/accounts").status_code, 403)
        self.assertEqual(self.put(self.sparkasse.id, name_words=["x"]).status_code, 403)
        self.assertEqual(self.post_json("handled", {"sha256": []}).status_code, 403)
        self.assertEqual(self.post_json("skip", {"files": []}).status_code, 403)
