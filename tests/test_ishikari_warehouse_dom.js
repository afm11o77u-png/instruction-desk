'use strict'
/**
 * 倉庫の切り替え（jsdom・ダミー応答のみ。実データは読まない）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const {JSDOM, VirtualConsole} = require('jsdom')

const ROOT = path.join(__dirname, '..')
const HTML = fs.readFileSync(path.join(ROOT, 'stock-desk/static/ishikari-2f.html'), 'utf8')
const JS = fs.readFileSync(path.join(ROOT, 'stock-desk/static/ishikari-2f.js'), 'utf8')
const {warehouseCustomerRows} = require(path.join(ROOT, 'stock-desk/static/ishikari-2f.js'))

{
  const sorted = warehouseCustomerRows([
    {text: '甲', customers: [{name: 'ダミー佐藤'}]},
    {text: '乙', customers: [{name: 'ダミー②'}]},
    {text: '丙', customers: [{name: 'ダミーあ'}]},
    {text: '丁', customers: [{name: 'ダミー3'}]},
  ])
  assert.deepStrictEqual(sorted.rows, [
    {name: 'ダミー②', place: '乙'},
    {name: 'ダミー3', place: '丁'},
    {name: 'ダミーあ', place: '丙'},
    {name: 'ダミー佐藤', place: '甲'},
  ])
}
{
  const merged = warehouseCustomerRows([
    {text: '南\n区画', customers: [{name: 'ダミー山田'}, {name: 'ダミー佐藤'}]},
    {text: '北区画', customers: [{name: 'ダミー山田'}]},
    {text: '東\r\n区画', customers: [{name: 'ダミーＡ社'}]},
    {text: '西区画', customers: [{name: 'ダミーa社'}]},
  ])
  assert.strictEqual(merged.empty, false)
  assert.deepStrictEqual(merged.rows, [
    {name: 'ダミーＡ社', place: '東 区画、西区画'},
    {name: 'ダミー佐藤', place: '南 区画'},
    {name: 'ダミー山田', place: '南 区画、北区画'},
  ])
}
{
  const none = warehouseCustomerRows([
    {text: '空き区画'},
    {text: '空配列', customers: []},
    {text: '空白だけ', customers: [{name: '  '}, {name: ''}]},
  ])
  assert.deepStrictEqual(none, {empty: true, rows: [], emptyText: '登録された顧客はありません'})
  assert.deepStrictEqual(warehouseCustomerRows([]), none)
}

function block(id, text) {
  return {id, r: 1, c: 1, rs: 1, cs: 1, text, size: 13.3, bg: '#DCECDF', fg: '#173A30', border: 'trbl', vertical: false}
}
function item(id, name) {
  return {id, name, shelf: '1', branch: '', all_branch: '', rack: '', note: ''}
}
function grid(blocks, items, route) {
  return {columns: [36, 36, 36, 36], rows: [27, 27, 27, 27], blocks, items, route: route || []}
}

const ishikari = {
  version: 2,
  updated_at: '2026-12-16T01:02:03',
  updated_by: '検証者',
  can_edit: true,
  data: grid([block('b1', '石狩ダミー')], [item('s1', '石狩ダミー')], ['b1']),
}
const warehouse2 = {
  version: 0,
  updated_at: '',
  updated_by: '',
  can_edit: true,
  warehouse: 'warehouse2',
  name: '倉庫2',
  data: grid([block('w2b1', '')], [], []),
}

function answer(url, opts) {
  const method = (opts && opts.method) || 'GET'
  const target = String(url)
  if (method === 'POST') {
    const body = JSON.parse(opts.body)
    if (target.includes('warehouse=warehouse2')) {
      if (body.action === 'rename') {
        const name = String(body.name || '').trim()
        if (!name || name.length > 40) return {status: 400, json: {error: '倉庫の名前は1〜40文字で入力してください。'}}
        warehouse2.name = name
        return {status: 200, json: Object.assign({}, warehouse2, {name})}
      }
      warehouse2.version = body.version + 1
      warehouse2.data = body.data
      return {status: 200, json: Object.assign({}, warehouse2)}
    }
    ishikari.version = body.version + 1
    ishikari.data = body.data
    return {status: 200, json: Object.assign({}, ishikari)}
  }
  if (target.includes('warehouse=warehouse2')) return {status: 200, json: warehouse2}
  return {status: 200, json: ishikari}
}

async function settle() {
  for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r))
}

function blockSizeInput(doc) {
  const label = [...doc.querySelectorAll('#block-fields label')].find((node) => node.firstChild && node.firstChild.textContent === '文字の大きさ(px)')
  return label.querySelector('input')
}

function mount(search) {
  const calls = []
  const confirms = []
  const alerts = []
  let confirmYes = true
  const virtualConsole = new VirtualConsole()
  virtualConsole.sendTo(console, {omitJSDOMErrors: true})
  virtualConsole.on('jsdomError', (err) => {
    if (err && String(err.message || '').includes('Not implemented: window.focus')) return
    console.error(err.stack, err.detail)
  })
  const dom = new JSDOM(HTML, {
    url: 'http://local/inventory/ishikari-2f.html' + (search || ''),
    runScripts: 'outside-only',
    virtualConsole,
  })
  const {window} = dom
  if (!window.CSS) window.CSS = {}
  if (!window.CSS.escape) window.CSS.escape = (value) => String(value).replace(/[^a-zA-Z0-9_-]/g, '\\$&')
  window.confirm = (message) => { confirms.push(message); return confirmYes }
  window.alert = (message) => { alerts.push(String(message)) }
  window.HTMLElement.prototype.scrollIntoView = function() {}
  window.fetch = (url, opts) => {
    calls.push({url: String(url), opts: opts || {}})
    const payload = answer(url, opts)
    return Promise.resolve({
      ok: payload.status < 300,
      status: payload.status,
      json: async () => payload.json,
    })
  }
  window.eval(JS)
  return {window, calls, confirms, alerts, setConfirm: (value) => { confirmYes = value }}
}

function printedDoc(doc) {
  const frame = doc.querySelector('#customer-list-frame')
  assert.ok(frame)
  frame.contentWindow.print = () => {}
  return frame.contentDocument
}

function assertPrintTableFitsPage(doc) {
  const css = doc.querySelector('style').textContent.replace(/\s+/g, '')
  assert.ok(css.includes('@page{size:A4portrait;margin:10mm}'))
  assert.ok(css.includes('box-sizing:border-box'))
  assert.ok(css.includes('table{width:100%;border-collapse:collapse;table-layout:fixed}'))
  assert.ok(css.includes('col.name{width:60%}'))
  assert.ok(css.includes('col.place{width:40%}'))
  assert.ok(css.includes('overflow-wrap:anywhere'))
  assert.ok(css.includes('word-break:break-all'))
  assert.ok(!css.includes('min-width'))
  assert.ok(!css.includes('text-overflow'))
  assert.strictEqual(doc.querySelectorAll('col.name').length, doc.querySelectorAll('table').length)
  assert.strictEqual(doc.querySelectorAll('col.place').length, doc.querySelectorAll('table').length)
}

;(async () => {
  {
    // 表示中の倉庫だけが印刷用一覧に入る。ダミー顧客のみ。もう一方の倉庫は含めない。
    const ishiBlock = ishikari.data.blocks[0]
    const w2Block = warehouse2.data.blocks[0]
    const prevIshiCustomers = ishiBlock.customers
    const prevW2Customers = w2Block.customers
    const prevW2Text = w2Block.text
    ishiBlock.customers = [{id: 'c-ishi', name: 'ダミー石狩顧客'}]
    w2Block.customers = [{id: 'c-w2', name: 'ダミー倉庫2顧客'}]
    w2Block.text = '倉庫2区画'
    try {
      const page = mount('')
      await settle()
      const doc = page.window.document
      assert.strictEqual(doc.querySelector('#warehouse').value, 'ishikari-2f')
      const before = page.calls.length
      doc.querySelector('#customer-list-print').click()
      const shown = printedDoc(doc)
      assert.strictEqual(page.calls.length, before)
      assert.strictEqual(shown.querySelectorAll('.sheet').length, 1)
      assert.strictEqual(shown.querySelector('.title').textContent, '石狩倉庫2F 顧客一覧')
      assertPrintTableFitsPage(shown)
      assert.strictEqual(shown.querySelector('tbody tr td').textContent, 'ダミー石狩顧客')
      assert.strictEqual(shown.querySelector('tbody tr td:nth-child(2)').textContent, '石狩ダミー')
      assert.ok(!shown.body.textContent.includes('ダミー倉庫2顧客'))
      assert.ok(!shown.body.textContent.includes('倉庫2 顧客一覧'))
      const select = doc.querySelector('#warehouse')
      select.value = 'warehouse2'
      select.dispatchEvent(new page.window.Event('change', {bubbles: true}))
      await settle()
      const beforeOther = page.calls.length
      doc.querySelector('#customer-list-print').click()
      const other = printedDoc(doc)
      assert.strictEqual(page.calls.length, beforeOther)
      assert.strictEqual(other.querySelectorAll('.sheet').length, 1)
      assert.strictEqual(other.querySelector('.title').textContent, '倉庫2 顧客一覧')
      assert.strictEqual(other.querySelector('tbody tr td').textContent, 'ダミー倉庫2顧客')
      assert.strictEqual(other.querySelector('tbody tr td:nth-child(2)').textContent, '倉庫2区画')
      assert.ok(!other.body.textContent.includes('ダミー石狩顧客'))
      assert.ok(!other.body.textContent.includes('石狩倉庫2F'))
      await new Promise((r) => setTimeout(r, 80))
      assert.deepStrictEqual(page.alerts, [])
    } finally {
      if (prevIshiCustomers === undefined) delete ishiBlock.customers
      else ishiBlock.customers = prevIshiCustomers
      if (prevW2Customers === undefined) delete w2Block.customers
      else w2Block.customers = prevW2Customers
      w2Block.text = prevW2Text
    }
  }
  {
    const page = mount('')
    await settle()
    const doc = page.window.document
    assert.strictEqual(doc.querySelector('#page-title').textContent, '石狩倉庫2F 棚番号')
    assert.strictEqual(doc.title, '石狩倉庫2F 棚番号')
    assert.strictEqual(doc.querySelector('#warehouse').value, 'ishikari-2f')
    assert.strictEqual(page.calls.length, 1)
    assert.strictEqual(page.calls[0].url, 'api/ishikari-2f')
    assert.strictEqual(doc.querySelector('#route-box').hidden, false)
    assert.strictEqual(doc.querySelector('#xlsx-link').getAttribute('download'), '石狩倉庫2F_棚番号.xlsx')
    const printBtn = doc.querySelector('#customer-list-print')
    assert.strictEqual(printBtn.textContent, '顧客一覧を印刷')
    assert.strictEqual(printBtn.hidden, false)
    assert.strictEqual(doc.querySelector('nav.actions').lastElementChild, printBtn)
    assert.ok(doc.querySelector('#load-note').textContent.includes('版2'))
    doc.querySelector('#edit-toggle').click()
    await settle()
    assert.strictEqual(doc.querySelector('#rename-box').hidden, true)
    const shelf = doc.querySelector('#items input[data-field="shelf"]')
    shelf.value = '9'
    shelf.dispatchEvent(new page.window.Event('change', {bubbles: true}))
    assert.ok(doc.querySelector('#edit-status').textContent.includes('未保存'))
    doc.querySelector('#edit-save').click()
    await settle()
    const post = page.calls.filter((call) => (call.opts.method || 'GET') === 'POST')
    assert.strictEqual(post.length, 1)
    assert.strictEqual(post[0].url, 'api/ishikari-2f')
    assert.strictEqual(post[0].opts.headers['X-Stock-Request'], '1')
    assert.strictEqual(JSON.parse(post[0].opts.body).version, 2)
    assert.ok(!String(post[0].url).includes('warehouse='))
    const select = doc.querySelector('#warehouse')
    page.setConfirm(false)
    const shelfAgain = doc.querySelector('#items input[data-field="shelf"]')
    shelfAgain.value = '8'
    shelfAgain.dispatchEvent(new page.window.Event('change', {bubbles: true}))
    select.value = 'warehouse2'
    select.dispatchEvent(new page.window.Event('change', {bubbles: true}))
    await settle()
    assert.deepStrictEqual(page.confirms, ['保存していない変更があります。倉庫を切り替えますか？'])
    assert.strictEqual(select.value, 'ishikari-2f')
    assert.strictEqual(page.calls.filter((call) => call.url.includes('warehouse=warehouse2')).length, 0)
    page.setConfirm(true)
    select.value = 'warehouse2'
    select.dispatchEvent(new page.window.Event('change', {bubbles: true}))
    await settle()
    assert.strictEqual(page.confirms.length, 2)
    assert.strictEqual(doc.querySelector('#page-title').textContent, '倉庫2 棚番号')
    assert.strictEqual(doc.title, '倉庫2 棚番号')
    assert.strictEqual(doc.querySelector('#route-box').hidden, true)
    assert.ok(page.window.location.search.includes('warehouse=warehouse2'))
    assert.ok(page.calls.some((call) => call.url === 'api/ishikari-2f?warehouse=warehouse2'))
  }
  {
    const page = mount('?warehouse=warehouse2')
    await settle()
    const doc = page.window.document
    assert.strictEqual(page.calls[0].url, 'api/ishikari-2f?warehouse=warehouse2')
    assert.strictEqual(doc.querySelector('#page-title').textContent, '倉庫2 棚番号')
    assert.strictEqual(doc.querySelector('#route-box').hidden, true)
    assert.strictEqual(doc.querySelector('.cell span').textContent, '')
    doc.querySelector('#edit-toggle').click()
    await settle()
    assert.strictEqual(doc.querySelector('#rename-box').hidden, false)
    const cell = doc.querySelector('.cell')
    cell.dispatchEvent(new page.window.MouseEvent('pointerdown', {bubbles: true, button: 0, clientX: 2, clientY: 2}))
    const text = doc.querySelector('#block-fields textarea')
    assert.ok(text)
    assert.strictEqual(text.value, '')
    text.value = 'ダミー区画'
    text.dispatchEvent(new page.window.Event('change', {bubbles: true}))
    assert.strictEqual(doc.querySelector('.cell span').textContent, 'ダミー区画')
    const before = page.calls.length
    doc.querySelector('#warehouse-name').value = '   '
    doc.querySelector('#warehouse-rename').click()
    await settle()
    assert.strictEqual(page.calls.length, before)
    assert.ok(page.alerts.some((message) => message.includes('名前')))
    doc.querySelector('#warehouse-name').value = '北倉庫'
    doc.querySelector('#warehouse-rename').click()
    await settle()
    const rename = page.calls.filter((call) => (call.opts.method || '') === 'POST').pop()
    assert.strictEqual(rename.url, 'api/ishikari-2f?warehouse=warehouse2')
    assert.deepStrictEqual(JSON.parse(rename.opts.body), {action: 'rename', name: '北倉庫'})
    assert.strictEqual(doc.querySelector('#page-title').textContent, '北倉庫 棚番号')
    assert.strictEqual(doc.title, '北倉庫 棚番号')
    assert.strictEqual(doc.querySelector('#warehouse option[value="warehouse2"]').textContent, '北倉庫')
    assert.strictEqual(doc.querySelector('#xlsx-link').getAttribute('download'), '北倉庫_棚番号.xlsx')
    assert.ok(doc.querySelector('#xlsx-link').getAttribute('href').includes('warehouse=warehouse2'))
    doc.querySelector('#edit-save').click()
    await settle()
    const save = page.calls.filter((call) => (call.opts.method || '') === 'POST').pop()
    assert.strictEqual(save.url, 'api/ishikari-2f?warehouse=warehouse2')
    assert.strictEqual(JSON.parse(save.opts.body).data.blocks[0].text, 'ダミー区画')
  }
  {
    const page = mount('?warehouse=no-such')
    await settle()
    const doc = page.window.document
    assert.strictEqual(doc.querySelector('#warehouse').value, 'ishikari-2f')
    assert.strictEqual(doc.querySelector('#page-title').textContent, '石狩倉庫2F 棚番号')
    assert.strictEqual(page.calls[0].url, 'api/ishikari-2f')
    assert.strictEqual(page.window.location.search, '')
    assert.strictEqual(doc.querySelector('#route-box').hidden, false)
  }
  {
    const page = mount('')
    await settle()
    const doc = page.window.document
    doc.querySelector('#edit-toggle').click()
    await settle()
    doc.querySelector('#block-add').click()
    const fresh = doc.querySelector('.cell.selected')
    assert.strictEqual(fresh.querySelector('span').textContent, '新しいブロック')
    assert.strictEqual(Number(blockSizeInput(doc).value), 18)
    const host = doc.querySelector('.cell[data-id="b1"]')
    host.dispatchEvent(new page.window.MouseEvent('pointerdown', {bubbles: true, button: 0, clientX: 2, clientY: 2}))
    const area = doc.querySelector('#block-fields textarea[aria-label="顧客"]')
    area.value = 'ダミー顧客'
    area.dispatchEvent(new page.window.Event('change', {bubbles: true}))
    assert.strictEqual(Number(blockSizeInput(doc).value), 13.3)
    assert.strictEqual(Number(doc.querySelector('#block-fields input[aria-label="文字の大きさ(px)"]').value), 18)
    doc.querySelector('#item-add').click()
    const addFromList = [...doc.querySelectorAll('#items button')].find((b) => b.textContent === '図に追加')
    assert.ok(addFromList)
    addFromList.click()
    assert.strictEqual(doc.querySelector('.cell.selected span').textContent, '新しい名称')
    assert.strictEqual(Number(blockSizeInput(doc).value), 18)
  }
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
