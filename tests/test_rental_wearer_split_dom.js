'use strict'
/**
 * 着用者・制服の左右2分割と行クリック切替（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const CSS = fs.readFileSync(path.join(ROOT, 'rental_management/style.css'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [{ id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' }]
const sites = [{ id: 'site-a', customer_id: 1, name: '本店' }]
const wearers = [
  {
    id: 7,
    customer_id: 1,
    name: 'ダミー太郎',
    employee_code: 'E1',
    staff_code: 'S1',
    kana: '',
    department: '営業部',
    status: '在籍',
    site_id: 'site-a',
    notes: '',
    size_notes: '',
    effective_barcode_color: '',
    effective_barcode_color_source: '未設定',
    effective_name_color: '',
    effective_name_color_source: '未設定',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル', customer_product_ids: [] }],
    contract_ids: [1],
    loan_count: 3,
    version: 1,
  },
  {
    id: 8,
    customer_id: 1,
    name: 'ダミー次郎',
    employee_code: 'E2',
    staff_code: '',
    kana: '',
    department: '総務部',
    status: '退職',
    site_id: 'site-a',
    notes: '',
    size_notes: '',
    effective_barcode_color: '',
    effective_barcode_color_source: '未設定',
    effective_name_color: '',
    effective_name_color_source: '未設定',
    contracts: [{ id: 2, name: '冬契約', service_type: 'レンタル', customer_product_ids: [] }],
    contract_ids: [2],
    loan_count: 1,
    version: 1,
  },
]
const loansByWearer = {
  7: [{
    id: 70,
    unit_id: 700,
    barcode: 'BC-7',
    asset_code: 'A7',
    customer_id: 1,
    customer_product_id: null,
    product_id: null,
    size: '',
    inseam_cm: '',
    wash_count: null,
    branch_no: '',
    relabel_needed: false,
    issued_snapshot: { unit: { ownership: '自社所有' } },
    contract_id: 1,
    contract_display_name: '',
    custom_item_key: '',
    custom_item_name: '',
    relation_type: '貸与',
    wearer_name: 'ダミー太郎',
    employee_code: 'E1',
    issued_date: '2026-01-01',
  }],
  8: [{
    id: 80,
    unit_id: 800,
    barcode: 'BC-8',
    asset_code: 'A8',
    customer_id: 1,
    customer_product_id: null,
    product_id: null,
    size: '',
    inseam_cm: '',
    wash_count: null,
    branch_no: '',
    relabel_needed: false,
    issued_snapshot: { unit: { ownership: '自社所有' } },
    contract_id: 2,
    contract_display_name: '',
    custom_item_key: '',
    custom_item_name: '',
    relation_type: '貸与',
    wearer_name: 'ダミー次郎',
    employee_code: 'E2',
    issued_date: '2026-02-01',
  }],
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

function listCalls(state) {
  return state.recordCalls.filter((c) => c.entity === 'wearers' && !c.id)
}

function detailIds(state) {
  return state.recordCalls.filter((c) => c.entity === 'wearers' && c.id).map((c) => c.id)
}

function makeFetch(state) {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers,
          products: [],
          handles: [],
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
      const call = {
        entity,
        customerId: q.get('customer_id'),
        status: q.get('status'),
        q: q.get('q'),
        siteId: q.get('site_id'),
        page: q.get('page'),
        id: q.get('id'),
        wearerId: q.get('wearer_id'),
      }
      state.recordCalls.push(call)
      if (entity === 'wearers' && call.id) {
        const row = wearers.find((w) => String(w.id) === String(call.id))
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
            site_counts: { sites: [{ site_id: 'site-a', active: 2 }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'loans') {
        const rows = loansByWearer[call.wearerId] || []
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 50 }) }
      }
      if (entity === 'contracts' || entity === 'units') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot() {
  const state = { recordCalls: [] }
  const dom = new JSDOM(HTML, { url: 'http://local/rental/uniforms?customer_id=1', runScripts: 'outside-only' })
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

function pinScroll(wrap, value) {
  let top = value
  Object.defineProperty(wrap, 'scrollTop', {
    configurable: true,
    get() { return top },
    set(next) { top = next },
  })
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270102_barcode_issue_merge2'))
  assert.ok(!HTML_RAW.includes('id="uniforms-list-actions"'))
  assert.ok(!HTML_RAW.includes('id="issue-new-toggle"'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(!HTML_RAW.includes('20261219_wearer_site_picker'))
  assert.ok(!HTML_RAW.includes('20261219_rental_top_nav'))
  assert.ok(CSS.includes('.wearers-split{display:grid;grid-template-columns:minmax(260px,340px) minmax(0,1fr)'))
  assert.ok(CSS.includes('@media(max-width:960px)'))
  assert.ok(CSS.includes('.wearers-split{grid-template-columns:minmax(0,1fr)}'))
  assert.ok(CSS.includes('.wearers-split>.uniforms-panel{margin-top:0'))
  assert.ok(CSS.includes('#rows tr[data-select-wearer]{cursor:pointer}'))
  assert.ok(CSS.includes('#rows tr.selected-wearer'))

  const ctx = await boot()
  const { $, document, state, window } = ctx
  const ledger = $('#ledger')
  const split = ledger.querySelector('.wearers-split')
  assert.ok(split)
  assert.ok(split.querySelector('.wearers-list .table-wrap #rows'))
  assert.ok(split.querySelector('.wearers-list .pagination #prev'))
  assert.ok(split.querySelector('.wearers-list .pagination #page-label'))
  assert.ok(split.querySelector('.wearers-list .pagination #next'))
  assert.strictEqual(split.querySelector('#uniforms-panel'), $('#uniforms-panel'))
  for (const id of [
    'ledger', 'head', 'rows', 'prev', 'page-label', 'next', 'uniforms-panel',
    'uniforms-wearer-title', 'uniforms-wearer-meta', 'uniforms-wearer-actions',
    'uniforms-active', 'uniforms-issue', 'unassigned-panel', 'units-print-bar', 'wearer-site-wrap',
    'wearer-department-wrap',
  ]) {
    assert.ok(document.getElementById(id), id)
  }
  assert.ok(!split.contains($('#unassigned-panel')))
  assert.ok(!split.contains($('#units-print-bar')))
  const toolbar = ledger.querySelector('.list-toolbar')
  assert.ok(toolbar.compareDocumentPosition(split) & window.Node.DOCUMENT_POSITION_FOLLOWING)
  assert.ok(split.compareDocumentPosition($('#unassigned-panel')) & window.Node.DOCUMENT_POSITION_FOLLOWING)
  assert.ok($('#unassigned-panel').compareDocumentPosition($('#units-print-bar')) & window.Node.DOCUMENT_POSITION_FOLLOWING)

  assert.deepStrictEqual([...document.querySelectorAll('#head th')].map((th) => th.textContent), ['着用者', '枚数', '状態'])
  const row7 = document.querySelector('[data-select-wearer="7"]')
  const row8 = document.querySelector('[data-select-wearer="8"]')
  assert.strictEqual(row7.tagName, 'TR')
  assert.strictEqual(row7.getAttribute('tabindex'), '0')
  assert.strictEqual(row7.getAttribute('aria-selected'), 'false')
  assert.ok(row7.textContent.includes('ダミー太郎'))
  assert.ok(row7.textContent.includes('営業部'))
  assert.ok(row7.textContent.includes('管理番号 E1'))
  assert.ok(row7.textContent.includes('社員番号 S1'))
  assert.ok(row7.textContent.includes('3枚'))
  assert.ok(row7.textContent.includes('在籍'))
  assert.ok(!row7.textContent.includes('ダミー顧客甲'))
  assert.ok(!row7.textContent.includes('夏契約'))
  assert.ok(row8.textContent.includes('ダミー次郎'))
  assert.ok(row8.textContent.includes('総務部'))
  assert.ok(row8.textContent.includes('管理番号 E2'))
  assert.ok(row8.textContent.includes('1枚'))
  assert.ok(row8.textContent.includes('退職'))
  assert.strictEqual(document.querySelector('#rows button'), null)
  assert.ok(!$('#rows').innerHTML.includes('再表示'))
  assert.ok(!$('#rows').innerHTML.includes('data-edit-wearer'))
  assert.ok(!$('#rows').innerHTML.includes('>選択<'))
  assert.ok($('#uniforms-active').textContent.includes('左の一覧から着用者をクリックしてください。'))
  assert.strictEqual($('#uniforms-wearer-title').textContent, '着用者を選ぶと、使っている制服が表示されます')
  assert.strictEqual($('#uniforms-list-actions'), null)
  assert.ok(!$('.wearers-list').textContent.includes('新規登録'))
  assert.ok(!$('.wearers-list').textContent.includes('新規発行'))
  assert.strictEqual($('#issue-new-toggle'), null)
  assert.ok(!$('#uniforms-wearer-actions').textContent.includes('新規発行'))
  assert.ok(!$('#uniforms-wearer-actions').textContent.includes('既存個体を渡す'))
  assert.strictEqual($('#uniforms-wearer-actions').textContent.trim(), '')
  assert.strictEqual($('#unassigned-panel').hidden, true)
  assert.strictEqual($('#uniforms-issue').hidden, true)

  const wrap = document.querySelector('.wearers-list .table-wrap')
  pinScroll(wrap, 180)
  const listBefore = listCalls(state).length
  row7.querySelector('strong').click()
  await settle()
  assert.strictEqual(wrap.scrollTop, 180)
  assert.strictEqual(document.querySelector('[data-select-wearer="7"]'), row7)
  assert.strictEqual(listCalls(state).length, listBefore)
  assert.strictEqual(detailIds(state).length, 0)
  assert.strictEqual(row7.classList.contains('selected-wearer'), true)
  assert.strictEqual(row7.getAttribute('aria-selected'), 'true')
  assert.strictEqual(row8.classList.contains('selected-wearer'), false)
  assert.ok($('#uniforms-wearer-title').textContent.includes('ダミー太郎'))
  assert.ok($('#uniforms-wearer-meta').textContent.includes('夏契約'))
  assert.ok($('#uniforms-active').textContent.includes('BC-7'))
  assert.strictEqual($('#uniforms-list-actions'), null)
  assert.ok(!$('.wearers-list').contains($('#issue-new-toggle')))
  assert.ok($('#uniforms-wearer-actions').contains($('#issue-new-toggle')))
  assert.strictEqual($('#issue-new-toggle').textContent, '新規発行')
  assert.ok($('#issue-new-toggle').classList.contains('primary'))
  assert.deepStrictEqual(
    [...$('#uniforms-wearer-actions').querySelectorAll('button')].map((btn) => btn.textContent),
    ['着用者を編集', '新規発行'],
  )
  assert.ok(!$('#uniforms-wearer-actions').textContent.includes('新規登録'))
  assert.ok(!$('#uniforms-wearer-actions').textContent.includes('新しい制服を渡す'))
  assert.ok($('#uniforms-wearer-actions').textContent.includes('着用者を編集'))
  assert.ok(!$('#uniforms-wearer-actions').textContent.includes('既存個体を渡す'))
  assert.strictEqual($('#issue-existing-toggle'), null)
  assert.strictEqual($('#uniforms-wearer-actions [data-edit-wearer="7"]').textContent, '着用者を編集')
  assert.strictEqual($('#unassigned-panel').hidden, true)
  $('#issue-new-toggle').click()
  await settle()
  assert.strictEqual($('#uniforms-issue').hidden, true)
  assert.strictEqual($('#uniforms-issue').innerHTML, '')
  assert.ok(!$('#uniforms-issue').querySelector('#issue-new-form'))
  assert.strictEqual($('#issue-new-dialog').open, true)
  assert.strictEqual($('#issue-new-title').textContent, '新規発行')
  assert.ok($('#issue-new-dialog').textContent.includes('新規発行'), $('#issue-new-dialog').textContent)
  assert.ok(!$('#issue-new-dialog').textContent.includes('新規登録'), $('#issue-new-dialog').textContent)
  assert.ok(!$('#issue-new-dialog').textContent.includes('新しい制服を渡す'))
  assert.ok($('#issue-new-form'))
  assert.ok($('#issue-new-dialog').contains($('#issue-new-form')))
  assert.strictEqual($('#issue-new-form [name=contract_id]'), null)
  assert.strictEqual($('#issue-new-form [name=issued_date]'), null)
  assert.ok($('#issue-new-form [name=customer_product_id]'))
  assert.ok($('#issue-new-form [name=size]'))
  assert.strictEqual($('#issue-new-form [name=ownership]'), null)
  assert.strictEqual($('#issue-new-form [name=barcode]'), null)
  assert.ok($('#issue-new-form [name=notes]'))
  assert.ok(!$('#issue-new-dialog').textContent.includes('適用する契約'))
  assert.ok(!$('#issue-new-dialog').textContent.includes('所有区分'))
  assert.strictEqual($('#issue-new-form button[type=submit]').textContent, '登録して渡す')
  assert.strictEqual($('#issue-cancel').textContent, '閉じる')
  assert.ok(!$('#issue-new-dialog').textContent.includes('既存個体を渡す'))

  $('#search').focus()
  $('#search').dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
  await settle()
  assert.ok($('#uniforms-wearer-title').textContent.includes('ダミー太郎'))
  assert.strictEqual(wrap.scrollTop, 180)

  row8.focus()
  row8.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
  await settle()
  assert.strictEqual(wrap.scrollTop, 180)
  assert.strictEqual(document.querySelector('[data-select-wearer="8"]'), row8)
  assert.strictEqual(listCalls(state).length, listBefore)
  assert.strictEqual(detailIds(state).length, 0)
  assert.strictEqual(row8.classList.contains('selected-wearer'), true)
  assert.strictEqual(row7.classList.contains('selected-wearer'), false)
  assert.ok($('#uniforms-wearer-title').textContent.includes('ダミー次郎'))
  assert.ok($('#uniforms-wearer-meta').textContent.includes('冬契約'))
  assert.ok($('#uniforms-active').textContent.includes('BC-8'))
  assert.ok(!$('#uniforms-active').textContent.includes('BC-7'))

  const detailsBeforeReselect = detailIds(state).length
  row7.focus()
  row7.dispatchEvent(new window.KeyboardEvent('keydown', { key: ' ', bubbles: true }))
  await settle()
  assert.strictEqual(wrap.scrollTop, 180)
  assert.strictEqual(listCalls(state).length, listBefore)
  assert.strictEqual(detailIds(state).length, detailsBeforeReselect)
  assert.strictEqual(row7.classList.contains('selected-wearer'), true)
  assert.ok($('#uniforms-wearer-title').textContent.includes('ダミー太郎'))
  assert.ok($('#uniforms-active').textContent.includes('BC-7'))

  $('#uniforms-wearer-actions [data-edit-wearer="7"]').click()
  await settle()
  assert.strictEqual($('#editor').open, true)
  assert.strictEqual($('#editor-title').textContent, '着用者を編集')
  assert.strictEqual($('[name=name]').value, 'ダミー太郎')
  assert.strictEqual(wrap.scrollTop, 180)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
