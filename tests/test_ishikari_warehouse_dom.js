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

const warehouseList = [
  {key: 'ishikari-2f', name: '石狩倉庫2F'},
  {key: 'warehouse2', name: '倉庫2'},
]
const extras = {}
let extraSeq = 0

function copiedBlocks(blocks) {
  return (blocks || []).map((block) => {
    const copy = Object.assign({}, block, {id: 'copy-' + block.id})
    delete copy.customers
    return copy
  })
}

function answer(url, opts) {
  const method = (opts && opts.method) || 'GET'
  const target = String(url)
  const custom = target.match(/warehouse=(wh-[a-z0-9]+)/)
  const customKey = custom && custom[1]
  if (target.includes('api/ishikari-2f/warehouses')) {
    if (method === 'POST') {
      const body = JSON.parse(opts.body)
      const name = String(body.name || '').trim()
      if (!name || name.length > 40) return {status: 400, json: {error: '倉庫の名前は1〜40文字で入力してください。'}}
      extraSeq += 1
      const key = 'wh-test' + String(extraSeq).padStart(4, '0')
      let blocks = []
      if (body.copy_from === 'ishikari-2f') blocks = copiedBlocks(ishikari.data.blocks)
      else if (body.copy_from === 'warehouse2') blocks = copiedBlocks(warehouse2.data.blocks)
      else if (body.copy_from && extras[body.copy_from]) blocks = copiedBlocks(extras[body.copy_from].data.blocks)
      const created = {
        version: 0, updated_at: '', updated_by: '', can_edit: true, warehouse: key, name,
        data: grid(blocks, [], []),
      }
      extras[key] = created
      warehouseList.push({key, name})
      return {status: 200, json: created}
    }
    const wh2 = warehouseList.find((row) => row.key === 'warehouse2')
    if (wh2) wh2.name = warehouse2.name
    return {status: 200, json: warehouseList.filter((row) => !row.deleted)}
  }
  if (method === 'POST') {
    const body = JSON.parse(opts.body)
    if (body.action === 'delete') {
      if (!customKey || customKey === 'warehouse2') return {status: 400, json: {error: 'この倉庫は削除できません。'}}
      const row = warehouseList.find((item) => item.key === customKey)
      if (row) row.deleted = true
      return {status: 200, json: {deleted: true, warehouse: customKey}}
    }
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
    if (customKey && extras[customKey]) {
      if (body.action === 'rename') {
        const name = String(body.name || '').trim()
        if (!name || name.length > 40) return {status: 400, json: {error: '倉庫の名前は1〜40文字で入力してください。'}}
        extras[customKey].name = name
        const row = warehouseList.find((item) => item.key === customKey)
        if (row) row.name = name
        return {status: 200, json: Object.assign({}, extras[customKey], {name})}
      }
      extras[customKey].version = body.version + 1
      extras[customKey].data = body.data
      return {status: 200, json: Object.assign({}, extras[customKey])}
    }
    ishikari.version = body.version + 1
    ishikari.data = body.data
    return {status: 200, json: Object.assign({}, ishikari)}
  }
  if (customKey && extras[customKey] && !warehouseList.some((row) => row.key === customKey && row.deleted)) {
    return {status: 200, json: extras[customKey]}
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
  const preview = doc.querySelector('#customer-list-preview')
  if (preview && !preview.hidden) doc.querySelector('#list-preview-print').click()
  const frame = doc.querySelector('#customer-list-frame')
  assert.ok(frame)
  assert.strictEqual(frame.style.width, '196mm')
  assert.strictEqual(frame.style.height, '283mm')
  frame.contentWindow.print = () => {}
  return frame.contentDocument
}

function assertPrintTableFitsPage(doc) {
  const css = doc.querySelector('style').textContent.replace(/\s+/g, '')
  assert.ok(css.includes('@page{size:A4portrait;margin:7mm}'))
  assert.ok(css.includes('box-sizing:border-box'))
  assert.ok(css.includes('body{width:196mm;max-width:100%'))
  assert.ok(css.includes('.sheet{height:283mm;overflow:hidden;display:flex;flex-direction:column}'))
  assert.ok(css.includes('table{width:100%;border-collapse:collapse;table-layout:fixed}'))
  assert.ok(css.includes('col.name{width:64%}'))
  assert.ok(css.includes('col.place{width:36%}'))
  assert.ok(css.includes('border:0.6ptsolid#3e5649'))
  assert.ok(css.includes('overflow-wrap:anywhere'))
  assert.ok(css.includes('word-break:break-all'))
  assert.ok(css.includes('.title{font-size:13pt'))
  assert.ok(css.includes('.date{font-size:9.5pt'))
  assert.ok(!css.includes('min-width'))
  assert.ok(!css.includes('text-overflow'))
  assert.ok(!css.includes('th.banner'))
  assert.strictEqual(doc.querySelectorAll('.sheet').length, 1)
  assert.strictEqual(doc.querySelectorAll('col.name').length, doc.querySelectorAll('table').length)
  assert.strictEqual(doc.querySelectorAll('col.place').length, doc.querySelectorAll('table').length)
}

function dummyCustomers(count) {
  return Array.from({length: count}, (_, i) => ({id: 'c-d' + i, name: 'ダミー顧客' + String(i + 1).padStart(2, '0')}))
}

function previewNames(root) {
  return [...root.querySelectorAll('tbody tr')].map((tr) => tr.querySelector('td .edit, td').textContent.replace(/×/g, '').trim())
}

function expectedCellPt(mm) {
  const t = (mm - 3.5) / (14 - 3.5)
  return Math.round(Math.min(11, Math.max(6, 6 + 5 * t)) * 10) / 10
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
    assert.strictEqual(page.calls.length, 2)
    assert.strictEqual(page.calls[0].url, 'api/ishikari-2f')
    assert.strictEqual(page.calls[1].url, 'api/ishikari-2f/warehouses')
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
    assert.strictEqual(doc.querySelector('#warehouse-delete').hidden, true)
    assert.strictEqual(doc.querySelector('#warehouse-add').hidden, false)
    assert.strictEqual(doc.querySelector('#print-customers'), null)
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
    assert.strictEqual(doc.querySelector('#warehouse-delete').hidden, true)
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
    const form = doc.querySelector('#warehouse-create')
    doc.querySelector('#warehouse-add').click()
    assert.strictEqual(form.hidden, false)
    assert.ok([...doc.querySelector('#warehouse-copy-from').options].some((option) => option.textContent === '空（コピーしない）'))
    assert.ok([...doc.querySelector('#warehouse-copy-from').options].some((option) => option.value === 'ishikari-2f'))
    doc.querySelector('#warehouse-new-name').value = 'ダミー倉庫'
    doc.querySelector('#warehouse-copy-from').value = 'ishikari-2f'
    form.dispatchEvent(new page.window.Event('submit', {bubbles: true, cancelable: true}))
    await settle()
    const created = page.calls.filter((call) => (call.opts.method || '') === 'POST').pop()
    assert.strictEqual(created.url, 'api/ishikari-2f/warehouses')
    assert.deepStrictEqual(JSON.parse(created.opts.body), {name: 'ダミー倉庫', copy_from: 'ishikari-2f'})
    assert.strictEqual(doc.querySelector('#warehouse').value, 'wh-test0001')
    assert.ok(doc.body.classList.contains('editing'))
    assert.strictEqual(doc.querySelector('#page-title').textContent, 'ダミー倉庫 棚番号')
    assert.strictEqual(doc.querySelector('#route-box').hidden, true)
    assert.strictEqual(doc.querySelector('#rename-box').hidden, false)
    assert.strictEqual(doc.querySelector('#warehouse-delete').hidden, false)
    assert.strictEqual(doc.querySelector('#count').textContent, '0件')
    assert.strictEqual(doc.querySelectorAll('span.cust').length, 0)
    assert.strictEqual(doc.querySelector('.cell span').textContent, '石狩ダミー')
    assert.ok(doc.querySelector('#xlsx-link').getAttribute('href').includes('warehouse=wh-test0001'))
    assert.strictEqual(doc.querySelector('#xlsx-link').getAttribute('download'), 'ダミー倉庫_棚番号.xlsx')
    page.setConfirm(false)
    const beforeDelete = page.calls.length
    doc.querySelector('#warehouse-delete').click()
    await settle()
    assert.ok(page.confirms.some((message) => message.includes('ダミー倉庫') && message.includes('削除')))
    assert.strictEqual(page.calls.length, beforeDelete)
    assert.strictEqual(doc.querySelector('#warehouse').value, 'wh-test0001')
    page.setConfirm(true)
    doc.querySelector('#warehouse-delete').click()
    await settle()
    const removed = page.calls.filter((call) => (call.opts.method || '') === 'POST').pop()
    assert.strictEqual(removed.url, 'api/ishikari-2f?warehouse=wh-test0001')
    assert.deepStrictEqual(JSON.parse(removed.opts.body), {action: 'delete'})
    assert.strictEqual(doc.querySelector('#warehouse option[value="wh-test0001"]'), null)
    assert.ok(doc.querySelector('#warehouse option[value="ishikari-2f"]'))
    assert.ok(doc.querySelector('#warehouse option[value="warehouse2"]'))
    assert.strictEqual(doc.body.classList.contains('editing'), false)
    assert.strictEqual(doc.querySelector('#page-title').textContent, '石狩倉庫2F 棚番号')
    doc.querySelector('#warehouse-add').click()
    doc.querySelector('#warehouse-new-name').value = '空のダミー'
    doc.querySelector('#warehouse-copy-from').value = ''
    doc.querySelector('#warehouse-create').dispatchEvent(new page.window.Event('submit', {bubbles: true, cancelable: true}))
    await settle()
    const empty = page.calls.filter((call) => (call.opts.method || '') === 'POST').pop()
    assert.deepStrictEqual(JSON.parse(empty.opts.body), {name: '空のダミー', copy_from: ''})
    assert.strictEqual(doc.querySelector('#warehouse').value, 'wh-test0002')
    assert.strictEqual(doc.querySelectorAll('.cell').length, 0)
    assert.ok(doc.body.classList.contains('editing'))
    const beforePrint = page.calls.length
    doc.querySelector('#customer-list-print').click()
    const added = printedDoc(doc)
    assert.strictEqual(page.calls.length, beforePrint)
    assert.strictEqual(added.querySelectorAll('.sheet').length, 1)
    assert.strictEqual(added.querySelector('.title').textContent, '空のダミー 顧客一覧')
    assert.ok(added.body.textContent.includes('登録された顧客はありません'))
    assert.ok(!added.body.textContent.includes('石狩倉庫2F'))
    assert.ok(!added.body.textContent.includes('倉庫2'))
    assert.ok(!added.body.textContent.includes('ダミー倉庫'))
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
  {
    // 追加倉庫のダミー配置。90°回転は rs と cs を入れ替え、はみ出しと重なりでは変えない。
    const key = 'wh-abcd1234'
    const customer = {id: 'c-dummy', name: 'ダミー顧客', dir: 'r', size: 12, rot: 15, x: 0.25, y: 0.75}
    const ok = Object.assign(block('ok', '横長ダミー'), {
      r: 1, c: 1, rs: 1, cs: 2, bg: '#112233', fg: '#ABCDEF', border: 'tb', vertical: true, dir: 'l',
      customers: [customer],
    })
    const clash = Object.assign(block('clash', '重なりダミー'), {r: 1, c: 3, rs: 1, cs: 2})
    const blocker = Object.assign(block('blocker', '邪魔ダミー'), {r: 2, c: 3, rs: 1, cs: 1})
    const edge = Object.assign(block('edge', 'はみ出しダミー'), {r: 4, c: 1, rs: 1, cs: 3})
    extras[key] = {
      version: 1, updated_at: '', updated_by: '', can_edit: true, warehouse: key, name: 'ダミー追加倉庫',
      data: grid([ok, clash, blocker, edge], [], []),
    }
    warehouseList.push({key, name: 'ダミー追加倉庫'})
    try {
      const page = mount('?warehouse=' + key)
      await settle()
      const doc = page.window.document
      assert.strictEqual(doc.querySelector('#page-title').textContent, 'ダミー追加倉庫 棚番号')
      doc.querySelector('#edit-toggle').click()
      await settle()
      const select = (id) => {
        const cell = doc.querySelector('.cell[data-id="' + id + '"]')
        const point = {bubbles: true, button: 0, clientX: 2, clientY: 2}
        cell.dispatchEvent(new page.window.MouseEvent('pointerdown', point))
        cell.dispatchEvent(new page.window.MouseEvent('pointerup', point))
        return cell
      }
      const spin = (label) => {
        const node = [...doc.querySelectorAll('#block-fields label')].find((el) => el.firstChild && el.firstChild.textContent === label)
        assert.ok(node, label)
        return node.querySelector('input')
      }
      const posts = () => page.calls.filter((call) => (call.opts.method || 'GET') === 'POST')
      const rotate = () => {
        const row = doc.querySelector('#block-fields .fieldrow')
        const button = [...doc.querySelectorAll('#block-fields button')].find((node) => node.textContent === '90°回転')
        assert.ok(button)
        assert.strictEqual(row.nextElementSibling, button)
        button.click()
      }
      select('ok')
      assert.strictEqual(posts().length, 0)
      rotate()
      assert.strictEqual(Number(spin('行').value), 1)
      assert.strictEqual(Number(spin('列').value), 1)
      assert.strictEqual(Number(spin('高さ（マス）').value), 2)
      assert.strictEqual(Number(spin('幅（マス）').value), 1)
      const placed = doc.querySelector('.cell[data-id="ok"]')
      const placedCss = placed.style.cssText.replace(/\s+/g, '')
      assert.ok(placedCss.includes('grid-area:1/1/span2/span1'), placedCss)
      assert.ok(placed.classList.contains('dir-l'))
      assert.strictEqual(placed.querySelector('span').textContent, '横長ダミー')
      assert.strictEqual(placed.querySelector('span.cust').textContent, 'ダミー顧客')
      assert.strictEqual(doc.querySelector('#block-fields textarea').value, '横長ダミー')
      assert.strictEqual(doc.querySelector('#block-fields select[aria-label="文字の向き"]').value, 'l')
      assert.strictEqual(doc.querySelector('#block-fields textarea[aria-label="顧客"]').value, 'ダミー顧客')
      assert.ok(doc.querySelector('#edit-status').textContent.includes('未保存'))
      assert.strictEqual(doc.querySelector('#edit-save').disabled, false)
      assert.strictEqual(posts().length, 0)
      assert.deepStrictEqual(page.alerts, [])
      select('clash')
      rotate()
      assert.strictEqual(Number(spin('行').value), 1)
      assert.strictEqual(Number(spin('列').value), 3)
      assert.strictEqual(Number(spin('高さ（マス）').value), 1)
      assert.strictEqual(Number(spin('幅（マス）').value), 2)
      assert.ok(doc.querySelector('.cell[data-id="clash"]').style.cssText.replace(/\s+/g, '').includes('grid-area:1/3/span1/span2'))
      assert.strictEqual(doc.querySelector('#edit-status').textContent, '回転するとほかのブロックと重なります。')
      select('edge')
      rotate()
      assert.strictEqual(Number(spin('行').value), 4)
      assert.strictEqual(Number(spin('列').value), 1)
      assert.strictEqual(Number(spin('高さ（マス）').value), 1)
      assert.strictEqual(Number(spin('幅（マス）').value), 3)
      assert.ok(doc.querySelector('.cell[data-id="edge"]').style.cssText.replace(/\s+/g, '').includes('grid-area:4/1/span1/span3'))
      assert.strictEqual(doc.querySelector('#edit-status').textContent, '回転すると範囲外にはみ出します。')
      assert.deepStrictEqual(page.alerts, [])
      assert.deepStrictEqual(page.confirms, [])
      assert.strictEqual(posts().length, 0)
      doc.querySelector('#edit-save').click()
      await settle()
      const save = posts().pop()
      assert.strictEqual(save.url, 'api/ishikari-2f?warehouse=' + key)
      const saved = JSON.parse(save.opts.body).data.blocks
      const savedOk = saved.find((item) => item.id === 'ok')
      assert.deepStrictEqual(
        [savedOk.r, savedOk.c, savedOk.rs, savedOk.cs, savedOk.text, savedOk.bg, savedOk.fg, savedOk.border, savedOk.dir, savedOk.vertical, savedOk.customers],
        [1, 1, 2, 1, '横長ダミー', '#112233', '#ABCDEF', 'tb', 'l', true, [customer]],
      )
      assert.deepStrictEqual(saved.map((item) => [item.id, item.r, item.c, item.rs, item.cs]), [
        ['ok', 1, 1, 2, 1],
        ['clash', 1, 3, 1, 2],
        ['blocker', 2, 3, 1, 1],
        ['edge', 4, 1, 1, 3],
      ])
    } finally {
      const at = warehouseList.findIndex((row) => row.key === key)
      if (at >= 0) warehouseList.splice(at, 1)
      delete extras[key]
    }
  }
  {
    // 印刷前の編集はプレビューだけ。行・列の削除とセル編集が印刷用HTMLに入り、レイアウトデータは変わらない。
    const host = ishikari.data.blocks[0]
    const prevCustomers = host.customers
    host.customers = [
      {id: 'c-keep', name: 'ダミー残す'},
      {id: 'c-drop', name: 'ダミー消す'},
    ]
    try {
      const page = mount('')
      await settle()
      const doc = page.window.document
      const posts = () => page.calls.filter((call) => (call.opts.method || 'GET') === 'POST')
      const beforePosts = posts().length
      const keep = doc.querySelector('#map span.cust[data-cid="c-keep"]')
      const drop = doc.querySelector('#map span.cust[data-cid="c-drop"]')
      assert.strictEqual(keep.textContent, 'ダミー残す')
      assert.strictEqual(drop.textContent, 'ダミー消す')
      doc.querySelector('#customer-list-print').click()
      const preview = doc.querySelector('#customer-list-preview')
      assert.strictEqual(preview.hidden, false)
      assert.strictEqual(doc.querySelector('#customer-list-frame'), null)
      const sheet = doc.querySelector('#list-preview-page')
      assert.strictEqual(sheet.querySelector('.title').textContent, '石狩倉庫2F 顧客一覧')
      assert.strictEqual(sheet.querySelector('.title').getAttribute('contenteditable'), 'true')
      assert.strictEqual(sheet.querySelector('.date').getAttribute('contenteditable'), 'true')
      assert.strictEqual(sheet.querySelectorAll('table').length, 2)
      assert.strictEqual(sheet.querySelectorAll('tbody tr').length, 2)
      assert.strictEqual(sheet.querySelectorAll('.list-col-x').length, 4)
      const slider = doc.querySelector('#list-row-height')
      assert.strictEqual(slider.min, '3.5')
      assert.strictEqual(slider.max, '14')
      assert.strictEqual(slider.value, '14')
      assert.strictEqual(sheet.dataset.cellPt, '11')
      const setMm = (mm) => {
        slider.value = String(mm)
        slider.dispatchEvent(new page.window.Event('input', {bubbles: true}))
      }
      setMm(8.2)
      const mid = Number(sheet.dataset.cellPt)
      setMm(6.2)
      const low = Number(sheet.dataset.cellPt)
      assert.ok(low < mid && mid < 11, low + ',' + mid)
      assert.strictEqual(mid, expectedCellPt(8.2))
      assert.strictEqual(low, expectedCellPt(6.2))
      setMm(16)
      assert.strictEqual(sheet.dataset.cellPt, '11')
      setMm(3.5)
      assert.ok(Number(sheet.dataset.cellPt) >= 6)
      assert.strictEqual(sheet.querySelector('.title').style.fontSize, '')
      assert.strictEqual(sheet.querySelector('.date').style.fontSize, '')
      doc.querySelector('#list-preview-reset').click()
      assert.strictEqual(sheet.querySelectorAll('tbody tr').length, 2)
      assert.strictEqual(slider.value, '14')
      assert.strictEqual(sheet.dataset.cellPt, '11')
      doc.querySelector('#list-row-dec').click()
      assert.strictEqual(slider.value, '13.5')
      assert.ok(Number(sheet.dataset.cellPt) < 11)
      doc.querySelector('#list-row-inc').click()
      assert.strictEqual(slider.value, '14')
      assert.strictEqual(sheet.dataset.cellPt, '11')
      const gone = [...sheet.querySelectorAll('tbody tr')].find((tr) => tr.textContent.includes('ダミー消す'))
      gone.querySelector('.list-row-x').click()
      assert.strictEqual(sheet.querySelectorAll('tbody tr').length, 1)
      assert.strictEqual(sheet.querySelectorAll('table').length, 1)
      assert.ok(!sheet.textContent.includes('ダミー消す'))
      sheet.querySelector('.title').textContent = '仮の見出し'
      sheet.querySelector('.date').textContent = '2099/01/02'
      sheet.querySelector('tr.cols th.col .edit').textContent = '名前'
      sheet.querySelector('tbody .edit').innerHTML = 'ダミー残す<br>改行'
      setMm(8.2)
      const pt = sheet.dataset.cellPt
      const shown = printedDoc(doc)
      const css = shown.querySelector('style').textContent.replace(/\s+/g, '')
      assert.strictEqual(shown.querySelector('.title').textContent, '仮の見出し')
      assert.strictEqual(shown.querySelector('.date').textContent, '2099/01/02')
      assert.strictEqual(shown.querySelector('th.col').textContent, '名前')
      assert.ok(shown.querySelector('tbody td').innerHTML.includes('ダミー残す<br>改行'))
      assert.ok(!shown.body.textContent.includes('ダミー消す'))
      assert.ok(css.includes('font-size:' + pt + 'pt'))
      assert.ok(css.includes('.title{font-size:13pt'))
      assert.ok(css.includes('.date{font-size:9.5pt'))
      assertPrintTableFitsPage(shown)
      assert.strictEqual(shown.querySelector('button'), null)
      assert.ok(!shown.documentElement.innerHTML.includes('×'))
      assert.ok(!shown.documentElement.innerHTML.includes('contenteditable'))
      assert.strictEqual(keep.textContent, 'ダミー残す')
      assert.strictEqual(drop.textContent, 'ダミー消す')
      assert.strictEqual(posts().length, beforePosts)
      const placeX = [...sheet.querySelectorAll('.list-col-x')].find((btn) => btn.closest('th').dataset.col === 'place')
      placeX.click()
      assert.strictEqual(sheet.querySelectorAll('tr.cols th.col').length, 1)
      assert.strictEqual(sheet.querySelectorAll('.list-col-x').length, 0)
      assert.ok(sheet.querySelector('col.only'))
      const oneCol = printedDoc(doc)
      const oneCss = oneCol.querySelector('style').textContent.replace(/\s+/g, '')
      assert.strictEqual(oneCol.querySelectorAll('th.col').length, 1)
      assert.strictEqual(oneCol.querySelectorAll('col.only').length, 1)
      assert.strictEqual(oneCol.querySelectorAll('col.name').length, 0)
      assert.ok(oneCss.includes('col.only{width:100%}'))
      assert.strictEqual(oneCol.querySelector('th.col').textContent, '名前')
      assert.ok(oneCol.body.textContent.includes('ダミー残す'))
      assert.ok(!oneCol.body.textContent.includes('在庫場所'))
      assert.ok(!oneCol.body.textContent.includes('石狩ダミー'))
      assert.strictEqual(oneCol.querySelector('button'), null)
      assert.ok(!oneCol.documentElement.innerHTML.includes('×'))
      doc.querySelector('#list-preview-close').click()
      assert.strictEqual(preview.hidden, true)
      doc.querySelector('#customer-list-print').click()
      assert.strictEqual(sheet.querySelector('.title').textContent, '石狩倉庫2F 顧客一覧')
      assert.strictEqual(sheet.querySelectorAll('tbody tr').length, 2)
      assert.strictEqual(sheet.querySelectorAll('table').length, 2)
      assert.strictEqual(sheet.querySelectorAll('.list-col-x').length, 4)
      assert.strictEqual(keep.textContent, 'ダミー残す')
      assert.strictEqual(drop.textContent, 'ダミー消す')
      assert.strictEqual(posts().length, beforePosts)
    } finally {
      if (prevCustomers === undefined) delete host.customers
      else host.customers = prevCustomers
    }
  }
  {
    // 2件以上は左右2段組。前半が左、後半が右で、両方に列見出しがある。
    const host = ishikari.data.blocks[0]
    const prevCustomers = host.customers
    host.customers = [
      {id: 'c-a', name: 'ダミーあさ'},
      {id: 'c-b', name: 'ダミーなつ'},
      {id: 'c-c', name: 'ダミーそら'},
      {id: 'c-d', name: 'ダミーうみ'},
    ]
    try {
      const ordered = warehouseCustomerRows([{text: '石狩ダミー', customers: host.customers}]).rows.map((row) => row.name)
      const split = Math.ceil(ordered.length / 2)
      const page = mount('')
      await settle()
      const doc = page.window.document
      doc.querySelector('#customer-list-print').click()
      const sheet = doc.querySelector('#list-preview-page')
      const tables = [...sheet.querySelectorAll('table')]
      assert.strictEqual(tables.length, 2)
      assert.ok(sheet.querySelector('.cols'))
      assert.deepStrictEqual(previewNames(tables[0]), ordered.slice(0, split))
      assert.deepStrictEqual(previewNames(tables[1]), ordered.slice(split))
      assert.strictEqual(tables[0].querySelectorAll('th.col').length, 2)
      assert.strictEqual(tables[1].querySelectorAll('th.col').length, 2)
      assert.strictEqual(tables[0].querySelector('th.col').textContent.replace('×', ''), '顧客名')
      assert.strictEqual(tables[1].querySelector('th.col').textContent.replace('×', ''), '顧客名')
      const shown = printedDoc(doc)
      const printed = [...shown.querySelectorAll('table')]
      assert.strictEqual(printed.length, 2)
      assert.ok(shown.querySelector('.cols'))
      assert.deepStrictEqual(previewNames(printed[0]), ordered.slice(0, split))
      assert.deepStrictEqual(previewNames(printed[1]), ordered.slice(split))
      assert.strictEqual(printed[0].querySelectorAll('th.col').length, 2)
      assert.strictEqual(printed[1].querySelectorAll('th.col').length, 2)
      assertPrintTableFitsPage(shown)
      const css = shown.querySelector('style').textContent.replace(/\s+/g, '')
      assert.ok(css.includes('grid-template-columns:1fr1fr'))
      assert.ok(css.includes('gap:3.5mm'))
    } finally {
      if (prevCustomers === undefined) delete host.customers
      else host.customers = prevCustomers
    }
  }
  {
    // 件数が多いときは行高と文字を自動で小さくし、A4縦1枚の印刷CSSを出す。
    const host = ishikari.data.blocks[0]
    const prevCustomers = host.customers
    try {
      for (const count of [40, 80]) {
        host.customers = dummyCustomers(count)
        const page = mount('')
        await settle()
        const doc = page.window.document
        doc.querySelector('#customer-list-print').click()
        const sheet = doc.querySelector('#list-preview-page')
        const slider = doc.querySelector('#list-row-height')
        const rowMm = Number(slider.value)
        const cellPt = Number(sheet.dataset.cellPt)
        const perCol = Math.ceil(count / 2)
        const fitted = Math.min(14, Math.max(3.5, Math.round((274 / (perCol + 1)) * 10) / 10))
        assert.strictEqual(rowMm, fitted, count + ':' + rowMm)
        assert.ok(rowMm < 14, count + ':' + rowMm)
        assert.ok(cellPt < 11, count + ':' + cellPt)
        assert.strictEqual(cellPt, expectedCellPt(rowMm))
        assert.strictEqual(sheet.querySelectorAll('table').length, 2)
        assert.strictEqual(sheet.querySelectorAll('tbody tr').length, count)
        const shown = printedDoc(doc)
        const css = shown.querySelector('style').textContent.replace(/\s+/g, '')
        assert.ok(css.includes('@page{size:A4portrait;margin:7mm}'))
        assert.ok(css.includes('.sheet{height:283mm;overflow:hidden;display:flex;flex-direction:column}'))
        assert.ok(css.includes('height:' + rowMm + 'mm'))
        assert.ok(css.includes('font-size:' + cellPt + 'pt'))
        assert.strictEqual(shown.querySelectorAll('.sheet').length, 1)
        assert.strictEqual(shown.querySelectorAll('table').length, 2)
        assertPrintTableFitsPage(shown)
        doc.querySelector('#list-preview-close').click()
      }
      host.customers = dummyCustomers(80)
      const page = mount('')
      await settle()
      const doc = page.window.document
      doc.querySelector('#customer-list-print').click()
      const row80 = Number(doc.querySelector('#list-row-height').value)
      const pt80 = Number(doc.querySelector('#list-preview-page').dataset.cellPt)
      doc.querySelector('#list-preview-close').click()
      host.customers = dummyCustomers(40)
      const page40 = mount('')
      await settle()
      page40.window.document.querySelector('#customer-list-print').click()
      const row40 = Number(page40.window.document.querySelector('#list-row-height').value)
      const pt40 = Number(page40.window.document.querySelector('#list-preview-page').dataset.cellPt)
      assert.ok(row80 < row40, row80 + ',' + row40)
      assert.ok(pt80 < pt40, pt80 + ',' + pt40)
    } finally {
      if (prevCustomers === undefined) delete host.customers
      else host.customers = prevCustomers
    }
  }
  {
    // 2段組プレビューの編集・行削除・列削除は、左右の順番を保ったまま印刷HTMLへ戻る。
    const host = ishikari.data.blocks[0]
    const prevCustomers = host.customers
    host.customers = [
      {id: 'c-a', name: 'ダミーあさ'},
      {id: 'c-b', name: 'ダミーなつ'},
      {id: 'c-c', name: 'ダミーそら'},
      {id: 'c-d', name: 'ダミーうみ'},
    ]
    try {
      const ordered = warehouseCustomerRows([{text: '石狩ダミー', customers: host.customers}]).rows.map((row) => row.name)
      const page = mount('')
      await settle()
      const doc = page.window.document
      doc.querySelector('#customer-list-print').click()
      const sheet = doc.querySelector('#list-preview-page')
      const tables = [...sheet.querySelectorAll('table')]
      assert.strictEqual(tables.length, 2)
      tables[0].querySelector('tbody .edit').textContent = 'ダミー左編集'
      tables[1].querySelector('tbody tr td:nth-child(2) .edit').textContent = '右の場所'
      const rightDrop = tables[1].querySelector('tbody tr')
      const dropped = rightDrop.querySelector('td .edit').textContent
      rightDrop.querySelector('.list-row-x').click()
      assert.ok(!sheet.textContent.includes(dropped))
      const remain = ordered.filter((name) => name !== dropped)
      remain[0] = 'ダミー左編集'
      const rightPlace = [...sheet.querySelectorAll('table')][1].querySelector('tbody tr td:nth-child(2) .edit')
      if (rightPlace) rightPlace.textContent = '右の場所'
      const placeX = [...sheet.querySelectorAll('table')][1].querySelector('.list-col-x[data-idx="1"]')
      placeX.click()
      assert.strictEqual(sheet.querySelectorAll('table').length, 2)
      assert.strictEqual(sheet.querySelectorAll('th.col').length, 2)
      assert.ok(sheet.querySelector('col.only'))
      const shown = printedDoc(doc)
      assert.strictEqual(shown.querySelectorAll('table').length, 2)
      assert.deepStrictEqual(previewNames(shown.querySelectorAll('table')[0]), remain.slice(0, Math.ceil(remain.length / 2)))
      assert.deepStrictEqual(previewNames(shown.querySelectorAll('table')[1]), remain.slice(Math.ceil(remain.length / 2)))
      assert.ok(shown.body.textContent.includes('ダミー左編集'))
      assert.ok(!shown.body.textContent.includes(dropped))
      assert.ok(!shown.body.textContent.includes('在庫場所'))
      assert.ok(!shown.body.textContent.includes('石狩ダミー'))
      assert.strictEqual(shown.querySelectorAll('col.only').length, 2)
    } finally {
      if (prevCustomers === undefined) delete host.customers
      else host.customers = prevCustomers
    }
  }
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
