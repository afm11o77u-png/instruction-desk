'use strict'
/**
 * 営業デスクのメニュー構成、権限ごとの表示、embed iframe（jsdom・ダミー利用者のみ）。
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
  return { window, errors }
}

function visibleNav(window, view) {
  const node = window.document.querySelector(`#desknav .nav[data-view="${view}"]`)
  return !!(node && !node.hidden)
}

;(async () => {
  const home = INDEX.slice(INDEX.indexOf('workspace-home-grid'), INDEX.indexOf('workspace-home-note'))
  assert.ok(home.includes('営業デスク'))
  assert.ok(!home.includes('data-workspace="rental"'))

  const sales = await boot(dummyUser('sales'), 'http://127.0.0.1/?module=desk')
  assert.strictEqual(sales.window.document.title, '営業デスク')
  assert.strictEqual(sales.window.document.getElementById('desknav').hidden, false)
  assert.ok(visibleNav(sales.window, 'all'))
  assert.ok(visibleNav(sales.window, 'web-requests'))
  assert.ok(visibleNav(sales.window, 'carry-out'))
  assert.ok(sales.window.document.querySelector('#desknav [data-subgroup="desk-orders"] [data-view="carry-out"]'))
  assert.ok(visibleNav(sales.window, 'rental-home'))
  assert.ok(visibleNav(sales.window, 'rental-wearers'))
  assert.ok(sales.window.document.querySelector('#desknav a[href="/desk-guide"]'))
  assert.strictEqual(sales.window.document.querySelector('#desknav .nav[data-view="barcode-issue"]'), null)

  sales.window.document.querySelector('#desknav .nav[data-view="rental-wearers"]').click()
  await waitFor(() => sales.window.document.getElementById('rentalframe')?.getAttribute('src'), '着用者一覧の iframe')
  const src = sales.window.document.getElementById('rentalframe').getAttribute('src')
  assert.ok(src.startsWith('/rental/wearers?'))
  assert.ok(src.includes('embed=1'))
  assert.strictEqual(sales.window.document.getElementById('rentaldesk').hidden, false)
  assert.strictEqual(sales.window.document.getElementById('title').textContent, '着用者一覧')
  assert.ok(sales.window.document.body.classList.contains('rental-desk'))

  const warehouse = await boot(dummyUser('warehouse'), 'http://127.0.0.1/?module=desk')
  assert.strictEqual(visibleNav(warehouse.window, 'all'), false)
  assert.strictEqual(visibleNav(warehouse.window, 'web-requests'), false)
  assert.ok(visibleNav(warehouse.window, 'rental-home'))
  assert.ok(visibleNav(warehouse.window, 'rental-fees'))
  warehouse.window.document.querySelector('#desknav .nav[data-view="rental-home"]').click()
  await waitFor(() => warehouse.window.document.getElementById('rentalframe')?.getAttribute('src'), '倉庫の概要 iframe')
  assert.ok(warehouse.window.document.getElementById('rentalframe').getAttribute('src').includes('embed=1'))

  const floor = await boot(dummyUser('floor'), 'http://127.0.0.1/?module=desk&view=rental-home')
  assert.strictEqual(visibleNav(floor.window, 'rental-home'), false)
  assert.strictEqual(floor.window.document.querySelector('#desknav [data-subgroup="desk-rental"]').hidden, true)

  const deep = await boot(dummyUser('sales'), 'http://127.0.0.1/?module=desk&view=rental-fees&customer_id=9')
  await waitFor(() => deep.window.document.getElementById('rentalframe')?.getAttribute('src'), '料金の iframe')
  const feeSrc = deep.window.document.getElementById('rentalframe').getAttribute('src')
  assert.ok(feeSrc.startsWith('/rental/rental-fees?'))
  assert.ok(feeSrc.includes('embed=1'))
  assert.ok(feeSrc.includes('customer_id=9'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
