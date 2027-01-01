'use strict'
/**
 * サイズ表の変更ログ画面（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const {JSDOM} = require('jsdom')

const ROOT = path.join(__dirname, '..')

const sheet = {
  id: 7,
  title: '〇〇様 初回',
  customer: 'ダミー商事',
  products: ['上着'],
  rows: [{
    customer: 'ダミー商事', department: '営業', managementNo: '001', name: '山田',
    items: ['M'], qtys: ['1'], employeeCode: 'E01', note: '',
  }],
  createdAt: '2026-12-22T17:40:00',
  updatedAt: '2026-12-22T17:40:00',
  updatedBy: '山田',
}

const logsForSheet = [{
  id: 2,
  sheetId: 7,
  sheetTitle: '〇〇様 初回',
  action: 'update',
  actionLabel: '更新',
  actorName: '山田',
  actorLogin: 'yamada@example.test',
  at: '2026-12-22T18:10:00',
  changeCount: 1,
  changes: [{place: '1行目の 上着 サイズ', before: 'M', after: 'L'}],
}, {
  id: 1,
  sheetId: 7,
  sheetTitle: '〇〇様 初回',
  action: 'create',
  actionLabel: '新規作成',
  actorName: '山田',
  actorLogin: 'yamada@example.test',
  at: '2026-12-22T17:40:00',
  changeCount: 1,
  changes: [{place: 'シート名', before: '', after: '〇〇様 初回'}],
}]

async function mount() {
  const hooks = {
    api: async (url) => {
      const pathName = String(url)
      if (pathName === '/api/size-sheets') {
        return {sheets: [{
          id: 7, title: '〇〇様 初回', customer: 'ダミー商事',
          productCount: 1, rowCount: 12, updatedAt: '2026-12-22T17:40:00', updatedBy: '山田',
        }]}
      }
      if (pathName === '/api/size-sheets/7') return sheet
      if (pathName.startsWith('/api/size-sheets/logs')) {
        if (pathName.includes('sheet_id=7')) return {logs: logsForSheet}
        return {logs: logsForSheet.concat([{
          id: 3, sheetId: 8, sheetTitle: '別シート', action: 'delete', actionLabel: '削除',
          actorName: '佐藤', actorLogin: '', at: '2026-12-22T18:20:00', changeCount: 1,
          changes: [{place: 'シート名', before: '別シート', after: ''}],
        }])}
      }
      if (pathName === '/api/size-sheets/save') {
        return Object.assign({}, sheet, {
          title: '〇〇様 初回',
          updatedAt: '2026-12-22T18:10:00',
          updatedBy: '山田',
        })
      }
      return {sheets: []}
    },
  }
  const dom = new JSDOM('<!doctype html><html><body><div id="nameinfodesk"></div><div id="toast"></div></body></html>', {
    url: 'http://localhost/',
    runScripts: 'dangerously',
  })
  const {window} = dom
  window.$ = (sel) => window.document.querySelector(sel)
  window.toast = () => {}
  window.api = (...args) => hooks.api(...args)
  window.confirm = () => true
  window.currentUser = {role: 'owner', name: '山田', login: 'yamada@example.test'}
  window.eval(fs.readFileSync(path.join(ROOT, 'size-sheets.js'), 'utf8'))
  await window.loadSizeSheets()
  return {window, hooks}
}

async function testListAndStatusAndDialog() {
  const {window} = await mount()
  const doc = window.document
  const option = [...doc.querySelectorAll('#sslist option')].find((el) => el.value === '7')
  assert.ok(option, '保存済み一覧')
  assert.ok(option.textContent.includes('〇〇様 初回（12名 / 2026-12-22 17:40 / 山田）'), option.textContent)

  const list = doc.getElementById('sslist')
  list.value = '7'
  await list.onchange()
  const last = doc.getElementById('sslastsaved')
  assert.ok(last, '最後に保存した人')
  assert.ok(last.textContent.includes('山田'), last.textContent)
  assert.ok(last.textContent.includes('2026-12-22 17:40'), last.textContent)

  const btn = doc.getElementById('sslogs')
  assert.ok(btn)
  assert.strictEqual(btn.textContent, '変更ログ')
  await btn.onclick()
  const dlg = doc.getElementById('sslogdialog')
  assert.ok(dlg)
  assert.ok(dlg.open || dlg.hasAttribute('open'))
  const items = [...doc.querySelectorAll('#ssloglist .ss-log-item')]
  assert.strictEqual(items.length, 2)
  assert.ok(items[0].textContent.includes('更新'))
  assert.ok(items[0].textContent.includes('山田（yamada@example.test）'))
  items[0].open = true
  const firstTable = items[0].querySelector('.ss-log-table')
  assert.ok(firstTable.textContent.includes('1行目の 上着 サイズ'))
  assert.ok(firstTable.textContent.includes('M'))
  assert.ok(firstTable.textContent.includes('L'))
  items[1].open = true
  assert.ok(items[1].textContent.includes('（空欄）'))

  const all = doc.querySelector('input[name="sslogscope"][value="all"]')
  all.checked = true
  await all.onchange()
  const allItems = [...doc.querySelectorAll('#ssloglist .ss-log-item')]
  assert.ok(allItems.some((el) => el.textContent.includes('別シート')))
  assert.ok(allItems.some((el) => el.textContent.includes('佐藤')))
}

function testVersion() {
  const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
  assert.ok(html.includes('/size-sheets.js?v=20270101_ss_barcode'))
  assert.ok(html.includes('/size-sheets.css?v=20270101_ss_barcode'))
}

;(async () => {
  testVersion()
  await testListAndStatusAndDialog()
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
