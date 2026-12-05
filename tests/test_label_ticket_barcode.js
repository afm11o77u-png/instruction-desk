'use strict'
/**
 * 管理票印刷タブの指示書バーコード読み取り（照合・空き枠・不足枚数は空）。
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
  syncLabelTicketKind,
  readLabelTicketShortages,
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

console.log('ok')
