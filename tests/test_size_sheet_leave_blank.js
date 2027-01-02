'use strict'
/**
 * サイズ表の手動横線と空白行挿入（jsdom・ダミーデータのみ）。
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

function rowEl(doc, row) {
  return doc.querySelector(`#sstable tbody tr[data-r="${row}"]`)
}

function names(doc) {
  return [...doc.querySelectorAll('#sstable input.ss-in[data-k="name"]')].map((el) => el.value)
}

function notes(doc) {
  return [...doc.querySelectorAll('#sstable input.ss-in[data-k="note"]')].map((el) => el.value)
}

function mouseDown(win, row, col, shift) {
  const td = win.document.querySelector(`#sstable tbody td[data-r="${row}"][data-c="${col}"]`)
  assert.ok(td, `cell ${row},${col}`)
  td.dispatchEvent(new win.MouseEvent('mousedown', {bubbles: true, button: 0, shiftKey: !!shift}))
}

function focusCell(win, row, key) {
  const input = win.document.querySelector(`#sstable input.ss-in[data-r="${row}"][data-k="${key}"]`)
  assert.ok(input, `${key} row ${row}`)
  input.focus()
  input.dispatchEvent(new win.FocusEvent('focusin', {bubbles: true}))
  return input
}

function undo(win) {
  win.document.dispatchEvent(new win.KeyboardEvent('keydown', {
    key: 'z',
    ctrlKey: true,
    bubbles: true,
  }))
}

function redo(win) {
  win.document.dispatchEvent(new win.KeyboardEvent('keydown', {
    key: 'y',
    ctrlKey: true,
    bubbles: true,
  }))
}

function printNos(doc) {
  return [...doc.querySelectorAll('#ssprintarea tbody tr td.ssp-no')].map((td) => td.textContent)
}

function openRowMenu(win, row) {
  const td = win.document.querySelector(`#sstable tbody tr[data-r="${row}"] td.ss-no`)
    || win.document.querySelector(`#sstable tbody tr[data-r="${row}"] td`)
  assert.ok(td, `row ${row}`)
  td.dispatchEvent(new win.MouseEvent('contextmenu', {bubbles: true, cancelable: true, clientX: 24, clientY: 24}))
}

function menuAction(win, act) {
  const btn = win.document.querySelector(`#ssrowmenu [data-ss-row-act="${act}"]`)
  assert.ok(btn, act)
  btn.click()
}

function strikeSelected(win, row) {
  if (row != null) openRowMenu(win, row)
  menuAction(win, 'strike')
}

function insertAbove(win, row) {
  if (row != null) openRowMenu(win, row)
  menuAction(win, 'insert-above')
}

function openPrintPreview(doc) {
  doc.getElementById('ssprint').click()
}

function setPrintMode(doc, sorted) {
  doc.getElementById(sorted ? 'ssprintmodesorted' : 'ssprintmodeasis').click()
}

async function mount() {
  const toasts = []
  const fetches = []
  const copies = []
  const prints = []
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
  window.toast = (msg) => { toasts.push(String(msg || '')) }
  window.api = (...args) => hooks.api(...args)
  window.confirm = (...args) => hooks.confirm(...args)
  window.currentUser = {role: 'owner'}
  window.print = () => {}
  window.queuePrint = (rows) => { prints.push(rows) }
  window.fetch = async (url, opts) => {
    const body = opts && opts.body ? JSON.parse(opts.body) : null
    fetches.push({url: String(url), body})
    return {
      ok: true,
      status: 200,
      json: async () => ({}),
      blob: async () => new window.Blob(['xlsx']),
    }
  }
  Object.defineProperty(window.navigator, 'clipboard', {
    configurable: true,
    value: {
      writeText: async (text) => { copies.push(String(text || '')) },
    },
  })
  window.HTMLCanvasElement.prototype.getContext = () => null
  window.eval(fs.readFileSync(path.join(ROOT, 'size-sheets.js'), 'utf8'))
  await window.loadSizeSheets()
  return {window, hooks, toasts, fetches, copies, prints}
}

function testVersionAndCss() {
  const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
  const css = fs.readFileSync(path.join(ROOT, 'size-sheets.css'), 'utf8')
  assert.ok(html.includes('/size-sheets.js?v=20270102_ss_add50'))
  assert.ok(html.includes('/size-sheets.css?v=20270102_ss_add50'))
  assert.ok(css.includes('#sstable tr.ss-leave'))
  assert.ok(css.includes('#sssortedtable tr.ss-leave'))
  assert.ok(css.includes('.ss-print-table tbody tr.ss-leave td'))
  assert.ok(!css.includes('line-through'))
  assert.ok(css.includes('#sstable tr.ss-leave td:not(.ss-note)::after'))
  assert.ok(css.includes('#sssortedtable tr.ss-leave td:not(.ss-note)::after'))
  assert.ok(css.includes('#sstable tr.ss-leave td.ss-e::after'))
  assert.ok(css.includes('#sssortedtable tr.ss-leave td.ss-e::after'))
  assert.ok(css.includes('.ss-print-table tbody tr.ss-leave td:not(.ssp-note):not(.ssp-chk)::after'))
  assert.ok(css.includes('.ss-print-table tbody tr.ss-leave td.ssp-code::after'))
  assert.ok(css.includes('pointer-events:none'))
}

async function testNoteDoesNotAutoStrike() {
  const {window} = await mount()
  const doc = window.document
  assert.strictEqual(doc.getElementById('ssaddrows'), null)
  assert.strictEqual(doc.getElementById('ssinsertrow'), null)
  assert.strictEqual(doc.getElementById('ssstrike'), null)
  assert.ok(doc.getElementById('ssaddrow'))
  assert.ok(doc.getElementById('ssrowmenu'))

  setCell(window, 0, 'name', '山田')
  setCell(window, 0, 'note', '退社')
  setCell(window, 1, 'name', '佐藤')
  setCell(window, 1, 'note', '退社 12月')
  setCell(window, 2, 'name', '鈴木')
  setCell(window, 2, 'note', '在籍')

  assert.ok(!rowEl(doc, 0).classList.contains('ss-leave'))
  assert.ok(!rowEl(doc, 1).classList.contains('ss-leave'))
  assert.ok(!rowEl(doc, 2).classList.contains('ss-leave'))

  setCell(window, 0, 'note', '復職')
  assert.ok(!rowEl(doc, 0).classList.contains('ss-leave'))
  setCell(window, 0, 'note', '退社')
  assert.ok(!rowEl(doc, 0).classList.contains('ss-leave'))
}

async function testManualStrikeToggle() {
  const {window, toasts} = await mount()
  const doc = window.document
  setCell(window, 0, 'name', '山田')
  setCell(window, 0, 'note', '退社')
  setCell(window, 1, 'name', '佐藤')
  setCell(window, 2, 'name', '鈴木')

  focusCell(window, 0, 'name')
  strikeSelected(window, 0)
  assert.ok(rowEl(doc, 0).classList.contains('ss-leave'))
  assert.ok(rowEl(doc, 0).querySelector('td.ss-no'))
  assert.ok(rowEl(doc, 0).querySelector('td.ss-e'))
  assert.ok(rowEl(doc, 0).querySelector('td.ss-note'))
  assert.strictEqual(rowEl(doc, 0).lastElementChild.className, 'ss-note')
  assert.strictEqual(rowEl(doc, 0).querySelectorAll('td').length, rowEl(doc, 2).querySelectorAll('td').length)
  assert.ok(!rowEl(doc, 1).classList.contains('ss-leave'))
  assert.strictEqual(notes(doc)[0], '退社')

  setCell(window, 0, 'note', '在籍')
  assert.ok(rowEl(doc, 0).classList.contains('ss-leave'))
  setCell(window, 0, 'note', '退社')
  assert.ok(rowEl(doc, 0).classList.contains('ss-leave'))

  focusCell(window, 0, 'name')
  strikeSelected(window, 0)
  assert.ok(!rowEl(doc, 0).classList.contains('ss-leave'))

  mouseDown(window, 1, 0, false)
  mouseDown(window, 2, 1, true)
  strikeSelected(window, 1)
  assert.ok(rowEl(doc, 1).classList.contains('ss-leave'))
  assert.ok(rowEl(doc, 2).classList.contains('ss-leave'))
  strikeSelected(window, 1)
  assert.ok(!rowEl(doc, 1).classList.contains('ss-leave'))
  assert.ok(!rowEl(doc, 2).classList.contains('ss-leave'))

  mouseDown(window, 0, 0, false)
  strikeSelected(window, 0)
  mouseDown(window, 0, 0, false)
  mouseDown(window, 1, 1, true)
  strikeSelected(window, 1)
  assert.ok(rowEl(doc, 0).classList.contains('ss-leave'))
  assert.ok(rowEl(doc, 1).classList.contains('ss-leave'))

  undo(window)
  assert.ok(rowEl(doc, 0).classList.contains('ss-leave'))
  assert.ok(!rowEl(doc, 1).classList.contains('ss-leave'))
  undo(window)
  assert.ok(!rowEl(doc, 0).classList.contains('ss-leave'))
  redo(window)
  assert.ok(rowEl(doc, 0).classList.contains('ss-leave'))
  redo(window)
  assert.ok(rowEl(doc, 1).classList.contains('ss-leave'))

  openPrintPreview(doc)
  setPrintMode(doc, true)
  const sortedRows = [...doc.querySelectorAll('#sssortedtable tbody tr')]
  assert.strictEqual(sortedRows.length, 3)
  const leaveSorted = sortedRows.filter((tr) => tr.classList.contains('ss-leave'))
  assert.strictEqual(leaveSorted.length, 2)
  assert.ok(leaveSorted.every((tr) => tr.querySelector('td.ss-no')))
  assert.ok(leaveSorted.every((tr) => tr.querySelector('td.ss-e') && tr.querySelector('td.ss-note')))
  assert.ok(leaveSorted.every((tr) => tr.lastElementChild.classList.contains('ss-note')))
  assert.ok(sortedRows.some((tr) => tr.textContent.includes('鈴木') && !tr.classList.contains('ss-leave')))

  doc.querySelector('.ss-tab[data-sstab="label"]').click()
  assert.strictEqual(doc.querySelectorAll('#sslabeltable tr.ss-leave').length, 0)
  assert.ok(!doc.getElementById('sslabeltable').innerHTML.includes('ss-leave'))

  doc.querySelector('.ss-tab[data-sstab="size"]').click()
  openPrintPreview(doc)
  setPrintMode(doc, false)
  const printHtml = doc.getElementById('ssprintarea').innerHTML
  assert.ok(printHtml.includes('ss-leave'))
  assert.ok(printHtml.includes('山田'))
  const printRows = [...doc.querySelectorAll('#ssprintarea tbody tr')]
  const leavePrintRows = printRows.filter((tr) => tr.classList.contains('ss-leave'))
  assert.strictEqual(leavePrintRows.length, 2)
  for (const tr of leavePrintRows) {
    assert.ok(tr.querySelector('td.ssp-no'))
    assert.ok(tr.querySelector('td.ssp-code'))
    assert.ok(tr.querySelector('td.ssp-note'))
    assert.strictEqual(tr.querySelectorAll('td.ssp-chk').length, 2)
    const cells = [...tr.children]
    assert.strictEqual(cells[cells.length - 3].className, 'ssp-note')
    assert.ok(cells[cells.length - 2].classList.contains('ssp-chk'))
    assert.ok(cells[cells.length - 1].classList.contains('ssp-chk'))
  }
  assert.ok(printRows.filter((tr) => !tr.classList.contains('ss-leave')).every((tr) => !tr.classList.contains('ss-leave')))

  setPrintMode(doc, true)
  const sortedPrintRows = [...doc.querySelectorAll('#ssprintarea tbody tr')]
  const leaveSortedPrint = sortedPrintRows.filter((tr) => tr.classList.contains('ss-leave'))
  assert.strictEqual(leaveSortedPrint.length, 2)
  for (const tr of leaveSortedPrint) {
    assert.ok(tr.querySelector('td.ssp-code'))
    assert.ok(tr.querySelector('td.ssp-note'))
    assert.strictEqual(tr.querySelectorAll('td.ssp-chk').length, 2)
  }
  assert.ok(sortedPrintRows.some((tr) => tr.textContent.includes('鈴木') && !tr.classList.contains('ss-leave')))
}

async function testInsertBlankRow() {
  const {window, toasts} = await mount()
  const doc = window.document
  setCell(window, 0, 'name', '山田')
  setCell(window, 1, 'name', '佐藤')
  setCell(window, 2, 'name', '鈴木')
  assert.deepStrictEqual(names(doc).slice(0, 3), ['山田', '佐藤', '鈴木'])

  focusCell(window, 1, 'name')
  insertAbove(window, 1)
  assert.deepStrictEqual(names(doc).slice(0, 4), ['山田', '', '佐藤', '鈴木'])
  assert.strictEqual(notes(doc)[1], '')

  undo(window)
  assert.deepStrictEqual(names(doc).slice(0, 3), ['山田', '佐藤', '鈴木'])
  redo(window)
  assert.deepStrictEqual(names(doc).slice(0, 4), ['山田', '', '佐藤', '鈴木'])

  mouseDown(window, 2, 0, false)
  mouseDown(window, 3, 1, true)
  insertAbove(window, 2)
  assert.deepStrictEqual(names(doc).slice(0, 5), ['山田', '', '', '佐藤', '鈴木'])
}

async function testInsertAtMaxRows() {
  const {window, hooks, toasts} = await mount()
  const doc = window.document
  const filled = []
  for (let i = 0; i < 500; i++) {
    filled.push({
      customer: '', department: '', managementNo: '', name: `人${i + 1}`,
      items: ['', '', ''], qtys: ['', '', ''], employeeCode: '', note: '',
    })
  }
  hooks.api = async (pathName) => {
    if (String(pathName).startsWith('/api/size-sheets/')) {
      return {
        id: 1,
        title: '上限',
        customer: '',
        products: ['商品1', '商品2', '商品3'],
        rows: filled,
      }
    }
    return {sheets: []}
  }
  const list = doc.getElementById('sslist')
  list.innerHTML = '<option value="">（新規シート）</option><option value="1">上限</option>'
  list.value = '1'
  await list.onchange()
  assert.strictEqual(doc.querySelectorAll('#sstable tbody tr').length, 500)

  focusCell(window, 499, 'name')
  insertAbove(window, 499)
  assert.ok(toasts.some((msg) => msg.includes('最大500行')))
  assert.strictEqual(doc.querySelectorAll('#sstable tbody tr').length, 500)
  assert.strictEqual(names(doc)[499], '人500')

  setCell(window, 499, 'name', '')
  focusCell(window, 10, 'name')
  insertAbove(window, 10)
  assert.strictEqual(doc.querySelectorAll('#sstable tbody tr').length, 500)
  assert.strictEqual(names(doc)[9], '人10')
  assert.strictEqual(names(doc)[10], '')
  assert.strictEqual(names(doc)[11], '人11')
  assert.strictEqual(names(doc)[499], '人499')
}

async function testSaveReloadAndOutputs() {
  const {window, hooks, fetches, copies, prints} = await mount()
  const doc = window.document
  setCell(window, 0, 'name', '山田')
  setCell(window, 0, 'note', '退社')
  setCell(window, 1, 'name', '佐藤')
  setCell(window, 1, 'item:0', 'M')
  setCell(window, 2, 'name', '鈴木')
  setCell(window, 2, 'item:0', 'S')

  focusCell(window, 0, 'name')
  strikeSelected(window, 0)
  assert.ok(rowEl(doc, 0).classList.contains('ss-leave'))

  focusCell(window, 1, 'name')
  insertAbove(window, 1)
  assert.deepStrictEqual(names(doc).slice(0, 4), ['山田', '', '佐藤', '鈴木'])

  let saved = null
  hooks.api = async (pathName, body) => {
    if (pathName === '/api/size-sheets/save') {
      saved = body
      return {
        id: 7,
        title: body.title,
        customer: '',
        products: body.products,
        rows: body.rows.filter((row, idx, arr) => {
          const filled = !!(row.customer || row.department || row.managementNo || row.name || row.employeeCode || row.note || (row.items || []).some(Boolean) || (row.qtys || []).some(Boolean))
          if (filled) return true
          return arr.slice(idx + 1).some((later) => !!(later.customer || later.department || later.managementNo || later.name || later.employeeCode || later.note || (later.items || []).some(Boolean) || (later.qtys || []).some(Boolean)))
        }),
        updatedAt: '2026-12-25T00:00:00',
        updatedBy: 'ownerダミー',
      }
    }
    if (String(pathName) === '/api/size-sheets/7') {
      return {
        id: 7,
        title: '空白確認',
        customer: '',
        products: ['商品1', '商品2', '商品3'],
        rows: [
          {customer: '', department: '', managementNo: '', name: '山田', items: ['', '', ''], qtys: ['', '', ''], employeeCode: '', note: '退社', strike: true},
          {customer: '', department: '', managementNo: '', name: '', items: ['', '', ''], qtys: ['', '', ''], employeeCode: '', note: ''},
          {customer: '', department: '', managementNo: '', name: '佐藤', items: ['M', '', ''], qtys: ['', '', ''], employeeCode: '', note: ''},
          {customer: '', department: '', managementNo: '', name: '鈴木', items: ['S', '', ''], qtys: ['', '', ''], employeeCode: '', note: ''},
        ],
      }
    }
    return {sheets: [{id: 7, title: '空白確認', rowCount: 3, updatedAt: '2026-12-25T00:00:00', updatedBy: 'ownerダミー'}]}
  }
  doc.getElementById('sstitle').value = '空白確認'
  doc.getElementById('sstitle').dispatchEvent(new window.Event('input', {bubbles: true}))
  await doc.getElementById('sssave').onclick()
  assert.ok(saved)
  assert.strictEqual(saved.rows[0].name, '山田')
  assert.strictEqual(saved.rows[0].strike, true)
  assert.strictEqual(saved.rows[1].name, '')
  assert.strictEqual(saved.rows[2].name, '佐藤')

  const list = doc.getElementById('sslist')
  list.innerHTML = '<option value="">（新規シート）</option><option value="7">空白確認</option>'
  list.value = '7'
  await list.onchange()
  assert.deepStrictEqual(names(doc).slice(0, 4), ['山田', '', '佐藤', '鈴木'])
  assert.ok(rowEl(doc, 0).classList.contains('ss-leave'))
  assert.ok(!rowEl(doc, 1).classList.contains('ss-leave'))

  await doc.getElementById('ssxlsx').onclick()
  const normal = fetches.find((item) => item.url === '/api/size-sheets/xlsx' && item.body && !String(item.body.title).includes('サイズ順'))
  assert.ok(normal)
  assert.strictEqual(normal.body.rows.length, 4)
  assert.strictEqual(normal.body.rows[0].strike, true)
  assert.strictEqual(normal.body.rows[1].name, '')
  assert.strictEqual(normal.body.rows[3].name, '鈴木')
  assert.ok(normal.body.rows.every((row, idx) => idx < 4 || !(row.name || row.note)))

  openPrintPreview(doc)
  setPrintMode(doc, true)
  const sortedNames = [...doc.querySelectorAll('#sssortedtable tbody tr td:nth-child(4)')].map((td) => td.textContent)
  assert.deepStrictEqual(sortedNames, ['鈴木', '佐藤', '山田'])
  assert.strictEqual(doc.querySelectorAll('#sssortedtable tbody tr').length, 3)
  assert.ok([...doc.querySelectorAll('#sssortedtable tbody tr')].some((tr) => tr.textContent.includes('山田') && tr.classList.contains('ss-leave')))

  await doc.getElementById('ss-sort-xlsx').onclick()
  const sorted = fetches.find((item) => item.url === '/api/size-sheets/xlsx' && item.body && String(item.body.title).includes('サイズ順'))
  assert.ok(sorted)
  assert.strictEqual(sorted.body.rows.length, 3)
  assert.ok(sorted.body.rows.every((row) => row.name))
  assert.deepStrictEqual(sorted.body.rows.map((row) => row.name), ['鈴木', '佐藤', '山田'])
  assert.strictEqual(sorted.body.rows.find((row) => row.name === '山田').strike, true)

  assert.strictEqual(doc.querySelectorAll('#ssprintarea tbody tr').length, 3)
  assert.deepStrictEqual(printNos(doc), ['1', '2', '3'])

  doc.getElementById('ssprintpreviewclose').click()
  await doc.getElementById('sscopy').onclick()
  assert.ok(copies.length)
  const copyLines = copies[copies.length - 1].split(/\r?\n/)
  assert.strictEqual(copyLines.length, 5)
  assert.ok(copyLines[2].split('\t').every((cell) => !cell))
  assert.ok(!copyLines[4].split('\t').every((cell) => !cell))
  assert.ok(copyLines[1].includes('山田'))
  assert.ok(copyLines[3].includes('佐藤'))
  assert.ok(copyLines[4].includes('鈴木'))

  openPrintPreview(doc)
  setPrintMode(doc, false)
  const printRows = [...doc.querySelectorAll('#ssprintarea tbody tr')]
  assert.strictEqual(printRows.length, 4)
  assert.deepStrictEqual(printNos(doc), ['1', '', '2', '3'])
  assert.ok(printRows[0].classList.contains('ss-leave'))
  assert.ok(!printRows[1].textContent.includes('山田'))
  assert.ok(printRows[2].textContent.includes('佐藤'))

  doc.getElementById('ssaddress').click()
  assert.ok(prints.length)
  const addressItems = prints[prints.length - 1].filter(Boolean)
  assert.strictEqual(addressItems.length, 3)
  assert.ok(addressItems.every((item) => item.employee))
  const addressHtml = JSON.stringify(prints[prints.length - 1])
  assert.ok(!addressHtml.includes('ss-leave'))
  assert.ok(!addressHtml.includes('line-through'))
}

;(async () => {
  testVersionAndCss()
  await testNoteDoesNotAutoStrike()
  await testManualStrikeToggle()
  await testInsertBlankRow()
  await testInsertAtMaxRows()
  await testSaveReloadAndOutputs()
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
