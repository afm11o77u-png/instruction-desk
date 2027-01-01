'use strict'
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')

function settings(admin = true) {
  const customers = [{
    id: 11, name: 'ダミー商事A', kana: '', address: 'ダミー住所A', phone: '000-1111', contact: '',
    customerCode: 'C0011', postalCode: '000-0001', fax: '', email: '', memo: '', tradeTypes: [],
    counterpartyCode: '', deliverySlipFormat: '', deliverySlipNote: '', barcodeLabelLayout: null, updatedAt: 't',
  }]
  return {
    customers, products: [], handles: [],
    profiles: [{ customer_id: 11, version: 0, draft: { primary_user_id: 2, backup_user_id: null, delivery_to: '', receive_place: '', customer_note: '', request_types: ['新規'], departments: [] }, publication: null, status: 'draft' }],
    staff: [{ id: 2, name: '担当A' }, { id: 3, name: '担当B' }],
    organizationStaff: [{ id: 2, name: '担当A' }, { id: 3, name: '担当B' }],
    requestTypes: ['新規'], isAdmin: admin, userId: 1, manageCommonCustomerIds: [11],
    organizations: {
      version: 1,
      nodes: [
        { id: 'co-11', parent_id: null, kind: 'company', name: 'ダミー商事A', customer_id: 11, site_type: '', personnel_registration: true, delivery_method: '自社集配', collection_days: ['月'] },
        { id: 'si-11', parent_id: 'co-11', kind: 'site', name: 'ダミー拠点A', customer_id: 11, site_type: '店舗', delivery_method: '自社集配', collection_days: ['火', '金'] },
      ],
      customer_scopes: [], staff_scopes: [{ user_id: 2, node_id: 'si-11' }], accounts: [], request_pages: [],
    },
  }
}

async function boot(admin = true) {
  const html = fs.readFileSync(path.join(ROOT, 'request-web.html'), 'utf8').replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const state = settings(admin)
  const calls = []
  const dom = new JSDOM(html, {
    url: 'http://desk.example/customer-contracts?page=details&customer_id=11',
    runScripts: 'dangerously', pretendToBeVisual: true, virtualConsole,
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
          if (!body) return { ok: true, status: 200, json: async () => JSON.parse(JSON.stringify(state)) }
          return { ok: true, status: 200, json: async () => ({ customer: state.customers[0], nodes: state.organizations.nodes, orgVersion: 2, staffByNode: { 'si-11': body.staffUserIds || [] } }) }
        }
        if (href.startsWith('/api/web-request/requests')) return { ok: true, status: 200, json: async () => ({ requests: [] }) }
        if (href.startsWith('/api/customer-directory')) return { ok: true, status: 200, json: async () => ({ customers: [], canWrite: admin, isOwner: admin }) }
        if (href.startsWith('/api/customer-accounts')) return { ok: true, status: 200, json: async () => ({ accounts: [], customers: state.customers }) }
        return { ok: false, status: 404, json: async () => ({ error: 'unmocked ' + href }) }
      }
    },
  })
  const { window } = dom
  for (const file of ['request-web.js', 'customer-directory.js', 'request-organizations.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  for (let i = 0; i < 20; i++) {
    await new Promise((resolve) => setTimeout(resolve, 5))
    await new Promise((resolve) => window.queueMicrotask(resolve))
  }
  return { window, calls, errors }
}

;(async () => {
  const { window, calls } = await boot(true)
  window.document.querySelector('#details-list [data-details-node="si-11"]').click()
  assert.strictEqual(window.document.querySelector('#details-form-title').textContent, '拠点の詳細')
  assert.deepStrictEqual([...window.document.querySelectorAll('#details-site-days-pop input:checked')].map((x) => x.value), ['火', '金'])
  const checked = [...window.document.querySelectorAll('#details-site-staff-list input:checked')].map((x) => x.value)
  assert.deepStrictEqual(checked, ['2'])
  window.document.querySelector('#details-site-staff-list input[value="3"]').checked = true
  window.document.querySelector('#details-site-days-pop input[value="月"]').checked = true
  window.document.querySelector('#details-form').dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }))
  for (let i = 0; i < 10; i++) await new Promise((resolve) => setTimeout(resolve, 5))
  const saved = calls.find((c) => c.body && c.body.action === 'save_site_details')
  assert.ok(saved)
  assert.deepStrictEqual(saved.body.staffUserIds.sort(), [2, 3])
  assert.ok(saved.body.collectionDays.includes('火'))
  const denied = await boot(false)
  denied.window.document.querySelector('#details-list [data-details-node="si-11"]').click()
  assert.ok([...denied.window.document.querySelectorAll('#details-site-staff-list input')].every((x) => x.disabled))
  console.log('ok')
})().catch((err) => { console.error(err); process.exit(1) })
