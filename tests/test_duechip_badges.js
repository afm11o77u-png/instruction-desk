'use strict'
/**
 * dueChip バッジ化（RW-80）の DOM / 単体テスト。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8')

function sliceFn(name) {
  let start = APP.indexOf('function ' + name + '(')
  if (start < 0) throw new Error('missing ' + name)
  let i = APP.indexOf('{', start)
  let depth = 0
  for (; i < APP.length; i++) {
    if (APP[i] === '{') depth++
    else if (APP[i] === '}') {
      depth--
      if (depth === 0) return APP.slice(start, i + 1)
    }
  }
  throw new Error('unclosed ' + name)
}

function loadFns(sandbox, names) {
  for (const name of names) {
    const src = sliceFn(name)
    sandbox[name] = new Function('sandbox', `with (sandbox) { ${src}; return ${name}; }`)(sandbox)
  }
}

const esc = (s) =>
  String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))

function baseSandbox() {
  const sandbox = { esc, Array, String, Set }
  loadFns(sandbox, [
    'dueAttention',
    'dueConfirmed',
    'dueNeedsConfirm',
    'dueItems',
    'dueHasAlert',
    'dueChip',
    'dueStatusText',
  ])
  return sandbox
}

;(function () {
  const s = baseSandbox()

  assert.deepStrictEqual(s.dueItems({}), [])
  assert.strictEqual(s.dueChip({}), '')
  assert.strictEqual(s.dueStatusText({}), '—')
  assert.strictEqual(s.dueHasAlert({}), false)

  const stockWait = {
    floorUpdatedAt: '2026-12-01T10:00:00',
    floorProgress: '通常作業',
    shortages: [{ supply: '手配中' }, { supply: '入荷済み' }],
  }
  let items = s.dueItems(stockWait)
  assert.ok(items.some((x) => x.label === '在庫不足 1件' && x.heavy))
  assert.ok(s.dueChip(stockWait).includes('due-badge-heavy'))
  assert.ok(s.dueChip(stockWait).includes('在庫不足 1件'))
  assert.ok(s.dueHasAlert(stockWait))
  assert.strictEqual(s.dueStatusText(stockWait), items.map((x) => x.label).join(' · '))
  assert.ok(!s.dueChip(stockWait).includes(' · '))

  const stockDone = {
    floorUpdatedAt: '2026-12-01T10:00:00',
    floorProgress: '通常作業',
    shortages: [{ supply: '入荷済み' }],
  }
  items = s.dueItems(stockDone)
  assert.ok(items.some((x) => x.label === '入荷済み' && !x.heavy))
  assert.ok(s.dueChip(stockDone).includes('due-badge-light'))
  assert.strictEqual(s.dueHasAlert(stockDone), false)

  for (const [prog, heavy] of [
    ['修理待ち', true],
    ['修理中', true],
    ['修理完了', false],
  ]) {
    const o = { floorUpdatedAt: 't', floorProgress: prog, shortages: [] }
    items = s.dueItems(o)
    assert.ok(items.some((x) => x.label === prog && x.heavy === heavy), prog)
  }

  const late = {
    floorUpdatedAt: 't',
    floorProgress: '通常作業',
    markShipDate: '2026-12-01',
    shipEstimateDate: '2026-12-10',
    shortages: [],
  }
  items = s.dueItems(late)
  assert.ok(items.some((x) => x.label === '指定超過' && x.heavy))
  assert.ok(items.some((x) => x.label === '代替 12/10' && !x.heavy))
  assert.ok(s.dueHasAlert(late))

  const need = {
    floorUpdatedAt: 't',
    floorProgress: '通常作業',
    shipEstimateUnknown: true,
    shortages: [],
  }
  items = s.dueItems(need)
  assert.ok(items.some((x) => x.label === '代替未定' && x.heavy))
  assert.ok(items.some((x) => x.label === '要確認' && x.heavy))
  assert.ok(s.dueHasAlert(need))

  const confirmed = {
    floorUpdatedAt: 't',
    floorProgress: '通常作業',
    shipEstimateUnknown: true,
    salesConfirmedAt: '2026-12-01T12:00:00',
    salesConfirmedEstimate: '',
    salesConfirmedUnknown: true,
    salesConfirmedMark: '',
    markShipDate: '',
    shortages: [],
  }
  items = s.dueItems(confirmed)
  assert.ok(items.some((x) => x.label === '確認済み' && !x.heavy))
  assert.ok(!items.some((x) => x.label === '要確認'))

  // リスト状況セル・カード HTML
  s.states = ['下書き', '未着手', '作業中', '発送済', '完了']
  s.view = 'all'
  s.shipReview = false
  s.hasOwnerPower = () => false
  s.today = () => '2026-12-05'
  s.orderActionsHtml = () => '<button class="quiet open">開く</button>'
  s.ownerStatusSelect = () => ''
  s.scanWhen = (v) => v || ''
  loadFns(s, ['requestWorkSummary', 'requestCellHtml', 'orderStatusBand', 'orderStatusBlock', 'orderGridCard'])

  const flagChecks = () => ''
  const block = s.orderStatusBlock(need, flagChecks)
  assert.ok(block.includes('due-badge-heavy'))
  assert.ok(block.includes('代替未定'))

  const card = s.orderGridCard(need, flagChecks)
  assert.ok(card.includes('due-alert'))
  assert.ok(card.includes('due-badge-heavy'))
  assert.ok(card.indexOf('dm-status') < card.indexOf('duechip'))
  assert.ok(card.indexOf('duechip') < card.indexOf('dm-mark'))

  const lightCard = s.orderGridCard(stockDone, flagChecks)
  assert.ok(!lightCard.includes('due-alert'))
  assert.ok(lightCard.includes('due-badge-light'))

  // 行 HTML 相当
  const alert = s.dueHasAlert(need) ? ' due-alert' : ''
  const row = `<tr class="order-row${alert}" data-id="1"><td>${block}</td></tr>`
  assert.ok(row.includes('order-row due-alert'))
  assert.ok(row.includes('due-badge'))

  // .nav-badge と due-badge が同居しても混ざらない
  const chip = s.dueChip(need)
  const dom = new JSDOM(`<!doctype html><html><body>
    <button class="nav" data-view="all">指示書一覧 <span id="orders-list-badge" class="nav-badge">2</span></button>
    <div id="sample">${chip}</div>
  </body></html>`)
  const badge = dom.window.document.getElementById('orders-list-badge')
  assert.ok(badge.classList.contains('nav-badge'))
  assert.ok(!badge.classList.contains('due-badge'))
  const due = dom.window.document.querySelector('#sample .due-badge')
  assert.ok(due)
  assert.ok(!due.classList.contains('nav-badge'))

  const css = fs.readFileSync(path.join(ROOT, 'style.css'), 'utf8')
  assert.ok(css.includes('background:#d9480f'))
  assert.ok(css.includes('.due-badge-heavy') && css.includes('background:#7a1f1f'))
  assert.ok(css.includes('@media print{.due-badge-heavy{background:#1a1a1a'))
  assert.ok(css.includes('print-color-adjust:exact'))
  assert.ok(css.includes('box-shadow:inset 4px 0 0 #7a1f1f'))
  assert.ok(css.includes('box-shadow:inset 4px 0 0 #111'))

  console.log('ok')
})()
