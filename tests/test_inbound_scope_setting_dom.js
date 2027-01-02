'use strict'
/**
 * ④の入荷の仕分けと、入荷画面の範囲固定（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')

function dummyCustomer(id, name, extra = {}) {
  return {
    id, name, kana: '', address: '', phone: '', contact: '', customerCode: 'C00' + id, postalCode: '',
    fax: '', email: '', memo: '', tradeTypes: [], counterpartyCode: '', deliverySlipFormat: '',
    deliverySlipNote: '', barcodeLabelLayout: null, updatedAt: 't', ...extra,
  }
}

function dummyDraft() {
  return { primary_user_id: null, backup_user_id: null, delivery_to: '', receive_place: '', customer_note: '', request_types: ['新規'], departments: [] }
}

function settings() {
  const customers = [
    dummyCustomer(11, 'ダミー商事A', { address: 'ダミー住所A' }),
    dummyCustomer(55, 'ダミー拠点なしE', { address: 'ダミー住所E' }),
  ]
  return {
    customers,
    products: [],
    handles: [],
    profiles: customers.map((c) => ({ customer_id: c.id, version: 0, draft: dummyDraft(), publication: null, status: 'draft' })),
    staff: [],
    requestTypes: ['新規'],
    isAdmin: true,
    userId: 1,
    manageCommonCustomerIds: customers.map((c) => c.id),
    organizations: {
      version: 1,
      nodes: [
        { id: 'co-11', parent_id: null, kind: 'company', name: 'ダミー商事A', customer_id: 11, inbound_scope_level: 'site' },
        { id: 'si-11', parent_id: 'co-11', kind: 'site', name: 'ダミー拠点A', customer_id: 11, site_type: '店舗' },
        { id: 'co-55', parent_id: null, kind: 'company', name: 'ダミー拠点なしE', customer_id: 55 },
      ],
      customer_scopes: [],
      staff_scopes: [],
      accounts: [],
      request_pages: [],
    },
    departmentLibraries: [],
    scopeProfiles: [],
    deliveryFlags: { canEdit: true, factories: [], companies: {}, sites: {}, customers: {} },
  }
}

function jsonResponse(status, body) {
  return { ok: status >= 200 && status < 300, status, json: async () => body }
}

async function settle(window, times = 8) {
  for (let i = 0; i < times; i++) {
    await new Promise((resolve) => setTimeout(resolve, 5))
    await new Promise((resolve) => window.queueMicrotask(resolve))
  }
}

async function bootDetails() {
  const html = fs.readFileSync(path.join(ROOT, 'request-web.html'), 'utf8').replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const state = settings()
  const calls = []
  const dom = new JSDOM(html, {
    url: 'http://desk.example/customer-contracts?page=details&customer_id=11',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.HTMLDialogElement.prototype.showModal = function () { this.open = true }
      window.HTMLDialogElement.prototype.close = function () { this.open = false }
      window.HTMLElement.prototype.scrollIntoView = function () {}
      window.alert = () => {}
      window.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }
      window.confirm = () => true
      window.fetch = async (input, options = {}) => {
        const href = String(input)
        const body = options.body ? JSON.parse(options.body) : null
        calls.push({ href, body })
        if (href.startsWith('/api/web-request/settings')) {
          if (!body) return jsonResponse(200, JSON.parse(JSON.stringify(state)))
          if (body.action === 'save_site_details') {
            const node = state.organizations.nodes.find((n) => n.id === body.node_id)
            if (node && node.kind === 'company' && 'inboundScopeLevel' in body) {
              if (body.inboundScopeLevel) node.inbound_scope_level = body.inboundScopeLevel
              else delete node.inbound_scope_level
            }
            return jsonResponse(200, {
              customer: state.customers.find((c) => c.id === body.customer_id),
              nodes: state.organizations.nodes.filter((n) => n.customer_id === body.customer_id),
              orgVersion: 1,
            })
          }
        }
        if (href.startsWith('/api/web-request/requests')) return jsonResponse(200, { requests: [] })
        if (href.startsWith('/api/customer-directory')) return jsonResponse(200, { customers: [], canWrite: true, isOwner: true })
        if (href.startsWith('/api/customer-accounts')) return jsonResponse(200, { accounts: [], customers: state.customers })
        return jsonResponse(404, { error: 'unmocked ' + href })
      }
    },
  })
  const { window } = dom
  for (const file of ['request-web.js', 'customer-directory.js', 'request-organizations.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await settle(window, 20)
  assert.strictEqual(window.document.querySelector('#details').hidden, false, errors.join(' | '))
  return { window, calls, state }
}

function pick(window, id) {
  window.document.querySelector('#desk-customer-pick').click()
  const button = window.document.querySelector(`#customer-list-grid [data-list-customer="${id}"]`)
  assert.ok(button, '会社を選ぶ一覧に ' + id)
  button.click()
  if (window.document.querySelector('#customer-list').open) window.document.querySelector('#customer-list').close()
}

async function bootInbound(locked) {
  const html = fs.readFileSync(path.join(ROOT, 'cleaning-sort.html'), 'utf8')
  const inboundCustomer = {
    inbound_scope_level: '',
    inbound_customer_id: null,
    inbound_customer_name: '',
    inbound_site_id: '',
    inbound_site_name: '',
    inbound_department: '',
    inbound_category: '',
    inbound_scope_locked: '',
  }
  const settingsByCustomer = { 1: locked }
  const stripped = html.replace(/<script[\s\S]*?<\/script>/g, '')
  const dom = new JSDOM(stripped, {
    url: 'http://127.0.0.1/cleaning-sort',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    beforeParse(window) {
      window.confirm = () => true
      window.fetch = async (url, init = {}) => {
        const href = String(url)
        if (href === '/api/me') return jsonResponse(200, { user: { name: '現場担当', role: 'floor', must_change: 0 } })
        if (href === '/api/cleaning-sort/history') return jsonResponse(200, { rows: [], unconfirmed_inbound: 0, unconfirmed_outbound: 0 })
        if (href === '/api/cleaning-sort/confirmations') return jsonResponse(200, { rows: [] })
        if (href === '/api/cleaning-sort/inbound-customer' && (!init.method || init.method === 'GET')) {
          return jsonResponse(200, { ...inboundCustomer })
        }
        if (href === '/api/cleaning-sort/customers') return jsonResponse(200, { customers: [{ id: 1, name: '顧客A' }] })
        if (href.startsWith('/api/cleaning-sort/sites')) return jsonResponse(200, { sites: [{ id: 'site1', name: '札幌店' }] })
        if (href.startsWith('/api/cleaning-sort/departments')) return jsonResponse(200, { departments: [{ name: '営業' }] })
        if (href === '/api/cleaning-sort/inbound-customer') {
          const body = JSON.parse(init.body)
          if (body.action === 'select') {
            const setting = settingsByCustomer[body.customer_id] || ''
            inboundCustomer.inbound_customer_id = body.customer_id
            inboundCustomer.inbound_customer_name = '顧客A'
            inboundCustomer.inbound_site_id = ''
            inboundCustomer.inbound_site_name = ''
            inboundCustomer.inbound_department = ''
            inboundCustomer.inbound_scope_level = setting || 'customer'
            inboundCustomer.inbound_scope_locked = setting
            return jsonResponse(200, { ...inboundCustomer })
          }
          if (body.action === 'select_site') {
            inboundCustomer.inbound_site_id = body.site_id
            inboundCustomer.inbound_site_name = '札幌店'
            inboundCustomer.inbound_department = ''
            inboundCustomer.inbound_scope_level = inboundCustomer.inbound_scope_locked || 'site'
            return jsonResponse(200, { ...inboundCustomer })
          }
          if (body.action === 'select_department') {
            inboundCustomer.inbound_department = body.department
            inboundCustomer.inbound_scope_level = 'department'
            return jsonResponse(200, { ...inboundCustomer })
          }
          if (body.action === 'clear') {
            inboundCustomer.inbound_scope_level = ''
            inboundCustomer.inbound_customer_id = null
            inboundCustomer.inbound_customer_name = ''
            inboundCustomer.inbound_site_id = ''
            inboundCustomer.inbound_site_name = ''
            inboundCustomer.inbound_department = ''
            inboundCustomer.inbound_scope_locked = ''
            return jsonResponse(200, { ...inboundCustomer })
          }
          if (body.action === 'clear_site' || body.action === 'clear_department') {
            return jsonResponse(400, { error: 'この顧客の入荷の仕分けは変更できません。' })
          }
        }
        if (href.startsWith('/api/cleaning-sort/unconfirmed-inbound')) return jsonResponse(200, { rows: [] })
        return jsonResponse(200, {})
      }
    },
  })
  const { window } = dom
  const script = window.document.createElement('script')
  script.textContent = fs.readFileSync(path.join(ROOT, 'cleaning-sort.js'), 'utf8')
  window.document.body.appendChild(script)
  await settle(window, 16)
  return { window, inboundCustomer }
}

;(async () => {
  {
    const { window, calls } = await bootDetails()
    const wrap = window.document.querySelector('#details-inbound-scope-wrap')
    const slipUse = window.document.querySelector('#details-slip-use')
    assert.ok(wrap)
    assert.ok(slipUse.contains(wrap))
    assert.strictEqual(wrap.hidden, false)
    assert.strictEqual(window.document.querySelector('#details-inbound-scope').value, 'site')
    window.document.querySelector('#details-list [data-details-node="si-11"]').click()
    assert.strictEqual(window.document.querySelector('#details-inbound-scope-wrap').hidden, true)
    window.document.querySelector('#details-list [data-details-node="co-11"]').click()
    window.document.querySelector('#details-inbound-scope').value = 'department'
    window.document.querySelector('#details-inbound-scope').dispatchEvent(new window.Event('change', { bubbles: true }))
    calls.length = 0
    window.document.querySelector('#details-form').dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }))
    await settle(window)
    const saved = calls.find((c) => c.body && c.body.action === 'save_site_details')
    assert.ok(saved)
    assert.strictEqual(saved.body.inboundScopeLevel, 'department')
    pick(window, 55)
    await settle(window)
    assert.strictEqual(window.document.querySelector('#details-form-title').textContent, '会社の詳細')
    assert.strictEqual(window.document.querySelector('#details-inbound-scope-wrap').hidden, true)
  }

  {
    const { window } = await bootInbound('site')
    window.document.getElementById('cs-customer-pick').click()
    await settle(window)
    window.document.querySelector('#cs-customer-list [data-pick-customer-id="1"]').click()
    await settle(window)
    assert.strictEqual(window.document.getElementById('cs-site-pick').hidden, false)
    window.document.getElementById('cs-site-pick').click()
    await settle(window)
    window.document.querySelector('#cs-customer-list [data-pick-site-id="site1"]').click()
    await settle(window)
    assert.strictEqual(window.document.getElementById('cs-department-pick').hidden, true)
    assert.strictEqual(window.document.getElementById('cs-site-clear').hidden, true)
    assert.strictEqual(window.document.getElementById('cs-site-pick').hidden, false)
  }

  {
    const { window } = await bootInbound('department')
    window.document.getElementById('cs-customer-pick').click()
    await settle(window)
    window.document.querySelector('#cs-customer-list [data-pick-customer-id="1"]').click()
    await settle(window)
    window.document.getElementById('cs-site-pick').click()
    await settle(window)
    window.document.querySelector('#cs-customer-list [data-pick-site-id="site1"]').click()
    await settle(window)
    assert.strictEqual(window.document.getElementById('cs-department-pick').hidden, false)
    window.document.getElementById('cs-department-pick').click()
    await settle(window)
    window.document.querySelector('#cs-customer-list [data-pick-department="営業"]').click()
    await settle(window)
    assert.strictEqual(window.document.getElementById('cs-department-clear').hidden, true)
    assert.strictEqual(window.document.getElementById('cs-site-clear').hidden, true)
    assert.strictEqual(window.document.getElementById('cs-department-pick').hidden, false)
  }

  console.log('ok')
  process.exit(0)
})().catch((err) => {
  console.error(err && err.stack ? err.stack : err)
  process.exit(1)
})
