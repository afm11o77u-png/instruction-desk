'use strict'
/**
 * 異動処理タブの人員異動／商品異動の枠と、商品異動の着用者の拠点・部署絞り込み（jsdom・ダミー応答のみ）。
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

const customers = [
  { id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' },
  { id: 2, name: 'ダミー顧客乙', kana: 'ダミーオツ' },
]
const sites = [
  { id: 'site-a', customer_id: 1, name: '本店' },
  { id: 'site-b', customer_id: 1, name: '札幌店' },
]
const wearersByCustomer = {
  1: [
    {
      id: 7, name: 'ダミー太郎', employee_code: 'E1', site_id: 'site-a', site_name: '本店',
      department: '営業部', status: '在籍', version: 3, contracts: [], contract_ids: [],
    },
    {
      id: 8, name: 'ダミー太郎', employee_code: 'E8', site_id: 'site-b', site_name: '札幌店',
      department: '総務部', status: '在籍', version: 1, contracts: [], contract_ids: [],
    },
    {
      id: 9, name: 'ダミー花子', employee_code: 'E9', site_id: 'site-b', site_name: '札幌店',
      department: '', status: '在籍', version: 1, contracts: [], contract_ids: [],
    },
  ],
  2: [
    {
      id: 21, name: 'ダミー次郎', employee_code: 'E21', site_id: '', site_name: '',
      department: '', status: '在籍', version: 1, contracts: [], contract_ids: [],
    },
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
    state.calls.push(u)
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
    if (u.startsWith('/api/rental/wearer_transfers')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, kind: 'scheduled' }) }
    }
    if (u.startsWith('/api/rental/wearer_transfer_process')) {
      const q = new URL(u, 'http://local').searchParams
      const customerId = Number(q.get('customer_id') || 0)
      const wearers = wearersByCustomer[customerId] || []
      const customerSites = sites.filter((site) => site.customer_id === customerId)
      return {
        ok: true,
        json: async () => ({
          customer_id: customerId,
          wearers,
          sites: customerSites.map((site) => ({ id: site.id, name: site.name, provisional: false })),
          departments: [],
          contracts: [],
          plan: null,
          can_write: true,
        }),
      }
    }
    if (u.startsWith('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      if (q.get('entity') === 'wearers') {
        const customerId = Number(q.get('customer_id') || 0)
        const rows = wearersByCustomer[customerId] || []
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search) {
  const state = { calls: [] }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.alert = () => {}
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

function optionNames(document) {
  return [...document.querySelectorAll('#barcode-transfer-wearer-options [data-barcode-transfer-wearer]')]
    .map((el) => (el.querySelector('.barcode-transfer-wearer-name') || el).textContent)
}

function optionMeta(document, wearerId) {
  const row = document.querySelector('#barcode-transfer-wearer-options [data-barcode-transfer-wearer="' + wearerId + '"]')
  return row ? (row.querySelector('small')?.textContent || '') : ''
}

function selectValues(select) {
  return [...select.options].map((opt) => opt.value)
}

;(async () => {
  assert.ok(HTML_RAW.includes('id="personnel-transfer-frame"'))
  assert.ok(HTML_RAW.includes('id="product-transfer-frame"'))
  assert.ok(HTML_RAW.includes('>人員異動</h3>'))
  assert.ok(HTML_RAW.includes('>商品異動</h3>'))
  assert.ok(HTML_RAW.includes('id="barcode-transfer-wearer-site"'))
  assert.ok(HTML_RAW.includes('id="barcode-transfer-wearer-department"'))
  const personnelAt = HTML_RAW.indexOf('id="personnel-transfer-frame"')
  const processAt = HTML_RAW.indexOf('id="transfer-process"')
  const productAt = HTML_RAW.indexOf('id="product-transfer-frame"')
  const barcodeAt = HTML_RAW.indexOf('id="barcode-transfer-panel"')
  const listAt = HTML_RAW.indexOf('id="transfer-list-title"')
  assert.ok(personnelAt >= 0 && processAt > personnelAt && productAt > processAt && barcodeAt > productAt && listAt > barcodeAt)
  const siteAt = HTML_RAW.indexOf('id="barcode-transfer-wearer-site"')
  const deptAt = HTML_RAW.indexOf('id="barcode-transfer-wearer-department"')
  const searchAt = HTML_RAW.indexOf('id="barcode-transfer-wearer-search"')
  assert.ok(siteAt >= 0 && deptAt > siteAt && searchAt > deptAt)
  assert.ok(CSS.includes('.transfer-kind-frame.contract-group'))
  assert.ok(CSS.includes('background:#eaf4ed'))
  assert.ok(HTML_RAW.includes('href="/rental/transfer-schedules">異動処理</a>'))

  const page = await boot('/rental/transfer-schedules?customer_id=1')
  assert.strictEqual(page.$('#personnel-transfer-frame').hidden, false)
  assert.strictEqual(page.$('#product-transfer-frame').hidden, false)
  assert.strictEqual(page.$('#personnel-transfer-frame').querySelector('h3').textContent, '人員異動')
  assert.strictEqual(page.$('#product-transfer-frame').querySelector('h3').textContent, '商品異動')
  assert.ok(page.$('#personnel-transfer-frame').contains(page.$('#transfer-process')))
  assert.ok(page.$('#product-transfer-frame').contains(page.$('#barcode-transfer-panel')))
  assert.strictEqual(page.$('#transfer-list-title').textContent, '異動予定')
  assert.strictEqual(page.document.querySelector('.rental-menu [data-tab="transfers"]').textContent, '異動処理')

  page.$('#barcode-transfer-wearer-btn').click()
  await settle()
  assert.strictEqual(page.$('#barcode-transfer-wearer-site').value, '')
  assert.strictEqual(page.$('#barcode-transfer-wearer-department').value, '')
  assert.deepStrictEqual(optionNames(page.document), ['ダミー太郎', 'ダミー太郎', 'ダミー花子'])
  assert.ok(optionMeta(page.document, '7').includes('本店'))
  assert.ok(optionMeta(page.document, '7').includes('営業部'))
  assert.ok(optionMeta(page.document, '8').includes('札幌店'))
  assert.ok(optionMeta(page.document, '8').includes('総務部'))
  assert.ok(optionMeta(page.document, '9').includes('札幌店'))
  assert.ok(!optionMeta(page.document, '9').includes('営業部'))

  const siteSelect = page.$('#barcode-transfer-wearer-site')
  const deptSelect = page.$('#barcode-transfer-wearer-department')
  assert.deepStrictEqual(selectValues(siteSelect), ['', 'site-a', 'site-b'])
  assert.ok(selectValues(deptSelect).includes('営業部'))
  assert.ok(selectValues(deptSelect).includes('総務部'))

  siteSelect.value = 'site-a'
  siteSelect.dispatchEvent(new page.window.Event('change', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(optionNames(page.document), ['ダミー太郎'])
  assert.deepStrictEqual(selectValues(deptSelect), ['', '営業部'])

  deptSelect.value = '営業部'
  deptSelect.dispatchEvent(new page.window.Event('change', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(optionNames(page.document), ['ダミー太郎'])

  page.$('#barcode-transfer-wearer-search').value = '花子'
  page.$('#barcode-transfer-wearer-search').dispatchEvent(new page.window.Event('input', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(optionNames(page.document), [])

  page.$('#barcode-transfer-wearer-search').value = '太郎'
  page.$('#barcode-transfer-wearer-search').dispatchEvent(new page.window.Event('input', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(optionNames(page.document), ['ダミー太郎'])

  siteSelect.value = 'site-b'
  siteSelect.dispatchEvent(new page.window.Event('change', { bubbles: true }))
  await settle()
  assert.strictEqual(deptSelect.value, '')
  assert.deepStrictEqual(selectValues(deptSelect), ['', '総務部'])
  page.$('#barcode-transfer-wearer-search').value = ''
  page.$('#barcode-transfer-wearer-search').dispatchEvent(new page.window.Event('input', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(optionNames(page.document), ['ダミー太郎', 'ダミー花子'])

  const noSite = await boot('/rental/transfer-schedules?customer_id=2')
  noSite.$('#barcode-transfer-wearer-btn').click()
  await settle()
  assert.deepStrictEqual(selectValues(noSite.$('#barcode-transfer-wearer-site')), [''])
  assert.deepStrictEqual(selectValues(noSite.$('#barcode-transfer-wearer-department')), [''])
  assert.deepStrictEqual(optionNames(noSite.document), ['ダミー次郎'])
  noSite.$('#barcode-transfer-wearer-site').value = ''
  noSite.$('#barcode-transfer-wearer-site').dispatchEvent(new noSite.window.Event('change', { bubbles: true }))
  noSite.$('#barcode-transfer-wearer-department').dispatchEvent(new noSite.window.Event('change', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(optionNames(noSite.document), ['ダミー次郎'])

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
