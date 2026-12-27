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
  const confirmations = options.confirmations || []
  const matchCalls = []
  const recordCalls = []
  let matchHold = options.holdMatch
  const customers = options.customers || []
  const counts = {
    unconfirmed_inbound: history.filter((row) => row.direction === '入荷').length,
    unconfirmed_outbound: history.filter((row) => row.direction === '出荷').length,
  }
  const catalog = options.catalog || {
    UNIT001: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者A', product_name: '白衣', size: 'M', site_name: '札幌店' },
    UNIT002: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者B', product_name: '白衣', size: 'M', site_name: '札幌店' },
    WAIT001: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者なし', product_name: '白衣', size: 'M', site_name: '' },
  }
  const dom = new JSDOM(HTML, {
    url: 'http://127.0.0.1/inbound-outbound',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  const { window } = dom
  window.fetch = async (url, init = {}) => {
    if (url === '/api/me') {
      return jsonResponse(200, { user: { name: '現場担当', role: 'floor', must_change: 0 } })
    }
    if (url === '/api/inbound-outbound/history') {
      return jsonResponse(200, { rows: history.slice(), ...counts })
    }
    if (url === '/api/inbound-outbound/confirmations') {
      return jsonResponse(200, { rows: confirmations.slice() })
    }
    if (url === '/api/inbound-outbound/match') {
      matchCalls.push(Date.now())
      if (matchHold) await matchHold
      const grouped = {}
      history.forEach((row) => {
        const key = String(row.customer_id)
        grouped[key] = grouped[key] || {
          customer_id: row.customer_id,
          customer_name: row.customer_name,
          inbound: [],
          outbound: [],
        }
        if (row.direction === '入荷') grouped[key].inbound.push(row.barcode)
        else grouped[key].outbound.push(row.barcode)
      })
      const list = Object.values(grouped).map((row) => {
        const inbound = row.inbound.slice().sort()
        const outbound = row.outbound.slice().sort()
        return {
          customer_id: row.customer_id,
          customer_name: row.customer_name,
          inbound_count: inbound.length,
          outbound_count: outbound.length,
          inbound_barcodes: inbound,
          outbound_barcodes: outbound,
          matched: inbound.length > 0 && inbound.join('\0') === outbound.join('\0'),
        }
      })
      return jsonResponse(200, { customers: customers.length ? customers : list })
    }
    if (url === '/api/inbound-outbound/record') {
      const body = JSON.parse(init.body)
      recordCalls.push(body)
      if (options.recordDelay) await delay(options.recordDelay)
      if (options.recordError) {
        return jsonResponse(400, { error: options.recordError })
      }
      const found = catalog[body.barcode]
      if (!found) {
        return jsonResponse(400, { error: 'このバーコードは見つかりません。' })
      }
      const existing = history.find((row) => row.barcode === body.barcode && row.direction === body.direction)
      if (existing) {
        return jsonResponse(200, { ...existing, stored: false, duplicate: true, ...counts })
      }
      const row = {
        id: records.length + history.length + 1,
        barcode: body.barcode,
        direction: body.direction,
        recorded_at: '2026-12-27 10:00:0' + records.length,
        customer_id: found.customer_id,
        customer_name: found.customer_name,
        wearer_name: found.wearer_name,
        product_name: found.product_name,
        size: found.size,
        site_name: found.site_name,
        confirmed: false,
      }
      records.push(row)
      history.unshift(row)
      if (body.direction === '入荷') counts.unconfirmed_inbound += 1
      else counts.unconfirmed_outbound += 1
      return jsonResponse(200, { ...row, stored: true, duplicate: false, ...counts })
    }
    if (url === '/api/inbound-outbound/confirm') {
      const body = JSON.parse(init.body)
      const inbound = history.filter((row) => row.customer_id === body.customer_id && row.direction === '入荷').map((row) => row.barcode).sort()
      const outbound = history.filter((row) => row.customer_id === body.customer_id && row.direction === '出荷').map((row) => row.barcode).sort()
      if (!(inbound.length && inbound.join('\0') === outbound.join('\0'))) {
        return jsonResponse(400, { error: '点数とバーコードの中身が一致していないため、確定できません。' })
      }
      const confirmation = {
        id: confirmations.length + 1,
        customer_id: body.customer_id,
        customer_name: '顧客A',
        delivery_date: '2026-12-27',
        confirmed_at: '2026-12-27 18:00:00',
        inbound_count: inbound.length,
        outbound_count: outbound.length,
      }
      confirmations.unshift(confirmation)
      for (let i = history.length - 1; i >= 0; i -= 1) {
        if (history[i].customer_id === body.customer_id) history.splice(i, 1)
      }
      counts.unconfirmed_inbound = history.filter((row) => row.direction === '入荷').length
      counts.unconfirmed_outbound = history.filter((row) => row.direction === '出荷').length
      return jsonResponse(200, { ok: true, confirmation, rows: history.slice(), ...counts })
    }
    throw new Error('unexpected ' + url)
  }
  window.eval(SRC)
  await delay(0)
  await delay(0)
  await delay(0)
  return { window, document: window.document, records, recordCalls, matchCalls, history, confirmations, counts }
}

function choose(document, value) {
  const input = document.querySelector('input[name="io-direction"][value="' + value + '"]')
  input.checked = true
  input.dispatchEvent(new document.defaultView.Event('change'))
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
  assert.ok(CLEANING_HTML.includes('クリーニング仕分け'))
  assert.ok(CLEANING_JS.includes('/api/cleaning-sort/record'))
  assert.ok(!CLEANING_JS.includes('inbound-outbound'))

  const page = await openPage()
  const { document } = page
  assert.strictEqual(document.querySelector('[data-workspace-switch]').textContent, '業務を切り替える')
  assert.strictEqual(document.getElementById('io-barcode').disabled, true)
  choose(document, '入荷')
  assert.strictEqual(document.getElementById('io-barcode').disabled, false)
  assert.ok(document.getElementById('io-count').textContent.includes('未確定の入荷: 0点'))
  scan(document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  const result = document.getElementById('io-result').textContent
  assert.ok(result.includes('UNIT001'))
  assert.ok(result.includes('入荷'))
  assert.ok(result.includes('顧客A'))
  assert.ok(result.includes('着用者A'))
  assert.ok(result.includes('白衣'))
  assert.ok(result.includes('M'))
  assert.ok(result.includes('札幌店'))
  assert.ok(document.getElementById('io-count').textContent.includes('未確定の入荷: 1点'))
  assert.ok(document.getElementById('io-history-rows').textContent.includes('UNIT001'))
  assert.ok(document.getElementById('io-history-rows').textContent.includes('入荷'))

  scan(document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(document.getElementById('io-count').textContent.includes('未確定の入荷: 2点'))

  choose(document, '出荷')
  assert.ok(document.getElementById('io-count').textContent.includes('未確定の出荷: 0点'))
  scan(document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(document.getElementById('io-count').textContent.includes('未確定の出荷: 1点'))
  const mismatchButton = document.querySelector('[data-confirm-id="1"]')
  assert.ok(mismatchButton)
  assert.strictEqual(mismatchButton.disabled, true)
  assert.ok(document.getElementById('io-match-rows').textContent.includes('不一致'))

  scan(document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  const matchButton = document.querySelector('[data-confirm-id="1"]')
  assert.ok(matchButton)
  assert.strictEqual(matchButton.disabled, false)
  assert.ok(document.getElementById('io-match-rows').textContent.includes('一致'))
  matchButton.click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(document.getElementById('io-confirm-rows').textContent.includes('2026-12-27'))
  assert.ok(document.getElementById('io-match-message').textContent.includes('納品日'))
  assert.strictEqual(document.querySelectorAll('#io-history-rows tr').length, 0)

  const missing = await openPage({ recordError: 'このバーコードは見つかりません。' })
  choose(missing.document, '入荷')
  scan(missing.document, 'NONE')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(missing.document.getElementById('io-message').textContent, 'このバーコードは見つかりません。')
  assert.strictEqual(missing.document.getElementById('io-result').hidden, true)

  let releaseMatch
  const held = new Promise((resolve) => { releaseMatch = resolve })
  const fast = await openPage({ holdMatch: held, recordDelay: 30 })
  choose(fast.document, '入荷')
  scan(fast.document, 'UNIT001')
  assert.strictEqual(fast.document.getElementById('io-barcode').value, '')
  assert.strictEqual(fast.document.getElementById('io-barcode').disabled, false)
  scan(fast.document, 'UNIT002')
  assert.strictEqual(fast.document.getElementById('io-barcode').value, '')
  await delay(80)
  assert.strictEqual(fast.recordCalls.length, 2)
  assert.ok(fast.document.getElementById('io-count').textContent.includes('未確定の入荷: 2点'))
  assert.ok(fast.document.getElementById('io-history-rows').textContent.includes('UNIT001'))
  assert.ok(fast.document.getElementById('io-history-rows').textContent.includes('UNIT002'))
  releaseMatch()
  await delay(20)

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
