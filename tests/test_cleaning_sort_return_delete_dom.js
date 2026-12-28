'use strict'
/**
 * 返却済にする・バーコード削除画面の jsdom テスト（ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const RETURNS_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort-returns.html'), 'utf8')
const DELETE_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort-barcode-delete.html'), 'utf8')
const RETURNS_SRC = fs.readFileSync(path.join(ROOT, 'cleaning-sort-returns.js'), 'utf8')
const DELETE_SRC = fs.readFileSync(path.join(ROOT, 'cleaning-sort-barcode-delete.js'), 'utf8')
const INBOUND_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort.html'), 'utf8')
const OUTBOUND_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort-outbound.html'), 'utf8')
const FACTORY_HTML = fs.readFileSync(path.join(ROOT, 'factory-flags.html'), 'utf8')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const SWITCHER = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')
const NAV = ['入荷', '出荷', '工場フラグ', '返却済にする', 'バーコード削除']

function jsonResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function waitForPage() {
  await delay(0)
  await delay(0)
  await delay(20)
}

async function openPage(kind) {
  const html = kind === 'delete' ? DELETE_HTML : RETURNS_HTML
  const src = kind === 'delete' ? DELETE_SRC : RETURNS_SRC
  const url = kind === 'delete' ? 'http://127.0.0.1/cleaning-sort/barcode-delete' : 'http://127.0.0.1/cleaning-sort/returns'
  const apiPath = kind === 'delete' ? '/api/cleaning-sort/barcode-delete' : '/api/cleaning-sort/returns'
  const calls = []
  const seen = new Set()
  const returned = new Set()
  const dom = new JSDOM(html, {
    url,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  const { window } = dom
  window.fetch = async (href, options = {}) => {
    const pathName = String(href)
    if (pathName === '/api/me') {
      return jsonResponse(200, { user: { name: '現場担当', role: 'floor', must_change: 0 } })
    }
    if (pathName === apiPath && options.method === 'POST') {
      const body = JSON.parse(options.body)
      calls.push(body)
      if (body.barcode === 'NO-SUCH') {
        return jsonResponse(400, { error: 'このバーコードは見つかりません。' })
      }
      if (kind === 'delete') {
        if (seen.has(body.barcode)) {
          return jsonResponse(400, { error: 'すでに削除済みです' })
        }
        seen.add(body.barcode)
        return jsonResponse(200, {
          ok: true,
          message: '削除の印を付けました。',
          barcode: body.barcode,
          product_name: '白衣',
        })
      }
      if (body.barcode === 'DELETED1') {
        return jsonResponse(400, { error: '削除済みです' })
      }
      if (returned.has(body.barcode) || body.barcode === 'RETURNED1') {
        return jsonResponse(400, { error: 'すでに返却済です' })
      }
      returned.add(body.barcode)
      return jsonResponse(200, {
        ok: true,
        message: '返却済にしました。',
        barcode: body.barcode,
        product_name: '白衣',
      })
    }
    throw new Error('unexpected ' + pathName)
  }
  window.eval(src)
  await waitForPage()
  return { window, document: window.document, calls }
}

function scan(document, barcode) {
  document.getElementById('cs-barcode').value = barcode
  document.getElementById('cs-scan-form').dispatchEvent(new document.defaultView.Event('submit', { bubbles: true, cancelable: true }))
}

function navLabels(html) {
  const nav = html.slice(html.indexOf('<nav class="cs-nav"'), html.indexOf('</nav>'))
  return [...nav.matchAll(/>([^<]+)<\/a>/g)].map((match) => match[1])
}

;(async () => {
  assert.ok(INDEX.includes('data-workspace="cleaning"'))
  assert.ok(!INDEX.includes('data-workspace="returns"'))
  assert.ok(!INDEX.includes('data-workspace="barcode-delete"'))
  assert.ok(SWITCHER.includes("['cleaning','クリーニング仕分け'"))
  assert.ok(!SWITCHER.includes("['returns','返却済にする'"))
  assert.ok(!SWITCHER.includes("['barcode-delete','バーコード削除'"))
  assert.deepStrictEqual(navLabels(INBOUND_HTML), NAV)
  assert.deepStrictEqual(navLabels(OUTBOUND_HTML), NAV)
  assert.deepStrictEqual(navLabels(FACTORY_HTML), NAV)
  assert.deepStrictEqual(navLabels(RETURNS_HTML), NAV)
  assert.deepStrictEqual(navLabels(DELETE_HTML), NAV)
  assert.ok(!RETURNS_HTML.includes('まとめて抹消'))
  assert.ok(!DELETE_HTML.includes('まとめて抹消'))
  assert.ok(!RETURNS_SRC.includes('まとめて抹消'))
  assert.ok(!DELETE_SRC.includes('まとめて抹消'))

  const returnsPage = await openPage('returns')
  const returnsDoc = returnsPage.document
  assert.strictEqual(returnsDoc.querySelector('h1').textContent, '返却済にする')
  assert.strictEqual(returnsDoc.querySelector('a.cs-nav-link[href="/cleaning-sort/returns"]').getAttribute('aria-current'), 'page')
  assert.deepStrictEqual([...returnsDoc.querySelectorAll('a.cs-nav-link')].map((link) => link.textContent), NAV)
  scan(returnsDoc, 'UNIT001')
  await waitForPage()
  assert.strictEqual(returnsPage.calls[0].barcode, 'UNIT001')
  assert.strictEqual(returnsDoc.getElementById('cs-message').textContent, '返却済にしました。')
  assert.ok(returnsDoc.getElementById('cs-result').textContent.includes('UNIT001'))
  assert.ok(returnsDoc.getElementById('cs-result').textContent.includes('白衣'))
  scan(returnsDoc, 'UNIT002')
  await waitForPage()
  assert.strictEqual(returnsPage.calls[1].barcode, 'UNIT002')
  assert.strictEqual(returnsDoc.getElementById('cs-message').textContent, '返却済にしました。')
  scan(returnsDoc, 'UNIT001')
  await waitForPage()
  assert.strictEqual(returnsDoc.getElementById('cs-message').textContent, 'すでに返却済です')
  scan(returnsDoc, 'NO-SUCH')
  await waitForPage()
  assert.strictEqual(returnsDoc.getElementById('cs-message').textContent, 'このバーコードは見つかりません。')
  scan(returnsDoc, 'DELETED1')
  await waitForPage()
  assert.strictEqual(returnsDoc.getElementById('cs-message').textContent, '削除済みです')

  const deletePage = await openPage('delete')
  const deleteDoc = deletePage.document
  assert.strictEqual(deleteDoc.querySelector('h1').textContent, 'バーコード削除')
  assert.strictEqual(deleteDoc.querySelector('a.cs-nav-link[href="/cleaning-sort/barcode-delete"]').getAttribute('aria-current'), 'page')
  assert.deepStrictEqual([...deleteDoc.querySelectorAll('a.cs-nav-link')].map((link) => link.textContent), NAV)
  scan(deleteDoc, 'UNIT001')
  await waitForPage()
  assert.strictEqual(deletePage.calls[0].barcode, 'UNIT001')
  assert.strictEqual(deleteDoc.getElementById('cs-message').textContent, '削除の印を付けました。')
  assert.ok(deleteDoc.getElementById('cs-result').textContent.includes('UNIT001'))
  assert.ok(deleteDoc.getElementById('cs-result').textContent.includes('白衣'))
  scan(deleteDoc, 'UNIT002')
  await waitForPage()
  assert.strictEqual(deletePage.calls[1].barcode, 'UNIT002')
  scan(deleteDoc, 'UNIT001')
  await waitForPage()
  assert.strictEqual(deleteDoc.getElementById('cs-message').textContent, 'すでに削除済みです')
  scan(deleteDoc, 'NO-SUCH')
  await waitForPage()
  assert.strictEqual(deleteDoc.getElementById('cs-message').textContent, 'このバーコードは見つかりません。')

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
