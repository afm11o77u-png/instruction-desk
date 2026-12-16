'use strict'
/* 宛名一括編集の文字欄。ダミーの幅だけで、14px のまま／縮小／10px で止まることを確認する。 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')

const src = fs.readFileSync(path.join(__dirname, '..', 'sheet.js'), 'utf8')
const start = src.indexOf('function fitAddressInputFont(')
assert.ok(start >= 0, 'fitAddressInputFont missing')
let i = src.indexOf('{', start)
let depth = 0
let end = -1
for (; i < src.length; i++) {
  const c = src[i]
  if (c === '{') depth++
  else if (c === '}') {
    depth--
    if (depth === 0) { end = i + 1; break }
  }
}
assert.ok(end > start)
const fitAddressInputFont = new Function(src.slice(start, end) + '\nreturn fitAddressInputFont')()

function box(widths, clientWidth, value) {
  const el = { style: { fontSize: '' }, value }
  const seen = []
  Object.defineProperty(el, 'scrollWidth', {
    get() { return widths[parseFloat(el.style.fontSize)] },
  })
  Object.defineProperty(el, 'clientWidth', { get() { return clientWidth } })
  return { el, seen }
}

const shortValue = '山田'
const short = box({ 14: 40, 13: 36, 12: 32, 11: 28, 10: 24 }, 80, shortValue)
assert.strictEqual(fitAddressInputFont(short.el), 14)
assert.strictEqual(short.el.style.fontSize, '14px')
assert.strictEqual(short.el.value, shortValue)

const exact = box({ 14: 80 }, 80, 'ちょうど')
assert.strictEqual(fitAddressInputFont(exact.el), 14)
assert.strictEqual(exact.el.style.fontSize, '14px')

const longValue = '株式会社とても長い顧客名サンプル'
const longWidths = { 14: 160, 13: 148, 12: 136, 11: 100, 10: 90 }
const long = box(longWidths, 100, longValue)
const asked = []
const longSize = fitAddressInputFont(long.el, (node, size) => {
  asked.push(size)
  node.style.fontSize = size + 'px'
  return { scrollWidth: longWidths[size], clientWidth: 100 }
})
assert.deepStrictEqual(asked, [14, 13, 12, 11])
assert.strictEqual(longSize, 11)
assert.strictEqual(long.el.style.fontSize, '11px')
assert.strictEqual(long.el.value, longValue)

const tooLongValue = 'あ'.repeat(40)
const tooLongWidths = { 14: 220, 13: 200, 12: 180, 11: 160, 10: 140 }
const tooLong = box(tooLongWidths, 100, tooLongValue)
assert.strictEqual(fitAddressInputFont(tooLong.el), 10)
assert.strictEqual(tooLong.el.style.fontSize, '10px')
assert.strictEqual(tooLong.el.value, tooLongValue)

assert.ok(src.includes("querySelectorAll('input[type=\"text\"]').forEach(el=>fitAddressInputFont(el))"))
assert.ok(src.includes("el.matches('input[type=\"text\"]'))fitAddressInputFont(el)"))
console.log('ok')
