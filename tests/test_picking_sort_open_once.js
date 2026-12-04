'use strict'
const assert = require('assert')
const fs = require('fs')
const path = require('path')

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8')
const button = html.match(/<button type="button" class="nav" id="nav-picking-sort"[^>]*>/)
assert.ok(button, 'button missing')
assert.ok(!/onclick\s*=/.test(button[0]))
assert.ok(!html.includes('openPickingSortModal()'))

const nodes = {}
function make(id) {
  const node = {
    id,
    hidden: false,
    open: false,
    value: '',
    disabled: false,
    textContent: '',
    innerHTML: '',
    style: {},
    dataset: {},
    showModal() { node.open = true },
    close() { node.open = false },
    querySelectorAll() { return [] },
    closest(sel) { return sel === '#' + id ? node : null },
  }
  nodes[id] = node
  return node
}
;[
  'nav-picking-sort',
  'picking-sort-modal',
  'picking-sort-result',
  'picking-sort-count',
  'picking-sort-files',
  'picking-sort-exec',
  'picking-sort-label-only',
  'picking-sort-cancel',
  'picking-sort-ishikari-name',
  'picking-sort-report-name',
  'picking-sort-processed-date',
  'picking-sort-label-count',
].forEach(make)

const calls = []
global.api = async (p) => {
  calls.push(p)
  return { exists: true, count: 0, files: [], addresses: [], barcode_pending: { rows: 0, lists: 0 } }
}
global.window = global
global.setInterval = () => 0
global.addEventListener = () => {}
let clickHandler = null
global.document = {
  readyState: 'complete',
  getElementById(id) { return nodes[id] || null },
  querySelector() { return null },
  addEventListener(type, fn) { if (type === 'click') clickHandler = fn },
}

require(path.join(__dirname, '..', 'picking-sort.js'))

;(async () => {
  assert.strictEqual(typeof clickHandler, 'function')
  await clickHandler({
    target: nodes['nav-picking-sort'],
    preventDefault() {},
    stopPropagation() {},
  })
  assert.deepStrictEqual(calls, ['/api/picking-sort/preview'])
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
