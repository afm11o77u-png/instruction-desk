'use strict'
/**
 * バーコード番号入力、一覧の異動ボタン、全顧客の異動予定・異動一覧（jsdom・ダミー応答のみ）。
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

function futureIso(days) {
  const now = new Date()
  now.setDate(now.getDate() + days)
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return now.getFullYear() + '-' + month + '-' + day
}

const FUTURE_TRANSFER_DATE = futureIso(30)

const customers = [
  { id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' },
  { id: 2, name: 'ダミー顧客乙', kana: 'ダミーオツ' },
]
const sites = [
  { id: 'site-a', customer_id: 1, name: '本店' },
  { id: 'site-b', customer_id: 1, name: '札幌店' },
  { id: 'site-d', customer_id: 2, name: '函館店' },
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
    joined_date: '2024-04-01',
    service_start_date: '2024-04-15',
    left_date: '',
    leave_scheduled_date: '',
    transfer_scheduled_date: '',
    size_notes: '',
    name_label: 'ダミー太郎',
    barcode_color: '青',
    name_color: '黒',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 1,
    version: 3,
    unreturned_count: 0,
    retired_in_use: false,
    items: [],
  }, overrides)
}

const destWearer = wearer({
  id: 9,
  name: 'ダミー花子',
  employee_code: 'E9',
  site_id: 'site-b',
})

const loan = {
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
    if (u.startsWith('/api/rental/wearer_transfers')) {
      const q = new URL(u, 'http://local').searchParams
      const kind = q.get('kind')
      return { ok: true, json: async () => state.transferLists[kind] || { rows: [], total: 0, kind } }
    }
    if (u.startsWith('/api/rental/wearer_transfer_process')) {
      return {
        ok: true,
        json: async () => ({
          customer_id: 1,
          wearers: [],
          sites: [],
          departments: [],
          contracts: [],
          plan: null,
          can_write: state.canWrite !== false,
        }),
      }
    }
    if (u.startsWith('/api/rental/unit_transfer_lookup')) {
      const q = new URL(u, 'http://local').searchParams
      const barcode = q.get('barcode')
      if (state.lookupError) {
        return { ok: false, json: async () => ({ error: state.lookupError }) }
      }
      if (barcode === 'BC-IDLE') {
        return { ok: false, json: async () => ({ error: '使用中でない番号です。' }) }
      }
      if (barcode === 'BC-OTHER') {
        return { ok: false, json: async () => ({ error: 'この顧客のバーコードではありません。' }) }
      }
      const found = state.lookupRows[barcode]
      if (!found) {
        return { ok: false, json: async () => ({ error: '見つからない番号です。' }) }
      }
      return { ok: true, json: async () => found }
    }
    if (u.startsWith('/api/rental/unit_transfer_batch')) {
      const body = options && options.body ? JSON.parse(options.body) : {}
      state.unitTransferBatchCalls.push(body)
      if (state.unitTransferBatchError) {
        return { ok: false, json: async () => ({ error: state.unitTransferBatchError }) }
      }
      return { ok: true, json: async () => ({ ok: true, kind: 'unit', count: (body.barcodes || []).length, status: 'applied' }) }
    }
    if (u.startsWith('/api/rental/unit_transfer')) {
      const body = options && options.body ? JSON.parse(options.body) : {}
      state.unitTransferCalls.push(body)
      if (state.unitTransferError) {
        return { ok: false, json: async () => ({ error: state.unitTransferError }) }
      }
      return { ok: true, json: async () => ({ ok: true, id: body.transfer_id || 41, kind: 'unit' }) }
    }
    if (u.startsWith('/api/rental/wearer_transfer')) {
      const body = options && options.body ? JSON.parse(options.body) : {}
      state.transferCalls.push(body)
      return { ok: true, json: async () => ({ ok: true, id: body.transfer_id || 11 }) }
    }
    if (u.startsWith('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      if (entity === 'wearers' && q.get('id')) {
        return { ok: true, json: async () => ({ rows: [wearer()], total: 1, page: 1, pageSize: 50 }) }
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
      if (entity === 'loans') {
        return { ok: true, json: async () => ({ rows: [loan], total: 1, page: 1, pageSize: 500 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, { canWrite = true, rosterPayload, transferLists, lookupError } = {}) {
  const state = {
    calls: [],
    transferCalls: [],
    unitTransferCalls: [],
    unitTransferBatchCalls: [],
    unitTransferBatchError: '',
    lookupRows: {
      'BC-IN': {
        ok: true,
        unit_id: 700,
        loan_id: 70,
        barcode: 'BC-IN',
        customer_id: 1,
        wearer_id: 7,
        wearer_name: 'ダミー太郎',
        site_id: 'site-a',
        site_name: '本店',
        customer_product_id: 10,
        product_id: 1,
        custom_item_name: '',
        transfer_scheduled_date: '',
      },
      'BC-IN2': {
        ok: true,
        unit_id: 701,
        loan_id: 71,
        barcode: 'BC-IN2',
        customer_id: 1,
        wearer_id: 7,
        wearer_name: 'ダミー太郎',
        site_id: 'site-a',
        site_name: '本店',
        customer_product_id: 10,
        product_id: 1,
        custom_item_name: '',
        transfer_scheduled_date: '',
      },
    },
    canWrite,
    lookupError: lookupError || '',
    rosterPayload: rosterPayload || {
      rows: [wearer()],
      total: 1,
      products: [],
      departments: ['営業部'],
      department_unassigned_count: 0,
      site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
    },
    transferLists: transferLists || {
      scheduled: {
        kind: 'scheduled',
        total: 2,
        rows: [
          {
            id: 21, kind: 'wearer', customer_id: 1, customer_name: 'ダミー顧客甲', wearer_id: 7,
            wearer_name: 'ダミー太郎', barcode: '', from_wearer_name: '', to_wearer_name: '',
            transfer_date: FUTURE_TRANSFER_DATE, from_site_name: '本店', to_site_name: '札幌店',
          },
          {
            id: 41, kind: 'unit', customer_id: 2, customer_name: 'ダミー顧客乙', wearer_id: 8,
            wearer_name: 'ダミー次郎', barcode: 'BC-OTSU', from_wearer_name: 'ダミー次郎',
            to_wearer_name: 'ダミー春子', transfer_date: FUTURE_TRANSFER_DATE,
            from_site_name: '函館店', to_site_name: '函館店',
          },
        ],
      },
      applied: {
        kind: 'applied',
        total: 1,
        rows: [
          {
            id: 51, kind: 'unit', customer_id: 1, customer_name: 'ダミー顧客甲', wearer_id: 7,
            wearer_name: 'ダミー太郎', barcode: 'BC-IN', from_wearer_name: 'ダミー太郎',
            to_wearer_name: 'ダミー花子', transfer_date: '2026-12-20',
            from_site_name: '本店', to_site_name: '札幌店',
          },
        ],
      },
    },
  }
  const confirmations = []
  const alerts = []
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
  window.alert = (message) => { alerts.push(String(message || '')) }
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, confirmations, alerts, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270101_exchange_pending_btn'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270101_exchange_pending_btn'))
  assert.ok(HTML_RAW.includes('id="barcode-transfer-panel"'))
  assert.ok(HTML_RAW.includes('id="barcode-transfer-code"'))
  assert.ok(HTML_RAW.includes('id="unit-transfer-dialog"'))
  const processAt = HTML_RAW.indexOf('id="transfer-process"')
  const barcodeAt = HTML_RAW.indexOf('id="barcode-transfer-panel"')
  const listTitleAt = HTML_RAW.indexOf('id="transfer-list-title"')
  assert.ok(processAt >= 0 && barcodeAt > processAt && listTitleAt > barcodeAt)
  assert.ok(!HTML_RAW.split('id="ledger"')[1].split('id="unassigned-panel"')[0].includes('id="barcode-transfer-panel"'))
  assert.ok(CSS.includes('#barcode-transfer-panel') || CSS.includes('.barcode-transfer-panel'))

  const uniforms = await boot('/rental/uniforms?customer_id=1')
  assert.strictEqual(uniforms.$('#barcode-transfer-panel').hidden, true)
  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  const transferBtn = uniforms.document.querySelector('#uniforms-active [data-transfer-unit="700"]')
  assert.ok(transferBtn)
  assert.strictEqual(transferBtn.textContent, '異動')

  const transfers = await boot('/rental/transfer-schedules?customer_id=1')
  assert.strictEqual(transfers.$('#barcode-transfer-panel').hidden, false)
  transfers.$('#barcode-transfer-code').value = 'BC-IN'
  transfers.$('#barcode-transfer-lookup-form').dispatchEvent(new transfers.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  const foundText = transfers.$('#barcode-transfer-rows').textContent
  assert.ok(foundText.includes('BC-IN'), foundText)
  assert.ok(foundText.includes('ダミー太郎'), foundText)
  assert.ok(foundText.includes('本店'), foundText)
  assert.ok(foundText.includes('作業ズボン'), foundText)
  assert.strictEqual(transfers.$('#barcode-transfer-code').value, '')
  transfers.$('#barcode-transfer-code').value = 'BC-IN2'
  transfers.$('#barcode-transfer-lookup-form').dispatchEvent(new transfers.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  const queued = transfers.$('#barcode-transfer-rows').textContent
  assert.ok(queued.includes('BC-IN'), queued)
  assert.ok(queued.includes('BC-IN2'), queued)
  assert.ok(transfers.$('#barcode-transfer-found-count').textContent.includes('2'))
  transfers.$('#barcode-transfer-code').value = 'BC-IN'
  transfers.$('#barcode-transfer-lookup-form').dispatchEvent(new transfers.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(transfers.$('#barcode-transfer-lookup-status').textContent.includes('すでに一覧にあります'))
  assert.strictEqual(transfers.document.querySelectorAll('#barcode-transfer-rows tr').length, 2)
  transfers.document.querySelector('[data-barcode-transfer-remove="BC-IN2"]').click()
  await settle()
  assert.strictEqual(transfers.document.querySelectorAll('#barcode-transfer-rows tr').length, 1)
  assert.ok(!transfers.$('#barcode-transfer-rows').textContent.includes('BC-IN2'))
  transfers.$('#barcode-transfer-code').value = 'BC-IN2'
  transfers.$('#barcode-transfer-lookup-form').dispatchEvent(new transfers.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  transfers.$('#barcode-transfer-open').click()
  await settle()
  assert.strictEqual(transfers.$('#unit-transfer-dialog').open, true)
  assert.ok(transfers.$('#unit-transfer-summary').textContent.includes('2'))
  assert.ok(transfers.$('#unit-transfer-batch-list').textContent.includes('BC-IN'))
  assert.ok(transfers.$('#unit-transfer-batch-list').textContent.includes('BC-IN2'))
  transfers.$('#unit-transfer-date').value = '2026-12-20'
  transfers.$('#unit-transfer-site').value = 'site-b'
  transfers.$('#unit-transfer-site').dispatchEvent(new transfers.window.Event('change', { bubbles: true }))
  await settle()
  const wearerOptions = [...transfers.$('#unit-transfer-wearer').options].map((opt) => opt.value).filter(Boolean)
  assert.deepStrictEqual(wearerOptions, ['9'])
  transfers.$('#unit-transfer-wearer').value = '9'
  transfers.$('#unit-transfer-form').dispatchEvent(new transfers.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(transfers.confirmations.length >= 1)
  assert.ok(transfers.confirmations.some((text) => text.includes('2件')))
  assert.strictEqual(transfers.state.unitTransferBatchCalls.length, 1)
  assert.deepStrictEqual(transfers.state.unitTransferBatchCalls[0].barcodes, ['BC-IN', 'BC-IN2'])
  assert.strictEqual(transfers.state.unitTransferBatchCalls[0].to_wearer_id, 9)
  assert.strictEqual(transfers.state.unitTransferBatchCalls[0].to_site_id, 'site-b')
  assert.strictEqual(transfers.state.unitTransferBatchCalls[0].customer_id, 1)
  assert.strictEqual(transfers.state.unitTransferCalls.length, 0)
  assert.strictEqual(transfers.$('#barcode-transfer-found').hidden, true)

  const failedBatch = await boot('/rental/transfer-schedules?customer_id=1')
  failedBatch.state.unitTransferBatchError = '次のバーコードは異動できないため、1枚も保存していません。\nBC-IN2: すでに異動予定があります。先に取り消してください。'
  failedBatch.$('#barcode-transfer-code').value = 'BC-IN'
  failedBatch.$('#barcode-transfer-lookup-form').dispatchEvent(new failedBatch.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  failedBatch.$('#barcode-transfer-code').value = 'BC-IN2'
  failedBatch.$('#barcode-transfer-lookup-form').dispatchEvent(new failedBatch.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  failedBatch.$('#barcode-transfer-open').click()
  await settle()
  failedBatch.$('#unit-transfer-date').value = '2026-12-20'
  failedBatch.$('#unit-transfer-site').value = 'site-b'
  failedBatch.$('#unit-transfer-site').dispatchEvent(new failedBatch.window.Event('change', { bubbles: true }))
  await settle()
  failedBatch.$('#unit-transfer-wearer').value = '9'
  failedBatch.$('#unit-transfer-form').dispatchEvent(new failedBatch.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(failedBatch.$('#unit-transfer-error').textContent.includes('BC-IN2'))
  assert.ok(failedBatch.$('#unit-transfer-error').textContent.includes('すでに異動予定があります'))
  assert.strictEqual(failedBatch.document.querySelectorAll('#barcode-transfer-rows tr').length, 2)
  assert.strictEqual(failedBatch.$('#barcode-transfer-found').hidden, false)

  const lookupFail = await boot('/rental/transfer-schedules?customer_id=1')
  lookupFail.$('#barcode-transfer-code').value = 'BC-IN'
  lookupFail.$('#barcode-transfer-lookup-form').dispatchEvent(new lookupFail.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  lookupFail.$('#barcode-transfer-code').value = 'BC-IDLE'
  lookupFail.$('#barcode-transfer-lookup-form').dispatchEvent(new lookupFail.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(lookupFail.$('#barcode-transfer-lookup-error').textContent.includes('使用中でない番号です'))
  lookupFail.$('#barcode-transfer-code').value = 'BC-OTHER'
  lookupFail.$('#barcode-transfer-lookup-form').dispatchEvent(new lookupFail.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(lookupFail.$('#barcode-transfer-lookup-error').textContent.includes('この顧客のバーコードではありません'))
  assert.strictEqual(lookupFail.document.querySelectorAll('#barcode-transfer-rows tr').length, 1)

  const switched = await boot('/rental/transfer-schedules?customer_id=1')
  switched.$('#barcode-transfer-code').value = 'BC-IN'
  switched.$('#barcode-transfer-lookup-form').dispatchEvent(new switched.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(switched.document.querySelectorAll('#barcode-transfer-rows tr').length, 1)
  switched.$('#menu-customer-name').click()
  await settle()
  switched.document.querySelector('[data-list-customer="2"]').click()
  await settle()
  assert.strictEqual(switched.$('#barcode-transfer-found').hidden, true)
  assert.strictEqual((switched.$('#barcode-transfer-rows').textContent || '').trim(), '')

  const fromList = await boot('/rental/uniforms?customer_id=1')
  fromList.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  fromList.document.querySelector('#uniforms-active [data-transfer-unit="700"]').click()
  await settle()
  assert.strictEqual(fromList.$('#unit-transfer-dialog').open, true)
  fromList.$('#unit-transfer-date').value = '2026-12-20'
  fromList.$('#unit-transfer-site').value = 'site-b'
  fromList.$('#unit-transfer-site').dispatchEvent(new fromList.window.Event('change', { bubbles: true }))
  await settle()
  fromList.$('#unit-transfer-wearer').value = '9'
  fromList.$('#unit-transfer-form').dispatchEvent(new fromList.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(fromList.state.unitTransferCalls[0].unit_id, 700)
  assert.strictEqual(fromList.state.unitTransferCalls.length, 1)
  assert.strictEqual(fromList.state.unitTransferBatchCalls.length, 0)
  assert.ok(!fromList.confirmations[0].includes('件のバーコード'))

  const missing = await boot('/rental/transfer-schedules?customer_id=1')
  missing.$('#barcode-transfer-code').value = 'BC-NONE'
  missing.$('#barcode-transfer-lookup-form').dispatchEvent(new missing.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.ok(missing.$('#barcode-transfer-lookup-error').textContent.includes('見つからない番号です'))
  assert.strictEqual(missing.$('#barcode-transfer-found').hidden, true)

  const readonly = await boot('/rental/uniforms?customer_id=1', { canWrite: false })
  assert.strictEqual(readonly.$('#barcode-transfer-panel').hidden, true)
  const readonlyTransfers = await boot('/rental/transfer-schedules?customer_id=1', { canWrite: false })
  assert.strictEqual(readonlyTransfers.$('#barcode-transfer-panel').hidden, true)
  readonly.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  assert.ok(!readonly.document.querySelector('#uniforms-active [data-transfer-unit]'))

  const roster = await boot('/rental/wearers?customer_id=1')
  roster.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  const rosterBtn = roster.document.querySelector('#wearer-roster-dialog-loans [data-transfer-unit="700"]')
  assert.ok(rosterBtn)
  rosterBtn.click()
  await settle()
  assert.strictEqual(roster.$('#unit-transfer-dialog').open, true)
  roster.$('#unit-transfer-date').value = '2026-12-20'
  roster.$('#unit-transfer-site').value = 'site-b'
  roster.$('#unit-transfer-site').dispatchEvent(new roster.window.Event('change', { bubbles: true }))
  await settle()
  roster.$('#unit-transfer-wearer').value = '9'
  roster.$('#unit-transfer-form').dispatchEvent(new roster.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(roster.state.unitTransferCalls[0].barcode, 'BC-IN')

  const rosterReadonly = await boot('/rental/wearers?customer_id=1', { canWrite: false })
  rosterReadonly.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  assert.ok(!rosterReadonly.document.querySelector('#wearer-roster-dialog-loans [data-transfer-unit]'))

  const schedules = await boot('/rental/transfer-schedules')
  const scheduleText = schedules.$('#transfer-list-rows').textContent
  assert.ok(scheduleText.includes('ダミー顧客甲'), scheduleText)
  assert.ok(scheduleText.includes('ダミー顧客乙'), scheduleText)
  assert.ok(scheduleText.includes('BC-OTSU'), scheduleText)
  assert.ok(scheduleText.includes('ダミー次郎'), scheduleText)
  assert.ok(scheduleText.includes('ダミー春子'), scheduleText)
  assert.ok(schedules.document.querySelector('[data-cancel-transfer="21"]'))
  schedules.document.querySelector('[data-transfer-kind="unit"] [data-cancel-transfer="41"]').click()
  await settle()
  assert.ok(schedules.confirmations.length >= 1)
  assert.strictEqual(schedules.state.unitTransferCalls[0].action, 'cancel')
  assert.strictEqual(schedules.state.unitTransferCalls[0].transfer_id, 41)

  const applied = await boot('/rental/transfers')
  assert.ok(applied.$('#transfer-list-rows').textContent.includes('BC-IN'))
  applied.document.querySelector('[data-cancel-transfer="51"]').click()
  await settle()
  assert.strictEqual(applied.state.unitTransferCalls[0].action, 'cancel')
  assert.strictEqual(applied.state.unitTransferCalls[0].transfer_id, 51)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
