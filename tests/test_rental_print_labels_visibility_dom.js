'use strict'
/**
 * バーコード発行の一括ラベル印刷は、チェックが2個以上のときだけ出す（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

const wearer = {
  id: 7,
  customer_id: 1,
  name: 'ダミー太郎',
  employee_code: 'E1',
  staff_code: '',
  kana: '',
  department: '営業部',
  status: '在籍',
  site_id: 'site-a',
  notes: '',
  contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル', customer_product_ids: [10] }],
  contract_ids: [1],
  loan_count: 2,
  version: 1,
}
const loans = [
  { id: 70, unit_id: 700, wearer_id: 7, barcode: 'BC-1', size: 'M', customer_product_id: 10, product_id: 1, relation_type: '貸与', returned_date: null, unreturned: 0, contract_service_type: 'レンタル' },
  { id: 71, unit_id: 701, wearer_id: 7, barcode: 'BC-2', size: 'L', customer_product_id: 10, product_id: 1, relation_type: '貸与', returned_date: null, unreturned: 0, contract_service_type: 'レンタル' },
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
  const dom = new JSDOM(HTML, { url: 'http://local/rental/uniforms?customer_id=1', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() { this.open = false }
  window.confirm = () => true
  window.alert = () => {}
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  window.fetch = async (url) => {
    const u = String(url)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers: [{ id: 1, name: 'ダミー顧客甲', kana: '' }],
          products: [{ id: 1, name: '白衣', sizes: ['M', 'L'] }],
          handles: [{ id: 10, customer_id: 1, product_id: 1 }],
          sites: [{ id: 'site-a', customer_id: 1, name: '本店' }],
          presets: [],
          common_contracts: [],
          canWrite: true,
          canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/exchanges')) return { ok: true, json: async () => ({ rows: [] }) }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      if (q.get('entity') === 'wearers' && q.get('id')) {
        return { ok: true, json: async () => ({ rows: [wearer], total: 1, page: 1, pageSize: 50 }) }
      }
      if (q.get('entity') === 'wearers') {
        return { ok: true, json: async () => ({ rows: [wearer], total: 1, page: 1, pageSize: 50, site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 } }) }
      }
      if (q.get('entity') === 'loans') {
        return { ok: true, json: async () => ({ rows: loans, total: loans.length, page: 1, pageSize: 500 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: true, json: async () => ({ rows: [], total: 0 }) }
  }
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

function check(page, unitId, on) {
  const box = page.document.querySelector('#uniforms-active input[data-unit-check][value="' + unitId + '"]')
  assert.ok(box, 'checkbox ' + unitId)
  box.checked = on
  box.dispatchEvent(new page.window.Event('change', { bubbles: true }))
}

;(async () => {
  const page = await boot()
  page.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  assert.strictEqual(page.$('#print-labels').hidden, true)
  assert.strictEqual(page.$('#print-labels-hint').hidden, true)
  assert.ok(page.document.querySelector('#uniforms-active [data-print-unit="700"]'))

  check(page, 700, true)
  assert.strictEqual(page.$('#print-labels').hidden, true)
  assert.strictEqual(page.$('#print-labels-hint').hidden, true)

  check(page, 701, true)
  assert.strictEqual(page.$('#print-labels').hidden, false)
  assert.strictEqual(page.$('#print-labels-hint').hidden, false)
  assert.strictEqual(page.$('#print-labels-hint').textContent, '2 件選択中')
  assert.strictEqual(page.$('#units-print-bar').hidden, false)

  check(page, 701, false)
  assert.strictEqual(page.$('#print-labels').hidden, true)
  assert.strictEqual(page.$('#print-labels-hint').hidden, true)

  check(page, 700, false)
  assert.strictEqual(page.$('#print-labels').hidden, true)
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
