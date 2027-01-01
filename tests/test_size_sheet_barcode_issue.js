'use strict'
/**
 * サイズ表作成のまとめて発行ポップアップ（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const {JSDOM, VirtualConsole} = require('jsdom')

const ROOT = path.join(__dirname, '..')

function dummyUser(role) {
  return {
    id: role === 'owner' ? 1 : role === 'sales' ? 11 : role === 'floor2' ? 22 : 33,
    login: `${role}@example.test`,
    name: `${role}ダミー`,
    role,
    manage: 0,
    overview: 0,
    sales_manager: 0,
    mark_kintai: 0,
    must_change: 0,
    active: 1,
  }
}

function jsonResponse(window, body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    blob: async () => new window.Blob(['xlsx']),
  }
}

function previewFixture() {
  return {
    sheet: {id: 7, title: '本社サイズ表', customer: 'ダミー商事', site: '本社', products: ['胸当て', '白衣', '帽子']},
    customerId: 1,
    siteId: 'site-a',
    customers: [{id: 1, name: 'ダミー商事'}],
    sites: [{id: 'site-a', name: '本社', customerId: 1}],
    products: [
      {product: '胸当て', resolved: true},
      {product: '白衣', resolved: true},
      {product: '帽子', resolved: true},
    ],
    productChoices: [{id: 10, name: '胸当て', code: 'A01', sizes: ['M']}],
    rows: [{
      rowId: 'r2', department: '営業', managementNo: '002', name: '佐藤花子', employeeCode: 'E02',
      wearerKind: 'choice', uniforms: [{product: '胸当て', size: 'L', qty: 1, resolved: true}],
      barcodeCount: 1, issued: false, status: '未発行', canIssue: false, needsPersonChoice: true,
      skipReason: '着用者を選んでください。',
      candidates: [{id: 9, name: '佐藤花子', employeeCode: '002', staffCode: 'E02', department: '', siteName: '本社'}],
      fingerprint: 'fp2',
    }, {
      rowId: 'r1', department: '営業', managementNo: '001', name: '山田太郎', employeeCode: 'E01',
      wearerKind: 'new', uniforms: [
        {product: '胸当て', size: 'M', qty: 3, resolved: true},
        {product: '白衣', size: 'S', qty: 3, resolved: true},
        {product: '帽子', size: 'F', qty: 3, resolved: true},
      ],
      barcodeCount: 9, issued: false, status: '未発行', canIssue: true, needsPersonChoice: false, candidates: [],
      fingerprint: 'fp1',
    }, {
      rowId: 'r3', department: '営業', managementNo: '003', name: '鈴木一郎', employeeCode: 'E03',
      wearerKind: 'new', uniforms: [{product: '帽子', size: 'F', qty: 1, resolved: true}],
      barcodeCount: 1, issued: false, status: '未発行', canIssue: true, needsPersonChoice: false, candidates: [],
      fingerprint: 'fp3',
    }, {
      rowId: 'r4', department: '営業', managementNo: '004', name: '再発行太郎', employeeCode: 'E04',
      wearerKind: 'issued', uniforms: [
        {product: '胸当て', size: 'M', qty: 2, resolved: true, customerProductId: 10, productId: 1},
        {product: '白衣', size: 'S', qty: 1, resolved: true, customerProductId: 11, productId: 2},
      ],
      barcodeCount: 3, reissueBarcodeCount: 1, issued: false, contentChanged: true, status: '発行済みの後で内容が変わった',
      canIssue: true, needsPersonChoice: false, candidates: [], fingerprint: 'fp4',
    }],
    ready: true,
    canWrite: true,
  }
}

async function bootSizeSheet(role, fetchImpl) {
  const html = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8').replace(/<script[\s\S]*?<\/script>/g, '')
  const user = dummyUser(role)
  const virtualConsole = new VirtualConsole()
  const errors = []
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const calls = []
  const preview = previewFixture()
  const dom = new JSDOM(html, {
    url: 'http://127.0.0.1/?module=info&view=sizesheet',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.SHOW_TOP_MENU = false
      window.confirm = () => true
      window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
      window.HTMLDialogElement.prototype.close = function close() { this.open = false }
      window.fetch = async (url, opts) => {
        const pathName = String(url).replace(/^https?:\/\/[^/]+/, '')
        calls.push({path: pathName, method: (opts && opts.method) || 'GET', body: opts && opts.body})
        if (fetchImpl) {
          const custom = await fetchImpl(window, pathName, opts, user)
          if (custom) return custom
        }
        if (pathName === '/api/me') return jsonResponse(window, {user, show_top_menu: false})
        if (pathName === '/api/orders') return jsonResponse(window, [])
        if (pathName === '/api/assignees') return jsonResponse(window, [])
        if (pathName === '/api/size-sheets') {
          return jsonResponse(window, {sheets: [{id: 7, title: '本社サイズ表', customer: 'ダミー商事', site: '本社', rowCount: 1, updatedAt: '2027-01-01T00:00:00', updatedBy: 'owner'}]})
        }
        if (pathName === '/api/size-sheets/7') {
          return jsonResponse(window, {
            id: 7, title: '本社サイズ表', customer: 'ダミー商事', site: '本社',
            products: ['胸当て'], rows: [{rowId: 'r1', name: '山田', items: ['M'], qtys: ['1']}],
          })
        }
        if (pathName === '/api/size-sheets/save') {
          const body = JSON.parse(opts.body)
          return jsonResponse(window, Object.assign({id: 7, rows: body.rows || []}, body))
        }
        if (pathName === '/api/rental/catalog') return jsonResponse(window, {canWrite: true, customers: [{id: 1, name: 'ダミー商事'}], sites: []})
        if (pathName === '/api/size-sheet-barcode/preview') return jsonResponse(window, preview)
        if (pathName === '/api/size-sheet-barcode/issue') {
          return jsonResponse(window, {ok: true, issuedPeople: 1, issuedBarcodes: 9, units: [], succeeded: [], failed: null})
        }
        return jsonResponse(window, {error: 'unmocked ' + pathName}, 404)
      }
    },
  })
  const {window} = dom
  window.showCatalog = async () => {}
  for (const file of ['app.js', 'size-sheets.js', 'size-sheet-barcode-issue.js', 'account.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  for (let i = 0; i < 50; i++) {
    await new Promise((resolve) => setTimeout(resolve, 40))
    if (window.document.body.classList.contains('authenticated')) break
  }
  assert.ok(window.document.body.classList.contains('authenticated'), `${role} でログインできること: ${errors.join(' / ')}`)
  return {window, calls}
}

async function openSavedSheet(ctx) {
  const nav = ctx.window.document.getElementById('sizesheet-open')
  if (nav) nav.click()
  await new Promise((resolve) => setTimeout(resolve, 80))
  if (typeof ctx.window.loadSizeSheets === 'function') await ctx.window.loadSizeSheets()
  const list = ctx.window.document.getElementById('sslist')
  list.value = '7'
  await ctx.window.document.getElementById('sslist').onchange()
  await new Promise((resolve) => setTimeout(resolve, 50))
}

async function testSizeSheetSiteAndButton() {
  const owner = await bootSizeSheet('owner')
  await openSavedSheet(owner)
  assert.ok(owner.window.document.getElementById('sssite'), '拠点欄')
  assert.ok(owner.window.document.getElementById('sscustomer'), '顧客欄')
  assert.strictEqual(owner.window.document.getElementById('sssite').value, '本社')
  const btn = owner.window.document.getElementById('ssbarcode')
  assert.ok(btn)
  assert.strictEqual(btn.hidden, false)
  assert.strictEqual(btn.textContent, 'まとめて発行')

  const floor2 = await bootSizeSheet('floor2')
  await openSavedSheet(floor2)
  const floorBtn = floor2.window.document.getElementById('ssbarcode')
  assert.ok(floorBtn)
  assert.strictEqual(floorBtn.hidden, true)

  const sizeJs = fs.readFileSync(path.join(ROOT, 'size-sheets.js'), 'utf8')
  assert.ok(!sizeJs.includes("role==='warehouse'"))
}

async function testBatchPopup() {
  const rentalHtml = fs.readFileSync(path.join(ROOT, 'rental_management', 'index.html'), 'utf8')
  assert.ok(!rentalHtml.includes('size-sheet-barcode-issue.js'))
  assert.ok(!rentalHtml.includes('サイズ表から一括発行'))
  const {window, calls} = await bootSizeSheet('owner')
  await openSavedSheet({window, calls})
  window.document.getElementById('ssbarcode').click()
  for (let i = 0; i < 40; i++) {
    await new Promise((resolve) => setTimeout(resolve, 30))
    if (window.document.getElementById('ssb-rows') && window.document.getElementById('ssb-rows').textContent.includes('山田太郎')) break
  }
  const dlg = window.document.getElementById('ssb-batch-dialog')
  assert.ok(dlg, 'まとめて発行ポップアップ')
  assert.ok(dlg.open)
  const text = window.document.getElementById('ssb-rows').textContent
  assert.ok(text.includes('山田太郎'))
  assert.ok(text.includes('胸当て'))
  assert.ok(text.includes('未発行'))
  assert.ok(calls.some((c) => c.path === '/api/size-sheet-barcode/preview'))
  assert.ok(!calls.some((c) => c.path === '/api/size-sheet-barcode/sheets'))
  assert.ok(window.document.getElementById('ssb-pending').textContent.includes('佐藤花子'))
  assert.strictEqual(window.document.getElementById('ssb-pick-customer').hidden, true)
  assert.strictEqual(window.document.getElementById('ssb-count-preset').value, '10')
  window.document.getElementById('ssb-count-preset').value = 'custom'
  window.document.getElementById('ssb-count-custom').value = '1'
  window.document.getElementById('ssb-issue').click()
  await new Promise((resolve) => setTimeout(resolve, 50))
  const confirmText = window.document.getElementById('ssb-confirm-list').textContent
  assert.ok(confirmText.includes('山田太郎'))
  assert.ok(confirmText.includes('佐藤花子'))
  assert.ok(confirmText.includes('既存にする'))
  assert.ok(confirmText.includes('新規にする'))
  assert.ok(confirmText.includes('本社'))
  assert.ok(!confirmText.includes('鈴木一郎'))
  window.document.getElementById('ssb-confirm-run').click()
  await new Promise((resolve) => setTimeout(resolve, 50))
  const issueCall = calls.find((c) => c.path === '/api/size-sheet-barcode/issue')
  assert.ok(issueCall)
  const issueBody = JSON.parse(issueCall.body)
  assert.deepStrictEqual(issueBody.row_ids, ['r1'])
}

async function testReissueConfirmShowsAddedCount() {
  const {window} = await bootSizeSheet('owner')
  await openSavedSheet({window})
  window.document.getElementById('ssbarcode').click()
  for (let i = 0; i < 40; i++) {
    await new Promise((resolve) => setTimeout(resolve, 30))
    if (window.document.getElementById('ssb-rows') && window.document.getElementById('ssb-rows').textContent.includes('再発行太郎')) break
  }
  window.document.getElementById('ssb-count-preset').value = 'custom'
  window.document.getElementById('ssb-count-custom').value = '10'
  window.document.getElementById('ssb-issue').click()
  await new Promise((resolve) => setTimeout(resolve, 50))
  const row = window.document.querySelector('#ssb-confirm-list [data-row="r4"]')
  assert.ok(row, '再発行行')
  assert.ok(row.textContent.includes('1枚'))
  assert.ok(!row.textContent.includes('3枚'))
  assert.ok(window.document.getElementById('ssb-confirm-summary').textContent.includes('合計11枚'))
}

async function testFetchFailureShowsJapanese() {
  const {window} = await bootSizeSheet('owner', async (_window, pathName) => {
    if (pathName === '/api/rental/catalog' || pathName === '/api/size-sheet-barcode/preview') {
      throw new TypeError('Failed to fetch')
    }
    return null
  })
  await openSavedSheet({window})
  window.document.getElementById('ssbarcode').click()
  for (let i = 0; i < 40; i++) {
    await new Promise((resolve) => setTimeout(resolve, 30))
    const status = window.document.getElementById('ssb-status')
    if (status && status.textContent) break
  }
  const status = window.document.getElementById('ssb-status').textContent
  assert.ok(status.includes('サーバーに接続できませんでした'))
  assert.ok(!status.includes('Failed to fetch'))
}

;(async () => {
  const index = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
  assert.ok(index.includes('/size-sheets.js?v=20270101_ss_batch5'))
  assert.ok(index.includes('/size-sheet-barcode-issue.js?v=20270101_ss_batch5'))
  await testSizeSheetSiteAndButton()
  await testBatchPopup()
  await testReissueConfirmShowsAddedCount()
  await testFetchFailureShowsJapanese()
  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
