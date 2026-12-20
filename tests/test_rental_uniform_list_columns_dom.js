'use strict'
/**
 * 着用者・制服一覧の列整理と詳細モーダル（jsdom・ダミーデータのみ）。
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
    contracts: [
      { id: 1, name: '夏契約', service_type: 'レンタル' },
      { id: 2, name: 'CL契約', service_type: 'CL' },
    ],
    contract_ids: [1, 2],
    loan_count: 2,
    version: 1,
  },
]
const loans = [
  {
    id: 70,
    unit_id: 700,
    barcode: 'BC-RENT',
    asset_code: 'RU-00000700',
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    inseam_cm: 72,
    wash_count: 0,
    branch_no: 'B1',
    relabel_needed: true,
    issued_snapshot: null,
    contract_id: 1,
    contract_name: '夏契約',
    contract_service_type: 'レンタル',
    contract_display_name: '作業ズボン',
    custom_item_key: '',
    custom_item_name: '',
    relation_type: '貸与',
    wearer_name: 'ダミー太郎',
    employee_code: 'E1',
    issued_date: '2026-01-15',
    returned_date: null,
    return_notes: '',
  },
  {
    id: 71,
    unit_id: 701,
    barcode: 'BC-CL',
    asset_code: 'RU-00000701',
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'LL',
    inseam_cm: '',
    wash_count: 3,
    branch_no: '',
    relabel_needed: false,
    issued_snapshot: { contract: { service_type: 'CL' }, unit: { ownership: '顧客所有' } },
    contract_id: 2,
    contract_name: 'CL契約',
    contract_service_type: '',
    contract_display_name: '作業ズボン',
    custom_item_key: '',
    custom_item_name: '',
    relation_type: '着用登録',
    wearer_name: 'ダミー太郎',
    employee_code: 'E1',
    issued_date: '2026-02-01',
    returned_date: null,
    return_notes: '',
  },
]
const loanDetails = {
  70: {
    ...loans[0],
    issued_snapshot: {
      wearer: { name: 'ダミー太郎', department: '営業部' },
      unit: { ownership: '自社所有' },
      contract: { name: '夏契約', service_type: 'レンタル', start_date: '2026-01-01', end_date: '' },
    },
  },
  71: {
    ...loans[1],
    contract_service_type: 'CL',
    issued_snapshot: {
      wearer: { name: 'ダミー太郎', department: '営業部' },
      unit: { ownership: '顧客所有' },
      contract: { name: 'CL契約', service_type: 'CL', start_date: '2026-01-01', end_date: '' },
    },
  },
}
const units = [
  {
    id: 800,
    customer_id: 1,
    asset_code: 'RU-00000800',
    barcode: 'UN-WAIT',
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    status: '待機',
    ownership: '自社所有',
    inseam_cm: '80',
    wash_count: 0,
    branch_no: 'U1',
    relabel_needed: false,
    notes: '待機メモ',
    acquired_date: '2026-01-01',
    version: 1,
    custom_item_key: '',
    custom_item_name: '',
    contract_display_name: '作業ズボン',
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
      if (entity === 'loans' && id) {
        const row = loanDetails[id]
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans') {
        return { ok: true, json: async () => ({ rows: loans, total: loans.length, page: 1, pageSize: 50 }) }
      }
      if (entity === 'units' && id) {
        const row = units.find((x) => String(x.id) === String(id))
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

async function boot() {
  const dom = new JSDOM(HTML, { url: 'http://local/rental/uniforms?customer_id=1', runScripts: 'outside-only' })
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

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261220_uniform_list_columns'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261220_idcode_unresolved_mark'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(!HTML_RAW.includes('20261220_idcode_empty_size_v2'))

  const unassignedHead = [...HTML_RAW.matchAll(/id="unassigned-panel"[\s\S]*?<thead>([\s\S]*?)<\/thead>/g)]
  assert.ok(unassignedHead.length)
  assert.ok(!unassignedHead[0][1].includes('管理番号'))
  assert.ok(!unassignedHead[0][1].includes('所有区分'))
  assert.ok(unassignedHead[0][1].includes('バーコード'))

  const { $, document } = await boot()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)

  const unassignedTable = $('#unassigned-panel table')
  assert.deepStrictEqual(headersOf(unassignedTable), ['', 'バーコード', '商品', 'サイズ', ''])
  const unassignedText = $('#unassigned-rows').textContent
  assert.ok(unassignedText.includes('UN-WAIT'), unassignedText)
  assert.ok(unassignedText.includes('洗濯 0'), unassignedText)
  assert.ok(unassignedText.includes('枝番 U1'), unassignedText)
  assert.ok(!unassignedText.includes('RU-00000800'), unassignedText)
  assert.ok(!unassignedText.includes('自社所有'), unassignedText)
  assert.ok($('#unassigned-rows [data-detail-unit="800"]'))
  assert.ok($('#unassigned-rows [data-print-unit="800"]'))
  assert.ok($('#unassigned-rows').innerHTML.includes('ラベル印刷'))

  document.querySelector('[data-select-wearer="7"]').click()
  await settle()

  const activeTable = $('#uniforms-active table')
  assert.ok(activeTable)
  assert.deepStrictEqual(headersOf(activeTable), ['', 'バーコード', '商品', 'サイズ', '区分', ''])
  const activeText = $('#uniforms-active').textContent
  assert.ok(activeText.includes('BC-RENT'), activeText)
  assert.ok(activeText.includes('BC-CL'), activeText)
  assert.ok(activeText.includes('レンタル'), activeText)
  assert.ok(activeText.includes('CL'), activeText)
  assert.ok(activeText.includes('洗濯 0'), activeText)
  assert.ok(activeText.includes('洗濯 3'), activeText)
  assert.ok(activeText.includes('ラベル替え'), activeText)
  assert.ok(activeText.includes('枝番 B1'), activeText)
  assert.ok(activeText.includes('股下 72cm'), activeText)
  assert.ok(activeText.includes('在庫にないサイズ'), activeText)
  assert.ok(!activeText.includes('RU-00000700'), activeText)
  assert.ok(!activeText.includes('RU-00000701'), activeText)
  assert.ok(!activeText.includes('自社所有'), activeText)
  assert.ok(!activeText.includes('顧客所有'), activeText)
  assert.ok(!activeText.includes('2026-01-15'), activeText)
  assert.ok(!activeText.includes('2026-02-01'), activeText)
  assert.ok(!headersOf(activeTable).includes('管理番号'))
  assert.ok(!headersOf(activeTable).includes('所有区分'))
  assert.ok(!headersOf(activeTable).includes('開始日'))
  assert.ok($('#uniforms-active [data-detail-loan="70"]'))
  assert.ok($('#uniforms-active [data-return-loan="70"]'))
  assert.ok($('#uniforms-active [data-return-loan="71"]'))
  assert.strictEqual($('#uniforms-active [data-return-loan="70"]').textContent, '返却')
  assert.strictEqual($('#uniforms-active [data-return-loan="71"]').textContent, '着用解除')
  assert.ok($('#uniforms-active [data-print-unit="700"]'))
  assert.ok($('#unassigned-rows [data-assign-unit="800"]'))

  $('#uniforms-active [data-detail-loan="70"]').click()
  await settle()
  assert.strictEqual($('#detail').open, true)
  const rentDetail = $('#detail-body').textContent
  assert.ok(rentDetail.includes('BC-RENT'), rentDetail)
  assert.ok(rentDetail.includes('RU-00000700'), rentDetail)
  assert.ok(rentDetail.includes('ダミー顧客甲'), rentDetail)
  assert.ok(rentDetail.includes('ダミー太郎'), rentDetail)
  assert.ok(rentDetail.includes('開始日'), rentDetail)
  assert.ok(rentDetail.includes('2026-01-15'), rentDetail)
  assert.ok(rentDetail.includes('所有区分'), rentDetail)
  assert.ok(rentDetail.includes('自社所有'), rentDetail)
  assert.ok(rentDetail.includes('区分'), rentDetail)
  assert.ok(rentDetail.includes('レンタル'), rentDetail)
  assert.ok(rentDetail.includes('登録区分'), rentDetail)
  assert.ok(rentDetail.includes('貸与'), rentDetail)
  assert.ok(rentDetail.includes('洗濯回数'), rentDetail)
  assert.ok(rentDetail.includes('0'), rentDetail)
  assert.ok(rentDetail.includes('商品枝番号'), rentDetail)
  assert.ok(rentDetail.includes('B1'), rentDetail)
  assert.ok(rentDetail.includes('ラベル替え'), rentDetail)
  assert.ok(rentDetail.includes('あり'), rentDetail)
  assert.ok(rentDetail.includes('登録時の情報'), rentDetail)
  assert.ok(rentDetail.includes('適用契約'), rentDetail)
  assert.ok(rentDetail.includes('夏契約'), rentDetail)
  $('#detail-close').click()
  await settle()

  $('#uniforms-active [data-detail-loan="71"]').click()
  await settle()
  const clDetail = $('#detail-body').textContent
  assert.ok(clDetail.includes('CL'), clDetail)
  assert.ok(clDetail.includes('着用登録'), clDetail)
  assert.ok(clDetail.includes('顧客所有'), clDetail)
  assert.ok(clDetail.includes('在庫にないサイズ'), clDetail)
  assert.ok(clDetail.includes('2026-02-01'), clDetail)
  $('#detail-close').click()
  await settle()

  $('#unassigned-rows [data-detail-unit="800"]').click()
  await settle()
  assert.strictEqual($('#detail').open, true)
  assert.ok($('#detail-title').textContent.includes('詳細'))
  const unitDetail = $('#detail-body').textContent
  assert.ok(unitDetail.includes('UN-WAIT'), unitDetail)
  assert.ok(unitDetail.includes('RU-00000800'), unitDetail)
  assert.ok(unitDetail.includes('自社所有'), unitDetail)
  assert.ok(unitDetail.includes('待機'), unitDetail)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
