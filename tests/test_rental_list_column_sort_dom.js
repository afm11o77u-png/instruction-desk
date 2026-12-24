'use strict'
/**
 * バーコード発行と着用者一覧の見出し並べ替え（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')
const CSS = fs.readFileSync(path.join(ROOT, 'rental_management/style.css'), 'utf8')

const customers = [{ id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' }]
const sites = [{ id: 'site-a', customer_id: 1, name: '本店' }]
const products = [
  { id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['9', '10', 'M', 'L'] },
  { id: 2, code: 'P2', name: '作業白衣', color: '白', sizes: ['M'] },
]
const handles = [
  { id: 10, customer_id: 1, product_id: 1, embroidery: '' },
  { id: 11, customer_id: 1, product_id: 2, embroidery: '' },
]

function wearer(id, name, kana, reading, extra = {}) {
  return {
    id,
    customer_id: 1,
    name,
    employee_code: 'E' + id,
    staff_code: '',
    kana,
    sort_reading: reading,
    department: extra.department || '営業部',
    status: extra.status != null ? extra.status : '在籍',
    site_id: 'site-a',
    notes: '',
    contracts: extra.contracts || [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: extra.loan_count,
    version: 1,
  }
}

const pageWearers = []
for (let i = 1; i <= 55; i++) {
  pageWearers.push(wearer(i, '着用者' + String(i).padStart(2, '0'), 'カナ' + String(i).padStart(2, '0'), 'かな' + String(i).padStart(2, '0'), {
    loan_count: 56 - i,
    status: i === 3 ? '' : (i % 2 ? '在籍' : '休止'),
  }))
}

const loanWearer = wearer(7, 'ダミー太郎', 'ダミータロウ', 'だみたろう', { loan_count: 4 })
const loans = [
  {
    id: 70, unit_id: 700, barcode: 'BC-10', customer_id: 1, customer_product_id: 10, product_id: 1,
    size: '10', inseam_cm: 80, wash_count: 10, branch_no: 'B2', relabel_needed: true, unreturned: 0,
    unit_status: '貸与中', issued_snapshot: null, contract_id: 1, contract_name: '夏契約',
    contract_service_type: 'レンタル', contract_display_name: '作業ズボン', custom_item_key: '', custom_item_name: '',
    relation_type: '貸与', wearer_name: 'ダミー太郎', employee_code: 'E7', issued_date: '2026-03-01', returned_date: null,
  },
  {
    id: 71, unit_id: 701, barcode: 'BC-9', customer_id: 1, customer_product_id: 10, product_id: 1,
    size: '9', inseam_cm: '', wash_count: 2, branch_no: '', relabel_needed: false, unreturned: 0,
    unit_status: '貸与中', issued_snapshot: null, contract_id: 2, contract_name: 'CL契約',
    contract_service_type: 'CL', contract_display_name: '作業ズボン', custom_item_key: '', custom_item_name: '',
    relation_type: '着用登録', wearer_name: 'ダミー太郎', employee_code: 'E7', issued_date: '2026-01-10', returned_date: null,
  },
  {
    id: 72, unit_id: 702, barcode: 'BC-M', customer_id: 1, customer_product_id: 11, product_id: 2,
    size: 'M', inseam_cm: 70, wash_count: 0, branch_no: 'B1', relabel_needed: false, unreturned: 0,
    unit_status: '貸与中', issued_snapshot: null, contract_id: 1, contract_name: '夏契約',
    contract_service_type: 'リース', contract_display_name: '作業白衣', custom_item_key: '', custom_item_name: '',
    relation_type: '貸与', wearer_name: 'ダミー太郎', employee_code: 'E7', issued_date: '2026-02-01', returned_date: null,
  },
  {
    id: 73, unit_id: 703, barcode: 'BC-EMPTY', customer_id: 1, customer_product_id: 10, product_id: 1,
    size: '', inseam_cm: null, wash_count: 1, branch_no: 'B3', relabel_needed: false, unreturned: 0,
    unit_status: '貸与中', issued_snapshot: null, contract_id: 1, contract_name: '夏契約',
    contract_service_type: '', contract_display_name: '作業ズボン', custom_item_key: '', custom_item_name: '',
    relation_type: '貸与', wearer_name: 'ダミー太郎', employee_code: 'E7', issued_date: '', returned_date: null,
  },
  {
    id: 80, unit_id: 800, barcode: 'UN-L', customer_id: 1, customer_product_id: 10, product_id: 1,
    size: 'L', inseam_cm: 74, wash_count: 4, branch_no: '', relabel_needed: false, unreturned: 1,
    unit_status: '貸与中', issued_snapshot: null, contract_id: 1, contract_name: '夏契約',
    contract_service_type: 'レンタル', contract_display_name: '作業ズボン', custom_item_key: '', custom_item_name: '',
    relation_type: '貸与', wearer_name: 'ダミー太郎', employee_code: 'E7', issued_date: '2025-12-01', returned_date: null,
  },
  {
    id: 81, unit_id: 801, barcode: 'UN-M', customer_id: 1, customer_product_id: 11, product_id: 2,
    size: 'M', inseam_cm: '', wash_count: 8, branch_no: 'U1', relabel_needed: true, unreturned: 1,
    unit_status: '貸与中', issued_snapshot: null, contract_id: 1, contract_name: '夏契約',
    contract_service_type: 'レンタル', contract_display_name: '作業白衣', custom_item_key: '', custom_item_name: '',
    relation_type: '貸与', wearer_name: 'ダミー太郎', employee_code: 'E7', issued_date: '2025-11-01', returned_date: null,
  },
  {
    id: 90, unit_id: 900, barcode: 'RET-B', customer_id: 1, customer_product_id: 10, product_id: 1,
    size: 'M', inseam_cm: 68, wash_count: 3, branch_no: '', relabel_needed: false, unreturned: 0,
    unit_status: '待機', issued_snapshot: null, contract_id: 1, contract_name: '夏契約',
    contract_service_type: 'レンタル', contract_display_name: '作業ズボン', custom_item_key: '', custom_item_name: '',
    relation_type: '貸与', wearer_name: 'ダミー太郎', employee_code: 'E7', issued_date: '2025-01-01', returned_date: '2026-04-01',
  },
  {
    id: 91, unit_id: 901, barcode: 'RET-A', customer_id: 1, customer_product_id: 11, product_id: 2,
    size: 'L', inseam_cm: '', wash_count: 1, branch_no: 'R1', relabel_needed: false, unreturned: 0,
    unit_status: '待機', issued_snapshot: null, contract_id: 1, contract_name: '夏契約',
    contract_service_type: 'レンタル', contract_display_name: '作業白衣', custom_item_key: '', custom_item_name: '',
    relation_type: '貸与', wearer_name: 'ダミー太郎', employee_code: 'E7', issued_date: '2025-02-01', returned_date: '2026-01-15',
  },
]

const rosterRows = [
  {
    id: 21, name: '加藤', kana: 'カトウ', sort_reading: 'かとう', status: '在籍', department: '総務部',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }], unreturned_count: 0,
    items: [{ key: 'h:10', size_label: '10', count: 2 }, { key: 'h:11', size_label: 'M', count: 1 }],
  },
  {
    id: 22, name: '鈴木', kana: 'スズキ', sort_reading: 'すずき', status: '休止', department: '総務部',
    contracts: [{ id: 2, name: '冬契約', service_type: 'リース' }], unreturned_count: 0,
    items: [{ key: 'h:10', size_label: '9', count: 10 }],
  },
  {
    id: 23, name: '伊藤', kana: 'イトウ', sort_reading: 'いとう', status: '在籍', department: '営業部',
    contracts: [], unreturned_count: 0,
    items: [{ key: 'h:10', size_label: 'M', count: 1 }, { key: 'h:11', size_label: '', count: 3 }],
  },
  {
    id: 24, name: '青木', kana: '', sort_reading: 'あおき', status: '', department: '製造部',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }], unreturned_count: 0,
    items: [],
  },
]
const rosterPayload = {
  rows: rosterRows,
  total: rosterRows.length,
  products: [
    { key: 'h:10', name: '作業ズボン', code: 'P1' },
    { key: 'h:11', name: '作業白衣', code: 'P2' },
  ],
  departments: ['総務部', '営業部', '製造部'],
  department_unassigned_count: 0,
  site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 24; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function makeFetch(state) {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push(u)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers, products, handles, sites, presets: [],
          common_contracts: [], sharedContracts: true, canWrite: true, canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/wearer_roster.xlsx')) {
      state.xlsxCalls.push(u)
      return {
        ok: true,
        blob: async () => ({ type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }),
        json: async () => ({}),
      }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      state.rosterCalls.push(u)
      const q = new URL(u, 'http://local').searchParams
      const department = q.get('department') || ''
      const rows = (!department || department === 'all')
        ? rosterRows
        : rosterRows.filter((row) => row.department === department)
      return { ok: true, json: async () => ({ ...rosterPayload, rows, total: rows.length }) }
    }
    if (u.startsWith('/api/rental/organization')) {
      return { ok: true, json: async () => ({ nodes: sites }) }
    }
    if (u.startsWith('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      if (entity === 'wearers' && q.get('id')) {
        const row = pageWearers.find((item) => String(item.id) === q.get('id')) || loanWearer
        return { ok: true, json: async () => ({ rows: [row], total: 1, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        const all = q.get('all') === '1'
        const page = Math.max(1, Number(q.get('page') || 1))
        const source = state.uniformWearers
        const rows = all ? source : source.slice((page - 1) * 50, page * 50)
        return {
          ok: true,
          json: async () => ({
            rows,
            total: source.length,
            page: all ? 1 : page,
            pageSize: all ? source.length : 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
            departments: ['営業部'],
            department_unassigned_count: 0,
          }),
        }
      }
      if (entity === 'loans') {
        return { ok: true, json: async () => ({ rows: loans, total: loans.length, page: 1, pageSize: 500 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, { uniformWearers = pageWearers } = {}) {
  const state = { calls: [], rosterCalls: [], xlsxCalls: [], uniformWearers }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch(state)
  window.URL.createObjectURL = () => 'blob:dummy'
  window.URL.revokeObjectURL = () => {}
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

function names(document, selector) {
  return [...document.querySelectorAll(selector)].map((el) => el.textContent.trim())
}

function clickSort(document, list, key) {
  const head = document.querySelector(`th[data-sort-list="${list}"][data-sort-key="${key}"]`)
  assert.ok(head, 'missing sort head ' + list + ' ' + key)
  head.click()
}

async function chooseDepartmentAll(ctx) {
  ctx.$('#wearer-department-btn').click()
  await settle()
  const option = [...ctx.document.querySelectorAll('#wearer-department-options [data-wearer-department]')]
    .find((el) => el.getAttribute('data-wearer-department') === 'all')
  assert.ok(option, 'missing すべて')
  option.click()
  await settle()
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261225_issue_new_contract_products'))
  assert.ok(CSS.includes('th.sort-head[aria-sort="ascending"]::after'))
  assert.ok(CSS.includes('content:" ▲"'))
  assert.ok(CSS.includes('content:" ▼"'))

  const uniforms = await boot('/rental/uniforms?customer_id=1')
  assert.strictEqual(uniforms.$('#error').textContent, '', uniforms.$('#error').textContent)
  const leftNames = () => names(uniforms.document, '#rows .wearer-name strong')
  assert.deepStrictEqual(leftNames().slice(0, 3), ['着用者01', '着用者02', '着用者03'])
  assert.strictEqual(leftNames().length, 50)
  assert.ok(!uniforms.state.calls.some((u) => u.includes('all=1')))

  clickSort(uniforms.document, 'uniforms-wearer', 'count')
  await settle()
  assert.ok(uniforms.state.calls.some((u) => u.includes('entity=wearers') && u.includes('all=1')))
  assert.strictEqual(uniforms.$('#page-label').textContent.startsWith('1 /'), true)
  assert.deepStrictEqual(leftNames().slice(0, 3), ['着用者55', '着用者54', '着用者53'])
  assert.strictEqual(leftNames().length, 50)
  assert.strictEqual(leftNames()[49], '着用者06')
  assert.strictEqual(
    uniforms.document.querySelector('th[data-sort-list="uniforms-wearer"][data-sort-key="count"]').getAttribute('aria-sort'),
    'ascending',
  )
  uniforms.$('#next').click()
  await settle()
  assert.deepStrictEqual(leftNames(), ['着用者05', '着用者04', '着用者03', '着用者02', '着用者01'])

  clickSort(uniforms.document, 'uniforms-wearer', 'count')
  await settle()
  assert.strictEqual(uniforms.$('#page-label').textContent.startsWith('1 /'), true)
  assert.deepStrictEqual(leftNames().slice(0, 3), ['着用者01', '着用者02', '着用者03'])
  assert.strictEqual(
    uniforms.document.querySelector('th[data-sort-list="uniforms-wearer"][data-sort-key="count"]').getAttribute('aria-sort'),
    'descending',
  )

  clickSort(uniforms.document, 'uniforms-wearer', 'name')
  await settle()
  assert.deepStrictEqual(leftNames().slice(0, 2), ['着用者01', '着用者02'])
  clickSort(uniforms.document, 'uniforms-wearer', 'status')
  await settle()
  const statuses = names(uniforms.document, '#rows .wearer-status')
  assert.ok(statuses.every((value) => value))
  uniforms.$('#next').click()
  await settle()
  const statusesPage2 = names(uniforms.document, '#rows .wearer-status')
  assert.strictEqual(statusesPage2[statusesPage2.length - 1], '')
  clickSort(uniforms.document, 'uniforms-wearer', 'status')
  await settle()
  uniforms.$('#next').click()
  await settle()
  const statusesDesc = names(uniforms.document, '#rows .wearer-status')
  assert.strictEqual(statusesDesc[statusesDesc.length - 1], '')

  uniforms.document.querySelector('#rows [data-select-wearer]').click()
  await settle()
  const loanBarcodes = () => [...uniforms.document.querySelectorAll('#uniforms-active tbody tr')].map((tr) => tr.children[1].textContent.replace('未返却', '').replace('返却済', '').trim())
  assert.deepStrictEqual(loanBarcodes(), ['BC-10', 'BC-9', 'BC-M', 'BC-EMPTY'])
  assert.ok(!uniforms.document.querySelector('#uniforms-active th:first-child').hasAttribute('data-sort-key'))
  assert.ok(!uniforms.document.querySelector('#uniforms-active th:last-child').hasAttribute('data-sort-key'))

  clickSort(uniforms.document, 'uniforms-loan', 'size')
  await settle()
  assert.deepStrictEqual(loanBarcodes(), ['BC-9', 'BC-10', 'BC-M', 'BC-EMPTY'])
  clickSort(uniforms.document, 'uniforms-loan', 'size')
  await settle()
  assert.deepStrictEqual(loanBarcodes(), ['BC-M', 'BC-10', 'BC-9', 'BC-EMPTY'])

  clickSort(uniforms.document, 'uniforms-loan', 'barcode')
  await settle()
  assert.deepStrictEqual(loanBarcodes(), ['BC-10', 'BC-9', 'BC-EMPTY', 'BC-M'])
  clickSort(uniforms.document, 'uniforms-loan', 'product')
  await settle()
  clickSort(uniforms.document, 'uniforms-loan', 'kind')
  await settle()
  const kinds = [...uniforms.document.querySelectorAll('#uniforms-active tbody tr')].map((tr) => tr.children[4].textContent.trim())
  assert.strictEqual(kinds[kinds.length - 1], '—')

  uniforms.document.querySelector('[data-uniform-status="unreturned"]').click()
  await settle()
  clickSort(uniforms.document, 'uniforms-loan', 'size')
  await settle()
  const unreturnedSizeDir = uniforms.document.querySelector('th[data-sort-list="uniforms-loan"][data-sort-key="size"]').getAttribute('aria-sort')
  if (unreturnedSizeDir !== 'ascending') {
    clickSort(uniforms.document, 'uniforms-loan', 'size')
    await settle()
  }
  assert.deepStrictEqual(loanBarcodes(), ['UN-L', 'UN-M'])
  clickSort(uniforms.document, 'uniforms-loan', 'size')
  await settle()
  assert.deepStrictEqual(loanBarcodes(), ['UN-M', 'UN-L'])

  uniforms.document.querySelector('[data-uniform-status="returned"]').click()
  await settle()
  clickSort(uniforms.document, 'uniforms-loan', 'barcode')
  await settle()
  assert.deepStrictEqual(loanBarcodes(), ['RET-A', 'RET-B'])

  const roster = await boot('/rental/wearers?customer_id=1')
  assert.strictEqual(roster.$('#error').textContent, '', roster.$('#error').textContent)
  await chooseDepartmentAll(roster)
  const rosterNames = () => names(roster.document, '#wearers-roster-rows .roster-name strong')
  assert.deepStrictEqual(rosterNames(), ['加藤', '鈴木', '伊藤', '青木'])
  assert.ok(!roster.document.querySelector('th.roster-product-group').hasAttribute('data-sort-key'))
  assert.ok(!roster.document.querySelector('th.roster-actions-head').hasAttribute('data-sort-key'))
  const codeLink = roster.document.querySelector('a.roster-product-code')
  assert.ok(codeLink)
  assert.ok(codeLink.getAttribute('href').includes('module=stock'))
  assert.ok(codeLink.getAttribute('href').includes('code=P1'))
  assert.strictEqual(codeLink.getAttribute('target'), '_blank')
  assert.ok(!codeLink.closest('th[data-sort-key]'))
  assert.deepStrictEqual(rosterNames(), ['加藤', '鈴木', '伊藤', '青木'])
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, false)

  clickSort(roster.document, 'roster', 'name')
  await settle()
  assert.deepStrictEqual(rosterNames(), ['青木', '伊藤', '加藤', '鈴木'])
  clickSort(roster.document, 'roster', 'name')
  await settle()
  assert.deepStrictEqual(rosterNames(), ['鈴木', '加藤', '伊藤', '青木'])

  clickSort(roster.document, 'roster', 'status')
  await settle()
  assert.strictEqual(rosterNames()[rosterNames().length - 1], '青木')
  clickSort(roster.document, 'roster', 'contracts')
  await settle()
  assert.strictEqual(rosterNames()[rosterNames().length - 1], '伊藤')

  clickSort(roster.document, 'roster', 'size:h:10')
  await settle()
  assert.deepStrictEqual(rosterNames(), ['鈴木', '加藤', '伊藤', '青木'])
  clickSort(roster.document, 'roster', 'count:h:10')
  await settle()
  assert.deepStrictEqual(rosterNames().slice(0, 3), ['伊藤', '加藤', '鈴木'])
  assert.strictEqual(rosterNames()[3], '青木')
  clickSort(roster.document, 'roster', 'count:h:10')
  await settle()
  assert.deepStrictEqual(rosterNames().slice(0, 3), ['鈴木', '加藤', '伊藤'])
  assert.strictEqual(rosterNames()[3], '青木')

  roster.$('#wearer-roster-excel').click()
  await settle()
  assert.ok(roster.state.xlsxCalls.length)
  assert.ok(!roster.state.xlsxCalls.at(-1).includes('sort'))
  assert.ok(roster.state.xlsxCalls.at(-1).includes('department=all'))

  roster.document.querySelector('[data-roster-wearer="21"]').click()
  await settle()
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, true)
  const dialogBarcodes = () => [...roster.document.querySelectorAll('#wearer-roster-dialog-loans tbody tr')].map((tr) => tr.children[0].textContent.replace('未返却', '').replace('返却済', '').trim())
  assert.deepStrictEqual(dialogBarcodes(), ['BC-10', 'BC-9', 'BC-M', 'BC-EMPTY'])
  clickSort(roster.document, 'roster-dialog', 'wash')
  await settle()
  assert.deepStrictEqual(dialogBarcodes(), ['BC-M', 'BC-EMPTY', 'BC-9', 'BC-10'])
  clickSort(roster.document, 'roster-dialog', 'wash')
  await settle()
  assert.deepStrictEqual(dialogBarcodes(), ['BC-10', 'BC-9', 'BC-EMPTY', 'BC-M'])
  clickSort(roster.document, 'roster-dialog', 'inseam')
  await settle()
  assert.deepStrictEqual(dialogBarcodes().slice(0, 2), ['BC-M', 'BC-10'])
  assert.ok(dialogBarcodes().slice(-2).includes('BC-9'))
  assert.ok(dialogBarcodes().slice(-2).includes('BC-EMPTY'))
  clickSort(roster.document, 'roster-dialog', 'issued')
  await settle()
  assert.deepStrictEqual(dialogBarcodes().slice(0, 3), ['BC-9', 'BC-M', 'BC-10'])
  assert.strictEqual(dialogBarcodes()[3], 'BC-EMPTY')
  clickSort(roster.document, 'roster-dialog', 'branch')
  await settle()
  assert.strictEqual(dialogBarcodes()[dialogBarcodes().length - 1], 'BC-9')
  clickSort(roster.document, 'roster-dialog', 'relabel')
  await settle()
  clickSort(roster.document, 'roster-dialog', 'size')
  await settle()
  assert.strictEqual(dialogBarcodes()[dialogBarcodes().length - 1], 'BC-EMPTY')

  roster.document.querySelector('[data-roster-status="returned"]').click()
  await settle()
  clickSort(roster.document, 'roster-dialog', 'returned')
  await settle()
  assert.deepStrictEqual(dialogBarcodes(), ['RET-A', 'RET-B'])
  clickSort(roster.document, 'roster-dialog', 'returned')
  await settle()
  assert.deepStrictEqual(dialogBarcodes(), ['RET-B', 'RET-A'])

  roster.document.querySelector('[data-roster-status="unreturned"]').click()
  await settle()
  clickSort(roster.document, 'roster-dialog', 'barcode')
  await settle()
  assert.deepStrictEqual(dialogBarcodes(), ['UN-L', 'UN-M'])

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
