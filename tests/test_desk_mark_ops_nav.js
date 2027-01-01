'use strict'
/**
 * マーク業務全般の小見出し開閉、メニュー折りたたみ、古いURLの行き先。
 * ダミー利用者のみ。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')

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

async function boot(user, url) {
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
  for (const file of ['app.js', 'placement.js', 'desk-nav.js', 'account.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await waitFor(() => window.document.body.classList.contains('authenticated'), `${user.role} でログインできること: ${errors.join(' / ')}`)
  return { window, store, errors }
}

async function testDeskMenuIsSalesOnly() {
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk')
  assert.strictEqual(window.document.title, '営業デスク')
  assert.strictEqual(window.document.getElementById('brandtitle'), null)
  assert.strictEqual(window.document.getElementById('desknav').hidden, false)
  assert.strictEqual(window.document.getElementById('markopsnav').hidden, true)
  assert.ok(window.document.querySelector('#desknav .nav[data-view="all"]'))
  assert.strictEqual(window.document.querySelector('#desknav .nav[data-view="floor"]'), null)
  assert.ok(window.document.querySelector('#desknav [data-subgroup="desk-orders"]'))
  assert.ok(window.document.querySelector('#desknav [data-subgroup="desk-orders"] [data-view="carry-out"]'))
  assert.ok(window.document.querySelector('#desknav [data-subgroup="desk-rental"]'))
  assert.strictEqual(window.document.querySelector('#desknav details[data-subgroup]'), null)
  assert.strictEqual(window.document.querySelector('#desknav summary'), null)
  assert.ok(window.document.querySelector('#desknav .navsubgroup-heading'))
  assert.ok(window.document.querySelector('#desknav a[href="/desk-guide"]'))
  assert.strictEqual(window.document.getElementById('title').textContent, '指示書一覧')
}

async function testDeskGroupsStayOpen() {
  const { window, store } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk')
  store.set('deskNavSubgroup:desk-orders', 'closed')
  store.set('deskNavSubgroup:desk-rental', 'closed')
  window.deskNavSync()
  const orders = window.document.querySelector('#desknav [data-subgroup="desk-orders"]')
  const rental = window.document.querySelector('#desknav [data-subgroup="desk-rental"]')
  assert.strictEqual(orders.tagName, 'DIV')
  assert.strictEqual(rental.tagName, 'DIV')
  assert.strictEqual(orders.hidden, false)
  assert.strictEqual(rental.hidden, false)
  assert.ok(orders.querySelector('.nav[data-view="all"]'))
  assert.strictEqual(orders.querySelector('.nav[data-view="all"]').hidden, false)
  assert.ok(orders.querySelector('.nav[data-view="carry-out"]'))
  const orderLabels = [...orders.querySelectorAll('.nav')].map((n) => n.textContent.replace(/\s+/g, ' ').trim())
  assert.ok(orderLabels.indexOf('管理担当持込（一覧・出庫）') > orderLabels.findIndex((t) => t.startsWith('自分の書式')))
  const heading = orders.querySelector('.navsubgroup-heading')
  heading.click()
  assert.ok(orders.querySelector('.nav[data-view="all"]'))
  assert.strictEqual(window.document.querySelector('#markopsnav [data-subgroup="floor-work"]').tagName, 'DIV')
}

async function testMarkOpsGroupsStayOpen() {
  const { window, store } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=info')
  store.set('deskNavSubgroup:floor-work', 'closed')
  store.set('deskNavSubgroup:customer-info', 'closed')
  window.deskNavSync()
  const floor = window.document.querySelector('#markopsnav [data-subgroup="floor-work"]')
  const info = window.document.querySelector('#markopsnav [data-subgroup="customer-info"]')
  assert.strictEqual(floor.tagName, 'DIV')
  assert.strictEqual(info.tagName, 'DIV')
  assert.strictEqual(floor.querySelector('summary'), null)
  assert.strictEqual(info.querySelector('summary'), null)
  assert.ok(floor.querySelector('.nav[data-view="floor"]'))
  assert.ok(info.querySelector('.nav[data-view="placement"]'))
  assert.strictEqual(window.document.querySelector('#markopsnav [data-subgroup="barcode-issue"]'), null)
  const barcode = window.document.getElementById('nav-barcode-issue')
  assert.ok(barcode)
  assert.strictEqual(barcode.parentElement.id, 'markopsnav')
  const legacy = window.document.querySelector('#markopsnav details[data-subgroup="legacy"]')
  assert.ok(legacy)
  legacy.open = false
  legacy.dispatchEvent(new window.Event('toggle'))
  assert.strictEqual(store.get('deskNavSubgroup:legacy'), 'closed')
}

async function testSubgroupToggleAndActiveOpen() {
  const { window, store } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=info')
  const legacy = window.document.querySelector('#markopsnav details[data-subgroup="legacy"]')
  assert.ok(legacy)
  legacy.open = false
  legacy.dispatchEvent(new window.Event('toggle'))
  assert.strictEqual(store.get('deskNavSubgroup:legacy'), 'closed')
  legacy.open = true
  legacy.dispatchEvent(new window.Event('toggle'))
  assert.strictEqual(store.get('deskNavSubgroup:legacy'), 'open')

  const delivery = window.document.querySelector('#markopsnav .nav[data-view="barcode-delivery"]')
  legacy.open = false
  delivery.click()
  await new Promise((resolve) => setTimeout(resolve, 40))
  assert.strictEqual(legacy.open, true, '今開いている画面の旧システムは開く')
}

async function testSidebarCollapsePersists() {
  const first = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=info')
  const btn = first.window.document.getElementById('sidebar-collapse')
  assert.ok(btn)
  assert.strictEqual(first.window.document.body.classList.contains('sidebar-collapsed'), false)
  btn.click()
  assert.strictEqual(first.store.get('deskSidebarCollapsed'), '1')
  assert.strictEqual(first.window.document.body.classList.contains('sidebar-collapsed'), true)
  assert.strictEqual(btn.getAttribute('aria-label'), 'メニューを開く')
  assert.ok(btn.querySelector('.sidebar-collapse-icon'))

  const second = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=info')
  second.store.set('deskSidebarCollapsed', '1')
  second.window.deskNavSync()
  assert.strictEqual(second.window.document.body.classList.contains('sidebar-collapsed'), true)
}

async function testModuleInfoOpensMarkOps() {
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=info')
  assert.strictEqual(window.document.getElementById('workspace-home').hidden, true)
  assert.strictEqual(window.document.getElementById('desknav').hidden, true)
  assert.strictEqual(window.document.getElementById('markopsnav').hidden, false)
  assert.strictEqual(window.document.title, 'マーク業務全般')
  assert.ok(window.document.body.classList.contains('catalog-info'))
  const info = window.document.querySelector('#markopsnav [data-subgroup="customer-info"]')
  assert.ok(info)
  assert.strictEqual(info.tagName, 'DIV')
  assert.ok(info.querySelector('.nav[data-view="placement"]'))
  assert.strictEqual(window.document.getElementById('title').textContent, '貼付け位置')
  assert.ok(window.document.querySelector('#markopsnav .nav[data-view="placement"]').classList.contains('active'))
  assert.strictEqual(window.document.querySelector('#markopsnav a[href="/desk-guide"]'), null)
}

async function testLegacyDeskFloorUrlOpensMarkOps() {
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk&view=floor')
  assert.strictEqual(window.document.title, 'マーク業務全般')
  assert.strictEqual(window.document.getElementById('markopsnav').hidden, false)
  assert.strictEqual(window.document.getElementById('title').textContent, '現場の作業一覧')
  assert.ok(window.document.querySelector('#markopsnav .nav[data-view="floor"]').classList.contains('active'))
}

async function testDirectViewUrlOpensMarkOps() {
  const { window } = await boot(dummyUser('owner'), 'http://127.0.0.1/?view=placement')
  assert.strictEqual(window.document.title, 'マーク業務全般')
  assert.strictEqual(window.document.getElementById('title').textContent, '貼付け位置')
}

async function testHomeKeepsSwitchLabel() {
  const home = await boot(dummyUser('owner'), 'http://127.0.0.1/')
  const script = home.window.document.createElement('script')
  script.textContent = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')
  home.window.document.body.appendChild(script)
  const btn = home.window.document.querySelector('.workspace-back')
  assert.ok(btn)
  assert.strictEqual(home.window.document.documentElement.dataset.workspaceEntry, 'home')
  assert.strictEqual(btn.textContent, '業務を切り替える')
  assert.strictEqual(btn.getAttribute('title'), '業務を切り替える')
}

async function testWorkspaceSwitchLabelFollowsCatalog() {
  const desk = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk')
  const deskScript = desk.window.document.createElement('script')
  deskScript.textContent = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')
  desk.window.document.body.appendChild(deskScript)
  const deskBtn = desk.window.document.querySelector('.workspace-back')
  assert.strictEqual(deskBtn.textContent, '営業デスク')
  assert.strictEqual(deskBtn.getAttribute('title'), '業務を切り替える')
  assert.strictEqual(deskBtn.getAttribute('aria-label'), '業務を切り替える')

  const info = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=info')
  const infoScript = info.window.document.createElement('script')
  infoScript.textContent = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')
  info.window.document.body.appendChild(infoScript)
  assert.strictEqual(info.window.document.querySelector('.workspace-back').textContent, 'マーク業務全般')

  info.window.document.body.classList.remove('catalog-info')
  info.window.document.body.classList.add('catalog-stock')
  await new Promise((resolve) => setTimeout(resolve, 20))
  assert.strictEqual(info.window.document.querySelector('.workspace-back').textContent, '在庫管理')
}

async function testTopCardAndPermissions() {
  const home = INDEX.slice(INDEX.indexOf('workspace-home-grid'), INDEX.indexOf('workspace-home-note'))
  assert.ok(home.includes('data-workspace="info"'))
  assert.ok(home.includes('マーク業務全般'))
  assert.ok(home.indexOf('data-workspace="desk"') < home.indexOf('data-workspace="info"'))

  const sales = await boot(dummyUser('sales'), 'http://127.0.0.1/?module=info')
  assert.strictEqual(sales.window.document.getElementById('sizesheet-open').hidden, true)
  assert.strictEqual(sales.window.document.querySelector('[data-view="namesource"]').hidden, true)
  assert.strictEqual(sales.window.document.getElementById('nav-barcode-issue').hidden, false)
  assert.strictEqual(sales.window.document.querySelector('[data-view="floor"]').hidden, true)
  const salesHome = await boot(dummyUser('sales'), 'http://127.0.0.1/')
  const salesCard = salesHome.window.document.querySelector('[data-workspace="info"]')
  assert.ok(salesCard)
  assert.strictEqual(salesCard.hidden, false)

  const floor = await boot(dummyUser('floor'), 'http://127.0.0.1/?module=desk')
  assert.strictEqual(floor.window.document.title, 'マーク業務全般')
  assert.strictEqual(floor.window.document.getElementById('nav-barcode-issue').hidden, true)
  assert.strictEqual(floor.window.document.querySelector('[data-view="picking"]').hidden, false)
  assert.strictEqual(floor.window.document.getElementById('sizesheet-open').hidden, true)

  const floor2 = await boot(dummyUser('floor2'), 'http://127.0.0.1/?module=info')
  assert.strictEqual(floor2.window.document.getElementById('sizesheet-open').hidden, false)
  assert.strictEqual(floor2.window.document.getElementById('nav-barcode-issue').hidden, true)
}

;(async () => {
  assert.ok(INDEX.includes('/desk-nav.js?v=20270101_desk_groups'))
  assert.ok(INDEX.includes('/style.css?v=20270101_delay_shortage_rows'))
  assert.ok(!INDEX.includes('<details class="navsubgroup" data-subgroup="desk-orders"'))
  assert.ok(INDEX.includes('<div class="navsubgroup navsubgroup-static" data-subgroup="desk-orders"'))
  assert.ok(INDEX.includes('<div class="navsubgroup navsubgroup-static" data-subgroup="floor-work"'))
  assert.ok(!INDEX.includes('data-subgroup="barcode-issue"'))
  assert.ok(INDEX.includes('details class="navsubgroup legacy-nav" data-subgroup="legacy"'))
  assert.ok(INDEX.includes('/app.js?v=20270101_delay_shortage_rows'))
  assert.ok(INDEX.includes('/account.js?v=20270101_labeldesk_perm'))
  assert.ok(INDEX.includes('/placement.js?v=20270101_carry_stock'))
  assert.ok(INDEX.includes('data-workspace="info"'))
  await testDeskMenuIsSalesOnly()
  await testDeskGroupsStayOpen()
  await testMarkOpsGroupsStayOpen()
  await testSubgroupToggleAndActiveOpen()
  await testSidebarCollapsePersists()
  await testModuleInfoOpensMarkOps()
  await testLegacyDeskFloorUrlOpensMarkOps()
  await testDirectViewUrlOpensMarkOps()
  await testHomeKeepsSwitchLabel()
  await testWorkspaceSwitchLabelFollowsCatalog()
  await testTopCardAndPermissions()
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
