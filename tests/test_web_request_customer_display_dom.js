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
    const body = window.__lastFetch.body || {}
    const nested = { '1': { ...(data.customerProductDisplay && data.customerProductDisplay['1'] || {}) } }
    const handle = (data.handles || []).find((h) => h.customer_id === body.customer_id && h.product_id === body.product_id)
    if (handle) {
      const name = String(body.display_name || '').trim()
      if (name) nested['1'][String(handle.id)] = name
      else delete nested['1'][String(handle.id)]
    }
    return {
      ok: true,
      json: async () => ({
        ok: true,
        customerProductDisplay: nested,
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
    { id: 3, name: 'ズボン在庫', code: 'C01', color: '黒' },
  ],
  handles: [
    { id: 10, customer_id: 1, product_id: 1 },
    { id: 20, customer_id: 1, product_id: 2 },
    { id: 30, customer_id: 1, product_id: 3 },
  ],
  profiles: [{ customer_id: 1, draft: { departments: [{ contracts: [{ uniforms: [{ customer_product_id: 10 }, { customer_product_id: 20 }, { customer_product_id: 30 }] }] }] } }],
  scopeProfiles: [],
  productDisplay: { 1: { display_name: 'WEB共通白衣' }, 2: { display_name: 'WEB共通帽子' } },
  customerProductDisplay: { '1': { '20': '取込の帽子' } },
}

{
  const { window } = setup(data)
  const section = window.document.querySelector('#web-product-display')
  assert.ok(section)
  assert.ok(section.textContent.includes('この会社専用の商品表示名'))
  const rows = [...section.querySelectorAll('.web-product-row')]
  assert.deepStrictEqual(rows.map((r) => r.dataset.product).sort(), ['1', '2', '3'])
  const coat = section.querySelector('[data-display-name="1"]')
  const hat = section.querySelector('[data-display-name="2"]')
  const pants = section.querySelector('[data-display-name="3"]')
  assert.strictEqual(coat.getAttribute('maxlength'), '100')
  // 会社専用表示名が未設定で旧WEB表示名があるときは、旧WEB表示名を value に初期表示する
  assert.strictEqual(coat.value, 'WEB共通白衣')
  assert.strictEqual(coat.getAttribute('placeholder'), '白衣在庫')
  // 会社専用表示名が設定済みのときはそれを value に入れる（旧WEB表示名より優先）
  assert.strictEqual(hat.value, '取込の帽子')
  assert.strictEqual(hat.getAttribute('placeholder'), '帽子在庫')
  // 両方未設定のときは value が空で placeholder が在庫商品名
  assert.strictEqual(pants.value, '')
  assert.strictEqual(pants.getAttribute('placeholder'), 'ズボン在庫')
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
}

async function testSaveLegacyPrefill() {
  const { window } = setup(JSON.parse(JSON.stringify(data)))
  const input = window.document.querySelector('[data-display-name="1"]')
  assert.strictEqual(input.value, 'WEB共通白衣')
  window.document.querySelector('[data-save-display="1"]').click()
  await new Promise((resolve) => setTimeout(resolve, 30))
  assert.deepStrictEqual(window.__lastFetch.body, { customer_id: 1, product_id: 1, display_name: 'WEB共通白衣' })
  assert.strictEqual(window.WebRequestDesk.getData().customerProductDisplay['1']['10'], 'WEB共通白衣')
  const saved = window.document.querySelector('[data-display-name="1"]')
  assert.strictEqual(saved.value, 'WEB共通白衣')
  assert.strictEqual(saved.getAttribute('placeholder'), '白衣在庫')
}

async function testClearSharedName() {
  const { window } = setup(JSON.parse(JSON.stringify(data)))
  const input = window.document.querySelector('[data-display-name="2"]')
  assert.strictEqual(input.value, '取込の帽子')
  input.value = ''
  window.document.querySelector('[data-save-display="2"]').click()
  await new Promise((resolve) => setTimeout(resolve, 30))
  assert.deepStrictEqual(window.__lastFetch.body, { customer_id: 1, product_id: 2, display_name: '' })
  assert.ok(!window.WebRequestDesk.getData().customerProductDisplay['1']['20'])
  const cleared = window.document.querySelector('[data-display-name="2"]')
  // 空欄保存で会社専用表示名を消したあとは、旧WEB表示名が再び初期値になる
  assert.strictEqual(cleared.value, 'WEB共通帽子')
  assert.strictEqual(cleared.getAttribute('placeholder'), '帽子在庫')
}

Promise.resolve()
  .then(testSave)
  .then(testSaveLegacyPrefill)
  .then(testClearSharedName)
  .then(() => { console.log('ok') })
  .catch((err) => {
    console.error(err)
    process.exit(1)
  })
