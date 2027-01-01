'use strict'
/**
 * ブラウザ履歴: メニュー切替、iframe、ダイアログ、破棄確認（jsdom・ダミーのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole, ResourceLoader } = require('jsdom')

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
  if (typeof window.HTMLDialogElement.prototype.showModal !== 'function') {
    window.HTMLDialogElement.prototype.showModal = function () {
      this.setAttribute('open', '')
      this.open = true
    }
  }
  if (typeof window.HTMLDialogElement.prototype.close !== 'function') {
    window.HTMLDialogElement.prototype.close = function () {
      this.removeAttribute('open')
      this.open = false
      this.dispatchEvent(new window.Event('close'))
    }
  }
}

function screenKey(window) {
  const nav = window.document.querySelector('#desknav .nav.active, #stocknav .nav.active')
  const title = window.document.getElementById('title')
  return [window.location.pathname + window.location.search, nav ? nav.dataset.view || nav.dataset.stockSection || '' : '', title ? title.textContent : ''].join('|')
}

async function pressHistory(window, dir) {
  const before = screenKey(window)
  if (dir < 0) window.history.back()
  else window.history.forward()
  for (let i = 0; i < 12; i++) {
    await new Promise((resolve) => setTimeout(resolve, 40))
    const mark = window.DeskHistory && window.DeskHistory.mark && window.DeskHistory.mark()
    const open = window.document.querySelector('dialog[open]')
    if (!(mark && mark.dialog && !open)) break
  }
  const after = screenKey(window)
  const mark = window.DeskHistory && window.DeskHistory.mark && window.DeskHistory.mark()
  const open = window.document.querySelector('dialog[open]')
  assert.ok(!(mark && mark.dialog && !open), '閉じたダイアログの履歴に留まらないこと: ' + after)
  return { before, after, moved: before !== after }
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

async function testStockIframeReturn() {
  const stockHtml = fs.readFileSync(path.join(ROOT, 'stock-desk', 'static', 'index.html'), 'utf8').replace(
    '<script src="display-mode.js"></script>',
    `<script>
      (function () {
        const proto = window.HTMLDialogElement && window.HTMLDialogElement.prototype
        if (proto && typeof proto.showModal !== 'function') {
          proto.showModal = function () { this.setAttribute('open', ''); this.open = true }
          proto.close = function () { this.removeAttribute('open'); this.open = false; this.dispatchEvent(new Event('close')) }
        }
        window.addEventListener('message', (event) => {
          if (!event.origin) Object.defineProperty(event, 'origin', { value: window.location.origin })
        }, true)
        window.fetch = async (req) => {
          const pathName = String(req)
          const body = pathName.includes('/api/bootstrap')
            ? { mode: 'sample', customers: [], suppliers: [], products: [], locations: [] }
            : pathName.includes('/api/stock')
              ? { lots: [], groups: [], total: 0 }
              : pathName.includes('/api/purchase-orders')
                ? { rows: [], items: [] }
                : pathName.includes('/api/version')
                  ? { commit: 'test', startedAt: 'now' }
                  : {}
          return { ok: true, status: 200, json: async () => body, text: async () => JSON.stringify(body) }
        }
      })()
    </script>
    <script src="display-mode.js"></script>`,
  )
  class Loader extends ResourceLoader {
    fetch(url) {
      const parsed = new URL(url)
      if (parsed.pathname === '/desk-history.js') return Promise.resolve(Buffer.from(HELPER))
      if (parsed.pathname === '/inventory/' || parsed.pathname === '/inventory') return Promise.resolve(Buffer.from(stockHtml))
      if (parsed.pathname.startsWith('/inventory/') && parsed.pathname.endsWith('.js')) {
        const local = path.join(ROOT, 'stock-desk', 'static', parsed.pathname.slice('/inventory/'.length))
        if (fs.existsSync(local)) return Promise.resolve(fs.readFileSync(local))
      }
      if (parsed.pathname.endsWith('.js')) {
        const local = path.join(ROOT, parsed.pathname.slice(1))
        if (fs.existsSync(local)) return Promise.resolve(fs.readFileSync(local))
      }
      return Promise.resolve(Buffer.from(''))
    }
  }
  const parentHtml = INDEX.replace(/<script[\s\S]*?<\/script>/g, '')
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', () => {})
  const parentDom = new JSDOM(parentHtml, {
    url: 'http://127.0.0.1/?module=stock&section=list',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    resources: new Loader(),
    virtualConsole,
    beforeParse(window) {
      window.SHOW_TOP_MENU = true
      window.confirm = () => true
      installDialogPolyfill(window)
      window.addEventListener('message', (event) => {
        if (!event.origin) Object.defineProperty(event, 'origin', { value: window.location.origin })
      }, true)
      window.fetch = async (req) => {
        const pathName = String(req)
        if (pathName === '/api/me') return jsonResponse(window, { user: dummyUser('owner'), show_top_menu: true })
        if (pathName === '/api/orders') return jsonResponse(window, [])
        if (pathName === '/api/assignees') return jsonResponse(window, [])
        if (pathName.startsWith('/api/placements')) return jsonResponse(window, [])
        if (pathName.startsWith('/api/shipments')) return jsonResponse(window, [])
        if (pathName.startsWith('/api/name-labels')) return jsonResponse(window, { rows: [] })
        return jsonResponse(window, { error: 'unmocked ' + pathName }, 404)
      }
    },
  })
  const parent = parentDom.window
  for (const file of ['desk-history.js', 'app.js', 'placement.js', 'desk-nav.js', 'account.js']) {
    const script = parent.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    parent.document.body.appendChild(script)
  }
  await waitFor(() => parent.document.body.classList.contains('authenticated'), '在庫の親画面でログインできること')
  const frame = parent.document.getElementById('stockframe')
  await waitFor(() => frame && (frame.getAttribute('src') || frame.dataset.frameUrl), '在庫 iframe が開くこと')
  await waitFor(() => frame.contentWindow && frame.contentWindow.PurchaseOrders && frame.contentWindow.saveStockListReturnState && frame.contentWindow.document.getElementById('dialog'), '在庫 iframe の読み込み')
  const child = frame.contentWindow
  const ordersNav = parent.document.querySelector('#stocknav .nav[data-stock-section="orders"]')
  assert.ok(ordersNav, '親の発注メニューがあること')
  ordersNav.click()
  await waitFor(() => parent.location.search.includes('section=orders') && child.document.getElementById('stocktitle') && child.document.getElementById('stocktitle').textContent.includes('発注'), '発注画面へ移ること')
  child.saveStockListReturnState()
  const dlg = child.document.getElementById('dialog')
  dlg.dataset.poAbandonBound = ''
  dlg.innerHTML = '<button type="button" id="poClose">閉じる</button>'
  dlg.showModal()
  await waitFor(() => parent.DeskHistory.mark() && parent.DeskHistory.mark().dialog, 'iframe の発注ダイアログが親履歴に載ること')
  dlg.close()
  child.returnToStockListIfOrderAbandoned()
  await new Promise((resolve) => setTimeout(resolve, 0))
  await waitFor(() => parent.location.search.includes('section=list') && child.document.getElementById('stocktitle') && child.document.getElementById('stocktitle').textContent.includes('在庫一覧'), '読み込み遅延0msでも親URLと画面が在庫一覧であること')
  await new Promise((resolve) => setTimeout(resolve, 180))
  assert.ok(parent.location.search.includes('section=list'), '待ちのあと親URLが在庫一覧のままであること')
  assert.ok(!parent.location.search.includes('section=orders'), '親URLが発注へ戻らないこと')
  assert.ok(child.document.getElementById('stocktitle').textContent.includes('在庫一覧'), 'iframe の画面も在庫一覧であること')
  assert.ok(!(parent.DeskHistory.mark() && parent.DeskHistory.mark().dialog), '親履歴がダイアログのまま残らないこと')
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
  assert.ok(INDEX.includes('/desk-history.js?v=20261231_browser_history3'))
  assert.ok(INDEX.includes('/app.js?v=20270101_delay_shortage_rows'))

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

  const listDesk = await bootDesk(dummyUser('sales'), 'http://127.0.0.1/?module=desk&view=all')
  listDesk.window.document.querySelector('#desknav .nav[data-view="all"]').click()
  await waitFor(() => listDesk.window.location.search.includes('view=all') || listDesk.window.document.getElementById('title').textContent === '指示書一覧', '指示書一覧')
  const search = listDesk.window.document.getElementById('search')
  const status = listDesk.window.document.getElementById('status')
  search.value = '絞り込み確認'
  search.dispatchEvent(new listDesk.window.Event('input', { bubbles: true }))
  if (status && status.options.length) {
    status.value = status.options[0].value
    status.dispatchEvent(new listDesk.window.Event('input', { bubbles: true }))
  }
  listDesk.window.document.querySelector('#desknav .nav[data-view="web-requests"]').click()
  await waitFor(() => listDesk.window.location.search.includes('view=web-requests'), '検索後にWEB依頼受付へ')
  listDesk.window.history.back()
  await waitFor(() => listDesk.window.document.getElementById('search').value === '絞り込み確認', '戻ると検索語が戻ること')
  if (status && status.options.length) assert.strictEqual(listDesk.window.document.getElementById('status').value, status.options[0].value)

  const navDesk = await bootDesk(dummyUser('sales'), 'http://127.0.0.1/?module=desk&view=all')
  navDesk.window.document.querySelector('#desknav .nav[data-view="web-requests"]').click()
  await waitFor(() => navDesk.window.location.search.includes('view=web-requests'), 'WEB依頼受付へ')
  navDesk.window.document.querySelector('#desknav .nav[data-view="all"]').click()
  await waitFor(() => navDesk.window.location.search.includes('view=all'), '指示書一覧へ')
  const deskDlg = navDesk.window.document.querySelector('dialog')
  assert.ok(deskDlg, '指示書デスクにダイアログがあること')
  deskDlg.showModal()
  assert.ok(deskDlg.open)
  navDesk.window.history.back()
  await waitFor(() => !deskDlg.open, '戻るでダイアログが閉じること')
  assert.ok(navDesk.window.location.search.includes('view=all'))

  deskDlg.showModal()
  const preview = navDesk.window.document.createElement('dialog')
  preview.id = 'history-preview'
  navDesk.window.document.body.appendChild(preview)
  preview.showModal()
  assert.ok(deskDlg.open && preview.open)
  navDesk.window.history.back()
  await waitFor(() => !preview.open && deskDlg.open, '戻る1回で一番上のダイアログだけ閉じること')
  assert.ok(navDesk.window.location.search.includes('view=all'), '入れ子の1回目で画面URLが変わらないこと')
  navDesk.window.history.back()
  await waitFor(() => !deskDlg.open, '次の戻るで下のダイアログが閉じること')
  assert.ok(navDesk.window.location.search.includes('view=all'))

  deskDlg.showModal()
  deskDlg.close()
  await navDesk.window.DeskHistory.waitDialogHistoryIdle()
  await waitFor(() => !deskDlg.open && navDesk.window.location.search.includes('view=all'), 'ボタンで閉じたあと指示書一覧にいること')
  const afterClose = screenKey(navDesk.window)
  const fwd1 = await pressHistory(navDesk.window, 1)
  const fwd2 = await pressHistory(navDesk.window, 1)
  assert.ok(!fwd1.moved || fwd1.after !== afterClose, '進む1回目は画面が動くか端で止まること')
  assert.ok(!fwd2.moved, '進む2回目は端なら何も起きないこと')
  assert.strictEqual(screenKey(navDesk.window), afterClose, '進むを2回しても指示書一覧に留まること')
  const back1 = await pressHistory(navDesk.window, -1)
  assert.ok(back1.moved, '進むのあと戻ると一つ前の画面へ動くこと')
  assert.ok(navDesk.window.location.search.includes('view=web-requests'), '空振りせずWEB依頼受付へ戻ること')
  const back2 = await pressHistory(navDesk.window, -1)
  assert.ok(back2.moved, 'さらに戻るとその前の画面へ動くこと')

  const leaveDesk = await bootDesk(dummyUser('sales'), 'http://127.0.0.1/?module=desk&view=all')
  leaveDesk.window.document.querySelector('#desknav .nav[data-view="web-requests"]').click()
  await waitFor(() => leaveDesk.window.location.search.includes('view=web-requests'), '閉じたダイアログ前のWEB依頼受付')
  const leaveDlg = leaveDesk.window.document.querySelector('dialog')
  leaveDlg.showModal()
  leaveDlg.close()
  await leaveDesk.window.DeskHistory.waitDialogHistoryIdle()
  leaveDesk.window.document.querySelector('#desknav .nav[data-view="rental-wearers"]').click()
  await waitFor(() => leaveDesk.window.location.search.includes('view=rental-wearers'), '閉じたダイアログの後に着用者一覧へ')
  const wearers = screenKey(leaveDesk.window)
  const leaveBack1 = await pressHistory(leaveDesk.window, -1)
  assert.ok(leaveBack1.moved, '別画面へ移ったあと戻る1回目で画面が動くこと')
  assert.ok(leaveDesk.window.location.search.includes('view=web-requests'), '戻る1回目でWEB依頼受付へ')
  const leaveBack2 = await pressHistory(leaveDesk.window, -1)
  assert.ok(leaveBack2.moved, '戻る2回目で画面が動くこと')
  assert.ok(leaveDesk.window.location.search.includes('view=all'), '戻る2回目で指示書一覧へ')
  const leaveFwd1 = await pressHistory(leaveDesk.window, 1)
  assert.ok(leaveFwd1.moved, '進む1回目で画面が動くこと')
  assert.ok(leaveDesk.window.location.search.includes('view=web-requests'), '進む1回目でWEB依頼受付へ')
  const leaveFwd2 = await pressHistory(leaveDesk.window, 1)
  assert.ok(leaveFwd2.moved, '進む2回目で画面が動くこと')
  assert.strictEqual(screenKey(leaveDesk.window), wearers, '進む2回目で着用者一覧へ戻ること')

  await testStockIframeReturn()

  const rental = fs.readFileSync(path.join(ROOT, 'rental_management', 'app.js'), 'utf8')
  assert.ok(rental.includes("if (embedded || restoring || mode !== 'push') history.replaceState"))
  const stock = fs.readFileSync(path.join(ROOT, 'stock-desk', 'static', 'app.js'), 'utf8')
  assert.ok(stock.includes('replace:!!replace'))
  assert.ok(stock.includes("setStockSection('list',{replaceHistory:true})"))
  assert.ok(stock.includes('waitDialogHistoryIdle'))
  assert.ok(stock.includes('window.parent.DeskHistory'))
  const po = fs.readFileSync(path.join(ROOT, 'stock-desk', 'static', 'purchase_orders.js'), 'utf8')
  assert.ok(po.includes("dlg.oncancel=(ev)=>{ev.preventDefault();close()}"))
  assert.ok(po.includes("dlg.dataset.deskDirty='1'"))
  const app = fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8')
  assert.ok(app.includes('rememberDeskListFilters();resetListFilters()'))
  assert.ok(app.includes('function rememberDeskListFilters()'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
