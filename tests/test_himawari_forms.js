globalThis.LOCAL_TERMS = require('./dummy_local_terms.json');
'use strict'
/* ダミー顧客BU1〜4 定型書式（A4横4分割・同じカード4枠・空の□） */
const assert = require('assert')
const path = require('path')
const f = require(path.join(__dirname, '../fixed_label.js'))

const expected = {
  'himawari-1': ['ダミー顧客BU1', 5, ['ダミー店AQ', 'ダミー店AR', 'ダミー店CI', 'ダミー店BT', 'ダミー店BY', 'ダミー店BP', 'ダミー店CD', 'ダミー店CB', 'ダミー店AP']],
  'himawari-2': ['ダミー顧客BU2', 4, ['ダミー店AW', 'ダミー店AY', 'ダミー店CG', 'ダミー店BH', 'ダミー店BJ', 'ダミー店BD', 'ダミー店BG']],
  'himawari-3': ['ダミー顧客BU3', 5, ['ダミー店BO', 'ダミー店CC', 'ダミー店CF', 'ダミー店BE', 'ダミー店CE', 'ダミー店AV', 'ダミー店BX', 'ダミー店CJ', 'ダミー店BK', 'ダミー店CK']],
  'himawari-4': ['ダミー顧客BU4', 4, ['ダミー店CH', 'ダミー店AZ', 'ダミー店BQ', 'ダミー店AX', 'ダミー店BZ', 'ダミー店CA', 'ダミー店BF', 'ダミー店BI']],
}
const listed = f.listFixedLabelFormats().map((x) => x.name)
for (const [id, [name, left, stores]] of Object.entries(expected)) {
  const fmt = f.getFixedLabelFormat(id)
  assert.ok(fmt, id)
  assert.strictEqual(fmt.name, name)
  assert.strictEqual(fmt.kind, 'cells')
  assert.ok(listed.includes(name))
  const full = stores.map((s) => 'ダミー顧客BU' + s)
  assert.deepStrictEqual(fmt.stores, full)
  const html = f.fixedLabelPagesHtml(id, 2)
  assert.strictEqual((html.match(/class="page"/g) || []).length, 2)
  assert.strictEqual((html.match(/class="cell hm"/g) || []).length, 8)
  const cell = fmt.buildCellHtml()
  const cols = cell.match(/<div class="col">(.*?)<\/div><\/div>|<div class="col">.*?(?=<div class="col">)/g)
  const order = [...cell.matchAll(/<span class="box"><\/span>([^<]+)<\/div>/g)].map((m) => m[1])
  assert.deepStrictEqual(order, full, id + ' order')
  const [l, r] = cell.split('<div class="col">').slice(1)
  assert.strictEqual((l.match(/class="store"/g) || []).length, left)
  assert.strictEqual((r.match(/class="store"/g) || []).length, full.length - left)
  assert.ok(!/box on|■|☑/.test(cell), 'checkboxes print empty')
  for (const part of ['様', '【備考】', 'memobox', 'エンパイアー', 'class="rule"', 'class="frame"']) assert.ok(cell.includes(part), part)
}
assert.ok(f.FIXED_LABEL_CSS.includes('.hm .frame'))
assert.ok(f.FIXED_LABEL_CSS.includes('border-left:1px dashed'))
assert.strictEqual(f.validateFixedLabelPrintInput({ formatId: 'himawari-1', sheetCount: 0 }).ok, false)
assert.ok(f.fixedLabelPreviewHtml('himawari-1', 1).includes('<html lang="ja">'))
for (const fam of ['"Yu Gothic"', 'Meiryo', '"MS Gothic"', '"Noto Sans CJK JP"']) assert.ok(f.FIXED_LABEL_CSS.includes(fam), fam)
assert.ok(!/\.hm[^{]*\{[^}]*(letter-spacing|scale|font-stretch)/.test(f.FIXED_LABEL_CSS), 'no condensing on himawari')
console.log('ok')
