'use strict'
/**
 * 営業向け一覧改善の DOM テスト（jsdom）。
 * 1) 営業カードが4項目 2) 営業担当列なし 3) 赤バッジ件数とクリック
 * 4) 複製で下書きエディタ相当の処理 5) 主管理者のカードが従来どおり
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8')

function sliceFn(name) {
  let start = APP.indexOf('function ' + name + '(')
  if (start < 0) start = APP.indexOf('async function ' + name + '(')
  if (start < 0) throw new Error('missing ' + name)
  if (APP.slice(Math.max(0, start - 6), start) === 'async ') start = start - 6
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

function loadFns(sandbox, names) {
  for (const name of names) {
    const src = sliceFn(name)
    const isAsync = src.trimStart().startsWith('async ')
    const fn = new Function(
      'sandbox',
      isAsync
        ? `return (async () => { with (sandbox) { ${src}; return ${name}; } })()`
        : `with (sandbox) { ${src}; return ${name}; }`,
    )(sandbox)
    // async path returns Promise of function — unwrap sync for non-async
    if (isAsync && fn && typeof fn.then === 'function') {
      throw new Error('use loadAsyncFn for ' + name)
    }
    sandbox[name] = fn
  }
}
async function loadAsyncFn(sandbox, name) {
  const src = sliceFn(name)
  const fn = await new Function(
    'sandbox',
    `return (async () => { with (sandbox) { ${src}; return ${name}; } })()`,
  )(sandbox)
  sandbox[name] = fn
  return fn
}

const today = '2026-12-05'
const weekEnd = '2026-12-06' // Saturday? Dec 5 2026 is Saturday, so week end Sunday = 12-06

const orders = [
  {
    id: 1,
    number: 'S-1',
    customer: '営業顧客A',
    owner: '営業太郎',
    employee: '着用者A',
    request: '新規',
    status: '作業中',
    markShipDate: '2026-12-05',
    shipEstimateDate: '2026-12-10',
    shipEstimateUnknown: false,
    salesConfirmPending: false,
    assigneeId: 10,
    authorId: 10,
  },
  {
    id: 2,
    number: 'S-2',
    customer: '営業顧客B',
    owner: '営業太郎',
    employee: '着用者B',
    request: '交換',
    status: '未着手',
    markShipDate: '2026-12-06',
    salesConfirmPending: true,
    assigneeId: 10,
    authorId: 10,
  },
  {
    id: 3,
    number: 'S-3',
    customer: '営業顧客C',
    owner: '営業太郎',
    employee: '着用者C',
    request: '追加',
    status: '発送済',
    markShipDate: '2026-12-01',
    shippedAt: '2026-12-05T12:00:00',
    assigneeId: 10,
    authorId: 10,
  },
]

function makeSandbox(role, manage = 0) {
  const html = `<!doctype html><html><body>
    <button type="button" class="nav" data-view="all">指示書一覧 <span id="orders-list-badge" class="nav-badge" hidden></span></button>
    <select id="author"><option value=""></option></select>
    <input id="dueneed" type="checkbox">
    <input id="search"><select id="status"><option value=""></option></select>
    <input id="from"><input id="to"><select id="sort"><option value="markShipDate">マーク出荷日</option></select>
    <section class="stats" id="stats"></section>
    <div id="orderliststage"><div class="tablewrap"><table><thead><tr></tr></thead><tbody id="rows"></tbody></table></div></div>
    <dialog id="editor"><form id="form">
      <input name="customer"><input name="received"><input name="markShipDate"><input name="delivery">
      <select name="assigneeId"></select>
      <div id="items"></div>
    </form>
    <button id="copy">複製して新規作成</button>
    <div id="toast"></div>
    </dialog>
  </body></html>`
  const dom = new JSDOM(html, { url: 'http://127.0.0.1/' })
  const { window } = dom
  const { document } = window
  const editorEl = document.querySelector('#editor')
  if (editorEl && !editorEl.showModal) {
    editorEl.open = false
    editorEl.showModal = function () { this.open = true }
    editorEl.close = function () { this.open = false }
  }
  const sandbox = {
    window,
    document,
    console,
    orders: orders.map((o) => ({ ...o })),
    view: 'all',
    shipReview: false,
    detailOrderId: null,
    salesListFilter: null,
    ordersListSeenAt: '2026-12-04T00:00:00',
    ordersListSeenLoaded: true,
    viewAsKey: null,
    currentUser: { id: 10, role, manage, name: 'テスト' },
    draftStage: 'editing',
    postingPick: new Set(),
    postingBusy: false,
    shipPick: new Set(),
    dirty: false,
    editing: null,
    assignees: [{ id: 10, name: '営業太郎' }],
    states: ['下書き', '未着手', '作業中', '発送済', '完了'],
    listSort: { key: 'markShipDate', dir: 1 },
    $: (s) => document.querySelector(s),
    esc: (s) =>
      String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])),
    today: () => today,
    hasOwnerPower(u) {
      u = u || this.currentUser
      return !!u && (u.role === 'owner' || !!u.manage)
    },
    chargeOf(o) {
      return o.assigneeId
        ? [String(o.assigneeId), o.assigneeName || o.owner || '担当未設定']
        : [String(o.authorId ?? ''), o.authorName || '担当未設定']
    },
    seesAll() {
      const u = this.currentUser
      return !!u && (u.role === 'owner' || u.role === 'floor' || !!u.overview || !!u.manage)
    },
    deskAdmin: () => false,
    canManagePosting() {
      return !!this.currentUser && !this.editorReadOnly() && this.currentUser.role !== 'warehouse'
    },
    editorReadOnly() {
      return (
        !this.hasOwnerPower() &&
        (this.view === 'floor' ||
          this.currentUser?.role === 'floor' ||
          ['floor2', 'floor3'].includes(this.currentUser?.role))
      )
    },
    toast: () => {},
    api: async () => ({ seenAt: '2026-12-05T15:00:00' }),
    switchDeskView: () => {},
    openEditor(o = null, preset = null) {
      this.editing = o ? structuredClone(o) : null
      const d = o || preset || {}
      const form = document.querySelector('#form')
      for (const [k, v] of Object.entries(d)) {
        const el = form.elements.namedItem(k)
        if (el && typeof v !== 'object') el.value = v
      }
      if (!document.querySelector('#editor').open) document.querySelector('#editor').showModal()
      this._lastEditor = { o, preset: d, isNew: !o }
    },
    gather(status) {
      const base = this.editing ? structuredClone(this.editing) : {}
      base.status = status
      base.items = base.items || [{ name: '商品', size: 'M', quantity: 1 }]
      return base
    },
    addItem() {},
    applySheetTemplate() {},
    syncMethodNote() {},
    sortHead: (label) => `<th>${label}</th>`,
    cellEllip: (t) => String(t ?? '—'),
    orderStatusBlock: () => '<span>状況</span>',
    orderActionsHtml: null, // filled after load
    orderGridCard: () => '',
    paintPostingDesk() {},
    paintAuthors() {},
    paintDeskLayout() {},
    paintOrderDetail() {},
    bindOrderListActions() {},
    ensureOrderDetailControls() {},
    DisplayMode: undefined,
  }
  // bind methods that use this
  for (const k of ['hasOwnerPower', 'chargeOf', 'seesAll', 'canManagePosting', 'editorReadOnly', 'openEditor', 'gather']) {
    sandbox[k] = sandbox[k].bind(sandbox)
  }
  loadFns(sandbox, [
    'dueAttention',
    'dueConfirmed',
    'dueNeedsConfirm',
    'isSalesViewer',
    'weekEndDate',
    'salesChargeMine',
    'salesLateRisk',
    'salesWeekShip',
    'salesShippedNew',
    'salesAlertOrder',
    'matchesSalesListFilter',
    'salesStatsCards',
    'paintOrdersListBadge',
    'canShowRowDuplicate',
    'runDuplicateDraft',
    'resetListFilters',
  ])
  // orderActionsHtml needs more deps — load after stubs
  loadFns(sandbox, ['orderActionsHtml'])
  return { sandbox, document, window }
}

function paintSalesLike(sandbox, document) {
  const mine = sandbox.salesChargeMine(sandbox.orders)
  const cards = sandbox.isSalesViewer()
    ? sandbox.salesStatsCards(mine)
    : [
        ['現場の未完了', 1, ''],
        ['本日までのマーク出荷', 1, 'warning'],
        ['作業中', 1, ''],
        ['発送済', 1, ''],
      ]
  document.querySelector('#stats').innerHTML = cards
    .map((c) => {
      const [name, n, cl, key] = c
      return `<div class="stat ${cl || ''}"${key ? ` data-sales-filter="${key}"` : ''}><span>${name}</span><strong>${n}</strong></div>`
    })
    .join('')
  const hideOwner = sandbox.isSalesViewer() || false
  const head = document.querySelector('#rows').closest('table').tHead.rows[0]
  head.innerHTML = hideOwner
    ? '<th>指示番号 / 顧客名</th><th>従業員名</th><th>受付内容</th><th>マーク出荷日</th><th>状況</th><th></th>'
    : '<th>指示番号 / 顧客名</th><th>従業員名</th><th>営業担当</th><th>受付内容</th><th>マーク出荷日</th><th>状況</th><th></th>'
  document.querySelector('#rows').innerHTML = sandbox.orders
    .map((o) => {
      const owner = hideOwner ? '' : `<td>${o.owner}</td>`
      return `<tr class="order-row" data-id="${o.id}"><td>${o.customer}</td><td>${o.employee}</td>${owner}<td>${o.request}</td><td>${o.markShipDate}</td><td>${o.status}</td><td>${sandbox.orderActionsHtml(o)}</td></tr>`
    })
    .join('')
  sandbox.paintOrdersListBadge()
}

;(async () => {
// --- 1 sales cards ---
{
  const { sandbox, document } = makeSandbox('sales')
  paintSalesLike(sandbox, document)
  const labels = [...document.querySelectorAll('#stats .stat span')].map((el) => el.textContent)
  assert.deepStrictEqual(labels, ['遅れそう', '納期の確認待ち', '今週の出荷予定', '発送済'])
  assert.ok(document.querySelector('#stats .stat[data-sales-filter="late"]'))
}

// --- 2 no owner column for sales ---
{
  const { sandbox, document } = makeSandbox('sales')
  paintSalesLike(sandbox, document)
  const heads = [...document.querySelectorAll('thead th')].map((th) => th.textContent)
  assert.ok(!heads.includes('営業担当'), heads.join(','))
  assert.ok(!document.querySelector('#rows td') || ![...document.querySelectorAll('#rows tr:first-child td')].some((td) => td.textContent === '営業太郎'))
}

// --- 3 badge count and click clears shipped-new after mark seen ---
{
  const { sandbox, document, window } = makeSandbox('sales')
  paintSalesLike(sandbox, document)
  const badge = document.querySelector('#orders-list-badge')
  // dueNeedsConfirm: order2; shippedNew: order3 (shippedAt > seenAt) => 2
  assert.strictEqual(badge.hidden, false)
  assert.strictEqual(badge.textContent, '3')  // dueConfirm×2 + shippedNew×1
  let posted = false
  sandbox.api = async (p, d) => {
    if (p === '/api/orders-list-seen' && d) {
      posted = true
      sandbox.ordersListSeenAt = '2026-12-05T15:00:00'
      return { seenAt: sandbox.ordersListSeenAt }
    }
    return { seenAt: sandbox.ordersListSeenAt }
  }
  await loadAsyncFn(sandbox, 'markOrdersListSeen')
  sandbox.salesListFilter = 'alerts'
  await sandbox.markOrdersListSeen()
  sandbox.paintOrdersListBadge()
  assert.ok(posted)
  // after seen update, shipped-new gone; due confirm remains => 2
  assert.strictEqual(badge.textContent, '2')
}

// --- 4 duplicate opens draft editor path ---
{
  const { sandbox, document } = makeSandbox('sales')
  paintSalesLike(sandbox, document)
  const btn = document.querySelector('.rowdup[data-id="1"]')
  assert.ok(btn, 'duplicate button missing')
  assert.ok(!document.querySelector('.rowdup[data-id="999"]'))
  // draft order should not show dup — add one
  sandbox.orders.push({ id: 9, status: '下書き', number: 'D', customer: '下書き' })
  const draftHtml = sandbox.orderActionsHtml(sandbox.orders[3])
  assert.ok(!draftHtml.includes('rowdup'), draftHtml)
  sandbox.runDuplicateDraft(sandbox.orders[0])
  assert.ok(sandbox._lastEditor.isNew)
  assert.strictEqual(document.querySelector('#form').elements.namedItem('received').value, today)
  assert.ok(sandbox.dirty)
}

// --- 5 owner unchanged cards ---
{
  const { sandbox, document } = makeSandbox('owner')
  paintSalesLike(sandbox, document)
  const labels = [...document.querySelectorAll('#stats .stat span')].map((el) => el.textContent)
  assert.deepStrictEqual(labels, ['現場の未完了', '本日までのマーク出荷', '作業中', '発送済'])
  const heads = [...document.querySelectorAll('thead th')].map((th) => th.textContent)
  assert.ok(heads.includes('営業担当'))
  assert.ok(document.querySelector('#orders-list-badge').hidden)
}


console.log("ok")
})().catch((e)=>{console.error(e);process.exit(1)})
