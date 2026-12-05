'use strict'
/**
 * 下書き一本化の DOM 確認（バッジ・一覧・投函ボタン）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8')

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
<input id="search"><select id="status"><option value=""></option></select>
<input id="from"><input id="to"><select id="sort"><option value="markShipDate"></option></select>
<select id="author"><option value=""></option></select>
<input id="dueneed" type="checkbox">
</body></html>`
const dom = new JSDOM(html, { url: 'http://127.0.0.1/' })
const { window } = dom
const { document } = window

const orders = [
  { id: 1, status: '下書き', postingReady: true, number: 'D1', customer: 'A', employee: 'E1', owner: '営業', markShipDate: '2026-12-01', assigneeId: 1 },
  { id: 2, status: '下書き', postingReady: false, number: 'D2', customer: 'B', employee: 'E2', owner: '営業', markShipDate: '2026-12-02', assigneeId: 1 },
  { id: 3, status: '未着手', number: 'SI-1', customer: 'C', employee: 'E3', owner: '営業', markShipDate: '2026-12-03', assigneeId: 1 },
]

const sandbox = {
  document,
  window,
  orders,
  view: 'draft',
  shipReview: false,
  salesListFilter: null,
  currentUser: { id: 1, role: 'sales', manage: 0, name: '営業' },
  postingPick: new Set(),
  postingBusy: false,
  states: ['下書き', '未着手', '作業中', '発送済', '完了'],
  listSort: { key: 'markShipDate', dir: 1 },
  $: (s) => document.querySelector(s),
  esc: (s) => String(s ?? ''),
  today: () => '2026-12-05',
  doneQuery: () => true,
  isSalesViewer: () => true,
  matchesSalesListFilter: () => true,
  dueNeedsConfirm: () => false,
  chargeOf: (o) => [String(o.assigneeId || ''), o.owner || ''],
  compareOrders: (a, b) => a.id - b.id,
  canUseDrafts: () => true,
  editorReadOnly: () => false,
  canShowRowDuplicate: () => false,
  hasOwnerPower: () => false,
  dueChip: () => '',
  detailDash: (v) => (v == null || v === '' ? '—' : String(v)),
  canSeeDetailFlags: () => false,
  dueStatusText: () => '通常',
  orderDetailItemsHtml: () => '<p>—</p>',
}

function load(name) {
  const keys = Object.keys(sandbox)
  const fn = new Function(...keys, `${sliceFn(APP, name)}; return ${name};`)
  const value = fn(...keys.map((k) => sandbox[k]))
  sandbox[name] = value
  return value
}

load('selected')
load('orderStatusBand')
load('orderActionsHtml')
load('orderDetailHtml')

const listed = sandbox.selected()
assert.strictEqual(listed.length, 2)
assert.deepStrictEqual(
  listed.map((o) => o.id).sort(),
  [1, 2]
)

assert.ok(sandbox.orderStatusBand(orders[0], () => '').includes('>下書き<'))
assert.ok(sandbox.orderStatusBand(orders[1], () => '').includes('>下書き<'))
assert.ok(!sandbox.orderStatusBand(orders[0], () => '').includes('投函待ち'))
assert.ok(!sandbox.orderStatusBand(orders[1], () => '').includes('編集中'))

const actionsReady = sandbox.orderActionsHtml(orders[0])
const actionsEditing = sandbox.orderActionsHtml(orders[1])
assert.ok(actionsReady.includes('posting-one'), actionsReady)
assert.ok(actionsEditing.includes('posting-one'), actionsEditing)

const detail = sandbox.orderDetailHtml(orders[0])
assert.ok(detail.includes('<dd>下書き</dd>'), detail)
assert.ok(!detail.includes('投函待ち'), detail)

console.log('ok')
