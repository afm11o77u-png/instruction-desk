'use strict'
/**
 * 入出荷画面の jsdom テスト（ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const HTML = fs.readFileSync(path.join(ROOT, 'inbound-outbound.html'), 'utf8')
const SRC = fs.readFileSync(path.join(ROOT, 'inbound-outbound.js'), 'utf8')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const SWITCHER = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')
const CLEANING_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort.html'), 'utf8')
const CLEANING_JS = fs.readFileSync(path.join(ROOT, 'cleaning-sort.js'), 'utf8')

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

async function openPage(options = {}) {
  const history = options.history || []
  const records = []
  const matches = options.matches || []
  const confirms = []
  const calls = []
  let inboundCount = history.filter((row) => row.direction === '入荷' && !row.confirmed).length
  let outboundCount = history.filter((row) => row.direction === '出荷' && !row.confirmed).length
  const pending = []
  const dom = new JSDOM(HTML, {
    url: 'http://127.0.0.1/inbound-outbound',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  const { window } = dom
  window.fetch = async (url, init = {}) => {
    calls.push({ url, body: init.body ? JSON.parse(init.body) : null, at: Date.now() })
    if (url === '/api/me') {
      return jsonResponse(200, { user: { name: '現場担当', role: 'floor', must_change: 0 } })
    }
    if (url === '/api/inbound-outbound/history') {
      return jsonResponse(200, { rows: history.filter((row) => !row.confirmed) })
    }
    if (String(url).startsWith('/api/inbound-outbound/count')) {
      const direction = new URL(url, 'http://127.0.0.1').searchParams.get('direction')
      return jsonResponse(200, { count: direction === '出荷' ? outboundCount : inboundCount, direction })
    }
    if (url === '/api/inbound-outbound/match') {
      if (options.matchDelay) await delay(options.matchDelay)
      return jsonResponse(200, { rows: matches })
    }
    if (url === '/api/inbound-outbound/record') {
      const body = JSON.parse(init.body)
      if (options.recordDelay) await delay(options.recordDelay)
      if (options.recordError) {
        return jsonResponse(400, { error: options.recordError })
      }
      const duplicate = records.find((row) => row.barcode === body.barcode && row.direction === body.direction)
      if (duplicate) {
        return jsonResponse(200, Object.assign({}, duplicate, {
          duplicate: true,
          message: 'このバーコードは、同じ向きの未確定記録にすでにあります。',
          unconfirmed_count: body.direction === '出荷' ? outboundCount : inboundCount,
        }))
      }
      const row = {
        id: records.length + 1,
        barcode: body.barcode,
        direction: body.direction,
        recorded_at: '2026-12-27 10:00:0' + records.length,
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: body.barcode === 'WAIT001' ? '着用者なし' : '着用者A',
        product_name: '白衣',
        size: 'M',
        site_name: '札幌店',
        confirmed: false,
      }
      records.push(row)
      history.unshift(row)
      if (body.direction === '出荷') outboundCount += 1
      else inboundCount += 1
      const inboundBarcodes = history.filter((item) => item.direction === '入荷' && !item.confirmed).map((item) => item.barcode).sort()
      const outboundBarcodes = history.filter((item) => item.direction === '出荷' && !item.confirmed).map((item) => item.barcode).sort()
      const matched = inboundBarcodes.length > 0 && inboundBarcodes.join(',') === outboundBarcodes.join(',')
      matches.splice(0, matches.length, {
        customer_id: 1,
        customer_name: '顧客A',
        inbound_count: inboundBarcodes.length,
        outbound_count: outboundBarcodes.length,
        inbound_barcodes: inboundBarcodes,
        outbound_barcodes: outboundBarcodes,
        matched,
        can_confirm: matched,
      })
      return jsonResponse(200, Object.assign({}, row, {
        duplicate: false,
        unconfirmed_count: body.direction === '出荷' ? outboundCount : inboundCount,
      }))
    }
    if (url === '/api/inbound-outbound/confirm') {
      const body = JSON.parse(init.body)
      confirms.push(body)
      history.forEach((row) => { row.confirmed = true })
      inboundCount = 0
      outboundCount = 0
      matches.splice(0, matches.length)
      return jsonResponse(200, {
        ok: true,
        customer_id: body.customer_id,
        customer_name: '顧客A',
        delivery_date: '2026-12-27',
      })
    }
    throw new Error('unexpected ' + url)
  }
  window.eval(SRC)
  await delay(0)
  await delay(0)
  return { window, document: window.document, records, confirms, history, matches, calls, pending }
}

function choose(document, value) {
  document.querySelector('input[name="io-direction"][value="' + value + '"]').checked = true
  document.querySelector('input[name="io-direction"][value="' + value + '"]').dispatchEvent(new document.defaultView.Event('change'))
}

function scan(document, barcode) {
  document.getElementById('io-barcode').value = barcode
  document.getElementById('io-scan-form').dispatchEvent(new document.defaultView.Event('submit', { bubbles: true, cancelable: true }))
}

;(async () => {
  assert.ok(INDEX.includes('data-workspace="inbound"'))
  assert.ok(INDEX.includes('入出荷'))
  assert.ok(INDEX.indexOf('data-workspace="cleaning"') < INDEX.indexOf('data-workspace="inbound"'))
  assert.ok(SWITCHER.includes("['inbound','入出荷'"))
  assert.ok(SWITCHER.includes("'/inbound-outbound','06'"))
  assert.ok(SWITCHER.indexOf("['cleaning','クリーニング仕分け'") < SWITCHER.indexOf("['inbound','入出荷'"))
  assert.ok(!CLEANING_HTML.includes('入出荷'))
  assert.ok(!CLEANING_JS.includes('inbound-outbound'))
  assert.ok(HTML.indexOf('io-history-title') < HTML.indexOf('io-match-card'))

  const page = await openPage()
  const { document } = page
  assert.strictEqual(document.querySelector('[data-workspace-switch]').textContent, '業務を切り替える')
  assert.strictEqual(document.getElementById('io-barcode').disabled, true)
  choose(document, '入荷')
  assert.strictEqual(document.getElementById('io-barcode').disabled, false)
  scan(document, 'UNIT001')
  await delay(0)
  await delay(0)
  const result = document.getElementById('io-result').textContent
  assert.ok(result.includes('UNIT001'))
  assert.ok(result.includes('入荷'))
  assert.ok(result.includes('顧客A'))
  assert.ok(result.includes('着用者A'))
  assert.ok(result.includes('白衣'))
  assert.ok(result.includes('M'))
  assert.ok(result.includes('札幌店'))
  assert.ok(document.getElementById('io-count').textContent.includes('1点'))
  assert.ok(document.getElementById('io-history-rows').textContent.includes('UNIT001'))
  assert.strictEqual(document.getElementById('io-match-card').hidden, true)

  scan(document, 'UNIT001')
  await delay(0)
  await delay(0)
  assert.strictEqual(page.records.length, 1)
  assert.ok(document.getElementById('io-count').textContent.includes('1点'))

  choose(document, '出荷')
  await delay(0)
  await delay(0)
  assert.strictEqual(document.getElementById('io-match-card').hidden, false)
  scan(document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(0)
  assert.ok(document.getElementById('io-count').textContent.includes('1点'))
  const confirmButton = document.querySelector('[data-confirm-id="1"]')
  assert.ok(confirmButton)
  assert.strictEqual(confirmButton.disabled, false)
  confirmButton.click()
  await delay(0)
  await delay(0)
  await delay(0)
  assert.deepStrictEqual(page.confirms, [{ customer_id: 1 }])
  assert.ok(document.getElementById('io-confirm-result').textContent.includes('2026-12-27'))
  assert.ok(document.getElementById('io-confirm-result').textContent.includes('納品日'))

  const mismatch = await openPage({
    history: [
      { id: 1, barcode: 'UNIT001', direction: '入荷', recorded_at: '2026-12-22 10:00:00', customer_name: '顧客A', wearer_name: '着用者A', product_name: '白衣', size: 'M', site_name: '札幌店', confirmed: false },
      { id: 2, barcode: 'UNIT002', direction: '入荷', recorded_at: '2026-12-23 10:00:00', customer_name: '顧客A', wearer_name: '着用者B', product_name: '白衣', size: 'M', site_name: '札幌店', confirmed: false },
      { id: 3, barcode: 'UNIT001', direction: '出荷', recorded_at: '2026-12-24 10:00:00', customer_name: '顧客A', wearer_name: '着用者A', product_name: '白衣', size: 'M', site_name: '札幌店', confirmed: false },
    ],
    matches: [{
      customer_id: 1,
      customer_name: '顧客A',
      inbound_count: 2,
      outbound_count: 1,
      inbound_barcodes: ['UNIT001', 'UNIT002'],
      outbound_barcodes: ['UNIT001'],
      matched: false,
      can_confirm: false,
    }],
  })
  choose(mismatch.document, '出荷')
  await delay(0)
  await delay(0)
  const blocked = mismatch.document.querySelector('[data-confirm-id="1"]')
  assert.ok(blocked)
  assert.strictEqual(blocked.disabled, true)
  blocked.click()
  await delay(0)
  assert.deepStrictEqual(mismatch.confirms, [])

  const missing = await openPage({ recordError: 'このバーコードは見つかりません。' })
  choose(missing.document, '入荷')
  scan(missing.document, 'NONE')
  await delay(0)
  await delay(0)
  assert.strictEqual(missing.document.getElementById('io-message').textContent, 'このバーコードは見つかりません。')
  assert.strictEqual(missing.document.getElementById('io-result').hidden, true)

  const fast = await openPage({ recordDelay: 40, matchDelay: 80 })
  choose(fast.document, '出荷')
  const started = Date.now()
  scan(fast.document, 'UNIT001')
  assert.strictEqual(fast.document.getElementById('io-barcode').disabled, false)
  assert.strictEqual(fast.document.getElementById('io-barcode').value, '')
  scan(fast.document, 'UNIT002')
  assert.ok(Date.now() - started < 40)
  await delay(200)
  assert.strictEqual(fast.records.length, 2)
  const recordCalls = fast.calls.filter((item) => item.url === '/api/inbound-outbound/record')
  const matchCalls = fast.calls.filter((item) => item.url === '/api/inbound-outbound/match')
  assert.strictEqual(recordCalls.length, 2)
  assert.ok(matchCalls.length >= 1)
  assert.ok(recordCalls[1].at - recordCalls[0].at < 80)

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
