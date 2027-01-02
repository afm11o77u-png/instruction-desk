'use strict'
/**
 * 着用者・制服の旧データ未取込ボタンと一覧（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [
  { id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' },
  { id: 2, name: 'ダミー顧客乙', kana: 'ダミーオツ' },
]
const sites = [{ id: 'site-a', customer_id: 1, name: '本店' }]
const wearers = [{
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
  contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
  contract_ids: [1],
  loan_count: 0,
  version: 1,
}]
const skippedByCustomer = {
  1: [{
    id: 11,
    customer_id: 1,
    wearer_id: 7,
    wearer_name: 'ダミー太郎',
    employee_code: 'E1',
    site_name: '本店',
    kid: 'K1',
    service_label: 'レンタル',
    barcode: 'SKIP-BC-1',
    old_product_code: 'OPOLD',
    old_product_name: '旧ジャンパー',
    old_size: 'LL',
    imported_at: '2026-12-19T10:00:00',
  }],
  2: [],
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 30; i++) {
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
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const customerId = Number(q.get('customer_id') || 0)
      if (entity === 'wearers' && q.get('id')) {
        const row = wearers.find((w) => String(w.id) === String(q.get('id')))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        const rows = wearers.filter((w) => w.customer_id === customerId)
        return {
          ok: true,
          json: async () => ({
            rows,
            total: rows.length,
            page: 1,
            pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: rows.length }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'idcode_skipped') {
        const source = customerId
          ? (skippedByCustomer[customerId] || [])
          : Object.keys(skippedByCustomer).flatMap((id) => skippedByCustomer[id] || [])
        const term = String(q.get('q') || '').trim()
        const rows = term
          ? source.filter((row) => [row.barcode, row.old_product_code, row.old_product_name, row.old_size, row.wearer_name, row.employee_code, row.site_name]
            .some((value) => String(value || '').includes(term)))
          : source
        const counts = {}
        source.forEach((row) => { counts[row.customer_id] = (counts[row.customer_id] || 0) + 1 })
        const customerCounts = Object.keys(counts).map((id) => ({
          customer_id: Number(id),
          customer_name: customers.find((c) => String(c.id) === String(id))?.name || ('顧客 #' + id),
          count: counts[id],
        }))
        return { ok: true, json: async () => ({ rows, total: source.length, page: 1, pageSize: rows.length, customers: customerCounts }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(customerId) {
  const dom = new JSDOM(HTML, {
    url: 'http://local/rental/uniforms?customer_id=' + customerId,
    runScripts: 'outside-only',
  })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch()
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(HTML.includes('id="idcode-skipped-open"'))
  assert.ok(HTML.includes('id="idcode-skipped-dialog"'))
  const customerAt = HTML.indexOf('id="menu-customer-name"')
  const buttonAt = HTML.indexOf('id="idcode-skipped-open"')
  const navAt = HTML.indexOf('id="customer-nav"')
  assert.ok(customerAt >= 0 && buttonAt > customerAt && navAt > buttonAt)

  const withRows = await boot(1)
  const openBtn = withRows.$('#idcode-skipped-open')
  assert.ok(openBtn)
  assert.strictEqual(openBtn.hidden, false)
  assert.strictEqual(openBtn.textContent, '旧データ未取込（1件）')
  openBtn.click()
  await settle()
  const dlg = withRows.$('#idcode-skipped-dialog')
  assert.strictEqual(dlg.open, true)
  assert.ok(withRows.$('#idcode-skipped-search'))
  const tableText = withRows.$('#idcode-skipped-rows').textContent
  assert.ok(tableText.includes('ダミー太郎'))
  assert.ok(tableText.includes('本店'))
  assert.ok(tableText.includes('レンタル'))
  assert.ok(tableText.includes('SKIP-BC-1'))
  assert.ok(tableText.includes('OPOLD'))
  assert.ok(tableText.includes('旧ジャンパー'))
  assert.ok(tableText.includes('LL'))
  assert.ok(tableText.includes('2026-12-19T10:00:00'))
  withRows.$('#idcode-skipped-close').click()
  assert.strictEqual(dlg.open, false)

  const other = await boot(2)
  const otherBtn = other.$('#idcode-skipped-open')
  assert.ok(otherBtn)
  assert.strictEqual(otherBtn.hidden, false)
  assert.strictEqual(otherBtn.textContent, '旧データ未取込（1件）')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
