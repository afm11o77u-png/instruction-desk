'use strict'
/**
 * バーコード発行の上メニューボタンと、顧客ごとの旧データ未取込（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const PANEL = fs.readFileSync(path.join(ROOT, 'barcode-product-info.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const CSS = fs.readFileSync(path.join(ROOT, 'rental_management/style.css'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [
  { id: 1, name: 'ダミー顧客甲', kana: '' },
  { id: 2, name: 'ダミー顧客乙', kana: '' },
]
const skipped = [
  { id: 11, customer_id: 1, wearer_name: 'ダミー太郎', employee_code: 'E1', site_name: '本店', service_label: 'レンタル', barcode: 'SKIP-A', old_product_code: 'OPA', old_product_name: '旧上着', old_size: 'M', imported_at: '2026-12-19T10:00:00', customer_name: 'ダミー顧客甲' },
  { id: 12, customer_id: 2, wearer_name: 'ダミー次郎', employee_code: 'E2', site_name: '支店', service_label: 'レンタル', barcode: 'SKIP-B', old_product_code: 'OPB', old_product_name: '旧ズボン', old_size: 'L', imported_at: '2026-12-18T10:00:00', customer_name: 'ダミー顧客乙' },
]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 24; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

async function boot() {
  const dom = new JSDOM(HTML, { url: 'http://local/rental/uniforms?embed=1&customer_id=1', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() { this.open = false }
  window.confirm = () => true
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  window.fetch = async (url) => {
    const u = String(url)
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
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/exchanges')) {
      return { ok: true, json: async () => ({ rows: [{ id: 4, old_barcode: 'UNIT001', wearer_name: 'ダミー太郎', site_name: '本店', department: '営業', product_name: '白衣', size: 'M', inseam_cm: '70', accepted_at: '2026-12-31' }] }) }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      if (q.get('entity') === 'idcode_skipped') {
        const customerId = Number(q.get('customer_id') || 0)
        const rows = customerId ? skipped.filter((row) => row.customer_id === customerId) : skipped
        return {
          ok: true,
          json: async () => ({
            rows,
            total: skipped.length,
            customers: [
              { customer_id: 1, customer_name: 'ダミー顧客甲', count: 1 },
              { customer_id: 2, customer_name: 'ダミー顧客乙', count: 1 },
            ],
          }),
        }
      }
      if (q.get('entity') === 'wearers') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50, site_counts: { sites: [], unassigned: 0 } }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: true, json: async () => ({ rows: [] }) }
  }
  new window.Function(APP).call(window)
  new window.Function(PANEL).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(CSS.includes('.rental-menu{') && CSS.includes('background:#2c624c'))
  assert.ok(CSS.includes('width:calc(100vw - 24px)'))
  const page = await boot()
  const customer = page.$('#menu-customer-name')
  const product = page.$('#barcode-product-open')
  const skippedBtn = page.$('#idcode-skipped-open')
  const exchangeBtn = page.$('#exchange-pending-open')
  assert.ok(product)
  assert.strictEqual(product.previousElementSibling, customer)
  assert.strictEqual(skippedBtn.previousElementSibling, product)
  assert.strictEqual(exchangeBtn.previousElementSibling, skippedBtn)
  assert.strictEqual(skippedBtn.hidden, false)
  assert.strictEqual(exchangeBtn.hidden, false)
  assert.ok(page.$('.rental-menu').contains(skippedBtn))
  assert.ok(page.$('.rental-menu').contains(exchangeBtn))

  skippedBtn.click()
  await settle()
  const dlg = page.$('#idcode-skipped-dialog')
  assert.strictEqual(dlg.open, true)
  const text = page.$('#idcode-skipped-rows').textContent
  assert.ok(text.includes('ダミー顧客甲（1件）'))
  assert.ok(text.includes('ダミー顧客乙（1件）'))
  const firstGroup = page.$('#idcode-skipped-rows tr.idcode-skipped-group')
  assert.ok(firstGroup.textContent.includes('ダミー顧客甲'))
  const filter = page.$('#idcode-skipped-customer')
  assert.ok(filter)
  filter.value = '2'
  filter.dispatchEvent(new page.window.Event('change', { bubbles: true }))
  const filtered = page.$('#idcode-skipped-rows').textContent
  assert.ok(filtered.includes('ダミー顧客乙（1件）'))
  assert.ok(!filtered.includes('SKIP-A'))
  assert.ok(filtered.includes('SKIP-B'))

  exchangeBtn.click()
  assert.strictEqual(page.$('#exchange-pending-dialog').open, true)
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
