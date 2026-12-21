'use strict'
/**
 * 着用者制服の使用中／未返却／返却済切替（jsdom・ダミーデータのみ）。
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
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 1,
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
    status: '在籍',
    site_id: 'site-a',
    notes: '',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 1,
    version: 1,
  },
]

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
    issued_date: '2026-01-15',
    return_notes: '',
    unit_status: '待機',
  }, partial)
}

const loansByWearer = {
  7: [
    loan({
      id: 70, unit_id: 700, barcode: 'BC-IN', asset_code: 'RU-00000700',
      wearer_name: 'ダミー太郎', returned_date: null, unreturned: 0,
    }),
    loan({
      id: 71, unit_id: 701, barcode: 'BC-UNRET', asset_code: 'RU-00000701',
      wearer_name: 'ダミー太郎', returned_date: null, unreturned: 1,
    }),
    loan({
      id: 72, unit_id: 702, barcode: 'BC-RET', asset_code: 'RU-00000702',
      wearer_name: 'ダミー太郎', returned_date: '2026-03-01', unreturned: 0,
    }),
    loan({
      id: 73, unit_id: 703, barcode: 'BC-DISC', asset_code: 'RU-00000703',
      wearer_name: 'ダミー太郎', returned_date: '2026-03-02', unreturned: 0, unit_status: '廃棄',
    }),
  ],
  8: [
    loan({
      id: 80, unit_id: 800, barcode: 'BC-8', asset_code: 'RU-00000800',
      wearer_name: 'ダミー次郎', employee_code: 'E2', returned_date: null, unreturned: 0,
    }),
    loan({
      id: 81, unit_id: 801, barcode: 'BC-8-UNRET', asset_code: 'RU-00000801',
      wearer_name: 'ダミー次郎', employee_code: 'E2', returned_date: null, unreturned: 1,
    }),
  ],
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
      const wearerId = q.get('wearer_id')
      state.calls.push({ entity, id, wearerId, status: q.get('status') })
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
            site_counts: { sites: [{ site_id: 'site-a', active: 2 }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'loans' && id) {
        const row = Object.values(loansByWearer).flat().find((item) => String(item.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans') {
        const rows = loansByWearer[wearerId] || []
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 500 }) }
      }
      if (entity === 'units') {
        state.unitFetches += 1
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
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
  const state = { calls: [], unitFetches: 0 }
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

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261222_dept_default_sticky_actions'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261222_dept_default_sticky_actions'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(HTML_RAW.includes('id="uniforms-status-tabs"'))

  const ctx = await boot()
  const { $, document, state } = ctx
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  assert.strictEqual($('#unassigned-panel').hidden, true)
  assert.strictEqual(state.unitFetches, 0)

  document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  assert.strictEqual($('#unassigned-panel').hidden, true)
  assert.strictEqual(state.unitFetches, 0)
  assert.ok(!state.calls.some((c) => c.entity === 'units'))
  assert.ok(state.calls.some((c) => c.entity === 'loans' && c.wearerId === '7' && !c.status))

  const tabs = $('#uniforms-status-tabs')
  assert.ok(tabs)
  assert.strictEqual(tabs.hidden, false)
  assert.ok(tabs.querySelector('[data-uniform-status="in_use"]').textContent.includes('使用中（1）'))
  assert.ok(tabs.querySelector('[data-uniform-status="unreturned"]').textContent.includes('未返却（1）'))
  assert.ok(tabs.querySelector('[data-uniform-status="returned"]').textContent.includes('返却済（2）'))
  assert.ok(tabs.querySelector('[data-uniform-status="in_use"]').classList.contains('active'))

  const inUseText = $('#uniforms-active').textContent
  assert.ok(inUseText.includes('BC-IN'), inUseText)
  assert.ok(!inUseText.includes('BC-UNRET'), inUseText)
  assert.ok(!inUseText.includes('BC-RET'), inUseText)
  assert.ok(!inUseText.includes('BC-DISC'), inUseText)
  assert.ok($('#uniforms-active [data-return-loan="70"]'))

  tabs.querySelector('[data-uniform-status="unreturned"]').click()
  await settle()
  const unretText = $('#uniforms-active').textContent
  assert.ok(unretText.includes('BC-UNRET'), unretText)
  assert.ok(unretText.includes('未返却'), unretText)
  assert.ok(!unretText.includes('BC-IN'), unretText)
  assert.ok($('#uniforms-active tr.uniform-row-muted'))
  assert.ok($('#uniforms-active .unreturned-badge'))
  assert.ok($('#uniforms-active [data-detail-loan="71"]'))
  assert.ok($('#uniforms-active [data-return-loan="71"]'))
  assert.ok($('#uniforms-active [data-print-unit="701"]'))

  $('#uniforms-active [data-detail-loan="71"]').click()
  await settle()
  const unretDetail = $('#detail-body').textContent
  assert.ok(unretDetail.includes('未返却'), unretDetail)
  assert.ok(unretDetail.includes('あり'), unretDetail)
  $('#detail-close').click()
  await settle()

  tabs.querySelector('[data-uniform-status="returned"]').click()
  await settle()
  const retText = $('#uniforms-active').textContent
  assert.ok(retText.includes('BC-RET'), retText)
  assert.ok(retText.includes('返却済'), retText)
  assert.ok(retText.includes('BC-DISC'), retText)
  assert.ok(retText.includes('廃棄'), retText)
  assert.ok(!retText.includes('BC-IN'), retText)
  assert.ok($('#uniforms-active tr.uniform-row-muted'))
  assert.ok($('#uniforms-active .returned-badge'))
  assert.ok($('#uniforms-active .discarded-badge'))
  assert.ok($('#uniforms-active [data-detail-loan="72"]'))
  assert.ok(!$('#uniforms-active [data-return-loan="72"]'))
  assert.ok(!$('#uniforms-active [data-return-loan="73"]'))
  assert.ok($('#uniforms-active [data-print-unit="702"]'))

  document.querySelector('[data-select-wearer="8"]').click()
  await settle()
  assert.ok($('#uniforms-status-tabs [data-uniform-status="in_use"]').classList.contains('active'))
  const wearer8 = $('#uniforms-active').textContent
  assert.ok(wearer8.includes('BC-8'), wearer8)
  assert.ok(!wearer8.includes('BC-8-UNRET'), wearer8)
  assert.ok(!wearer8.includes('BC-IN'), wearer8)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
