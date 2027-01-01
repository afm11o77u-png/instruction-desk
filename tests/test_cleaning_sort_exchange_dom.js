'use strict'
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort.html'), 'utf8')
const OUTBOUND_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort-outbound.html'), 'utf8')
const SRC = fs.readFileSync(path.join(ROOT, 'cleaning-sort.js'), 'utf8')
const RENTAL_HTML = fs.readFileSync(path.join(ROOT, 'rental_management', 'index.html'), 'utf8')

assert.ok(HTML.includes('id="cs-exchange"'))
assert.ok(OUTBOUND_HTML.includes('id="cs-exchange"'))
assert.ok(OUTBOUND_HTML.includes('id="cs-exchange-list-open"'))
assert.ok(OUTBOUND_HTML.includes('交換一覧'))
assert.ok(RENTAL_HTML.includes('id="exchange-pending-open"'))
assert.ok(RENTAL_HTML.includes('id="exchange-pending-dialog"'))
assert.ok(RENTAL_HTML.includes('交換待ち（0件）'))
assert.ok(!RENTAL_HTML.includes('id="exchange-pending-panel"'))
assert.ok(!RENTAL_HTML.includes('data-exchange-cancel'))

function jsonResponse(status, body) {
  return Promise.resolve({
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  })
}

async function openPage(html, direction) {
  const calls = []
  const exchanges = []
  const dom = new JSDOM(html, {
    url: direction === '出荷' ? 'http://localhost/cleaning-sort/outbound' : 'http://localhost/cleaning-sort',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    beforeParse(window) {
      window.fetch = async (url, options) => {
        const href = String(url)
        calls.push({ href, body: options && options.body ? JSON.parse(options.body) : null })
        if (href === '/api/me') return jsonResponse(200, { user: { name: '現場担当', must_change: 0 } })
        if (href === '/api/cleaning-sort/history') return jsonResponse(200, { rows: [], unconfirmed_inbound: 0, unconfirmed_outbound: 0 })
        if (href === '/api/cleaning-sort/inbound-customer') return jsonResponse(200, { inbound_customer_id: 1, inbound_customer_name: '顧客A', inbound_scope_level: 'customer' })
        if (href === '/api/cleaning-sort/outbound-customer') return jsonResponse(200, { outbound_customer_id: 1, outbound_customer_name: '顧客A', outbound_scope_level: 'customer' })
        if (href === '/api/cleaning-sort/match') return jsonResponse(200, { customers: [] })
        if (href === '/api/cleaning-sort/confirmations') return jsonResponse(200, { rows: [] })
        if (href === '/api/cleaning-sort/unconfirmed-inbound') return jsonResponse(200, { rows: [] })
        if (href === '/api/cleaning-sort/outbound-compare') {
          return jsonResponse(200, {
            outbound_customer_id: 1, outbound_customer_name: '顧客A', outbound_scope_level: 'customer',
            products: [], inbound_count: 0, outbound_count: 0, matched: false,
            inbound_barcodes: [], outbound_barcodes: [], remaining_inbound_count: 0, remaining_inbound_barcodes: [],
          })
        }
        if (href === '/api/cleaning-sort/exchanges' && (!options || !options.method || options.method === 'GET')) {
          return jsonResponse(200, { rows: exchanges })
        }
        if (href === '/api/cleaning-sort/exchanges' && options && options.method === 'POST') {
          const body = JSON.parse(options.body)
          const row = {
            id: 1, old_barcode: body.barcode, customer_name: '顧客A', wearer_name: '着用者A',
            product_name: '白衣', size: 'M', accepted_at: '2026-12-31 10:00:00', status: '交換待ち',
            can_cancel: true, site_name: '札幌店',
          }
          exchanges.push(row)
          return jsonResponse(200, row)
        }
        if (href === '/api/cleaning-sort/exchange-cancel') {
          exchanges.splice(0, exchanges.length)
          return jsonResponse(200, { ok: true })
        }
        return jsonResponse(404, { error: '見つかりません。' })
      }
      window.confirm = () => true
    },
  })
  dom.window.eval(SRC)
  await new Promise((resolve) => setTimeout(resolve, 30))
  return { dom, calls, exchanges }
}

async function main() {
  const inbound = await openPage(HTML, '入荷')
  const inboundDoc = inbound.dom.window.document
  inboundDoc.getElementById('cs-exchange').click()
  inboundDoc.getElementById('cs-barcode').value = 'UNIT001'
  inboundDoc.getElementById('cs-scan-form').dispatchEvent(new inbound.dom.window.Event('submit', { bubbles: true, cancelable: true }))
  await new Promise((resolve) => setTimeout(resolve, 30))
  const accept = inbound.calls.find((call) => call.href === '/api/cleaning-sort/exchanges' && call.body)
  assert.ok(accept)
  assert.strictEqual(accept.body.barcode, 'UNIT001')
  assert.strictEqual(accept.body.page, '入荷')
  assert.ok(inboundDoc.getElementById('cs-message').textContent.includes('交換待ち'))

  const outbound = await openPage(OUTBOUND_HTML, '出荷')
  const outboundDoc = outbound.dom.window.document
  outboundDoc.getElementById('cs-exchange').click()
  outboundDoc.getElementById('cs-barcode').value = 'UNIT001'
  outboundDoc.getElementById('cs-scan-form').dispatchEvent(new outbound.dom.window.Event('submit', { bubbles: true, cancelable: true }))
  await new Promise((resolve) => setTimeout(resolve, 30))
  outboundDoc.getElementById('cs-exchange-list-open').click()
  await new Promise((resolve) => setTimeout(resolve, 30))
  assert.strictEqual(outboundDoc.getElementById('cs-exchange-list-popup').hidden, false)
  assert.ok(outboundDoc.getElementById('cs-exchange-list-rows').textContent.includes('UNIT001'))
  assert.ok(outboundDoc.getElementById('cs-exchange-list-rows').textContent.includes('取り消す'))
  outboundDoc.querySelector('[data-exchange-cancel-id]').click()
  await new Promise((resolve) => setTimeout(resolve, 30))
  assert.ok(outbound.calls.some((call) => call.href === '/api/cleaning-sort/exchange-cancel'))

  await checkRentalPendingList()
  console.log('ok')
}

async function settle() {
  for (let i = 0; i < 20; i++) {
    await new Promise((resolve) => setTimeout(resolve, 10))
  }
}

async function checkRentalPendingList() {
  const APP = fs.readFileSync(path.join(ROOT, 'rental_management', 'app.js'), 'utf8')
  const html = RENTAL_HTML.replace(/<script[\s\S]*?<\/script>/g, '')
  const saves = []
  const pending = [{
    id: 4, old_barcode: 'UNIT001', customer_id: 1, wearer_id: 7, wearer_name: '着用者A',
    site_name: '札幌店', department: '営業', product_name: '白衣', size: 'M', inseam_cm: '72',
    accepted_at: '2026-12-31 10:00:00', customer_product_id: 10, contract_id: 3, status: '交換待ち',
  }]
  const wearer = {
    id: 7, customer_id: 1, name: '着用者A', employee_code: 'E1', status: '在籍',
    site_id: 'site1', department: '営業', contracts: [{ id: 3, name: '通常契約', service_type: 'レンタル', customer_product_ids: [10] }],
    contract_ids: [3], loan_count: 0, version: 1,
  }
  const dom = new JSDOM(html, {
    url: 'http://local/rental/uniforms?customer_id=1',
    runScripts: 'outside-only',
    pretendToBeVisual: true,
  })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() { this.open = false }
  window.confirm = () => true
  window.alert = () => {}
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  let exchangeRows = pending
  window.fetch = async (url, init) => {
    const href = String(url)
    if (href.startsWith('/api/rental/catalog')) {
      return jsonResponse(200, {
        customers: [{ id: 1, name: '顧客A', kana: '' }],
        products: [{ id: 1, code: 'A01', name: '白衣', color: '白', sizes: ['M'] }],
        handles: [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }],
        sites: [{ id: 'site1', customer_id: 1, name: '札幌店' }],
        presets: [], common_contracts: [], sharedContracts: true, canWrite: true, canImport: false,
        user: { name: 'テスト' },
      })
    }
    if (href.startsWith('/api/rental/exchanges')) {
      return jsonResponse(200, { rows: exchangeRows })
    }
    if (href.includes('/api/rental/records?')) {
      const query = new URL(href, 'http://local').searchParams
      if (query.get('entity') === 'wearers' && query.get('id') === '7') {
        return jsonResponse(200, { rows: [wearer], total: 1, page: 1, pageSize: 50 })
      }
      if (query.get('entity') === 'wearers') {
        return jsonResponse(200, { rows: [wearer], total: 1, page: 1, pageSize: 50, site_counts: { sites: [], unassigned: 0 } })
      }
      return jsonResponse(200, { rows: [], total: 0, page: 1, pageSize: 50 })
    }
    if (href === '/api/rental/save') {
      saves.push(JSON.parse(init.body))
      exchangeRows = []
      return jsonResponse(200, { ok: true, id: 90, unit_id: 900, barcode: '80000001', asset_code: 'RU-00000900' })
    }
    if (href.startsWith('/api/rental/')) return jsonResponse(200, { rows: [], customers: [] })
    return jsonResponse(404, { error: '見つかりません。' })
  }
  new window.Function(APP).call(window)
  await settle()
  const document = window.document
  const openBtn = document.getElementById('exchange-pending-open')
  assert.strictEqual(openBtn.hidden, false)
  assert.strictEqual(openBtn.textContent, '交換待ち（1件）')
  openBtn.click()
  const dialog = document.getElementById('exchange-pending-dialog')
  assert.ok(dialog.open)
  assert.ok(document.getElementById('exchange-pending-rows').textContent.includes('UNIT001'))
  assert.ok(!dialog.textContent.includes('取り消す'))
  document.querySelector('[data-exchange-id="4"]').click()
  await settle()
  const form = document.getElementById('issue-new-form')
  assert.ok(form)
  assert.strictEqual(form.querySelector('[name=customer_product_id]').value, '10')
  assert.strictEqual(form.querySelector('[name=size]').value, 'M')
  assert.strictEqual(form.querySelector('[name=inseam_cm]').value, '72')
  form.dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(saves.length, 1)
  assert.strictEqual(saves[0].exchange_id, 4)
  assert.strictEqual(saves[0].wearer_id, 7)
  assert.strictEqual(Number(saves[0].customer_product_id), 10)
  assert.strictEqual(saves[0].size, 'M')
  assert.strictEqual(saves[0].inseam_cm, '72')
  assert.strictEqual(saves[0].contract_id, 3)
  await settle()
  assert.strictEqual(document.getElementById('exchange-pending-open').textContent, '交換待ち（0件）')
}

main().catch((error) => {
  console.error(error)
  process.exit(1)
})
