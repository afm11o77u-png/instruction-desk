'use strict'
/**
 * サイズ表作成の操作整理（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const {JSDOM} = require('jsdom')

const ROOT = path.join(__dirname, '..')

function setCell(win, row, key, value) {
  const input = win.document.querySelector(`#sstable input.ss-in[data-r="${row}"][data-k="${key}"]`)
  assert.ok(input, `${key} row ${row}`)
  input.value = value
  input.dispatchEvent(new win.Event('input', {bubbles: true}))
}

function names(doc) {
  return [...doc.querySelectorAll('#sstable input.ss-in[data-k="name"]')].map((el) => el.value)
}

function productCount(doc) {
  return doc.querySelectorAll('#sstable thead th.ss-p').length
}

function openRowMenu(win, row, onInput) {
  const sel = onInput
    ? `#sstable input.ss-in[data-r="${row}"][data-k="name"]`
    : `#sstable tbody tr[data-r="${row}"] td.ss-no`
  const el = win.document.querySelector(sel)
  assert.ok(el, sel)
  el.dispatchEvent(new win.MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: 30, clientY: 40}))
}

function menuAction(win, act) {
  const btn = win.document.querySelector(`#ssrowmenu [data-ss-row-act="${act}"]`)
  assert.ok(btn, act)
  btn.click()
}

async function mount() {
  const confirms = []
  const hooks = {
    api: async () => ({sheets: []}),
    confirm: (msg) => {
      confirms.push(String(msg || ''))
      return hooks.confirmResult
    },
    confirmResult: true,
  }
  const copies = []
  const pastes = []
  const dom = new JSDOM('<!doctype html><html><body><div id="nameinfodesk"></div><div id="toast"></div></body></html>', {
    url: 'http://localhost/',
    runScripts: 'dangerously',
  })
  const {window} = dom
  window.$ = (sel) => window.document.querySelector(sel)
  window.toast = () => {}
  window.api = (...args) => hooks.api(...args)
  window.confirm = (...args) => hooks.confirm(...args)
  window.currentUser = {role: 'owner'}
  window.print = () => {}
  Object.defineProperty(window.navigator, 'clipboard', {
    configurable: true,
    value: {
      writeText: async (text) => { copies.push(String(text || '')) },
      readText: async () => pastes[pastes.length - 1] || '',
    },
  })
  window.HTMLCanvasElement.prototype.getContext = () => null
  window.eval(fs.readFileSync(path.join(ROOT, 'size-sheets.js'), 'utf8'))
  await window.loadSizeSheets()
  return {window, hooks, confirms, copies}
}

function testVersionAndRemovedButtons() {
  const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
  const css = fs.readFileSync(path.join(ROOT, 'size-sheets.css'), 'utf8')
  assert.ok(html.includes('/size-sheets.js?v=20270102_ss_add50'))
  assert.ok(html.includes('/size-sheets.css?v=20270102_ss_add50'))
  assert.ok(!html.includes('/size-sheets.js?v=20270101_ss_ui1'))
  assert.ok(!html.includes('/size-sheets.css?v=20270101_ss_ui1'))
  assert.ok(!html.includes('/size-sheets.js?v=20270101_ss_batch5'))
  assert.ok(!html.includes('/size-sheets.css?v=20270101_ss_batch2'))
  assert.ok(css.includes('.ss-lbl-prods input[type="checkbox"]'))
  assert.ok(css.includes('width:13px;height:13px;min-width:13px;min-height:13px;max-width:13px;max-height:13px'))
}

async function testHeaderPlusMinus() {
  const {window, confirms, hooks} = await mount()
  const doc = window.document
  assert.strictEqual(doc.getElementById('ssaddprod'), null)
  assert.strictEqual(doc.getElementById('ssdelprod'), null)
  assert.strictEqual(productCount(doc), 3)
  assert.ok(doc.querySelector('#sstable thead button.ss-padd'))
  assert.strictEqual(doc.querySelectorAll('#sstable thead button.ss-pdel').length, 3)

  doc.querySelector('#sstable thead button.ss-padd').click()
  assert.strictEqual(productCount(doc), 4)
  assert.strictEqual(doc.querySelector('#sstable input.ss-pname[data-prod-idx="3"]').value, '商品4')

  doc.querySelector('#sstable thead button.ss-pdel[data-del-prod="3"]').click()
  assert.strictEqual(productCount(doc), 3)
  assert.strictEqual(confirms.length, 0)

  setCell(window, 0, 'item:1', 'M')
  hooks.confirmResult = false
  doc.querySelector('#sstable thead button.ss-pdel[data-del-prod="1"]').click()
  assert.strictEqual(productCount(doc), 3)
  assert.ok(confirms.some((msg) => msg.includes('商品2')))
  assert.strictEqual(doc.querySelector('#sstable input.ss-in[data-r="0"][data-k="item:1"]').value, 'M')

  hooks.confirmResult = true
  doc.querySelector('#sstable thead button.ss-pdel[data-del-prod="1"]').click()
  assert.strictEqual(productCount(doc), 2)
  assert.strictEqual(doc.querySelector('#sstable input.ss-pname[data-prod-idx="1"]').value, '商品3')
}

async function testBottomPlusAddsRow() {
  const {window} = await mount()
  const doc = window.document
  const before = doc.querySelectorAll('#sstable tbody tr').length
  assert.strictEqual(before, 100)
  const add = doc.getElementById('ssaddrow')
  assert.ok(add)
  assert.strictEqual(add.textContent, '＋')
  add.click()
  assert.strictEqual(doc.querySelectorAll('#sstable tbody tr').length, 101)
}

async function testBottomPlusFiftyAddsRows() {
  const {window} = await mount()
  const doc = window.document
  setCell(window, 0, 'name', 'ダミー太郎')
  setCell(window, 0, 'item:0', 'M')
  const before = doc.querySelectorAll('#sstable tbody tr').length
  assert.strictEqual(before, 100)
  const add = doc.getElementById('ssaddrow')
  const add50 = doc.getElementById('ssadd50rows')
  assert.ok(add)
  assert.ok(add50)
  assert.strictEqual(add.textContent, '＋')
  assert.strictEqual(add50.textContent, '＋50行')
  assert.strictEqual(add.nextElementSibling, add50)
  add50.click()
  assert.strictEqual(doc.querySelectorAll('#sstable tbody tr').length, 150)
  assert.strictEqual(doc.querySelector('#sstable input.ss-in[data-r="0"][data-k="name"]').value, 'ダミー太郎')
  assert.strictEqual(doc.querySelector('#sstable input.ss-in[data-r="0"][data-k="item:0"]').value, 'M')
  assert.strictEqual(doc.querySelector('#sstable input.ss-in[data-r="100"][data-k="name"]').value, '')
  assert.strictEqual(doc.querySelector('#sstable input.ss-in[data-r="149"][data-k="name"]').value, '')
}

async function testRowContextMenu() {
  const {window, copies} = await mount()
  const doc = window.document
  setCell(window, 0, 'name', '山田')
  setCell(window, 1, 'name', '佐藤')
  setCell(window, 2, 'name', '鈴木')

  openRowMenu(window, 1, true)
  assert.strictEqual(doc.getElementById('ssrowmenu').hidden, false)
  assert.ok(doc.querySelector('#ssrowmenu [data-ss-row-act="insert-above"]'))
  assert.ok(doc.querySelector('#ssrowmenu [data-ss-row-act="insert-below"]'))
  menuAction(window, 'insert-above')
  assert.deepStrictEqual(names(doc).slice(0, 4), ['山田', '', '佐藤', '鈴木'])
  assert.strictEqual(doc.getElementById('ssrowmenu').hidden, true)

  openRowMenu(window, 2, false)
  menuAction(window, 'insert-below')
  assert.deepStrictEqual(names(doc).slice(0, 5), ['山田', '', '佐藤', '', '鈴木'])

  openRowMenu(window, 0, true)
  menuAction(window, 'strike')
  assert.ok(doc.querySelector('#sstable tbody tr[data-r="0"]').classList.contains('ss-leave'))
  openRowMenu(window, 0, false)
  assert.strictEqual(doc.querySelector('#ssrowmenu [data-ss-row-act="strike"]').textContent, '横線を消す')
  menuAction(window, 'strike')
  assert.ok(!doc.querySelector('#sstable tbody tr[data-r="0"]').classList.contains('ss-leave'))

  openRowMenu(window, 1, true)
  doc.dispatchEvent(new window.KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))
  assert.strictEqual(doc.getElementById('ssrowmenu').hidden, true)

  openRowMenu(window, 1, true)
  doc.body.dispatchEvent(new window.MouseEvent('mousedown', {bubbles: true}))
  assert.strictEqual(doc.getElementById('ssrowmenu').hidden, true)

  const input = doc.querySelector('#sstable input.ss-in[data-r="0"][data-k="name"]')
  input.focus()
  openRowMenu(window, 0, true)
  assert.strictEqual(doc.activeElement, input)
  input.dispatchEvent(new window.KeyboardEvent('keydown', {key: 'c', ctrlKey: true, bubbles: true}))
  input.dispatchEvent(new window.KeyboardEvent('keydown', {key: 'v', ctrlKey: true, bubbles: true}))
  const paste = new window.Event('paste', {bubbles: true, cancelable: true})
  Object.defineProperty(paste, 'clipboardData', {value: {getData: () => '山田'}})
  input.dispatchEvent(paste)
  assert.strictEqual(input.value, '山田')
}

async function testPrintPreviewSwitch() {
  const {window} = await mount()
  const doc = window.document
  assert.strictEqual(doc.querySelector('.ss-tab[data-sstab="sorted"]'), null)
  assert.strictEqual(doc.getElementById('ss-sort-print'), null)
  setCell(window, 0, 'name', '山田')
  setCell(window, 0, 'department', '営業')
  setCell(window, 0, 'item:0', 'L')
  setCell(window, 1, 'name', '佐藤')
  setCell(window, 1, 'department', '営業')
  setCell(window, 1, 'item:0', 'S')

  doc.getElementById('ssprint').click()
  const bar = doc.getElementById('ssprintpreviewbar')
  assert.ok(bar)
  assert.strictEqual(bar.hidden, false)
  assert.ok(doc.body.classList.contains('ss-previewing'))
  assert.ok(doc.getElementById('ssprintarea').innerHTML.includes('現場セット用'))
  assert.ok(!doc.getElementById('ssprintarea').innerHTML.includes('現場セット用・サイズ順'))
  const asisNames = [...doc.querySelectorAll('#ssprintarea td.ssp-name')].map((td) => td.textContent)
  assert.deepStrictEqual(asisNames.slice(0, 2), ['山田', '佐藤'])

  doc.getElementById('ssprintmodesorted').click()
  assert.ok(doc.getElementById('ssprintarea').innerHTML.includes('現場セット用・サイズ順'))
  const sortedNames = [...doc.querySelectorAll('#ssprintarea td.ssp-name')].map((td) => td.textContent)
  assert.deepStrictEqual(sortedNames.slice(0, 2), ['佐藤', '山田'])
  assert.strictEqual(doc.getElementById('ssprintmodesorted').getAttribute('aria-pressed'), 'true')

  doc.getElementById('ssprintmodeasis').click()
  assert.ok(!doc.getElementById('ssprintarea').innerHTML.includes('現場セット用・サイズ順'))
  const backNames = [...doc.querySelectorAll('#ssprintarea td.ssp-name')].map((td) => td.textContent)
  assert.deepStrictEqual(backNames.slice(0, 2), ['山田', '佐藤'])

  let printed = 0
  window.print = () => { printed += 1 }
  doc.getElementById('ssprintpreviewdo').click()
  assert.strictEqual(printed, 1)

  doc.getElementById('ssprintpreviewclose').click()
  assert.strictEqual(bar.hidden, true)
  assert.ok(!doc.body.classList.contains('ss-previewing'))
}

async function testLabelCheckboxesSameSize() {
  const {window} = await mount()
  const doc = window.document
  doc.querySelector('.ss-tab[data-sstab="label"]').click()
  const boxes = [...doc.querySelectorAll('#ssl-prod-checks input[type="checkbox"]')]
  assert.ok(boxes.length >= 3)
  const css = fs.readFileSync(path.join(ROOT, 'size-sheets.css'), 'utf8')
  assert.ok(css.includes('.ss-lbl-prods input[type="checkbox"]'))
  assert.ok(css.includes('#sslabeltable input[type="checkbox"]'))
  const rule = css.match(/\.ss-lbl-prods input\[type="checkbox"\],\s*#sslabeltable input\[type="checkbox"\]\{[^}]+\}/)
  assert.ok(rule)
  assert.ok(rule[0].includes('width:13px'))
  assert.ok(rule[0].includes('height:13px'))
  assert.ok(rule[0].includes('min-width:13px'))
  assert.ok(rule[0].includes('max-width:13px'))
}

;(async () => {
  testVersionAndRemovedButtons()
  await testHeaderPlusMinus()
  await testBottomPlusAddsRow()
  await testBottomPlusFiftyAddsRows()
  await testRowContextMenu()
  await testPrintPreviewSwitch()
  await testLabelCheckboxesSameSize()
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
