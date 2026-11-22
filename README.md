# 取引先連絡先照合

VS Code の `/partner-contact-lookup` スキルで、Oracle の `BUSINESS_PARTNERS` から ACTIVE な取引先を検索し、コードに対応する電話番号を表示します。

セットアップ、接続設定、実行手順、電話番号対応表、履歴の取り扱いについては[利用手順書](docs/取引先連絡先照合スキル利用手順書.md)を参照してください。

## テスト

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s .github\skills\partner-contact-lookup\tests
```
