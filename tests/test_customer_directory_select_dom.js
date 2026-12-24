'use strict'
/**
 * 顧客一覧の行選択（jsdom・ダミーデータのみ。実データは読まない）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')

function dummyDraft() {
  return {
    primary_user_id: null,
    backup_user_id: null,
    delivery_to: '',
    receive_place: '',
    customer_note: '',
    request_types: ['新規'],
    departments: [],
  }
}

function dummyCustomer(id, name, kana, extra = {}) {
  return {
    id,
    name,
    kana,
    address: '',
    phone: '',
    contact: '',
    customerCode: '',
    postalCode: '',
    fax: '',
    email: '',
    memo: '',
    tradeTypes: [],
    counterpartyCode: '',
    deliverySlipFormat: '',
    deliverySlipNote: '',
    barcodeLabelLayout: null,
    updatedAt: '',
    ...extra,
  }
}

function dummyDirectoryRow(id, name, kana, extra = {}) {
  return {
    id,
    name,
    kana,
    officeCode: '',
    staffNames: [],
    regions: 0,
    sites: 0,
    contractCount: 0,
    active: true,
    webEnabled: false,
    rentalEnabled: false,
    stockEnabled: false,
    ...extra,
  }
}

const ACTIVE_A = dummyCustomer(11, 'ダミー商事', 'ダミーショウジ')
const ACTIVE_B = dummyCustomer(22, 'テスト工業', 'テストコウギョウ')
const STOPPED = dummyCustomer(33, '停止ダミー', 'テイシダミー')

const SETTINGS = {
  customers: [ACTIVE_A, ACTIVE_B],
  products: [],
  handles: [],
  profiles: [
    { customer_id: 11, version: 0, draft: dummyDraft(), publication: null, status: 'draft' },
    { customer_id: 22, version: 0, draft: dummyDraft(), publication: null, status: 'draft' },
    { customer_id: 33, version: 0, draft: dummyDraft(), publication: null, status: 'draft' },
  ],
  staff: [],
  requestTypes: ['新規'],
  isAdmin: true,
  userId: 1,
  manageCommonCustomerIds: [11, 22, 33],
  organizations: {
    version: 1,
    nodes: [
      { id: 'co-11', parent_id: null, kind: 'company', name: 'ダミー商事', customer_id: 11, site_type: '' },
      { id: 'co-22', parent_id: null, kind: 'company', name: 'テスト工業', customer_id: 22, site_type: '' },
      { id: 'co-33', parent_id: null, kind: 'company', name: '停止ダミー', customer_id: 33, site_type: '' },
    ],
    customer_scopes: [],
    staff_scopes: [],
    accounts: [],
    request_pages: [],
  },
  departmentLibraries: [],
  scopeProfiles: [],
}

const DIRECTORY = {
  customers: [
    dummyDirectoryRow(11, 'ダミー商事', 'ダミーショウジ'),
    dummyDirectoryRow(22, 'テスト工業', 'テストコウギョウ'),
    dummyDirectoryRow(33, '停止ダミー', 'テイシダミー', { active: false }),
  ],
  canWrite: true,
  isOwner: true,
}

function jsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    blob: async () => Buffer.from('xlsx'),
  }
}

async function settle(window, times = 40) {
  for (let i = 0; i < times; i++) {
    await new Promise((resolve) => setTimeout(resolve, 15))
    await new Promise((resolve) => window.queueMicrotask(resolve))
  }
}

function polyfill(window) {
  if (!window.HTMLDialogElement) return
  window.HTMLDialogElement.prototype.showModal = function () { this.open = true }
  window.HTMLDialogElement.prototype.close = function () { this.open = false }
  window.HTMLElement.prototype.scrollIntoView = function () {}
  window.confirm = () => true
  window.alert = () => {}
  if (!window.ResizeObserver) {
    window.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
  }
}

async function boot(url = 'http://desk.example/customer-contracts?page=customers') {
  const html = fs.readFileSync(path.join(ROOT, 'request-web.html'), 'utf8').replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const confirms = []
  const dom = new JSDOM(html, {
    url,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      polyfill(window)
      window.confirm = (msg) => {
        confirms.push(String(msg || ''))
        return window.__confirmResult !== false
      }
      window.fetch = async (input) => {
        const href = String(input)
        if (href.startsWith('/api/web-request/settings')) return jsonResponse(SETTINGS)
        if (href.startsWith('/api/web-request/requests')) return jsonResponse({ requests: [] })
        if (href.startsWith('/api/customer-directory')) return jsonResponse(DIRECTORY)
        if (href.startsWith('/api/customer-accounts')) return jsonResponse({ accounts: [], customers: SETTINGS.customers })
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
  await settle(window, 50)
  return { window, confirms, errors }
}

function $(window, sel) {
  return window.document.querySelector(sel)
}

function rowById(window, id) {
  return window.document.querySelector(`#directory-rows [data-directory-customer="${id}"]`)
}

function selectedCustomer(window) {
  return Number($(window, '#customer').value)
}

function assertOrganization(window, id, name) {
  assert.strictEqual($(window, '#organization').hidden, false, '① 組織構成・担当者が表示される')
  assert.strictEqual($(window, '#customers').hidden, true, '顧客一覧は隠れる')
  assert.strictEqual(selectedCustomer(window), id)
  assert.strictEqual(Number($(window, '#org-root-customer').value), id)
  assert.strictEqual($(window, '#desk-customer-name').textContent, name)
  assert.strictEqual(new URL(window.location.href).searchParams.get('customer_id'), String(id))
  assert.strictEqual(new URL(window.location.href).searchParams.get('page'), 'organization')
}

;(async () => {
  {
    const { window, errors } = await boot()
    assert.ok($(window, '#directory-rows'), '顧客一覧が描画される: ' + errors.join(' | '))
    const row = rowById(window, 22)
    assert.ok(row, 'ダミー顧客の行がある: ' + ($(window, '#directory-note')?.textContent || '') + ' ' + errors.join(' | '))
    assert.strictEqual(row.getAttribute('tabindex'), '0')
    row.click()
    await settle(window)
    assertOrganization(window, 22, 'テスト工業')

    window.WebRequestDesk.tab('settings')
    await settle(window)
    assert.strictEqual($(window, '#settings').hidden, false, '②が表示される')
    assert.strictEqual(selectedCustomer(window), 22)
    assert.strictEqual($(window, '#desk-customer-name').textContent, 'テスト工業')

    window.WebRequestDesk.tab('customers')
    await settle(window, 50)
    const marked = rowById(window, 22)
    assert.ok(marked, '一覧に戻ると行がある')
    assert.ok(marked.classList.contains('directory-row-selected'), '選択中の会社の行に印が付く')
    assert.ok(!rowById(window, 11).classList.contains('directory-row-selected'))
  }

  {
    const { window } = await boot()
    const row = rowById(window, 11)
    row.focus()
    row.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    await settle(window)
    assertOrganization(window, 11, 'ダミー商事')
  }

  {
    const { window } = await boot()
    const row = rowById(window, 22)
    row.focus()
    row.dispatchEvent(new window.KeyboardEvent('keydown', { key: ' ', bubbles: true }))
    await settle(window)
    assertOrganization(window, 22, 'テスト工業')
  }

  {
    const { window, confirms } = await boot()
    rowById(window, 11).click()
    await settle(window)
    window.WebRequestDesk.tab('customers')
    await settle(window, 50)
    const dept = $(window, '#dept-name')
    dept.value = '未保存部署'
    dept.dispatchEvent(new window.Event('input', { bubbles: true }))
    assert.strictEqual(window.WebRequestDesk.dirty(), true)

    window.__confirmResult = false
    confirms.length = 0
    rowById(window, 22).click()
    await settle(window)
    assert.strictEqual(confirms.length, 1, '確認は1回だけ: ' + confirms.join(' / '))
    assert.strictEqual($(window, '#customers').hidden, false, 'キャンセル時は顧客一覧に留まる')
    assert.strictEqual(selectedCustomer(window), 11)
    assert.strictEqual($(window, '#desk-customer-name').textContent, 'ダミー商事')

    window.__confirmResult = true
    confirms.length = 0
    rowById(window, 22).click()
    await settle(window)
    assert.strictEqual(confirms.length, 1, '了承時も確認は1回: ' + confirms.join(' / '))
    assertOrganization(window, 22, 'テスト工業')
  }

  {
    const { window } = await boot()
    $(window, '#directory-status').value = 'all'
    $(window, '#directory-status').dispatchEvent(new window.Event('change', { bubbles: true }))
    await settle(window)
    const stopped = rowById(window, 33)
    assert.ok(stopped, '停止中の顧客が一覧に出る')
    stopped.click()
    await settle(window)
    assertOrganization(window, 33, '停止ダミー')
  }

  {
    const { window } = await boot('http://desk.example/customer-contracts?page=organization&customer_id=22')
    await settle(window)
    assert.strictEqual(selectedCustomer(window), 22)
    assert.strictEqual($(window, '#organization').hidden, false)
    assert.strictEqual(Number($(window, '#org-root-customer').value), 22)
  }

  console.log('ok')
})().catch((err) => {
  console.error(err && err.stack ? err.stack : err)
  process.exit(1)
})
