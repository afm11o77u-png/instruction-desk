'use strict'
/**
 * 着用者一覧で着用者をクリックしたバーコード一覧の商品名表示（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const LABEL = fs.readFileSync(path.join(ROOT, 'barcode-label.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [{ id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' }]
const sites = [{ id: 'site-a', customer_id: 1, name: '本店' }]
const products = [
  { id: 1, code: 'Z9', name: '在庫ズボン', color: '紺', sizes: ['M'] },
  { id: 2, code: 'A1', name: '在庫白衣', color: '白', sizes: ['M'] },
]
const handles = [
  { id: 10, customer_id: 1, product_id: 1, embroidery: '社名刺繍' },
  { id: 11, customer_id: 1, product_id: 2, embroidery: '胸ロゴ' },
]
const wearer = {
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
  loan_count: 4,
  version: 1,
}

function loan(partial) {
  return Object.assign({
    customer_id: 1,
    size: 'M',
    inseam_cm: 70,
    wash_count: 0,
    branch_no: '',
    relabel_needed: false,
    issued_snapshot: { unit: { ownership: '自社所有' }, contract: { service_type: 'レンタル' } },
    contract_id: 1,
    contract_name: '夏契約',
    contract_service_type: 'レンタル',
    custom_item_key: '',
    custom_item_name: '',
    relation_type: '貸与',
    employee_code: 'E1',
    wearer_name: 'ダミー太郎',
    issued_date: '2026-01-15',
    return_notes: '',
    unit_status: '貸与中',
    unreturned: 0,
    returned_date: null,
  }, partial)
}

const loans = [
  loan({
    id: 70, unit_id: 700, barcode: 'BC-Z',
    customer_product_id: 10, product_id: 1,
    contract_display_name: '契約ズボン',
  }),
  loan({
    id: 71, unit_id: 701, barcode: 'BC-A',
    customer_product_id: 11, product_id: 2,
    contract_display_name: '契約白衣',
  }),
  loan({
    id: 72, unit_id: 702, barcode: 'BC-UNRET',
    customer_product_id: 10, product_id: 1,
    contract_display_name: '契約ズボン',
    unreturned: 1,
  }),
  loan({
    id: 73, unit_id: 703, barcode: 'BC-RET',
    customer_product_id: 10, product_id: 1,
    contract_display_name: '契約ズボン',
    returned_date: '2026-03-01',
  }),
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
          productDisplay: {
            1: { display_name: 'WEBズボン' },
            2: { display_name: 'WEB白衣' },
          },
          customerProductDisplay: { 1: { 10: '会社ズボン' } },
          customerProductDisplayFallback: { 1: { 11: '控え白衣' } },
        }),
      }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      return {
        ok: true,
        json: async () => ({
          rows: [{
            id: 7,
            staff_code: '',
            employee_code: 'E1',
            name: 'ダミー太郎',
            kana: '',
            status: '在籍',
            site_id: 'site-a',
            department: '営業部',
            notes: '',
            contracts: wearer.contracts,
            unreturned_count: 1,
            items: [],
          }],
          total: 1,
          products: [
            { key: 'h:10', name: '会社ズボン' },
            { key: 'h:11', name: '契約白衣' },
          ],
          departments: ['営業部'],
          department_unassigned_count: 0,
          site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const id = q.get('id')
      if (entity === 'wearers' && id) {
        return { ok: true, json: async () => ({ rows: [wearer], total: 1, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        return {
          ok: true,
          json: async () => ({
            rows: [wearer],
            total: 1,
            page: 1,
            pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'loans' && id) {
        const row = loans.find((item) => String(item.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans') {
        return { ok: true, json: async () => ({ rows: loans, total: loans.length, page: 1, pageSize: 500 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search) {
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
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
  new window.Function(LABEL).call(window)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

function productCell(table, barcode) {
  const heads = [...table.querySelectorAll('thead th')].map((th) => th.textContent)
  const index = heads.indexOf('商品')
  assert.ok(index >= 0, heads.join(','))
  const row = [...table.querySelectorAll('tbody tr')].find((tr) => tr.textContent.includes(barcode))
  assert.ok(row, barcode)
  return row.children[index].textContent.trim()
}

function assertNameOnly(text, expected) {
  assert.strictEqual(text, expected, text)
  assert.ok(!text.includes('Z9'), text)
  assert.ok(!text.includes('A1'), text)
  assert.ok(!text.includes('紺'), text)
  assert.ok(!text.includes('/ 白 /'), text)
  assert.ok(!text.includes('社名刺繍'), text)
  assert.ok(!text.includes('胸ロゴ'), text)
  assert.ok(!text.includes('加工なし'), text)
  assert.ok(!text.includes(' / '), text)
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261229_roster_dialog_product_name'))
  assert.ok(APP.includes('function uniformListProductName'))
  assert.ok(APP.includes('loanProductSortName'))

  const uniforms = await boot('/rental/uniforms?customer_id=1')
  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  const uniformsTable = uniforms.$('#uniforms-active table')
  assert.ok(uniformsTable)
  assertNameOnly(productCell(uniformsTable, 'BC-Z'), '会社ズボン')
  assertNameOnly(productCell(uniformsTable, 'BC-A'), '契約白衣')

  const roster = await boot('/rental/wearers?customer_id=1')
  roster.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  const rosterTable = roster.$('#wearer-roster-dialog-loans table')
  assert.ok(rosterTable)
  assertNameOnly(productCell(rosterTable, 'BC-Z'), '会社ズボン')
  assertNameOnly(productCell(rosterTable, 'BC-A'), '契約白衣')
  const inUseText = roster.$('#wearer-roster-dialog-loans').textContent
  assert.ok(!inUseText.includes('Z9 /'), inUseText)
  assert.ok(!inUseText.includes('A1 /'), inUseText)
  assert.ok(!inUseText.includes('/ 紺 /'), inUseText)
  assert.ok(!inUseText.includes('/ 白 /'), inUseText)

  const productHead = roster.document.querySelector('th[data-sort-list="roster-dialog"][data-sort-key="product"]')
  assert.ok(productHead)
  productHead.click()
  await settle()
  const sorted = [...roster.document.querySelectorAll('#wearer-roster-dialog-loans tbody tr')]
    .map((tr) => tr.children[1].textContent.replace('未返却', '').replace('返却済', '').trim())
  assert.deepStrictEqual(sorted, ['BC-Z', 'BC-A'])

  roster.$('#wearer-roster-status-tabs [data-roster-status="unreturned"]').click()
  await settle()
  const unreturnedTable = roster.$('#wearer-roster-dialog-loans table')
  assertNameOnly(productCell(unreturnedTable, 'BC-UNRET'), '会社ズボン')

  roster.$('#wearer-roster-status-tabs [data-roster-status="returned"]').click()
  await settle()
  const returnedTable = roster.$('#wearer-roster-dialog-loans table')
  assertNameOnly(productCell(returnedTable, 'BC-RET'), '会社ズボン')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
