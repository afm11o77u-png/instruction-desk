'use strict'
/**
 * 共通商品表示名の画面反映（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HEIGHT = fs.readFileSync(path.join(ROOT, 'org-diagram-height.js'), 'utf8')
const LABEL = fs.readFileSync(path.join(ROOT, 'barcode-label.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 30; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function previewBody() {
  return {
    counts: {
      rows: 2, import_new: 2, deleted: 0, skip_conflict: 0, skip_excluded: 0, errors: 0,
      unresolved_products: 0, unresolved_sizes: 0, off_master_size: 0,
    },
    errors: [],
    error_summary: [],
    product_groups: [
      {
        customer_id: 1,
        customer_name: 'ダミー商事',
        old_product_code: 'OLD-01',
        old_product_name: '冬ジャンパー',
        count: 1,
        service_label: 'レンタル',
        selected_label: 'J-1 ／ 作業ジャンパー',
        customer_product_id: 11,
        contract_id: 5,
        sizes: [{ old_size: 'M', size: 'M', needs_pick: false, options: ['M'], rows: [2] }],
      },
      {
        customer_id: 1,
        customer_name: 'ダミー商事',
        old_product_code: 'OLD-02',
        old_product_name: '同じハンドル',
        count: 1,
        service_label: 'レンタル',
        selected_label: 'J-1 ／ 作業ジャンパー',
        customer_product_id: 11,
        contract_id: 5,
        sizes: [{ old_size: 'L', size: 'L', needs_pick: false, options: ['L'], rows: [3] }],
      },
    ],
    handles: [{
      id: 11, customer_id: 1, customer_product_id: 11, product_id: 1,
      service_types: ['レンタル'],
      label: 'J-1 ／ 作業ジャンパー',
      code: 'J-1', name: '作業ジャンパー',
      color: '', embroidery: '', search: 'J-1 作業ジャンパー',
    }],
    contracts: [{
      contract_id: 5, customer_id: 1, name: '年間契約', kind: '個人レンタル',
      service_type: 'レンタル', service_label: 'レンタル',
      products: [{
        id: 11, customer_id: 1, customer_product_id: 11, product_id: 1, contract_id: 5,
        code: 'J-1', name: '作業ジャンパー', label: 'J-1 ／ 作業ジャンパー',
        color: '', embroidery: '', sizes: ['M', 'L'], is_custom: false, custom_item_key: '', display_name: '',
      }],
    }],
    can_apply: true,
    keep_old_size: '__keep_old__',
    file_hash: 'hash-idcode',
    product_file_hash: '',
    contract_file_hash: '',
    ledger_file_hash: '',
    product_map: { '1|レンタル|OLD-01': '5|11', '1|レンタル|OLD-02': '5|11' },
    size_map: { '1|OLD-01|M': 'M', '1|OLD-02|L': 'L' },
  }
}

const posted = []

function makeFetch() {
  return async (url, opts = {}) => {
    const u = typeof url === 'string' ? url : String(url)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers: [{ id: 1, name: 'ダミー商事', kana: 'ダミーショウジ' }],
          products: [{ id: 1, code: 'J-1', name: '作業ジャンパー在庫', color: '紺', sizes: ['M', 'L'] }],
          handles: [{ id: 11, customer_id: 1, product_id: 1, embroidery: '' }],
          sites: [],
          presets: [],
          canWrite: true,
          canImport: true,
          user: { name: 'テスト' },
          productDisplay: { 1: { display_name: 'WEBジャンパー' } },
          customerProductDisplay: { 1: { 11: '共通ジャンパー' } },
          customerProductDisplayFallback: { 1: { 11: '契約ジャンパー' } },
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const entity = new URL(u, 'http://local').searchParams.get('entity')
      if (entity === 'summary') {
        return {
          ok: true,
          json: async () => ({
            sites: 1, active_wearers: 1, units: 1, in_use: 0, in_use_by_service: [],
            return_pending: 0, off_master_size: 0, loaned: 0, assigned: 0,
          }),
        }
      }
      if (entity === 'units') {
        return {
          ok: true,
          json: async () => ({
            rows: [{
              id: 1, customer_id: 1, barcode: 'BC1', asset_code: 'RU-1',
              customer_product_id: 11, product_id: 1, size: 'M', status: '貸与中',
              contract_display_name: '契約ジャンパー', wearer_name: '山田',
            }],
            total: 1, page: 1, pageSize: 50,
          }),
        }
      }
      if (entity === 'loans') {
        return {
          ok: true,
          json: async () => ({
            rows: [{
              id: 1, customer_id: 1, barcode: 'BC1', asset_code: 'RU-1',
              customer_product_id: 11, product_id: 1, size: 'M',
              contract_display_name: '契約ジャンパー', wearer_name: '山田',
              issued_date: '2026-11-01', returned_date: null,
            }],
            total: 1, page: 1, pageSize: 50,
          }),
        }
      }
      if (entity === 'customer_counts') {
        return { ok: true, json: async () => ({ rows: [] }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    if (u === '/api/rental/idcode_import_preview') {
      posted.push(JSON.parse(opts.body))
      return { ok: true, json: async () => previewBody() }
    }
    if (u.startsWith('/api/rental/organization')) {
      return { ok: true, json: async () => ({ nodes: [] }) }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, products: [] }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot() {
  const dom = new JSDOM(HTML, { url: 'http://local/rental?customer_id=1', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.fetch = makeFetch()
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(LABEL).call(window)
  new window.Function(HEIGHT).call(window)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(APP.includes('表示名（ユニフォーム管理・WEB依頼共通）'))
  assert.ok(APP.includes('display_names'))

  const api = require(path.join(ROOT, 'barcode-label.js'))
  assert.strictEqual(
    api.resolveCustomerProductName('契約名', 'WEB名', '在庫名', '共通名'),
    '共通名',
  )
  const mapped = api.prepareUnitFields(
    { customer_id: 1, customer_product_id: 11, product_id: 1, contract_display_name: '契約ジャンパー', barcode: 'BC1' },
    { id: 1, name: 'ダミー商事' },
    {
      products: [{ id: 1, code: 'J-1', name: '作業ジャンパー在庫', color: '紺' }],
      handles: [{ id: 11, customer_id: 1, product_id: 1, embroidery: '' }],
      productDisplay: { 1: { display_name: 'WEBジャンパー' } },
      customerProductDisplay: { 1: { 11: '共通ジャンパー' } },
      customerProductDisplayFallback: { 1: { 11: '契約ジャンパー' } },
    },
  )
  assert.strictEqual(mapped.product_name, '共通ジャンパー')

  const { window, $, document } = await boot()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)

  const file = new window.File(['dummy-idcode'], 'idcode.xlsx')
  file.arrayBuffer = async () => new TextEncoder().encode('dummy-idcode').buffer
  const input = $('#idcode-import-file')
  Object.defineProperty(input, 'files', { configurable: true, value: [file] })
  input.dispatchEvent(new window.Event('change', { bubbles: true }))
  $('#idcode-import-preview').click()
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)

  const fields = [...document.querySelectorAll('[data-idcode-display-name]')]
  assert.strictEqual(fields.length, 2)
  assert.ok(fields.every((el) => el.value === '共通ジャンパー'))
  assert.ok(fields.every((el) => (el.getAttribute('placeholder') || '').includes('作業ジャンパー在庫')))
  fields[0].value = '画面で直したジャンパー'
  fields[0].dispatchEvent(new window.Event('input', { bubbles: true }))
  await settle()
  const synced = [...document.querySelectorAll('[data-idcode-display-name="1|11"]')]
  assert.ok(synced.length >= 2)
  assert.ok(synced.every((el) => el.value === '画面で直したジャンパー'))

  $('#idcode-import-refresh').click()
  await settle()
  const saved = posted[posted.length - 1]
  assert.strictEqual(saved.save_maps, true)
  assert.strictEqual(saved.display_names['1']['11'], '画面で直したジャンパー')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
