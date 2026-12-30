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
const DELETED_SRC = fs.readFileSync(path.join(ROOT, 'cleaning-sort-deleted-data.js'), 'utf8')
const INBOUND_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort.html'), 'utf8')
const OUTBOUND_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort-outbound.html'), 'utf8')
const FACTORY_HTML = fs.readFileSync(path.join(ROOT, 'factory-flags.html'), 'utf8')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const SWITCHER = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')
const DELETED_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort-deleted-data.html'), 'utf8')
const CSS = fs.readFileSync(path.join(ROOT, 'cleaning-sort.css'), 'utf8')
const NAV = ['入荷', '出荷', '工場フラグ', '返却済にする', 'バーコード削除', '削除したデータ', '納品書発行']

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
  const timeKey = kind === 'delete' ? 'deleted_at' : 'returned_at'
  let nextId = 1
  const remember = (barcode) => history.unshift({
    id: nextId++, barcode, customer_name: '顧客A', site_name: '拠点A', department: '', wearer_name: '', product_name: '白衣', size: 'M', undone: 0, [timeKey]: '2026-12-30 10:00:00',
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
    if (pathName === apiPath && !fetchOptions.method) {
      historySignals.push(fetchOptions.signal)
      return jsonResponse(200, { rows: history.slice() })
    }
    if (pathName === apiPath + '/undo' && fetchOptions.method === 'POST') {
      const body = JSON.parse(fetchOptions.body)
      const row = history.find((item) => Number(item.id) === Number(body.id))
      if (!row || row.undone) {
        return jsonResponse(400, { error: 'この記録は見つかりません。' })
      }
      if (options.later) {
        return jsonResponse(400, { error: 'この後に別の操作があるため取り消せません。' })
      }
      row.undone = 1
      return jsonResponse(200, { ok: true, id: body.id, barcode: row.barcode })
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
  window.eval(src)
  await waitForPage()
  return { window, document: window.document, calls, historySignals, history }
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
  assert.deepStrictEqual(navLabels(DELETED_HTML), NAV)
  assert.ok(!RETURNS_HTML.includes('まとめて抹消'))
  assert.ok(!DELETE_HTML.includes('まとめて抹消'))
  assert.ok(!RETURNS_SRC.includes('まとめて抹消'))
  assert.ok(!DELETE_SRC.includes('まとめて抹消'))
  assert.ok(RETURNS_HTML.includes('/cleaning-sort.css?v=20261231_scan_undo'))
  assert.ok(DELETE_HTML.includes('/cleaning-sort.css?v=20261231_scan_undo'))
  assert.ok(DELETED_HTML.includes('/cleaning-sort.css?v=20261231_scan_undo'))
  assert.ok(DELETED_HTML.includes('/cleaning-sort-deleted-data.js?v=20261230_table_fit'))
  assert.ok(RETURNS_HTML.includes('/cleaning-sort-returns.js?v=20261231_scan_undo'))
  assert.ok(DELETE_HTML.includes('/cleaning-sort-barcode-delete.js?v=20261231_scan_undo'))
  assert.ok(RETURNS_HTML.includes('30日を過ぎた記録は一覧から消え、取り消しもできなくなります。'))
  assert.ok(DELETE_HTML.includes('30日を過ぎた記録は一覧から消え、取り消しもできなくなります。'))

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
  assert.ok(fill.includes('body.cs-fill-page .cs-pane-side .ff-table-wrap{flex:0 1 auto;min-height:0;overflow-y:auto}'))
  assert.ok(fill.includes('.cs-fit-table thead th{position:sticky;top:0;'))
  assert.ok(CSS.includes('.cs-heading h1{margin:0 0 10px;font-size:18px;line-height:1.3;font-weight:600;letter-spacing:.02em}'))
  assert.ok(CSS.includes('.cs-main{flex:1;min-width:0;padding:16px 20px 32px}'))
  assert.ok(CSS.includes('body.cs-returns .cs-scan-card #cs-message,\nbody.cs-barcode-delete .cs-scan-card #cs-message{margin:8px 0 0;min-height:0}'))
  assert.ok(RETURNS_HTML.includes('class="cs-topbar"'))
  assert.ok(DELETE_HTML.includes('class="cs-topbar"'))
  assert.ok(DELETED_HTML.includes('class="cs-topbar"'))
  assert.ok(!RETURNS_HTML.includes('バーコードを読む'))
  assert.ok(!DELETE_HTML.includes('バーコードを読む'))
  assert.ok(!RETURNS_HTML.includes('class="cs-sidebar"'))
  assert.ok(!DELETE_HTML.includes('class="cs-sidebar"'))

  const returnsPage = await openPage('returns')
  const returnsDoc = returnsPage.document
  assert.strictEqual(returnsDoc.querySelector('h1').textContent, '返却済にする')
  assert.ok(returnsDoc.querySelector('.cs-topbar'))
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
  assert.deepStrictEqual([...returnsDoc.querySelectorAll('#cs-action-table th')].map((node) => node.textContent), ['バーコード', '顧客名', '拠点名', '部署名', '個人名', '商品名', 'サイズ', '返却日時', ''])
  assert.deepStrictEqual([...returnsDoc.querySelector('#cs-action-rows tr').children].map((node) => node.textContent), ['UNIT001', '顧客A', '拠点A', '—', '着用者なし', '白衣', 'M', '2026-12-30 10:00:00', '取り消す'])
  assert.strictEqual(returnsDoc.getElementById('cs-message').textContent, '返却済にしました。')
  assert.ok(returnsDoc.getElementById('cs-result').textContent.includes('UNIT001'))
  assert.ok(returnsDoc.getElementById('cs-result').textContent.includes('白衣'))
  returnsDoc.querySelector('#cs-action-rows [data-undo-id]').click()
  await waitForPage()
  assert.strictEqual(returnsDoc.querySelector('#cs-action-rows tr td:last-child').textContent, '取り消し済み')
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
  assert.deepStrictEqual([...deleteDoc.querySelectorAll('#cs-action-table th')].map((node) => node.textContent), ['バーコード', '顧客名', '拠点名', '部署名', '個人名', '商品名', 'サイズ', '削除日時', ''])
  assert.deepStrictEqual([...deleteDoc.querySelector('#cs-action-rows tr').children].map((node) => node.textContent), ['UNIT001', '顧客A', '拠点A', '—', '着用者なし', '白衣', 'M', '2026-12-30 10:00:00', '取り消す'])
  assert.strictEqual(deleteDoc.getElementById('cs-message').textContent, '削除の印を付けました。')
  assert.ok(deleteDoc.getElementById('cs-result').textContent.includes('UNIT001'))
  assert.ok(deleteDoc.getElementById('cs-result').textContent.includes('白衣'))
  deleteDoc.querySelector('#cs-action-rows [data-undo-id]').click()
  await waitForPage()
  assert.strictEqual(deleteDoc.querySelector('#cs-action-rows tr td:last-child').textContent, '取り消し済み')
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

  const deletedCalls = []
  const deletedDom = new JSDOM(DELETED_HTML, {
    url: 'http://127.0.0.1/cleaning-sort/deleted-data',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  deletedDom.window.fetch = async (href) => {
    const pathName = String(href)
    if (pathName === '/api/me') {
      return jsonResponse(200, { user: { name: '現場担当', role: 'floor', must_change: 0 } })
    }
    if (pathName.startsWith('/api/cleaning-sort/deleted-data')) {
      deletedCalls.push(pathName)
      const url = new URL(pathName, 'http://127.0.0.1')
      const month = url.searchParams.get('month') || '2026-12'
      const customerId = url.searchParams.get('customer_id') || ''
      const rows = [
        { barcode: 'UNIT001', customer_id: 1, customer_name: '顧客A', product_name: '白衣', size: 'M', inseam_cm: '76', discarded_on: '2026-12-10' },
        { barcode: 'UNITB01', customer_id: 2, customer_name: '顧客B', product_name: '白衣', size: 'L', inseam_cm: '88', discarded_on: '2026-12-11' },
        { barcode: 'UNITNOV', customer_id: 1, customer_name: '顧客A', product_name: '白衣', size: 'M', inseam_cm: '70', discarded_on: '2026-11-20' },
      ].filter((row) => row.discarded_on.startsWith(month) && (!customerId || String(row.customer_id) === customerId))
      return jsonResponse(200, {
        month,
        today: '2026-12-28',
        customers: [
          { id: 1, name: '顧客A' },
          { id: 2, name: '顧客B' },
        ],
        rows,
      })
    }
    throw new Error('unexpected ' + pathName)
  }
  deletedDom.window.eval(DELETED_SRC)
  await waitForPage()
  const deletedDoc = deletedDom.window.document
  assert.strictEqual(deletedDoc.querySelector('h1').textContent, '削除したデータ')
  assert.ok(deletedDoc.querySelector('.cs-topbar'))
  assert.strictEqual(deletedDoc.querySelector('.cs-sidebar'), null)
  assert.ok(deletedDoc.querySelector('.cs-pane-scan').contains(deletedDoc.getElementById('cs-deleted-month')))
  assert.ok(deletedDoc.querySelector('.cs-pane-side').contains(deletedDoc.getElementById('cs-deleted-rows')))
  assert.strictEqual(deletedDoc.querySelector('a.cs-nav-link[href="/cleaning-sort/deleted-data"]').getAttribute('aria-current'), 'page')
  assert.deepStrictEqual([...deletedDoc.querySelectorAll('a.cs-nav-link')].map((link) => link.textContent), NAV)
  const deletedNav = DELETED_HTML.slice(DELETED_HTML.indexOf('<nav class="cs-nav"'), DELETED_HTML.indexOf('</nav>'))
  assert.ok(deletedNav.indexOf('バーコード削除') < deletedNav.indexOf('削除したデータ'))
  assert.ok(deletedNav.indexOf('削除したデータ') < deletedNav.indexOf('納品書発行'))
  assert.deepStrictEqual([...deletedDoc.querySelectorAll('#cs-deleted-list-title')].map((node) => node.textContent), ['削除したデータ'])
  assert.deepStrictEqual([...deletedDoc.querySelectorAll('thead th')].map((node) => node.textContent), ['バーコード番号', '顧客名', '商品名', 'サイズ', '総丈', '廃棄日'])
  assert.strictEqual(deletedDoc.getElementById('cs-deleted-month').value, '2026-12')
  assert.strictEqual(deletedDoc.getElementById('cs-deleted-customer').value, '')
  assert.strictEqual(deletedDoc.getElementById('cs-deleted-customer').options[0].textContent, 'すべて')
  assert.strictEqual(deletedCalls[0], '/api/cleaning-sort/deleted-data')
  assert.deepStrictEqual([...deletedDoc.querySelectorAll('#cs-deleted-rows tr')].map((row) => row.children[0].textContent), ['UNIT001', 'UNITB01'])
  for (const table of deletedDoc.querySelectorAll('table')) {
    assert.ok(table.classList.contains('cs-fit-table'))
    for (const cell of table.querySelectorAll('th,td')) assert.strictEqual(cell.title, cell.textContent)
  }
  deletedDoc.getElementById('cs-deleted-month').value = '2026-11'
  deletedDoc.getElementById('cs-deleted-month').dispatchEvent(new deletedDom.window.Event('change', { bubbles: true }))
  await waitForPage()
  assert.ok(deletedCalls[deletedCalls.length - 1].includes('month=2026-11'))
  assert.deepStrictEqual([...deletedDoc.querySelectorAll('#cs-deleted-rows tr')].map((row) => row.children[0].textContent), ['UNITNOV'])
  deletedDoc.getElementById('cs-deleted-month').value = '2026-12'
  deletedDoc.getElementById('cs-deleted-customer').value = '2'
  deletedDoc.getElementById('cs-deleted-customer').dispatchEvent(new deletedDom.window.Event('change', { bubbles: true }))
  await waitForPage()
  assert.ok(deletedCalls[deletedCalls.length - 1].includes('customer_id=2'))
  assert.deepStrictEqual([...deletedDoc.querySelectorAll('#cs-deleted-rows tr')].map((row) => row.children[0].textContent), ['UNITB01'])
  assert.ok(deletedDoc.getElementById('cs-deleted-rows').textContent.includes('顧客B'))
  assert.ok(!deletedDoc.getElementById('cs-deleted-rows').textContent.includes('UNIT001'))

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
