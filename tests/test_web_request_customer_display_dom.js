'use strict'
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const extras = fs.readFileSync(path.join(__dirname, '..', 'web-request-extras.js'), 'utf8')

function setup(data) {
  const dom = new JSDOM(`<!doctype html><html><body>
    <select id="org-root-customer"><option value="1" selected>顧客A</option></select>
    <div id="web-page-customer"></div>
    <div id="products"></div>
  </body></html>`, { url: 'http://desk.example/request-web', runScripts: 'dangerously' })
  const { window } = dom
  const notices = []
  window.WebRequestDesk = {
    getData: () => data,
    getMode: () => 'web-settings',
    notify: (msg) => notices.push(msg),
  }
  window.fetch = async (url, opts) => {
    window.__lastFetch = { url, body: opts && opts.body ? JSON.parse(opts.body) : null }
    return {
      ok: true,
      json: async () => ({
        ok: true,
        customerProductDisplay: { '1': { '10': window.__lastFetch.body.display_name } },
      }),
    }
  }
  window.eval(extras)
  window.dispatchEvent(new window.Event('web-request-data'))
  return { window, notices }
}

const data = {
  isAdmin: true,
  products: [
    { id: 1, name: '白衣在庫', code: 'A01', color: '白' },
    { id: 2, name: '帽子在庫', code: 'B01', color: '青' },
  ],
  handles: [
    { id: 10, customer_id: 1, product_id: 1 },
    { id: 20, customer_id: 1, product_id: 2 },
  ],
  profiles: [{ customer_id: 1, draft: { departments: [{ contracts: [{ uniforms: [{ customer_product_id: 10 }] }] }] } }],
  scopeProfiles: [],
  productDisplay: { 1: { display_name: 'WEB共通白衣' } },
  customerProductDisplay: { '1': { '20': '取込の帽子' } },
}

{
  const { window } = setup(data)
  const section = window.document.querySelector('#web-product-display')
  assert.ok(section)
  assert.ok(section.textContent.includes('この会社専用の商品表示名'))
  const rows = [...section.querySelectorAll('.web-product-row')]
  assert.deepStrictEqual(rows.map((r) => r.dataset.product).sort(), ['1', '2'])
  const coat = section.querySelector('[data-display-name="1"]')
  const hat = section.querySelector('[data-display-name="2"]')
  assert.strictEqual(coat.getAttribute('maxlength'), '100')
  assert.strictEqual(coat.value, '')
  assert.strictEqual(coat.getAttribute('placeholder'), 'WEB共通白衣')
  assert.strictEqual(hat.value, '取込の帽子')
  window.document.querySelector('#web-product-display-search').value = '取込の帽子'
  window.document.querySelector('#web-product-display-search').dispatchEvent(new window.Event('input'))
  const filtered = [...window.document.querySelectorAll('.web-product-row')].map((r) => r.dataset.product)
  assert.deepStrictEqual(filtered, ['2'])
}

async function testSave() {
  const { window } = setup(JSON.parse(JSON.stringify(data)))
  const input = window.document.querySelector('[data-display-name="1"]')
  input.value = '甲の白衣'
  window.document.querySelector('[data-save-display="1"]').click()
  await new Promise((resolve) => setTimeout(resolve, 30))
  assert.strictEqual(window.__lastFetch.url, '/api/web-request/product-display')
  assert.deepStrictEqual(window.__lastFetch.body, { customer_id: 1, product_id: 1, display_name: '甲の白衣' })
  assert.strictEqual(window.WebRequestDesk.getData().customerProductDisplay['1']['10'], '甲の白衣')
  console.log('ok')
}

testSave().catch((err) => {
  console.error(err)
  process.exit(1)
})
