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
const HISTORY_SRC = fs.readFileSync(path.join(ROOT, 'cleaning-sort-action-history.js'), 'utf8')
const INBOUND_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort.html'), 'utf8')
const OUTBOUND_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort-outbound.html'), 'utf8')
const FACTORY_HTML = fs.readFileSync(path.join(ROOT, 'factory-flags.html'), 'utf8')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const SWITCHER = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')
const CSS = fs.readFileSync(path.join(ROOT, 'cleaning-sort.css'), 'utf8')
const NAV = ['入荷', '出荷', '工場フラグ', '返却済にする', 'バーコード削除', '納品書発行']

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

async function openPage(kind, options = {}) {
  const html = kind === 'delete' ? DELETE_HTML : RETURNS_HTML
  const src = kind === 'delete' ? DELETE_SRC : RETURNS_SRC
  const url = kind === 'delete' ? 'http://127.0.0.1/cleaning-sort/barcode-delete' : 'http://127.0.0.1/cleaning-sort/returns'
  const apiPath = kind === 'delete' ? '/api/cleaning-sort/barcode-delete' : '/api/cleaning-sort/returns'
  const calls = []
  const seen = new Set()
  const returned = new Set()
  const history = []
  const historySignals = []
  const historyCalls = []
  const timeKey = kind === 'delete' ? 'deleted_at' : 'returned_at'
  const remember = (barcode) => history.unshift({
    id: history.length + 1,
    barcode,
    customer_id: barcode === 'UNITB01' ? 2 : 1,
    customer_name: barcode === 'UNITB01' ? '顧客B' : '顧客A',
    site_name: '拠点A',
    department: '',
    wearer_name: '',
    product_name: '白衣',
    size: 'M',
    inseam_cm: '76',
    discarded_on: '2026-12-10',
    can_undo: true,
    undone: false,
    [timeKey]: barcode === 'UNITNOV' ? '2026-11-20 10:00:00' : '2026-12-30 10:00:00',
  })
  const dom = new JSDOM(html, {
    url,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  const { window } = dom
  window.fetch = async (href, fetchOptions = {}) => {
    const pathName = String(href)
    if (pathName === '/api/me') {
      return jsonResponse(200, { user: { name: '現場担当', role: 'floor', must_change: 0 } })
    }
    if (pathName.startsWith(apiPath) && !pathName.includes('/undo') && !fetchOptions.method) {
      historySignals.push(fetchOptions.signal)
      historyCalls.push(pathName)
      const url = new URL(pathName, 'http://127.0.0.1')
      const from = url.searchParams.get('from') || ''
      const to = url.searchParams.get('to') || ''
      const customerId = url.searchParams.get('customer_id') || ''
      const offset = Number(url.searchParams.get('offset') || 0)
      let rows = history.slice()
      if (from) rows = rows.filter((row) => String(row[timeKey]).slice(0, 10) >= from)
      if (to) rows = rows.filter((row) => String(row[timeKey]).slice(0, 10) <= to)
      if (customerId) rows = rows.filter((row) => String(row.customer_id) === customerId)
      const page = rows.slice(offset, offset + 200)
      return jsonResponse(200, { rows: page, has_more: rows.length > offset + 200 })
    }
    if (pathName === '/api/cleaning-sort/customers') {
      return jsonResponse(200, { customers: [{ id: 1, name: '顧客A' }, { id: 2, name: '顧客B' }] })
    }
    if (pathName === apiPath + '/undo' && fetchOptions.method === 'POST') {
      return jsonResponse(200, { ok: true })
    }
    if (pathName === apiPath && fetchOptions.method === 'POST') {
      const body = JSON.parse(fetchOptions.body)
      calls.push(body)
      if (options.delay) await delay(options.delay)
      if (body.barcode === 'NO-SUCH') {
        return jsonResponse(400, { error: 'このバーコードは見つかりません。' })
      }
      if (kind === 'delete') {
        if (seen.has(body.barcode)) {
          return jsonResponse(400, { error: 'すでに削除済みです' })
        }
        seen.add(body.barcode)
        remember(body.barcode)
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
      remember(body.barcode)
      return jsonResponse(200, {
        ok: true,
        message: '返却済にしました。',
        barcode: body.barcode,
        product_name: '白衣',
      })
    }
    throw new Error('unexpected ' + pathName)
  }
  window.confirm = () => true
  window.eval(HISTORY_SRC)
  window.eval(src)
  await waitForPage()
  return { window, document: window.document, calls, historySignals, historyCalls, history, remember }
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
  assert.ok(RETURNS_HTML.includes('/cleaning-sort.css?v=20270102_unconfirmed_outbound'))
  assert.ok(DELETE_HTML.includes('/cleaning-sort.css?v=20270102_unconfirmed_outbound'))
  assert.ok(!RETURNS_HTML.includes('id="brandtitle"'))
  assert.ok(!DELETE_HTML.includes('id="brandtitle"'))
  assert.ok(RETURNS_HTML.indexOf('data-workspace-switch') < RETURNS_HTML.indexOf('<nav class="cs-nav"'))
  assert.ok(DELETE_HTML.indexOf('data-workspace-switch') < DELETE_HTML.indexOf('<nav class="cs-nav"'))
  assert.ok(!RETURNS_HTML.includes('削除したデータ'))
  assert.ok(!DELETE_HTML.includes('削除したデータ'))
  assert.ok(!fs.existsSync(path.join(ROOT, 'cleaning-sort-deleted-data.html')))
  assert.ok(!fs.existsSync(path.join(ROOT, 'cleaning-sort-deleted-data.js')))
  assert.ok(RETURNS_HTML.includes('/cleaning-sort-returns.js?v=20261231_pending_site'))
  assert.ok(DELETE_HTML.includes('/cleaning-sort-barcode-delete.js?v=20261231_pending_site'))
  assert.ok(RETURNS_HTML.includes('/cleaning-sort-action-history.js?v=20261231_scan_history'))
  assert.ok(DELETE_HTML.includes('/cleaning-sort-action-history.js?v=20261231_scan_history'))

  const splitColumns = (html) => {
    const dom = new JSDOM(html)
    const style = dom.window.document.createElement('style')
    style.textContent = CSS
    dom.window.document.head.append(style)
    const columns = dom.window.getComputedStyle(dom.window.document.querySelector('.cs-split')).gridTemplateColumns
    dom.window.close()
    return columns
  }
  assert.strictEqual(splitColumns(INBOUND_HTML), 'minmax(240px,1fr) minmax(0,3fr)')
  const outboundColumns = splitColumns(OUTBOUND_HTML)
  assert.strictEqual(outboundColumns, 'minmax(280px,1fr) minmax(0,2fr)')
  for (const html of [FACTORY_HTML, RETURNS_HTML, DELETE_HTML]) {
    assert.match(html, /<body class="[^"]*\bcs-fill-page\b/)
    assert.strictEqual(splitColumns(html), outboundColumns)
  }
  assert.ok(CSS.includes('body.cs-fill-page .cs-split,\nbody.cs-outbound .cs-split{grid-template-columns:minmax(280px,1fr) minmax(0,2fr)}'))
  assert.ok(CSS.includes('body.cs-fill-page .cs-split,\n  body.cs-inbound .cs-split,\n  body.cs-outbound .cs-split{grid-template-columns:1fr}'))
  const fillStart = CSS.indexOf('@media(min-width:801px){')
  const fill = CSS.slice(fillStart, CSS.indexOf('@media(max-width:800px){'))
  assert.ok(fillStart >= 0)
  assert.ok(fill.includes('body.cs-fill-page .cs-split{flex:1 1 0;min-height:0;grid-template-rows:minmax(0,1fr)}'))
  assert.ok(fill.includes('body.cs-fill-page .cs-pane-scan{min-height:0;overflow-y:auto}'))
  assert.ok(fill.includes('body.cs-fill-page .cs-pane-side .cs-table-wrap{flex:0 1 auto;min-height:0;overflow-y:auto}'))
  assert.ok(fill.includes('.cs-fit-table thead th{position:sticky;top:0;'))
  assert.ok(CSS.includes('.cs-heading h1{margin:0 0 10px;font-size:18px;line-height:1.3;font-weight:600;letter-spacing:.02em}'))
  assert.ok(CSS.includes('.cs-main{flex:1;min-width:0;padding:16px 20px 32px}'))
  assert.ok(CSS.includes('body.cs-returns .cs-scan-card #cs-message,\nbody.cs-barcode-delete .cs-scan-card #cs-message{margin:8px 0 0;min-height:0}'))
  assert.ok(RETURNS_HTML.includes('class="cs-topbar"'))
  assert.ok(DELETE_HTML.includes('class="cs-topbar"'))
  assert.ok(!RETURNS_HTML.includes('バーコードを読む'))
  assert.ok(!DELETE_HTML.includes('バーコードを読む'))
  assert.ok(!RETURNS_HTML.includes('class="cs-sidebar"'))
  assert.ok(!DELETE_HTML.includes('class="cs-sidebar"'))

  const returnsPage = await openPage('returns')
  const returnsDoc = returnsPage.document
  assert.strictEqual(returnsDoc.querySelector('h1').textContent, '返却済にする')
  assert.ok(returnsDoc.querySelector('.cs-topbar'))
  assert.strictEqual(returnsDoc.getElementById('brandtitle'), null)
  assert.strictEqual(returnsDoc.querySelector('.cs-topbar').firstElementChild, returnsDoc.querySelector('[data-workspace-switch]'))
  assert.strictEqual(returnsDoc.querySelector('.cs-sidebar'), null)
  assert.strictEqual(returnsDoc.querySelector('[data-workspace-switch]').textContent, '業務を切り替える')
  assert.ok(returnsDoc.querySelector('.cs-topbar .brandlogo'))
  assert.ok(returnsDoc.querySelector('.cs-pane-scan').contains(returnsDoc.getElementById('cs-barcode')))
  assert.strictEqual(returnsDoc.querySelector('a.cs-nav-link[href="/cleaning-sort/returns"]').getAttribute('aria-current'), 'page')
  assert.deepStrictEqual([...returnsDoc.querySelectorAll('a.cs-nav-link')].map((link) => link.textContent), NAV)
  assert.strictEqual(returnsDoc.querySelector('.cs-pane-side #cs-action-title').textContent, '返却済にしたバーコード')
  assert.strictEqual(returnsDoc.getElementById('cs-action-wrap').hidden, true)
  assert.strictEqual(returnsDoc.getElementById('cs-action-empty').hidden, false)
  assert.strictEqual(returnsDoc.getElementById('cs-action-empty').textContent, 'まだありません。')
  scan(returnsDoc, 'UNIT001')
  await waitForPage()
  assert.strictEqual(returnsPage.calls[0].barcode, 'UNIT001')
  assert.ok(returnsDoc.getElementById('cs-action-table').classList.contains('cs-fit-table'))
  assert.deepStrictEqual([...returnsDoc.querySelectorAll('#cs-action-table th')].map((node) => node.textContent), ['バーコード', '顧客名', '拠点名', '部署名', '個人名', '商品名', 'サイズ', '返却日時', '取り消し'])
  assert.deepStrictEqual([...returnsDoc.querySelector('#cs-action-rows tr').children].map((node) => node.textContent), ['UNIT001', '顧客A', '拠点A', '—', '着用者なし', '白衣', 'M', '2026-12-30 10:00:00', '取り消す'])
  assert.strictEqual(returnsDoc.getElementById('cs-message').textContent, '返却済にしました。')
  assert.ok(returnsDoc.getElementById('cs-result').textContent.includes('UNIT001'))
  assert.ok(returnsDoc.getElementById('cs-result').textContent.includes('白衣'))
  scan(returnsDoc, 'UNIT002')
  await waitForPage()
  assert.strictEqual(returnsPage.calls[1].barcode, 'UNIT002')
  assert.strictEqual(returnsDoc.querySelector('#cs-action-rows td').textContent, 'UNIT002')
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
  assert.ok(deleteDoc.querySelector('.cs-topbar'))
  assert.strictEqual(deleteDoc.getElementById('brandtitle'), null)
  assert.strictEqual(deleteDoc.querySelector('.cs-topbar').firstElementChild, deleteDoc.querySelector('[data-workspace-switch]'))
  assert.strictEqual(deleteDoc.querySelector('.cs-sidebar'), null)
  assert.ok(deleteDoc.querySelector('.cs-pane-scan').contains(deleteDoc.getElementById('cs-barcode')))
  assert.strictEqual(deleteDoc.querySelector('a.cs-nav-link[href="/cleaning-sort/barcode-delete"]').getAttribute('aria-current'), 'page')
  assert.deepStrictEqual([...deleteDoc.querySelectorAll('a.cs-nav-link')].map((link) => link.textContent), NAV)
  assert.strictEqual(deleteDoc.querySelector('.cs-pane-side #cs-action-title').textContent, '削除の印を付けたバーコード')
  assert.strictEqual(deleteDoc.getElementById('cs-action-wrap').hidden, true)
  assert.strictEqual(deleteDoc.getElementById('cs-action-empty').textContent, 'まだありません。')
  scan(deleteDoc, 'UNIT001')
  await waitForPage()
  assert.strictEqual(deletePage.calls[0].barcode, 'UNIT001')
  assert.ok(deleteDoc.getElementById('cs-action-table').classList.contains('cs-fit-table'))
  assert.deepStrictEqual([...deleteDoc.querySelectorAll('#cs-action-table th')].map((node) => node.textContent), ['バーコード番号', '顧客名', '拠点名', '部署名', '個人名', '商品名', 'サイズ', '総丈', '廃棄日', '削除日時', '取り消し'])
  assert.deepStrictEqual([...deleteDoc.querySelector('#cs-action-rows tr').children].map((node) => node.textContent), ['UNIT001', '顧客A', '拠点A', '—', '着用者なし', '白衣', 'M', '76', '2026-12-10', '2026-12-30 10:00:00', '取り消す'])
  assert.strictEqual(deleteDoc.getElementById('cs-message').textContent, '削除の印を付けました。')
  assert.ok(deleteDoc.getElementById('cs-result').textContent.includes('UNIT001'))
  assert.ok(deleteDoc.getElementById('cs-result').textContent.includes('白衣'))
  scan(deleteDoc, 'UNIT002')
  await waitForPage()
  assert.strictEqual(deletePage.calls[1].barcode, 'UNIT002')
  assert.strictEqual(deleteDoc.querySelector('#cs-action-rows td').textContent, 'UNIT002')
  scan(deleteDoc, 'UNIT001')
  await waitForPage()
  assert.strictEqual(deleteDoc.getElementById('cs-message').textContent, 'すでに削除済みです')
  scan(deleteDoc, 'NO-SUCH')
  await waitForPage()
  assert.strictEqual(deleteDoc.getElementById('cs-message').textContent, 'このバーコードは見つかりません。')

  for (const page of [returnsPage, deletePage]) {
    assert.ok(page.historySignals.length >= 3)
    page.window.dispatchEvent(new page.window.Event('pagehide'))
    assert.ok(page.historySignals.every((signal) => signal && signal.aborted))
  }

  const returnsAfterError = await openPage('returns', { delay: 30 })
  scan(returnsAfterError.document, 'RETURNED1')
  assert.strictEqual(returnsAfterError.document.getElementById('cs-barcode').value, '')
  await delay(50)
  assert.strictEqual(returnsAfterError.document.getElementById('cs-message').textContent, 'すでに返却済です')
  assert.strictEqual(returnsAfterError.document.getElementById('cs-barcode').value, '')
  scan(returnsAfterError.document, 'UNIT010')
  assert.strictEqual(returnsAfterError.document.getElementById('cs-barcode').value, '')
  await delay(50)
  assert.deepStrictEqual(returnsAfterError.calls.map((row) => row.barcode), ['RETURNED1', 'UNIT010'])
  assert.strictEqual(returnsAfterError.document.getElementById('cs-message').textContent, '返却済にしました。')

  const returnsQueued = await openPage('returns', { delay: 40 })
  scan(returnsQueued.document, 'UNIT011')
  assert.strictEqual(returnsQueued.document.getElementById('cs-barcode').value, '')
  scan(returnsQueued.document, 'UNIT012')
  assert.strictEqual(returnsQueued.document.getElementById('cs-barcode').value, '')
  await delay(120)
  assert.deepStrictEqual(returnsQueued.calls.map((row) => row.barcode), ['UNIT011', 'UNIT012'])
  assert.ok(!returnsQueued.calls.some((row) => String(row.barcode).includes('UNIT011UNIT012')))
  assert.strictEqual(returnsQueued.document.getElementById('cs-message').textContent, '返却済にしました。')
  assert.ok(returnsQueued.document.getElementById('cs-result').textContent.includes('UNIT012'))

  const deleteAfterError = await openPage('delete', { delay: 30 })
  scan(deleteAfterError.document, 'UNIT020')
  await delay(50)
  scan(deleteAfterError.document, 'UNIT020')
  assert.strictEqual(deleteAfterError.document.getElementById('cs-barcode').value, '')
  await delay(50)
  assert.strictEqual(deleteAfterError.document.getElementById('cs-message').textContent, 'すでに削除済みです')
  assert.strictEqual(deleteAfterError.document.getElementById('cs-barcode').value, '')
  scan(deleteAfterError.document, 'UNIT021')
  assert.strictEqual(deleteAfterError.document.getElementById('cs-barcode').value, '')
  await delay(50)
  assert.deepStrictEqual(deleteAfterError.calls.map((row) => row.barcode), ['UNIT020', 'UNIT020', 'UNIT021'])
  assert.strictEqual(deleteAfterError.document.getElementById('cs-message').textContent, '削除の印を付けました。')

  const deleteQueued = await openPage('delete', { delay: 40 })
  scan(deleteQueued.document, 'UNIT031')
  assert.strictEqual(deleteQueued.document.getElementById('cs-barcode').value, '')
  scan(deleteQueued.document, 'UNIT032')
  assert.strictEqual(deleteQueued.document.getElementById('cs-barcode').value, '')
  await delay(120)
  assert.deepStrictEqual(deleteQueued.calls.map((row) => row.barcode), ['UNIT031', 'UNIT032'])
  assert.ok(!deleteQueued.calls.some((row) => String(row.barcode).includes('UNIT031UNIT032')))
  assert.strictEqual(deleteQueued.document.getElementById('cs-message').textContent, '削除の印を付けました。')
  assert.ok(deleteQueued.document.getElementById('cs-result').textContent.includes('UNIT032'))

  const filterPage = await openPage('delete')
  filterPage.remember('UNIT001')
  filterPage.remember('UNITB01')
  filterPage.remember('UNITNOV')
  filterPage.document.getElementById('cs-history-from').value = '2026-12-01'
  filterPage.document.getElementById('cs-history-from').dispatchEvent(new filterPage.window.Event('change', { bubbles: true }))
  await waitForPage()
  assert.ok(filterPage.historyCalls[filterPage.historyCalls.length - 1].includes('from=2026-12-01'))
  filterPage.document.getElementById('cs-history-from').value = ''
  filterPage.document.getElementById('cs-history-to').value = '2026-11-30'
  filterPage.document.getElementById('cs-history-to').dispatchEvent(new filterPage.window.Event('change', { bubbles: true }))
  await waitForPage()
  assert.ok(filterPage.historyCalls[filterPage.historyCalls.length - 1].includes('to=2026-11-30'))
  assert.deepStrictEqual([...filterPage.document.querySelectorAll('#cs-action-rows tr td:first-child')].map((node) => node.textContent), ['UNITNOV'])
  filterPage.document.getElementById('cs-history-to').value = ''
  filterPage.document.getElementById('cs-history-customer-pick').click()
  await waitForPage()
  const customerButtons = [...filterPage.document.querySelectorAll('#cs-customer-list [data-pick-customer-id]')]
  assert.strictEqual(customerButtons[0].textContent, 'すべて')
  customerButtons.find((button) => button.getAttribute('data-pick-customer-id') === '2').click()
  await waitForPage()
  assert.ok(filterPage.historyCalls[filterPage.historyCalls.length - 1].includes('customer_id=2'))
  assert.deepStrictEqual([...filterPage.document.querySelectorAll('#cs-action-rows tr td:first-child')].map((node) => node.textContent), ['UNITB01'])
  filterPage.document.getElementById('cs-history-customer-clear').click()
  await waitForPage()
  assert.ok(!filterPage.historyCalls[filterPage.historyCalls.length - 1].includes('customer_id='))
  assert.strictEqual(filterPage.document.querySelectorAll('#cs-action-rows tr').length, 3)

  const morePage = await openPage('returns')
  for (let i = 0; i < 201; i += 1) morePage.remember('PAGE' + String(i).padStart(3, '0'))
  morePage.document.getElementById('cs-history-from').dispatchEvent(new morePage.window.Event('change', { bubbles: true }))
  await waitForPage()
  assert.strictEqual(morePage.document.querySelectorAll('#cs-action-rows tr').length, 200)
  assert.strictEqual(morePage.document.getElementById('cs-history-more').hidden, false)
  morePage.document.getElementById('cs-history-more').click()
  await waitForPage()
  assert.ok(morePage.historyCalls[morePage.historyCalls.length - 1].includes('offset=200'))
  assert.strictEqual(morePage.document.querySelectorAll('#cs-action-rows tr').length, 201)
  assert.strictEqual(morePage.document.getElementById('cs-history-more').hidden, true)

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
