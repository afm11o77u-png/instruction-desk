'use strict'
/**
 * 顧客IDの見られる範囲と、顧客セッションのWEB依頼表示（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')

function jsonResponse(body, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => body }
}

async function waitFor(fn, label) {
  for (let i = 0; i < 80; i++) {
    if (fn()) return
    await new Promise((resolve) => setTimeout(resolve, 30))
  }
  assert.fail(label)
}

async function bootAccounts() {
  const html = fs.readFileSync(path.join(ROOT, 'customer-accounts.html'), 'utf8').replace(/<script[\s\S]*?<\/script>/g, '')
  const posts = []
  const state = {
    customers: [{ id: 1, name: '顧客A' }, { id: 3, name: '拠点なし社' }],
    sites: [{ id: 'site1', name: '本店', customer_id: 1 }, { id: 'site2', name: '支店', customer_id: 1 }],
    accounts: [{
      id: 9, customer_id: 1, name: '担当A', email: 'a@example.test', notification_email: '',
      active: 1, version: 1, scope_all: 0, site_ids: ['site1'],
    }],
  }
  const dom = new JSDOM(html, {
    url: 'http://127.0.0.1/customer-accounts',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    beforeParse(window) {
      window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); this.open = true }
      window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); this.open = false }
      window.fetch = async (url, opt) => {
        if (!opt || !opt.body) return jsonResponse(state)
        const body = JSON.parse(opt.body)
        posts.push(body)
        return jsonResponse({ ok: true, id: 9 })
      }
    },
  })
  const script = dom.window.document.createElement('script')
  script.textContent = fs.readFileSync(path.join(ROOT, 'customer-accounts.js'), 'utf8')
  dom.window.document.body.appendChild(script)
  await waitFor(() => dom.window.document.querySelector('#rows tr'), '一覧')
  return { window: dom.window, posts }
}

async function bootRequestWeb() {
  const html = fs.readFileSync(path.join(ROOT, 'request-web.html'), 'utf8')
    .replace(/<script[\s\S]*?<\/script>/g, '')
    .replace('<html lang="ja">', '<html lang="ja" data-customer-session="1">')
  const settings = {
    customerSession: true,
    previewAccountId: 9,
    previewAccountName: '担当A',
    previewCanRequest: true,
    customers: [{ id: 1, name: '顧客A' }],
    products: [],
    handles: [],
    profiles: [{ customer_id: 1, draft: { departments: [] }, publication: { departments: [] }, status: 'published' }],
    organizations: { nodes: [{ id: 'site1', parent_id: 'co1', kind: 'site', name: '本店', customer_id: 1 }], accounts: [] },
    allowedNodeIds: ['site1'],
    requestTypes: ['新規'],
    isAdmin: false,
  }
  const calls = []
  const dom = new JSDOM(html, {
    url: 'http://127.0.0.1/request-web',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    beforeParse(window) {
      window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); this.open = true }
      window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); this.open = false }
      window.fetch = async (url, opt) => {
        calls.push({ url: String(url), body: opt && opt.body ? JSON.parse(opt.body) : null })
        if (String(url).startsWith('/api/web-request/settings')) return jsonResponse(settings)
        if (String(url).startsWith('/api/web-request/requests')) return jsonResponse({ requests: [] })
        if (String(url) === '/api/customer-logout') return jsonResponse({ ok: true })
        return jsonResponse({ error: 'denied' }, 403)
      }
    },
  })
  const script = dom.window.document.createElement('script')
  script.textContent = fs.readFileSync(path.join(ROOT, 'request-web.js'), 'utf8')
  dom.window.document.body.appendChild(script)
  await waitFor(() => dom.window.document.querySelector('#customer-logout') && !dom.window.document.querySelector('#customer-logout').hidden, 'ログアウト')
  return { window: dom.window, calls }
}

;(async () => {
  const accounts = await bootAccounts()
  assert.ok(accounts.window.document.body.textContent.includes('本店'))
  accounts.window.document.querySelector('[data-edit="9"]').click()
  const form = accounts.window.document.querySelector('#form')
  assert.strictEqual(form.elements.customer_id.value, '1')
  assert.strictEqual(form.elements.name.value, '担当A')
  assert.strictEqual(form.elements.scope_mode.value, 'pick')
  form.querySelector('[name=scope_mode][value=all]').checked = true
  form.querySelector('[name=scope_mode][value=all]').dispatchEvent(new accounts.window.Event('change'))
  form.dispatchEvent(new accounts.window.Event('submit', { cancelable: true }))
  await waitFor(() => accounts.posts.length === 1, '保存')
  assert.strictEqual(accounts.posts[0].scope_all, true)
  assert.deepStrictEqual(accounts.posts[0].site_ids, [])

  const page = await bootRequestWeb()
  assert.ok(page.window.document.querySelector('.preview').hidden)
  assert.ok(page.window.document.querySelector('[data-tab="setup"]').hidden)
  assert.ok(page.window.document.querySelector('.workspace-home-link').hidden)
  assert.ok(!page.calls.some((c) => String(c.url).includes('preview_customer') || String(c.url).includes('account_id=')))
  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
