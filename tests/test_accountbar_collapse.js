'use strict'
/**
 * メイン左メニューのアカウント欄折りたたみ（jsdom・ダミー利用者のみ）。
 * 他ページでは折りたたまないこと、状態を localStorage に残すこと、小窓でも開閉できること。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const ADMIN = fs.readFileSync(path.join(ROOT, 'general-admin.html'), 'utf8')
const KEY = 'deskAccountbarOpen'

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

function makePipWindow(parentWindow) {
  const pipDoc = parentWindow.document.implementation.createHTMLDocument('pip')
  const listeners = {}
  const pip = {
    document: pipDoc,
    closed: false,
    innerWidth: 260,
    innerHeight: 520,
    addEventListener(type, fn) {
      (listeners[type] || (listeners[type] = [])).push(fn)
    },
    removeEventListener(type, fn) {
      listeners[type] = (listeners[type] || []).filter((item) => item !== fn)
    },
    dispatchEvent(event) {
      ;(listeners[event.type] || []).forEach((fn) => fn(event))
      return true
    },
    close() {
      if (this.closed) return
      this.closed = true
      this.dispatchEvent(new parentWindow.Event('pagehide'))
    },
    focus() {},
  }
  Object.defineProperty(pipDoc, 'defaultView', { configurable: true, value: pip })
  return pip
}

async function bootIndex(user, store = new Map(), extras = {}) {
  const html = INDEX.replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const pipCalls = []
  const dom = new JSDOM(html, {
    url: 'http://127.0.0.1/?module=desk',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.SHOW_TOP_MENU = true
      window.confirm = () => true
      Object.defineProperty(window, 'localStorage', { value: memoryStorage(store) })
      Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1200 })
      Object.defineProperty(window, 'innerHeight', { configurable: true, value: 800 })
      if (extras.pip) {
        window.documentPictureInPicture = {
          requestWindow() {
            pipCalls.push(true)
            const pip = makePipWindow(window)
            window.__pipWindow = pip
            return Promise.resolve(pip)
          },
        }
      }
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
  const files = extras.pip
    ? ['desk-history.js', 'app.js', 'placement.js', 'desk-nav.js', 'desk-sidebar-float.js', 'account.js']
    : ['app.js', 'placement.js', 'desk-nav.js', 'account.js']
  for (const file of files) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await waitFor(() => window.document.body.classList.contains('authenticated'), `${user.role} でログインできること: ${errors.join(' / ')}`)
  return { window, store, errors, pipCalls }
}

function accountToggle(doc) {
  return doc.querySelector('#accountbar .accountbar-toggle')
}

function accountPanel(doc) {
  return doc.getElementById('accountbar-panel')
}

async function testStartsClosedAndToggles() {
  const { window, store } = await bootIndex(dummyUser('owner'))
  const bar = window.document.getElementById('accountbar')
  const toggle = accountToggle(window.document)
  const panel = accountPanel(window.document)
  assert.ok(bar.classList.contains('accountbar-collapsible'))
  assert.ok(toggle)
  assert.strictEqual(toggle.getAttribute('aria-expanded'), 'false')
  assert.strictEqual(toggle.getAttribute('aria-controls'), 'accountbar-panel')
  assert.strictEqual(toggle.querySelector('.accountbar-toggle-name').textContent, 'ownerダミー')
  assert.strictEqual(toggle.querySelector('.accountbar-toggle-icon').textContent, '▸')
  assert.strictEqual(panel.hidden, true)
  assert.ok(panel.querySelector('#personalnote'))
  assert.ok(panel.querySelector('#mypassword'))
  assert.ok(panel.querySelector('#logout'))
  assert.ok(panel.querySelector('#viewas-controls'))
  assert.ok(panel.querySelector('small'))
  assert.strictEqual(store.get(KEY), undefined)

  toggle.click()
  assert.strictEqual(toggle.getAttribute('aria-expanded'), 'true')
  assert.strictEqual(toggle.querySelector('.accountbar-toggle-icon').textContent, '▾')
  assert.strictEqual(panel.hidden, false)
  assert.strictEqual(store.get(KEY), '1')

  toggle.click()
  assert.strictEqual(toggle.getAttribute('aria-expanded'), 'false')
  assert.strictEqual(panel.hidden, true)
  assert.strictEqual(store.get(KEY), '0')
}

async function testRestoresOpenState() {
  const store = new Map()
  store.set(KEY, '1')
  const { window } = await bootIndex(dummyUser('sales'), store)
  const toggle = accountToggle(window.document)
  const panel = accountPanel(window.document)
  assert.strictEqual(toggle.getAttribute('aria-expanded'), 'true')
  assert.strictEqual(toggle.querySelector('.accountbar-toggle-icon').textContent, '▾')
  assert.strictEqual(panel.hidden, false)
}

async function testOtherPageDoesNotCollapse() {
  const html = INDEX.replace(/<script[\s\S]*?<\/script>/g, '').replace('id="desknav"', 'id="desknav-removed"')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const store = new Map()
  const user = dummyUser('owner')
  const dom = new JSDOM(html, {
    url: 'http://127.0.0.1/other-desk',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.SHOW_TOP_MENU = false
      window.confirm = () => true
      Object.defineProperty(window, 'localStorage', { value: memoryStorage(store) })
      if (window.HTMLDialogElement) {
        window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); this.open = true }
        window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); this.open = false }
      }
      window.fetch = async (req) => {
        const pathName = String(req)
        if (pathName === '/api/me') return jsonResponse(window, { user, show_top_menu: false })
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
  for (const file of ['app.js', 'placement.js', 'account.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await waitFor(() => window.document.getElementById('accountbar') && window.document.getElementById('logout'), `他ページでアカウント欄が出ること: ${errors.join(' / ')}`)
  const bar = window.document.getElementById('accountbar')
  assert.strictEqual(window.document.getElementById('desknav'), null)
  assert.strictEqual(bar.classList.contains('accountbar-collapsible'), false)
  assert.strictEqual(accountToggle(window.document), null)
  assert.strictEqual(accountPanel(window.document), null)
  assert.ok(bar.querySelector('#personalnote'))
  assert.ok(bar.querySelector('#logout'))
  assert.strictEqual(store.has(KEY), false)
}

async function testGeneralAdminUnchanged() {
  const html = ADMIN.replace(/<script[\s\S]*?<\/script>/g, '')
  const user = dummyUser('owner')
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', () => {})
  const store = new Map()
  const dom = new JSDOM(html, {
    url: 'http://127.0.0.1/general-admin',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.confirm = () => true
      Object.defineProperty(window, 'localStorage', { value: memoryStorage(store) })
      window.fetch = async (req) => {
        const pathName = String(req)
        if (pathName === '/api/me') return jsonResponse(window, { user, show_top_menu: false })
        if (pathName === '/api/users') return jsonResponse(window, [])
        if (pathName === '/api/audit') return jsonResponse(window, [])
        return jsonResponse(window, { error: 'unmocked ' + pathName }, 404)
      }
    },
  })
  const { window } = dom
  const inline = window.document.createElement('script')
  inline.textContent = `
    const $ = (s) => document.querySelector(s)
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
    let dirty = false
    async function api(path, data) {
      const r = await fetch(path, data ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) } : {})
      return r.json()
    }
    function toast() {}
  `
  window.document.body.appendChild(inline)
  for (const file of ['account.js', 'general-admin.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await waitFor(() => window.document.getElementById('ga-user-name') && window.document.getElementById('ga-user-name').textContent, '総合管理が開けること')
  assert.strictEqual(window.document.getElementById('accountbar'), null)
  assert.strictEqual(accountToggle(window.document), null)
  assert.strictEqual(store.has(KEY), false)
  assert.ok(!ADMIN.includes('accountbar-toggle'))
}

async function testPipToggleStillWorks() {
  const { window, store } = await bootIndex(dummyUser('owner'), new Map(), { pip: true })
  window.document.getElementById('sidebar-detach').click()
  await waitFor(() => window.__pipWindow && window.__pipWindow.document.querySelector('#accountbar .accountbar-toggle'), '小窓にアカウント欄が出ること')
  const pipDoc = window.__pipWindow.document
  const toggle = accountToggle(pipDoc)
  const panel = accountPanel(pipDoc)
  assert.strictEqual(toggle.getAttribute('aria-expanded'), 'false')
  assert.strictEqual(panel.hidden, true)
  toggle.click()
  assert.strictEqual(toggle.getAttribute('aria-expanded'), 'true')
  assert.strictEqual(panel.hidden, false)
  assert.strictEqual(store.get(KEY), '1')
  assert.ok(panel.querySelector('#logout'))
  window.__pipWindow.close()
  await waitFor(() => window.document.querySelector('#accountbar .accountbar-toggle'), '小窓を閉じるとアカウント欄が戻ること')
  assert.strictEqual(accountToggle(window.document).getAttribute('aria-expanded'), 'true')
}

;(async () => {
  assert.ok(INDEX.includes('/account.js?v=20270101_labeldesk_perm'))
  assert.ok(INDEX.includes('/sidebar-cards.css?v=20270102_sidebar_e_white'))
  assert.ok(ADMIN.includes('/account.js?v=20270101_labeldesk_perm'))
  await testStartsClosedAndToggles()
  await testRestoresOpenState()
  await testOtherPageDoesNotCollapse()
  await testGeneralAdminUnchanged()
  await testPipToggleStillWorks()
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
