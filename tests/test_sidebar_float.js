'use strict'
/**
 * 左メニューの切り離し: 移動・保存・復元・戻す・画面外の収め直し。
 * ダミー利用者のみ。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const FLOAT_JS = fs.readFileSync(path.join(ROOT, 'desk-sidebar-float.js'), 'utf8')
const SERVER = fs.readFileSync(path.join(ROOT, 'server.py'), 'utf8')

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
  for (let i = 0; i < 60; i++) {
    if (fn()) return
    await new Promise((resolve) => setTimeout(resolve, 40))
  }
  assert.fail(label)
}

function memoryStorage(store) {
  return {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => { store.set(k, String(v)) },
    removeItem: (k) => { store.delete(k) },
  }
}

async function boot(user, url, store = new Map()) {
  const html = INDEX.replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const dom = new JSDOM(html, {
    url,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.SHOW_TOP_MENU = true
      window.confirm = () => true
      Object.defineProperty(window, 'localStorage', { value: memoryStorage(store) })
      Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1200 })
      Object.defineProperty(window, 'innerHeight', { configurable: true, value: 800 })
      if (window.HTMLDialogElement) {
        window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); this.open = true }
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
  for (const file of ['desk-history.js', 'app.js', 'placement.js', 'desk-nav.js', 'desk-sidebar-float.js', 'account.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await waitFor(() => window.document.body.classList.contains('authenticated'), `${user.role} でログインできること: ${errors.join(' / ')}`)
  return { window, store, errors }
}

function pointer(window, target, type, x, y) {
  const init = {
    bubbles: true,
    cancelable: true,
    clientX: x,
    clientY: y,
    pointerId: 1,
    button: 0,
    buttons: type === 'pointerup' || type === 'pointercancel' ? 0 : 1,
  }
  const event = typeof window.PointerEvent === 'function'
    ? new window.PointerEvent(type, init)
    : new window.MouseEvent(type, init)
  if (event.pointerId == null) event.pointerId = 1
  target.dispatchEvent(event)
}

function savedState(store) {
  return JSON.parse(store.get('deskSidebarFloat'))
}

async function testDockedDomUnchanged() {
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk')
  const aside = window.document.querySelector('body > aside')
  assert.ok(aside)
  assert.strictEqual(aside.classList.contains('sidebar-float-window'), false)
  assert.strictEqual(window.document.body.classList.contains('sidebar-floating'), false)
  assert.ok(window.document.getElementById('sidebar-collapse'))
  assert.ok(window.document.getElementById('sidebar-detach'))
  assert.strictEqual(window.document.getElementById('sidebar-detach').title, '切り離す')
  assert.ok(window.document.querySelector('#sidebar-collapse .sidebar-collapse-icon'))
  assert.ok(aside.querySelector('.brandhead #brandimages'))
  assert.ok(aside.querySelector('.workspace-back'))
  assert.ok(window.document.getElementById('desknav'))
  assert.ok(window.document.getElementById('markopsnav'))
  assert.ok(window.document.getElementById('stocknav'))
  assert.ok(window.document.getElementById('kintainav'))
  assert.ok(window.document.getElementById('sidebarfooter'))
  assert.strictEqual(aside.querySelector('.sidebar-float-bar'), null)
  assert.strictEqual(aside.querySelector('.sidebar-float-resize'), null)
  assert.ok(window.document.querySelector('#desknav .nav[data-view="all"]'))
  const collapse = window.document.getElementById('sidebar-collapse')
  collapse.click()
  assert.strictEqual(window.document.body.classList.contains('sidebar-collapsed'), true)
  collapse.click()
  assert.strictEqual(window.document.body.classList.contains('sidebar-collapsed'), false)
}

async function testDetachMoveSaveReloadDock() {
  const store = new Map()
  const first = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=info', store)
  first.window.document.getElementById('sidebar-detach').click()
  assert.strictEqual(first.window.document.body.classList.contains('sidebar-floating'), true)
  const aside = first.window.document.querySelector('body > aside')
  assert.ok(aside.classList.contains('sidebar-float-window'))
  const bar = aside.querySelector('.sidebar-float-bar')
  assert.ok(bar)
  assert.ok(first.window.document.getElementById('sidebar-float-dock'))
  assert.strictEqual(first.window.document.getElementById('sidebar-float-dock').textContent, '戻す')
  assert.ok(aside.querySelector('.sidebar-float-resize-se'))

  const before = savedState(store)
  assert.strictEqual(before.detached, true)
  pointer(first.window, bar, 'pointerdown', 40, 20)
  assert.strictEqual(first.window.document.body.classList.contains('sidebar-float-dragging'), true)
  pointer(first.window, first.window, 'pointermove', 140, 90)
  pointer(first.window, first.window, 'pointerup', 140, 90)
  assert.strictEqual(first.window.document.body.classList.contains('sidebar-float-dragging'), false)
  const moved = savedState(store)
  assert.strictEqual(moved.detached, true)
  assert.strictEqual(moved.left, before.left + 100)
  assert.strictEqual(moved.top, before.top + 70)
  assert.strictEqual(aside.style.left, moved.left + 'px')
  assert.strictEqual(aside.style.top, moved.top + 'px')

  const second = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=stock', store)
  assert.strictEqual(second.window.document.body.classList.contains('sidebar-floating'), true)
  const restored = second.window.document.querySelector('body > aside')
  assert.strictEqual(restored.style.left, moved.left + 'px')
  assert.strictEqual(restored.style.top, moved.top + 'px')
  assert.strictEqual(restored.style.width, moved.width + 'px')
  assert.strictEqual(restored.style.height, moved.height + 'px')

  second.window.document.getElementById('sidebar-float-dock').click()
  assert.strictEqual(second.window.document.body.classList.contains('sidebar-floating'), false)
  assert.strictEqual(restored.classList.contains('sidebar-float-window'), false)
  assert.strictEqual(restored.querySelector('.sidebar-float-bar'), null)
  assert.strictEqual(savedState(store).detached, false)
  assert.ok(second.window.document.getElementById('sidebar-collapse'))
  assert.ok(second.window.document.getElementById('desknav'))
}

async function testOffscreenClamp() {
  const store = new Map()
  store.set('deskSidebarFloat', JSON.stringify({
    detached: true,
    left: 5000,
    top: -80,
    width: 40,
    height: 40,
  }))
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=mark', store)
  assert.strictEqual(window.document.body.classList.contains('sidebar-floating'), true)
  const aside = window.document.querySelector('body > aside')
  const left = parseFloat(aside.style.left)
  const top = parseFloat(aside.style.top)
  const width = parseFloat(aside.style.width)
  const height = parseFloat(aside.style.height)
  assert.ok(width >= 200)
  assert.ok(height >= 240)
  assert.ok(left >= 0)
  assert.ok(top >= 0)
  assert.ok(left + width <= 1200)
  assert.ok(top + height <= 800)
  const saved = savedState(store)
  assert.strictEqual(saved.left, 5000)
  assert.strictEqual(saved.top, -80)
  assert.strictEqual(saved.width, 40)
  assert.strictEqual(saved.height, 40)
}

async function testDetachedNavClickSwitchesView() {
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=info')
  window.document.getElementById('sidebar-detach').click()
  assert.strictEqual(window.document.body.classList.contains('sidebar-floating'), true)
  const floor = window.document.querySelector('#markopsnav .nav[data-view="floor"]')
  assert.ok(floor)
  floor.click()
  await waitFor(() => window.document.getElementById('title').textContent === '現場の作業一覧', '切り離し中もメニューで画面が切り替わること')
  assert.ok(floor.classList.contains('active'))
  assert.strictEqual(window.document.body.classList.contains('sidebar-floating'), true)
}

async function testFocusMovesToOppositeButton() {
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk')
  const detach = window.document.getElementById('sidebar-detach')
  detach.focus()
  detach.click()
  const dock = window.document.getElementById('sidebar-float-dock')
  assert.strictEqual(window.document.activeElement, dock)
  dock.click()
  assert.strictEqual(window.document.activeElement, window.document.getElementById('sidebar-detach'))
}

async function testViewportClampDoesNotOverwriteSavedSize() {
  const store = new Map()
  store.set('deskSidebarFloat', JSON.stringify({
    detached: true,
    left: 40,
    top: 30,
    width: 420,
    height: 560,
  }))
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk', store)
  const aside = window.document.querySelector('body > aside')
  assert.strictEqual(aside.style.width, '420px')
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: 300 })
  Object.defineProperty(window, 'innerHeight', { configurable: true, value: 280 })
  window.dispatchEvent(new window.Event('resize'))
  assert.ok(parseFloat(aside.style.width) <= 300)
  assert.ok(parseFloat(aside.style.height) <= 280)
  const savedSmall = savedState(store)
  assert.strictEqual(savedSmall.width, 420)
  assert.strictEqual(savedSmall.height, 560)
  Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1200 })
  Object.defineProperty(window, 'innerHeight', { configurable: true, value: 800 })
  window.dispatchEvent(new window.Event('resize'))
  assert.strictEqual(aside.style.width, '420px')
  assert.strictEqual(aside.style.height, '560px')
}

async function testDragIgnoresSyncReset() {
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=info')
  window.document.getElementById('sidebar-detach').click()
  const aside = window.document.querySelector('body > aside')
  const bar = aside.querySelector('.sidebar-float-bar')
  const startLeft = parseFloat(aside.style.left)
  pointer(window, bar, 'pointerdown', 40, 20)
  pointer(window, window, 'pointermove', 90, 20)
  const midLeft = parseFloat(aside.style.left)
  assert.strictEqual(midLeft, startLeft + 50)
  window.deskNavSync()
  window.deskSidebarFloatSync()
  assert.strictEqual(parseFloat(aside.style.left), midLeft)
  pointer(window, window, 'pointerup', 90, 20)
}

async function testResizeHandlesStayOnWindow() {
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk')
  window.document.getElementById('sidebar-detach').click()
  const aside = window.document.querySelector('body > aside')
  const body = aside.querySelector(':scope > .sidebar-float-body')
  assert.ok(body)
  assert.ok(body.querySelector('#desknav'))
  assert.strictEqual(body.querySelector('.sidebar-float-resize'), null)
  assert.ok(aside.querySelector(':scope > .sidebar-float-resize-se'))
  assert.ok(aside.querySelector(':scope > .sidebar-float-bar'))
}

async function flushObserver() {
  await new Promise((resolve) => setTimeout(resolve, 20))
}

async function testPreviewHidesFloatingWindow() {
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk')
  window.document.body.classList.add('previewing')
  window.document.getElementById('previewbar').hidden = false
  await flushObserver()
  assert.strictEqual(window.document.body.classList.contains('sidebar-float-preview'), false)
  window.document.body.classList.remove('previewing')
  window.document.getElementById('previewbar').hidden = true

  window.document.getElementById('sidebar-detach').click()
  for (let i = 0; i < 2; i++) {
    window.document.body.classList.add('previewing')
    window.document.getElementById('previewbar').hidden = false
    await flushObserver()
    assert.strictEqual(window.document.body.classList.contains('sidebar-float-preview'), true, '通常プレビュー ' + (i + 1) + ' 回目で隠れる')
    window.document.body.classList.remove('previewing')
    window.document.getElementById('previewbar').hidden = true
    await flushObserver()
    assert.strictEqual(window.document.body.classList.contains('sidebar-float-preview'), false, '通常プレビュー ' + (i + 1) + ' 回目で戻る')
    assert.strictEqual(window.document.body.classList.contains('sidebar-floating'), true)
  }

  for (let i = 0; i < 2; i++) {
    let panel = window.document.getElementById('placementprintpreview')
    if (!panel) {
      panel = window.document.createElement('div')
      panel.id = 'placementprintpreview'
      window.document.body.append(panel)
    }
    panel.hidden = false
    window.document.body.classList.add('placementprinting')
    await flushObserver()
    assert.strictEqual(window.document.body.classList.contains('sidebar-float-preview'), true, '貼付け位置プレビュー ' + (i + 1) + ' 回目で隠れる')
    panel.hidden = true
    window.document.body.classList.remove('placementprinting')
    await flushObserver()
    assert.strictEqual(window.document.body.classList.contains('sidebar-float-preview'), false, '貼付け位置プレビュー ' + (i + 1) + ' 回目で戻る')
  }
}

async function testDockDoesNotSaveClampedSize() {
  const store = new Map()
  store.set('deskSidebarFloat', JSON.stringify({
    detached: false,
    left: 24,
    top: 18,
    width: 200,
    height: 400,
  }))
  const estimates = fs.readFileSync(path.join(ROOT, 'estimates.html'), 'utf8')
  const est = await bootStatic(estimates, store)
  est.window.document.getElementById('sidebar-detach').click()
  const menu = est.window.document.querySelector('aside.est-sidebar')
  assert.ok(parseFloat(menu.style.width) >= 250)
  est.window.document.getElementById('sidebar-float-dock').click()
  const saved = savedState(store)
  assert.strictEqual(saved.detached, false)
  assert.strictEqual(saved.width, 200)
  assert.strictEqual(saved.height, 400)
  assert.strictEqual(saved.left, 24)
  assert.strictEqual(saved.top, 18)
}

async function testCollapsedDockFocusesToggle() {
  const store = new Map()
  store.set('deskSidebarCollapsed', '1')
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk', store)
  window.document.getElementById('sidebar-collapse').click()
  window.document.getElementById('sidebar-detach').click()
  window.document.body.classList.add('sidebar-collapsed')
  window.deskNavSync()
  assert.strictEqual(window.document.body.classList.contains('sidebar-floating'), true)
  assert.strictEqual(window.document.body.classList.contains('sidebar-collapsed'), false)
  store.set('deskSidebarCollapsed', '1')
  window.document.getElementById('sidebar-float-dock').click()
  assert.strictEqual(window.document.body.classList.contains('sidebar-collapsed'), true)
  assert.strictEqual(window.document.activeElement, window.document.getElementById('sidebar-collapse'))
}

async function bootStatic(html, store = new Map()) {
  const stripped = html.replace(/<script[\s\S]*?<\/script>/g, '')
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', () => {})
  const dom = new JSDOM(stripped, {
    url: 'http://127.0.0.1/',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      Object.defineProperty(window, 'localStorage', { value: memoryStorage(store) })
      Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1200 })
      Object.defineProperty(window, 'innerHeight', { configurable: true, value: 800 })
    },
  })
  const script = dom.window.document.createElement('script')
  script.textContent = FLOAT_JS
  dom.window.document.body.appendChild(script)
  return { window: dom.window, store }
}

async function testEstimatesAndGeneralAdmin() {
  const estimates = fs.readFileSync(path.join(ROOT, 'estimates.html'), 'utf8')
  const admin = fs.readFileSync(path.join(ROOT, 'general-admin.html'), 'utf8')
  assert.ok(estimates.includes('/desk-sidebar-float.js?v=20270101_sidebar_float3'))
  assert.ok(admin.includes('/desk-sidebar-float.js?v=20270101_sidebar_float3'))

  const est = await bootStatic(estimates)
  const estMenu = est.window.document.querySelector('aside.est-sidebar')
  assert.ok(estMenu)
  assert.ok(est.window.document.getElementById('sidebar-detach'))
  assert.strictEqual(estMenu.classList.contains('sidebar-float-window'), false)
  assert.ok(estMenu.querySelector('#est-new'))
  est.window.document.getElementById('sidebar-detach').click()
  assert.strictEqual(est.window.document.body.classList.contains('sidebar-floating'), true)
  assert.ok(estMenu.classList.contains('sidebar-float-window'))
  assert.ok(parseFloat(estMenu.style.width) >= 250)
  est.window.document.getElementById('sidebar-float-dock').click()
  assert.strictEqual(estMenu.classList.contains('sidebar-float-window'), false)
  assert.ok(estMenu.querySelector('#est-list'))

  const ga = await bootStatic(admin)
  const menu = ga.window.document.getElementById('ga-menu')
  menu.innerHTML = '<a href="/general-admin?page=users" data-page="users">利用者</a>'
  ga.window.deskSidebarFloatSync()
  assert.ok(ga.window.document.getElementById('sidebar-detach'))
  assert.ok(menu.contains(ga.window.document.getElementById('sidebar-detach')))
  assert.strictEqual(menu.classList.contains('sidebar-float-window'), false)
  ga.window.document.getElementById('sidebar-detach').click()
  assert.strictEqual(ga.window.document.body.classList.contains('sidebar-floating'), true)
  assert.ok(menu.querySelector('[data-page="users"]'))
  menu.innerHTML = '<a href="/general-admin?page=memo" data-page="memo">メモ</a>'
  await new Promise((resolve) => setTimeout(resolve, 20))
  assert.ok(menu.contains(ga.window.document.getElementById('sidebar-detach')) || menu.querySelector('.sidebar-float-body [data-page="memo"]'))
  ga.window.document.getElementById('sidebar-float-dock').click()
  assert.ok(menu.querySelector('[data-page="memo"]'))
}

async function testCollapsedDoesNotHideFloatingMenu() {
  const store = new Map()
  store.set('deskSidebarCollapsed', '1')
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk', store)
  assert.strictEqual(window.document.body.classList.contains('sidebar-collapsed'), true)
  window.deskSidebarFloatSync()
  window.document.getElementById('sidebar-collapse').click()
  window.document.getElementById('sidebar-detach').click()
  assert.strictEqual(window.document.body.classList.contains('sidebar-floating'), true)
  assert.strictEqual(window.document.body.classList.contains('sidebar-collapsed'), false)
  assert.strictEqual(window.document.getElementById('desknav').hidden, false)
}

;(async () => {
  assert.ok(INDEX.includes('/desk-sidebar-float.js?v=20270101_sidebar_float3'))
  assert.ok(INDEX.includes('/desk-sidebar-float.css?v=20270101_sidebar_float3'))
  assert.ok(fs.readFileSync(path.join(ROOT, 'desk-sidebar-float.css'), 'utf8').includes('@media print'))
  assert.ok(INDEX.includes('id="sidebar-detach"'))
  assert.ok(SERVER.includes("'/desk-sidebar-float.js'"))
  assert.ok(SERVER.includes("'/desk-sidebar-float.css'"))
  assert.ok(FLOAT_JS.includes("KEY = 'deskSidebarFloat'"))
  assert.ok(FLOAT_JS.includes('pointerdown'))
  assert.ok(!fs.readFileSync(path.join(ROOT, 'cleaning-sort.html'), 'utf8').includes('sidebar-detach'))
  await testDockedDomUnchanged()
  await testDetachMoveSaveReloadDock()
  await testOffscreenClamp()
  await testDetachedNavClickSwitchesView()
  await testCollapsedDoesNotHideFloatingMenu()
  await testFocusMovesToOppositeButton()
  await testViewportClampDoesNotOverwriteSavedSize()
  await testDragIgnoresSyncReset()
  await testResizeHandlesStayOnWindow()
  await testPreviewHidesFloatingWindow()
  await testDockDoesNotSaveClampedSize()
  await testCollapsedDockFocusesToggle()
  await testEstimatesAndGeneralAdmin()
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
