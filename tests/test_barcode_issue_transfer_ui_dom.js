'use strict'
/**
 * バーコード発行の顧客バー、異動処理ページのバーコード異動、メニュー名（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const DESK_APP = fs.readFileSync(path.join(ROOT, 'app.js'), 'utf8')

const customers = [
  { id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ', tradeTypes: ['レンタル'] },
  { id: 2, name: 'ダミー顧客乙', kana: 'ダミーオツ', tradeTypes: [] },
]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 16; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function makeFetch() {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers,
          products: [],
          handles: [],
          sites: [{ id: 'site-a', customer_id: 1, name: '本店' }],
          presets: [],
          common_contracts: [],
          canWrite: true,
          canImport: false,
          user: { name: '検証者' },
        }),
      }
    }
    if (u.startsWith('/api/rental/records?')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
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
    if (u.startsWith('/api/rental/exchanges')) {
      return { ok: true, json: async () => ({ rows: [] }) }
    }
    return { ok: true, json: async () => ({ rows: [], total: 0 }) }
  }
}

async function boot(search) {
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch()
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(INDEX.includes('/app.js?v=20270101_delay_shortage_rows'))
  assert.ok(!INDEX.includes('/app.js?v=20270101_barcode_issue_bar'))
  assert.ok(!INDEX.includes('/app.js?v=20270101_floor_delay'))
  assert.ok(INDEX.includes('/style.css?v=20270101_ship_org2'))
  assert.ok(INDEX.includes('/sheet.js?v=20270101_labeldesk_ui'))
  assert.ok(INDEX.includes('/account.js?v=20270101_labeldesk_perm'))
  assert.ok(INDEX.includes('id="nav-rental-transfers" hidden>異動処理</button>'))
  assert.ok(!INDEX.includes('id="nav-rental-transfers" hidden>異動一覧</button>'))
  assert.ok(DESK_APP.includes("rental-transfers':'異動処理'"))
  assert.ok(DESK_APP.includes('injectRentalDeskEmbedStyle(frame)'))
  assert.ok(!DESK_APP.includes('.rental-menu,.rental-brand,.page-title'))
  assert.ok(HTML_RAW.includes('href="/rental/transfer-schedules">異動処理</a>'))

  const processAt = HTML_RAW.indexOf('id="transfer-process"')
  const barcodeAt = HTML_RAW.indexOf('id="barcode-transfer-panel"')
  const listTitleAt = HTML_RAW.indexOf('id="transfer-list-title"')
  assert.ok(processAt >= 0 && barcodeAt > processAt && listTitleAt > barcodeAt)

  const issue = await boot('/rental/uniforms?embed=1&customer_id=1')
  assert.strictEqual(issue.$('.customer-banner').hidden, true)
  assert.ok(issue.$('.customer-banner').textContent.includes('SELECTED CUSTOMER'))
  assert.strictEqual(issue.$('#menu-customer-name').hidden, false)
  assert.strictEqual(issue.$('#menu-customer-value').textContent, 'ダミー顧客甲')
  assert.ok(issue.$('.rental-menu').contains(issue.$('#menu-customer-name')))
  assert.strictEqual(issue.$('#barcode-transfer-panel').hidden, true)
  issue.$('#menu-customer-name').click()
  await settle()
  assert.strictEqual(issue.$('#customer-list').open, true)
  issue.document.querySelector('[data-list-customer="2"]').click()
  await settle()
  assert.strictEqual(issue.$('#menu-customer-value').textContent, 'ダミー顧客乙')
  assert.strictEqual(issue.$('.customer-banner').hidden, true)

  const transfers = await boot('/rental/transfer-schedules?embed=1&customer_id=1')
  assert.strictEqual(transfers.$('#transfer-workspace').hidden, false)
  assert.strictEqual(transfers.$('#transfer-process').hidden, false)
  assert.strictEqual(transfers.$('#barcode-transfer-panel').hidden, false)
  const workspace = transfers.$('#transfer-workspace')
  const personnel = transfers.$('#personnel-transfer-frame')
  const product = transfers.$('#product-transfer-frame')
  assert.ok(personnel && personnel.contains(transfers.$('#transfer-process')))
  assert.ok(product && product.contains(transfers.$('#barcode-transfer-panel')))
  assert.ok(personnel.compareDocumentPosition(product) & transfers.window.Node.DOCUMENT_POSITION_FOLLOWING)
  const listTitle = transfers.$('#transfer-list-title')
  assert.ok(product.compareDocumentPosition(listTitle) & transfers.window.Node.DOCUMENT_POSITION_FOLLOWING)
  assert.ok(workspace.contains(personnel) && workspace.contains(product) && workspace.contains(listTitle))
  assert.strictEqual(transfers.document.querySelector('.rental-menu [data-tab="transfers"]').textContent, '異動処理')
  assert.strictEqual(transfers.document.title, '異動処理 | 指示書デスク')
  assert.strictEqual(transfers.$('#menu-customer-value').textContent, 'ダミー顧客甲')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
