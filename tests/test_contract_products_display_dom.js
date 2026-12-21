'use strict'
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const src = fs.readFileSync(path.join(__dirname, '..', 'contract-products.js'), 'utf8')
const dom = new JSDOM(`<!doctype html><html><body>
  <button id="additem" type="button">追加</button>
  <form id="form"><input name="customer"><input name="department"></form>
  <div id="items"></div>
  <div id="editor"><div class="dialoghead"></div></div>
</body></html>`, { url: 'http://desk.example/', runScripts: 'dangerously' })
const { window } = dom
window.currentUser = { role: 'owner', manage: 0, must_change: 0 }
window.editorReadOnly = () => false
window.addItem = () => {
  const row = window.document.createElement('div')
  window.document.querySelector('#items').append(row)
}
window.openEditor = () => {}
window.eval(src)

const request = {
  id: 'WR-1',
  customerId: 1,
  customerName: '顧客A',
  requestType: '新規',
  contract: '通常契約',
  items: [
    { name: '依頼時の白衣', product_id: 1, customer_product_id: 10, size: 'M', qty: 1 },
    { name: '手入力ポロ', manual: true, qty: 1 },
    { name: '未設定の帽子', product_id: 2, customer_product_id: 20, size: 'F', qty: 1 },
  ],
}
const maps = { '1': { '10': '甲の共通白衣' } }
const handles = [
  { id: 10, customer_id: 1, product_id: 1 },
  { id: 20, customer_id: 1, product_id: 2 },
]
const built = window.ContractProducts.build(request, maps, handles)
assert.strictEqual(built.preset.items[0].name, '甲の共通白衣')
assert.strictEqual(built.preset.items[1].name, '手入力ポロ')
assert.strictEqual(built.preset.items[2].name, '未設定の帽子')
assert.strictEqual(window.ContractProducts.sharedItemName(request, request.items[0], maps, handles), '甲の共通白衣')
console.log('ok')
