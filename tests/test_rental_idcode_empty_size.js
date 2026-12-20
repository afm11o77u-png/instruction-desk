'use strict'
/**
 * 在庫商品の空サイズを「在庫にないサイズ」として注釈表示する（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [{ id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' }]
const sites = [{ id: 'site-a', customer_id: 1, name: '本店' }]
const products = [{ id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M', 'L'] }]
const handles = [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }]
const wearers = [
  {
    id: 7,
    customer_id: 1,
    name: 'ダミー太郎',
    employee_code: 'E1',
    staff_code: '',
    kana: '',
    department: '営業部',
    status: '在籍',
    site_id: 'site-a',
    notes: '',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 0,
    version: 1,
  },
]
const units = [
  {
    id: 800,
    customer_id: 1,
    asset_code: 'U-EMPTY',
    barcode: 'UN-EMPTY',
    customer_product_id: 10,
    product_id: 1,
    size: '',
    status: '待機',
    ownership: '自社所有',
    inseam_cm: null,
    wash_count: 0,
    branch_no: '',
    relabel_needed: false,
    notes: '',
    version: 1,
    custom_item_key: '',
    custom_item_name: '',
    contract_display_name: '作業ズボン',
    acquired_date: '2026-01-01',
  },
  {
    id: 801,
    customer_id: 1,
    asset_code: 'U-CUSTOM',
    barcode: 'UN-CUSTOM',
    customer_product_id: 0,
    product_id: 0,
    size: '',
    status: '待機',
    ownership: '顧客所有',
    inseam_cm: null,
    wash_count: 0,
    branch_no: '',
    relabel_needed: false,
    notes: '',
    version: 1,
    custom_item_key: 'cl:白衣',
    custom_item_name: '白衣',
    contract_display_name: '白衣',
    acquired_date: '2026-01-01',
  },
]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 20; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function makeFetch() {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers,
          products,
          handles,
          sites,
          presets: [],
          common_contracts: [],
          sharedContracts: true,
          canWrite: true,
          canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const id = q.get('id')
      if (entity === 'wearers' && id) {
        const row = wearers.find((w) => String(w.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        return {
          ok: true,
          json: async () => ({
            rows: wearers,
            total: wearers.length,
            page: 1,
            pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'loans') {
        const rows = units.map((u, i) => ({
          id: 700 + i,
          unit_id: u.id,
          barcode: u.barcode,
          asset_code: u.asset_code,
          customer_id: u.customer_id,
          customer_product_id: u.customer_product_id,
          product_id: u.product_id,
          size: u.size,
          inseam_cm: u.inseam_cm,
          wash_count: u.wash_count,
          branch_no: u.branch_no,
          relabel_needed: u.relabel_needed,
          issued_snapshot: { unit: { ownership: u.ownership } },
          contract_id: 1,
          contract_display_name: u.contract_display_name,
          custom_item_key: u.custom_item_key,
          custom_item_name: u.custom_item_name,
          relation_type: '貸与',
          wearer_name: 'ダミー太郎',
          employee_code: 'E1',
          issued_date: '2026-01-01',
          returned_date: null,
          unreturned: 0,
        }))
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 50 }) }
      }
      if (entity === 'units' && id) {
        const row = units.find((item) => String(item.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'units') {
        return { ok: true, json: async () => ({ rows: units, total: units.length, page: 1, pageSize: 50 }) }
      }
      if (entity === 'events') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(url) {
  const dom = new JSDOM(HTML, { url, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch()
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261221_wearer_department_product_name'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))

  const helperSrc = APP.match(/function isOffMasterSize\(customerProductId, size, customItemKey\) \{[\s\S]*?\n  function sizeWithBadge\(size, customerProductId, customItemKey\) \{[\s\S]*?\n  \}/)
  assert.ok(helperSrc)
  const catalog = { handles, products }
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }[c]))
  const helpers = new Function(
    'catalog',
    'esc',
    `${helperSrc[0]}; return { isOffMasterSize, sizeWithBadge, sizeDisplayText };`,
  )(catalog, esc)

  assert.strictEqual(helpers.isOffMasterSize(10, '', ''), true)
  assert.strictEqual(helpers.isOffMasterSize(10, 'M', ''), false)
  assert.strictEqual(helpers.isOffMasterSize(10, 'LL', ''), true)
  assert.strictEqual(helpers.isOffMasterSize(0, '', 'cl:白衣'), false)
  assert.strictEqual(helpers.isOffMasterSize(0, '', ''), false)
  const emptyBadge = helpers.sizeWithBadge('', 10, '')
  assert.ok(emptyBadge.includes('（未設定）'), emptyBadge)
  assert.ok(emptyBadge.includes('在庫にないサイズ'), emptyBadge)
  assert.ok(emptyBadge.includes('alert-badge'), emptyBadge)
  const customBadge = helpers.sizeWithBadge('', 0, 'cl:白衣')
  assert.strictEqual(customBadge, '')
  const stockBadge = helpers.sizeWithBadge('M', 10, '')
  assert.strictEqual(stockBadge, 'M')

  const uniforms = await boot('http://local/rental/uniforms?customer_id=1')
  assert.strictEqual(uniforms.$('#error').textContent, '', uniforms.$('#error').textContent)
  assert.strictEqual(uniforms.$('#unassigned-panel').hidden, true)
  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  const active = uniforms.$('#uniforms-active')
  assert.ok(active)
  const emptyRow = [...active.querySelectorAll('tr')].find((tr) => tr.textContent.includes('UN-EMPTY'))
  const customRow = [...active.querySelectorAll('tr')].find((tr) => tr.textContent.includes('UN-CUSTOM'))
  assert.ok(emptyRow, active.textContent)
  assert.ok(customRow, active.textContent)
  assert.ok(emptyRow.textContent.includes('（未設定）'), emptyRow.textContent)
  assert.ok(emptyRow.innerHTML.includes('在庫にないサイズ'), emptyRow.innerHTML)
  assert.ok(emptyRow.querySelector('.alert-badge'))
  assert.ok(!customRow.textContent.includes('在庫にないサイズ'), customRow.textContent)
  assert.ok(!customRow.textContent.includes('（未設定）'), customRow.textContent)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
