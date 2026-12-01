# ネーム情報（ソース）JSON 取り込みと、予定している読み取り専用 API

ネムの書き出し（togo-name-label、schemaVersion 1）を、指示書デスクの「ネーム情報（ソース）」へ取り込むための仕様です。例は架空です。実データの中身は書きません。

## 1. ファイルの形

```json
{
  "schemaVersion": 1,
  "exportedAt": "2026-11-30T10:00:00+09:00",
  "app": "togo-name-label",
  "appVersion": "v2026.1130.1000",
  "rows": [ ]
}
```

- `schemaVersion` は 1 のみ受け付けます。
- `exportedAt` / `app` / `appVersion` はあっても無視します（取り込み判定には使いません）。
- `rows` は配列です。アプリ内の形式順で、**1形式につき `kind=row` が1行、その直後にその形式の `kind=note`（部署・役職など）** が続きます。先頭の note（直前の row がないもの）はエラーです。

各行のキー: `kind`, `customer`, `placement`, `size`, `color`, `font`, `font_size`, `bold`, `lines`, `name_rule`, `fixed_text`, `band`, `note`, `memo`, `assignee`, `form_name`, `dims`, `name_id`, `spec`。

アプリからの書き出しでは `memo` / `assignee` / `name_id` は常に空文字です。

## 2. spec

- 任意。入れるときは JSON のオブジェクトのみ（配列・文字列は不可）。note 行は `{}` でよいです。
- 中身は解釈しません。キーの有無や `specVersion` も検査しません。オブジェクトであることと長さだけ見ます。
- 保存は受け取ったオブジェクトのキー順のままです（並べ替えません）。
- 想定される上位キー（ネム側の仕様）: `specVersion`, `app`, `label`, `text`, `fonts`, `bands`, `input`, `colors`, `barcode`。
- `spec.app.hiddenCustomer` や `spec.app.pending` が付いた行（非表示の顧客・印刷保留の形式）も、通常の行と同じく取り込みます。除外しません。

## 3. 照合キー（name_id は使わない）

アプリはネームIDを持たないため、照合は内容で行います。

1. **`spec.app.kind`（アプリ内の形式番号。0 も有効）** がある `row` は、それで既存の `row` と照合します。顧客名はキーに含めません（名前の変更は「変更」になり、WEB への紐づけを残します）。
2. `kind` が無いとき、空でない **`spec.app.settingsIdentity`** と顧客名で照合します。
3. どちらも無いときは、`memo` / `assignee` / `name_id` を除く列の完全一致で照合します。
4. `note` は直前の `row` に属します。親の行が結びついたあと、同じ形式の中で `note` 文の完全一致、残りは出現順で照合します。

同じキーが JSON 内または既存データ内で複数あると、行番号と列名（`spec` など）付きでエラーにし、反映しません。

## 4. 取り込みの手順

ネーム情報（ソース）画面の、既存 UI の下にある「JSON取り込み」です。

1. ファイルを選ぶ → 検査（自動では反映しません）。
2. 確認画面に件数（追加 / 変更 / 削除 / 変更なし）と差分、必要なら「並びを更新」を出します。エラーは行番号と列名です。
3. 「反映」を押したときだけ、先に DB を `data/backups/pre-name-source-json-<日時>/` へ退避し、1トランザクションで書き込みます。履歴に `JSON取り込み`（と行ごとの追加・編集・削除）を残し、`updated_by` / 履歴の `actor` に操作者を記録します。

反映のとき:

- JSON の `name_id` / `memo` / `assignee` が空なら、既存の WEB 紐づけ（`format_id`）とメモ・担当は消しません。
- `row` 行の `spec.app.kind`（0 も有効）は統合ネームラベル側の行識別子として DB の `name_id` 列に保存し、一覧画面の「ネームID」列と読み取り専用 API の `nameId` として返します（`spec` が無い行・`note` 行は空のまま）。
- 行の並びは JSON の順に書き直します。内容が同じで並びだけ変わるときは、変更件数には含めず「並びを更新」と出します。

Excel 取り込みは従来どおり全置換です。Excel で取り込むと `spec` は付きません（消えます）。

## 5. 予定している読み取り専用 API（ステップ2。この変更では未実装）

アプリがデスクから読むための案です。実装はステップ2です。

- `GET /api/name-source/v1/rows`
- ヘッダ: `Authorization: Bearer <端末ごとのAPIキー>`
- 成功時の本文は、上記と同じ JSON（`schemaVersion` 1 と `rows`）に加えて:
  - `revision`（取り込みや編集のたびに変わる値）
  - `generatedAt`（ISO 8601）
- `ETag` を付け、`If-None-Match` が一致すれば `304`（本文なし）

キーは端末ごと、ハッシュだけをデスク側に置き、リポジトリには入れません。HTTPS のみです。
