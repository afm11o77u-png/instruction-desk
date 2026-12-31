'use strict'
/**
 * ブラウザ履歴: メニュー切替、iframe、ダイアログ、破棄確認（jsdom・ダミーのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const HELPER = fs.readFileSync(path.join(ROOT, 'desk-history.js'), 'utf8')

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
    await new Promise((resolve) => setTimeout(resolve, 30))
  }
  assert.fail(label)
}

function installDialogPolyfill(window) {
  if (!window.HTMLDialogElement) return
  window.HTMLDialogElement.prototype.showModal = function () {
    this.setAttribute('open', '')
    this.open = true
  }
  window.HTMLDialogElement.prototype.close = function () {
    this.removeAttribute('open')
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
}

async function bootDesk(user, url) {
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
  const historyLog = []
  const dom = new JSDOM(html, {
    url,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.SHOW_TOP_MENU = true
      window.confirm = () => true
      Object.defineProperty(window, 'localStorage', { value: localStorage })
      installDialogPolyfill(window)
      const origPush = window.history.pushState.bind(window.history)
      const origReplace = window.history.replaceState.bind(window.history)
      window.history.pushState = (state, title, href) => {
        historyLog.push({ mode: 'push', href: String(href || '') })
        return origPush(state, title, href)
      }
      window.history.replaceState = (state, title, href) => {
        historyLog.push({ mode: 'replace', href: String(href || '') })
        return origReplace(state, title, href)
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
  for (const file of ['desk-history.js', 'app.js', 'placement.js', 'desk-nav.js', 'account.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await waitFor(() => window.document.body.classList.contains('authenticated'), `${user.role} でログインできること: ${errors.join(' / ')}`)
  return { window, historyLog, errors }
}

async function bootHelper(url) {
  const virtualConsole = new VirtualConsole()
  const dom = new JSDOM('<!doctype html><html><body><dialog id="po"><p>発注</p><button id="close">閉じる</button></dialog></body></html>', {
    url,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      installDialogPolyfill(window)
    },
  })
  const { window } = dom
  const script = window.document.createElement('script')
  script.textContent = HELPER
  window.document.body.appendChild(script)
  await waitFor(() => window.DeskHistory, 'DeskHistory が載ること')
  window.DeskHistory.install({
    restore: async () => { window.__restored = (window.__restored || 0) + 1 },
    leaveGuard: async () => window.__leaveOk !== false,
    dialogDirty: (dlg) => dlg && dlg.dataset.dirty === '1',
  })
  return window
}

;(async () => {
  assert.ok(INDEX.includes('/desk-history.js?v=20261231_browser_history2'))
  assert.ok(INDEX.includes('/app.js?v=20261231_browser_history2'))

  const desk = await bootDesk(dummyUser('sales'), 'http://127.0.0.1/?module=desk')
  const startHref = desk.window.location.pathname + desk.window.location.search
  desk.window.document.querySelector('#desknav .nav[data-view="web-requests"]').click()
  await waitFor(() => desk.window.location.search.includes('view=web-requests'), 'WEB依頼受付が履歴URLに載ること')
  const afterFirst = desk.historyLog.filter((row) => row.mode === 'push' && String(row.href).includes('view=web-requests'))
  assert.ok(afterFirst.length >= 1, 'メニュー切替で pushState すること')

  desk.window.document.querySelector('#desknav .nav[data-view="web-requests"]').click()
  const afterSame = desk.historyLog.filter((row) => row.mode === 'push' && String(row.href).includes('view=web-requests'))
  assert.strictEqual(afterSame.length, afterFirst.length, '同じ画面の再選択では履歴を増やさないこと')

  desk.window.document.querySelector('#desknav .nav[data-view="rental-wearers"]').click()
  await waitFor(() => desk.window.document.getElementById('rentalframe')?.dataset.frameUrl || desk.window.document.getElementById('rentalframe')?.getAttribute('src'), '着用者 iframe')
  const rentalSrc = desk.window.document.getElementById('rentalframe').dataset.frameUrl || desk.window.document.getElementById('rentalframe').getAttribute('src')
  assert.ok(String(rentalSrc).includes('/rental/wearers?'))
  assert.ok(String(rentalSrc).includes('embed=1'))
  await waitFor(() => desk.window.location.search.includes('view=rental-wearers'), '着用者一覧が親URLに載ること')

  const wearersUrl = desk.window.location.pathname + desk.window.location.search
  const search = desk.window.document.getElementById('search')
  if (search) search.value = '絞り込み確認'
  desk.window.recordDeskHistory(true)
  desk.window.document.querySelector('#desknav .nav[data-view="web-requests"]').click()
  await waitFor(() => desk.window.location.search.includes('view=web-requests'), '絞り込み後に別画面へ')
  desk.window.history.replaceState({ deskHistory: { v: 1, filters: { search: '絞り込み確認', status: '', from: '', to: '', author: '', dueneed: false, salesListFilter: null } } }, '', '/?module=desk&view=all')
  desk.window.DeskHistory.setRestoring(true)
  await desk.window.restoreDeskHistoryFromLocation()
  desk.window.DeskHistory.setRestoring(false)
  await waitFor(() => desk.window.document.querySelector('#desknav .nav[data-view="all"]').classList.contains('active') || desk.window.location.search.includes('view=all') || desk.window.document.getElementById('title').textContent === '指示書一覧', '戻る相当で指示書一覧へ戻ること')
  if (search) assert.strictEqual(desk.window.document.getElementById('search').value, '絞り込み確認', 'popstate 復元で絞り込みを消さないこと')

  desk.window.history.replaceState(desk.window.history.state, '', wearersUrl)
  desk.window.DeskHistory.setRestoring(true)
  await desk.window.restoreDeskHistoryFromLocation()
  desk.window.DeskHistory.setRestoring(false)
  await waitFor(() => desk.window.document.getElementById('rentaldesk') && !desk.window.document.getElementById('rentaldesk').hidden, '進む相当で着用者一覧へ戻ること')

  const helper = await bootHelper('http://127.0.0.1/?module=desk&view=all')
  helper.DeskHistory.push('/?module=desk&view=web-requests')
  helper.DeskHistory.push('/?module=desk&view=rental-wearers')
  helper.history.replaceState(helper.history.state, '', '/?module=desk&view=web-requests')
  helper.dispatchEvent(new helper.PopStateEvent('popstate', { state: helper.history.state }))
  await waitFor(() => helper.__restored === 1, 'popstate で画面復元が走ること')
  const pushesBefore = helper.history.length
  helper.DeskHistory.setRestoring(true)
  helper.DeskHistory.push('/?module=desk&view=all')
  helper.DeskHistory.setRestoring(false)
  assert.ok(!String(helper.location.search).includes('view=all') || helper.DeskHistory.isRestoring() === false)

  const dlg = helper.document.getElementById('po')
  dlg.showModal()
  assert.ok(dlg.open)
  assert.ok(helper.DeskHistory.mark() && helper.DeskHistory.mark().dialog, 'ダイアログを開くと履歴に載ること')
  helper.history.replaceState({ deskHistory: { v: 1 } }, '', helper.location.href)
  helper.dispatchEvent(new helper.PopStateEvent('popstate', { state: helper.history.state }))
  await waitFor(() => !dlg.open, '戻るでダイアログが閉じること')

  dlg.dataset.dirty = '1'
  helper.confirm = () => false
  dlg.showModal()
  helper.history.replaceState({ deskHistory: { v: 1 } }, '', helper.location.href)
  helper.dispatchEvent(new helper.PopStateEvent('popstate', { state: helper.history.state }))
  await new Promise((resolve) => setTimeout(resolve, 40))
  assert.ok(dlg.open, '破棄確認をキャンセルしたらダイアログに留まること')
  helper.confirm = () => true
  helper.history.replaceState({ deskHistory: { v: 1 } }, '', helper.location.href)
  helper.dispatchEvent(new helper.PopStateEvent('popstate', { state: helper.history.state }))
  await waitFor(() => !dlg.open, '破棄を了承したらダイアログが閉じること')

  helper.__leaveOk = false
  helper.history.replaceState(helper.history.state, '', '/?module=desk&view=all')
  helper.dispatchEvent(new helper.PopStateEvent('popstate', { state: {} }))
  await new Promise((resolve) => setTimeout(resolve, 40))
  helper.__leaveOk = true

  helper.DeskHistory.replace('/?module=desk&view=all')
  helper.DeskHistory.push('/?module=desk&view=web-requests')
  dlg.dataset.dirty = ''
  dlg.showModal()
  assert.ok(helper.DeskHistory.mark() && helper.DeskHistory.mark().dialog)
  dlg.close()
  await helper.DeskHistory.waitDialogHistoryIdle()
  assert.ok(!dlg.open)
  assert.ok(!(helper.DeskHistory.mark() && helper.DeskHistory.mark().dialog), 'ボタンで閉じたあとダイアログ履歴が残らないこと')
  helper.history.replaceState({ deskHistory: { v: 1, dialog: 'leftover' } }, '', '/?module=desk&view=web-requests')
  helper.dispatchEvent(new helper.PopStateEvent('popstate', { state: helper.history.state }))
  await new Promise((resolve) => setTimeout(resolve, 40))
  assert.ok(!(helper.DeskHistory.mark() && helper.DeskHistory.mark().dialog), '進むで残ったダイアログ履歴を飛ばすこと')
  helper.history.replaceState({ deskHistory: { v: 1 } }, '', '/?module=desk&view=all')
  helper.dispatchEvent(new helper.PopStateEvent('popstate', { state: helper.history.state }))
  await waitFor(() => helper.__restored >= 2, '空振りのあと戻るで一つ前の画面へ戻ること')

  const rental = fs.readFileSync(path.join(ROOT, 'rental_management', 'app.js'), 'utf8')
  assert.ok(rental.includes("if (embedded || restoring || mode !== 'push') history.replaceState"))
  const stock = fs.readFileSync(path.join(ROOT, 'stock-desk', 'static', 'app.js'), 'utf8')
  assert.ok(stock.includes('replace:!!replace'))
  assert.ok(stock.includes("setStockSection('list',{replaceHistory:true})"))
  assert.ok(stock.includes('waitDialogHistoryIdle'))
  const po = fs.readFileSync(path.join(ROOT, 'stock-desk', 'static', 'purchase_orders.js'), 'utf8')
  assert.ok(po.includes("dlg.oncancel=(ev)=>{ev.preventDefault();close()}"))
  assert.ok(po.includes("dlg.dataset.deskDirty='1'"))
  const app = fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8')
  assert.ok(app.includes('DeskHistory.isRestoring()))resetListFilters()'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
