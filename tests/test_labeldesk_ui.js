'use strict'
/**
 * 宛名書き画面：バーコード2欄、見出し一括、段数の並び。
 * 依存: jsdom（Python 側で npm install する）。ダミーデータのみ。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')
const paste = require(path.join(__dirname, '../label_paste.js'))

const ROOT = path.join(__dirname, '..')
const SHEET = fs.readFileSync(path.join(ROOT, 'sheet.js'), 'utf8')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')

const addressPanel = INDEX.slice(INDEX.indexOf('id="labeladdresspanel"'), INDEX.indexOf('id="labelnoticepanel"'))
assert.ok(addressPanel.includes('id="labelwebbarcodeform"'))
assert.ok(addressPanel.includes('id="labelbarcodeform"'))
assert.ok(addressPanel.includes('現在のWEBのバーコード'))
assert.ok(addressPanel.includes('旧システムバーコード'))
assert.ok(addressPanel.indexOf('labelwebbarcodeform') < addressPanel.indexOf('labelbarcodeform'))
assert.ok(!addressPanel.includes('宛名用バーコード'))
assert.ok(!INDEX.includes('id="labelcustomerbulk"'))
assert.ok(!INDEX.includes('id="labelrequestbulk"'))
assert.ok(INDEX.includes('id="labelcustomerapply"'))
assert.ok(INDEX.includes('id="labelrequestapply"'))
const pattern = INDEX.slice(INDEX.indexOf('id="labelpatternbox"'), INDEX.indexOf('id="labelprint"'))
assert.ok(pattern.indexOf('value="3"') < pattern.indexOf('value="4"'))
assert.ok(!INDEX.includes('印刷するとき：Chrome／Edge'))
assert.ok(!INDEX.includes('定型の書式をA4横'))

function sliceFn(src, name) {
  const start = src.indexOf('function ' + name + '(')
  if (start < 0) throw new Error('missing ' + name)
  let i = src.indexOf('{', start)
  let depth = 0
  for (; i < src.length; i++) {
    const c = src[i]
    if (c === '{') depth++
    else if (c === '}') {
      depth--
      if (depth === 0) return src.slice(start, i + 1)
    }
  }
  throw new Error('unclosed ' + name)
}

function sliceAsyncFn(src, name) {
  const start = src.indexOf('async function ' + name + '(')
  if (start < 0) throw new Error('missing async ' + name)
  let i = src.indexOf('{', start)
  let depth = 0
  for (; i < src.length; i++) {
    const c = src[i]
    if (c === '{') depth++
    else if (c === '}') {
      depth--
      if (depth === 0) return src.slice(start, i + 1)
    }
  }
  throw new Error('unclosed async ' + name)
}

const html = `<!doctype html><html><body>
<div id="labeladdresspanel">
  <form id="labelwebbarcodeform">
    <input id="labelwebbarcode">
    <span id="labelwebbarcodestatus"></span>
  </form>
  <form id="labelbarcodeform">
    <input id="labelbarcode">
    <span id="labelbarcodestatus"></span>
  </form>
  <fieldset id="labelpatternbox">
    <label><input type="radio" name="labelpattern" value="3">3段</label>
    <label><input type="radio" name="labelpattern" value="4" checked>4段</label>
  </fieldset>
  <table>
    <thead><tr>
      <th>印刷位置</th>
      <th>顧客名<button type="button" id="labelcustomerapply">全行</button></th>
      <th>受付内容<button type="button" id="labelrequestapply">全行</button></th>
    </tr></thead>
    <tbody id="labelcards"></tbody>
  </table>
  <button type="button" id="labeladd">追加</button>
  <button type="button" id="labelreset">消す</button>
  <button type="button" id="labelprint">印刷</button>
</div>
<div id="toast"></div>
</body></html>`

const dom = new JSDOM(html, { url: 'http://127.0.0.1/' })
const { window } = dom
const { document } = window

function $(sel) {
  return document.querySelector(sel)
}

const calls = []
async function api(url) {
  calls.push(url)
  if (url === '/api/orders') {
    return [{
      number: 'SI-000111',
      customer: 'ダミー商事',
      department: '総務',
      management: 'M-11',
      employee: '山田',
      status: '未着手',
    }]
  }
  if (String(url).startsWith('/api/address-labels/barcode?')) {
    return {
      customer: '旧顧客',
      original_customer: '旧顧客',
      department: '倉庫',
      management: 'L-9',
      employee: '佐藤',
    }
  }
  if (String(url).startsWith('/api/address-labels/web-barcode?')) {
    return { found: true, customer: '予備顧客', department: '', management: '', employee: '予備' }
  }
  throw new Error('unexpected ' + url)
}

let confirmAnswer = true
function confirm() { return confirmAnswer }
function toast() {}

const names = [
  'currentLabelPattern',
  'applyLabelPatternUi',
  'setLabelPattern',
  'labelCard',
  'renumberLabelCards',
  'resetLabelCustomerBatch',
  'resetLabelCards',
  'ensureLabelCardCount',
  'firstEmptyAddressCard',
  'fillAddressCardFromLookup',
  'addressFromWebOrder',
  'bindLabelAddressBarcodeForm',
  'applyLabelCustomerFromFirstRow',
  'applyLabelRequestFromFirstRow',
  'normalizeLabelTicketBarcode',
  'findLabelTicketOrderByNumber',
]
const asyncNames = [
  'lookupLabelAddressWebOrder',
  'lookupLabelTicketOrderByBarcode',
]

const prelude = `
let appliedLabelCustomer='';
let labelBarcodeRevision=0;
let labelBarcodeQueue=Promise.resolve();
const labelPlaces=['左上','右上','左下','右下'];
const labelRequestDefault='消耗・破損交換';
`

const load = new Function(
  'document',
  'window',
  '$',
  'api',
  'confirm',
  'toast',
  'orders',
  'planLabelRequestBatch',
  prelude +
    names.map((n) => sliceFn(SHEET, n)).join('\n') +
    '\n' +
    asyncNames.map((n) => sliceAsyncFn(SHEET, n)).join('\n') +
    `
bindLabelAddressBarcodeForm('#labelwebbarcodeform','#labelwebbarcode','#labelwebbarcodestatus',{
 pending:'指示書を照会しています…',
 missing:'このバーコードの指示書が見つかりません。',
 normalize:raw=>normalizeLabelTicketBarcode(raw),
 fetch:async code=>{
  const order=await lookupLabelAddressWebOrder(code);
  return order?addressFromWebOrder(order):null;
 },
});
bindLabelAddressBarcodeForm('#labelbarcodeform','#labelbarcode','#labelbarcodestatus',{
 pending:'宛名を照会しています…',
 missing:'このバーコードの宛名情報が見つかりません。',
 normalize:raw=>String(raw||'').normalize('NFKC').replace(/[\\u2010-\\u2015\\u2212\\u30fc\\uff0d\\uff70]/g,'-').trim(),
 fetch:code=>api('/api/address-labels/barcode?code='+encodeURIComponent(code)),
});
$('#labelcustomerapply').onclick=applyLabelCustomerFromFirstRow;
$('#labelrequestapply').onclick=applyLabelRequestFromFirstRow;
resetLabelCards();
return { resetLabelCards, labelBarcodeQueue: () => labelBarcodeQueue };
`
)

const apiState = load(
  document,
  window,
  $,
  api,
  confirm,
  toast,
  [],
  paste.planLabelRequestBatch
)

function cards() {
  return [...document.querySelectorAll('#labelcards .labelcard')]
}

async function submit(formSel, inputSel, value) {
  $(inputSel).value = value
  $(formSel).dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }))
  await apiState.labelBarcodeQueue()
  await new Promise((r) => setTimeout(r, 0))
}

;(async () => {
  await submit('#labelwebbarcodeform', '#labelwebbarcode', '*SI-000111*')
  assert.ok(calls.includes('/api/orders'), '現WEBは管理票と同じ /api/orders を照会する')
  assert.ok(!calls.some((u) => String(u).includes('/api/address-labels/barcode')), '現WEBは旧システム照会を呼ばない')
  const first = cards()[0]
  assert.strictEqual(first.querySelector('[data-key="customer"]').value, 'ダミー商事')
  assert.strictEqual(first.querySelector('[data-key="department"]').value, '総務')
  assert.strictEqual(first.querySelector('[data-key="management"]').value, 'M-11')
  assert.strictEqual(first.querySelector('[data-key="employee"]').value, '山田')

  calls.length = 0
  await submit('#labelbarcodeform', '#labelbarcode', 'LEGACY-1')
  assert.ok(calls.some((u) => String(u).startsWith('/api/address-labels/barcode?code=LEGACY-1')))
  assert.ok(!calls.includes('/api/orders'), '旧システム欄は /api/orders を呼ばない')
  const second = cards()[1]
  assert.strictEqual(second.querySelector('[data-key="customer"]').value, '旧顧客')
  assert.strictEqual(second.querySelector('[data-key="department"]').value, '倉庫')
  assert.strictEqual(second.querySelector('[data-key="management"]').value, 'L-9')
  assert.strictEqual(second.querySelector('[data-key="employee"]').value, '佐藤')

  cards()[0].querySelector('[data-key="customer"]').value = '一行目顧客'
  cards()[1].querySelector('[data-key="customer"]').value = '別顧客'
  cards()[2].querySelector('[data-key="customer"]').value = ''
  confirmAnswer = false
  $('#labelcustomerapply').click()
  assert.strictEqual(cards()[1].querySelector('[data-key="customer"]').value, '別顧客')
  confirmAnswer = true
  $('#labelcustomerapply').click()
  assert.deepStrictEqual(cards().map((c) => c.querySelector('[data-key="customer"]').value), [
    '一行目顧客', '一行目顧客', '一行目顧客', '一行目顧客',
  ])

  cards()[0].querySelector('[data-key="customer"]').value = '一行目顧客'
  cards()[0].querySelector('[data-key="request"]').value = '新規'
  cards()[1].querySelector('[data-key="customer"]').value = '別顧客'
  cards()[1].querySelector('[data-key="request"]').value = '復職'
  cards()[2].querySelector('[data-key="customer"]').value = ''
  cards()[2].querySelector('[data-key="request"]').value = '消耗・破損交換'
  confirmAnswer = true
  $('#labelrequestapply').click()
  assert.strictEqual(cards()[0].querySelector('[data-key="request"]').value, '新規')
  assert.strictEqual(cards()[1].querySelector('[data-key="request"]').value, '新規')
  assert.strictEqual(cards()[2].querySelector('[data-key="request"]').value, '消耗・破損交換')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
