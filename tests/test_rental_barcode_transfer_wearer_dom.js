'use strict'
/**
 * 異動処理の着用者選択とバーコード一覧ポップアップ（jsdom・ダミー応答のみ）。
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
const products = [{ id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M', 'L'] }]
const handles = [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }]

const wearers = [
  {
    id: 7, name: 'ダミー太郎', employee_code: 'E1', site_id: 'site-a', site_name: '本店',
    department: '営業部', status: '在籍', version: 3,
    contracts: [{ id: 1, name: '夏契約' }], contract_ids: [1],
  },
  {
    id: 9, name: 'ダミー花子', employee_code: 'E9', site_id: 'site-b', site_name: '札幌店',
    department: '総務部', status: '在籍', version: 1,
    contracts: [{ id: 1, name: '夏契約' }], contract_ids: [1],
  },
]

function loan(overrides) {
  return Object.assign({
    id: 70,
    unit_id: 700,
    barcode: 'BC-IN',
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    custom_item_key: '',
    custom_item_name: '',
    contract_display_name: '作業ズボン',
    unreturned: 0,
    unit_status: '貸与中',
    returned_date: null,
    wearer_name: 'ダミー太郎',
  }, overrides)
}

const wearerLoans = {
  7: [
    loan({ id: 70, unit_id: 700, barcode: 'BC-IN', size: 'M' }),
    loan({ id: 71, unit_id: 701, barcode: 'BC-IN2', size: 'L' }),
    loan({ id: 72, unit_id: 702, barcode: 'BC-RET', size: 'M', returned_date: '2026-12-01', unit_status: '待機' }),
    loan({ id: 73, unit_id: 703, barcode: 'BC-UNRET', size: 'L', unreturned: 1 }),
  ],
  9: [
    loan({ id: 90, unit_id: 900, barcode: 'BC-HANAKO', size: 'M', wearer_name: 'ダミー花子' }),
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

function lookupPayload(barcode, wearer) {
  const found = (wearerLoans[wearer.id] || []).find((row) => row.barcode === barcode)
  if (!found) return null
  return {
    ok: true,
    unit_id: found.unit_id,
    loan_id: found.id,
    barcode: found.barcode,
    customer_id: 1,
    wearer_id: wearer.id,
    wearer_name: wearer.name,
    site_id: wearer.site_id,
    site_name: wearer.site_name,
    customer_product_id: found.customer_product_id,
    product_id: found.product_id,
    custom_item_name: '',
    size: found.size,
    transfer_scheduled_date: '',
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
          canWrite: true,
          canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/wearer_transfers')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, kind: 'scheduled' }) }
    }
    if (u.startsWith('/api/rental/wearer_transfer_process') && !(options && options.body)) {
      return {
        ok: true,
        json: async () => ({
          customer_id: 1,
          wearers,
          sites: sites.map((site) => ({ id: site.id, name: site.name, provisional: false })),
          departments: [],
          contracts: [{ id: 1, name: '夏契約', active: 1 }],
          plan: null,
          can_write: true,
        }),
      }
    }
    if (u.startsWith('/api/rental/unit_transfer_lookup')) {
      const q = new URL(u, 'http://local').searchParams
      const barcode = q.get('barcode')
      const wearer = wearers.find((row) => (wearerLoans[row.id] || []).some((item) => item.barcode === barcode))
      const found = wearer ? lookupPayload(barcode, wearer) : null
      if (!found) return { ok: false, json: async () => ({ error: '見つからない番号です。' }) }
      const loanRow = (wearerLoans[wearer.id] || []).find((item) => item.barcode === barcode)
      if (loanRow.returned_date || loanRow.unreturned) {
        return { ok: false, json: async () => ({ error: '使用中でない番号です。' }) }
      }
      return { ok: true, json: async () => found }
    }
    if (u.startsWith('/api/rental/unit_transfer_batch')) {
      const body = options && options.body ? JSON.parse(options.body) : {}
      state.unitTransferBatchCalls.push(body)
      return { ok: true, json: async () => ({ ok: true, kind: 'unit', count: (body.barcodes || []).length, status: 'applied' }) }
    }
    if (u.startsWith('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      if (entity === 'loans') {
        const wearerId = Number(q.get('wearer_id') || 0)
        const rows = wearerLoans[wearerId] || []
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 500 }) }
      }
      if (entity === 'wearers') {
        return { ok: true, json: async () => ({ rows: wearers, total: wearers.length, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search) {
  const state = { calls: [], unitTransferBatchCalls: [] }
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
  window.alert = () => {}
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, confirmations, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('id="barcode-transfer-wearer-btn"'))
  assert.ok(HTML_RAW.includes('id="barcode-transfer-wearer-dialog"'))
  assert.ok(HTML_RAW.includes('id="barcode-transfer-wearer-all"'))
  assert.ok(HTML_RAW.includes('全選択'))
  const lookupAt = HTML_RAW.indexOf('id="barcode-transfer-lookup-form"')
  const foundAt = HTML_RAW.indexOf('id="barcode-transfer-found"')
  const wearerAt = HTML_RAW.indexOf('id="barcode-transfer-wearer"')
  const openAt = HTML_RAW.indexOf('id="barcode-transfer-open"')
  assert.ok(lookupAt >= 0 && foundAt > lookupAt && openAt > foundAt && wearerAt > openAt)
  assert.ok(CSS.includes('.barcode-transfer-wearer'))

  const page = await boot('/rental/transfer-schedules?customer_id=1')
  assert.strictEqual(page.$('#barcode-transfer-panel').hidden, false)
  assert.ok(page.$('#barcode-transfer-wearer-btn'))
  page.$('#barcode-transfer-wearer-btn').click()
  await settle()
  assert.strictEqual(page.$('#barcode-transfer-wearer-pop').hidden, false)
  const optionNames = [...page.document.querySelectorAll('#barcode-transfer-wearer-options [data-barcode-transfer-wearer]')].map((el) => (el.querySelector('.barcode-transfer-wearer-name') || el).textContent)
  assert.deepStrictEqual(optionNames, ['ダミー太郎', 'ダミー花子'])

  page.$('#barcode-transfer-wearer-search').value = '花子'
  page.$('#barcode-transfer-wearer-search').dispatchEvent(new page.window.Event('input', { bubbles: true }))
  await settle()
  const filtered = [...page.document.querySelectorAll('#barcode-transfer-wearer-options [data-barcode-transfer-wearer]')].map((el) => (el.querySelector('.barcode-transfer-wearer-name') || el).textContent)
  assert.deepStrictEqual(filtered, ['ダミー花子'])

  page.$('#barcode-transfer-wearer-search').value = ''
  page.$('#barcode-transfer-wearer-search').dispatchEvent(new page.window.Event('input', { bubbles: true }))
  await settle()
  page.document.querySelector('[data-barcode-transfer-wearer="7"]').click()
  await settle()
  assert.strictEqual(page.$('#barcode-transfer-wearer-dialog').open, true)
  assert.ok(page.$('#barcode-transfer-wearer-name').textContent.includes('ダミー太郎'))
  const popupText = page.$('#barcode-transfer-wearer-rows').textContent
  assert.ok(popupText.includes('BC-IN'), popupText)
  assert.ok(popupText.includes('BC-IN2'), popupText)
  assert.ok(popupText.includes('作業ズボン'), popupText)
  assert.ok(popupText.includes('M'), popupText)
  assert.ok(popupText.includes('L'), popupText)
  assert.ok(popupText.includes('使用中'), popupText)
  assert.ok(popupText.includes('返却済'), popupText)
  assert.ok(popupText.includes('未返却'), popupText)
  const returnedCheck = page.document.querySelector('[data-barcode-transfer-wearer-check][value="BC-RET"]')
  const unreturnedCheck = page.document.querySelector('[data-barcode-transfer-wearer-check][value="BC-UNRET"]')
  assert.strictEqual(returnedCheck.disabled, true)
  assert.strictEqual(unreturnedCheck.disabled, true)

  page.$('#barcode-transfer-wearer-all').checked = true
  page.$('#barcode-transfer-wearer-all').dispatchEvent(new page.window.Event('change', { bubbles: true }))
  await settle()
  assert.strictEqual(page.document.querySelector('[data-barcode-transfer-wearer-check][value="BC-IN"]').checked, true)
  assert.strictEqual(page.document.querySelector('[data-barcode-transfer-wearer-check][value="BC-IN2"]').checked, true)
  assert.strictEqual(returnedCheck.checked, false)

  page.document.querySelector('[data-barcode-transfer-wearer-check][value="BC-IN2"]').checked = false
  page.document.querySelector('[data-barcode-transfer-wearer-check][value="BC-IN2"]').dispatchEvent(new page.window.Event('change', { bubbles: true }))
  await settle()
  page.$('#barcode-transfer-wearer-confirm').click()
  await settle()
  assert.strictEqual(page.$('#barcode-transfer-wearer-dialog').open, false)
  assert.strictEqual(page.document.querySelectorAll('#barcode-transfer-rows tr').length, 1)
  assert.ok(page.$('#barcode-transfer-rows').textContent.includes('BC-IN'))
  assert.ok(!page.$('#barcode-transfer-rows').textContent.includes('BC-IN2'))

  page.$('#barcode-transfer-code').value = 'BC-IN2'
  page.$('#barcode-transfer-lookup-form').dispatchEvent(new page.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(page.document.querySelectorAll('#barcode-transfer-rows tr').length, 2)
  assert.ok(page.$('#barcode-transfer-rows').textContent.includes('BC-IN2'))
  page.document.querySelector('[data-barcode-transfer-remove="BC-IN"]').click()
  await settle()
  assert.strictEqual(page.document.querySelectorAll('#barcode-transfer-rows tr').length, 1)
  assert.ok(!page.document.querySelector('[data-barcode-transfer-row="BC-IN"]'))
  assert.ok(page.document.querySelector('[data-barcode-transfer-row="BC-IN2"]'))

  page.$('#barcode-transfer-wearer-btn').click()
  await settle()
  page.document.querySelector('[data-barcode-transfer-wearer="7"]').click()
  await settle()
  page.$('#barcode-transfer-wearer-all').checked = true
  page.$('#barcode-transfer-wearer-all').dispatchEvent(new page.window.Event('change', { bubbles: true }))
  page.$('#barcode-transfer-wearer-confirm').click()
  await settle()
  assert.strictEqual(page.document.querySelectorAll('#barcode-transfer-rows tr').length, 2)
  page.$('#barcode-transfer-open').click()
  await settle()
  assert.strictEqual(page.$('#unit-transfer-dialog').open, true)
  page.$('#unit-transfer-date').value = '2026-12-20'
  page.$('#unit-transfer-site').value = 'site-b'
  page.$('#unit-transfer-site').dispatchEvent(new page.window.Event('change', { bubbles: true }))
  await settle()
  page.$('#unit-transfer-wearer').value = '9'
  page.$('#unit-transfer-form').dispatchEvent(new page.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(page.state.unitTransferBatchCalls.length, 1)
  assert.deepStrictEqual(page.state.unitTransferBatchCalls[0].barcodes, ['BC-IN2', 'BC-IN'])

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
