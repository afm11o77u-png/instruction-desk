'use strict'
/**
 * 旧データ取り込みの部署の取り込み元（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
  .replace(/<script[\s\S]*?<\/script>/g, '')

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function settle() {
  for (let i = 0; i < 30; i++) {
    await sleep(10)
    await new Promise((resolve) => setImmediate(resolve))
  }
}

function planFor(body, department) {
  const source = body.department_source === 'customer_name' ? 'customer_name' : 'column'
  return {
    counts: {
      rows: 1, import_new: 1, import_update: 0, deleted: 0, errors: 0,
      skip_existing_kid: 0, skip_unmapped_customer: 0, employee_code_empty: 0,
    },
    old_customers: [{
      old_code: 'OLD1',
      count: 1,
      master_name: '札幌店 営業部',
      customer_id: 1,
      site_id: 'site-sap',
      source: 'auto_name',
      similar: [],
      resolved_department: source === 'customer_name' ? department : '',
    }, {
      old_code: 'FZC',
      count: 1,
      master_name: '1234店',
      customer_id: 1,
      site_id: 'site-sap',
      source: 'auto_code_fuzzy',
      similar: [],
      resolved_department: '',
    }, {
      old_code: 'FZN',
      count: 1,
      master_name: 'テスト札幌',
      customer_id: 1,
      site_id: 'site-sap',
      source: 'auto_name_fuzzy',
      similar: [],
      resolved_department: '',
    }],
    site_map: {
      OLD1: { customer_id: 1, site_id: 'site-sap' },
      FZC: { customer_id: 1, site_id: 'site-sap' },
      FZN: { customer_id: 1, site_id: 'site-sap' },
    },
    customers: [{ id: 1, name: '会社A', customerCode: 'COMP-A' }],
    sites: [{ id: 'site-sap', name: '札幌店', customer_id: 1, office_code: 'S001' }],
    department_source: source,
    existing_kid_policy: body.existing_kid_policy || 'skip',
    file_hash: 'hash-contract',
    customer_file_hash: 'hash-customer',
    errors: [],
    employee_codes: [],
    unknown_service_types: [],
    notes_split: {},
  }
}

function makeFetch(state) {
  return async (url, opts = {}) => {
    const u = typeof url === 'string' ? url : String(url)
    const body = opts.body ? JSON.parse(opts.body) : null
    state.calls.push({ url: u, body })
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers: [{ id: 1, name: '会社A', kana: 'カイシャエー' }],
          products: [], handles: [], sites: [], presets: [],
          canWrite: false, canImport: true, user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/legacy_import_preview')) {
      return { ok: true, json: async () => planFor(body, state.department) }
    }
    if (u.includes('/api/rental/legacy_import')) {
      return { ok: true, json: async () => ({ ok: true, saved: 1 }) }
    }
    if (u.includes('/api/rental/records?')) {
      return { ok: true, json: async () => ({ rows: [], total: 0 }) }
    }
    if (u.includes('/api/rental/organization')) {
      return { ok: true, json: async () => ({ customer_id: 1, nodes: [] }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(state) {
  const dom = new JSDOM(HTML, { url: 'http://local/rental', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch(state)
  window.HTMLElement.prototype.scrollIntoView = function scrollIntoView() {}
  const file = new window.File(['dummy'], 'contract.xlsx')
  window.FileReader = class {
    readAsDataURL() {
      this.result = 'data:application/octet-stream;base64,QQ=='
      queueMicrotask(() => this.onload && this.onload())
    }
  }
  new window.Function(APP).call(window)
  await settle()
  const document = window.document
  const $ = (sel) => document.querySelector(sel)
  for (const id of ['legacy-import-file', 'legacy-customer-file']) {
    const input = $(`#${id}`)
    Object.defineProperty(input, 'files', { configurable: true, value: [file] })
    input.dispatchEvent(new window.Event('change'))
  }
  return { window, document, $ }
}

;(async () => {
  const state = { calls: [], department: '営業部' }
  const { document, $ } = await boot(state)
  const radios = [...document.querySelectorAll('input[name="legacy-department-source"]')]
  assert.deepStrictEqual(radios.map((el) => el.value), ['column', 'customer_name'])
  assert.strictEqual(radios[0].checked, true)
  assert.strictEqual(radios[0].labels[0].textContent.includes('部署名から取り込む'), true)
  assert.strictEqual(radios[1].labels[0].textContent.includes('顧客名から部署名を取り込む'), true)

  $('#legacy-import-preview').click()
  await settle()
  const previews = state.calls.filter((call) => call.url.includes('/api/rental/legacy_import_preview'))
  assert.strictEqual(previews.length, 1)
  assert.strictEqual(previews[0].body.department_source, 'column')
  assert.strictEqual($('#legacy-import-result').textContent.includes('部署：'), false)
  assert.strictEqual($('#legacy-import-result').textContent.includes('部署なし'), false)
  const wearer = $('#legacy-import-result').textContent
  assert.strictEqual(wearer.includes('自動（営業所コード）'), false)
  assert.ok(wearer.includes('自動（コードほぼ一致）'))
  assert.ok(wearer.includes('自動（名前ほぼ一致）'))
  assert.ok(wearer.includes('自動（店名）'))

  radios[1].checked = true
  radios[1].dispatchEvent(new document.defaultView.Event('change'))
  await settle()
  const again = state.calls.filter((call) => call.url.includes('/api/rental/legacy_import_preview'))
  assert.strictEqual(again.length, 2)
  assert.strictEqual(again[1].body.department_source, 'customer_name')
  assert.strictEqual(Object.prototype.hasOwnProperty.call(again[1].body, 'site_map'), false)
  assert.strictEqual($('#legacy-import-result').textContent.includes('部署：営業部'), true)
  assert.strictEqual($('#legacy-import-result').textContent.includes('札幌店'), true)

  state.department = ''
  radios[0].checked = true
  radios[0].dispatchEvent(new document.defaultView.Event('change'))
  await settle()
  radios[1].checked = true
  radios[1].dispatchEvent(new document.defaultView.Event('change'))
  await settle()
  assert.strictEqual($('#legacy-import-result').textContent.includes('部署なし'), true)
  assert.strictEqual($('#legacy-import-result').textContent.includes('部署：'), false)

  $('#legacy-import-apply').click()
  await settle()
  const applied = state.calls.filter((call) => call.url === '/api/rental/legacy_import')
  assert.strictEqual(applied.length, 1)
  assert.strictEqual(applied[0].body.department_source, 'customer_name')
  assert.strictEqual(applied[0].body.confirm, true)
  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
