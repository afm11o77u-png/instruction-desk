'use strict'
/**
 * 管理担当持込: 顧客→商品→品番自動→サイズ、メニューの出し分け。
 * ダミー応答のみ。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const PICKING = fs.readFileSync(path.join(ROOT, 'picking.html'), 'utf8')

function dummyUser(role, extra = {}) {
  return Object.assign({
    id: role === 'owner' ? 1 : 11,
    login: `${role}@example.test`,
    name: `${role}ダミー`,
    role,
    manage: 0,
    overview: 0,
    sales_manager: 0,
    mark_kintai: 0,
    must_change: 0,
    active: 1,
  }, extra)
}

function jsonResponse(window, body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    blob: async () => new window.Blob(['x']),
  }
}

async function waitFor(fn, label) {
  for (let i = 0; i < 80; i++) {
    if (fn()) return
    await new Promise((resolve) => setTimeout(resolve, 40))
  }
  assert.fail(label)
}

async function bootIndex(user, url) {
  const html = INDEX.replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const store = new Map()
  const localStorage = {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => { store.set(k, String(v)) },
    removeItem: (k) => { store.delete(k) },
  }
  const dom = new JSDOM(html, {
    url,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.SHOW_TOP_MENU = true
      window.confirm = () => true
      Object.defineProperty(window, 'localStorage', { value: localStorage })
      if (window.HTMLDialogElement) {
        window.HTMLDialogElement.prototype.showModal = function () { if (this.open) throw new Error('InvalidStateError: dialog already open'); this.setAttribute('open', ''); this.open = true }
        window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); this.open = false }
      }
      window.fetch = async (req) => {
        const pathName = String(req)
        if (pathName === '/api/me') return jsonResponse(window, { user, show_top_menu: true })
        if (pathName === '/api/orders') return jsonResponse(window, [])
        if (pathName === '/api/assignees') return jsonResponse(window, [])
        if (pathName.startsWith('/api/placements')) return jsonResponse(window, [])
        if (pathName.startsWith('/api/shipments')) return jsonResponse(window, [])
        if (pathName.startsWith('/api/name-labels')) return jsonResponse(window, { rows: [] })
        return jsonResponse(window, { error: 'unmocked ' + pathName }, 404)
      }
    },
  })
  const { window } = dom
  for (const file of ['app.js', 'placement.js', 'desk-nav.js', 'account.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await waitFor(() => window.document.body.classList.contains('authenticated'), `${user.role} でログインできること: ${errors.join(' / ')}`)
  return { window, errors }
}

const DEFAULT_CARRY_DAY = {
  canOutbound: true,
  printedAt: '',
  sources: [],
  manual: [
    { key: 'carry:2026-12-20:aaaaaaaaaaaa', customer: 'ダミー商事', name: 'ダミー上着', maker: '仕入先', sku: 'MK-01', size: 'M', condition: '新品', quantity: 1, note: '', stockLinked: true, canSelectOutbound: true, outbound: false },
    { key: 'carry:2026-12-20:bbbbbbbbbbbb', customer: 'ダミー商事', name: 'ダミー上着', maker: '仕入先', sku: 'MK-01', size: 'M', condition: '新品', quantity: 1, note: '', stockLinked: true, canSelectOutbound: false, outbound: true, outboundBy: 'sales', outboundAt: '2026-12-20T10:00:00' },
    { key: 'carry:2026-12-20:cccccccccccc', customer: 'ダミー商事', name: 'ダミー上着', maker: '仕入先', sku: 'MK-01', size: 'L', condition: '新品', quantity: 1, note: '', stockLinked: true, canSelectOutbound: true, outbound: false, undoBy: 'sales', undoAt: '2026-12-20T11:00:00' },
  ],
}

async function bootPicking(user, carry = 'in', carryDay = DEFAULT_CARRY_DAY) {
  const html = PICKING.replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const calls = []
  const dom = new JSDOM(html, {
    url: 'http://127.0.0.1/picking?embed=1&carry=' + carry,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.confirm = () => true
      window.crypto = { randomUUID: () => 'aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee' }
      if (window.HTMLDialogElement) {
        window.HTMLDialogElement.prototype.showModal = function () { if (this.open) throw new Error('InvalidStateError: dialog already open'); this.setAttribute('open', ''); this.open = true }
        window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); this.open = false }
      }
      window.fetch = async (req, opt) => {
        const pathName = String(req)
        const body = opt && opt.body ? JSON.parse(opt.body) : {}
        calls.push({ pathName, body })
        if (pathName === '/api/me') return jsonResponse(window, { user })
        if (pathName === '/api/carry-input/list') return jsonResponse(window, { days: [] })
        if (pathName === '/api/carry-input/load') return jsonResponse(window, { day: body.day, version: 0, rows: [] })
        if (pathName === '/api/carry-input/catalog') {
          return jsonResponse(window, { customers: [{ id: 7, name: 'ダミー商事' }, { id: 8, name: '別顧客ダミー' }] })
        }
        if (pathName === '/api/carry-input/products') {
          if (body.customerId === 7) {
            return jsonResponse(window, { products: [{ customerProductId: 21, productId: 3, name: 'ダミー上着 紺', maker: 'ダミー仕入先', sku: 'MK-01', sizes: ['M', 'L'] }] })
          }
          return jsonResponse(window, { products: [{ customerProductId: 22, productId: 3, name: '別商品', maker: 'ダミー仕入先', sku: 'MK-01', sizes: ['S'] }] })
        }
        if (pathName === '/api/picking/carry-month') return jsonResponse(window, { month: '2026-12', days: [], missing: 0 })
        if (pathName === '/api/picking/carry-day') {
          return jsonResponse(window, carryDay)
        }
        if (pathName === '/api/picking/carry-check') {
          return jsonResponse(window, { ok: true })
        }
        if (pathName === '/api/picking/carry-outbound/preview') {
          const chosen = body.locations && body.locations['carry:2026-12-20:aaaaaaaaaaaa']
          return jsonResponse(window, {
            needsLocation: !chosen,
            needsShortageConfirm: false,
            lines: [{
              key: 'carry:2026-12-20:aaaaaaaaaaaa',
              customer: 'ダミー商事',
              name: 'ダミー上着',
              size: 'M',
              quantity: 1,
              locationId: chosen || null,
              locationLabel: chosen ? '発寒支店ダミー' : '',
              needsLocation: !chosen,
              locations: [{ id: 1, label: '石狩倉庫ダミー', qty: 2 }, { id: 2, label: '発寒支店ダミー', qty: 1 }],
              currentQty: chosen ? 1 : null,
              shortfall: chosen ? 0 : null,
              fingerprint: 'fp-1',
            }],
          })
        }
        if (pathName === '/api/carry-input/barcode') {
          if (body.barcode === 'BC-CARRY-001') {
            return jsonResponse(window, { found: true, customerProductId: 21, customerId: 7, productId: 3, customer: 'ダミー商事', name: 'ダミー上着 紺', maker: 'ダミー仕入先', sku: 'MK-01', size: 'M', sizes: ['M', 'L'], barcode: 'BC-CARRY-001', condition: '中古' })
          }
          return jsonResponse(window, { found: false, error: 'このバーコードは見つかりません。' })
        }
        return jsonResponse(window, { error: 'unmocked ' + pathName }, 404)
      }
    },
  })
  const { window } = dom
  for (const file of ['picking-route.js', 'picking.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  if (carry === 'in') await waitFor(() => window.document.querySelector('#carryinrows .carrypickbtn'), `入力画面が開くこと: ${errors.join(' / ')}`)
  else await waitFor(() => window.document.querySelector('#carryoutlist table') || window.document.querySelector('#carryoutlist p'), `一覧画面が開くこと: ${errors.join(' / ')}`)
  return { window, calls, errors }
}

async function testMenuSplit() {
  const floor = await bootIndex(dummyUser('floor'), 'http://127.0.0.1/?module=info')
  const floorIn = floor.window.document.querySelector('#markopsnav [data-view="carry-in"]')
  assert.ok(floorIn)
  assert.strictEqual(floorIn.hidden, false)
  assert.strictEqual(floorIn.textContent.trim(), '管理担当持込（入力）')
  assert.strictEqual(floor.window.document.querySelector('#markopsnav [data-view="carry-out"]'), null)
  assert.ok(floor.window.document.querySelector('#desknav [data-subgroup="desk-orders"] [data-view="carry-out"]'))

  const salesDesk = await bootIndex(dummyUser('sales'), 'http://127.0.0.1/?module=desk')
  const salesOut = salesDesk.window.document.querySelector('#desknav [data-subgroup="desk-orders"] [data-view="carry-out"]')
  assert.ok(salesOut)
  assert.strictEqual(salesOut.hidden, false)
  assert.strictEqual(salesOut.textContent.trim(), '管理担当持込（一覧・出庫）')
  const orders = salesDesk.window.document.querySelector('#desknav [data-subgroup="desk-orders"]')
  const orderLabels = [...orders.querySelectorAll('.nav')].map((n) => n.textContent.replace(/\s+/g, ' ').trim())
  assert.ok(orderLabels.indexOf('管理担当持込（一覧・出庫）') > orderLabels.findIndex((t) => t.startsWith('自分の書式')))
  const salesInfo = await bootIndex(dummyUser('sales'), 'http://127.0.0.1/?module=info')
  assert.strictEqual(salesInfo.window.document.querySelector('#markopsnav [data-view="carry-in"]').hidden, true)
  assert.strictEqual(salesInfo.window.document.querySelector('#markopsnav [data-view="carry-out"]'), null)
}

async function testPickerCascade() {
  const { window } = await bootPicking(dummyUser('floor'))
  const customerBtn = window.document.querySelector('[data-pick-field="customer"]')
  customerBtn.click()
  await waitFor(() => window.document.querySelector('#carrypicklist [data-pick-id="7"]'), '顧客候補が出ること')
  window.document.querySelector('#carrypicklist [data-pick-id="7"]').click()
  await waitFor(() => (window.document.querySelector('[data-pick-field="customer"]') || {}).textContent?.includes('ダミー商事'), '顧客が入ること')
  window.document.querySelector('[data-pick-field="name"]').click()
  await waitFor(() => window.document.querySelector('#carrypicklist [data-pick-id="21"]'), 'その顧客の商品だけ出ること')
  assert.strictEqual(window.document.querySelector('#carrypicklist [data-pick-id="22"]'), null)
  window.document.querySelector('#carrypicklist [data-pick-id="21"]').click()
  await waitFor(() => window.document.querySelector('#carryinrows').textContent.includes('MK-01'), '品番が自動で入ること')
  const size = window.document.querySelector('#carryinrows select[data-field="size"]')
  assert.ok(size)
  assert.deepStrictEqual([...size.options].map((o) => o.value).filter(Boolean), ['M', 'L'])
  size.value = 'L'
  size.dispatchEvent(new window.Event('change'))
  assert.strictEqual(window.document.querySelector('#carryinrows').textContent.includes('ダミー仕入先'), true)
}

async function testSalesSeesOutboundAndActor() {
  const { window } = await bootPicking(dummyUser('sales'), 'out')
  const button = window.document.getElementById('carryoutbound')
  assert.ok(button)
  assert.strictEqual(button.hidden, false)
  const text = window.document.getElementById('carryoutlist').textContent
  assert.ok(text.includes('出庫済　sales　2026-12-20T10:00:00'))
  assert.ok(text.includes('未出庫　取消　sales　2026-12-20T11:00:00'))
  assert.ok(window.document.querySelector('[data-carry-undo]'))
}

function headerLabels(window) {
  return [...window.document.querySelectorAll('#carryoutlist thead th')].map((th) => th.textContent.replace(/\s+/g, ''))
}

async function waitCarryOutIdle(window) {
  await waitFor(() => window.document.getElementById('carryprint') && !window.document.getElementById('carryprint').disabled, '一覧の操作が終わること')
}

async function clickOutboundEvenIfDisabled(window) {
  await waitCarryOutIdle(window)
  const button = window.document.getElementById('carryoutbound')
  button.disabled = false
  button.click()
  await waitFor(() => window.document.getElementById('message').textContent, 'エラーが出ること')
  return window.document.getElementById('message').textContent
}

async function testCarryOutPickColumnAndUnlinkedStatus() {
  const mixed = {
    canOutbound: true,
    printedAt: '',
    sources: [],
    manual: [
      { key: 'carry:2026-12-20:aaaaaaaaaaaa', customer: 'ダミー商事', name: 'ダミー上着', maker: '仕入先', sku: 'MK-01', size: 'M', condition: '新品', quantity: 1, note: '', stockLinked: true, canSelectOutbound: true, outbound: false },
      { key: 'carry:2026-12-20:dddddddddddd', customer: 'ダミー商事', name: '未登録上着', maker: '仕入先', sku: 'MK-99', size: 'M', condition: '新品', quantity: 1, note: '', stockLinked: false, canSelectOutbound: false, outbound: false },
      { key: 'carry:2026-12-20:bbbbbbbbbbbb', customer: 'ダミー商事', name: 'ダミー上着', maker: '仕入先', sku: 'MK-01', size: 'M', condition: '新品', quantity: 1, note: '', stockLinked: true, canSelectOutbound: false, outbound: true, outboundBy: 'sales', outboundAt: '2026-12-20T10:00:00' },
      { key: 'carry:2026-12-20:cccccccccccc', customer: 'ダミー商事', name: 'ダミー上着', maker: '仕入先', sku: 'MK-01', size: 'L', condition: '新品', quantity: 1, note: '', stockLinked: true, canSelectOutbound: true, outbound: false, undoBy: 'sales', undoAt: '2026-12-20T11:00:00' },
    ],
  }
  const { window } = await bootPicking(dummyUser('sales'), 'out', mixed)
  const labels = headerLabels(window)
  assert.strictEqual(labels[0], '在庫から減らす')
  assert.strictEqual(labels[labels.length - 1], '出庫')
  assert.strictEqual(labels[labels.length - 2], '確認')
  const rows = [...window.document.querySelectorAll('#carryoutlist tbody tr')]
  assert.strictEqual(rows[1].lastElementChild.textContent, '在庫未登録')
  assert.ok(!rows[1].querySelector('[data-carry-out]'))
  assert.ok(rows[2].textContent.includes('出庫済　sales　2026-12-20T10:00:00'))
  assert.ok(rows[3].textContent.includes('未出庫　取消　sales　2026-12-20T11:00:00'))
}

async function testOutboundButtonDisabledAndErrors() {
  const linked = await bootPicking(dummyUser('sales'), 'out')
  await waitCarryOutIdle(linked.window)
  const linkedBtn = linked.window.document.getElementById('carryoutbound')
  assert.strictEqual(linkedBtn.disabled, true)
  const check = linked.window.document.querySelector('#carryoutlist [data-carry-check]')
  check.checked = true
  check.dispatchEvent(new linked.window.Event('change'))
  await waitFor(() => linked.calls.some((c) => c.pathName === '/api/picking/carry-check'), '確認チェックが送られること')
  await waitCarryOutIdle(linked.window)
  await waitFor(() => linked.window.document.getElementById('carryoutbound').disabled === true, '確認だけでは在庫から減らすが押せないこと')
  assert.strictEqual(await clickOutboundEvenIfDisabled(linked.window), '左端の『在庫から減らす』で行を選んでください。')
  const pick = linked.window.document.querySelector('#carryoutlist [data-carry-out]')
  pick.checked = true
  pick.dispatchEvent(new linked.window.Event('change'))
  assert.strictEqual(linked.window.document.getElementById('carryoutbound').disabled, false)
  pick.checked = false
  pick.dispatchEvent(new linked.window.Event('change'))
  assert.strictEqual(linked.window.document.getElementById('carryoutbound').disabled, true)

  const unlinked = await bootPicking(dummyUser('sales'), 'out', {
    canOutbound: true,
    printedAt: '',
    sources: [],
    manual: [
      { key: 'carry:2026-12-20:dddddddddddd', customer: 'ダミー商事', name: '未登録上着', maker: '仕入先', sku: 'MK-99', size: 'M', condition: '新品', quantity: 1, note: '', stockLinked: false, canSelectOutbound: false, outbound: false },
    ],
  })
  await waitCarryOutIdle(unlinked.window)
  const unlinkedBtn = unlinked.window.document.getElementById('carryoutbound')
  assert.strictEqual(unlinkedBtn.hidden, false)
  assert.strictEqual(unlinkedBtn.disabled, true)
  assert.strictEqual(unlinked.window.document.querySelector('#carryoutlist tbody tr').lastElementChild.textContent, '在庫未登録')
  assert.strictEqual(await clickOutboundEvenIfDisabled(unlinked.window), '在庫と結びついた行がありません。')
}

async function testLocationChangeDoesNotReopenDialog() {
  const { window, errors } = await bootPicking(dummyUser('owner', { manage: 1 }), 'out')
  await waitCarryOutIdle(window)
  window.document.querySelector('#carryoutlist [data-carry-out]').checked = true
  window.document.querySelector('#carryoutlist [data-carry-out]').dispatchEvent(new window.Event('change'))
  window.document.getElementById('carryoutbound').click()
  await waitFor(() => window.document.getElementById('carryoutdialog').open, '確認画面が開くこと')
  const select = window.document.querySelector('[data-out-loc]')
  assert.ok(select)
  select.value = '2'
  select.dispatchEvent(new window.Event('change'))
  await waitFor(() => window.document.getElementById('carryoutconfirm').textContent.includes('発寒支店ダミー') || window.document.querySelector('[data-out-loc]')?.value === '2', '場所を選び直せること')
  assert.strictEqual(window.document.getElementById('carryoutdialog').open, true)
  assert.ok(!errors.some((text) => text.includes('already open')))
}

async function testUnknownBarcodeDoesNotAddRow() {
  const { window } = await bootPicking(dummyUser('floor'))
  const before = window.document.querySelectorAll('#carryinrows .carryline').length
  window.document.getElementById('carrybarcode').value = 'UNKNOWN'
  window.document.getElementById('carrybarcodescan').click()
  await waitFor(() => window.document.getElementById('carrybarcodemsg').textContent.includes('見つかりません'), '見つからない表示')
  assert.strictEqual(window.document.querySelectorAll('#carryinrows .carryline').length, before)
}

;(async () => {
  assert.ok(PICKING.includes('/picking.js?v=20270102_carry_out_pick'))
  assert.ok(!PICKING.includes('/picking.js?v=20270101_carry_actor'))
  assert.ok(PICKING.includes('/picking.css?v=20270102_carry_out_pick'))
  assert.ok(!PICKING.includes('/picking.css?v=20270101_carry_stock'))
  assert.ok(!PICKING.includes('/picking.js?v=20261126_route'))
  await testMenuSplit()
  await testPickerCascade()
  await testUnknownBarcodeDoesNotAddRow()
  await testSalesSeesOutboundAndActor()
  await testCarryOutPickColumnAndUnlinkedStatus()
  await testOutboundButtonDisabledAndErrors()
  await testLocationChangeDoesNotReopenDialog()
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
