---
name: partner-contact-lookup
description: "Oracleの取引先マスタ BUSINESS_PARTNERS を検索し、ACTIVEな取引先コードに対応する電話番号を照合して一覧表示するときに使います。取引先電話番号一覧、取引先コード照合、取引先連絡先の確認依頼で使用してください。"
argument-hint: "ACTIVEな取引先の電話番号一覧を取得"
user-invocable: true
---

# 取引先連絡先照合

## 利用場面

`/partner-contact-lookup` で実行し、Oracleの `BUSINESS_PARTNERS` からACTIVEな取引先を取得して、コードに対応する電話番号を付けた一覧をこのチャットに表示します。

## 手順

1. 実行前に、`ORACLE_USER`、`ORACLE_PASSWORD`、`ORACLE_DSN` が実行環境に設定されていることを、値を表示せずに確認してください。値が不足している場合はスクリプトを実行せず、必要な環境変数名と設定方法を案内してください。パスワードなどの秘密情報をチャットに貼り付けるよう求めないでください。
2. すべての環境変数が設定されている場合に限り、利用手順書のとおりに作成した仮想環境から、ワークスペースのルートで [lookup_business_partners.py](./scripts/lookup_business_partners.py) を実行してください。ユーザーが特定の取引先コードを指定した場合は、値をそのまま `--partner-code` 引数に渡してください。スクリプトは完全一致で検索します。

   ```powershell
   uv run --python .venv\Scripts\python.exe .github/skills/partner-contact-lookup/scripts/lookup_business_partners.py
   ```

   特定コードを検索する場合の例:

   ```powershell
   uv run --python .venv\Scripts\python.exe .github/skills/partner-contact-lookup/scripts/lookup_business_partners.py --partner-code 'SAMPLE001'
   ```

3. スクリプトが失敗した場合は標準エラーの安全なエラー情報を確認し、接続設定、ネットワーク、テーブルへの参照権限を案内してください。電話番号対応CSVの読込エラーの場合は、利用手順書に従ってCSVを修正してください。失敗時に推測したデータを表示しないでください。
4. 成功時は標準出力のJSONの `results` を読み取り、取引先データを表示してください。特定コードが指定された場合、スクリプトの結果には完全一致した行だけが含まれます。`results` が空の場合は「該当する取引先が見つかりません」とチャットで伝え、表や架空の行を作成しないでください。

   表示する場合は、次の列順でMarkdown表をこのチャットに表示してください。

   | 見出し            | JSONフィールド  |
   | ----------------- | --------------- |
   | 🆔 取引先ID       | `PARTNER_ID`    |
   | 🔢 取引先コード   | `PARTNER_CODE`  |
   | 🏢 取引先名       | `PARTNER_NAME`  |
   | ☎️ 電話番号       | `PHONE_NUMBER`  |
   | 📧 メールアドレス | `EMAIL_ADDRESS` |

5. 表題、案内文、列見出しに関連する絵文字を多用してください。データ値はそのまま表示し、絵文字を値の中に挿入しないでください。`PHONE_NUMBER` が「電話番号不明」の場合だけ「⚠️ 電話番号不明」と表示してください。
6. 結果が0件の場合はその旨をチャットで伝え、空の表や架空の行を作らないでください。
7. JSONの `history.saved` が `false` で `history.skipped` がない場合は、照合結果の表を表示した後、履歴を保存できなかったこととJSONの安全な案内文を伝えてください。検索結果自体は表示してください。

## データと安全性

- 取得対象は `STATUS = 'ACTIVE'` の取引先です。SQLは `SELECT` のみで、データを変更しません。
- 電話番号は `PARTNER_CODE` の完全一致で照合します。対応表は[partner_phone_numbers.csv](./data/partner_phone_numbers.csv)にあります。対応の追加・変更・削除はこのCSVだけを編集してください。
- 成功した照合結果は、ワークスペースの `data/history/partner_contact_history.csv` に追記します。履歴には取引先の電話番号とメールアドレスが含まれます。
- 履歴CSVはOneDriveに同期される可能性があります。組織のデータ保管ルールに従い、不要になった履歴は削除してください。履歴ファイルはGitへコミットしないでください。
- 接続情報をソース、ログ、チャットの回答に出力しないでください。
- 履歴保存に失敗しても照合結果はJSONで返します。保存失敗を理由に検索結果を破棄しないでください。

## 利用手順書

セットアップや接続環境の詳細は[利用手順書](../../../docs/取引先連絡先照合スキル利用手順書.md)を参照してください。
