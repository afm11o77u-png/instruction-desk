'use strict'
/**
 * WEB依頼の貸与状況タブと交換ボタン（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const SRC = fs.readFileSync(path.join(ROOT, 'request-web-rental-status.js'), 'utf8')

function setup() {
  const html = `<!doctype html><html><body>
    <section id="rental-status">
      <label id="rental-status-site-field">拠点<select id="rental-status-site"></select></label>
      <p id="rental-status-summary"></p>
      <input id="rental-status-search" type="search">
      <div id="rental-status-wearer-list"></div>
      <div id="rental-status-item-list"></div>
    </section>
    <select id="scope-select"><option value="site2">支店</option><option value="site1">本店</option></select>
    <select id="request-type"><option>新規</option><option>サイズ交換</option></select>
    <select id="department"><option value="d1">製造</option></select>
    <input id="wearer">
    <div id="barcode-pick-bar"><input id="barcode-pick-input"><span id="barcode-pick-status"></span></div>
    <select data-old-size="u1"><option value="">未選択</option><option>M</option></select>
    <select data-size="u1"><option>S</option><option>M</option></select>
    <input data-qty="u1" value="3">
  </body></html>`
  const notices = []
  const calls = []
  let cart = []
  const listing = {
    customer_id: 1,
    sites: [{ id: 'site1', name: '本店', kind: 'site', customer_id: 1 }],
    wearer_count: 1,
    loan_count: 2,
    can_request: true,
    wearers: [{
      id: 11,
      name: '山田太郎',
      department: '製造',
      loan_count: 2,
      items: [
        { barcode: 'BC-A-001', product_name: '白衣', size: 'M', issued_date: '2026-11-01', status: '貸与中', cleaning: true, exchange_unreturned: false, customer_product_id: 10, product_id: 1 },
        { barcode: 'BC-A-009', product_name: '白衣', size: 'M', issued_date: '2026-11-02', status: '未返却（交換）', cleaning: false, exchange_unreturned: true, customer_product_id: 10, product_id: 1 },
      ],
    }],
  }
  const lookup = {
    barcode: 'BC-A-001', customer_id: 1, site_id: 'site1', department: '製造', wearer_name: '山田太郎',
    product_name: '白衣', product_id: 1, customer_product_id: 10, size: 'M', can_request: true,
  }
  const dom = new JSDOM(html, { url: 'http://desk.example/request-web?page=rental-status', runScripts: 'dangerously' })
  const { window } = dom
  window.WebRequestDeskBridge = {
    getData: () => ({ previewAccountId: 10, previewCanRequest: true }),
    customerId: () => 1,
    api: async (_body, url) => {
      calls.push(url)
      if (String(url).includes('barcode=')) return lookup
      return listing
    },
    notify: (msg) => notices.push(msg),
    tab: (id) => { window.__tab = id },
    syncExchangeFields: () => { window.__synced = true },
    getProducts: () => [{ id: 'u1', name: '作業白衣', stock_name: '白衣', code: 'A01', color: '白', customer_product_id: 10, product_id: 1, embroidery: '刺繍', contract_qty: 3 }],
    setCart: (rows) => { cart = rows },
    renderCart: () => { window.__cart = cart },
  }
  window.eval(SRC)
  return { window, notices, calls, getCart: () => cart }
}

async function settle() {
  await new Promise((resolve) => setTimeout(resolve, 10))
}

;(async () => {
  const html = fs.readFileSync(path.join(ROOT, 'request-web.html'), 'utf8')
  assert.ok(html.includes('data-tab="rental-status"'))
  assert.ok(html.includes('id="rental-status"'))
  assert.ok(html.includes('貸与状況'))

  const { window, getCart } = setup()
  await window.WebRequestRentalStatus.loadAndRender()
  await settle()
  assert.strictEqual(window.document.querySelector('#rental-status-site-field').hidden, true)
  assert.ok(window.document.querySelector('#rental-status-summary').textContent.includes('着用者 1人'))
  assert.ok(window.document.querySelector('#rental-status-summary').textContent.includes('貸与 2点'))
  window.document.querySelector('[data-rental-wearer="11"]').click()
  const table = window.document.querySelector('.rental-status-table')
  assert.ok(table.textContent.includes('BC-A-001'))
  assert.ok(table.textContent.includes('クリーニング中'))
  assert.ok(table.textContent.includes('未返却（交換）'))
  assert.strictEqual(window.document.querySelectorAll('[data-rental-exchange]').length, 1)
  assert.ok(!window.document.querySelector('#rental-status').textContent.includes('編集'))

  window.document.querySelector('#rental-status-search').value = '存在しない'
  window.document.querySelector('#rental-status-search').dispatchEvent(new window.Event('input'))
  assert.ok(window.document.querySelector('#rental-status-wearer-list').textContent.includes('表示できる着用者はいません'))

  window.document.querySelector('#rental-status-search').value = ''
  window.document.querySelector('#rental-status-search').dispatchEvent(new window.Event('input'))
  window.document.querySelector('[data-rental-wearer="11"]').click()
  window.document.querySelector('#scope-select').value = 'site2'
  await window.WebRequestRentalStatus.startExchange('BC-A-001')
  assert.strictEqual(window.__tab, 'order')
  assert.strictEqual(window.document.querySelector('#scope-select').value, 'site1')
  assert.strictEqual(window.document.querySelector('#request-type').value, 'サイズ交換')
  assert.strictEqual(window.document.querySelector('#barcode-pick-input').value, 'BC-A-001')
  assert.strictEqual(window.document.querySelector('#wearer').value, '山田太郎')
  assert.strictEqual(window.document.querySelector('[data-old-size="u1"]').value, 'M')
  assert.strictEqual(window.document.querySelector('[data-size="u1"]').value, 'M')
  assert.strictEqual(window.document.querySelector('[data-qty="u1"]').value, '1')
  assert.strictEqual(getCart()[0].barcode, 'BC-A-001')
  assert.strictEqual(getCart()[0].qty, 1)
  assert.strictEqual(getCart()[0].old_size, 'M')
  assert.strictEqual(getCart()[0].size, 'M')
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
