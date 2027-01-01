'use strict'
/**
 * サイズ表のExcel取込画面（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const {JSDOM} = require('jsdom')

const ROOT = path.join(__dirname, '..')

function nativePreview() {
  return {
    native: true,
    sheetIndex: 1,
    sheets: ['メモ', 'サイズ表'],
    headerRow: 2,
    maxRow: 4,
    title: '往復サイズ表',
    customer: 'ダミー商事',
    site: '本社',
    products: ['上着'],
    rowCount: 1,
    productCount: 1,
    emptyRowCount: 0,
    emptyRows: [],
    unreadCount: 0,
    unreadCells: [],
    limitError: '',
    mapping: [
      {index: 0, header: 'No.', role: 'skip'},
      {index: 1, header: '顧客名', role: 'customer'},
    ],
    headers: ['No.', '顧客名'],
    previewRows: [{
      row: 3, department: '営業', managementNo: '001', name: '山田',
      items: ['M'], qtys: ['1'], employeeCode: 'E01',
    }],
    roles: [
      {id: 'skip', label: '使わない'},
      {id: 'department', label: '部署'},
      {id: 'product', label: '商品'},
    ],
  }
}

function customPreview() {
  return {
    native: false,
    sheetIndex: 0,
    sheets: ['一覧'],
    headerRow: 4,
    maxRow: 5,
    title: '別形式サイズ表',
    customer: '別顧客',
    products: ['ブルゾン'],
    rowCount: 1,
    productCount: 1,
    emptyRowCount: 1,
    emptyRows: [6],
    unreadCount: 1,
    unreadCells: [{row: 5, col: 5, header: 'ブルゾン', value: '#N/A'}],
    limitError: '',
    mapping: [
      {index: 0, header: '所属', role: 'department'},
      {index: 1, header: 'ブルゾン', role: 'product', productName: 'ブルゾン'},
    ],
    headers: ['所属', 'ブルゾン'],
    previewRows: [{
      row: 5, department: '製造', managementNo: 'A-1', name: '高橋',
      items: ['L'], qtys: ['2'], employeeCode: 'Z9',
    }],
    roles: [
      {id: 'skip', label: '使わない'},
      {id: 'department', label: '部署'},
      {id: 'managementNo', label: '管理番号'},
      {id: 'name', label: '氏名'},
      {id: 'employeeCode', label: '社員番号'},
      {id: 'note', label: '備考'},
      {id: 'product', label: '商品'},
    ],
  }
}

async function mount() {
  const calls = []
  const toasts = []
  const hooks = {
    preview: nativePreview(),
    save: {
      id: 21,
      title: '往復サイズ表',
      customer: 'ダミー商事',
      products: ['上着'],
      rows: [{
        customer: 'ダミー商事', department: '営業', managementNo: '001', name: '山田',
        items: ['M'], qtys: ['1'], employeeCode: 'E01', note: '', strike: false,
      }],
      updatedAt: '2027-01-01T12:00:00',
      updatedBy: '山田',
    },
  }
  const dom = new JSDOM('<!doctype html><html><body><div id="nameinfodesk"></div><div id="toast"></div></body></html>', {
    url: 'http://localhost/',
    runScripts: 'dangerously',
  })
  const {window} = dom
  window.$ = (sel) => window.document.querySelector(sel)
  window.toast = (msg) => { toasts.push(String(msg || '')) }
  window.confirm = () => true
  window.currentUser = {role: 'owner', name: '山田', login: 'yamada@example.test'}
  window.api = async (url, data) => {
    calls.push({url: String(url), data})
    if (url === '/api/size-sheets') return {sheets: []}
    if (url === '/api/size-sheets/import-preview') {
      if (typeof hooks.previewFn === 'function') return hooks.previewFn(data, calls)
      return hooks.preview
    }
    if (url === '/api/size-sheets/import-save') {
      if (typeof hooks.saveFn === 'function') return hooks.saveFn(data, calls)
      return hooks.save
    }
    return {sheets: []}
  }
  window.eval(fs.readFileSync(path.join(ROOT, 'size-sheets.js'), 'utf8'))
  await window.loadSizeSheets()
  return {window, calls, toasts, hooks}
}

async function chooseFile(window, name) {
  const input = window.document.getElementById('ssimportfile')
  const file = new window.File([new Uint8Array([0x50, 0x4b, 0x03, 0x04])], name, {
    type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  })
  Object.defineProperty(input, 'files', {configurable: true, value: [file]})
  await input.onchange({target: input})
  await new Promise((resolve) => setTimeout(resolve, 30))
}

async function testImportButtonAndNativePreview() {
  const {window, calls} = await mount()
  const doc = window.document
  const btn = doc.getElementById('ssimport')
  const xlsx = doc.getElementById('ssxlsx')
  assert.ok(btn, 'Excelから取り込む')
  assert.strictEqual(btn.textContent, 'Excelから取り込む')
  assert.ok(xlsx)
  assert.ok(btn.classList.contains('ss-quiet'))
  assert.ok(doc.getElementById('ssimportfile'))

  await chooseFile(window, 'native.xlsx')
  const previewCall = calls.find((c) => c.url === '/api/size-sheets/import-preview')
  assert.ok(previewCall, 'プレビューAPI')
  assert.ok(previewCall.data.file)
  assert.strictEqual(previewCall.data.sheet, undefined)
  assert.strictEqual(previewCall.data.site, undefined)
  const dlg = doc.getElementById('ssimportdialog')
  assert.ok(dlg)
  assert.ok(dlg.open || dlg.hasAttribute('open'))
  assert.strictEqual(doc.getElementById('ssimporttitle').value, '往復サイズ表')
  assert.strictEqual(doc.getElementById('ssimportcustomer').value, 'ダミー商事')
  assert.strictEqual(doc.getElementById('ssimportsite').value, '本社')
  const sheetSel = doc.getElementById('ssimportsheet')
  assert.ok(sheetSel)
  assert.strictEqual(sheetSel.parentElement.hidden, false)
  assert.strictEqual(sheetSel.value, '1')
  assert.ok(sheetSel.textContent.includes('サイズ表'))
  assert.ok(doc.getElementById('ssimportmapwrap').hidden)
  assert.ok(doc.getElementById('ssimportsummary').textContent.includes('1行'))
  assert.ok(doc.getElementById('ssimportsummary').textContent.includes('商品 1列'))
  assert.ok(doc.getElementById('ssimportpreview').textContent.includes('山田'))
  assert.strictEqual(doc.getElementById('ssimportsave').textContent, '新しいサイズ表として保存')
}

async function testCustomMappingAndSave() {
  const {window, calls, hooks} = await mount()
  hooks.preview = customPreview()
  hooks.save = {
    id: 22,
    title: '別形式サイズ表',
    customer: '別顧客',
    products: ['ブルゾン'],
    rows: [{
      customer: '', department: '製造', managementNo: 'A-1', name: '高橋',
      items: ['L'], qtys: ['2'], employeeCode: 'Z9', note: '至急', strike: false,
    }],
    updatedAt: '2027-01-01T12:10:00',
    updatedBy: '山田',
  }
  await chooseFile(window, 'custom.xlsx')
  const doc = window.document
  assert.strictEqual(doc.getElementById('ssimportmapwrap').hidden, false)
  const selects = [...doc.querySelectorAll('#ssimportmap select')]
  assert.strictEqual(selects.length, 2)
  assert.strictEqual(selects[0].value, 'department')
  assert.strictEqual(selects[1].value, 'product')
  const summary = doc.getElementById('ssimportsummary').textContent
  assert.ok(summary.includes('空行 1'))
  assert.ok(summary.includes('6'))
  assert.ok(summary.includes('読めなかったセル 1'))
  assert.ok(summary.includes('5行E') || summary.includes('5行'))

  doc.getElementById('ssimporttitle').value = '取込後タイトル'
  doc.getElementById('ssimportcustomer').value = '取込後顧客'
  await doc.getElementById('ssimportsave').onclick()
  await new Promise((resolve) => setTimeout(resolve, 30))
  const saveCall = calls.find((c) => c.url === '/api/size-sheets/import-save')
  assert.ok(saveCall, '保存API')
  assert.strictEqual(saveCall.data.title, '取込後タイトル')
  assert.strictEqual(saveCall.data.customer, '取込後顧客')
  assert.ok(Array.isArray(saveCall.data.mapping))
  assert.strictEqual(doc.getElementById('sstitle').value, '別形式サイズ表')
  const nameInput=[...doc.querySelectorAll('#sstable input.ss-in')].find((el)=>el.value==='高橋')
  assert.ok(nameInput, '取り込んだ氏名が表に出ること')
}

async function testLimitErrorDisablesSave() {
  const {window, hooks} = await mount()
  hooks.preview = Object.assign(nativePreview(), {
    limitError: '行数は500行までです。',
    rowCount: 501,
  })
  await chooseFile(window, 'limit.xlsx')
  const doc = window.document
  assert.ok(doc.getElementById('ssimporterror').textContent.includes('500行'))
  assert.strictEqual(doc.getElementById('ssimportsave').disabled, true)
}

async function testNewFileReplacesSiteAndOmitsSheet() {
  const {window, calls, hooks} = await mount()
  hooks.preview = nativePreview()
  await chooseFile(window, 'first.xlsx')
  const doc = window.document
  assert.strictEqual(doc.getElementById('ssimportsite').value, '本社')
  hooks.preview = Object.assign(nativePreview(), {site: '工場', title: '二枚目'})
  await chooseFile(window, 'second.xlsx')
  const previewCalls = calls.filter((c) => c.url === '/api/size-sheets/import-preview')
  const second = previewCalls[previewCalls.length - 1]
  assert.strictEqual(second.data.sheet, undefined)
  assert.strictEqual(second.data.site, undefined)
  assert.strictEqual(doc.getElementById('ssimportsite').value, '工場')
}

async function testSheetChangeAndStalePreviewAndDoubleSave() {
  const {window, calls, hooks} = await mount()
  let previewCount = 0
  hooks.previewFn = async (data) => {
    previewCount += 1
    const current = previewCount
    if (current === 1) {
      await new Promise((resolve) => setTimeout(resolve, 40))
      return Object.assign(nativePreview(), {title: '古いプレビュー', sheetIndex: 0})
    }
    return Object.assign(nativePreview(), {
      title: data && Number(data.sheet) === 0 ? 'メモ側' : '新しいプレビュー',
      sheetIndex: data && data.sheet != null ? Number(data.sheet) : 1,
    })
  }
  await chooseFile(window, 'multi.xlsx')
  const doc = window.document
  const sheetSel = doc.getElementById('ssimportsheet')
  sheetSel.value = '0'
  const pending = sheetSel.onchange()
  await new Promise((resolve) => setTimeout(resolve, 80))
  await pending
  assert.strictEqual(doc.getElementById('ssimporttitle').value, 'メモ側')
  assert.ok(calls.filter((c) => c.url === '/api/size-sheets/import-preview').length >= 2)

  let saveCount = 0
  hooks.saveFn = async () => {
    saveCount += 1
    await new Promise((resolve) => setTimeout(resolve, 40))
    return hooks.save
  }
  const saveBtn = doc.getElementById('ssimportsave')
  const first = saveBtn.onclick()
  assert.strictEqual(saveBtn.disabled, true)
  const second = saveBtn.onclick()
  await Promise.all([first, second])
  assert.strictEqual(saveCount, 1)
}

function testVersion() {
  const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
  assert.ok(html.includes('/size-sheets.js?v=20270101_ss_batch3'))
  assert.ok(html.includes('/size-sheets.css?v=20270101_ss_batch2'))
}

;(async () => {
  testVersion()
  await testImportButtonAndNativePreview()
  await testCustomMappingAndSave()
  await testLimitErrorDisablesSave()
  await testNewFileReplacesSiteAndOmitsSheet()
  await testSheetChangeAndStalePreviewAndDoubleSave()
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
