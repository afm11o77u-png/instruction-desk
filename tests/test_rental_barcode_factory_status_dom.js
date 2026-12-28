'use strict'
/**
 * 着用者一覧とバーコード発行のバーコード一覧に状態列を出す（jsdom・ダミーデータのみ）。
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
const products = [{ id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M'] }]
const handles = [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }]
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
  loan_count: 1,
  version: 1,
}

function loan(partial) {
  return Object.assign({
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    inseam_cm: 70,
    wash_count: 0,
    branch_no: '',
    relabel_needed: false,
    issued_snapshot: { unit: { ownership: '自社所有' }, contract: { service_type: 'レンタル' } },
    contract_id: 1,
    contract_name: '夏契約',
    contract_service_type: 'レンタル',
    contract_display_name: '作業ズボン',
    custom_item_key: '',
    custom_item_name: '',
    relation_type: '貸与',
    employee_code: 'E1',
    wearer_name: 'ダミー太郎',
    issued_date: '2026-01-15',
    return_notes: '',
    unit_status: '貸与中',
  }, partial)
}

const loans = [
  loan({
    id: 70, unit_id: 700, barcode: 'BC-IN', returned_date: null, unreturned: 0,
    factory_flag: '工場入荷',
  }),
  loan({
    id: 71, unit_id: 701, barcode: 'BC-UNRET', returned_date: null, unreturned: 1,
    factory_flag: '染み抜き', relabel_needed: true,
  }),
  loan({
    id: 72, unit_id: 702, barcode: 'BC-RET', returned_date: '2026-03-01', unreturned: 0,
    factory_flag: '客先',
  }),
  loan({
    id: 73, unit_id: 703, barcode: 'BC-DISC', returned_date: '2026-03-02', unreturned: 0,
    unit_status: '廃棄', factory_flag: '破損交換',
  }),
  loan({
    id: 74, unit_id: 704, barcode: 'BC-NONE', returned_date: null, unreturned: 0,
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
          products: [{ key: 'h:10', name: '作業ズボン' }],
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
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

function headersOf(table) {
  return [...table.querySelectorAll('thead th')].map((th) => th.textContent)
}

function statusOf(table, barcode) {
  const heads = headersOf(table)
  const index = heads.indexOf('状態')
  assert.ok(index >= 0, heads.join(','))
  const row = [...table.querySelectorAll('tbody tr')].find((tr) => tr.textContent.includes(barcode))
  assert.ok(row, barcode)
  return row.children[index].textContent
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261229_roster_dialog_product_name'))
  assert.ok(APP.includes('function loanFactoryFlagLabel'))

  const uniforms = await boot('/rental/uniforms?customer_id=1')
  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  const uniformsTable = uniforms.$('#uniforms-active table')
  assert.ok(uniformsTable)
  assert.ok(headersOf(uniformsTable).includes('状態'), headersOf(uniformsTable).join(','))
  assert.strictEqual(statusOf(uniformsTable, 'BC-IN'), '工場入荷')
  assert.strictEqual(statusOf(uniformsTable, 'BC-NONE'), '履歴無し')
  assert.ok(uniforms.$('#uniforms-active [data-return-loan="70"]'))
  assert.ok(uniforms.$('#uniforms-active [data-print-unit="700"]'))

  uniforms.$('#uniforms-status-tabs [data-uniform-status="unreturned"]').click()
  await settle()
  const unreturnedTable = uniforms.$('#uniforms-active table')
  assert.strictEqual(statusOf(unreturnedTable, 'BC-UNRET'), '染み抜き')
  assert.ok(unreturnedTable.textContent.includes('未返却'))
  assert.ok(unreturnedTable.textContent.includes('ラベル替え'))

  uniforms.$('#uniforms-status-tabs [data-uniform-status="returned"]').click()
  await settle()
  const returnedTable = uniforms.$('#uniforms-active table')
  assert.strictEqual(statusOf(returnedTable, 'BC-RET'), '客先')
  assert.strictEqual(statusOf(returnedTable, 'BC-DISC'), '破損交換')
  assert.ok(returnedTable.textContent.includes('返却済'))
  assert.ok(returnedTable.textContent.includes('廃棄'))

  const roster = await boot('/rental/wearers?customer_id=1')
  roster.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  const rosterTable = roster.$('#wearer-roster-dialog-loans table')
  assert.ok(rosterTable)
  assert.ok(headersOf(rosterTable).includes('状態'), headersOf(rosterTable).join(','))
  assert.strictEqual(statusOf(rosterTable, 'BC-IN'), '工場入荷')
  assert.strictEqual(statusOf(rosterTable, 'BC-NONE'), '履歴無し')
  assert.ok(rosterTable.textContent.includes('洗濯回数') || headersOf(rosterTable).includes('洗濯回数'))

  roster.$('#wearer-roster-status-tabs [data-roster-status="unreturned"]').click()
  await settle()
  const rosterUnreturned = roster.$('#wearer-roster-dialog-loans table')
  assert.strictEqual(statusOf(rosterUnreturned, 'BC-UNRET'), '染み抜き')
  assert.ok(rosterUnreturned.textContent.includes('未返却'))
  assert.ok(rosterUnreturned.textContent.includes('ラベル替え') || rosterUnreturned.textContent.includes('あり'))

  roster.$('#wearer-roster-status-tabs [data-roster-status="returned"]').click()
  await settle()
  const rosterReturned = roster.$('#wearer-roster-dialog-loans table')
  assert.strictEqual(statusOf(rosterReturned, 'BC-RET'), '客先')
  assert.strictEqual(statusOf(rosterReturned, 'BC-DISC'), '破損交換')
  assert.ok(rosterReturned.textContent.includes('返却済'))
  assert.ok(rosterReturned.textContent.includes('廃棄'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
