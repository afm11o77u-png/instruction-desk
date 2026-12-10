'use strict'
/**
 * 管理票印刷タブの指示書バーコード／旧システムバーコード読み取り。
 * 依存: jsdom（Python 側で npm install する）
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')
const box = require(path.join(__dirname, '../box_ticket.js'))

const ROOT = path.join(__dirname, '..')
const SHEET = fs.readFileSync(path.join(ROOT, 'sheet.js'), 'utf8')

function sliceFn(src, name) {
  const start = src.indexOf('function ' + name + '(')
  if (start < 0) throw new Error('missing ' + name)
  let i = src.indexOf('{', start)
  let depth = 0
  for (; i < src.length; i++) {
    const c = src[i]
    if (c === '{') depth++
    else if (c === '}') {
      depth--
      if (depth === 0) return src.slice(start, i + 1)
    }
  }
  throw new Error('unclosed ' + name)
}

const html = `<!doctype html><html><body>
<div id="labelticketpanel">
  <form id="labelticketbarcodeform" class="labeltoolbar">
    <label>指示書バーコード<input id="labelticketbarcode" type="text" autocomplete="off" maxlength="80"></label>
    <button type="submit">読み込む</button>
    <span id="labelticketbarcodestatus" role="status"></span>
  </form>
  <form id="labelticketlegacybarcodeform" class="labeltoolbar">
    <label>旧システムバーコード<input id="labelticketlegacybarcode" type="text" autocomplete="off" maxlength="80"></label>
    <button type="submit">読み込む</button>
    <span id="labelticketlegacybarcodestatus" role="status"></span>
  </form>
  <fieldset class="labelticketkind">
    <label><input type="radio" name="labelticketkind" value="repair" checked>修理</label>
    <label><input type="radio" name="labelticketkind" value="shortage">在庫待ち</label>
  </fieldset>
  <div id="labelticketpeople" class="labelticketpeople"></div>
  <button type="button" id="ticketaddperson">1人分を追加</button>
  <span id="ticketpeoplehint"></span>
  <p id="labelticketerror"></p>
</div>
</body></html>`

const dom = new JSDOM(html, { url: 'http://127.0.0.1/' })
const { window } = dom
const { document } = window

function $(sel) {
  return document.querySelector(sel)
}

function esc(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

const names = [
  'selectedLabelTicketKind',
  'labelTicketPeopleBox',
  'labelTicketPersonCards',
  'labelTicketMaxPeople',
  'syncLabelTicketKind',
  'syncLabelTicketPeopleUi',
  'ensureLabelTicketShortageRows',
  'addLabelTicketShortageRow',
  'readLabelTicketShortages',
  'labelTicketPersonHasInput',
  'addLabelTicketPerson',
  'normalizeLabelTicketBarcode',
  'findLabelTicketOrderByNumber',
  'labelTicketInstructionTaken',
  'firstEmptyLabelTicketPerson',
  'setLabelTicketRequestValue',
  'fillLabelTicketPersonFromOrder',
  'normalizeLabelTicketIdentity',
  'findLabelTicketPersonByIdentity',
  'ensureLabelTicketShortageMode',
  'labelTicketShortageProductKey',
  'findLabelTicketMatchingShortageRow',
  'findEmptyLabelTicketShortageRow',
  'writeLabelTicketShortageRow',
  'bumpLabelTicketShortageQty',
  'applyLabelTicketLegacyProduct',
]

const load = new Function(
  'document',
  'window',
  '$',
  'esc',
  'BOX_TICKET_MANUAL_MAX_PEOPLE',
  'BOX_TICKET_REQUEST_OPTIONS',
  'activeBoxTicketShortages',
  names.map((n) => sliceFn(SHEET, n)).join('\n') +
    ';\nreturn {' +
    names.map((n) => n + ':' + n).join(',') +
    '};'
)

const api = load(
  document,
  window,
  $,
  esc,
  box.BOX_TICKET_MANUAL_MAX_PEOPLE,
  box.BOX_TICKET_REQUEST_OPTIONS,
  box.activeBoxTicketShortages
)

const {
  normalizeLabelTicketBarcode,
  findLabelTicketOrderByNumber,
  labelTicketInstructionTaken,
  firstEmptyLabelTicketPerson,
  fillLabelTicketPersonFromOrder,
  addLabelTicketPerson,
  addLabelTicketShortageRow,
  syncLabelTicketKind,
  readLabelTicketShortages,
  labelTicketPersonCards,
  labelTicketMaxPeople,
  applyLabelTicketLegacyProduct,
  selectedLabelTicketKind,
} = api

assert.strictEqual(normalizeLabelTicketBarcode('＊SI－123456＊'), 'SI-123456')
assert.strictEqual(normalizeLabelTicketBarcode('*SI-123456*'), 'SI-123456')
assert.strictEqual(normalizeLabelTicketBarcode('  SI-000001  '), 'SI-000001')

const sample = {
  number: 'SI-20240101-100',
  customer: 'テスト顧客',
  employee: '山田太郎',
  request: 'サイズ交換',
  markShipDate: '2026-12-10',
  shortages: [
    { name: 'スクラブ', sku: 'SC-1', size: 'M', qty: 2, supply: '' },
    { name: 'パンツ', sku: 'PT-1', size: 'L', qty: 0, supply: '' },
    { name: '白衣', sku: 'WH-1', size: 'LL', qty: 1, supply: '入荷済み' },
  ],
}

assert.strictEqual(findLabelTicketOrderByNumber('*SI-20240101-100*', [sample]).number, sample.number)
assert.strictEqual(findLabelTicketOrderByNumber('SI-NOPE', [sample]), null)

addLabelTicketPerson()
document.querySelector('input[name="labelticketkind"][value="shortage"]').checked = true
syncLabelTicketKind()

const card = firstEmptyLabelTicketPerson()
assert.ok(card)
fillLabelTicketPersonFromOrder(card, sample)
assert.strictEqual(card.querySelector('[data-k="customer"]').value, 'テスト顧客')
assert.strictEqual(card.querySelector('[data-k="employee"]').value, '山田太郎')
assert.strictEqual(card.querySelector('[data-k="instructionNumber"]').value, 'SI-20240101-100')
assert.strictEqual(card.querySelector('[data-k="request"]').value, 'サイズ交換')
assert.strictEqual(card.querySelector('[data-k="markShipDate"]').value, '2026-12-10')

const rows = readLabelTicketShortages(card)
assert.strictEqual(rows.length, 1)
assert.strictEqual(rows[0].name, 'スクラブ')
assert.strictEqual(rows[0].sku, 'SC-1')
assert.strictEqual(rows[0].size, 'M')
assert.strictEqual(rows[0].qty, '')

assert.ok(labelTicketInstructionTaken('SI-20240101-100'))
assert.ok(!firstEmptyLabelTicketPerson())

const customOrder = {
  number: 'SI-9',
  customer: '別顧客',
  employee: '佐藤',
  request: '特別依頼X',
  markShipDate: '',
  shortages: [],
}
addLabelTicketPerson()
document.querySelector('input[name="labelticketkind"][value="repair"]').checked = true
syncLabelTicketKind()
const card2 = firstEmptyLabelTicketPerson()
fillLabelTicketPersonFromOrder(card2, customOrder)
assert.strictEqual(card2.querySelector('[data-k="request"]').value, '特別依頼X')
assert.ok([...card2.querySelector('[data-k="request"]').options].some((o) => o.value === '特別依頼X'))
assert.ok(card2.querySelector('.labelticketshortage').hidden)
assert.strictEqual(
  readLabelTicketShortages(card2).every((r) => !r.name && !r.sku && !r.size && !r.qty),
  true
)

// --- 旧システムバーコード（ダミー応答） ---
document.querySelector('#labelticketpeople').replaceChildren()
document.querySelector('input[name="labelticketkind"][value="repair"]').checked = true
syncLabelTicketKind()
addLabelTicketPerson()

const legacy1 = applyLabelTicketLegacyProduct({
  ok: true,
  found: true,
  customer: 'レガシー顧客',
  person: '田中花子',
  itemName: 'ジャケット',
  sku: 'JK-1',
  size: 'L',
})
assert.strictEqual(legacy1.ok, true)
assert.strictEqual(legacy1.message, '1人目に追加しました。')
assert.strictEqual(selectedLabelTicketKind(), 'shortage')
const person1 = labelTicketPersonCards()[0]
assert.strictEqual(person1.querySelector('[data-k="customer"]').value, 'レガシー顧客')
assert.strictEqual(person1.querySelector('[data-k="employee"]').value, '田中花子')
assert.strictEqual(person1.querySelector('[data-k="instructionNumber"]').value, '')
assert.strictEqual(person1.querySelector('[data-k="request"]').value, '')
assert.strictEqual(person1.querySelector('[data-k="markShipDate"]').value, '')
let legacyRows = readLabelTicketShortages(person1)
assert.strictEqual(legacyRows.length, 1)
assert.strictEqual(legacyRows[0].name, 'ジャケット')
assert.strictEqual(legacyRows[0].sku, 'JK-1')
assert.strictEqual(legacyRows[0].size, 'L')
assert.strictEqual(legacyRows[0].qty, '1')

const legacy2 = applyLabelTicketLegacyProduct({
  ok: true,
  found: true,
  customer: 'レガシー顧客',
  person: '田中花子',
  itemName: 'パンツ',
  sku: '',
  size: 'M',
})
assert.strictEqual(legacy2.ok, true)
assert.strictEqual(legacy2.message, '1人目に追加しました。')
assert.strictEqual(labelTicketPersonCards().length, 1)
legacyRows = readLabelTicketShortages(person1)
assert.strictEqual(legacyRows.length, 2)
assert.strictEqual(legacyRows[1].name, 'パンツ')
assert.strictEqual(legacyRows[1].sku, '')
assert.strictEqual(legacyRows[1].size, 'M')
assert.strictEqual(legacyRows[1].qty, '1')

const legacySame = applyLabelTicketLegacyProduct({
  ok: true,
  found: true,
  customer: 'レガシー顧客',
  person: '田中花子',
  itemName: 'ジャケット',
  sku: 'JK-1',
  size: 'L',
})
assert.strictEqual(legacySame.ok, true)
legacyRows = readLabelTicketShortages(person1)
assert.strictEqual(legacyRows.length, 2)
assert.strictEqual(legacyRows[0].qty, '2')

const legacyNfkc = applyLabelTicketLegacyProduct({
  ok: true,
  found: true,
  customer: '　レガシー顧客　',
  person: '田中花子',
  itemName: 'ジャケット',
  sku: 'JK-1',
  size: 'L',
})
assert.strictEqual(legacyNfkc.ok, true)
assert.strictEqual(legacyNfkc.message, '1人目に追加しました。')
assert.strictEqual(labelTicketPersonCards().length, 1)
assert.strictEqual(readLabelTicketShortages(person1)[0].qty, '3')

// 空の商品行を先に使う（既存の空行を埋めて行数は増やさない）
const suzuki = addLabelTicketPerson()
suzuki.querySelector('[data-k="customer"]').value = '別顧客'
suzuki.querySelector('[data-k="employee"]').value = '鈴木'
document.querySelector('input[name="labelticketkind"][value="shortage"]').checked = true
syncLabelTicketKind()
const firstEmpty = suzuki.querySelector('.tickshortagerow')
firstEmpty.querySelector('[data-k="name"]').value = '既存商品'
firstEmpty.querySelector('[data-k="sku"]').value = 'EX-1'
firstEmpty.querySelector('[data-k="size"]').value = 'M'
firstEmpty.querySelector('[data-k="qty"]').value = '1'
addLabelTicketShortageRow(suzuki)
assert.strictEqual(readLabelTicketShortages(suzuki).length, 2)
assert.ok(readLabelTicketShortages(suzuki).some((r) => !r.name && !r.sku && !r.size))
const fillEmpty = applyLabelTicketLegacyProduct({
  ok: true,
  found: true,
  customer: '別顧客',
  person: '鈴木',
  itemName: 'シャツ',
  sku: 'SH-1',
  size: 'S',
})
assert.strictEqual(fillEmpty.ok, true)
const suzukiRows = readLabelTicketShortages(suzuki)
assert.strictEqual(suzukiRows.length, 2)
assert.strictEqual(suzukiRows[1].name, 'シャツ')
assert.strictEqual(suzukiRows[1].sku, 'SH-1')
assert.strictEqual(suzukiRows[1].size, 'S')
assert.strictEqual(suzukiRows[1].qty, '1')

// 別人は別枠
const other = applyLabelTicketLegacyProduct({
  ok: true,
  found: true,
  customer: '別顧客',
  person: '佐藤次郎',
  itemName: 'コート',
  sku: 'CT-1',
  size: 'LL',
})
assert.strictEqual(other.ok, true)
assert.match(other.message, /人目に追加しました/)
assert.ok(labelTicketPersonCards().some((c) => c.querySelector('[data-k="employee"]').value === '佐藤次郎'))

// 6人上限（同一人物なし）: 修理のまま、何も変えない
document.querySelector('#labelticketpeople').replaceChildren()
for (let i = 0; i < labelTicketMaxPeople(); i++) {
  const c = addLabelTicketPerson()
  c.querySelector('[data-k="customer"]').value = '顧客' + i
  c.querySelector('[data-k="employee"]').value = '個人' + i
}
document.querySelector('input[name="labelticketkind"][value="repair"]').checked = true
syncLabelTicketKind()
assert.strictEqual(selectedLabelTicketKind(), 'repair')
const beforeRows = labelTicketPersonCards().map((c) => readLabelTicketShortages(c))
const full = applyLabelTicketLegacyProduct({
  ok: true,
  found: true,
  customer: '新規顧客',
  person: '新規個人',
  itemName: '帽子',
  sku: 'HT-1',
  size: 'F',
})
assert.strictEqual(full.ok, false)
assert.strictEqual(full.message, '人数がいっぱいです（最大6人）')
assert.strictEqual(selectedLabelTicketKind(), 'repair')
assert.strictEqual(labelTicketPersonCards().length, 6)
assert.ok(!labelTicketPersonCards().some((c) => c.querySelector('[data-k="customer"]').value === '新規顧客'))
assert.deepStrictEqual(
  labelTicketPersonCards().map((c) => readLabelTicketShortages(c)),
  beforeRows
)

// 6人いっぱいでも同じ人がいれば追記し、在庫待ちへ切り替える
document.querySelector('input[name="labelticketkind"][value="repair"]').checked = true
syncLabelTicketKind()
const sameWhenFull = applyLabelTicketLegacyProduct({
  ok: true,
  found: true,
  customer: '顧客0',
  person: '個人0',
  itemName: '帽子',
  sku: 'HT-1',
  size: 'F',
})
assert.strictEqual(sameWhenFull.ok, true)
assert.strictEqual(sameWhenFull.message, '1人目に追加しました。')
assert.strictEqual(selectedLabelTicketKind(), 'shortage')
assert.strictEqual(labelTicketPersonCards().length, 6)
const person0Rows = readLabelTicketShortages(labelTicketPersonCards()[0])
assert.ok(person0Rows.some((r) => r.name === '帽子' && r.sku === 'HT-1' && r.size === 'F' && r.qty === '1'))

console.log('ok')
