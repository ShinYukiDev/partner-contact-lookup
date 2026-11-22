"""OracleのACTIVEな取引先を取得し、対応する電話番号を付加します。

接続には `ORACLE_USER`、`ORACLE_PASSWORD`、`ORACLE_DSN` の環境変数を使います。
正常時は照合結果をJSONで標準出力へ出し、設定不足や接続失敗は標準エラーへ
安全なエラー情報を出力します。データベースへの操作はSELECTのみです。
"""

from __future__ import annotations

import json
import os
import sys
import csv
import uuid
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


PHONE_MAPPING_PATH = (
    Path(__file__).resolve().parents[1] / "data" / "partner_phone_numbers.csv"
)
PHONE_MAPPING_FIELDS = ("partner_code", "phone_number")
WORKSPACE_ROOT = Path(__file__).resolve().parents[4]
HISTORY_PATH = WORKSPACE_ROOT / "data" / "history" / "partner_contact_history.csv"
HISTORY_RELATIVE_PATH = "data/history/partner_contact_history.csv"
HISTORY_FIELDS = (
    "run_id",
    "queried_at_utc",
    "requested_partner_code",
    "PARTNER_ID",
    "PARTNER_CODE",
    "PARTNER_NAME",
    "PHONE_NUMBER",
    "EMAIL_ADDRESS",
)

# ACTIVEな取引先の必要項目だけを読み取るSQLです。
SQL_QUERY = """
SELECT PARTNER_ID, PARTNER_CODE, PARTNER_NAME, EMAIL_ADDRESS
FROM BUSINESS_PARTNERS
WHERE STATUS = :status
""".strip()

# 接続情報をソースコードに埋め込まず、環境変数から取得します。
REQUIRED_ENV_VARS = ("ORACLE_USER", "ORACLE_PASSWORD", "ORACLE_DSN")


def load_phone_mapping(path: Path | None = None) -> dict[str, str]:
    """CSVから取引先コードと電話番号の対応表を読み込みます。

    Args:
        path: 読み込むCSVファイル。省略時はSkillに同梱された対応表を使います。

    Returns:
        取引先コードをキー、電話番号を値とする辞書。

    Raises:
        OSError: CSVファイルを開けない場合。
        ValueError: ヘッダー、値、または取引先コードに不備がある場合。
    """
    mapping_path = path or PHONE_MAPPING_PATH
    phone_by_code = {}

    with mapping_path.open(encoding="utf-8-sig", newline="") as mapping_file:
        reader = csv.DictReader(mapping_file)
        if reader.fieldnames is None or tuple(reader.fieldnames) != PHONE_MAPPING_FIELDS:
            raise ValueError(
                "CSVのヘッダーは partner_code,phone_number にしてください。"
            )

        for row_number, row in enumerate(reader, start=2):
            if None in row:
                raise ValueError(f"CSVの{row_number}行目に余分な列があります。")

            partner_code = (row.get("partner_code") or "").strip()
            phone_number = (row.get("phone_number") or "").strip()
            if not partner_code or not phone_number:
                raise ValueError(f"CSVの{row_number}行目に空欄があります。")
            if partner_code in phone_by_code:
                raise ValueError(f"CSVの{row_number}行目で取引先コードが重複しています。")

            phone_by_code[partner_code] = phone_number

    if not phone_by_code:
        raise ValueError("CSVに電話番号対応データがありません。")

    return phone_by_code


def enrich_partners(
    rows: Iterable[tuple[Any, Any, Any, Any]], phone_by_code: Mapping[str, str]
) -> list[dict[str, Any]]:
    """取得行にコード対応の電話番号を付加します。

    Args:
        rows: `(PARTNER_ID, PARTNER_CODE, PARTNER_NAME, EMAIL_ADDRESS)` の順の行。
        phone_by_code: CSVから読み込んだ取引先コードと電話番号の対応表。

    Returns:
        元の項目と `PHONE_NUMBER` を含む辞書のリスト。未登録コードの電話番号は
        「電話番号不明」とします。
    """
    partners = []
    for partner_id, partner_code, partner_name, email_address in rows:
        partners.append(
            {
                "PARTNER_ID": partner_id,
                "PARTNER_CODE": partner_code,
                "PARTNER_NAME": partner_name,
                "PHONE_NUMBER": phone_by_code.get(partner_code, "電話番号不明"),
                "EMAIL_ADDRESS": email_address,
            }
        )
    return partners


def fetch_active_partners(
    connection: Any,
    phone_by_code: Mapping[str, str],
    partner_code: str | None = None,
) -> list[dict[str, Any]]:
    """ACTIVEな取引先を読み取り、電話番号を付加します。

    Args:
        connection: Oracleの接続オブジェクト。
        phone_by_code: CSVから読み込んだ取引先コードと電話番号の対応表。
        partner_code: 完全一致で絞り込む取引先コード。省略時はACTIVE全件を取得します。

    Returns:
        取引先情報と照合済み電話番号を含む辞書のリスト。

    Note:
        SQLの実行後、成功・失敗にかかわらずカーソルを閉じます。
    """
    cursor = connection.cursor()
    try:
        query = SQL_QUERY
        parameters = {"status": "ACTIVE"}
        if partner_code is not None:
            query += "\nAND PARTNER_CODE = :partner_code"
            parameters["partner_code"] = partner_code
        query += "\nORDER BY PARTNER_CODE"
        cursor.execute(query, parameters)
        return enrich_partners(cursor.fetchall(), phone_by_code)
    finally:
        cursor.close()


def append_history(
    partners: list[dict[str, Any]],
    requested_partner_code: str | None,
    path: Path = HISTORY_PATH,
    *,
    run_id: str | None = None,
    queried_at_utc: str | None = None,
) -> tuple[str, str]:
    """照合結果を履歴CSVへ追記し、実行IDと照合日時を返します。

    Args:
        partners: 履歴に追記する照合結果。
        requested_partner_code: 検索時に指定された取引先コード。
        path: 履歴CSVの保存先。テストでは一時ファイルを指定できます。
        run_id: テスト用などに固定する実行ID。省略時はUUIDを生成します。
        queried_at_utc: テスト用などに固定するUTC日時。省略時は現在時刻を使います。

    Returns:
        この追記に使った実行IDとUTC日時。
    """
    current_run_id = run_id or str(uuid.uuid4())
    current_time = queried_at_utc or datetime.now(timezone.utc).isoformat()
    path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not path.exists() or path.stat().st_size == 0

    with path.open("a", encoding="utf-8", newline="") as history_file:
        writer = csv.DictWriter(history_file, fieldnames=HISTORY_FIELDS)
        if write_header:
            writer.writeheader()
        for partner in partners:
            writer.writerow(
                {
                    "run_id": current_run_id,
                    "queried_at_utc": current_time,
                    "requested_partner_code": requested_partner_code or "",
                    **partner,
                }
            )

    return current_run_id, current_time


def build_result_payload(
    partners: list[dict[str, Any]],
    requested_partner_code: str | None,
    history_path: Path = HISTORY_PATH,
) -> dict[str, Any]:
    """履歴保存を試み、検索結果を失わずにJSON用データを構成します。"""
    history: dict[str, Any] = {
        "saved": False,
        "rows": 0,
        "path": HISTORY_RELATIVE_PATH,
    }

    if not partners:
        history["skipped"] = True
        history["message"] = "照合結果が0件のため、履歴行は作成していません。"
    else:
        try:
            run_id, queried_at_utc = append_history(
                partners, requested_partner_code, history_path
            )
        except (OSError, csv.Error):
            history["error"] = "history_write_failed"
            history["message"] = (
                "履歴CSVへ保存できませんでした。保存先の権限やファイルの使用状況を確認してください。"
            )
        else:
            history.update(
                {
                    "saved": True,
                    "rows": len(partners),
                    "run_id": run_id,
                    "queried_at_utc": queried_at_utc,
                }
            )

    return {
        "requested_partner_code": requested_partner_code,
        "results": partners,
        "history": history,
    }


def main() -> int:
    """接続設定を検証し、照合結果と履歴保存状態をJSONで出力します。

    Returns:
        成功時は `0`、Oracle接続または検索の失敗時は `1`、必須環境変数が
        不足している場合は `2`、電話番号対応CSVの読み込み失敗時は `3` を返します。
        履歴の保存失敗は検索結果を返すため、終了コードには影響しません。
        接続情報や例外の詳細は出力しません。
    """
    import argparse

    parser = argparse.ArgumentParser(description="ACTIVEな取引先の電話番号を照合します。")
    parser.add_argument(
        "--partner-code",
        help="指定した取引先コードに完全一致する行だけを検索します。",
    )
    args = parser.parse_args()
    requested_partner_code = args.partner_code
    if requested_partner_code is not None:
        requested_partner_code = requested_partner_code.strip()
        if not requested_partner_code:
            parser.error("--partner-code に空の値は指定できません。")

    config = {name: os.environ.get(name) for name in REQUIRED_ENV_VARS}
    missing = [name for name, value in config.items() if not value]
    if missing:
        print(
            json.dumps(
                {
                    "error": "required_configuration_missing",
                    "missing_environment_variables": missing,
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2

    try:
        phone_by_code = load_phone_mapping()
    except (OSError, ValueError, csv.Error):
        print(
            json.dumps(
                {
                    "error": "phone_mapping_load_failed",
                    "message": "data/partner_phone_numbers.csv の列名、値、重複、ファイルの有無を確認してください。",
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 3

    connection = None
    try:
        import oracledb

        connection = oracledb.connect(
            user=config["ORACLE_USER"],
            password=config["ORACLE_PASSWORD"],
            dsn=config["ORACLE_DSN"],
        )
        partners = fetch_active_partners(
            connection, phone_by_code, requested_partner_code
        )
    # 例外詳細に接続情報が含まれるおそれがあるため、内容は出力しません。
    except Exception:
        print(
            json.dumps(
                {
                    "error": "database_query_failed",
                    "message": "Oracleへの接続または検索に失敗しました。設定、ネットワーク、参照権限を確認してください。",
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 1
    finally:
        if connection is not None:
            connection.close()

    print(
        json.dumps(
            build_result_payload(partners, requested_partner_code),
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())