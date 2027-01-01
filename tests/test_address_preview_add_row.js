'use strict'
/**
 * 宛名編集画面で枠を追加・削除し、保存と再表示ができること（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const SHEET = fs.readFileSync(path.join(ROOT, 'sheet.js'), 'utf8')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')

assert.ok(INDEX.includes('id="addresspreviewaddrow"'))
assert.ok(INDEX.includes('>枠を追加</button>'))
assert.ok(INDEX.includes('src="/sheet.js?v=20270101_labeldesk_ui"'))

function sliceBetween(src, startMark, endMark) {
  const start = src.indexOf(startMark)
  if (start < 0) throw new Error('missing ' + startMark)
  const end = src.indexOf(endMark, start)
  if (end < 0) throw new Error('missing ' + endMark)
  return src.slice(start, end)
}

const html = `<!doctype html><html><body class="previewing">
<button type="button" id="previeweditaddresses">宛名を編集</button>
<div id="printarea"></div>
<dialog id="addressprevieweditor">
  <form id="addresspreviewform">
    <table><thead><tr>
      <th>印刷</th><th>元のExcel</th><th>顧客名</th><th>管理番号</th><th>部署名</th><th>氏名</th><th>受付内容</th><th></th>
    </tr></thead><tbody id="addresspreviewrows"></tbody></table>
    <p><button type="button" id="addresspreviewaddrow">枠を追加</button></p>
    <p id="addresspreviewerror" role="alert"></p>
    <button type="button" id="addresspreviewcancel">キャンセル</button>
    <button type="submit">プレビューに反映</button>
  </form>
</dialog>
</body></html>`

const dom = new JSDOM(html, { url: 'http://127.0.0.1/' })
const { window } = dom
const { document } = window

window.HTMLDialogElement.prototype.showModal = function () { this.open = true }
window.HTMLDialogElement.prototype.close = function () { this.open = false }

function $(sel) {
  return document.querySelector(sel)
}
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
}

let printed = null
function addressTags(list, pattern) {
  printed = { list: list.map((row) => ({ ...row })), pattern }
  return list.map((row) => {
    const page = document.createElement('section')
    page.className = 'labelpage'
    page.dataset.customer = row.customer || ''
    page.dataset.employee = row.employee || ''
    return page
  })
}
function wrapPreviewPages() {}
function applyPreviewZoom() {}

const source = sliceBetween(SHEET, 'const importedAddressFields=', 'function queuePrint(')
const api = new Function(
  'window',
  'document',
  '$',
  'esc',
  'addressTags',
  'wrapPreviewPages',
  'applyPreviewZoom',
  'requestAnimationFrame',
  source + '\nreturn { getRows(){ return importedAddressRows }, setRows(rows){ importedAddressRows = rows } }',
)(window, document, $, esc, addressTags, wrapPreviewPages, applyPreviewZoom, (fn) => fn())

function field(tr, name) {
  return tr.querySelector('[name="' + name + '"]')
}
function headings() {
  return [...document.querySelectorAll('#addresspreviewrows tr')].map((tr) => tr.querySelector('th').textContent)
}
function submit() {
  document.getElementById('addresspreviewform').dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }))
}

api.setRows([
  {
    source_file: 'dummy.xlsx',
    customer: '抽出顧客',
    management: 'M-1',
    department: '営業',
    employee: '山田',
    request: '新規',
    include: true,
  },
])

document.getElementById('previeweditaddresses').click()
assert.strictEqual(document.getElementById('addressprevieweditor').open, true)
assert.deepStrictEqual(headings(), ['dummy.xlsx'])
assert.strictEqual(document.querySelector('#addresspreviewrows .addresspreviewdelete'), null)

document.getElementById('addresspreviewaddrow').click()
let rows = [...document.querySelectorAll('#addresspreviewrows tr')]
assert.strictEqual(rows.length, 2)
assert.deepStrictEqual(headings(), ['dummy.xlsx', '追加1'])
assert.strictEqual(field(rows[1], 'include').checked, true)
for (const key of ['customer', 'management', 'department', 'employee', 'request']) {
  assert.strictEqual(field(rows[1], key).value, '')
  assert.ok(field(rows[1], key).style.fontSize)
}
assert.ok(rows[1].querySelector('.addresspreviewdelete'))
assert.strictEqual(rows[0].querySelector('.addresspreviewdelete'), null)

document.getElementById('addresspreviewaddrow').click()
rows = [...document.querySelectorAll('#addresspreviewrows tr')]
assert.deepStrictEqual(headings(), ['dummy.xlsx', '追加1', '追加2'])
rows[2].querySelector('.addresspreviewdelete').click()
assert.deepStrictEqual(headings(), ['dummy.xlsx', '追加1'])
assert.strictEqual(document.querySelectorAll('#addresspreviewrows .addresspreviewdelete').length, 1)

submit()
assert.strictEqual(document.getElementById('addresspreviewerror').textContent, '空の宛名枠があります。入力するかチェックを外してください。')
assert.strictEqual(document.getElementById('addressprevieweditor').open, true)
assert.strictEqual(printed, null)

rows = [...document.querySelectorAll('#addresspreviewrows tr')]
field(rows[1], 'customer').value = '追加顧客'
field(rows[1], 'management').value = 'M-9'
field(rows[1], 'department').value = '総務'
field(rows[1], 'employee').value = '佐藤'
field(rows[1], 'request').value = '追加'
submit()
assert.strictEqual(document.getElementById('addressprevieweditor').open, false)
assert.strictEqual(printed.pattern, '4')
assert.deepStrictEqual(
  printed.list.map((row) => [row.customer, row.employee, row.include !== false]),
  [
    ['抽出顧客', '山田', true],
    ['追加顧客', '佐藤', true],
  ],
)
assert.strictEqual(api.getRows().length, 2)
assert.strictEqual(api.getRows()[1].added, true)
assert.strictEqual(api.getRows()[1].source_file, '追加1')
assert.strictEqual(api.getRows()[0].customer, '抽出顧客')

document.getElementById('previeweditaddresses').click()
rows = [...document.querySelectorAll('#addresspreviewrows tr')]
assert.deepStrictEqual(headings(), ['dummy.xlsx', '追加1'])
assert.strictEqual(field(rows[1], 'customer').value, '追加顧客')
assert.strictEqual(field(rows[1], 'employee').value, '佐藤')
assert.ok(rows[1].querySelector('.addresspreviewdelete'))
assert.strictEqual(field(rows[1], 'include').checked, true)
assert.ok(field(rows[1], 'customer').style.fontSize)

console.log('ok')
