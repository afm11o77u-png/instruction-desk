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

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function openPage(options = {}) {
  const history = options.history || []
  const records = []
  const cancelled = []
  const confirms = []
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
    UNIT001: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者A', product_name: '白衣', size: 'M', site_name: '札幌店', category: 'レンタル' },
    UNIT002: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者B', product_name: '白衣', size: 'M', site_name: '札幌店', category: 'レンタル' },
    UNIT004: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者E', product_name: '白衣', size: 'M', site_name: '札幌店', category: 'レンタル' },
    UNIT003: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者C', product_name: '白衣', size: 'M', site_name: '札幌店', category: 'リース' },
    UNITB01: { customer_id: 2, customer_name: '顧客B', wearer_name: '着用者D', product_name: '白衣', size: 'M', site_name: '函館店', category: 'レンタル' },
    WAIT001: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者なし', product_name: '白衣', size: 'M', site_name: '', category: '' },
  }
  const group = {
    group_inbound: false,
    group_customer_id: null,
    group_customer_name: '',
    group_category: '',
  }
  const groupCalls = []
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
      return jsonResponse(200, { rows: history.filter((row) => !cancelled.includes(row.id)), ...counts })
    }
    if (url === '/api/cleaning-sort/group-inbound' && (!init.method || init.method === 'GET')) {
      return jsonResponse(200, { ...group })
    }
    if (url === '/api/cleaning-sort/group-inbound') {
      const body = JSON.parse(init.body)
      groupCalls.push(body)
      if (body.action === 'start') {
        group.group_inbound = true
        group.group_customer_id = null
        group.group_customer_name = ''
        group.group_category = ''
        return jsonResponse(200, { ...group })
      }
      if (body.action === 'clear') {
        group.group_inbound = false
        group.group_customer_id = null
        group.group_customer_name = ''
        group.group_category = ''
        return jsonResponse(200, { ...group })
      }
      return jsonResponse(400, { error: 'グループ入荷の操作を確認してください。' })
    }
    if (url === '/api/cleaning-sort/confirmations') {
      return jsonResponse(200, { rows: confirmations.slice() })
    }
    if (url === '/api/cleaning-sort/match') {
      matchCalls.push(Date.now())
      if (matchHold) await matchHold
      const grouped = {}
      history.filter((row) => !cancelled.includes(row.id)).forEach((row) => {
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
    if (url === '/api/cleaning-sort/record') {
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
      if (body.direction === '入荷' && group.group_inbound) {
        if (!found.customer_id || !found.category) {
          return jsonResponse(400, { error: '現在読み込み中のグループの商品ではありません' })
        }
        if (group.group_customer_id != null && (found.customer_id !== group.group_customer_id || found.category !== group.group_category)) {
          return jsonResponse(400, { error: '現在読み込み中のグループの商品ではありません' })
        }
      }
      const existing = history.find((row) => row.barcode === body.barcode && row.direction === body.direction && !cancelled.includes(row.id))
      if (existing) {
        return jsonResponse(200, { ...existing, stored: false, duplicate: true, ...counts, ...group })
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
      if (body.direction === '入荷' && group.group_inbound && group.group_customer_id == null && found.customer_id && found.category) {
        group.group_customer_id = found.customer_id
        group.group_customer_name = found.customer_name
        group.group_category = found.category
      }
      return jsonResponse(200, { ...row, stored: true, duplicate: false, ...counts, ...group })
    }
    if (url === '/api/cleaning-sort/cancel') {
      const body = JSON.parse(init.body)
      cancelled.push(body.id)
      const row = history.find((item) => item.id === body.id)
      if (row && row.direction === '入荷') counts.unconfirmed_inbound -= 1
      if (row && row.direction === '出荷') counts.unconfirmed_outbound -= 1
      return jsonResponse(200, { ok: true, id: body.id, ...counts })
    }
    if (url === '/api/cleaning-sort/confirm') {
      const body = JSON.parse(init.body)
      const open = history.filter((row) => !cancelled.includes(row.id))
      const inbound = open.filter((row) => row.customer_id === body.customer_id && row.direction === '入荷').map((row) => row.barcode).sort()
      const outbound = open.filter((row) => row.customer_id === body.customer_id && row.direction === '出荷').map((row) => row.barcode).sort()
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
        if (history[i].customer_id === body.customer_id && !cancelled.includes(history[i].id)) history.splice(i, 1)
      }
      counts.unconfirmed_inbound = history.filter((row) => row.direction === '入荷' && !cancelled.includes(row.id)).length
      counts.unconfirmed_outbound = history.filter((row) => row.direction === '出荷' && !cancelled.includes(row.id)).length
      return jsonResponse(200, { ok: true, confirmation, rows: history.filter((row) => !cancelled.includes(row.id)), ...counts })
    }
    throw new Error('unexpected ' + url)
  }
  window.eval(SRC)
  await delay(0)
  await delay(0)
  await delay(0)
  return { window, document: window.document, records, cancelled, confirms, recordCalls, matchCalls, history, confirmations, counts, group, groupCalls }
}

function choose(document, value) {
  const input = document.querySelector('input[name="cs-direction"][value="' + value + '"]')
  input.checked = true
  input.dispatchEvent(new document.defaultView.Event('change'))
}

function scan(document, barcode) {
  document.getElementById('cs-barcode').value = barcode
  document.getElementById('cs-scan-form').dispatchEvent(new document.defaultView.Event('submit', { bubbles: true, cancelable: true }))
}

;(async () => {
  assert.ok(INDEX.includes('data-workspace="cleaning"'))
  assert.ok(INDEX.includes('クリーニング仕分け'))
  assert.ok(!INDEX.includes('data-workspace="inbound"'))
  assert.ok(!INDEX.includes('入出荷を開く'))
  assert.ok(INDEX.indexOf('data-workspace="mark"') < INDEX.indexOf('data-workspace="cleaning"'))
  assert.ok(SWITCHER.includes("['cleaning','クリーニング仕分け'"))
  assert.ok(SWITCHER.includes("'/cleaning-sort','05'"))
  assert.ok(!SWITCHER.includes("['inbound','入出荷'"))
  assert.ok(!SWITCHER.includes('/inbound-outbound'))
  assert.ok(HTML.indexOf('記録した履歴') < HTML.indexOf('同じ顧客の未確定分を突き合わせて確定する'))
  assert.ok(HTML.indexOf('同じ顧客の未確定分を突き合わせて確定する') < HTML.indexOf('確定したまとまり'))

  const page = await openPage()
  const { document } = page
  assert.strictEqual(document.querySelector('[data-workspace-switch]').textContent, '業務を切り替える')
  assert.strictEqual(document.getElementById('cs-barcode').disabled, true)
  choose(document, '入荷')
  assert.strictEqual(document.getElementById('cs-barcode').disabled, false)
  assert.ok(document.getElementById('cs-count').textContent.includes('未確定の入荷: 0点'))
  scan(document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  const result = document.getElementById('cs-result').textContent
  assert.ok(result.includes('UNIT001'))
  assert.ok(result.includes('入荷'))
  assert.ok(result.includes('顧客A'))
  assert.ok(result.includes('着用者A'))
  assert.ok(result.includes('白衣'))
  assert.ok(result.includes('M'))
  assert.ok(result.includes('札幌店'))
  assert.ok(document.getElementById('cs-count').textContent.includes('未確定の入荷: 1点'))
  assert.ok(document.getElementById('cs-history-rows').textContent.includes('UNIT001'))
  assert.ok(document.getElementById('cs-history-rows').textContent.includes('入荷'))

  scan(document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(document.getElementById('cs-count').textContent.includes('未確定の入荷: 1点'))
  assert.strictEqual(document.querySelectorAll('#cs-history-rows tr').length, 1)

  scan(document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(document.getElementById('cs-count').textContent.includes('未確定の入荷: 2点'))

  choose(document, '出荷')
  assert.ok(document.getElementById('cs-count').textContent.includes('未確定の出荷: 0点'))
  scan(document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(document.getElementById('cs-count').textContent.includes('未確定の出荷: 1点'))
  const mismatchButton = document.querySelector('[data-confirm-id="1"]')
  assert.ok(mismatchButton)
  assert.strictEqual(mismatchButton.disabled, true)
  assert.ok(document.getElementById('cs-match-rows').textContent.includes('不一致'))

  const historyRows = [...document.querySelectorAll('#cs-history-rows tr')]
  historyRows[0].querySelector('[data-cancel-id]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.deepStrictEqual(page.confirms, ['この記録を取り消しますか？'])
  assert.ok(document.getElementById('cs-count').textContent.includes('未確定の出荷: 0点'))

  scan(document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  scan(document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  const matchButton = document.querySelector('[data-confirm-id="1"]')
  assert.ok(matchButton)
  assert.strictEqual(matchButton.disabled, false)
  assert.ok(document.getElementById('cs-match-rows').textContent.includes('一致'))
  matchButton.click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(document.getElementById('cs-confirm-rows').textContent.includes('2026-12-27'))
  assert.ok(document.getElementById('cs-match-message').textContent.includes('納品日'))
  assert.strictEqual(document.querySelectorAll('#cs-history-rows tr').length, 0)

  const missing = await openPage({ recordError: 'このバーコードは見つかりません。' })
  choose(missing.document, '入荷')
  scan(missing.document, 'NONE')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(missing.document.getElementById('cs-message').textContent, 'このバーコードは見つかりません。')
  assert.strictEqual(missing.document.getElementById('cs-result').hidden, true)

  let releaseMatch
  const held = new Promise((resolve) => { releaseMatch = resolve })
  const fast = await openPage({ holdMatch: held, recordDelay: 30 })
  choose(fast.document, '入荷')
  scan(fast.document, 'UNIT001')
  assert.strictEqual(fast.document.getElementById('cs-barcode').value, '')
  assert.strictEqual(fast.document.getElementById('cs-barcode').disabled, false)
  scan(fast.document, 'UNIT002')
  assert.strictEqual(fast.document.getElementById('cs-barcode').value, '')
  await delay(80)
  assert.strictEqual(fast.recordCalls.length, 2)
  assert.ok(fast.document.getElementById('cs-count').textContent.includes('未確定の入荷: 2点'))
  assert.ok(fast.document.getElementById('cs-history-rows').textContent.includes('UNIT001'))
  assert.ok(fast.document.getElementById('cs-history-rows').textContent.includes('UNIT002'))
  releaseMatch()
  await delay(20)

  const duplicates = await openPage({
    history: [
      {
        id: 11,
        barcode: 'UNIT001',
        direction: '入荷',
        recorded_at: '2026-12-01 10:00:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者A',
        product_name: '白衣',
        size: 'M',
        site_name: '札幌店',
        confirmed: false,
      },
      {
        id: 12,
        barcode: 'UNIT001',
        direction: '入荷',
        recorded_at: '2026-12-01 10:00:01',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者A',
        product_name: '白衣',
        size: 'M',
        site_name: '札幌店',
        confirmed: false,
      },
    ],
  })
  const duplicateButtons = [...duplicates.document.querySelectorAll('#cs-history-rows [data-cancel-id]')]
  assert.strictEqual(duplicateButtons.length, 2)
  assert.deepStrictEqual(duplicateButtons.map((button) => button.dataset.cancelId).sort(), ['11', '12'])
  assert.ok(duplicates.document.getElementById('cs-history-rows').textContent.includes('UNIT001'))
  duplicateButtons.find((button) => button.dataset.cancelId === '12').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.deepStrictEqual(duplicates.confirms, ['この記録を取り消しますか？'])
  assert.deepStrictEqual(duplicates.cancelled, [12])
  const remainingCancel = [...duplicates.document.querySelectorAll('#cs-history-rows [data-cancel-id]')]
  assert.strictEqual(remainingCancel.length, 1)
  assert.strictEqual(remainingCancel[0].dataset.cancelId, '11')

  const grouped = await openPage()
  choose(grouped.document, '入荷')
  assert.strictEqual(grouped.document.getElementById('cs-group-start').hidden, false)
  assert.strictEqual(grouped.document.getElementById('cs-group-clear').hidden, true)
  scan(grouped.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  scan(grouped.document, 'UNITB01')
  await delay(0)
  await delay(0)
  await delay(20)
  scan(grouped.document, 'UNIT003')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(grouped.document.getElementById('cs-count').textContent.includes('未確定の入荷: 3点'))
  assert.ok(grouped.document.getElementById('cs-history-rows').textContent.includes('UNITB01'))
  assert.ok(grouped.document.getElementById('cs-history-rows').textContent.includes('UNIT003'))

  grouped.document.getElementById('cs-group-start').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.deepStrictEqual(grouped.groupCalls[0], { action: 'start' })
  assert.strictEqual(grouped.document.getElementById('cs-group-start').hidden, true)
  assert.strictEqual(grouped.document.getElementById('cs-group-clear').hidden, false)
  assert.strictEqual(grouped.document.getElementById('cs-group').hidden, true)
  scan(grouped.document, 'NONE')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(grouped.document.getElementById('cs-message').textContent, 'このバーコードは見つかりません。')
  assert.strictEqual(grouped.document.getElementById('cs-group').hidden, true)
  scan(grouped.document, 'WAIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(grouped.document.getElementById('cs-message').textContent, '現在読み込み中のグループの商品ではありません')
  assert.strictEqual(grouped.document.getElementById('cs-group').hidden, true)
  scan(grouped.document, 'UNIT004')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(grouped.document.getElementById('cs-group').hidden, false)
  assert.ok(grouped.document.getElementById('cs-group').textContent.includes('顧客A'))
  assert.ok(grouped.document.getElementById('cs-group').textContent.includes('レンタル'))
  assert.ok(!grouped.document.getElementById('cs-group').textContent.includes('説明'))

  const fresh = await openPage()
  choose(fresh.document, '入荷')
  fresh.document.getElementById('cs-group-start').click()
  await delay(0)
  await delay(0)
  await delay(20)
  scan(fresh.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(fresh.document.getElementById('cs-group').hidden, false)
  assert.ok(fresh.document.getElementById('cs-group').textContent.includes('顧客A'))
  assert.ok(fresh.document.getElementById('cs-group').textContent.includes('レンタル'))
  scan(fresh.document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(fresh.document.getElementById('cs-count').textContent.includes('未確定の入荷: 2点'))
  scan(fresh.document, 'UNITB01')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(fresh.document.getElementById('cs-message').textContent, '現在読み込み中のグループの商品ではありません')
  assert.ok(fresh.document.getElementById('cs-count').textContent.includes('未確定の入荷: 2点'))
  scan(fresh.document, 'UNIT003')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(fresh.document.getElementById('cs-message').textContent, '現在読み込み中のグループの商品ではありません')
  assert.ok(!fresh.document.getElementById('cs-history-rows').textContent.includes('UNITB01'))
  assert.ok(!fresh.document.getElementById('cs-history-rows').textContent.includes('UNIT003'))
  choose(fresh.document, '出荷')
  scan(fresh.document, 'UNITB01')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(fresh.document.getElementById('cs-count').textContent.includes('未確定の出荷: 1点'))
  assert.ok(fresh.document.getElementById('cs-history-rows').textContent.includes('UNITB01'))
  fresh.document.getElementById('cs-group-clear').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.deepStrictEqual(fresh.groupCalls[fresh.groupCalls.length - 1], { action: 'clear' })
  assert.strictEqual(fresh.document.getElementById('cs-group-start').hidden, false)
  assert.strictEqual(fresh.document.getElementById('cs-group').hidden, true)
  choose(fresh.document, '入荷')
  scan(fresh.document, 'UNITB01')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(fresh.document.getElementById('cs-history-rows').textContent.includes('UNITB01'))
  fresh.document.getElementById('cs-group-start').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(fresh.document.getElementById('cs-group').hidden, true)
  scan(fresh.document, 'UNIT003')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(fresh.document.getElementById('cs-group').textContent.includes('顧客A'))
  assert.ok(fresh.document.getElementById('cs-group').textContent.includes('リース'))

  const queued = await openPage({ recordDelay: 30 })
  choose(queued.document, '入荷')
  queued.document.getElementById('cs-group-start').click()
  await delay(0)
  await delay(0)
  await delay(20)
  scan(queued.document, 'UNIT001')
  assert.strictEqual(queued.document.getElementById('cs-barcode').value, '')
  assert.strictEqual(queued.document.getElementById('cs-barcode').disabled, false)
  scan(queued.document, 'UNIT002')
  assert.strictEqual(queued.document.getElementById('cs-barcode').disabled, false)
  await delay(90)
  assert.strictEqual(queued.recordCalls.length, 2)
  assert.ok(queued.document.getElementById('cs-count').textContent.includes('未確定の入荷: 2点'))

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
