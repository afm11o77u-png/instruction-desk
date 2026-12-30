'use strict'
/**
 * 利用者管理の従業員・顧客・下請け先切り替え（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const HTML = fs.readFileSync(path.join(ROOT, 'general-admin.html'), 'utf8')
const SWITCHER = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')
const INBOUND = fs.readFileSync(path.join(ROOT, 'cleaning-sort.html'), 'utf8')

function jsonResponse(window, body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }
}

async function waitFor(fn, label) {
  for (let i = 0; i < 50; i++) {
    if (fn()) return
    await new Promise((resolve) => setTimeout(resolve, 40))
  }
  assert.fail(label)
}

function dummyOwner() {
  return {
    id: 1,
    login: 'owner@example.test',
    name: '主管理者ダミー',
    role: 'owner',
    manage: 1,
    overview: 1,
    sales_manager: 0,
    mark_kintai: 0,
    must_change: 0,
    active: 1,
    factory_auth_code: '',
  }
}

async function bootAdmin(url = 'http://127.0.0.1/general-admin?page=users') {
  const html = HTML.replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const user = dummyOwner()
  const dom = new JSDOM(html, {
    url,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.confirm = () => true
      if (window.HTMLDialogElement) {
        window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); this.open = true }
        window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); this.open = false }
      }
      window.fetch = async (req) => {
        const pathName = String(req)
        if (pathName === '/api/me') return jsonResponse(window, { user, show_top_menu: false })
        if (pathName === '/api/orders') return jsonResponse(window, [])
        if (pathName === '/api/assignees') return jsonResponse(window, [])
        if (pathName === '/api/users') {
          return jsonResponse(window, [{
            id: 1, login: 'owner@example.test', name: '主管理者ダミー', role: 'owner',
            manage: 1, overview: 1, active: 1, must_change: 0, version: 1,
          }])
        }
        if (pathName === '/api/audit') return jsonResponse(window, [])
        if (pathName === '/api/customer-accounts') {
          return jsonResponse(window, {
            customers: [{ id: 1, name: '顧客A' }],
            accounts: [{ id: 9, customer_id: 1, name: '担当A', email: 'a@example.test', notification_email: '', active: 1, version: 1 }],
          })
        }
        if (pathName === '/api/subcontractors') {
          return jsonResponse(window, {
            rows: [{
              id: 3, name: '工場A', auth_code: 'FA', login: 'FACTORYA',
              permission: 'slips', permission_label: '入荷・出荷・納品書のみ', active: 1, version: 1,
            }],
          })
        }
        if (pathName === '/api/memos') return jsonResponse(window, [])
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
    let orders = []
    async function api(path, data) {
      const headers = { 'X-Desk-Request': '1' }
      if (data) headers['Content-Type'] = 'application/json'
      const r = await fetch(path, data ? { method: 'POST', headers, body: JSON.stringify(data) } : { headers })
      const result = await r.json()
      if (!r.ok) {
        const err = Error(result.error || '処理できませんでした。')
        err.status = r.status
        throw err
      }
      return result
    }
    function toast(s) {
      const box = $('#toast')
      box.textContent = s
    }
  `
  window.document.body.appendChild(inline)
  for (const file of ['memos.js', 'repair.js', 'users-admin.js', 'account.js', 'workspace-switcher.js', 'general-admin.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await waitFor(() => window.document.body.classList.contains('authenticated'), `ログインできること: ${errors.join(' / ')}`)
  await waitFor(() => window.document.getElementById('ga-content')?.querySelector('#accounts [data-user-tab]'), '利用者管理が右側に出ること')
  return window
}

function tabBody(window) {
  return window.document.getElementById('usertabbody')
}

;(async () => {
  const employees = await bootAdmin()
  const dialog = employees.document.getElementById('accounts')
  assert.ok(employees.document.getElementById('ga-content').contains(dialog), '利用者管理は総合管理の右側')
  assert.ok(!employees.document.querySelector('#ga-menu a[data-page="customerids"]'), '顧客ID管理は左メニューに出ない')
  assert.deepStrictEqual(
    [...dialog.querySelectorAll('[data-user-tab]')].map((btn) => btn.textContent),
    ['従業員', '顧客', '下請け先'],
  )
  assert.ok(dialog.querySelector('#createuser'))
  assert.ok(dialog.textContent.includes('登録済みの利用者'))
  assert.ok(dialog.querySelector('.tablewrap table.ga-accounts-employees'), '総合管理の従業員表は幅合わせ用の表')
  assert.strictEqual(dialog.querySelector('.tablewrap th').title, 'ID / 氏名')
  assert.ok(!dialog.querySelector('#customer-new'))
  assert.ok(!dialog.querySelector('#createsub'))
  assert.ok(!dialog.textContent.includes('工場ログインを追加'))
  assert.ok(!dialog.textContent.includes('所属工場'))

  dialog.querySelector('[data-user-tab="customers"]').click()
  await waitFor(() => tabBody(employees)?.querySelector('#customer-new'), '顧客の追加欄')
  assert.ok(tabBody(employees).querySelector('#customer-search'))
  assert.ok(tabBody(employees).textContent.includes('担当A'))
  assert.ok(tabBody(employees).querySelector('.tablewrap table.ga-accounts-customers'))
  const customerNameCell = [...tabBody(employees).querySelectorAll('#customer-rows td')].find((td) => td.textContent === '担当A')
  assert.strictEqual(customerNameCell && customerNameCell.title, '担当A')
  assert.ok(!tabBody(employees).querySelector('#createuser'))
  assert.ok(!tabBody(employees).querySelector('#createsub'))

  employees.document.querySelector('[data-user-tab="subcontractors"]').click()
  await waitFor(() => tabBody(employees)?.querySelector('#createsub'), '下請け先の追加欄')
  assert.ok(tabBody(employees).querySelector('.tablewrap table.ga-accounts-subcontractors'))
  assert.strictEqual(tabBody(employees).querySelector('[data-field="name"]').value, '工場A')
  assert.strictEqual(tabBody(employees).querySelector('[data-field="auth_code"]').value, 'FA')
  assert.ok(!tabBody(employees).querySelector('#createuser'))
  assert.ok(!tabBody(employees).querySelector('#customer-new'))
  assert.ok(!tabBody(employees).textContent.includes('factory-pass'))

  const customers = await bootAdmin('http://127.0.0.1/general-admin?page=users&tab=customers')
  await waitFor(() => tabBody(customers)?.querySelector('#customer-new'), 'URLから顧客タブ')
  assert.ok(!tabBody(customers).querySelector('#createuser'))

  const switcherDom = new JSDOM('<!doctype html><html><body><button type="button" data-workspace-switch>業務を切り替える</button></body></html>', {
    url: 'http://127.0.0.1/cleaning-sort',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  switcherDom.window.fetch = async () => ({
    ok: true,
    json: async () => ({
      user: { role: 'floor', manage: 0, factory_auth_code: 'FA', must_change: 0 },
      show_top_menu: true,
    }),
  })
  switcherDom.window.eval(SWITCHER)
  switcherDom.window.document.querySelector('[data-workspace-switch]').click()
  await waitFor(() => {
    const panel = switcherDom.window.document.getElementById('workspace-switcher')
    return panel && panel.querySelector('.ws-status')?.textContent === ''
  }, '下請け先の業務切り替え')
  const keys = [...switcherDom.window.document.querySelectorAll('#workspace-switcher [data-workspace-option]')].map((node) => node.dataset.workspaceOption)
  assert.deepStrictEqual(keys, ['cleaning'])

  const navDom = new JSDOM(INBOUND, {
    url: 'http://127.0.0.1/cleaning-sort',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  navDom.window.fetch = async () => ({
    ok: true,
    json: async () => ({ user: { role: 'floor', factory_auth_code: 'FA', must_change: 0 } }),
  })
  navDom.window.eval(SWITCHER)
  await waitFor(() => navDom.window.document.querySelector('.cs-nav a[href="/factory-flags"]')?.hidden, '工場向け以外の仕分けメニューを隠す')
  const visible = [...navDom.window.document.querySelectorAll('.cs-nav a')].filter((link) => !link.hidden).map((link) => link.getAttribute('href'))
  assert.deepStrictEqual(visible, ['/cleaning-sort', '/cleaning-sort/outbound', '/cleaning-sort/delivery-slips'])

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
