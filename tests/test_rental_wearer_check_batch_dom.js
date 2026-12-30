'use strict'
/**
 * 着用者一覧とバーコードポップアップのまとめ操作（jsdom・ダミーデータのみ）。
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
const sites = [
  { id: 'site-a', customer_id: 1, name: '本店' },
  { id: 'site-b', customer_id: 1, name: '札幌店' },
]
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
    leave_scheduled_date: '',
    transfer_scheduled_date: '',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 4,
    version: 3,
    unreturned_count: 0,
    retired_in_use: false,
    items: [],
  }, overrides)
}

const wearerB = wearer({
  id: 8,
  name: 'ダミー花子',
  employee_code: 'E2',
  staff_code: 'S002',
  kana: 'ダミーハナコ',
  version: 4,
})

const destWearer = wearer({
  id: 9,
  name: 'ダミー次郎',
  employee_code: 'E9',
  site_id: 'site-b',
  version: 1,
})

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
    unit_status: '貸与中',
    wearer_name: 'ダミー太郎',
    version: 1,
    returned_date: null,
    unreturned: 0,
  }, partial)
}

function cloneLoans() {
  return [
    loan({ id: 70, unit_id: 700, barcode: 'BC-IN', asset_code: 'RU-00000700' }),
    loan({ id: 71, unit_id: 701, barcode: 'BC-IN2', asset_code: 'RU-00000701' }),
    loan({
      id: 72, unit_id: 702, barcode: 'BC-CL', asset_code: 'RU-00000702',
      relation_type: '着用登録', contract_service_type: 'CL',
      issued_snapshot: { unit: { ownership: '顧客所有' }, contract: { service_type: 'CL' } },
    }),
    loan({ id: 73, unit_id: 703, barcode: 'BC-UNRET', asset_code: 'RU-00000703', unreturned: 1 }),
    loan({
      id: 74, unit_id: 704, barcode: 'BC-CL-UNRET', asset_code: 'RU-00000704',
      unreturned: 1, relation_type: '着用登録', contract_service_type: 'CL',
      issued_snapshot: { unit: { ownership: '顧客所有' }, contract: { service_type: 'CL' } },
    }),
    loan({
      id: 75, unit_id: 705, barcode: 'BC-RET', asset_code: 'RU-00000705',
      returned_date: '2026-03-01', unit_status: '待機',
    }),
  ]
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

function todayIso() {
  const d = new Date()
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0')
}

function futureIso(days) {
  const d = new Date()
  d.setDate(d.getDate() + days)
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0')
}

const FUTURE_LEAVE_DATE = futureIso(30)

function findWearer(state, id) {
  return (state.rosterPayload.rows || []).find((row) => Number(row.id) === Number(id)) || null
}

function findLoan(state, id) {
  return (state.loans || []).find((row) => Number(row.id) === Number(id)) || null
}

function makeFetch(state) {
  return async (url, options = {}) => {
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
    if (u.startsWith('/api/rental/wearer_leave_batch')) {
      const body = JSON.parse(options.body || '{}')
      state.leaveBatchCalls.push(body)
      if (state.leaveBatchError) {
        return { ok: false, json: async () => ({ error: state.leaveBatchError }) }
      }
      for (const item of body.wearers || []) {
        const row = findWearer(state, item.id)
        if (!row) continue
        if (body.left_date <= todayIso()) {
          row.status = '退職'
          row.left_date = body.left_date
          row.leave_scheduled_date = ''
        } else {
          row.leave_scheduled_date = body.left_date
        }
        row.version = Number(row.version || 1) + 1
      }
      return { ok: true, json: async () => ({ ok: true, count: (body.wearers || []).length }) }
    }
    if (u.startsWith('/api/rental/wearer_leave')) {
      const body = JSON.parse(options.body || '{}')
      state.leaveCalls.push(body)
      return { ok: true, json: async () => ({ ok: true, id: body.wearer_id }) }
    }
    if (u.startsWith('/api/rental/wearer_transfer_batch')) {
      const body = JSON.parse(options.body || '{}')
      state.transferBatchCalls.push(body)
      if (state.transferBatchError) {
        return { ok: false, json: async () => ({ error: state.transferBatchError }) }
      }
      for (const item of body.wearers || []) {
        const row = findWearer(state, item.id)
        if (!row) continue
        if (body.transfer_date <= todayIso()) row.site_id = body.to_site_id
        else row.transfer_scheduled_date = body.transfer_date
        row.version = Number(row.version || 1) + 1
      }
      return { ok: true, json: async () => ({ ok: true, count: (body.wearers || []).length }) }
    }
    if (u.startsWith('/api/rental/wearer_transfer')) {
      const body = JSON.parse(options.body || '{}')
      state.transferCalls.push(body)
      return { ok: true, json: async () => ({ ok: true, id: 11 }) }
    }
    if (u.startsWith('/api/rental/unit_transfer_lookup')) {
      const q = new URL(u, 'http://local').searchParams
      const barcode = q.get('barcode')
      const found = (state.loans || []).find((row) => row.barcode === barcode && !row.returned_date && !row.unreturned)
      if (!found) return { ok: false, json: async () => ({ error: '使用中でない番号です。' }) }
      return {
        ok: true,
        json: async () => ({
          ok: true,
          unit_id: found.unit_id,
          loan_id: found.id,
          barcode: found.barcode,
          customer_id: 1,
          wearer_id: 7,
          wearer_name: 'ダミー太郎',
          site_id: 'site-a',
          site_name: '本店',
          customer_product_id: 10,
          product_id: 1,
          custom_item_name: '',
          transfer_scheduled_date: '',
        }),
      }
    }
    if (u.startsWith('/api/rental/unit_transfer_batch')) {
      const body = JSON.parse(options.body || '{}')
      state.unitTransferBatchCalls.push(body)
      if (state.unitTransferBatchError) {
        return { ok: false, json: async () => ({ error: state.unitTransferBatchError }) }
      }
      return { ok: true, json: async () => ({ ok: true, kind: 'unit', count: (body.barcodes || []).length, status: 'applied' }) }
    }
    if (u.startsWith('/api/rental/unit_return_batch')) {
      const body = JSON.parse(options.body || '{}')
      state.unitReturnBatchCalls.push(body)
      if (state.unitReturnBatchError) {
        return { ok: false, json: async () => ({ error: state.unitReturnBatchError }) }
      }
      for (const item of body.items || []) {
        const row = findLoan(state, item.id)
        if (!row) continue
        if (body.expected_status === 'in_use') {
          row.unreturned = 1
          row.returned_date = null
        } else {
          row.returned_date = todayIso()
          row.return_notes = ''
          row.unreturned = 0
          row.unit_status = '待機'
        }
        row.version = Number(row.version || 1) + 1
      }
      return { ok: true, json: async () => ({ ok: true, count: (body.items || []).length, status: body.expected_status }) }
    }
    if (u.startsWith('/api/rental/save')) {
      const body = JSON.parse(options.body || '{}')
      state.saveCalls.push(body)
      const row = findLoan(state, body.id)
      if (row && body.entity === 'loan' && body.action === 'mark_unreturned') {
        row.unreturned = 1
        row.returned_date = null
        row.version = Number(row.version || 1) + 1
      }
      return { ok: true, json: async () => ({ ok: true, id: body.id || 1 }) }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const id = q.get('id')
      const wearerId = q.get('wearer_id')
      if (entity === 'wearers' && id) {
        const row = [wearer(), wearerB, destWearer].find((item) => String(item.id) === String(id))
          || findWearer(state, id)
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        const siteId = q.get('site_id')
        const rows = siteId === 'site-b' ? [destWearer] : [wearer(), wearerB, destWearer]
        return {
          ok: true,
          json: async () => ({
            rows,
            total: rows.length,
            page: 1,
            pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 2 }], unassigned: 0 },
            departments: ['営業部'],
            department_unassigned_count: 0,
          }),
        }
      }
      if (entity === 'loans' && id) {
        const row = findLoan(state, id)
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans') {
        const rows = String(wearerId) === '7' ? state.loans : []
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 500 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, { canWrite = true } = {}) {
  const state = {
    calls: [],
    leaveCalls: [],
    leaveBatchCalls: [],
    transferCalls: [],
    transferBatchCalls: [],
    unitTransferBatchCalls: [],
    unitReturnBatchCalls: [],
    saveCalls: [],
    leaveBatchError: '',
    transferBatchError: '',
    unitTransferBatchError: '',
    unitReturnBatchError: '',
    canWrite,
    rosterPayload: {
      rows: [wearer(), wearer({
        id: 8,
        name: 'ダミー花子',
        employee_code: 'E2',
        staff_code: 'S002',
        kana: 'ダミーハナコ',
        version: 4,
      })],
      total: 2,
      products: [],
      departments: ['営業部'],
      department_unassigned_count: 0,
      site_counts: { sites: [{ site_id: 'site-a', active: 2 }], unassigned: 0 },
    },
    loans: cloneLoans(),
  }
  const alerts = []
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
    return true
  }
  window.alert = (message) => { alerts.push(String(message || '')) }
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, alerts, confirmations, $: (s) => window.document.querySelector(s) }
}

function checkWearer(ctx, wearerId) {
  const box = ctx.document.querySelector('#wearers-roster-rows input[data-roster-wearer-check][value="' + wearerId + '"]')
  assert.ok(box, 'wearer checkbox missing for ' + wearerId)
  box.checked = true
  box.dispatchEvent(new ctx.window.Event('change', { bubbles: true }))
}

function checkLoan(ctx, unitId) {
  const box = ctx.document.querySelector('#wearer-roster-dialog-loans input[data-roster-loan-check][value="' + unitId + '"]')
  assert.ok(box, 'loan checkbox missing for ' + unitId)
  box.checked = true
  box.dispatchEvent(new ctx.window.Event('change', { bubbles: true }))
}

async function openRosterDialog(ctx) {
  ctx.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
}

async function fillUnitTransferDialog(ctx) {
  ctx.$('#unit-transfer-date').value = '2026-12-20'
  ctx.$('#unit-transfer-site').value = 'site-b'
  ctx.$('#unit-transfer-site').dispatchEvent(new ctx.window.Event('change', { bubbles: true }))
  await settle()
  ctx.$('#unit-transfer-wearer').value = '9'
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261229_roster_dialog_product_name'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261227_qty_site_inseam_merged'))
  assert.ok(HTML_RAW.includes('id="wearers-batch-leave"'))
  assert.ok(HTML_RAW.includes('id="wearers-batch-transfer"'))
  assert.ok(!HTML_RAW.includes('id="wearers-check-all"'))

  const roster = await boot('/rental/wearers?customer_id=1')
  const row = roster.document.querySelector('[data-roster-wearer="7"]')
  assert.ok(row.querySelector('[data-roster-wearer-check]'))
  assert.ok(!roster.document.querySelector('#wearers-roster-head input'))
  assert.strictEqual(roster.$('#wearers-roster-batch-bar').hidden, false)
  assert.ok(roster.$('#wearers-roster-batch-hint').textContent.includes('0件選択中'))
  row.querySelector('[data-roster-wearer-check]').click()
  await settle()
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, false)
  checkWearer(roster, 7)
  checkWearer(roster, 8)
  assert.ok(roster.$('#wearers-roster-batch-hint').textContent.includes('2件選択中'))

  roster.$('#wearers-batch-leave').click()
  await settle()
  assert.strictEqual(roster.$('#wearer-leave-dialog').open, true)
  assert.strictEqual(roster.$('#wearer-leave-date').value, todayIso())
  roster.$('#wearer-leave-date').value = todayIso()
  roster.$('#wearer-leave-form').dispatchEvent(new roster.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(roster.confirmations.some((text) => text.includes('2人の着用者を' + todayIso() + '付で退社にします。よろしいですか？')))
  assert.strictEqual(roster.state.leaveBatchCalls.length, 1)
  assert.deepStrictEqual(roster.state.leaveBatchCalls[0].wearers.map((item) => item.id), [7, 8])
  assert.strictEqual(roster.state.leaveCalls.length, 0)
  assert.strictEqual(findWearer(roster.state, 7).status, '退職')
  assert.strictEqual(findWearer(roster.state, 8).status, '退職')

  const futureLeave = await boot('/rental/wearers?customer_id=1')
  checkWearer(futureLeave, 7)
  checkWearer(futureLeave, 8)
  futureLeave.$('#wearers-batch-leave').click()
  await settle()
  futureLeave.$('#wearer-leave-date').value = FUTURE_LEAVE_DATE
  futureLeave.$('#wearer-leave-form').dispatchEvent(new futureLeave.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(futureLeave.state.leaveBatchCalls[0].left_date, FUTURE_LEAVE_DATE)
  assert.strictEqual(findWearer(futureLeave.state, 7).leave_scheduled_date, FUTURE_LEAVE_DATE)
  assert.strictEqual(findWearer(futureLeave.state, 7).status, '在籍')

  const transfer = await boot('/rental/wearers?customer_id=1')
  checkWearer(transfer, 7)
  checkWearer(transfer, 8)
  transfer.$('#wearers-batch-transfer').click()
  await settle()
  assert.strictEqual(transfer.$('#wearer-transfer-dialog').open, true)
  assert.strictEqual(transfer.$('#wearer-transfer-date').value, todayIso())
  const siteOptions = [...transfer.$('#wearer-transfer-site').options].map((opt) => opt.value).filter(Boolean)
  assert.deepStrictEqual(siteOptions, ['site-a', 'site-b'])
  transfer.$('#wearer-transfer-date').value = todayIso()
  transfer.$('#wearer-transfer-site').value = 'site-b'
  transfer.$('#wearer-transfer-form').dispatchEvent(new transfer.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(transfer.confirmations.some((text) => text.includes('2人の着用者を' + todayIso() + '付で札幌店へ異動します。よろしいですか？')))
  assert.strictEqual(transfer.state.transferBatchCalls.length, 1)
  assert.strictEqual(transfer.state.transferBatchCalls[0].to_site_id, 'site-b')
  assert.strictEqual(transfer.state.transferCalls.length, 0)
  assert.strictEqual(findWearer(transfer.state, 7).site_id, 'site-b')

  const empty = await boot('/rental/wearers?customer_id=1')
  empty.$('#wearers-batch-leave').click()
  empty.$('#wearers-batch-transfer').click()
  await settle()
  assert.ok(empty.alerts.filter((text) => text.includes('対象の着用者を選んでください。')).length >= 2)
  assert.strictEqual(empty.state.leaveBatchCalls.length, 0)
  assert.strictEqual(empty.state.transferBatchCalls.length, 0)
  assert.strictEqual(findWearer(empty.state, 7).status, '在籍')

  const failedLeave = await boot('/rental/wearers?customer_id=1')
  failedLeave.state.leaveBatchError = '次の着用者は退社できないため、1人も変更していません。\nダミー花子: すでに退職している着用者です。'
  checkWearer(failedLeave, 7)
  checkWearer(failedLeave, 8)
  failedLeave.$('#wearers-batch-leave').click()
  await settle()
  failedLeave.$('#wearer-leave-form').dispatchEvent(new failedLeave.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(failedLeave.$('#wearer-leave-error').textContent.includes('ダミー花子'))
  assert.ok(failedLeave.$('#wearer-leave-error').textContent.includes('すでに退職している着用者です。'))
  assert.strictEqual(findWearer(failedLeave.state, 7).status, '在籍')
  assert.strictEqual(findWearer(failedLeave.state, 8).status, '在籍')

  const failedTransfer = await boot('/rental/wearers?customer_id=1')
  failedTransfer.state.transferBatchError = '次の着用者は異動できないため、1人も変更していません。\nダミー花子: すでに異動予定があります。先に取り消してください。'
  checkWearer(failedTransfer, 7)
  checkWearer(failedTransfer, 8)
  failedTransfer.$('#wearers-batch-transfer').click()
  await settle()
  failedTransfer.$('#wearer-transfer-site').value = 'site-b'
  failedTransfer.$('#wearer-transfer-form').dispatchEvent(new failedTransfer.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(failedTransfer.$('#wearer-transfer-error').textContent.includes('ダミー花子'))
  assert.ok(failedTransfer.$('#wearer-transfer-error').textContent.includes('すでに異動予定があります'))
  assert.strictEqual(findWearer(failedTransfer.state, 7).site_id, 'site-a')

  const popup = await boot('/rental/wearers?customer_id=1')
  await openRosterDialog(popup)
  assert.ok(popup.document.querySelector('#wearer-roster-dialog-loans [data-roster-loan-check]'))
  assert.strictEqual(popup.$('#wearer-roster-batch-transfer').hidden, false)
  assert.strictEqual(popup.$('#wearer-roster-batch-return').hidden, false)
  popup.$('#wearer-roster-batch-transfer').click()
  await settle()
  assert.ok(popup.alerts.some((text) => text.includes('対象のバーコードを選んでください。')))
  checkLoan(popup, 700)
  checkLoan(popup, 701)
  assert.ok(popup.$('#wearer-roster-dialog-batch-hint').textContent.includes('2件選択中'))
  popup.$('#wearer-roster-batch-transfer').click()
  await settle()
  assert.strictEqual(popup.$('#unit-transfer-dialog').open, true)
  assert.ok(popup.$('#unit-transfer-summary').textContent.includes('対象 2件'))
  assert.ok(popup.$('#unit-transfer-batch-list').textContent.includes('BC-IN'))
  assert.ok(popup.$('#unit-transfer-batch-list').textContent.includes('BC-IN2'))
  await fillUnitTransferDialog(popup)
  popup.$('#unit-transfer-form').dispatchEvent(new popup.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(popup.state.unitTransferBatchCalls.length, 1)
  assert.deepStrictEqual(popup.state.unitTransferBatchCalls[0].barcodes, ['BC-IN', 'BC-IN2'])

  const popupReturn = await boot('/rental/wearers?customer_id=1')
  await openRosterDialog(popupReturn)
  checkLoan(popupReturn, 700)
  checkLoan(popupReturn, 702)
  popupReturn.$('#wearer-roster-batch-return').click()
  await settle()
  assert.ok(popupReturn.$('#loan-return-confirm-message').textContent.includes('返却1件を未返却にし、着用登録1件の着用を解除して未返却にしますか？'))
  popupReturn.$('#loan-return-confirm-yes').click()
  await settle()
  assert.strictEqual(popupReturn.state.unitReturnBatchCalls.length, 1)
  assert.strictEqual(popupReturn.state.unitReturnBatchCalls[0].expected_status, 'in_use')
  assert.strictEqual(findLoan(popupReturn.state, 70).unreturned, 1)
  assert.strictEqual(findLoan(popupReturn.state, 72).unreturned, 1)
  assert.ok(popupReturn.$('#wearer-roster-status-tabs [data-roster-status="unreturned"]').classList.contains('active'))
  assert.strictEqual(popupReturn.$('#wearer-roster-batch-transfer').hidden, true)
  assert.strictEqual(popupReturn.$('#wearer-roster-batch-return').hidden, false)

  checkLoan(popupReturn, 703)
  checkLoan(popupReturn, 704)
  popupReturn.$('#wearer-roster-batch-return').click()
  await settle()
  assert.ok(popupReturn.$('#loan-return-confirm-message').textContent.includes('返却1件を返却済にし、着用登録1件の着用解除を確定して返却済にしますか？'))
  popupReturn.$('#loan-return-confirm-yes').click()
  await settle()
  assert.strictEqual(popupReturn.state.unitReturnBatchCalls[1].expected_status, 'unreturned')
  assert.ok(findLoan(popupReturn.state, 73).returned_date)
  assert.ok(findLoan(popupReturn.state, 74).returned_date)
  popupReturn.$('#wearer-roster-status-tabs [data-roster-status="returned"]').click()
  await settle()
  assert.strictEqual(popupReturn.$('#wearer-roster-batch-transfer').hidden, true)
  assert.strictEqual(popupReturn.$('#wearer-roster-batch-return').hidden, true)

  const failedReturn = await boot('/rental/wearers?customer_id=1')
  await openRosterDialog(failedReturn)
  failedReturn.state.unitReturnBatchError = '次のバーコードは処理できないため、1件も変更していません。\nBC-IN2: 別の画面で変更されています。再読込してからやり直してください。'
  checkLoan(failedReturn, 700)
  checkLoan(failedReturn, 701)
  failedReturn.$('#wearer-roster-batch-return').click()
  await settle()
  failedReturn.$('#loan-return-confirm-yes').click()
  await settle()
  assert.ok(failedReturn.$('#loan-return-confirm-error').textContent.includes('BC-IN2'))
  assert.strictEqual(findLoan(failedReturn.state, 70).unreturned, 0)
  assert.strictEqual(findLoan(failedReturn.state, 71).unreturned, 0)

  const single = await boot('/rental/wearers?customer_id=1')
  single.document.querySelector('[data-roster-wearer="7"]').querySelector('[data-roster-ops="7"]').click()
  await settle()
  single.document.querySelector('#roster-ops-menu [data-leave-wearer="7"]').click()
  await settle()
  single.$('#wearer-leave-form').dispatchEvent(new single.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(single.state.leaveCalls.length, 1)
  assert.strictEqual(single.state.leaveBatchCalls.length, 0)

  const singleTransfer = await boot('/rental/wearers?customer_id=1')
  singleTransfer.document.querySelector('[data-roster-ops="7"]').click()
  await settle()
  singleTransfer.document.querySelector('#roster-ops-menu [data-transfer-wearer="7"]').click()
  await settle()
  singleTransfer.$('#wearer-transfer-site').value = 'site-b'
  singleTransfer.$('#wearer-transfer-form').dispatchEvent(new singleTransfer.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(singleTransfer.state.transferCalls.length, 1)
  assert.strictEqual(singleTransfer.state.transferBatchCalls.length, 0)

  const singlePopup = await boot('/rental/wearers?customer_id=1')
  await openRosterDialog(singlePopup)
  singlePopup.document.querySelector('#wearer-roster-dialog-loans [data-return-loan="70"]').click()
  await settle()
  assert.strictEqual(singlePopup.$('#loan-return-confirm-message').textContent, 'このバーコードを未返却にしますか？')
  singlePopup.$('#loan-return-confirm-yes').click()
  await settle()
  assert.strictEqual(singlePopup.state.saveCalls[0].action, 'mark_unreturned')
  assert.strictEqual(singlePopup.state.unitReturnBatchCalls.length, 0)

  const uniforms = await boot('/rental/uniforms?customer_id=1')
  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  assert.ok(uniforms.document.querySelector('#uniforms-active [data-unit-check]'))
  assert.strictEqual(uniforms.$('#units-batch-transfer').hidden, false)
  assert.strictEqual(uniforms.$('#units-batch-return').hidden, false)

  const readonly = await boot('/rental/wearers?customer_id=1', { canWrite: false })
  assert.ok(!readonly.document.querySelector('[data-roster-wearer-check]'))
  assert.strictEqual(readonly.$('#wearers-roster-batch-bar').hidden, true)
  await openRosterDialog(readonly)
  assert.ok(!readonly.document.querySelector('[data-roster-loan-check]'))
  assert.strictEqual(readonly.$('#wearer-roster-dialog-batch-bar').hidden, true)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
