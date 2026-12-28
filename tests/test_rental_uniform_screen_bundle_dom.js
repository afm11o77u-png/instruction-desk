'use strict'
/**
 * 着用者一覧の操作メニュー、所有区分非表示、貸与詳細の備考と異動記録（jsdom・ダミーデータのみ）。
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
const sites = [
  { id: 'site-a', customer_id: 1, name: '本店' },
  { id: 'site-b', customer_id: 1, name: '札幌店' },
]
const products = [{ id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M'] }]
const handles = [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }]
const contracts = [{
  id: 1,
  customer_id: 1,
  name: '夏契約',
  service_type: 'レンタル',
  kind: '個人レンタル',
  start_date: '2026-01-01',
  end_date: '',
  active: 1,
  default_ownership: '自社所有',
  notes: '',
  lines: [{ customer_product_id: 10, quantity: 1 }],
  version: 1,
}]

function wearer(overrides) {
  return Object.assign({
    id: 7,
    customer_id: 1,
    name: 'ダミー太郎',
    employee_code: 'E1',
    staff_code: 'S001',
    kana: 'ダミータロウ',
    department: '営業部',
    status: '在籍',
    site_id: 'site-a',
    notes: '着用者メモ甲',
    joined_date: '2024-04-01',
    service_start_date: '2024-04-15',
    left_date: '',
    size_notes: '',
    name_label: 'ダミー太郎',
    barcode_color: '',
    name_color: '',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 1,
    version: 1,
    unreturned_count: 0,
    items: [],
  }, overrides)
}

const wearers = [
  wearer(),
  wearer({ id: 8, name: 'ダミー花子', employee_code: 'E2', staff_code: 'S002', kana: '', notes: '着用者メモ乙' }),
  wearer({ id: 9, name: 'ダミー次郎', employee_code: 'E3', staff_code: 'S003', status: '退職', left_date: '2026-12-01' }),
]

const loans = [{
  id: 70,
  unit_id: 700,
  barcode: 'BC-IN',
  asset_code: 'RU-00000700',
  customer_id: 1,
  customer_product_id: 10,
  product_id: 1,
  size: 'M',
  inseam_cm: 72,
  wash_count: 0,
  branch_no: '',
  relabel_needed: false,
  unreturned: 0,
  unit_status: '貸与中',
  issued_snapshot: {
    wearer: { name: 'ダミー太郎' },
    unit: { ownership: '自社所有' },
    contract: { name: '夏契約', service_type: 'レンタル' },
  },
  contract_id: 1,
  contract_name: '夏契約',
  contract_service_type: 'レンタル',
  contract_display_name: '作業ズボン',
  custom_item_key: '',
  custom_item_name: '',
  relation_type: '貸与',
  wearer_id: 7,
  wearer_name: 'ダミー太郎',
  wearer_notes: '着用者メモ甲',
  employee_code: 'E1',
  issued_date: '2026-01-15',
  returned_date: null,
  return_notes: '返却メモは出さない',
  transfer_records: [
    { kind: 'wearer', transfer_date: '2021-12-01', from_site_name: '本店', to_site_name: '札幌店' },
    {
      kind: 'unit',
      transfer_date: '2022-12-01',
      from_wearer_name: 'ダミー太郎',
      to_wearer_name: 'ダミー花子',
      from_site_name: '札幌店',
      to_site_name: '旭川店',
    },
  ],
  version: 1,
}]

const units = [{
  id: 700,
  customer_id: 1,
  asset_code: 'RU-00000700',
  barcode: 'BC-IN',
  customer_product_id: 10,
  product_id: 1,
  size: 'M',
  status: '待機',
  ownership: '未確認',
  notes: '個体備考',
  version: 1,
}]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 20; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function makeFetch(state) {
  return async (url, options = {}) => {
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
          canWrite: state.canWrite !== false,
          canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      return {
        ok: true,
        json: async () => ({
          rows: wearers,
          total: wearers.length,
          products: [{ key: 'h:10', name: '作業ズボン' }],
          departments: ['営業部'],
          department_unassigned_count: 0,
          site_counts: { sites: [{ site_id: 'site-a', active: wearers.length }], unassigned: 0 },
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
      if (entity === 'loans' && id) {
        const row = loans.find((item) => String(item.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans') {
        return { ok: true, json: async () => ({ rows: loans, total: loans.length, page: 1, pageSize: 500 }) }
      }
      if (entity === 'units' && id) {
        const row = units.find((item) => String(item.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'units') {
        return { ok: true, json: async () => ({ rows: units, total: units.length, page: 1, pageSize: 50 }) }
      }
      if (entity === 'contracts' && id) {
        const row = contracts.find((item) => String(item.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'contracts') {
        return { ok: true, json: async () => ({ rows: contracts, total: contracts.length, page: 1, pageSize: 50 }) }
      }
      if (entity === 'events') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    if (u.includes('/api/rental/idcode')) {
      return { ok: true, json: async () => ({ total: 0, rows: [] }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, { canWrite = true } = {}) {
  const state = { canWrite }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261229_roster_dialog_product_name'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261227_qty_site_inseam_merged'))
  assert.ok(!HTML_RAW.includes('所有区分'))
  assert.ok(!APP.includes('所有区分'))
  assert.ok(CSS.includes('.roster-ops-menu{position:fixed'))

  const roster = await boot('/rental/wearers?customer_id=1')
  const row7 = roster.document.querySelector('[data-roster-wearer="7"]')
  const row8 = roster.document.querySelector('[data-roster-wearer="8"]')
  const row9 = roster.document.querySelector('[data-roster-wearer="9"]')
  assert.strictEqual(row7.querySelector('[data-roster-detail="7"]').textContent, '詳細')
  assert.strictEqual(row7.querySelector('[data-roster-ops="7"]').textContent, '操作')
  assert.ok(!row7.querySelector('[data-edit-wearer]'))
  assert.ok(!row7.querySelector('[data-leave-wearer]'))
  assert.ok(!row7.querySelector('[data-transfer-wearer]'))

  row7.querySelector('[data-roster-ops="7"]').click()
  await settle()
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, false)
  let menu = roster.document.querySelector('#roster-ops-menu')
  assert.ok(menu && !menu.hidden)
  assert.strictEqual(menu.parentElement, roster.document.body)
  assert.strictEqual(menu.style.position, 'fixed')
  assert.deepStrictEqual([...menu.querySelectorAll('button')].map((btn) => btn.textContent), ['編集', '退社', '異動'])

  row7.querySelector('[data-roster-ops="7"]').click()
  await settle()
  menu = roster.document.querySelector('#roster-ops-menu')
  assert.ok(!menu || menu.hidden)

  row7.querySelector('[data-roster-ops="7"]').click()
  await settle()
  row8.querySelector('[data-roster-ops="8"]').click()
  await settle()
  menu = roster.document.querySelector('#roster-ops-menu')
  assert.ok(menu && !menu.hidden)
  assert.ok(menu.querySelector('[data-edit-wearer="8"]'))
  assert.ok(!menu.querySelector('[data-edit-wearer="7"]'))

  roster.document.body.click()
  await settle()
  menu = roster.document.querySelector('#roster-ops-menu')
  assert.ok(!menu || menu.hidden)

  row7.querySelector('[data-roster-ops="7"]').click()
  await settle()
  roster.document.querySelector('#roster-ops-menu [data-leave-wearer="7"]').click()
  await settle()
  assert.strictEqual(roster.$('#wearer-leave-dialog').open, true)
  assert.ok(!roster.document.querySelector('#roster-ops-menu') || roster.document.querySelector('#roster-ops-menu').hidden)
  roster.$('#wearer-leave-dismiss').click()
  await settle()

  row7.querySelector('[data-roster-ops="7"]').click()
  await settle()
  roster.document.querySelector('#roster-ops-menu [data-transfer-wearer="7"]').click()
  await settle()
  assert.strictEqual(roster.$('#wearer-transfer-dialog').open, true)
  roster.$('#wearer-transfer-dismiss').click()
  await settle()

  row9.querySelector('[data-roster-ops="9"]').click()
  await settle()
  menu = roster.document.querySelector('#roster-ops-menu')
  assert.deepStrictEqual([...menu.querySelectorAll('button')].map((btn) => btn.textContent), ['編集'])

  const readonly = await boot('/rental/wearers?customer_id=1', { canWrite: false })
  const readonlyRow = readonly.document.querySelector('[data-roster-wearer="7"]')
  assert.ok(readonlyRow.querySelector('[data-roster-detail="7"]'))
  assert.ok(!readonlyRow.querySelector('[data-roster-ops]'))

  const uniforms = await boot('/rental/uniforms?customer_id=1')
  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  uniforms.$('#uniforms-active [data-detail-loan="70"]').click()
  await settle()
  const detail = uniforms.$('#detail-body').textContent
  assert.ok(!detail.includes('所有区分'), detail)
  assert.ok(!detail.includes('自社所有'), detail)
  assert.ok(!detail.includes('登録時の情報'), detail)
  assert.ok(!detail.includes('返却メモ'), detail)
  assert.ok(!detail.includes('返却メモは出さない'), detail)
  assert.ok(detail.includes('備考'), detail)
  assert.ok(detail.includes('着用者メモ甲'), detail)
  assert.ok(detail.includes('異動の記録'), detail)
  assert.ok(detail.includes('2021/12/1 本店 → 札幌店'), detail)
  assert.ok(detail.includes('ダミー太郎（札幌店） → ダミー花子（旭川店）'), detail)
  uniforms.$('#detail-close').click()
  await settle()

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
