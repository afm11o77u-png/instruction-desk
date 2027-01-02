'use strict'
/**
 * サイズ表の列見出し並べ替え（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const {JSDOM} = require('jsdom')

const ROOT = path.join(__dirname, '..')

function column(doc, key) {
  return [...doc.querySelectorAll(`#sstable input.ss-in[data-k="${key}"]`)].map((el) => el.value)
}

function setCell(win, row, key, value) {
  const input = win.document.querySelector(`#sstable input.ss-in[data-r="${row}"][data-k="${key}"]`)
  assert.ok(input, `${key} row ${row}`)
  input.value = value
  input.dispatchEvent(new win.Event('input', {bubbles: true}))
}

function sortButton(doc, label) {
  return [...doc.querySelectorAll('#sstable thead button[data-sort-col]')].find((b) => b.textContent.includes(label))
}

function arrows(doc) {
  return [...doc.querySelectorAll('#sstable thead button[data-sort-col]')].map((b) => {
    if (b.textContent.includes('↑')) return '↑'
    if (b.textContent.includes('↓')) return '↓'
    return ''
  }).filter(Boolean)
}

function undo(win) {
  win.document.dispatchEvent(new win.KeyboardEvent('keydown', {
    key: 'z',
    ctrlKey: true,
    bubbles: true,
  }))
}

async function mount() {
  const hooks = {
    api: async () => ({sheets: []}),
    confirm: () => true,
  }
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
  window.eval(fs.readFileSync(path.join(ROOT, 'size-sheets.js'), 'utf8'))
  await window.loadSizeSheets()
  return {window, hooks}
}

async function testNameSort() {
  const {window, hooks} = await mount()
  const doc = window.document
  const status = doc.getElementById('ssstatus').textContent
  assert.ok(status.includes('見出しクリックで並べ替え・▼で列選択'))
  assert.ok(!status.includes('列見出しクリックで範囲選択'))

  const nameBtn = sortButton(doc, '氏名のみ')
  assert.ok(nameBtn)
  const th = nameBtn.closest('th')
  assert.ok(!th.hasAttribute('data-sel-col'))
  const sel = th.querySelector('button[data-sel-col]')
  assert.strictEqual(sel.textContent, '▼')

  // 0 う / 1 空行 / 2 あ / 3 氏名空の入力行 / 4 い / 5 あ（安定ソートの後側）
  setCell(window, 0, 'name', 'う')
  setCell(window, 0, 'note', '1')
  setCell(window, 2, 'name', 'あ')
  setCell(window, 2, 'note', '2')
  setCell(window, 3, 'customer', '客')
  setCell(window, 3, 'note', 'E')
  setCell(window, 4, 'name', 'い')
  setCell(window, 4, 'note', '3')
  setCell(window, 5, 'name', 'あ')
  setCell(window, 5, 'note', '4')

  sel.click()
  assert.ok(doc.querySelector('#sstable thead th.ss-col-selected'))

  nameBtn.click()
  assert.deepStrictEqual(column(doc, 'note').slice(0, 5), ['2', '4', '3', '1', 'E'])
  assert.ok(column(doc, 'note').slice(5).every((v) => v === ''))
  assert.deepStrictEqual(arrows(doc), ['↑'])
  assert.strictEqual(doc.querySelectorAll('#sstable .ss-col-selected,#sstable .ss-cell-selected').length, 0)

  sortButton(doc, '氏名のみ').click()
  assert.deepStrictEqual(column(doc, 'note').slice(0, 5), ['1', '3', '2', '4', 'E'])
  assert.ok(column(doc, 'note').slice(5).every((v) => v === ''))
  assert.deepStrictEqual(arrows(doc), ['↓'])

  undo(window)
  undo(window)
  assert.deepStrictEqual(column(doc, 'note').slice(0, 6), ['1', '', '2', 'E', '3', '4'])
  assert.deepStrictEqual(arrows(doc), [])

  sortButton(doc, '備考').click()
  assert.deepStrictEqual(column(doc, 'note').slice(0, 5), ['1', '2', '3', '4', 'E'])
  assert.deepStrictEqual(arrows(doc), ['↑'])

  undo(window)
  sortButton(doc, '氏名のみ').click()
  setCell(window, 0, 'name', 'ん')
  assert.deepStrictEqual(column(doc, 'note').slice(0, 5), ['2', '4', '3', '1', 'E'])

  hooks.api = async (path) => {
    if (String(path).startsWith('/api/size-sheets/')) {
      return {
        id: 1,
        title: 'dummy',
        customer: '',
        products: ['商品1', '商品2', '商品3'],
        rows: [{
          customer: '', department: '', managementNo: '', name: '再読',
          items: ['', '', ''], qtys: ['', '', ''], employeeCode: '', note: 'R',
        }],
      }
    }
    return {sheets: []}
  }
  const list = doc.getElementById('sslist')
  list.innerHTML = '<option value="">（新規シート）</option><option value="1">dummy</option>'
  list.value = '1'
  await list.onchange()
  assert.strictEqual(column(doc, 'name')[0], '再読')
  assert.deepStrictEqual(arrows(doc), [])
}

async function testNaturalOrder() {
  const {window} = await mount()
  const doc = window.document
  setCell(window, 0, 'employeeCode', '10')
  setCell(window, 0, 'note', 'A')
  setCell(window, 1, 'employeeCode', 'b')
  setCell(window, 1, 'note', 'B')
  setCell(window, 2, 'employeeCode', '2')
  setCell(window, 2, 'note', 'C')
  setCell(window, 3, 'employeeCode', 'B')
  setCell(window, 3, 'note', 'D')
  setCell(window, 4, 'employeeCode', 'Ａ')
  setCell(window, 4, 'note', 'W1')
  setCell(window, 5, 'employeeCode', 'a')
  setCell(window, 5, 'note', 'W2')
  sortButton(doc, '社員番号').click()
  // 2 < 10 < Ａ=a < b=B。大文字小文字・全角半角は同じ扱いで、同じ値は元の順。
  assert.deepStrictEqual(column(doc, 'note').slice(0, 6), ['C', 'A', 'W1', 'W2', 'B', 'D'])
}

async function testSizeSort() {
  const {window} = await mount()
  const doc = window.document
  const rows = [
    [0, '3L', 'A'],
    [2, 'S', 'B'],
    [3, 'LL', 'C'],
    [4, 'L', 'D'],
    [5, 'M', 'E'],
    [6, '', 'F'],
    [7, '10', 'N10'],
    [8, '2', 'N2'],
    [9, '特注', 'Z'],
    [10, '7号', 'H7'],
    [11, '11号', 'H11'],
  ]
  for (const [row, size, note] of rows) {
    if (size) setCell(window, row, 'item:0', size)
    setCell(window, row, 'note', note)
    if (!size) setCell(window, row, 'customer', '客')
  }

  const input = doc.querySelector('#sstable input.ss-pname')
  const prodBtn = doc.querySelector('#sstable thead th.ss-p button[data-sort-col]')
  assert.strictEqual(prodBtn.textContent, '⇅')
  input.click()
  assert.strictEqual(column(doc, 'note')[0], 'A')
  assert.strictEqual(prodBtn.textContent, '⇅')

  prodBtn.click()
  const asc = ['B', 'E', 'D', 'C', 'A', 'N2', 'H7', 'N10', 'H11', 'Z', 'F']
  assert.deepStrictEqual(column(doc, 'note').slice(0, asc.length), asc)
  assert.ok(column(doc, 'note').slice(asc.length).every((v) => v === ''))
  assert.strictEqual(doc.querySelector('#sstable thead th.ss-p button[data-sort-col]').textContent, '↑')

  doc.querySelector('#sstable thead th.ss-p button[data-sort-col]').click()
  const desc = ['Z', 'H11', 'N10', 'H7', 'N2', 'A', 'C', 'D', 'E', 'B', 'F']
  assert.deepStrictEqual(column(doc, 'note').slice(0, desc.length), desc)
  assert.ok(column(doc, 'note').slice(desc.length).every((v) => v === ''))
  assert.strictEqual(doc.querySelector('#sstable thead th.ss-p button[data-sort-col]').textContent, '↓')
}

function testVersion() {
  const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
  assert.ok(html.includes('/size-sheets.js?v=20270102_ss_add50'))
  assert.ok(!html.includes('/size-sheets.js?v=20270101_ss_ui1'))
  assert.ok(!html.includes('/size-sheets.js?v=20270101_ss_batch5'))
  assert.ok(!html.includes('/size-sheets.js?v=20261225_ss_strike'))
  assert.ok(!html.includes('/size-sheets.js?v=20261225_ss_leave'))
  assert.ok(!html.includes('/size-sheets.js?v=20261222_ss_logs'))
  assert.ok(!html.includes('/size-sheets.js?v=20261222_floor2_ss'))
  assert.ok(!html.includes('/size-sheets.js?v=20261217_ss_sort'))
  assert.ok(!html.includes('/size-sheets.js?v=20261203_10'))
}

;(async () => {
  testVersion()
  await testNameSort()
  await testNaturalOrder()
  await testSizeSort()
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
