'use strict'
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const html = `<!doctype html><html><body>
<section id="shipinfodesk">
  <form id="shipbarcodesearch" class="shipbarcodebar" hidden><label>バーコード<input id="shipbarcode"></label><button type="submit">確認</button></form>
  <form id="shipinfosearch"><label>顧客<span class="shipinfofind"><input id="shipinfocustomer"><button type="button" class="placementclear" hidden>×</button><div class="placementpicks" hidden></div></span></label><button type="submit">検索</button><button type="button" id="shipinfoexport">Excelで書き出す</button><button type="button" id="shipinfoimport">Excelから取り込む</button></form>
  <details class="list-note"><summary>Excel取込の注意</summary></details>
  <p id="shipinfostatus"></p>
  <input id="shipinfofile" type="file" hidden>
  <div class="list-stage" id="shipinfoliststage"><div class="shipinfowrap"><table><thead><tr></tr></thead><tbody id="shipinfobody"></tbody></table></div><div id="shipinfolistgrid" hidden></div></div>
  <button type="button" id="shipinfomore" hidden>さらに表示</button>
</section>
<button type="button" id="shipinfonew">新しく登録</button>
<dialog id="shipinfoview"><form id="shipinfoform"><span id="shipinfonumber"></span><h2 id="shipinfotitle"></h2><p id="shipinfoerror"></p>
<label>顧客<input name="customer"></label>
<label>出荷方法<select name="method"></select></label>
<label>出荷形態<select name="pack"></select></label>
<label>出荷形態(マーク)<select name="markPack"></select></label>
<label>集配曜日<select name="weekday"></select></label>
<label>集配時間<select name="timeBand"></select></label>
<label>集配号車<select name="car"></select></label>
<label>管理担当<select name="manager"></select></label>
<label>営業担当<select name="sales"></select></label>
<label>契約開始日<input name="contractStart"></label>
<label>契約終了日<input name="contractEnd"></label>
<button type="button" id="shipinfoclose">閉じる</button>
<button type="submit" id="shipinfosave">保存</button>
</form></dialog>
<dialog id="shipbarcodeview"><h2 id="shipbarcodetitle"></h2><button type="button" id="shipbarcodeclose">閉じる</button><p id="shipbarcodeserror"></p><div id="shipbarcodebody"></div></dialog>
</body></html>`

async function boot(kind) {
  const dom = new JSDOM(html, { url: 'http://desk.example/?view=shiplist', runScripts: 'dangerously' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function () { this.open = true }
  window.HTMLDialogElement.prototype.close = function () { this.open = false }
  window.view = 'shiplist'
  window.currentUser = { role: 'owner', manage: 0 }
  window.hasOwnerPower = () => true
  window.esc = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
  window.$ = (s) => window.document.querySelector(s)
  window.toast = () => {}
  const calls = []
  window.api = async (url) => {
    calls.push(url)
    if (String(url).startsWith('/api/shipment-org/options')) return { customers: ['ダミー商事 駅前店'] }
    if (String(url).startsWith('/api/shipment-org/barcode')) {
      if (String(url).includes('NOPE')) return { found: false, message: '見つかりません' }
      if (String(url).includes('EMPTY')) return { found: true, customer: 'ダミー商事 駅裏店', weekday: '未登録', collectionDays: [], today: '金', todayIsCollectionDay: false, manager: '営業A' }
      if (String(url).includes('MULTI')) return { found: true, customer: 'ダミー商事', sites: [{ name: '駅前店', collectionDays: ['火', '金'], todayIsCollectionDay: true }, { name: '駅裏店', collectionDays: [], weekday: '未登録' }], today: '金', manager: '営業A' }
      return { found: true, customer: 'ダミー商事 駅前店', weekday: '火・金', collectionDays: ['火', '金'], today: '金', todayIsCollectionDay: true, timeBand: '9:00～10:00', car: '5号車', manager: '営業A' }
    }
    if (String(url).startsWith('/api/shipment-org')) {
      return { total: 1, items: [{ id: 'si1', customer: 'ダミー商事 駅前店', weekday: '火・金', timeBand: '9:00～10:00', car: '5号車', manager: '営業A', sales: '営業B' }] }
    }
    throw new Error('unexpected ' + url)
  }
  window.eval(fs.readFileSync(path.join(ROOT, 'shipping.js'), 'utf8'))
  await window.loadShipments(true)
  return { window, calls }
}

;(async () => {
  const { window, calls } = await boot()
  const heads = [...window.document.querySelectorAll('#shipinfodesk thead th')].map((x) => x.textContent)
  assert.deepStrictEqual(heads, ['顧客名', '集配曜日', '集配時間', '集配号車', '管理担当', '営業担当'])
  assert.strictEqual(window.document.querySelector('#shipkindbar'), null)
  assert.ok(!window.document.body.textContent.includes('契約・担当'))
  assert.strictEqual(window.document.querySelector('#shipinfobody').textContent.includes('火・金'), true)
  assert.strictEqual(window.document.querySelector('#shipinfobody').textContent.includes('営業A'), true)
  assert.strictEqual(window.document.querySelector('#shipinfoimport').hidden, true)
  assert.strictEqual(window.document.querySelector('#shipinfonew').hidden, true)
  assert.strictEqual(window.document.querySelector('#shipbarcodesearch').hidden, false)
  assert.ok(calls.some((u) => String(u).startsWith('/api/shipment-org')))
  assert.ok(!calls.some((u) => String(u).startsWith('/api/shipment-list')))
  window.document.querySelector('#shipbarcode').value = 'UNIT-1'
  window.document.querySelector('#shipbarcodesearch').dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }))
  await new Promise((r) => setTimeout(r, 20))
  assert.strictEqual(window.document.querySelector('#shipbarcodeview').open, true)
  assert.ok(window.document.querySelector('#shipbarcodebody').textContent.includes('ダミー商事 駅前店'))
  assert.ok(window.document.querySelector('.shipbarcodeday.is-today'))
  window.document.querySelector('#shipbarcodeclose').click()
  window.document.querySelector('#shipbarcode').value = 'NOPE'
  await window.runShipBarcode()
  assert.ok(window.document.querySelector('#shipbarcodebody').textContent.includes('見つかりません'))
  window.document.querySelector('#shipbarcode').value = 'EMPTY'
  await window.runShipBarcode()
  assert.ok(window.document.querySelector('#shipbarcodebody').textContent.includes('未登録'))
  assert.ok(!window.document.querySelector('#shipbarcodebody').textContent.includes('月火水木金土日'))
  window.document.querySelector('#shipbarcode').value = 'MULTI'
  await window.runShipBarcode()
  assert.ok(window.document.querySelector('#shipbarcodebody').textContent.includes('駅前店'))
  assert.ok(window.document.querySelector('#shipbarcodebody').textContent.includes('駅裏店'))
  console.log('ok')
})().catch((err) => { console.error(err); process.exit(1) })
