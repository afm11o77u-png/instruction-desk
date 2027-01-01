'use strict'
/**
 * 現場の作業一覧では複製を出さないこと、遅延登録ポップアップが従来どおり保存できること。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const STYLE = fs.readFileSync(path.join(ROOT, 'style.css'), 'utf8')

function sliceFn(name) {
  let start = APP.indexOf('function ' + name + '(')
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

function sliceAssign(prefix, nextPrefix) {
  const start = APP.indexOf(prefix)
  if (start < 0) throw new Error('missing ' + prefix)
  const end = APP.indexOf(nextPrefix, start + prefix.length)
  if (end < 0) throw new Error('missing ' + nextPrefix)
  return APP.slice(start, end)
}

function loadFn(sandbox, name) {
  const src = sliceFn(name)
  const fn = new Function('sandbox', `with (sandbox) { ${src}; return ${name}; }`)(sandbox)
  sandbox[name] = fn
  return fn
}

function polyfillDialog(el) {
  if (!el || el.showModal) return
  el.open = false
  el.showModal = function () { this.open = true }
  el.close = function () { this.open = false }
}

function delayDialogHtml() {
  const start = INDEX.indexOf('<dialog id="delaydesk">')
  const end = INDEX.indexOf('</dialog>', start)
  if (start < 0 || end < 0) throw new Error('delaydesk missing')
  return INDEX.slice(start, end + '</dialog>'.length)
}

function makeListSandbox(view, role) {
  const html = `<!doctype html><html><body>
    <input id="search"><select id="status"><option value=""></option></select>
    <input id="from"><input id="to"><select id="sort"><option value="markShipDate"></option></select>
  </body></html>`
  const { window } = new JSDOM(html, { url: 'http://127.0.0.1/' })
  const { document } = window
  const sandbox = {
    window,
    document,
    view,
    currentUser: { id: 1, role, manage: role === 'owner' ? 1 : 0, name: '担当' },
    postingPick: new Set(),
    postingBusy: false,
    $: (s) => document.querySelector(s),
    esc: (s) => String(s ?? ''),
    canUseDrafts: () => true,
    hasOwnerPower(u) {
      u = u || this.currentUser
      return !!u && (u.role === 'owner' || !!u.manage)
    },
  }
  sandbox.hasOwnerPower = sandbox.hasOwnerPower.bind(sandbox)
  loadFn(sandbox, 'editorReadOnly')
  loadFn(sandbox, 'canShowRowDuplicate')
  loadFn(sandbox, 'orderActionsHtml')
  return sandbox
}

function makeDelaySandbox() {
  const html = `<!doctype html><html><body>
    ${delayDialogHtml()}
    <dialog id="duedesk"></dialog>
  </body></html>`
  const { window } = new JSDOM(html, { url: 'http://127.0.0.1/' })
  const { document } = window
  polyfillDialog(document.querySelector('#delaydesk'))
  polyfillDialog(document.querySelector('#duedesk'))
  const order = {
    id: 11,
    version: 3,
    number: 'F-11',
    customer: '顧客A',
    employee: '着用者A',
    status: '作業中',
    markShipDate: '2026-12-20',
    floorProgress: '通常作業',
    floorNote: '',
    shipEstimateDate: '',
    shipEstimateUnknown: false,
    items: [
      { name: '作業服', sku: 'A1', size: 'M', quantity: 4, lineId: 'L1' },
      { name: 'とても長い商品名の防寒ブルゾン作業着', sku: 'B22', size: 'LL', quantity: 7, lineId: 'L2' },
    ],
    shortages: [],
  }
  const sandbox = {
    window,
    document,
    console,
    orders: [order],
    dueOrder: null,
    busy: false,
    currentUser: { id: 2, role: 'floor', manage: 0, name: '現場' },
    $: (s) => document.querySelector(s),
    esc: (s) => String(s ?? ''),
    today: () => '2026-12-10',
    toast: (msg) => { sandbox._toast = msg },
    render: () => {},
    api: async (url, body) => {
      sandbox._posted = { url, body }
      return { ...order, ...body, version: order.version + 1 }
    },
    hasOwnerPower(u) {
      u = u || this.currentUser
      return !!u && (u.role === 'owner' || !!u.manage)
    },
  }
  sandbox.hasOwnerPower = sandbox.hasOwnerPower.bind(sandbox)
  for (const name of [
    'dueCanEdit',
    'dueLineIds',
    'supplyLabel',
    'repairDelayDefaultProgress',
    'delayKindOf',
    'selectedDelayKind',
    'syncDelayKind',
    'syncDelayUnknown',
    'shortageQtyMap',
    'paintDelayShortages',
    'readDelayShortages',
    'openDelay',
    'replaceDue',
  ]) loadFn(sandbox, name)
  sandbox.dueCanEdit = sandbox.dueCanEdit.bind(sandbox)
  const bind = sliceAssign("$('#delayform').onsubmit=", "$('#dueconfirmbtn').onclick=")
  new Function('sandbox', `with (sandbox) { ${bind} }`)(sandbox)
  document.querySelectorAll('input[name="delaykind"]').forEach((el) => {
    el.onchange = sandbox.syncDelayKind
  })
  document.querySelector('#delayunknown').onchange = sandbox.syncDelayUnknown
  return { sandbox, document, order }
}

assert.ok(INDEX.includes('/app.js?v=20270101_delay_shortage_rows'))
assert.ok(INDEX.includes('/style.css?v=20270101_delay_shortage_rows'))
assert.ok(!INDEX.includes('/app.js?v=20270101_carry_stock'))
assert.ok(!INDEX.includes('/style.css?v=20270101_labeldesk_ui'))
assert.ok(!INDEX.includes('/app.js?v=20270101_fee_invoice'))
assert.ok(!INDEX.includes('/style.css?v=20270101_placement_width'))
assert.ok(APP.includes("function canShowRowDuplicate(o){return view!=='floor'&&!editorReadOnly()&&o&&o.status!=='下書き'}"))
assert.ok(STYLE.includes('#delaydesk input[type=radio]'))
assert.ok(STYLE.includes('width:1em;height:1em'))
assert.ok(STYLE.includes('flex-flow:row wrap'))
assert.ok(STYLE.includes('white-space:nowrap'))
assert.ok(STYLE.includes('writing-mode:horizontal-tb'))
assert.ok(STYLE.includes('#delayshortagerows .shortageqtyhead'))
assert.ok(STYLE.includes('#delayshortagerows .shortageqtyname'))
assert.ok(STYLE.includes('text-overflow:ellipsis'))
assert.ok(STYLE.includes('white-space:nowrap'))
assert.ok(!INDEX.includes('遅延の種類を選び、必要な項目だけ入力してください'))

{
  const posted = { id: 1, status: '作業中', number: 'S-1' }
  const floorOwner = makeListSandbox('floor', 'owner')
  const floorHtml = floorOwner.orderActionsHtml(posted)
  assert.ok(!floorHtml.includes('rowdup'), floorHtml)
  assert.ok(!floorHtml.includes('複製'), floorHtml)
  assert.ok(floorHtml.includes('delayopen'), floorHtml)

  const floorUser = makeListSandbox('floor', 'floor')
  assert.ok(!floorUser.orderActionsHtml(posted).includes('rowdup'))

  const sales = makeListSandbox('all', 'sales')
  const salesHtml = sales.orderActionsHtml(posted)
  assert.ok(salesHtml.includes('rowdup'), salesHtml)
  assert.ok(salesHtml.includes('複製'), salesHtml)
}

;(async () => {
  const { sandbox, document, order } = makeDelaySandbox()
  sandbox.openDelay(order)
  assert.strictEqual(document.querySelector('#delaydesk').open, true)
  assert.strictEqual(document.querySelector('#delaycustomer').textContent, '顧客A')
  assert.strictEqual(document.querySelector('input[name="delaykind"]:checked').value, 'repair')
  assert.strictEqual(document.querySelector('#delayrepair').hidden, false)
  assert.strictEqual(document.querySelector('#delayshortage').hidden, true)

  document.querySelector('#delayprogress').value = '修理中'
  document.querySelector('#delayestimate').value = '2026-12-22'
  document.querySelector('#delaynote').value = '部材待ち'
  await document.querySelector('#delayform').onsubmit({ preventDefault() {} })
  assert.ok(sandbox._posted, 'delay save should post')
  assert.strictEqual(sandbox._posted.url, '/api/orders/floor-progress')
  assert.strictEqual(sandbox._posted.body.id, 11)
  assert.strictEqual(sandbox._posted.body.floorProgress, '修理中')
  assert.strictEqual(sandbox._posted.body.shipEstimateDate, '2026-12-22')
  assert.strictEqual(sandbox._posted.body.floorNote, '部材待ち')
  assert.ok(!('shortages' in sandbox._posted.body))
  assert.strictEqual(sandbox._toast, '修理遅延を保存しました。')
  assert.strictEqual(document.querySelector('#delaydesk').open, false)

  sandbox._posted = null
  sandbox.openDelay(order)
  document.querySelector('input[name="delaykind"][value="shortage"]').checked = true
  sandbox.syncDelayKind()
  const shortageBox = document.querySelector('#delayshortagerows')
  const head = shortageBox.querySelector('.shortageqtyhead')
  assert.ok(head, 'shortage table should have a header row')
  assert.deepStrictEqual([...head.children].map((el) => el.textContent), ['商品名', '出荷枚数', '不足枚数'])
  assert.strictEqual(head.children.length, 3)
  const shortageRows = [...shortageBox.querySelectorAll('.shortageqtyrow')]
  assert.strictEqual(shortageRows.length, 2)
  for (const row of shortageRows) {
    assert.strictEqual(row.children.length, 3, row.innerHTML)
    assert.ok(row.children[0].classList.contains('shortageqtyname'))
    assert.ok(row.children[1].classList.contains('shipqty'))
    assert.strictEqual(row.children[2].getAttribute('data-k'), 'qty')
    assert.ok(row.children[0].getAttribute('title'))
    assert.strictEqual(row.children[0].getAttribute('title'), row.children[0].textContent)
  }
  assert.strictEqual(shortageRows[0].querySelector('.shortageqtyname').textContent, '作業服 / A1 / M')
  assert.strictEqual(shortageRows[0].querySelector('.shipqty').textContent, '4')
  assert.strictEqual(shortageRows[1].querySelector('.shortageqtyname').textContent, 'とても長い商品名の防寒ブルゾン作業着 / B22 / LL')
  assert.strictEqual(shortageRows[1].querySelector('.shipqty').textContent, '7')
  const qty = document.querySelector('#delayshortagerows [data-k="qty"]')
  qty.value = ''
  await document.querySelector('#delayform').onsubmit({ preventDefault() {} })
  assert.strictEqual(sandbox._posted, null)
  assert.strictEqual(document.querySelector('#delayerror').textContent, '不足枚数は0以上の整数で入力してください。')

  qty.value = '2'
  await document.querySelector('#delayform').onsubmit({ preventDefault() {} })
  assert.ok(sandbox._posted)
  assert.deepStrictEqual(sandbox._posted.body.shortages, [{ lineId: 'L1', qty: 2 }])
  assert.strictEqual(sandbox._posted.body.floorProgress, '通常作業')
  assert.strictEqual(sandbox._toast, '在庫不足を保存しました。')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
