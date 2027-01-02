'use strict'
/**
 * バーコード発行のチェック行から、まとめて異動・まとめて返却する（jsdom・ダミーデータのみ）。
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
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 4,
    version: 1,
  }, overrides)
}

const destWearer = wearer({
  id: 9,
  name: 'ダミー花子',
  employee_code: 'E9',
  site_id: 'site-b',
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
    if (u.startsWith('/api/rental/wearer_transfers')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, kind: 'scheduled' }) }
    }
    if (u.startsWith('/api/rental/wearer_transfer_process')) {
      return {
        ok: true,
        json: async () => ({
          customer_id: 1, wearers: [], sites: [], departments: [], contracts: [], plan: null, can_write: true,
        }),
      }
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
      for (const barcode of body.barcodes || []) {
        const row = (state.loans || []).find((item) => item.barcode === barcode)
        if (row) {
          row.wearer_name = 'ダミー花子'
          row.version = Number(row.version || 1) + 1
        }
      }
      return { ok: true, json: async () => ({ ok: true, kind: 'unit', count: (body.barcodes || []).length, status: 'applied' }) }
    }
    if (u.startsWith('/api/rental/unit_transfer')) {
      const body = JSON.parse(options.body || '{}')
      state.unitTransferCalls.push(body)
      return { ok: true, json: async () => ({ ok: true, id: 41, kind: 'unit' }) }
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
      if (row && body.entity === 'loan' && (body.action === 'return' || body.action === 'unassign')) {
        row.returned_date = body.returned_date || todayIso()
        row.return_notes = body.return_notes || ''
        row.unreturned = 0
        row.unit_status = '待機'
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
        const row = [wearer(), destWearer].find((w) => String(w.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        const siteId = q.get('site_id')
        const rows = siteId === 'site-b' ? [destWearer] : [wearer(), destWearer]
        return {
          ok: true,
          json: async () => ({
            rows,
            total: rows.length,
            page: 1,
            pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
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
      if (entity === 'units' || entity === 'events') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot({ canWrite = true, search = '/rental/uniforms?customer_id=1' } = {}) {
  const state = {
    calls: [],
    saveCalls: [],
    unitTransferCalls: [],
    unitTransferBatchCalls: [],
    unitReturnBatchCalls: [],
    unitTransferBatchError: '',
    unitReturnBatchError: '',
    canWrite,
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

function checkUnit(ctx, unitId) {
  const box = ctx.document.querySelector('#uniforms-active input[data-unit-check][value="' + unitId + '"]')
  assert.ok(box, 'checkbox missing for ' + unitId)
  box.checked = true
  box.dispatchEvent(new ctx.window.Event('change', { bubbles: true }))
}

async function selectWearer(ctx) {
  ctx.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
}

async function fillTransferDialog(ctx) {
  ctx.$('#unit-transfer-date').value = '2026-12-20'
  ctx.$('#unit-transfer-site').value = 'site-b'
  ctx.$('#unit-transfer-site').dispatchEvent(new ctx.window.Event('change', { bubbles: true }))
  await settle()
  ctx.$('#unit-transfer-wearer').value = '9'
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_ui'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270102_barcode_issue_ui'))
  assert.ok(HTML_RAW.includes('id="units-batch-transfer"'))
  assert.ok(HTML_RAW.includes('id="units-batch-return"'))
  assert.ok(HTML_RAW.includes('id="units-print-bar"'))
  assert.ok(!HTML_RAW.includes('id="units-check-all"'))

  const idle = await boot()
  assert.strictEqual(idle.$('#units-print-bar').hidden, true)
  assert.strictEqual(idle.$('#units-batch-transfer').hidden, true)
  assert.strictEqual(idle.$('#units-batch-return').hidden, true)
  assert.strictEqual(idle.$('#print-labels').hidden, true)

  const uniforms = await boot()
  await selectWearer(uniforms)
  assert.strictEqual(uniforms.$('#units-print-bar').hidden, false)
  assert.strictEqual(uniforms.$('#units-batch-transfer').hidden, false)
  assert.strictEqual(uniforms.$('#units-batch-return').hidden, false)
  assert.strictEqual(uniforms.$('#print-labels').hidden, true)
  assert.strictEqual(uniforms.$('#print-labels-hint').hidden, true)
  assert.ok(uniforms.document.querySelector('#uniforms-active [data-transfer-unit="700"]'))
  assert.ok(uniforms.document.querySelector('#uniforms-active [data-return-loan="70"]'))

  uniforms.$('#units-batch-transfer').click()
  await settle()
  assert.ok(uniforms.alerts.some((text) => text.includes('対象のバーコードを選んでください。')))
  assert.strictEqual(uniforms.state.unitTransferBatchCalls.length, 0)
  uniforms.$('#units-batch-return').click()
  await settle()
  assert.ok(uniforms.alerts.filter((text) => text.includes('対象のバーコードを選んでください。')).length >= 2)
  assert.strictEqual(uniforms.state.unitReturnBatchCalls.length, 0)
  assert.strictEqual(findLoan(uniforms.state, 70).unreturned, 0)

  checkUnit(uniforms, 700)
  checkUnit(uniforms, 701)
  assert.ok(uniforms.$('#print-labels-hint').textContent.includes('2 件選択中'))
  uniforms.$('#units-batch-transfer').click()
  await settle()
  assert.strictEqual(uniforms.$('#unit-transfer-dialog').open, true)
  assert.ok(uniforms.$('#unit-transfer-summary').textContent.includes('対象 2件'))
  assert.ok(uniforms.$('#unit-transfer-batch-list').textContent.includes('BC-IN'))
  assert.ok(uniforms.$('#unit-transfer-batch-list').textContent.includes('BC-IN2'))
  await fillTransferDialog(uniforms)
  uniforms.$('#unit-transfer-form').dispatchEvent(new uniforms.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(uniforms.confirmations.some((text) => text.includes('2件のバーコードを')))
  assert.strictEqual(uniforms.state.unitTransferBatchCalls.length, 1)
  assert.deepStrictEqual(uniforms.state.unitTransferBatchCalls[0].barcodes, ['BC-IN', 'BC-IN2'])
  assert.strictEqual(uniforms.state.unitTransferCalls.length, 0)

  const mixedQueue = await boot()
  await selectWearer(mixedQueue)
  mixedQueue.$('#barcode-transfer-code').value = 'BC-IN'
  mixedQueue.$('#barcode-transfer-lookup-form').dispatchEvent(new mixedQueue.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(mixedQueue.document.querySelectorAll('#barcode-transfer-rows tr').length, 1)
  checkUnit(mixedQueue, 701)
  mixedQueue.$('#units-batch-transfer').click()
  await settle()
  assert.ok(mixedQueue.$('#unit-transfer-batch-list').textContent.includes('バーコード BC-IN2 ／'))
  assert.ok(!mixedQueue.$('#unit-transfer-batch-list').textContent.includes('バーコード BC-IN ／'))
  mixedQueue.$('#unit-transfer-dismiss').click()
  await settle()
  assert.strictEqual(mixedQueue.$('#unit-transfer-dialog').open, false)
  assert.strictEqual(mixedQueue.document.querySelectorAll('#barcode-transfer-rows tr').length, 1)
  assert.ok(mixedQueue.$('#barcode-transfer-rows').textContent.includes('BC-IN'))
  mixedQueue.$('#barcode-transfer-open').click()
  await settle()
  assert.ok(mixedQueue.$('#unit-transfer-summary').textContent.includes('対象 1件'))
  assert.ok(mixedQueue.$('#unit-transfer-batch-list').textContent.includes('バーコード BC-IN ／'))
  assert.ok(!mixedQueue.$('#unit-transfer-batch-list').textContent.includes('バーコード BC-IN2 ／'))

  const failedTransfer = await boot()
  await selectWearer(failedTransfer)
  failedTransfer.state.unitTransferBatchError = '次のバーコードは異動できないため、1枚も保存していません。\nBC-IN2: すでに異動予定があります。先に取り消してください。'
  checkUnit(failedTransfer, 700)
  checkUnit(failedTransfer, 701)
  failedTransfer.$('#units-batch-transfer').click()
  await settle()
  await fillTransferDialog(failedTransfer)
  failedTransfer.$('#unit-transfer-form').dispatchEvent(new failedTransfer.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(failedTransfer.$('#unit-transfer-error').textContent.includes('BC-IN2'))
  assert.ok(failedTransfer.$('#unit-transfer-error').textContent.includes('すでに異動予定があります'))
  assert.strictEqual(failedTransfer.$('#unit-transfer-dialog').open, true)
  assert.strictEqual(findLoan(failedTransfer.state, 70).wearer_name, 'ダミー太郎')
  assert.strictEqual(findLoan(failedTransfer.state, 71).wearer_name, 'ダミー太郎')

  const unreturned = await boot()
  await selectWearer(unreturned)
  checkUnit(unreturned, 700)
  checkUnit(unreturned, 702)
  unreturned.$('#units-batch-return').click()
  await settle()
  assert.strictEqual(unreturned.$('#loan-return-confirm').open, true)
  assert.ok(unreturned.$('#loan-return-confirm-message').textContent.includes('返却1件を未返却にし、着用登録1件の着用を解除して未返却にしますか？'))
  unreturned.$('#loan-return-confirm-yes').click()
  await settle()
  assert.strictEqual(unreturned.state.unitReturnBatchCalls.length, 1)
  assert.strictEqual(unreturned.state.unitReturnBatchCalls[0].expected_status, 'in_use')
  assert.strictEqual(unreturned.state.saveCalls.length, 0)
  assert.strictEqual(findLoan(unreturned.state, 70).unreturned, 1)
  assert.strictEqual(findLoan(unreturned.state, 72).unreturned, 1)
  assert.ok(unreturned.$('#uniforms-status-tabs [data-uniform-status="unreturned"]').classList.contains('active'))
  assert.strictEqual(unreturned.$('#units-batch-transfer').hidden, true)
  assert.strictEqual(unreturned.$('#units-batch-return').hidden, false)

  checkUnit(unreturned, 703)
  checkUnit(unreturned, 704)
  unreturned.$('#units-batch-return').click()
  await settle()
  assert.ok(unreturned.$('#loan-return-confirm-message').textContent.includes('返却1件を返却済にし、着用登録1件の着用解除を確定して返却済にしますか？'))
  unreturned.$('#loan-return-confirm-yes').click()
  await settle()
  assert.strictEqual(unreturned.state.unitReturnBatchCalls[1].expected_status, 'unreturned')
  assert.ok(findLoan(unreturned.state, 73).returned_date)
  assert.ok(findLoan(unreturned.state, 74).returned_date)
  unreturned.$('#uniforms-status-tabs [data-uniform-status="returned"]').click()
  await settle()
  assert.strictEqual(unreturned.$('#units-batch-transfer').hidden, true)
  assert.strictEqual(unreturned.$('#units-batch-return').hidden, true)
  assert.ok(unreturned.$('#uniforms-active').textContent.includes('BC-UNRET'))
  assert.ok(unreturned.$('#uniforms-active').textContent.includes('BC-CL-UNRET'))

  const onlyReturn = await boot()
  await selectWearer(onlyReturn)
  checkUnit(onlyReturn, 700)
  onlyReturn.$('#units-batch-return').click()
  await settle()
  assert.strictEqual(onlyReturn.$('#loan-return-confirm-message').textContent, '1件のバーコードを未返却にしますか？')
  onlyReturn.$('#loan-return-confirm-no').click()
  await settle()
  assert.strictEqual(onlyReturn.state.unitReturnBatchCalls.length, 0)
  onlyReturn.$('#uniforms-status-tabs [data-uniform-status="unreturned"]').click()
  await settle()
  checkUnit(onlyReturn, 703)
  onlyReturn.$('#units-batch-return').click()
  await settle()
  assert.strictEqual(onlyReturn.$('#loan-return-confirm-message').textContent, '1件のバーコードを返却済にしますか？')

  const onlyAssign = await boot()
  await selectWearer(onlyAssign)
  checkUnit(onlyAssign, 702)
  onlyAssign.$('#units-batch-return').click()
  await settle()
  assert.strictEqual(onlyAssign.$('#loan-return-confirm-message').textContent, '1件のバーコードの着用を解除して未返却にしますか？')
  onlyAssign.$('#loan-return-confirm-yes').click()
  await settle()
  onlyAssign.$('#uniforms-status-tabs [data-uniform-status="unreturned"]').click()
  await settle()
  checkUnit(onlyAssign, 704)
  onlyAssign.$('#units-batch-return').click()
  await settle()
  assert.strictEqual(onlyAssign.$('#loan-return-confirm-message').textContent, '1件のバーコードの着用解除を確定して返却済にしますか？')

  const failedReturn = await boot()
  await selectWearer(failedReturn)
  failedReturn.state.unitReturnBatchError = '次のバーコードは処理できないため、1件も変更していません。\nBC-IN2: 別の画面で変更されています。再読込してからやり直してください。'
  checkUnit(failedReturn, 700)
  checkUnit(failedReturn, 701)
  failedReturn.$('#units-batch-return').click()
  await settle()
  failedReturn.$('#loan-return-confirm-yes').click()
  await settle()
  assert.ok(failedReturn.$('#loan-return-confirm-error').textContent.includes('BC-IN2'))
  assert.ok(failedReturn.$('#loan-return-confirm-error').textContent.includes('別の画面で変更されています'))
  assert.strictEqual(findLoan(failedReturn.state, 70).unreturned, 0)
  assert.strictEqual(findLoan(failedReturn.state, 71).unreturned, 0)
  assert.ok(failedReturn.$('#uniforms-status-tabs [data-uniform-status="in_use"]').classList.contains('active'))

  const single = await boot()
  await selectWearer(single)
  single.document.querySelector('#uniforms-active [data-transfer-unit="700"]').click()
  await settle()
  assert.strictEqual(single.$('#unit-transfer-dialog').open, true)
  await fillTransferDialog(single)
  single.$('#unit-transfer-form').dispatchEvent(new single.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(single.state.unitTransferCalls.length, 1)
  assert.strictEqual(single.state.unitTransferBatchCalls.length, 0)

  const singleReturn = await boot()
  await selectWearer(singleReturn)
  singleReturn.$('#uniforms-active [data-return-loan="70"]').click()
  await settle()
  assert.strictEqual(singleReturn.$('#loan-return-confirm-message').textContent, 'このバーコードを未返却にしますか？')
  singleReturn.$('#loan-return-confirm-yes').click()
  await settle()
  assert.strictEqual(singleReturn.state.saveCalls[0].action, 'mark_unreturned')
  assert.strictEqual(singleReturn.state.unitReturnBatchCalls.length, 0)

  const numbered = await boot({ search: '/rental/transfer-schedules?customer_id=1' })
  numbered.$('#barcode-transfer-code').value = 'BC-IN'
  numbered.$('#barcode-transfer-lookup-form').dispatchEvent(new numbered.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  numbered.$('#barcode-transfer-code').value = 'BC-IN2'
  numbered.$('#barcode-transfer-lookup-form').dispatchEvent(new numbered.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  numbered.$('#barcode-transfer-open').click()
  await settle()
  await fillTransferDialog(numbered)
  numbered.$('#unit-transfer-form').dispatchEvent(new numbered.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.deepStrictEqual(numbered.state.unitTransferBatchCalls[0].barcodes, ['BC-IN', 'BC-IN2'])

  const printed = await boot()
  await selectWearer(printed)
  printed.$('#print-labels').click()
  await settle()
  assert.ok(printed.alerts.some((text) => text.includes('印刷する個体を選んでください。')))
  checkUnit(printed, 700)
  printed.$('#print-labels').click()
  await settle()
  assert.ok(printed.alerts.some((text) => text.includes('ラベル印刷の準備ができていません。')))
  assert.strictEqual(printed.state.unitTransferBatchCalls.length, 0)
  assert.strictEqual(printed.state.unitReturnBatchCalls.length, 0)

  const readonly = await boot({ canWrite: false })
  await selectWearer(readonly)
  assert.strictEqual(readonly.$('#units-batch-transfer').hidden, true)
  assert.strictEqual(readonly.$('#units-batch-return').hidden, true)
  assert.ok(!readonly.document.querySelector('#uniforms-active [data-transfer-unit]'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
