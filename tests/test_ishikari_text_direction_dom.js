'use strict'
/**
 * 文字の向き（jsdom・ダミー応答のみ。実データは読まない）。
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
    id, r: 1, c: 1, rs: 1, cs: 1, text, size: 13.3,
    bg: '#DCECDF', fg: '#173A30', border: 'trbl', vertical: false,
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
    columns: [36, 36, 36, 36, 36, 36, 36, 36],
    rows: [27, 27, 27, 27, 27, 27, 27, 27],
    blocks: [
      block('bh', '横\n書き', {c: 1, dir: 'h'}),
      block('bv', '縦\n書き', {c: 2, dir: 'v', vertical: true}),
      block('bl', '左\n回転', {c: 3, dir: 'l', vertical: true}),
      block('br', '右\n回転', {c: 4, dir: 'r', vertical: true}),
      block('old-l', '旧\n縦', {r: 2, c: 1, vertical: true}),
      block('old-h', '旧横', {r: 2, c: 2, vertical: false}),
    ],
    items: [item('s-list', '一覧ダミー')],
    route: [],
  },
}
delete payload.data.blocks[4].dir
delete payload.data.blocks[5].dir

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
  const dom = new JSDOM(HTML, {url: 'http://local/inventory/ishikari-2f.html', runScripts: 'outside-only'})
  const {window} = dom
  if (!window.CSS) window.CSS = {}
  if (!window.CSS.escape) window.CSS.escape = (value) => String(value).replace(/[^a-zA-Z0-9_-]/g, '\\$&')
  window.HTMLElement.prototype.scrollIntoView = function() {}
  window.confirm = () => true
  window.alert = () => {}
  window.fetch = (url, opts) => {
    calls.push({url: String(url), opts: opts || {}})
    const posted = opts && opts.method === 'POST'
    const body = posted ? answer(opts) : {status: 200, json: payload}
    return Promise.resolve({ok: true, status: body.status, json: async () => body.json})
  }
  window.eval(JS)
  return {window, calls}
}

function declared(doc, selector, prop) {
  for (const sheet of [...doc.styleSheets]) {
    let rules
    try { rules = [...sheet.cssRules] } catch (err) { continue }
    for (const rule of rules) {
      const names = String(rule.selectorText || '').split(',').map((s) => s.trim())
      if (!names.includes(selector)) continue
      const value = rule.style.getPropertyValue(prop)
      if (value) return value
    }
  }
  return ''
}

function labelNames(doc) {
  return [...doc.querySelectorAll('#block-fields label')].map((label) => {
    const node = [...label.childNodes].find((n) => n.nodeType === 3 && n.textContent.trim())
    return node ? node.textContent.trim() : ''
  })
}

function clickCell(page, id) {
  const cell = page.window.document.querySelector(`.cell[data-id="${id}"]`)
  cell.dispatchEvent(new page.window.MouseEvent('pointerdown', {bubbles: true, button: 0, clientX: 8, clientY: 8}))
  return cell
}

function setDir(page, value) {
  const select = page.window.document.querySelector('#block-fields select[aria-label="文字の向き"]')
  select.value = value
  select.dispatchEvent(new page.window.Event('change', {bubbles: true}))
  return select
}

;(async () => {
  const page = mount()
  await settle()
  const doc = page.window.document
  const expectClass = {bh: 'dir-h', bv: 'dir-v', bl: 'dir-l', br: 'dir-r', 'old-l': 'dir-l', 'old-h': 'dir-h'}
  for (const [id, cls] of Object.entries(expectClass)) {
    const cell = doc.querySelector(`.cell[data-id="${id}"]`)
    const span = cell.querySelector('span')
    assert.ok(cell.classList.contains(cls), id + ' ' + cell.className)
    assert.strictEqual(page.window.getComputedStyle(span).whiteSpace, 'pre-line', id)
    assert.strictEqual(id === 'old-h' ? span.textContent : span.textContent.includes('\n'), id === 'old-h' ? '旧横' : true, id)
  }
  for (const id of ['bv', 'bl', 'br', 'old-l']) {
    const text = doc.querySelector(`.cell[data-id="${id}"] span`).textContent
    assert.ok(text.includes('\n'), id + ' ' + JSON.stringify(text))
    assert.strictEqual(page.window.getComputedStyle(doc.querySelector(`.cell[data-id="${id}"] span`)).whiteSpace, 'pre-line')
  }
  assert.strictEqual(declared(doc, '.cell.dir-v span', 'writing-mode'), 'vertical-rl')
  assert.strictEqual(declared(doc, '.cell.dir-v span', 'text-orientation'), 'upright')
  assert.strictEqual(declared(doc, '.cell.dir-v span', 'white-space'), 'pre-line')
  assert.strictEqual(declared(doc, '.cell.dir-l span', 'transform'), 'rotate(-90deg)')
  assert.strictEqual(declared(doc, '.cell.dir-l span', 'white-space'), 'pre-line')
  assert.strictEqual(declared(doc, '.cell.dir-r span', 'transform'), 'rotate(90deg)')
  assert.strictEqual(declared(doc, '.cell.dir-r span', 'white-space'), 'pre-line')
  assert.strictEqual(page.window.getComputedStyle(doc.querySelector('.cell[data-id="bv"] span')).writingMode, 'vertical-rl')
  assert.strictEqual(page.window.getComputedStyle(doc.querySelector('.cell[data-id="bv"] span')).textOrientation, 'upright')
  assert.strictEqual(page.window.getComputedStyle(doc.querySelector('.cell[data-id="bl"]')).position, 'relative')
  assert.strictEqual(page.window.getComputedStyle(doc.querySelector('.cell[data-id="br"]')).position, 'relative')

  doc.querySelector('#edit-toggle').click()
  await settle()
  clickCell(page, 'old-l')
  const names = labelNames(doc)
  assert.ok(names.includes('文字の向き'), names.join(','))
  assert.ok(!names.includes('縦書き'))
  const select = doc.querySelector('#block-fields select[aria-label="文字の向き"]')
  assert.deepStrictEqual([...select.options].map((o) => [o.value, o.text]), [
    ['h', '横書き'], ['v', '縦書き'], ['l', '左に90°回転'], ['r', '右に90°回転'],
  ])
  assert.strictEqual(select.value, 'l')
  const selected = doc.querySelector('.cell.selected')
  assert.ok(selected.classList.contains('dir-l'))
  assert.strictEqual(page.window.getComputedStyle(selected).position, 'relative')
  assert.strictEqual(page.window.getComputedStyle(selected.querySelector('.resize')).position, 'absolute')
  clickCell(page, 'bh')
  for (const dir of ['v', 'r', 'h', 'l']) {
    setDir(page, dir)
    const cell = doc.querySelector('.cell.selected')
    const span = cell.querySelector('span')
    assert.ok(cell.classList.contains('dir-' + dir), cell.className)
    assert.strictEqual(span.textContent, '横\n書き')
    assert.strictEqual(page.window.getComputedStyle(span).whiteSpace, 'pre-line', dir)
    assert.strictEqual(page.window.getComputedStyle(cell).position, 'relative', dir)
    assert.ok(cell.querySelector('.resize'))
  }
  assert.notStrictEqual(page.window.getComputedStyle(doc.querySelector('.cell.selected span')).writingMode, 'vertical-rl')
  setDir(page, 'v')
  assert.strictEqual(page.window.getComputedStyle(doc.querySelector('.cell.selected span')).writingMode, 'vertical-rl')
  assert.strictEqual(page.window.getComputedStyle(doc.querySelector('.cell.selected span')).textOrientation, 'upright')
  setDir(page, 'r')
  const turned = page.window.getComputedStyle(doc.querySelector('.cell.selected span')).transform
  assert.ok(turned.includes('90') || turned.startsWith('matrix'), turned)
  setDir(page, 'h')

  doc.querySelector('#block-add').click()
  assert.ok(doc.querySelector('.cell.selected').classList.contains('dir-h'))
  assert.strictEqual(doc.querySelector('#block-fields select[aria-label="文字の向き"]').value, 'h')
  assert.strictEqual(doc.querySelector('.cell.selected span').textContent, '新しいブロック')

  clickCell(page, 'bv')
  doc.querySelector('#block-copy').click()
  assert.ok(doc.querySelector('.cell.selected').classList.contains('dir-v'))
  assert.strictEqual(doc.querySelector('#block-fields select[aria-label="文字の向き"]').value, 'v')
  assert.strictEqual(doc.querySelector('.cell.selected span').textContent, '縦\n書き')
  assert.strictEqual(page.window.getComputedStyle(doc.querySelector('.cell.selected span')).whiteSpace, 'pre-line')

  const addFromList = [...doc.querySelectorAll('#items button')].find((b) => b.textContent === '図に追加')
  assert.ok(addFromList)
  addFromList.click()
  const listed = [...doc.querySelectorAll('.cell')].find((c) => c.querySelector('span').textContent === '一覧ダミー')
  assert.ok(listed.classList.contains('dir-h'))
  assert.strictEqual(doc.querySelector('#block-fields select[aria-label="文字の向き"]').value, 'h')

  doc.querySelector('#edit-save').click()
  await settle()
  const post = page.calls.filter((call) => call.opts.method === 'POST').pop()
  const saved = JSON.parse(post.opts.body).data.blocks
  const byId = Object.fromEntries(saved.map((b) => [b.id, b]))
  assert.deepStrictEqual([byId['old-l'].dir, byId['old-l'].vertical], ['l', true])
  assert.deepStrictEqual([byId['old-h'].dir, byId['old-h'].vertical], ['h', false])
  assert.strictEqual(byId['old-l'].text, '旧\n縦')
  for (const dir of ['h', 'v', 'l', 'r']) {
    assert.strictEqual(byId['b' + dir].dir, dir)
    assert.strictEqual(byId['b' + dir].vertical, dir !== 'h')
  }
  assert.strictEqual(saved.find((b) => b.text === '新しいブロック').dir, 'h')
  assert.strictEqual(saved.find((b) => b.text === '一覧ダミー').dir, 'h')
  assert.strictEqual(saved.find((b) => b.text === '一覧ダミー').vertical, false)
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
