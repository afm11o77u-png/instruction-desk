'use strict'
/**
 * 現場２でサイズ表作成の通常メニューと画面が使えること（jsdom・ダミー利用者のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const {JSDOM, VirtualConsole} = require('jsdom')

const ROOT = path.join(__dirname, '..')

function dummyUser(role) {
  return {
    id: role === 'floor2' ? 22 : role === 'floor3' ? 33 : role === 'owner' ? 1 : 11,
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
    blob: async () => new window.Blob(['xlsx']),
  }
}

async function boot(role) {
  const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8').replace(/<script[\s\S]*?<\/script>/g, '')
  const user = dummyUser(role)
  const calls = []
  const virtualConsole = new VirtualConsole()
  const errors = []
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))

  const dom = new JSDOM(html, {
    url: 'http://127.0.0.1/?module=desk',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.SHOW_TOP_MENU = false
      window.confirm = () => true
      window.fetch = async (url, opts) => {
        const pathName = String(url)
        calls.push({path: pathName, method: (opts && opts.method) || 'GET'})
        if (pathName === '/api/me') return jsonResponse(window, {user, show_top_menu: false})
        if (pathName === '/api/orders') return jsonResponse(window, [])
        if (pathName === '/api/assignees') return jsonResponse(window, [])
        if (pathName === '/api/size-sheets') return jsonResponse(window, {sheets: []})
        if (pathName === '/api/size-sheets/save') {
          return jsonResponse(window, {
            id: 9,
            title: '現場２画面保存',
            customer: '',
            products: ['商品1', '商品2', '商品3'],
            rows: [],
          })
        }
        return jsonResponse(window, {error: 'unmocked ' + pathName}, 404)
      }
    },
  })
  const {window} = dom
  window.showCatalog = async () => {}
  for (const file of ['app.js', 'size-sheets.js', 'account.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  for (let i = 0; i < 50; i++) {
    await new Promise((resolve) => setTimeout(resolve, 40))
    if (window.document.body.classList.contains('authenticated')) break
  }
  assert.ok(window.document.body.classList.contains('authenticated'), `${role} でログインできること: ${errors.join(' / ')}`)
  return {window, calls, errors}
}

async function testFloor2MenuAndDesk() {
  const {window, calls} = await boot('floor2')
  const nav = window.document.getElementById('markopsnav')
  const btn = window.document.getElementById('sizesheet-open')
  assert.strictEqual(window.document.getElementById('desksettings'), null)
  assert.ok(nav, 'マーク業務全般のメニュー')
  assert.ok(btn, 'サイズ表作成')
  assert.ok(nav.contains(btn))
  assert.strictEqual(window.document.getElementById('desknav').contains(btn), false)
  assert.strictEqual(btn.closest('[data-subgroup="customer-info"]').dataset.subgroup, 'customer-info')
  assert.strictEqual(btn.hidden, false)
  assert.strictEqual(btn.textContent, 'サイズ表作成')

  btn.click()
  await new Promise((resolve) => setTimeout(resolve, 80))

  const desk = window.document.getElementById('sizesheetdesk')
  assert.ok(desk, 'サイズ表画面')
  assert.strictEqual(desk.hidden, false)
  assert.strictEqual(window.document.getElementById('title').textContent, 'サイズ表作成')

  const save = window.document.getElementById('sssave')
  const del = window.document.getElementById('ssdel')
  const xlsx = window.document.getElementById('ssxlsx')
  assert.ok(save)
  assert.strictEqual(save.disabled, false)
  assert.strictEqual(save.hidden, false)
  assert.ok(xlsx)
  assert.strictEqual(xlsx.disabled, false)
  assert.ok(del)

  window.document.getElementById('sstitle').value = '現場２画面保存'
  save.click()
  await new Promise((resolve) => setTimeout(resolve, 80))
  assert.ok(calls.some((c) => c.path === '/api/size-sheets/save' && c.method === 'POST'))
}

async function testOtherRoles() {
  for (const role of ['owner', 'floor3']) {
    const {window} = await boot(role)
    const btn = window.document.getElementById('sizesheet-open')
    assert.strictEqual(btn.hidden, false, role)
    btn.click()
    await new Promise((resolve) => setTimeout(resolve, 80))
    const desk = window.document.getElementById('sizesheetdesk')
    assert.ok(desk, role)
    assert.strictEqual(desk.hidden, false, role)
  }
  for (const role of ['sales', 'floor', 'warehouse']) {
    const {window} = await boot(role)
    const btn = window.document.getElementById('sizesheet-open')
    assert.strictEqual(btn.hidden, true, role)
    btn.click()
    await new Promise((resolve) => setTimeout(resolve, 50))
    const desk = window.document.getElementById('sizesheetdesk')
    assert.ok(!desk || desk.hidden, role)
  }
}

;(async () => {
  const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
  assert.ok(html.includes('/size-sheets.js?v=20261225_ss_line'))
  assert.ok(html.includes('/account.js?v=20261231_mark_ops_workspace'))
  assert.ok(!html.includes('desksettings'))
  assert.ok(!html.includes('管理メニュー'))
  assert.ok(html.includes('/app.js?v=20261231_mark_ops_workspace'))
  await testFloor2MenuAndDesk()
  await testOtherRoles()
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
