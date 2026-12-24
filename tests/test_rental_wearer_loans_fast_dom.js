'use strict'
/**
 * 着用者クリック時の貸与キャッシュと未取込再取得抑制（jsdom・ダミー応答のみ）。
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
    staff_code: 'S001',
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
    name: 'ダミー花子',
    employee_code: 'E2',
    staff_code: 'S002',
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
]
const loansByWearer = {
  7: [{
    id: 70,
    unit_id: 700,
    barcode: 'BC-TARO',
    asset_code: 'RU-00000700',
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    inseam_cm: null,
    wash_count: 0,
    branch_no: '',
    relabel_needed: false,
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
    version: 1,
  }],
  8: [{
    id: 80,
    unit_id: 800,
    barcode: 'BC-HANA',
    asset_code: 'RU-00000800',
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    inseam_cm: null,
    wash_count: 0,
    branch_no: '',
    relabel_needed: false,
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
    wearer_name: 'ダミー花子',
    employee_code: 'E2',
    issued_date: '2026-01-16',
    returned_date: null,
    return_notes: '',
    version: 1,
  }],
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 25; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function makeFetch(state) {
  return async (url, options = {}) => {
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
          canWrite: true,
          canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/save')) {
      state.saveCalls.push(u)
      const body = JSON.parse(options.body || '{}')
      if (body.entity === 'loan' && body.action === 'mark_unreturned') {
        const rows = state.loans[7] || []
        if (rows[0]) rows[0] = { ...rows[0], unreturned: 1, returned_date: null }
      }
      if (body.entity === 'loan' && body.action === 'return') {
        const rows = state.loans[7] || []
        if (rows[0]) rows[0] = { ...rows[0], returned_date: '2026-12-21', unit_status: '待機', unreturned: 0 }
      }
      return { ok: true, json: async () => ({ ok: true, id: body.id || 1 }) }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      return {
        ok: true,
        json: async () => ({
          rows: wearers.map((w) => ({
            id: w.id,
            staff_code: w.staff_code,
            employee_code: w.employee_code,
            name: w.name,
            kana: w.kana,
            status: w.status,
            site_id: w.site_id,
            department: w.department,
            notes: w.notes,
            contracts: w.contracts,
            unreturned_count: 0,
            items: [],
          })),
          total: wearers.length,
          products: [],
          departments: ['営業部'],
          department_unassigned_count: 0,
          site_counts: { sites: [{ site_id: 'site-a', active: wearers.length }], unassigned: 0 },
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      if (entity === 'idcode_skipped') {
        state.idcodeCalls += 1
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 0 }) }
      }
      if (entity === 'wearers' && q.get('id')) {
        const row = wearers.find((w) => String(w.id) === String(q.get('id')))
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
            site_counts: { sites: [{ site_id: 'site-a', active: wearers.length }], unassigned: 0 },
            departments: ['営業部'],
            department_unassigned_count: 0,
          }),
        }
      }
      if (entity === 'loans' && q.get('wearer_id')) {
        const wearerId = Number(q.get('wearer_id'))
        state.loanCalls.push(wearerId)
        if (state.loanDelayMs) await sleep(state.loanDelayMs)
        const rows = state.loans[wearerId] || []
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 500 }) }
      }
      if (entity === 'loans' && q.get('id')) {
        const row = Object.values(state.loans).flat().find((loan) => String(loan.id) === String(q.get('id')))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

function cloneLoans() {
  return JSON.parse(JSON.stringify(loansByWearer))
}

async function boot(search, extra = {}) {
  const state = { calls: [], loanCalls: [], saveCalls: [], idcodeCalls: 0, loanDelayMs: extra.loanDelayMs || 0, loans: cloneLoans() }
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261225_barcode_return_steps'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))

  const uniforms = await boot('/rental/uniforms?customer_id=1', { loanDelayMs: 80 })
  const idcodeAfterBoot = uniforms.state.idcodeCalls
  assert.ok(idcodeAfterBoot >= 1, '初回読み込みで未取込件数を取得する')

  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  assert.ok(uniforms.$('#uniforms-active').textContent.includes('読み込み中...'), uniforms.$('#uniforms-active').textContent)
  await settle()
  assert.ok(uniforms.$('#uniforms-active').textContent.includes('BC-TARO'))
  const loansAfterFirst = uniforms.state.loanCalls.filter((id) => id === 7).length
  assert.strictEqual(loansAfterFirst, 1)

  uniforms.document.querySelector('[data-select-wearer="8"]').click()
  await settle()
  assert.ok(uniforms.$('#uniforms-active').textContent.includes('BC-HANA'))
  assert.strictEqual(uniforms.state.idcodeCalls, idcodeAfterBoot, '着用者切替では未取込を再取得しない')

  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  assert.ok(uniforms.$('#uniforms-active').textContent.includes('BC-TARO'), 'キャッシュ命中時は直ちに表示する')
  assert.ok(!uniforms.$('#uniforms-active').textContent.includes('読み込み中...'))
  await settle()
  assert.strictEqual(uniforms.state.loanCalls.filter((id) => id === 7).length, 1, '再選択では loans を再取得しない')

  uniforms.$('#uniforms-active [data-return-loan="70"]').click()
  await settle()
  assert.strictEqual(uniforms.$('#loan-return-confirm').open, true)
  assert.strictEqual(uniforms.$('#editor').open, false)
  uniforms.$('#loan-return-confirm-yes').click()
  await settle()
  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  assert.ok(uniforms.state.loanCalls.filter((id) => id === 7).length >= 2, '返却後はキャッシュを破棄して再取得する')

  const roster = await boot('/rental/wearers?customer_id=1')
  roster.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, true)
  assert.ok(roster.$('#wearer-roster-dialog-loans').textContent.includes('BC-TARO'))
  const rosterLoans = roster.state.loanCalls.filter((id) => id === 7).length
  assert.strictEqual(rosterLoans, 1)
  roster.$('#wearer-roster-dialog-close').click()
  roster.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  assert.ok(roster.$('#wearer-roster-dialog-loans').textContent.includes('BC-TARO'))
  assert.strictEqual(roster.state.loanCalls.filter((id) => id === 7).length, 1, '着用者一覧でも再選択は loans を再取得しない')

  roster.$('#status').value = '在籍'
  roster.$('#status').dispatchEvent(new roster.window.Event('change'))
  await settle()
  roster.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  assert.ok(roster.state.loanCalls.filter((id) => id === 7).length >= 2, '更新後は着用者一覧でも再取得する')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
