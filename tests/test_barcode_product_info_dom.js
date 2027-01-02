'use strict'
/**
 * バーコード発行の商品情報パネル（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const PANEL = fs.readFileSync(path.join(ROOT, 'barcode-product-info.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [
  { id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ', tradeTypes: ['レンタル'] },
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

function infoPayload() {
  return {
    barcode: 'UNIT001',
    customer_id: 1,
    customer_name: 'ダミー顧客甲',
    site_id: 'site-a',
    site_name: '本店',
    department: '営業',
    wearer_id: 9,
    wearer_name: '山田太郎',
    size: 'M',
    inseam_cm: 78,
    status_flag: '待機 / 工場入荷',
    factory_flag: '工場入荷',
    return_flag: '貸与中',
    acquired_date: '2026-04-01',
    last_inbound_date: '2026-12-01',
    last_outbound_date: '2026-11-01',
    wash_count: 4,
    deleted_flag: 'なし',
    factory_flag_choices: ['工場入荷', '染み抜き', '染み抜き完了', '修理中', '修理完了', '破損交換', '履歴無し', '客先'],
    return_flag_choices: ['返却済', '貸与中'],
    permissions: {
      can_factory: true,
      can_return: true,
      can_delete: true,
      can_reissue: true,
      can_exchange: true,
      can_wearer: true,
    },
    print_unit: { barcode: 'UNIT001', size: 'M', customer_id: 1, wearer_name: '山田太郎' },
  }
}

async function boot() {
  const calls = []
  const dom = new JSDOM(HTML, { url: 'http://local/rental/uniforms?embed=1&customer_id=1', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.openBarcodeLabelPrint = () => { calls.push({ print: true }) }
  window.resolveLayout = (raw) => raw || {}
  window.prepareUnitFields = (unit) => ({ unit_barcode: unit.barcode, size: unit.size })
  window.fetch = async (url, opts) => {
    const u = typeof url === 'string' ? url : String(url)
    const method = (opts && opts.method) || 'GET'
    calls.push({ path: u, method, body: opts && opts.body })
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers,
          products: [{ id: 1, name: '白衣', sizes: ['M'] }],
          handles: [{ id: 10, customer_id: 1, product_id: 1 }],
          sites: [{ id: 'site-a', customer_id: 1, name: '本店' }],
          presets: [],
          common_contracts: [],
          canWrite: true,
          canImport: false,
          user: { name: '検証者' },
        }),
      }
    }
    if (u.startsWith('/api/rental/barcode-product') && method === 'GET') {
      return { ok: true, json: async () => infoPayload() }
    }
    if (u === '/api/rental/barcode-product' && method === 'POST') {
      const body = JSON.parse(opts.body)
      if (body.action === 'factory_flag') {
        return { ok: true, json: async () => Object.assign(infoPayload(), { factory_flag: body.status, status_flag: '待機 / ' + body.status }) }
      }
      if (body.action === 'reissue') {
        return { ok: true, json: async () => Object.assign(infoPayload(), { created: false }) }
      }
      if (body.action === 'delete') {
        return { ok: true, json: async () => Object.assign(infoPayload(), { deleted_flag: 'あり', permissions: Object.assign(infoPayload().permissions, { can_delete: false, can_factory: false, can_return: false, can_exchange: false }) }) }
      }
      return { ok: true, json: async () => infoPayload() }
    }
    if (u.startsWith('/api/rental/records?')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    if (u.startsWith('/api/rental/exchanges')) {
      return { ok: true, json: async () => ({ rows: [] }) }
    }
    return { ok: true, json: async () => ({ rows: [], total: 0 }) }
  }
  new window.Function(APP).call(window)
  new window.Function(PANEL).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s), calls }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/barcode-product-info.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/barcode-product-info.css?v=20270102_barcode_issue_merge2'))
  const page = await boot()
  const open = page.$('#barcode-product-open')
  assert.ok(open)
  assert.strictEqual(open.textContent, '商品情報')
  assert.strictEqual(open.previousElementSibling.id, 'menu-customer-name')
  open.click()
  await settle()
  const dlg = page.$('#barcode-product-dialog')
  assert.strictEqual(dlg.open, true)
  page.$('#barcode-product-code').value = 'UNIT001'
  page.$('#barcode-product-form').dispatchEvent(new page.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  const grid = page.$('#barcode-product-grid').textContent
  assert.ok(grid.includes('ダミー顧客甲'))
  assert.ok(grid.includes('本店'))
  assert.ok(grid.includes('営業'))
  assert.ok(grid.includes('山田太郎'))
  assert.ok(grid.includes('洗濯回数'))
  assert.ok(!grid.includes('選択回数'))
  assert.strictEqual(page.$('#barcode-product-factory').value, '工場入荷')
  assert.deepStrictEqual([...page.$('#barcode-product-factory').options].map((o) => o.value), [
    '工場入荷', '染み抜き', '染み抜き完了', '修理中', '修理完了', '破損交換', '履歴無し', '客先',
  ])
  assert.deepStrictEqual([...page.$('#barcode-product-return').options].map((o) => o.value), ['返却済', '貸与中'])
  page.$('#barcode-product-factory').value = '染み抜き'
  page.$('#barcode-product-factory').dispatchEvent(new page.window.Event('change'))
  await settle()
  assert.ok(page.calls.some((c) => c.method === 'POST' && String(c.body || '').includes('factory_flag')))
  page.$('#barcode-product-reissue').click()
  await settle()
  assert.ok(page.calls.some((c) => c.print))
  assert.ok(page.calls.some((c) => c.method === 'POST' && String(c.body || '').includes('reissue')))
  page.$('#barcode-product-delete').click()
  await settle()
  assert.ok(page.$('#barcode-product-grid').textContent.includes('あり'))
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
