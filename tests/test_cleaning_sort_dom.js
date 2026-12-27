'use strict'
/**
 * クリーニング仕分け画面の jsdom テスト（ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort.html'), 'utf8')
const SRC = fs.readFileSync(path.join(ROOT, 'cleaning-sort.js'), 'utf8')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const SWITCHER = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')

function jsonResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }
}

async function openPage(options = {}) {
  const history = options.history || []
  const records = []
  const cancelled = []
  const confirms = []
  const dom = new JSDOM(HTML, {
    url: 'http://127.0.0.1/cleaning-sort',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  const { window } = dom
  window.confirm = (message) => {
    confirms.push(message)
    return options.confirm !== false
  }
  window.fetch = async (url, init = {}) => {
    if (url === '/api/me') {
      return jsonResponse(200, { user: { name: '現場担当', role: 'floor', must_change: 0 } })
    }
    if (url === '/api/cleaning-sort/history') {
      return jsonResponse(200, { rows: history.filter((row) => !cancelled.includes(row.id)) })
    }
    if (url === '/api/cleaning-sort/record') {
      const body = JSON.parse(init.body)
      if (options.recordError) {
        return jsonResponse(400, { error: options.recordError })
      }
      const row = {
        id: records.length + 1,
        barcode: body.barcode,
        direction: body.direction,
        recorded_at: '2026-12-27 10:00:0' + records.length,
        customer_name: '顧客A',
        wearer_name: body.barcode === 'WAIT001' ? '着用者なし' : '着用者A',
        product_name: '白衣',
        size: 'M',
        site_name: '札幌店',
      }
      records.push(row)
      history.unshift(row)
      return jsonResponse(200, row)
    }
    if (url === '/api/cleaning-sort/cancel') {
      const body = JSON.parse(init.body)
      cancelled.push(body.id)
      return jsonResponse(200, { ok: true, id: body.id })
    }
    throw new Error('unexpected ' + url)
  }
  window.eval(SRC)
  await new Promise((resolve) => setImmediate(resolve))
  await new Promise((resolve) => setImmediate(resolve))
  return { window, document: window.document, records, cancelled, confirms, history }
}

;(async () => {
  assert.ok(INDEX.includes('data-workspace="cleaning"'))
  assert.ok(INDEX.includes('クリーニング仕分け'))
  assert.ok(INDEX.indexOf('data-workspace="mark"') < INDEX.indexOf('data-workspace="cleaning"'))
  assert.ok(SWITCHER.includes("['cleaning','クリーニング仕分け'"))
  assert.ok(SWITCHER.includes("'/cleaning-sort','05'"))

  const page = await openPage()
  const { document } = page
  assert.strictEqual(document.querySelector('[data-workspace-switch]').textContent, '業務を切り替える')
  assert.strictEqual(document.getElementById('cs-barcode').disabled, true)
  document.querySelector('input[name="cs-direction"][value="入荷"]').checked = true
  document.querySelector('input[name="cs-direction"][value="入荷"]').dispatchEvent(new document.defaultView.Event('change'))
  assert.strictEqual(document.getElementById('cs-barcode').disabled, false)
  document.getElementById('cs-barcode').value = 'UNIT001'
  document.getElementById('cs-scan-form').dispatchEvent(new document.defaultView.Event('submit', { bubbles: true, cancelable: true }))
  await new Promise((resolve) => setImmediate(resolve))
  await new Promise((resolve) => setImmediate(resolve))
  const result = document.getElementById('cs-result').textContent
  assert.ok(result.includes('顧客A'))
  assert.ok(result.includes('着用者A'))
  assert.ok(result.includes('白衣'))
  assert.ok(result.includes('M'))
  assert.ok(result.includes('札幌店'))
  assert.ok(document.getElementById('cs-history-rows').textContent.includes('UNIT001'))
  assert.ok(document.getElementById('cs-history-rows').textContent.includes('入荷'))

  document.querySelector('input[name="cs-direction"][value="出荷"]').checked = true
  document.querySelector('input[name="cs-direction"][value="出荷"]').dispatchEvent(new document.defaultView.Event('change'))
  document.getElementById('cs-barcode').value = 'UNIT001'
  document.getElementById('cs-scan-form').dispatchEvent(new document.defaultView.Event('submit', { bubbles: true, cancelable: true }))
  await new Promise((resolve) => setImmediate(resolve))
  await new Promise((resolve) => setImmediate(resolve))
  const rows = [...document.querySelectorAll('#cs-history-rows tr')]
  assert.strictEqual(rows.length, 2)
  assert.ok(rows[0].textContent.includes('出荷'))
  assert.ok(rows[1].textContent.includes('入荷'))

  rows[0].querySelector('[data-cancel-id]').click()
  await new Promise((resolve) => setImmediate(resolve))
  await new Promise((resolve) => setImmediate(resolve))
  assert.deepStrictEqual(page.confirms, ['この記録を取り消しますか？'])
  assert.strictEqual(document.querySelectorAll('#cs-history-rows tr').length, 1)
  assert.ok(document.getElementById('cs-history-rows').textContent.includes('入荷'))

  const missing = await openPage({ recordError: 'このバーコードは見つかりません。' })
  missing.document.querySelector('input[name="cs-direction"][value="入荷"]').checked = true
  missing.document.querySelector('input[name="cs-direction"][value="入荷"]').dispatchEvent(new missing.document.defaultView.Event('change'))
  missing.document.getElementById('cs-barcode').value = 'NONE'
  missing.document.getElementById('cs-scan-form').dispatchEvent(new missing.document.defaultView.Event('submit', { bubbles: true, cancelable: true }))
  await new Promise((resolve) => setImmediate(resolve))
  await new Promise((resolve) => setImmediate(resolve))
  assert.strictEqual(missing.document.getElementById('cs-message').textContent, 'このバーコードは見つかりません。')
  assert.strictEqual(missing.document.getElementById('cs-result').hidden, true)

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
