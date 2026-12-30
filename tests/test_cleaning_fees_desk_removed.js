'use strict'
/**
 * 指示書デスクから営業用クリーニング料金表を外したこと（jsdom・ダミー利用者のみ）。
 * 顧客・契約管理②とWEB依頼側の料金表フックはソースで残っていることも確認する。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const REQUEST_WEB = fs.readFileSync(path.join(ROOT, 'request-web.js'), 'utf8')
const APP = fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8')
const ACCOUNT = fs.readFileSync(path.join(ROOT, 'account.js'), 'utf8')

function dummyUser(role) {
  return {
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
  }
}

function jsonResponse(window, body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }
}

async function boot(role, search) {
  const html = INDEX.replace(/<script[\s\S]*?<\/script>/g, '')
  const user = dummyUser(role)
  const virtualConsole = new VirtualConsole()
  const errors = []
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))

  const dom = new JSDOM(html, {
    url: 'http://127.0.0.1/' + search,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.SHOW_TOP_MENU = false
      window.confirm = () => true
      window.fetch = async (url) => {
        const pathName = String(url)
        if (pathName === '/api/me') return jsonResponse(window, { user, show_top_menu: false })
        if (pathName === '/api/orders') return jsonResponse(window, [])
        if (pathName === '/api/assignees') return jsonResponse(window, [])
        return jsonResponse(window, { error: 'unmocked ' + pathName }, 404)
      }
    },
  })
  const { window } = dom
  window.showCatalog = async () => {}
  for (const file of ['app.js', 'account.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  for (let i = 0; i < 50; i++) {
    await new Promise((resolve) => setTimeout(resolve, 40))
    if (window.document.body.classList.contains('authenticated')) break
  }
  assert.ok(window.document.body.classList.contains('authenticated'), `${role} でログインできること: ${errors.join(' / ')}`)
  return { window, errors }
}

function assertDeskHasNoFeePage(window) {
  assert.strictEqual(window.document.getElementById('nav-cleaning-fees'), null)
  assert.strictEqual(window.document.getElementById('cleaningfeesdesk'), null)
  assert.ok(!INDEX.includes('cleaning-fees-desk.js'))
  assert.ok(!INDEX.includes('id="nav-cleaning-fees"'))
  assert.ok(!INDEX.includes('id="cleaningfeesdesk"'))
  const nav = window.document.getElementById('desknav')
  assert.ok(nav)
  assert.ok(!nav.textContent.includes('料金表'))
  assert.ok(window.document.getElementById('nav-web-requests'), 'WEB依頼受付メニューは残る')
  assert.ok(window.document.getElementById('webrequestsdesk'), 'WEB依頼受付画面は残る')
}

async function testSalesDeskAndUrlFallback() {
  const { window } = await boot('sales', '?module=desk')
  assertDeskHasNoFeePage(window)
  assert.strictEqual(window.document.getElementById('title').textContent, '指示書一覧')
  assert.strictEqual(window.document.querySelector('.workspace').hidden, false)

  window.close()

  const opened = await boot('sales', '?module=desk&view=cleaning-fees')
  assertDeskHasNoFeePage(opened.window)
  assert.strictEqual(opened.window.document.getElementById('title').textContent, '指示書一覧')
  assert.strictEqual(opened.window.document.querySelector('.workspace').hidden, false)
  assert.ok(!String(opened.window.location.search).includes('cleaning-fees'))
  opened.window.close()
}

async function testRememberedViewFallsBack() {
  const { window } = await boot('owner', '?module=desk')
  window.switchDeskView('cleaning-fees')
  assert.strictEqual(window.document.getElementById('title').textContent, '指示書一覧')
  assert.strictEqual(window.document.querySelector('.workspace').hidden, false)
  window.close()
}

function testKeptFeeSurfaces() {
  assert.ok(REQUEST_WEB.includes("action:'cleaning_fees_customer'") || REQUEST_WEB.includes('action:\'cleaning_fees_customer\''))
  assert.ok(REQUEST_WEB.includes('customer-cleaning-fees-dialog'))
  assert.ok(REQUEST_WEB.includes('company-cleaning-fees'))
  assert.ok(REQUEST_WEB.includes('data-tab="fees"'))
  assert.ok(REQUEST_WEB.includes('contracts-nav-fees'))
  assert.ok(REQUEST_WEB.includes('id="goto-fees"'))
  assert.ok(APP.includes("next==='cleaning-fees')next='all'"))
  assert.ok(ACCOUNT.includes("requested==='cleaning-fees'"))
  assert.ok(!fs.existsSync(path.join(ROOT, 'cleaning-fees-desk.js')))
}

;(async () => {
  testKeptFeeSurfaces()
  await testSalesDeskAndUrlFallback()
  await testRememberedViewFallsBack()
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
