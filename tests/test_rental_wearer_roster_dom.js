'use strict'
/**
 * バーコード発行／着用者一覧のタブとサイズ表・ポップアップ（jsdom・ダミー応答のみ）。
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
const products = [{ id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M', 'L'] }]
const handles = [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }]
const wearer = {
  id: 7,
  customer_id: 1,
  name: 'ダミー太郎',
  employee_code: 'E1',
  staff_code: 'S001',
  kana: 'ダミータロウ',
  department: '営業部',
  status: '在籍',
  site_id: 'site-a',
  notes: '特記メモ',
  joined_date: '2024-04-01',
  service_start_date: '2024-04-15',
  left_date: '',
  size_notes: '白衣M',
  name_label: 'ダミー太郎',
  barcode_color: '青',
  name_color: '黒',
  effective_barcode_color: '青',
  effective_barcode_color_source: '個人',
  effective_name_color: '黒',
  effective_name_color_source: '個人',
  contracts: [
    { id: 1, name: '夏契約', service_type: 'レンタル' },
    { id: 2, name: '冬契約', service_type: 'リース' },
  ],
  contract_ids: [1, 2],
  loan_count: 2,
  version: 1,
}
const loans = [
  {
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
    branch_no: 'B1',
    relabel_needed: true,
    unreturned: 0,
    unit_status: '貸与中',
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
    barcode: 'BC-UNRET',
    asset_code: 'RU-00000701',
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'L',
    inseam_cm: null,
    wash_count: 4,
    branch_no: '',
    relabel_needed: false,
    unreturned: 1,
    unit_status: '貸与中',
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
    issued_date: '2026-01-20',
    returned_date: null,
    return_notes: '',
  },
  {
    id: 72,
    unit_id: 702,
    barcode: 'BC-RET',
    asset_code: 'RU-00000702',
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    inseam_cm: 70,
    wash_count: 1,
    branch_no: '',
    relabel_needed: false,
    unreturned: 0,
    unit_status: '待機',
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
    issued_date: '2025-12-01',
    returned_date: '2026-01-10',
    return_notes: '',
  },
]
const rosterPayload = {
  rows: [{
    id: 7,
    staff_code: 'S001',
    employee_code: 'E1',
    name: 'ダミー太郎',
    kana: 'ダミータロウ',
    status: '在籍',
    site_id: 'site-a',
    department: '営業部',
    notes: '特記メモ',
    contracts: [
      { id: 1, name: '夏契約', service_type: 'レンタル' },
      { id: 2, name: '冬契約', service_type: 'リース' },
    ],
    unreturned_count: 1,
    items: [{
      key: 'h:10',
      name: '作業ズボン',
      sizes: [{ size: 'L', count: 1 }, { size: 'M', count: 2 }],
      count: 3,
      size_label: 'L(1), M(2)',
    }],
  }, {
    id: 8,
    staff_code: 'S002',
    employee_code: 'E2',
    name: 'ダミー花子',
    kana: '',
    status: '在籍',
    site_id: 'site-a',
    department: '',
    notes: '',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    unreturned_count: 0,
    items: [],
  }],
  total: 2,
  products: [
    { key: 'h:10', name: '作業ズボン' },
    { key: 'h:11', name: '作業白衣' },
  ],
  departments: ['営業部'],
  department_unassigned_count: 1,
  site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
}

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
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push(u)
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
      return { ok: true, json: async () => rosterPayload }
    }
    if (u.startsWith('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      if (entity === 'wearers' && q.get('id')) {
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

async function boot(search, { canWrite = true } = {}) {
  const state = { calls: [], rosterCalls: [], xlsxCalls: [], canWrite }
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
  const applyUrl = (url) => {
    dom.reconfigure({ url: new URL(url, 'http://local').href })
  }
  window.history.replaceState = (_a, _b, url) => applyUrl(url)
  window.history.pushState = (_a, _b, url) => applyUrl(url)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('hidden>バーコード発行</a>'))
  assert.ok(HTML_RAW.includes('>着用者一覧</a>'))
  assert.ok(HTML_RAW.includes('data-tab="wearers_roster"'))
  assert.ok(HTML_RAW.includes('id="wearer-roster-fees-excel"'))
  assert.ok(HTML_RAW.includes('料金付きExcel出力'))
  assert.ok(/id="wearer-roster-fees-excel"[^>]*hidden/.test(HTML_RAW))
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270101_exchange_pending_btn'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270101_exchange_pending_btn'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(CSS.includes('position:sticky'))
  assert.ok(CSS.includes('right:0'))
  assert.ok(CSS.includes('th.roster-actions-head'))
  assert.ok(CSS.includes('td.roster-actions'))
  assert.ok(CSS.includes('#wearers-roster-rows tr[data-roster-wearer]:hover td.roster-actions'))
  assert.ok(!CSS.includes('#wearers-roster-rows tr[data-roster-wearer]:focus{outline:2px solid #287050'))
  assert.ok(CSS.includes('#wearers-roster-rows tr[data-roster-wearer]:focus td{box-shadow:inset 0 2px 0 #287050,inset 0 -2px 0 #287050}'))
  assert.ok(CSS.includes('#wearers-roster-rows tr[data-roster-wearer]:focus td:first-child{box-shadow:inset 2px 0 0 #287050,inset 0 2px 0 #287050,inset 0 -2px 0 #287050}'))
  assert.ok(CSS.includes('#wearers-roster-rows tr[data-roster-wearer]:focus td.roster-actions{box-shadow:inset -2px 0 0 #287050,inset 0 2px 0 #287050,inset 0 -2px 0 #287050,-4px 0 8px -4px rgba(0,0,0,.12)}'))
  assert.ok(CSS.includes('#wearers-roster-rows tr[data-roster-wearer]:hover{background:#e7f3ea}'))
  assert.ok(CSS.includes('#wearers-roster-rows tr[data-roster-wearer]:hover td{background:#e7f3ea}'))
  assert.ok(CSS.includes('#wearers-roster-rows tr[data-roster-wearer]:hover td.roster-actions{background:#e7f3ea}'))
  assert.ok(CSS.includes('td.roster-actions{position:sticky;right:0;z-index:2;border-left:2px solid #c9d8cf;box-shadow:-4px 0 8px -4px rgba(0,0,0,.12)}'))
  assert.ok(CSS.includes('#rows tr[data-select-wearer]:focus{outline:2px solid #287050;outline-offset:-2px}'))

  const uniforms = await boot('/rental/uniforms?embed=1&customer_id=1')
  assert.strictEqual(uniforms.$('.rental-menu [data-tab="uniforms"]').hidden, true)
  assert.strictEqual(uniforms.$('.rental-menu [data-tab="uniforms"]').textContent, 'バーコード発行')
  assert.strictEqual(uniforms.$('.rental-menu [data-tab="wearers_roster"]').textContent, '着用者一覧')
  assert.strictEqual(uniforms.$('h1').textContent, 'バーコード発行')
  assert.strictEqual(uniforms.$('#wearer-roster-excel').hidden, true)
  assert.strictEqual(uniforms.$('#wearer-roster-fees-excel').hidden, true)
  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  const activeText = uniforms.$('#uniforms-active').textContent
  assert.ok(activeText.includes('BC-IN'), activeText)
  assert.ok(!activeText.includes('洗濯 0'), activeText)
  assert.ok(!activeText.includes('洗濯 4'), activeText)
  assert.ok(activeText.includes('ラベル替え'), activeText)
  assert.ok(activeText.includes('枝番 B1'), activeText)
  uniforms.$('#uniforms-active [data-detail-loan="70"]').click()
  await settle()
  assert.ok(uniforms.$('#detail-body').textContent.includes('洗濯回数'))

  const roster = await boot('/rental/wearers?customer_id=1')
  const { $, document, state } = roster
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  assert.strictEqual(document.title, '着用者一覧 | 指示書デスク')
  assert.strictEqual($('h1').textContent, '着用者一覧')
  assert.ok($('.rental-menu [data-tab="wearers_roster"]').classList.contains('active'))
  assert.strictEqual($('#wearers-roster-panel').hidden, false)
  assert.strictEqual($('#wearer-roster-excel').hidden, false)
  assert.strictEqual($('#wearer-roster-fees-excel').hidden, false)
  assert.strictEqual($('#wearer-roster-fees-excel').textContent, '料金付きExcel出力')
  assert.ok($('#wearer-roster-excel').compareDocumentPosition($('#wearer-roster-fees-excel')) & roster.window.Node.DOCUMENT_POSITION_FOLLOWING)
  assert.strictEqual($('#wearer-contract-sync'), null)
  const downloads = []
  const origCreate = document.createElement.bind(document)
  document.createElement = (tag) => {
    const el = origCreate(tag)
    if (String(tag).toLowerCase() === 'a') {
      el.click = () => { downloads.push(el.download) }
    }
    return el
  }
  $('#wearer-roster-excel').click()
  await settle()
  assert.ok(state.xlsxCalls.length >= 1)
  const plainXlsx = state.xlsxCalls.at(-1)
  assert.ok(plainXlsx.includes('customer_id=1'), plainXlsx)
  assert.ok(!plainXlsx.includes('include_fees'), plainXlsx)
  assert.strictEqual(downloads.at(-1), 'ダミー顧客甲_着用者一覧.xlsx')
  $('#wearer-roster-fees-excel').click()
  await settle()
  const feesXlsx = state.xlsxCalls.at(-1)
  assert.ok(feesXlsx.includes('include_fees=1'), feesXlsx)
  assert.ok(feesXlsx.includes('customer_id=1'), feesXlsx)
  assert.ok(feesXlsx.includes('site_id='), feesXlsx)
  assert.ok(feesXlsx.includes('department='), feesXlsx)
  assert.strictEqual(downloads.at(-1), 'ダミー顧客甲_着用者一覧_料金付き.xlsx')
  document.createElement = origCreate
  assert.ok(state.rosterCalls.length >= 1)
  const headerRows = [...document.querySelectorAll('#wearers-roster-head tr')]
  assert.strictEqual(headerRows.length, 2)
  const topHead = [...headerRows[0].querySelectorAll('th')]
  assert.deepStrictEqual(topHead.map((th) => th.textContent), ['', '名前', '在籍状態', '利用契約', '作業ズボン', '作業白衣', '操作'])
  assert.ok(topHead[0].classList.contains('roster-check-head'))
  assert.ok(!topHead[0].querySelector('input'))
  assert.strictEqual(topHead[0].rowSpan, 2)
  assert.strictEqual(topHead[1].rowSpan, 2)
  assert.strictEqual(topHead[2].rowSpan, 2)
  assert.strictEqual(topHead[3].rowSpan, 2)
  assert.strictEqual(topHead[4].colSpan, 2)
  assert.ok(topHead[4].classList.contains('roster-product-group'))
  assert.strictEqual(topHead[5].colSpan, 2)
  assert.ok(topHead[5].classList.contains('roster-product-group'))
  assert.ok(topHead[5].classList.contains('product-group-alt'))
  assert.strictEqual(topHead[6].rowSpan, 2)
  assert.ok(topHead[6].classList.contains('roster-actions-head'))
  const subHead = [...headerRows[1].querySelectorAll('th')]
  assert.deepStrictEqual(subHead.map((th) => th.textContent), ['サイズ', '枚数', 'サイズ', '枚数'])
  assert.ok(subHead[0].classList.contains('roster-subhead'))
  assert.ok(subHead[0].classList.contains('roster-size-col'))
  assert.ok(subHead[1].classList.contains('roster-count-col'))
  assert.ok(subHead[2].classList.contains('product-group-alt'))
  assert.ok(subHead[3].classList.contains('product-group-alt'))
  const headText = $('#wearers-roster-head').textContent
  assert.ok(!headText.includes('（サイズ）'), headText)
  const head = [...document.querySelectorAll('#wearers-roster-head th')].map((th) => th.textContent)
  const actionHead = document.querySelector('#wearers-roster-head th.roster-actions-head')
  assert.ok(actionHead)
  assert.strictEqual(actionHead.textContent, '操作')
  assert.ok(!head.includes('社員番号'))
  assert.ok(!head.includes('部署'))
  const row = document.querySelector('[data-roster-wearer="7"]')
  const nameCell = row.querySelector('td.roster-name')
  const deptEl = nameCell.querySelector('.roster-dept')
  assert.ok(deptEl)
  assert.strictEqual(deptEl.textContent, '営業部')
  assert.strictEqual(nameCell.querySelector('strong').textContent, 'ダミー太郎')
  assert.ok(deptEl.compareDocumentPosition(nameCell.querySelector('strong')) & roster.window.Node.DOCUMENT_POSITION_FOLLOWING)
  const noDeptRow = document.querySelector('[data-roster-wearer="8"]')
  assert.ok(noDeptRow)
  assert.ok(!noDeptRow.querySelector('.roster-dept'))
  assert.strictEqual(noDeptRow.querySelector('td.roster-name strong').textContent, 'ダミー花子')
  assert.ok(row.querySelector('td.roster-size-col'))
  assert.ok(row.querySelector('td.roster-count-col'))
  const rowText = $('#wearers-roster-rows').textContent
  assert.ok(!rowText.includes('S001'), rowText)
  assert.ok(rowText.includes('ダミー太郎'), rowText)
  assert.ok(rowText.includes('ダミータロウ'), rowText)
  assert.ok(rowText.includes('未返却 1'), rowText)
  assert.ok(rowText.includes('L(1), M(2)'), rowText)
  assert.ok(rowText.includes('3'), rowText)
  const contractLines = [...row.querySelectorAll('.roster-contract-line')].map((el) => el.textContent)
  assert.deepStrictEqual(contractLines, ['夏契約（レンタル）', '冬契約（リース）'])
  assert.ok(!row.querySelector('.roster-contracts').textContent.includes('、'))
  assert.strictEqual(row.querySelector('[data-roster-detail="7"]').textContent, '詳細')
  assert.strictEqual(row.querySelector('[data-roster-ops="7"]').textContent, '操作')
  assert.ok(!row.querySelector('[data-edit-wearer]'))
  assert.ok(!row.querySelector('[data-leave-wearer]'))
  assert.ok(!row.querySelector('[data-transfer-wearer]'))
  const actionCell = row.querySelector('td.roster-actions')
  assert.ok(actionCell)
  assert.strictEqual(row.lastElementChild, actionCell)

  row.querySelector('[data-roster-detail="7"]').click()
  await settle()
  assert.strictEqual($('#wearer-roster-dialog').open, false)
  assert.strictEqual($('#wearer-roster-detail-dialog').open, true)
  const detailText = $('#wearer-roster-detail-body').textContent
  assert.ok(detailText.includes('ダミー太郎'), detailText)
  assert.ok(detailText.includes('ダミータロウ'), detailText)
  assert.ok(detailText.includes('S001'), detailText)
  assert.ok(detailText.includes('E1'), detailText)
  assert.ok(detailText.includes('本店'), detailText)
  assert.ok(detailText.includes('営業部'), detailText)
  assert.ok(detailText.includes('在籍'), detailText)
  assert.ok(detailText.includes('青'), detailText)
  assert.ok(detailText.includes('黒'), detailText)
  assert.ok(detailText.includes('2024-04-01'), detailText)
  assert.ok(detailText.includes('2024-04-15'), detailText)
  assert.ok(detailText.includes('白衣M'), detailText)
  assert.ok(detailText.includes('特記メモ'), detailText)
  const detailContracts = [...document.querySelectorAll('#wearer-roster-detail-body .roster-contract-line')].map((el) => el.textContent)
  assert.deepStrictEqual(detailContracts, ['夏契約（レンタル）', '冬契約（リース）'])
  $('#wearer-roster-detail-close').click()
  await settle()

  row.querySelector('[data-roster-ops="7"]').click()
  await settle()
  assert.strictEqual($('#wearer-roster-dialog').open, false)
  const opsMenu = document.querySelector('#roster-ops-menu')
  assert.ok(opsMenu && !opsMenu.hidden)
  const opsLabels = [...opsMenu.querySelectorAll('button')].map((btn) => btn.textContent)
  assert.deepStrictEqual(opsLabels, ['編集', '退社', '異動'])
  opsMenu.querySelector('[data-edit-wearer="7"]').click()
  await settle()
  assert.strictEqual($('#wearer-roster-dialog').open, false)
  assert.strictEqual($('#editor').open, true)
  assert.strictEqual($('#editor-title').textContent, '着用者を編集')
  $('#editor-close').click()
  await settle()

  document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  assert.strictEqual($('#wearer-roster-dialog').open, true)
  const dialog = $('#wearer-roster-dialog')
  const title = $('#wearer-roster-dialog-title')
  const tabsEl = $('#wearer-roster-status-tabs')
  const loansEl = $('#wearer-roster-dialog-loans')
  assert.ok(title.compareDocumentPosition(tabsEl) & roster.window.Node.DOCUMENT_POSITION_FOLLOWING)
  assert.ok(tabsEl.compareDocumentPosition(loansEl) & roster.window.Node.DOCUMENT_POSITION_FOLLOWING)
  assert.ok(!dialog.querySelector('[data-edit-wearer]'))
  assert.ok(!dialog.textContent.includes('着用者を編集'))
  assert.ok(!$('#wearer-roster-dialog-info'))
  const loanText = $('#wearer-roster-dialog-loans').textContent
  assert.ok(loanText.includes('BC-IN'), loanText)
  assert.ok(loanText.includes('作業ズボン'), loanText)
  assert.ok(!loanText.includes('P1 /'), loanText)
  assert.ok(!loanText.includes('/ 紺 /'), loanText)
  assert.ok(!loanText.includes('加工なし'), loanText)
  const dialogHeads = [...document.querySelectorAll('#wearer-roster-dialog-loans thead th')].map((th) => th.textContent)
  assert.ok(dialogHeads.includes('洗濯回数'), dialogHeads.join(','))
  const washIndex = dialogHeads.indexOf('洗濯回数')
  const inUseRow = document.querySelector('#wearer-roster-dialog-loans tbody tr')
  assert.ok(inUseRow)
  assert.strictEqual(inUseRow.children[washIndex].textContent, '0')
  assert.ok(loanText.includes('0'), loanText)
  assert.ok(!loanText.includes('BC-UNRET'), loanText)
  assert.ok($('#wearer-roster-status-tabs').textContent.includes('使用中（1）'))
  assert.ok($('#wearer-roster-status-tabs').textContent.includes('未返却（1）'))
  assert.ok($('#wearer-roster-status-tabs').textContent.includes('返却済（1）'))

  $('#wearer-roster-status-tabs [data-roster-status="unreturned"]').click()
  await settle()
  const unret = $('#wearer-roster-dialog-loans').textContent
  assert.ok(unret.includes('BC-UNRET'), unret)
  assert.ok(unret.includes('未返却'), unret)
  assert.ok(unret.includes('4'), unret)
  assert.ok(!unret.includes('BC-IN'), unret)

  $('#wearer-roster-status-tabs [data-roster-status="returned"]').click()
  await settle()
  const returned = $('#wearer-roster-dialog-loans').textContent
  assert.ok(returned.includes('BC-RET'), returned)
  assert.ok(returned.includes('返却済'), returned)
  assert.ok(returned.includes('2026-01-10'), returned)

  const readonly = await boot('/rental/wearers?customer_id=1', { canWrite: false })
  const readonlyRow = readonly.document.querySelector('[data-roster-wearer="7"]')
  assert.ok(readonlyRow.querySelector('[data-roster-detail="7"]'))
  assert.ok(!readonlyRow.querySelector('[data-roster-ops]'))
  assert.ok(!readonlyRow.querySelector('[data-edit-wearer]'))
  assert.strictEqual(readonly.$('#wearer-contract-sync'), null)
  assert.strictEqual(readonly.$('#wearer-roster-fees-excel').hidden, false)
  readonly.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  assert.ok(!readonly.$('#wearer-roster-dialog [data-edit-wearer]'))
  assert.ok(!readonly.$('#wearer-roster-dialog').textContent.includes('着用者を編集'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
