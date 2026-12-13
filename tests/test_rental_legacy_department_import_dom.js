'use strict'
/**
 * 旧データ取り込みの部署取り込み（jsdom・ダミー応答のみ）。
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
  for (let i = 0; i < 40; i++) {
    await sleep(10)
    await new Promise((resolve) => setImmediate(resolve))
  }
}

function planFor(body) {
  const source = body.file ? 'column' : 'customer_name'
  return {
    department_source: source,
    site_departments: [{
      customer_id: 1,
      customer_name: '会社A',
      site_id: 'site-sap',
      site_name: '札幌店',
      departments: [{ name: source === 'column' ? '製造' : '営業部', status: '新規部署' }],
    }],
    unmapped: [{
      old_code: 'OLDX',
      master_name: '未知店',
      department: '総務',
      source: 'none',
      similar: [],
    }],
    counts: { skip_no_department: 1, added: 1, assigned: 1 },
    customer_file_hash: 'hash-customer',
    file_hash: source === 'column' ? 'hash-contract' : '',
    versions: { 1: { version: 0, organization_version: 2, target_versions: { 'site-sap': 0 } } },
    site_map: { OLD1: { customer_id: 1, site_id: 'site-sap' }, OLDX: null },
    customers: [{ id: 1, name: '会社A', customerCode: 'A' }],
    sites: [{ id: 'site-sap', name: '札幌店', customer_id: 1, office_code: '' }],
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
          customers: [{ id: 1, name: '会社A', kana: '' }],
          products: [], handles: [], sites: [], presets: [],
          canWrite: false, canImport: true, user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/legacy_department_import_preview')) {
      return { ok: true, json: async () => planFor(body) }
    }
    if (u.includes('/api/rental/legacy_department_import')) {
      return { ok: true, json: async () => ({ ok: true, added: 1, assigned: 1 }) }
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
  window.FileReader = class {
    readAsDataURL() {
      this.result = 'data:application/octet-stream;base64,QQ=='
      queueMicrotask(() => this.onload && this.onload())
    }
  }
  new window.Function(APP).call(window)
  await settle()
  return window
}

function setFile(window, id, name) {
  const input = window.document.querySelector('#' + id)
  const file = new window.File(['dummy'], name)
  Object.defineProperty(input, 'files', { configurable: true, value: [file] })
  input.dispatchEvent(new window.Event('change'))
}

;(async () => {
  const state = { calls: [] }
  const window = await boot(state)
  const document = window.document
  const html = document.getElementById('legacy-import').innerHTML
  assert.ok(html.indexOf('id="legacy-dept-import"') < html.indexOf('id="legacy-import-file"'))
  assert.ok(html.indexOf('id="legacy-import-file"') < html.indexOf('id="idcode-import-file"'))
  for (const id of [
    'legacy-dept-customer-file', 'legacy-dept-contract-file', 'legacy-dept-preview',
    'legacy-import-file', 'legacy-customer-file', 'legacy-import-preview',
    'idcode-import-file', 'wearer-reset-open',
  ]) {
    assert.ok(document.getElementById(id), id)
  }

  setFile(window, 'legacy-dept-customer-file', 'customer.xlsx')
  document.getElementById('legacy-dept-preview').click()
  await settle()
  const customerOnly = state.calls.filter((call) => call.url.includes('/api/rental/legacy_department_import_preview'))
  assert.strictEqual(customerOnly.length, 1)
  assert.ok(customerOnly[0].body.customer_file)
  assert.strictEqual(Object.prototype.hasOwnProperty.call(customerOnly[0].body, 'file'), false)
  const result = document.getElementById('legacy-dept-result').textContent
  assert.ok(result.includes('顧客名から部署名を取り込む'))
  assert.ok(result.includes('営業部'))
  assert.ok(result.includes('新規部署'))
  assert.ok(result.includes('札幌店'))
  assert.ok(result.includes('部署なし 1'))
  const select = document.querySelector('[data-dept-code="OLDX"]')
  assert.ok(select)
  assert.ok([...select.options].some((opt) => opt.value === 'site-sap'))

  setFile(window, 'legacy-dept-contract-file', 'contract.xlsx')
  document.getElementById('legacy-dept-preview').click()
  await settle()
  const both = state.calls.filter((call) => call.url.includes('/api/rental/legacy_department_import_preview'))
  assert.strictEqual(both.length, 2)
  assert.ok(both[1].body.customer_file)
  assert.ok(both[1].body.file)
  const column = document.getElementById('legacy-dept-result').textContent
  assert.ok(column.includes('契約マスタの部署名列から取り込む'))
  assert.ok(column.includes('製造'))

  document.getElementById('legacy-dept-apply').click()
  await settle()
  const applied = state.calls.filter((call) => call.url === '/api/rental/legacy_department_import')
  assert.strictEqual(applied.length, 1)
  assert.strictEqual(applied[0].body.confirm, true)
  assert.strictEqual(applied[0].body.customer_file_hash, 'hash-customer')
  assert.strictEqual(applied[0].body.file_hash, 'hash-contract')
  assert.ok(applied[0].body.file)
  assert.strictEqual(applied[0].body.versions['1'].version, 0)
  assert.strictEqual(applied[0].body.versions['1'].organization_version, 2)
  assert.ok(state.calls.filter((call) => call.url.startsWith('/api/rental/catalog')).length >= 2)
  assert.ok(document.getElementById('notice').textContent.includes('1件追加'))
  assert.ok(document.getElementById('notice').textContent.includes('1件割り当て'))
  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
