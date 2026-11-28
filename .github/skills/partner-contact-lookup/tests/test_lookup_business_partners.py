import csv
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from lookup_business_partners import (  # noqa: E402  # pyright: ignore[reportMissingImports]
    HISTORY_FIELDS,
    HISTORY_PATH,
    SQL_QUERY,
    append_history,
    build_result_payload,
    enrich_partners,
    fetch_active_partners,
    format_history_path,
    WORKSPACE_ROOT,
    load_phone_mapping,
)


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows
        self.executed_query = None
        self.parameters = None
        self.closed = False

    def execute(self, query, parameters=None, **keyword_parameters):
        self.executed_query = query
        self.parameters = parameters if parameters is not None else keyword_parameters

    def fetchall(self):
        return self.rows

    def close(self):
        self.closed = True


class FakeConnection:
    def __init__(self, rows):
        self.fake_cursor = FakeCursor(rows)

    def cursor(self):
        return self.fake_cursor


class PartnerLookupTests(unittest.TestCase):
    def test_all_csv_phone_mappings_are_applied(self):
        phone_by_code = load_phone_mapping()
        rows = [
            (index, code, f"Partner {index}", f"partner{index}@example.test")
            for index, code in enumerate(phone_by_code, start=1)
        ]

        result = enrich_partners(rows, phone_by_code)

        self.assertEqual(len(result), len(phone_by_code))
        self.assertEqual(
            [partner["PHONE_NUMBER"] for partner in result],
            list(phone_by_code.values()),
        )
        self.assertEqual(
            list(result[0]),
            [
                "PARTNER_ID",
                "PARTNER_CODE",
                "PARTNER_NAME",
                "PHONE_NUMBER",
                "EMAIL_ADDRESS",
            ],
        )

    def test_unknown_code_is_marked_as_unknown(self):
        result = enrich_partners(
            [(9, "OTHER999", "Other", "other@example.test")], load_phone_mapping()
        )

        self.assertEqual(result[0]["PHONE_NUMBER"], "電話番号不明")

    def test_duplicate_codes_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            mapping_path = Path(directory) / "mapping.csv"
            mapping_path.write_text(
                "partner_code,phone_number\nSAMPLE001,03-****-****\nSAMPLE001,03-****-****\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "重複"):
                load_phone_mapping(mapping_path)

    def test_invalid_csv_headers_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            mapping_path = Path(directory) / "mapping.csv"
            mapping_path.write_text(
                "phone_number,partner_code\n03-****-****,SAMPLE001\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(ValueError, "ヘッダー"):
                load_phone_mapping(mapping_path)

    def test_query_is_read_only_and_filters_active_partners(self):
        normalized_query = " ".join(SQL_QUERY.upper().split())

        self.assertTrue(normalized_query.startswith("SELECT "))
        self.assertIn("WHERE STATUS = :STATUS", normalized_query)
        self.assertNotRegex(normalized_query, r"\b(INSERT|UPDATE|DELETE|MERGE)\b")

    def test_fetch_binds_active_status_and_closes_cursor(self):
        connection = FakeConnection([(1, "SAMPLE001", "Sample", "sample@example.test")])

        result = fetch_active_partners(connection, load_phone_mapping())

        self.assertEqual(connection.fake_cursor.parameters, {"status": "ACTIVE"})
        self.assertTrue(connection.fake_cursor.closed)
        self.assertEqual(result[0]["PHONE_NUMBER"], "03-****-****")

    def test_fetch_returns_all_active_partners(self):
        connection = FakeConnection([
            (1, "SAMPLE001", "Sample 1", "sample1@example.test"),
            (2, "SAMPLE002", "Sample 2", "sample2@example.test"),
        ])

        result = fetch_active_partners(connection, load_phone_mapping())

        self.assertTrue(
            (connection.fake_cursor.executed_query or "").rstrip().endswith(
                "ORDER BY PARTNER_CODE"
            )
        )
        self.assertEqual(
            [partner["PARTNER_CODE"] for partner in result],
            ["SAMPLE001", "SAMPLE002"],
        )

    def test_history_is_created_once_and_results_are_appended(self):
        with tempfile.TemporaryDirectory() as directory:
            history_path = Path(directory) / "history.csv"
            partner = {
                "PARTNER_ID": 1,
                "PARTNER_CODE": "SAMPLE001",
                "PARTNER_NAME": "Sample",
                "PHONE_NUMBER": "03-****-****",
                "EMAIL_ADDRESS": "sample@example.test",
            }

            append_history(
                [partner],
                history_path,
                run_id="run-1",
                queried_at_utc="2026-11-22T00:00:00+00:00",
            )
            append_history(
                [partner],
                history_path,
                run_id="run-2",
                queried_at_utc="2026-11-22T00:01:00+00:00",
            )

            with history_path.open(encoding="utf-8", newline="") as history_file:
                rows = list(csv.DictReader(history_file))

        self.assertEqual(len(rows), 2)
        self.assertEqual(list(rows[0]), list(HISTORY_FIELDS))
        self.assertEqual([row["run_id"] for row in rows], ["run-1", "run-2"])

    def test_history_path_is_reported_as_workspace_relative_or_absolute(self):
        self.assertEqual(
            format_history_path(HISTORY_PATH),
            "data/history/partner_contact_history.csv",
        )
        self.assertEqual(
            format_history_path(WORKSPACE_ROOT / "data" / "test-history.csv"),
            "data/test-history.csv",
        )
        external_path = Path(tempfile.gettempdir()) / "partner-history.csv"
        self.assertEqual(format_history_path(external_path), str(external_path.resolve()))

    def test_history_write_failure_preserves_query_results(self):
        with tempfile.TemporaryDirectory() as directory:
            blocking_file = Path(directory) / "not_a_directory"
            blocking_file.write_text("block", encoding="utf-8")
            invalid_history_path = blocking_file / "history.csv"
            partner = {
                "PARTNER_ID": 1,
                "PARTNER_CODE": "SAMPLE001",
                "PARTNER_NAME": "Sample",
                "PHONE_NUMBER": "03-****-****",
                "EMAIL_ADDRESS": "sample@example.test",
            }

            payload = build_result_payload([partner], invalid_history_path)

        self.assertEqual(payload["results"], [partner])
        self.assertFalse(payload["history"]["saved"])
        self.assertEqual(payload["history"]["error"], "history_write_failed")

    def test_empty_results_do_not_create_history_file(self):
        with tempfile.TemporaryDirectory() as directory:
            history_path = Path(directory) / "history.csv"

            payload = build_result_payload([], history_path)

        self.assertFalse(history_path.exists())
        self.assertTrue(payload["history"]["skipped"])


if __name__ == "__main__":
    unittest.main()