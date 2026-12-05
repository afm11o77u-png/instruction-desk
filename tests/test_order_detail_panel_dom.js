'use strict'
/**
 * 行クリックで詳細パネルにダミー注文の要点が入ることを DOM で確認する。
 * 依存: jsdom（Python 側で npm install する）
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8')

function sliceFn(name) {
  const start = APP.indexOf('function ' + name + '(')
  if (start < 0) throw new Error('missing ' + name)
  let i = APP.indexOf('{', start)
  let depth = 0
  for (; i < APP.length; i++) {
    const c = APP[i]
    if (c === '{') depth++
    else if (c === '}') {
      depth--
      if (depth === 0) return APP.slice(start, i + 1)
    }
  }
  throw new Error('unclosed ' + name)
}

const html = `<!doctype html><html><body>
<div class="list-stage" id="orderliststage">
  <div class="list-stage-main">
    <div class="tablewrap"><table><tbody id="rows"></tbody></table></div>
  </div>
  <section id="orderdetail" class="order-detail" hidden aria-label="指示書の詳細">
    <div class="order-detail-head"><strong>詳細</strong>
      <button type="button" id="orderdetailclose" class="quiet" aria-label="閉じる">閉じる</button>
    </div>
    <div id="orderdetailbody" class="order-detail-body"></div>
  </section>
</div>
</body></html>`

const dom = new JSDOM(html, { url: 'http://127.0.0.1/' })
const { window } = dom
const { document } = window

const orders = [
  {
    id: 101,
    number: 'D-101',
    customer: 'ダミー顧客ア',
    status: '未着手',
    markShipDate: '2026-12-10',
    repair: '袖丈つめ',
    notes: '急ぎ対応メモA',
    items: [{ name: 'スクラブ', size: 'M', quantity: 2 }],
    printedAt: '2026-12-01T10:00:00',
    pickingListed: true,
  },
  {
    id: 102,
    number: 'D-102',
    customer: 'ダミー顧客イ',
    status: '作業中',
    markShipDate: '2026-12-11',
    repair: '裾上げ',
    notes: 'メモB',
    items: [{ name: 'パンツ', size: 'L', quantity: 1 }],
  },
  {
    id: 103,
    number: 'D-103',
    customer: 'ダミー顧客ウ',
    status: '発送済',
    markShipDate: '2026-12-12',
    repair: '',
    notes: 'メモC',
    items: [{ name: '白衣', size: 'LL', quantity: 3 }],
  },
]

const sandbox = {
  window,
  document,
  console,
  orders,
  detailOrderId: null,
  currentUser: { role: 'sales', manage: 0 },
  view: 'all',
  $: (s) => document.querySelector(s),
  esc: (s) =>
    String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])),
  hasOwnerPower: function (u) {
    u = u || this.currentUser
    return !!u && (u.role === 'owner' || !!u.manage)
  },
  orderListScreenId: () => 'orders',
}

const fnNames = [
  'dueAttention',
  'dueConfirmed',
  'dueNeedsConfirm',
  'dueItems',
  'dueStatusText',
  'canSeeDetailFlags',
  'detailDash',
  'orderDetailItemsHtml',
  'orderDetailHtml',
  'detailListIds',
  'syncOrderDetailSelection',
  'closeOrderDetail',
  'paintOrderDetail',
  'openOrderDetail',
  'ensureOrderDetailControls',
]
for (const name of fnNames) {
  // eslint-disable-next-line no-new-func
  const fn = new Function(
    'sandbox',
    `with (sandbox) { ${sliceFn(name)}; return ${name}; }`,
  )(sandbox)
  sandbox[name] = fn
  // bind so `this` is unused; functions use free vars via with
}

// Render 3 rows like the list (minimal), then bind the same click handler as app.js
const rows = document.querySelector('#rows')
rows.innerHTML = orders
  .map(
    (o) =>
      `<tr class="order-row" data-id="${o.id}"><td>${o.customer}</td><td>${o.number}</td><td><button class="quiet open" data-id="${o.id}">開く</button></td></tr>`,
  )
  .join('')

sandbox.ensureOrderDetailControls()
rows.addEventListener('click', (e) => {
  const interactive = e.target.closest('button,a,input,label,select,textarea,[data-flag]')
  if (interactive) return
  const tr = e.target.closest('tr.order-row[data-id]')
  if (!tr || !rows.contains(tr)) return
  sandbox.openOrderDetail(tr.dataset.id)
})

// Click first data cell (not the button)
const firstRow = rows.querySelector('tr.order-row[data-id="101"] td')
firstRow.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))

const panel = document.querySelector('#orderdetail')
const body = document.querySelector('#orderdetailbody')
assert.ok(panel, 'panel missing')
assert.notStrictEqual(panel.tagName.toLowerCase(), 'aside')
assert.strictEqual(panel.tagName.toLowerCase(), 'section')
assert.strictEqual(panel.hidden, false)
const text = body.textContent
assert.ok(text.includes('ダミー顧客ア'), text)
assert.ok(text.includes('D-101'), text)
assert.ok(text.includes('M'), text)
assert.ok(text.includes('袖丈つめ'), text)
assert.ok(text.includes('急ぎ対応メモA'), text)
assert.ok(text.includes('営業担当'), text)
assert.ok(!text.includes('印刷済') && !text.includes('未印刷'), 'sales must not see print: ' + text)
assert.ok(!text.includes('ピッキング済') && !text.includes('未ピッキング'), 'sales must not see picking: ' + text)

// Button click must not open (or change) via interactive guard — open a closed panel via close then click button
sandbox.closeOrderDetail()
assert.strictEqual(panel.hidden, true)
rows.querySelector('button.open[data-id="101"]').dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
assert.strictEqual(panel.hidden, true, 'button click must not open panel')

console.log('ok')
