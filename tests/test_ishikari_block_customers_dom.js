'use strict'
/**
 * ブロック内の顧客（jsdom・ダミー応答のみ。実データは読まない）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const {JSDOM} = require('jsdom')

const ROOT = path.join(__dirname, '..')
const HTML = fs.readFileSync(path.join(ROOT, 'stock-desk/static/ishikari-2f.html'), 'utf8')
const JS = fs.readFileSync(path.join(ROOT, 'stock-desk/static/ishikari-2f.js'), 'utf8')

function block(id, text, extra) {
  return Object.assign({
    id, r: 1, c: 1, rs: 2, cs: 2, text, size: 13.3,
    bg: '#DCECDF', fg: '#173A30', border: 'trbl', vertical: false, dir: 'h',
  }, extra)
}
function item(id, name) {
  return {id, name, shelf: '', branch: '', all_branch: '', rack: '', note: ''}
}

const payload = {
  version: 1,
  updated_at: '2026-12-16T01:02:03',
  updated_by: '検証者',
  can_edit: true,
  data: {
    columns: [40, 40, 40, 40, 40, 40, 40, 40],
    rows: [30, 30, 30, 30, 30, 30, 30, 30],
    blocks: [
      block('plain', 'そのまま', {c: 1}),
      block('target', '区画', {c: 3}),
      block('label', '【2】', {r: 3, c: 1, rs: 1, cs: 1}),
    ],
    items: [item('s-old', '既存ダミー')],
    route: [],
  },
}

function answer(opts) {
  const body = JSON.parse(opts.body)
  return {
    status: 200,
    json: {
      version: body.version + 1,
      updated_at: '2026-12-16T01:02:04',
      updated_by: '検証者',
      can_edit: true,
      data: body.data,
    },
  }
}

async function settle() {
  for (let i = 0; i < 20; i++) await new Promise((r) => setImmediate(r))
}

function mount() {
  const calls = []
  const alerts = []
  const dom = new JSDOM(HTML, {url: 'http://local/inventory/ishikari-2f.html', runScripts: 'outside-only'})
  const {window} = dom
  if (!window.CSS) window.CSS = {}
  if (!window.CSS.escape) window.CSS.escape = (value) => String(value).replace(/[^a-zA-Z0-9_-]/g, '\\$&')
  window.HTMLElement.prototype.scrollIntoView = function() {}
  window.confirm = () => true
  window.alert = (message) => { alerts.push(String(message)) }
  window.fetch = (url, opts) => {
    calls.push({url: String(url), opts: opts || {}})
    const posted = opts && opts.method === 'POST'
    const body = posted ? answer(opts) : {status: 200, json: payload}
    return Promise.resolve({ok: true, status: body.status, json: async () => body.json})
  }
  window.eval(JS)
  return {window, calls, alerts}
}

function clickCell(page, id) {
  const cell = page.window.document.querySelector(`.cell[data-id="${id}"]`)
  cell.dispatchEvent(new page.window.MouseEvent('pointerdown', {bubbles: true, button: 0, clientX: 8, clientY: 8}))
  return cell
}

;(async () => {
  const page = mount()
  await settle()
  const doc = page.window.document
  const plain = doc.querySelector('.cell[data-id="plain"]')
  assert.strictEqual(plain.querySelectorAll('span').length, 1)
  assert.strictEqual(plain.querySelectorAll('span.cust').length, 0)
  assert.strictEqual(plain.querySelector('span').textContent, 'そのまま')
  assert.strictEqual(plain.style.position, '')
  assert.strictEqual(plain.querySelector('span').className, '')

  doc.querySelector('#edit-toggle').click()
  await settle()
  assert.strictEqual(doc.querySelector('#link-names').checked, true)
  clickCell(page, 'label')
  assert.strictEqual(doc.querySelector('#block-fields textarea[aria-label="顧客"]'), null)

  clickCell(page, 'target')
  const area = doc.querySelector('#block-fields textarea[aria-label="顧客"]')
  assert.ok(area)
  assert.notStrictEqual(area, doc.querySelector('#block-fields textarea'))
  assert.strictEqual(doc.querySelector('#block-fields [data-customer-settings]'), null)
  area.value = 'ダミーA\n\n ダミーB '
  area.dispatchEvent(new page.window.Event('change', {bubbles: true}))

  const cell = doc.querySelector('.cell[data-id="target"]')
  assert.strictEqual(cell.style.position, 'relative')
  assert.strictEqual(cell.title, '区画')
  assert.strictEqual(cell.firstElementChild.textContent, '区画')
  assert.strictEqual(cell.firstElementChild.classList.contains('cust'), false)
  const custs = [...cell.querySelectorAll('span.cust')]
  assert.strictEqual(custs.length, 2)
  assert.deepStrictEqual(custs.map((s) => s.textContent), ['ダミーA', 'ダミーB'])
  assert.strictEqual(custs[0].style.whiteSpace, 'pre')
  assert.strictEqual(custs[0].style.fontWeight, '700')
  assert.ok(['#173a30', 'rgb(23, 58, 48)'].includes(custs[0].style.color.toLowerCase()), custs[0].style.color)
  assert.strictEqual(parseFloat(custs[0].style.fontSize), 18)
  assert.strictEqual(custs[0].style.left, '50%')
  assert.strictEqual(custs[0].style.top, '33.3%')
  assert.strictEqual(custs[1].style.top, '66.7%')
  assert.strictEqual(custs[0].style.transform, 'translate(-50%,-50%)')
  assert.strictEqual(custs[0].style.writingMode, 'horizontal-tb')
  assert.ok(custs[0].style.outline)
  assert.strictEqual(doc.querySelector('.cell[data-id="plain"]').querySelectorAll('span').length, 1)
  const shown = doc.querySelector('#block-fields textarea[aria-label="顧客"]')
  assert.strictEqual(shown.value, 'ダミーA\nダミーB')
  const pick = doc.querySelector('#block-fields select[aria-label="設定する顧客"]')
  assert.deepStrictEqual([...pick.options].map((o) => o.text), ['ダミーA', 'ダミーB'])
  const dir = doc.querySelector('#block-fields select[aria-label="顧客の文字の向き"]')
  assert.deepStrictEqual([...dir.options].map((o) => [o.value, o.text]), [
    ['h', '横書き'], ['v', '縦書き'], ['l', '左に90°回転'], ['r', '右に90°回転'],
  ])
  assert.ok([...doc.querySelectorAll('#block-fields button')].some((b) => b.textContent === '位置を中央に戻す'))
  const rowA = [...doc.querySelectorAll('#items tr')].find((tr) => tr.querySelector('[data-field="name"]') && tr.querySelector('[data-field="name"]').value === 'ダミーA')
  assert.ok(rowA)
  assert.ok(!rowA.textContent.includes('図にありません'))

  const tooMany = Array.from({length: 31}, (_, i) => '多' + i).join('\n')
  shown.value = tooMany
  shown.dispatchEvent(new page.window.Event('change', {bubbles: true}))
  assert.strictEqual(page.alerts.pop(), '顧客は1つのブロックに30件までです。')
  assert.strictEqual(shown.value, 'ダミーA\nダミーB')
  assert.strictEqual(doc.querySelectorAll('.cell[data-id="target"] span.cust').length, 2)
  shown.value = 'あ'.repeat(61)
  shown.dispatchEvent(new page.window.Event('change', {bubbles: true}))
  assert.strictEqual(page.alerts.pop(), '顧客名は60文字以内で入力してください。')
  assert.strictEqual(shown.value, 'ダミーA\nダミーB')

  doc.querySelector('#edit-save').click()
  await settle()
  const post = page.calls.filter((call) => call.opts.method === 'POST').pop()
  const saved = JSON.parse(post.opts.body).data
  const byId = Object.fromEntries(saved.blocks.map((b) => [b.id, b]))
  assert.ok(!('customers' in byId.plain))
  assert.ok(!('customers' in byId.label))
  assert.deepStrictEqual(byId.target.customers.map((c) => c.name), ['ダミーA', 'ダミーB'])
  assert.notStrictEqual(byId.target.customers[0].id, byId.target.customers[1].id)
  for (const cust of byId.target.customers) {
    assert.ok(cust.id.length <= 40)
    assert.strictEqual(cust.dir, 'h')
    assert.strictEqual(cust.size, 18)
    assert.strictEqual(cust.rot, 0)
    assert.strictEqual(cust.x, 0.5)
  }
  assert.strictEqual(byId.target.customers[0].y, 0.333)
  assert.strictEqual(byId.target.customers[1].y, 0.667)
  assert.deepStrictEqual(saved.items.map((it) => it.name), ['既存ダミー', 'ダミーA', 'ダミーB'])
  assert.strictEqual(doc.querySelector('.cell[data-id="plain"]').querySelectorAll('span').length, 1)

  const live = doc.querySelector('#block-fields textarea[aria-label="顧客"]')
  live.value = '入力中'
  const host = doc.querySelector('.cell[data-id="target"]')
  host.getBoundingClientRect = () => ({x: 0, y: 0, width: 200, height: 100, left: 0, top: 0, right: 200, bottom: 100, toJSON() { return {} }})
  const handle = host.querySelector('span.cust')
  const fire = (type, x, y) => handle.dispatchEvent(new page.window.MouseEvent(type, {bubbles: true, button: 0, clientX: x, clientY: y}))
  fire('pointerdown', 10, 10)
  fire('pointermove', 110, 60)
  fire('pointerup', 110, 60)
  assert.strictEqual(live.value, '入力中')
  assert.strictEqual(live.isConnected, true)
  assert.strictEqual(handle.style.left, '100%')
  assert.strictEqual(handle.style.top, '83.3%')

  const dirPick = doc.querySelector('#block-fields select[aria-label="顧客の文字の向き"]')
  dirPick.value = 'v'
  dirPick.dispatchEvent(new page.window.Event('change', {bubbles: true}))
  let placed = doc.querySelector('.cell[data-id="target"] span.cust')
  assert.strictEqual(placed.style.writingMode, 'vertical-rl')
  assert.strictEqual(placed.style.textOrientation, 'upright')
  dirPick.value = 'l'
  dirPick.dispatchEvent(new page.window.Event('change', {bubbles: true}))
  placed = doc.querySelector('.cell[data-id="target"] span.cust')
  assert.ok(placed.style.transform.includes('rotate(-90deg)'), placed.style.transform)
  const rot = doc.querySelector('#block-fields input[aria-label="回転(度)"]')
  rot.value = '15'
  rot.dispatchEvent(new page.window.Event('change', {bubbles: true}))
  placed = doc.querySelector('.cell[data-id="target"] span.cust')
  assert.ok(placed.style.transform.includes('rotate(15deg)'), placed.style.transform)
  rot.value = '181'
  rot.dispatchEvent(new page.window.Event('change', {bubbles: true}))
  assert.strictEqual(rot.value, '15')
  assert.ok(!doc.querySelector('.cell[data-id="target"] span.cust').style.transform.includes('rotate(181deg)'))
  const center = [...doc.querySelectorAll('#block-fields button')].find((b) => b.textContent === '位置を中央に戻す')
  center.click()
  placed = doc.querySelector('.cell[data-id="target"] span.cust')
  assert.strictEqual(placed.style.left, '50%')
  assert.strictEqual(placed.style.top, '50%')
  assert.strictEqual(live.isConnected, true)
  assert.strictEqual(live.value, '入力中')

  live.value = 'ダミーC'
  live.dispatchEvent(new page.window.Event('change', {bubbles: true}))
  const names = [...doc.querySelectorAll('#items input[data-field="name"]')].map((input) => input.value)
  assert.ok(names.includes('ダミーA') && names.includes('ダミーB') && names.includes('ダミーC'))
  assert.strictEqual(doc.querySelectorAll('.cell[data-id="target"] span.cust').length, 1)
  assert.strictEqual(doc.querySelector('.cell[data-id="target"] span.cust').textContent, 'ダミーC')
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
