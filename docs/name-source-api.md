# ネーム情報（ソース）読み取り専用API

統合ネームラベルから、指示書デスクの `name_source_rows` を読み取るためのAPIです。

## エンドポイント

```
GET /api/name-source/v1/rows
```

- 読み取り専用です（`name_source_rows` は変更しません）。
- 社内LANの HTTPS（ポート 8765）上で提供されます。

## 認証

リクエストヘッダーに端末ごとのAPIキーを Bearer トークンで指定します。

```
Authorization: Bearer <端末ごとのAPIキー>
```

- キーはネーム情報（ソース）画面の最下部「APIキー」から主管理者が端末（PC名）ごとに発行します。
- DB にはキーの SHA-256 ハッシュのみ保存され、平文は発行時に1回だけ表示されます。
- キーが無い・不正・無効化済みの場合は `401 Unauthorized` を返します。

## ETag / キャッシュ確認

- `200 OK` の応答ヘッダーに `ETag: "<revision>"` を返します。
- `revision` は `rows` の内容・並び順・`spec` が変わるたびに変化します。
- 次回リクエスト時に `If-None-Match` ヘッダーへ前回の `ETag` を指定すると、変更がない場合は `304 Not Modified`（本文なし、`ETag` ヘッダー付き）を返します。

## ステータスコード

| コード | 意味 |
|---|---|
| `200` | 取得成功（JSON本文あり、`ETag` ヘッダー付き） |
| `304` | 変更なし（本文なし、`ETag` ヘッダー付き） |
| `401` | 認証失敗（キー未指定・不一致・無効化済み） |
| `503` | 移行処理の実行中 |

## 応答例（ダミーデータ）

```json
{
  "schemaVersion": 1,
  "revision": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "generatedAt": "2026-12-01T12:00:00+09:00",
  "rows": [
    {
      "kind": "row",
      "customer": "サンプル商事",
      "placement": "左胸",
      "size": "標準",
      "color": "黒",
      "font": "ゴシック",
      "font_size": "24",
      "bold": "○",
      "lines": "1",
      "name_rule": "姓のみ",
      "fixed_text": "",
      "band": "",
      "note": "",
      "memo": "",
      "assignee": "",
      "form_name": "サンプル形式A",
      "dims": "50x18",
      "name_id": "NM-000001",
      "nameId": "1",
      "spec": {
        "specVersion": 1,
        "app": {
          "kind": 1
        },
        "label": {
          "widthMm": 50,
          "heightMm": 18
        }
      }
    },
    {
      "kind": "note",
      "customer": "サンプル商事",
      "placement": "部署A / 部署B",
      "size": "",
      "color": "",
      "font": "",
      "font_size": "",
      "bold": "",
      "lines": "",
      "name_rule": "",
      "fixed_text": "",
      "band": "",
      "note": "",
      "memo": "",
      "assignee": "",
      "form_name": "",
      "dims": "",
      "name_id": "",
      "nameId": "",
      "spec": {}
    }
  ]
}
```

- `rows` の各要素のキー構成は JSON 取り込み形式（`docs/name-source-json.md`）と同じ項目に加え、統合ネームラベル側の識別子 `nameId`（`spec.app.kind` を文字列化した値、未設定・補足行は `""`）を含みます。
- `spec` は保存されている JSON オブジェクトを解釈せずそのまま返します（未設定時・補足行は `{}`）。
