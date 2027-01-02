'use strict'
/**
 * ④拠点の詳細の会社切り替えと担当下請け先（jsdom・ダミーデータのみ）。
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

function settings(admin = true) {
  const customers = [
    dummyCustomer(11, 'ダミー商事A', { address: 'ダミー住所A', phone: '000-1111', postalCode: '000-0001' }),
    dummyCustomer(22, 'ダミー工業B', { address: 'ダミー住所B', phone: '000-2222', postalCode: '000-0002' }),
    dummyCustomer(33, 'ダミー組織なしC'),
    dummyCustomer(44, 'ダミー拠点のみD'),
  ]
  return {
    customers,
    products: [],
    handles: [],
    profiles: customers.map((c) => ({ customer_id: c.id, version: 0, draft: dummyDraft(), publication: null, status: 'draft' })),
    staff: [],
    requestTypes: ['新規'],
    isAdmin: admin,
    userId: 1,
    manageCommonCustomerIds: customers.map((c) => c.id),
    organizations: {
      version: 1,
      nodes: [
        { id: 'co-11', parent_id: null, kind: 'company', name: 'ダミー商事A', customer_id: 11, site_type: '', personnel_registration: true, delivery_method: '自社集配', collection_days: ['月'] },
        { id: 'si-11', parent_id: 'co-11', kind: 'site', name: 'ダミー拠点A', customer_id: 11, site_type: '店舗' },
        { id: 'co-22', parent_id: null, kind: 'company', name: 'ダミー工業B', customer_id: 22, site_type: '', personnel_registration: true, delivery_method: '自社集配', collection_days: ['木', '金'] },
        { id: 'si-22', parent_id: 'co-22', kind: 'site', name: 'ダミー拠点B', customer_id: 22, site_type: '店舗' },
        { id: 'si-44', parent_id: null, kind: 'site', name: 'ダミー拠点D', customer_id: 44, site_type: '店舗', address: 'ダミー住所D', delivery_method: '福山便' },
      ],
      customer_scopes: [],
      staff_scopes: [],
      accounts: [],
      request_pages: [],
    },
    departmentLibraries: [],
    scopeProfiles: [],
    deliveryFlags: {
      canEdit: admin,
      factories: [{ auth_code: 'FA', name: 'ダミー工場A' }, { auth_code: 'FB', name: 'ダミー工場B' }],
      companies: {
        11: { factory_auth_code: 'FA', copy_flag: 1 },
        22: { factory_auth_code: 'FB', copy_flag: 0 },
      },
      sites: { 11: { 'si-11': { factory_auth_code: '', copy_flag: 1 } } },
      customers: { 44: { factory_auth_code: 'FA', copy_flag: 1 } },
    },
  }
}

function jsonResponse(body, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => body }
}

async function settle(window, times = 6) {
  for (let i = 0; i < times; i++) {
    await new Promise((resolve) => setTimeout(resolve, 5))
    await new Promise((resolve) => window.queueMicrotask(resolve))
  }
}

async function boot(admin = true) {
  const html = fs.readFileSync(path.join(ROOT, 'request-web.html'), 'utf8').replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const state = settings(admin)
  const calls = []
  const confirms = []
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
      window.confirm = (msg) => { confirms.push(String(msg)); return window.__confirmResult !== false }
      window.fetch = async (input, options = {}) => {
        const href = String(input)
        const body = options.body ? JSON.parse(options.body) : null
        calls.push({ href, body })
        if (href.startsWith('/api/web-request/settings')) {
          if (!body) return jsonResponse(JSON.parse(JSON.stringify(state)))
          if (body.action === 'save_site_details') {
            const key = String(body.customer_id)
            if ('deliveryFlag' in body) {
              const node = state.organizations.nodes.find((n) => n.id === body.node_id)
              const flags = state.deliveryFlags
              if (node.kind === 'company') {
                if (body.deliveryFlag) flags.companies[key] = body.deliveryFlag
                else delete flags.companies[key]
              } else {
                flags.sites[key] = flags.sites[key] || {}
                if (body.deliveryFlag) flags.sites[key][node.id] = body.deliveryFlag
                else delete flags.sites[key][node.id]
              }
            }
            return jsonResponse({ customer: state.customers.find((c) => c.id === body.customer_id), nodes: [], orgVersion: 1 })
          }
        }
        if (href === '/api/cleaning-sort/customer-delivery-flags') {
          state.deliveryFlags.sites[11]['si-11'] = { factory_auth_code: 'FB', copy_flag: 0 }
          return jsonResponse({ ok: true, count: 1, rows: [] })
        }
        if (href.startsWith('/api/web-request/requests')) return jsonResponse({ requests: [] })
        if (href.startsWith('/api/customer-directory')) return jsonResponse({ customers: [], canWrite: admin, isOwner: admin })
        if (href.startsWith('/api/customer-accounts')) return jsonResponse({ accounts: [], customers: state.customers })
        return jsonResponse({ error: 'unmocked ' + href }, 404)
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
  return { window, calls, confirms, errors, state }
}

const $ = (window, sel) => window.document.querySelector(sel)
const values = (window, sel) => [...window.document.querySelectorAll(sel)].map((x) => x.value)
const listIds = (window) => [...window.document.querySelectorAll('#details-list [data-details-node]')].map((b) => b.dataset.detailsNode)

function pick(window, id) {
  $(window, '#desk-customer-pick').click()
  const button = $(window, `#customer-list-grid [data-list-customer="${id}"]`)
  assert.ok(button, '会社を選ぶ一覧に ' + id)
  button.click()
  if ($(window, '#customer-list').open) $(window, '#customer-list').close()
}

function change(window, sel, value) {
  const el = $(window, sel)
  el.value = value
  el.dispatchEvent(new window.Event('change', { bubbles: true }))
}

function submit(window) {
  $(window, '#details-form').dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }))
}

function assertCompany(window, which) {
  const a = which === 'A'
  const id = a ? 11 : 22
  assert.strictEqual(Number($(window, '#customer').value), id)
  assert.deepStrictEqual(listIds(window), ['co-' + id, 'si-' + id])
  assert.strictEqual($(window, '#details-form').hidden, false)
  assert.strictEqual($(window, '#details-form-title').textContent, '会社の詳細')
  assert.strictEqual($(window, '#details-address').value, 'ダミー住所' + which)
  assert.strictEqual($(window, '#details-phone').value, a ? '000-1111' : '000-2222')
  assert.strictEqual($(window, '#details-delivery-method').value, '自社集配')
  assert.deepStrictEqual(values(window, '#details-days-pop input:checked'), a ? ['月'] : ['木', '金'])
  assert.strictEqual($(window, '#details-days-btn').textContent, a ? '月' : '木・金')
  assert.strictEqual($(window, '#details-factory').value, a ? 'FA' : 'FB')
  assert.strictEqual($(window, '#details-copy-flag').value, a ? '1' : '0')
  assert.deepStrictEqual(values(window, '#details-bulk-sites-pop input'), ['si-' + id])
}

;(async () => {
  {
    const { window, calls, confirms } = await boot()
    assertCompany(window, 'A')
    const slipUse = $(window, '#details-slip-use')
    assert.ok(slipUse)
    assert.strictEqual(slipUse.querySelector('h3').textContent, '納品書で使用')
    assert.ok(slipUse.contains($(window, '#details-counterparty-code')))
    assert.ok(slipUse.contains($(window, '#details-company-delivery-car')))
    assert.ok(slipUse.contains($(window, '#details-address')))
    assert.strictEqual($(window, '#details-company-car-wrap').hidden, false)
    assert.strictEqual($(window, '#details-site-car-wrap').hidden, true)
    assert.ok(!slipUse.contains($(window, '#details-slip-format')))
    $(window, '#details-company-delivery-car').value = '8号車'
    $(window, '#details-list [data-details-node="si-11"]').click()
    assert.strictEqual($(window, '#details-form-title').textContent, '拠点の詳細')
    assert.strictEqual($(window, '#details-counterparty-wrap').hidden, true)
    assert.strictEqual($(window, '#details-company-car-wrap').hidden, true)
    assert.strictEqual($(window, '#details-site-car-wrap').hidden, false)
    assert.ok($(window, '#details-slip-use').contains($(window, '#details-site-delivery-car')))
    assert.ok($(window, '#details-slip-use').contains($(window, '#details-address')))
    calls.length = 0
    pick(window, 22)
    assertCompany(window, 'B')
    await settle(window)
    assert.deepStrictEqual(calls, [], '会社の切り替えでAPI通信しない')

    const address = $(window, '#details-address')
    address.value = '未保存の住所'
    address.dispatchEvent(new window.Event('input', { bubbles: true }))
    window.__confirmResult = false
    confirms.length = 0
    pick(window, 11)
    assert.strictEqual(confirms.length, 1)
    assert.strictEqual(Number($(window, '#customer').value), 22)
    assert.strictEqual($(window, '#desk-customer-name').textContent, 'ダミー工業B')
    assert.deepStrictEqual(listIds(window), ['co-22', 'si-22'])
    assert.strictEqual(address.value, '未保存の住所')
    assert.strictEqual($(window, '#details-factory').value, 'FB')

    window.__confirmResult = true
    confirms.length = 0
    pick(window, 11)
    assert.strictEqual(confirms.length, 1)
    assertCompany(window, 'A')
    confirms.length = 0
    pick(window, 22)
    assert.strictEqual(confirms.length, 0, '切り替え後は未保存の状態が解除される')
    assertCompany(window, 'B')

    pick(window, 33)
    assert.deepStrictEqual(listIds(window), ['company'])
    assert.ok($(window, '#details-list').textContent.includes('ダミー組織なしC'))
    assert.strictEqual($(window, '#details-form').hidden, true)
    assert.strictEqual($(window, '#details-address').value, '')
    assert.strictEqual($(window, '#details-factory').options.length, 0)
    assert.deepStrictEqual(values(window, '#details-bulk-sites-pop input'), [])

    pick(window, 44)
    assert.strictEqual($(window, '#details-form').hidden, false)
    assert.strictEqual($(window, '#details-form-title').textContent, '拠点の詳細')
    assert.strictEqual($(window, '#details-address').value, 'ダミー住所D')
    assert.strictEqual($(window, '#details-site-delivery-method').value, '福山便')
    assert.deepStrictEqual(values(window, '#details-bulk-sites-pop input'), ['si-44'])
    assert.ok($(window, '#details-factory').selectedOptions[0].textContent.includes('ダミー工場A'))
    assert.strictEqual($(window, '#details-copy-flag').value, '1')
    await settle(window)
    assert.deepStrictEqual(calls, [])
  }

  {
    const { window, calls } = await boot()
    const box = $(window, '#details-factory-import')
    assert.strictEqual(box.hidden, false)
    assert.ok(box.compareDocumentPosition($(window, '.site-details-layout')) & window.Node.DOCUMENT_POSITION_FOLLOWING)
    const labels = [...$(window, '#details-factory').options].map((o) => o.textContent)
    assert.deepStrictEqual(labels.slice(1), ['我支店', 'ダミー工場A', 'ダミー工場B'])

    change(window, '#details-factory', 'FB')
    change(window, '#details-copy-flag', '0')
    calls.length = 0
    submit(window)
    await settle(window)
    assert.deepStrictEqual(calls[0].body.deliveryFlag, { factory_auth_code: 'FB', copy_flag: 0 })
    assert.strictEqual(calls[0].body.node_id, 'co-11')
    assert.strictEqual($(window, '#details-factory').value, 'FB')

    calls.length = 0
    submit(window)
    await settle(window)
    assert.ok(!('deliveryFlag' in calls[0].body), '変更がなければ送らない')

    $(window, '#details-list [data-details-node="si-11"]').click()
    assert.strictEqual($(window, '#details-factory').value, '')
    change(window, '#details-factory', 'FA')
    calls.length = 0
    submit(window)
    await settle(window)
    assert.deepStrictEqual(calls[0].body.deliveryFlag, { factory_auth_code: 'FA', copy_flag: 1 })

    change(window, '#details-factory', '__inherit__')
    assert.strictEqual($(window, '#details-copy-flag').disabled, true)
    assert.strictEqual($(window, '#details-copy-flag').value, '0')
    calls.length = 0
    submit(window)
    await settle(window)
    assert.strictEqual(calls[0].body.deliveryFlag, null)
    assert.ok($(window, '#details-factory').selectedOptions[0].textContent.includes('ダミー工場B'))

    const csv = '顧客コード,顧客名,認証コード_顧客,納品書複写フラグ\nD001,ダミー名,fb,0\n'
    const input = $(window, '#details-factory-import-file')
    Object.defineProperty(input, 'files', { configurable: true, value: [new window.File([csv], 'dummy.csv', { type: 'text/csv' })] })
    calls.length = 0
    $(window, '#details-factory-import-run').click()
    await settle(window, 20)
    assert.strictEqual(calls[0].href, '/api/cleaning-sort/customer-delivery-flags')
    assert.deepStrictEqual(calls[0].body, { csv, filename: 'dummy.csv' })
    assert.strictEqual($(window, '#details-factory').value, 'FB')
  }

  {
    const { window, calls } = await boot(false)
    assert.strictEqual($(window, '#details-factory-import').hidden, true)
    assert.strictEqual($(window, '#details-delivery-flag').hidden, false)
    assert.strictEqual($(window, '#details-factory').disabled, true)
    assert.strictEqual($(window, '#details-copy-flag').disabled, true)
    assert.strictEqual($(window, '#details-factory').selectedOptions[0].textContent, 'ダミー工場A')
    $(window, '#details-list [data-details-node="si-11"]').click()
    assert.strictEqual($(window, '#details-factory').disabled, true)
    assert.strictEqual($(window, '#details-factory').selectedOptions[0].textContent, '我支店')
    $(window, '#details-factory').value = 'FB'
    calls.length = 0
    submit(window)
    await settle(window)
    assert.ok(calls.every((c) => !c.body || !('deliveryFlag' in c.body)))
  }

  console.log('ok')
  process.exit(0)
})().catch((err) => {
  console.error(err && err.stack ? err.stack : err)
  process.exit(1)
})
