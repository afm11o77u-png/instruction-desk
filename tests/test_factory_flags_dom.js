'use strict'
/**
 * 工場フラグ画面の jsdom テスト（ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const HTML = fs.readFileSync(path.join(ROOT, 'factory-flags.html'), 'utf8')
const CSS = fs.readFileSync(path.join(ROOT, 'factory-flags.css'), 'utf8')
const SRC = fs.readFileSync(path.join(ROOT, 'factory-flags.js'), 'utf8')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const SWITCHER = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')
const FLOW = '履歴無し → 工場入荷 → 染み抜き → 染み抜き完了 → 修理中 → 修理完了または破損交換 → 客先'
const STATES = ['工場入荷', '染み抜き', '染み抜き完了', '修理中', '修理完了', '破損交換', '履歴無し', '客先']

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

async function openPage() {
  const flags = {}
  const listed = []
  const history = []
  const setCalls = []
  const lookupCalls = []
  const undoCalls = []
  let nextHistoryId = 1
  const dom = new JSDOM(HTML, {
    url: 'http://127.0.0.1/factory-flags',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  const { window } = dom
  window.fetch = async (url, options = {}) => {
    const href = String(url)
    if (href === '/api/me') {
      return jsonResponse(200, { user: { name: '現場担当', role: 'floor', must_change: 0 } })
    }
    if (href === '/api/factory-flags') {
      const rows = listed.slice().sort((left, right) => String(left.barcode).localeCompare(String(right.barcode)))
      return jsonResponse(200, { rows, history: history.slice(), states: STATES, flow: FLOW })
    }
    if (href === '/api/factory-flags/undo' && options.method === 'POST') {
      const body = JSON.parse(options.body)
      undoCalls.push(body)
      const row = history.find((item) => Number(item.id) === Number(body.id))
      if (!row || row.undone) {
        return jsonResponse(400, { error: 'この記録は見つかりません。' })
      }
      row.undone = 1
      flags[row.barcode] = '履歴無し'
      const index = listed.findIndex((item) => item.barcode === row.barcode)
      if (index >= 0) listed.splice(index, 1)
      return jsonResponse(200, { ok: true, id: body.id, barcode: row.barcode })
    }
    if (href.startsWith('/api/factory-flags/lookup')) {
      const barcode = decodeURIComponent(href.split('barcode=')[1] || '')
      lookupCalls.push(barcode)
      if (barcode === 'NO-SUCH') {
        return jsonResponse(400, { error: 'このバーコードは見つかりません。' })
      }
      return jsonResponse(200, {
        barcode,
        product_name: '会社表示の白衣',
        factory_flag: flags[barcode] || '履歴無し',
      })
    }
    if (href === '/api/factory-flags/set' && options.method === 'POST') {
      const body = JSON.parse(options.body)
      setCalls.push(body)
      flags[body.barcode] = body.status
      const row = dummyListRow(body.barcode, body.status)
      const index = listed.findIndex((item) => item.barcode === body.barcode)
      if (index >= 0) listed[index] = row
      else listed.push(row)
      history.unshift({
        id: nextHistoryId++,
        barcode: body.barcode,
        customer_name: row.customer_name,
        site_name: row.site_name,
        department: row.department,
        wearer_name: row.wearer_name,
        product_name: row.product_name,
        size: row.size,
        factory_flag: body.status,
        acted_at: '2026-12-30 10:00:00',
        undone: 0,
      })
      return jsonResponse(200, Object.assign({ ok: true }, row))
    }
    throw new Error('unexpected ' + href)
  }
  window.confirm = () => true
  window.eval(SRC)
  await waitForPage()
  return { window, document: window.document, flags, listed, history, setCalls, lookupCalls, undoCalls }
}

function dummyListRow(barcode, status) {
  if (barcode === 'UNIT002') {
    return {
      barcode,
      customer_name: '顧客B',
      site_name: '',
      department: '',
      wearer_name: '',
      product_name: '会社表示の白衣',
      size: '',
      factory_flag: status,
    }
  }
  return {
    barcode,
    customer_name: '顧客A',
    site_name: '札幌店',
    department: '製造',
    wearer_name: '着用者A',
    product_name: '会社表示の白衣',
    size: 'M',
    factory_flag: status,
  }
}

function listTable(document) {
  return document.querySelector('#ff-groups table')
}

function listHeaders(document) {
  return [...listTable(document).querySelectorAll('thead th')].map((node) => node.textContent)
}

function listRow(document, barcode) {
  return document.querySelector('#ff-list-table tr[data-barcode="' + barcode + '"]')
}

function listCells(document, barcode) {
  return [...listRow(document, barcode).querySelectorAll('td')].map((node) => node.textContent)
}

function scan(document, barcode) {
  document.getElementById('ff-barcode').value = barcode
  document.getElementById('ff-scan-form').dispatchEvent(new document.defaultView.Event('submit', { bubbles: true, cancelable: true }))
}

function selectedButton(document) {
  return document.querySelector('#ff-states button.is-current')
}

;(async () => {
  assert.ok(!INDEX.includes('data-workspace="factory"'))
  assert.ok(!INDEX.includes('06　工場フラグ'))
  assert.ok(INDEX.includes('data-workspace="cleaning"'))
  assert.ok(INDEX.includes('クリーニング仕分け'))
  assert.ok(!INDEX.includes('06　入出荷'))
  assert.ok(!INDEX.includes('>入出荷<'))
  assert.ok(!SWITCHER.includes("['factory','工場フラグ'"))
  assert.ok(!SWITCHER.includes("'/factory-flags','06'"))
  assert.ok(SWITCHER.includes("['cleaning','クリーニング仕分け'"))
  assert.ok(!SWITCHER.includes("['inbound','入出荷'"))
  assert.ok(HTML.includes(FLOW))
  assert.ok(HTML.includes('バーコード一覧'))
  assert.ok(!HTML.includes('状態ごとのバーコード'))
  assert.ok(HTML.includes('id="brandtitle">クリーニング仕分け'))
  assert.ok(HTML.includes('href="/cleaning-sort"'))
  assert.ok(HTML.includes('href="/cleaning-sort/outbound"'))
  assert.ok(HTML.includes('href="/factory-flags"'))
  const nav = HTML.slice(HTML.indexOf('<nav class="cs-nav"'), HTML.indexOf('</nav>'))
  assert.ok(nav.indexOf('入荷') < nav.indexOf('出荷'))
  assert.ok(nav.indexOf('出荷') < nav.indexOf('工場フラグ'))
  assert.ok(nav.indexOf('工場フラグ') < nav.indexOf('返却済にする'))
  assert.ok(nav.indexOf('返却済にする') < nav.indexOf('バーコード削除'))
  assert.ok(nav.indexOf('バーコード削除') < nav.indexOf('削除したデータ'))
  assert.ok(nav.indexOf('削除したデータ') < nav.indexOf('納品書発行'))
  assert.ok(HTML.indexOf('バーコードを読む') < HTML.indexOf('工場フラグを設定する'))
  assert.ok(HTML.indexOf('工場フラグを設定する') < HTML.indexOf('作業の流れ'))
  assert.ok(HTML.indexOf('作業の流れ') < HTML.indexOf('バーコード一覧'))
  assert.ok(HTML.includes('/factory-flags.js?v=20261231_scan_undo'))
  assert.ok(HTML.includes('/factory-flags.css?v=20261229_barcode_list'))
  assert.ok(HTML.includes('/cleaning-sort.css?v=20261231_scan_undo'))
  assert.ok(HTML.includes('30日を過ぎた記録は一覧から消え、取り消しもできなくなります。'))
  assert.ok(HTML.includes('class="cs-topbar"'))
  assert.ok(!HTML.includes('class="ff-sidebar"'))
  assert.ok(CSS.includes('.ff-heading h1{margin:0 0 10px;font-size:18px;line-height:1.3;letter-spacing:.02em;color:#2c2a27;font-weight:600}'))
  assert.ok(CSS.includes('.ff-main{flex:1;min-width:0}'))
  assert.ok(CSS.includes('#ff-message{margin:8px 0 0;min-height:0;white-space:pre-wrap}'))

  const page = await openPage()
  const { document } = page
  assert.strictEqual(document.querySelector('[data-workspace-switch]').textContent, '業務を切り替える')
  assert.strictEqual(document.getElementById('brandtitle').textContent, 'クリーニング仕分け')
  assert.ok(document.querySelector('.cs-topbar'))
  assert.strictEqual(document.querySelector('.ff-sidebar'), null)
  assert.ok(document.querySelector('.cs-topbar .brandlogo'))
  assert.ok(document.getElementById('cs-user-name'))
  assert.ok(document.querySelector('.cs-pane-scan').contains(document.getElementById('ff-barcode')))
  assert.ok(document.querySelector('.cs-pane-scan').contains(document.getElementById('ff-states')))
  assert.ok(document.querySelector('.cs-pane-scan').contains(document.getElementById('ff-flow')))
  assert.ok(document.querySelector('.cs-pane-side').contains(document.getElementById('ff-groups')))
  assert.strictEqual(document.querySelector('h1').textContent, '工場フラグ')
  assert.strictEqual(document.getElementById('ff-list-title').textContent, 'バーコード一覧')
  assert.deepStrictEqual([...document.querySelectorAll('a.cs-nav-link')].map((link) => link.textContent), ['入荷', '出荷', '工場フラグ', '返却済にする', 'バーコード削除', '削除したデータ', '納品書発行'])
  assert.strictEqual(document.querySelector('a.cs-nav-link[href="/factory-flags"]').getAttribute('aria-current'), 'page')
  assert.strictEqual(document.getElementById('ff-flow').textContent, FLOW)
  assert.strictEqual(document.getElementById('ff-flow').querySelector('button'), null)
  assert.strictEqual(document.querySelectorAll('#ff-states button').length, 8)
  STATES.forEach((status) => {
    const button = document.querySelector('#ff-states [data-factory-flag="' + status + '"]')
    assert.ok(button)
    assert.strictEqual(button.disabled, false)
  })
  assert.strictEqual(document.querySelectorAll('#ff-groups table').length, 1)
  assert.strictEqual(document.querySelectorAll('#ff-groups h3').length, 0)
  assert.strictEqual(document.querySelector('[data-factory-group]'), null)
  assert.deepStrictEqual(listHeaders(document), ['バーコード', '顧客名', '拠点名', '部署名', '個人名', '商品名', 'サイズ', '状態'])
  assert.strictEqual(selectedButton(document), null)
  assert.strictEqual(document.getElementById('ff-list-empty').hidden, false)
  assert.strictEqual(document.getElementById('ff-list-empty').textContent, '工場フラグの対象になったバーコードはありません。')

  scan(document, 'UNIT001')
  await waitForPage()
  assert.deepStrictEqual(page.lookupCalls, ['UNIT001'])
  assert.strictEqual(page.setCalls.length, 0)
  assert.strictEqual(page.flags.UNIT001, undefined)
  assert.strictEqual(document.getElementById('ff-result').hidden, false)
  assert.strictEqual(document.getElementById('ff-result-barcode').textContent, 'UNIT001')
  assert.strictEqual(document.getElementById('ff-result-product').textContent, '会社表示の白衣')
  assert.strictEqual(document.getElementById('ff-result-flag').textContent, '履歴無し')
  assert.strictEqual(document.getElementById('ff-message').textContent, '状態を選んでいません。')
  assert.notStrictEqual(document.getElementById('ff-message').textContent, '工場フラグを設定しました。')
  assert.ok(!document.getElementById('ff-result').textContent.includes('顧客A'))
  assert.strictEqual(document.getElementById('ff-list-empty').hidden, false)

  document.getElementById('ff-flow').click()
  await delay(0)
  assert.strictEqual(page.setCalls.length, 0)
  assert.strictEqual(document.getElementById('ff-result-flag').textContent, '履歴無し')

  document.querySelector('#ff-states [data-factory-flag="修理中"]').click()
  await delay(0)
  assert.strictEqual(page.setCalls.length, 0)
  assert.strictEqual(page.flags.UNIT001, undefined)
  assert.strictEqual(document.getElementById('ff-result-flag').textContent, '履歴無し')
  assert.strictEqual(selectedButton(document).dataset.factoryFlag, '修理中')

  scan(document, 'UNIT001')
  await waitForPage()
  assert.deepStrictEqual(page.setCalls, [{ barcode: 'UNIT001', status: '修理中' }])
  assert.strictEqual(page.flags.UNIT001, '修理中')
  assert.strictEqual(document.getElementById('ff-result-barcode').textContent, 'UNIT001')
  assert.strictEqual(document.getElementById('ff-result-flag').textContent, '修理中')
  assert.strictEqual(document.getElementById('ff-message').textContent, '工場フラグを設定しました。')
  assert.strictEqual(selectedButton(document).dataset.factoryFlag, '修理中')
  assert.strictEqual(document.querySelectorAll('#ff-groups table').length, 1)
  assert.deepStrictEqual(listCells(document, 'UNIT001'), ['UNIT001', '顧客A', '札幌店', '製造', '着用者A', '会社表示の白衣', 'M', '修理中'])
  assert.strictEqual(document.getElementById('ff-list-empty').hidden, true)
  for (const table of document.querySelectorAll('table')) {
    assert.ok(table.classList.contains('cs-fit-table'))
    for (const cell of table.querySelectorAll('th,td')) assert.strictEqual(cell.title, cell.textContent)
  }

  scan(document, 'UNIT002')
  await waitForPage()
  assert.deepStrictEqual(page.setCalls, [
    { barcode: 'UNIT001', status: '修理中' },
    { barcode: 'UNIT002', status: '修理中' },
  ])
  assert.strictEqual(page.flags.UNIT001, '修理中')
  assert.strictEqual(page.flags.UNIT002, '修理中')
  assert.strictEqual(document.getElementById('ff-result-barcode').textContent, 'UNIT002')
  assert.strictEqual(document.getElementById('ff-result-flag').textContent, '修理中')
  assert.strictEqual(document.getElementById('ff-message').textContent, '工場フラグを設定しました。')
  assert.strictEqual(selectedButton(document).dataset.factoryFlag, '修理中')
  assert.strictEqual(document.querySelectorAll('#ff-groups table').length, 1)
  assert.deepStrictEqual([...document.querySelectorAll('#ff-list-table tbody tr')].map((row) => row.dataset.barcode), ['UNIT001', 'UNIT002'])
  assert.deepStrictEqual(listCells(document, 'UNIT001'), ['UNIT001', '顧客A', '札幌店', '製造', '着用者A', '会社表示の白衣', 'M', '修理中'])
  assert.deepStrictEqual(listCells(document, 'UNIT002'), ['UNIT002', '顧客B', '—', '—', '着用者なし', '会社表示の白衣', '—', '修理中'])

  document.querySelector('#ff-states [data-factory-flag="染み抜き"]').click()
  await delay(0)
  assert.strictEqual(page.setCalls.length, 2)
  assert.strictEqual(page.flags.UNIT002, '修理中')
  assert.strictEqual(document.getElementById('ff-result-flag').textContent, '修理中')
  assert.strictEqual(selectedButton(document).dataset.factoryFlag, '染み抜き')

  scan(document, 'UNIT002')
  await waitForPage()
  assert.deepStrictEqual(page.setCalls[2], { barcode: 'UNIT002', status: '染み抜き' })
  assert.strictEqual(page.flags.UNIT002, '染み抜き')
  assert.strictEqual(document.getElementById('ff-result-flag').textContent, '染み抜き')
  assert.strictEqual(selectedButton(document).dataset.factoryFlag, '染み抜き')
  assert.strictEqual(document.querySelectorAll('#ff-groups table').length, 1)
  assert.deepStrictEqual(listCells(document, 'UNIT001'), ['UNIT001', '顧客A', '札幌店', '製造', '着用者A', '会社表示の白衣', 'M', '修理中'])
  assert.deepStrictEqual(listCells(document, 'UNIT002'), ['UNIT002', '顧客B', '—', '—', '着用者なし', '会社表示の白衣', '—', '染み抜き'])

  const beforeMissing = Object.assign({}, page.flags)
  const setCount = page.setCalls.length
  scan(document, 'NO-SUCH')
  await waitForPage()
  assert.strictEqual(document.getElementById('ff-message').textContent, 'このバーコードは見つかりません。')
  assert.strictEqual(page.setCalls.length, setCount)
  assert.deepStrictEqual(page.flags, beforeMissing)
  assert.strictEqual(selectedButton(document).dataset.factoryFlag, '染み抜き')
  assert.strictEqual(document.querySelectorAll('#ff-list-table tbody tr').length, 2)
  assert.ok(!document.getElementById('ff-result').textContent.includes('顧客A'))
  assert.strictEqual(document.getElementById('ff-history-title').textContent, '設定した工場フラグ')
  assert.ok(document.querySelector('.cs-undo-note').textContent.includes('30日を過ぎた記録は一覧から消え、取り消しもできなくなります。'))
  assert.strictEqual(document.querySelectorAll('#ff-history-rows tr').length, 3)
  assert.strictEqual(document.querySelector('#ff-history-rows tr td:last-child').textContent, '取り消す')
  document.querySelector('#ff-history-rows [data-undo-id]').click()
  await waitForPage()
  assert.strictEqual(page.undoCalls.length, 1)
  assert.strictEqual(document.querySelector('#ff-history-rows tr td:last-child').textContent, '取り消し済み')
  assert.strictEqual(document.querySelector('#ff-history-rows tr:first-child [data-undo-id]'), null)

  assert.ok(HTML.includes('/view-as.css?v=20261230_nav_cache'))
  assert.ok(HTML.includes('/view-as-banner.js?v=20261230_nav_cache'))

  let abortCalls = 0
  let listStarted = false
  let listSignal = null
  const abortDom = new JSDOM(HTML, {
    url: 'http://127.0.0.1/factory-flags',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  const abortWindow = abortDom.window
  const OriginalAbort = abortWindow.AbortController
  abortWindow.AbortController = class extends OriginalAbort {
    abort() {
      abortCalls += 1
      return super.abort()
    }
  }
  abortWindow.fetch = async (url, options = {}) => {
    const href = String(url)
    if (href === '/api/me') {
      return jsonResponse(200, { user: { name: '現場担当', role: 'floor', must_change: 0 } })
    }
    if (href === '/api/factory-flags') {
      listStarted = true
      listSignal = options.signal || null
      await new Promise((resolve, reject) => {
        if (options.signal) {
          if (options.signal.aborted) {
            const err = new Error('aborted')
            err.name = 'AbortError'
            reject(err)
            return
          }
          options.signal.addEventListener('abort', () => {
            const err = new Error('aborted')
            err.name = 'AbortError'
            reject(err)
          })
        }
      })
      return jsonResponse(200, { rows: [], states: STATES, flow: FLOW })
    }
    throw new Error('unexpected ' + href)
  }
  abortWindow.eval(SRC)
  for (let i = 0; i < 30 && !listStarted; i += 1) await delay(10)
  assert.ok(listStarted)
  assert.ok(listSignal)
  abortWindow.dispatchEvent(new abortWindow.Event('pagehide'))
  await delay(20)
  assert.ok(abortCalls >= 1)
  assert.strictEqual(listSignal.aborted, true)

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
