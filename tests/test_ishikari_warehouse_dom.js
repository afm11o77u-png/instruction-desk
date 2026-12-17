'use strict'
/**
 * 倉庫の切り替え（jsdom・ダミー応答のみ。実データは読まない）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const {JSDOM} = require('jsdom')

const ROOT = path.join(__dirname, '..')
const HTML = fs.readFileSync(path.join(ROOT, 'stock-desk/static/ishikari-2f.html'), 'utf8')
const JS = fs.readFileSync(path.join(ROOT, 'stock-desk/static/ishikari-2f.js'), 'utf8')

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

function mount(search) {
  const calls = []
  const confirms = []
  const alerts = []
  let confirmYes = true
  const dom = new JSDOM(HTML, {
    url: 'http://local/inventory/ishikari-2f.html' + (search || ''),
    runScripts: 'outside-only',
  })
  const {window} = dom
  if (!window.CSS) window.CSS = {}
  if (!window.CSS.escape) window.CSS.escape = (value) => String(value).replace(/[^a-zA-Z0-9_-]/g, '\\$&')
  window.confirm = (message) => { confirms.push(message); return confirmYes }
  window.alert = (message) => { alerts.push(String(message)) }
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

;(async () => {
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
    assert.ok(doc.querySelector('#load-note').textContent.includes('版2'))
    doc.querySelector('#edit-toggle').click()
    await settle()
    assert.strictEqual(doc.querySelector('#rename-box').hidden, true)
    assert.strictEqual(doc.querySelector('#warehouse-delete').hidden, true)
    assert.strictEqual(doc.querySelector('#warehouse-add').hidden, false)
    assert.strictEqual(doc.querySelector('#print-customers').hidden, false)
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
  ishikari.data.blocks[0].customers = [{id: 'c-i', name: '印刷用石狩', dir: 'h', size: 12, rot: 0, x: 0.5, y: 0.5}]
  warehouse2.data.blocks[0].customers = [{id: 'c-w', name: '印刷用倉庫2', dir: 'h', size: 12, rot: 0, x: 0.5, y: 0.5}]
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
    const printed = []
    page.window.open = () => ({
      document: {open() {}, write(html) { printed.push(String(html)) }, close() {}},
      focus() {},
      print() {},
    })
    doc.querySelector('#warehouse').value = 'ishikari-2f'
    doc.querySelector('#warehouse').dispatchEvent(new page.window.Event('change', {bubbles: true}))
    await settle()
    doc.querySelector('#print-customers').click()
    await settle()
    assert.strictEqual(printed.length, 1)
    assert.ok(printed[0].includes('石狩倉庫2F'))
    assert.ok(printed[0].includes('印刷用石狩'))
    assert.ok(printed[0].includes(warehouse2.name))
    assert.ok(printed[0].includes('印刷用倉庫2'))
    assert.ok(printed[0].includes('空のダミー'))
    assert.ok(page.calls.some((call) => call.url === 'api/ishikari-2f?warehouse=warehouse2'))
    assert.ok(page.calls.some((call) => call.url === 'api/ishikari-2f?warehouse=wh-test0002'))
  }
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
