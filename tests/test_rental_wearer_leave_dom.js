'use strict'
/**
 * 着用者一覧の退社ボタン・予定表示・退職時の使用中注釈（jsdom・ダミー応答のみ）。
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
const products = [{ id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M'] }]
const handles = [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }]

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
    notes: '',
    joined_date: '2024-04-01',
    service_start_date: '2024-04-15',
    left_date: '',
    leave_scheduled_date: '',
    size_notes: '',
    name_label: 'ダミー太郎',
    barcode_color: '青',
    name_color: '黒',
    effective_barcode_color: '青',
    effective_barcode_color_source: '個人',
    effective_name_color: '黒',
    effective_name_color_source: '個人',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 1,
    version: 3,
    unreturned_count: 0,
    retired_in_use: false,
    items: [],
  }, overrides)
}

const inUseLoan = {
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
}

function futureIso(days) {
  const now = new Date()
  now.setDate(now.getDate() + days)
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return now.getFullYear() + '-' + month + '-' + day
}

function monthDayLabel(iso) {
  const matched = String(iso || '').match(/^(\d{4})-(\d{2})-(\d{2})$/)
  return Number(matched[2]) + '/' + Number(matched[3])
}

const FUTURE_LEAVE_DATE = futureIso(30)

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
  return async (url, options) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push({ url: u, options: options || null })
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
      return { ok: true, json: async () => state.rosterPayload }
    }
    if (u.startsWith('/api/rental/wearer_leave')) {
      const body = options && options.body ? JSON.parse(options.body) : {}
      state.leaveCalls.push(body)
      return { ok: true, json: async () => ({ ok: true, id: body.wearer_id }) }
    }
    if (u.startsWith('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      if (entity === 'wearers' && q.get('id')) {
        const id = Number(q.get('id'))
        const row = (state.rosterPayload.rows || []).find((item) => Number(item.id) === id) || state.rosterPayload.rows[0]
        return { ok: true, json: async () => ({ rows: [row], total: 1, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans') {
        return { ok: true, json: async () => ({ rows: state.loans, total: state.loans.length, page: 1, pageSize: 500 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, { canWrite = true, rosterPayload, loans } = {}) {
  const state = {
    calls: [],
    leaveCalls: [],
    canWrite,
    rosterPayload: rosterPayload || {
      rows: [wearer()],
      total: 1,
      products: [],
      departments: ['営業部'],
      department_unassigned_count: 0,
      site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
    },
    loans: loans || [inUseLoan],
  }
  const confirmations = []
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = (message) => {
    confirmations.push(String(message || ''))
    return state.confirmResult !== false
  }
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, confirmations, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261229_roster_dialog_product_name'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261227_qty_site_inseam_merged'))
  assert.ok(HTML_RAW.includes('id="wearer-leave-dialog"'))
  assert.ok(CSS.includes('.roster-status-note'))

  const roster = await boot('/rental/wearers?customer_id=1')
  const row = roster.document.querySelector('[data-roster-wearer="7"]')
  assert.ok(row.querySelector('[data-roster-ops="7"]'))
  assert.ok(!row.querySelector('[data-leave-wearer]'))
  assert.ok(row.querySelector('[data-roster-detail="7"]'))
  row.querySelector('[data-roster-ops="7"]').click()
  await settle()
  assert.ok(roster.document.querySelector('#roster-ops-menu [data-leave-wearer="7"]'))
  assert.strictEqual(roster.document.querySelector('#roster-ops-menu [data-leave-wearer="7"]').textContent, '退社')
  assert.ok(roster.document.querySelector('#roster-ops-menu [data-edit-wearer="7"]'))

  roster.document.querySelector('#roster-ops-menu [data-leave-wearer="7"]').click()
  await settle()
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, false)
  assert.strictEqual(roster.$('#wearer-leave-dialog').open, true)
  const today = (() => {
    const now = new Date()
    const month = String(now.getMonth() + 1).padStart(2, '0')
    const day = String(now.getDate()).padStart(2, '0')
    return now.getFullYear() + '-' + month + '-' + day
  })()
  assert.strictEqual(roster.$('#wearer-leave-date').value, today)
  assert.ok(roster.$('#wearer-leave-note').textContent.includes('退職'))
  assert.ok(roster.$('#wearer-leave-note').textContent.includes('未返却'))
  assert.strictEqual(roster.$('#wearer-leave-cancel-schedule').hidden, true)

  roster.$('#wearer-leave-date').value = '2026-12-20'
  roster.$('#wearer-leave-form').dispatchEvent(new roster.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(roster.confirmations.length >= 1)
  assert.strictEqual(roster.state.leaveCalls.length, 1)
  assert.strictEqual(roster.state.leaveCalls[0].action, 'leave')
  assert.strictEqual(roster.state.leaveCalls[0].left_date, '2026-12-20')
  assert.strictEqual(roster.state.leaveCalls[0].wearer_id, 7)
  assert.strictEqual(roster.state.leaveCalls[0].version, 3)

  const scheduled = await boot('/rental/wearers?customer_id=1', {
    rosterPayload: {
      rows: [wearer({ leave_scheduled_date: FUTURE_LEAVE_DATE })],
      total: 1,
      products: [],
      departments: ['営業部'],
      department_unassigned_count: 0,
      site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
    },
  })
  const scheduledRow = scheduled.document.querySelector('[data-roster-wearer="7"]')
  assert.ok(scheduledRow.textContent.includes(monthDayLabel(FUTURE_LEAVE_DATE) + ' 退社予定'), scheduledRow.textContent)
  scheduledRow.querySelector('[data-roster-ops="7"]').click()
  await settle()
  scheduled.document.querySelector('#roster-ops-menu [data-leave-wearer="7"]').click()
  await settle()
  assert.strictEqual(scheduled.$('#wearer-leave-date').value, FUTURE_LEAVE_DATE)
  assert.strictEqual(scheduled.$('#wearer-leave-cancel-schedule').hidden, false)
  scheduled.$('#wearer-leave-cancel-schedule').click()
  await settle()
  assert.strictEqual(scheduled.state.leaveCalls.length, 1)
  assert.strictEqual(scheduled.state.leaveCalls[0].action, 'cancel')

  const retired = await boot('/rental/wearers?customer_id=1', {
    rosterPayload: {
      rows: [wearer({ status: '退職', left_date: '2026-12-01', retired_in_use: true })],
      total: 1,
      products: [],
      departments: ['営業部'],
      department_unassigned_count: 0,
      site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
    },
  })
  const retiredRow = retired.document.querySelector('[data-roster-wearer="7"]')
  retiredRow.querySelector('[data-roster-ops="7"]').click()
  await settle()
  assert.ok(!retired.document.querySelector('#roster-ops-menu [data-leave-wearer]'))
  retired.document.body.click()
  await settle()
  assert.ok(retiredRow.textContent.includes('退職・使用中あり'), retiredRow.textContent)
  retiredRow.click()
  await settle()
  const loanText = retired.$('#wearer-roster-dialog-loans').textContent
  assert.ok(loanText.includes('BC-IN'), loanText)
  assert.ok(loanText.includes('退職・使用中あり'), loanText)

  const readonly = await boot('/rental/wearers?customer_id=1', { canWrite: false })
  const readonlyRow = readonly.document.querySelector('[data-roster-wearer="7"]')
  assert.ok(!readonlyRow.querySelector('[data-roster-ops]'))
  assert.ok(!readonlyRow.querySelector('[data-leave-wearer]'))
  assert.ok(!readonlyRow.querySelector('[data-edit-wearer]'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
