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
const OUTBOUND_HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort-outbound.html'), 'utf8')
const SRC = fs.readFileSync(path.join(ROOT, 'cleaning-sort.js'), 'utf8')
const CSS = fs.readFileSync(path.join(ROOT, 'cleaning-sort.css'), 'utf8')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const SWITCHER = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')
const SCOPE_NOTE = '顧客を選んでから、必要なら拠点、部署の順に選びます。選んだところまでが範囲になります。'
const OLD_SCOPE_NOTE = '顧客まで・拠点まで・部署までを押してから、一覧で選ぶかバーコードを読むと、その範囲に設定されます。'

function assertScopeNote(document) {
  const note = document.getElementById('cs-scope-note')
  assert.ok(note)
  assert.strictEqual(document.getElementById('cs-scope-levels'), null)
  assert.strictEqual(note.textContent, SCOPE_NOTE)
  assert.strictEqual(note.hidden, false)
}

function historyItems(document) {
  return [...document.querySelectorAll('#cs-history-rows .cs-history-item')]
}

function historyHeadLabels(document) {
  return [...document.querySelectorAll('#cs-history-rows .cs-history-head th')].map((cell) => cell.textContent)
}

function historyCellTexts(item) {
  return [...item.querySelectorAll('td')].map((cell) => cell.textContent)
}

function inboundDateOf(rows, barcode) {
  const inbound = (rows || []).find((row) => row.barcode === barcode && row.direction === '入荷')
  return inbound ? String(inbound.recorded_at || '').slice(0, 10) : ''
}

function withHistoryFields(row, rows) {
  const copy = { ...row }
  if (copy.direction === '出荷' && !copy.inbound_date) copy.inbound_date = inboundDateOf(rows, copy.barcode)
  return copy
}

function assertTopbar(document) {
  const topbar = document.querySelector('.cs-topbar')
  assert.ok(topbar)
  assert.strictEqual(document.querySelector('.cs-sidebar'), null)
  assert.strictEqual(document.getElementById('brandtitle'), null)
  const nav = topbar.querySelector('nav.cs-nav')
  assert.ok(nav)
  const switcher = topbar.querySelector('[data-workspace-switch]')
  const user = document.getElementById('cs-user-name')
  const logo = topbar.querySelector('.brandlogo')
  assert.ok(switcher)
  assert.strictEqual(switcher.textContent, '業務を切り替える')
  assert.ok(user)
  assert.ok(logo)
  assert.strictEqual(logo.getAttribute('src'), '/logo.jpg')
  const following = document.defaultView.Node.DOCUMENT_POSITION_FOLLOWING
  assert.strictEqual(topbar.firstElementChild, switcher)
  assert.ok(switcher.compareDocumentPosition(nav) & following)
  assert.ok(nav.compareDocumentPosition(user) & following)
  assert.ok(user.compareDocumentPosition(logo) & following)
  assert.ok(topbar.contains(user))
}

function assertScanLayout(document, dateLabel) {
  assert.strictEqual(document.querySelector('h1'), null)
  assert.strictEqual(document.querySelector('.cs-heading'), null)
  assert.strictEqual(document.querySelector('.cs-eyebrow'), null)
  assert.strictEqual(document.getElementById('cs-scan-title'), null)
  assert.strictEqual(document.getElementById('cs-direction-mark'), null)
  assert.ok(!document.body.textContent.includes('バーコードを記録する'))
  const barcode = document.getElementById('cs-barcode')
  assert.ok(barcode)
  const barcodeLabel = document.querySelector('label[for="cs-barcode"]')
  assert.ok(barcodeLabel)
  assert.strictEqual(barcodeLabel.textContent.replace(/\s+/g, ''), 'バーコード')
  assert.ok(barcodeLabel.querySelector('.cs-sr-only'))
  const form = document.getElementById('cs-scan-form')
  const result = document.getElementById('cs-result')
  const date = document.getElementById('cs-record-date')
  const count = document.getElementById('cs-count')
  const message = document.getElementById('cs-message')
  const history = document.getElementById(document.body.classList.contains('cs-outbound') ? 'cs-outbound-compare-title' : 'cs-history-title')
  const top = document.querySelector('.cs-scan-top')
  const scanPane = document.querySelector('.cs-pane-scan')
  const sidePane = document.querySelector('.cs-pane-side')
  assert.ok(top)
  assert.ok(scanPane)
  assert.ok(sidePane)
  assert.ok(scanPane.contains(date))
  assert.ok(scanPane.contains(form))
  assert.ok(scanPane.contains(barcode))
  assert.ok(scanPane.contains(result))
  assert.ok(sidePane.contains(history))
  const following = result.ownerDocument.defaultView.Node.DOCUMENT_POSITION_FOLLOWING
  assert.ok(date.compareDocumentPosition(form) & following)
  assert.ok(form.compareDocumentPosition(result) & following)
  assert.ok(result.compareDocumentPosition(count) & following)
  assert.ok(count.compareDocumentPosition(message) & following)
  assert.ok(message.compareDocumentPosition(history) & following)
  assert.ok(document.querySelector('label[for="cs-record-date"]').textContent.includes(dateLabel))
  if (document.body.classList.contains('cs-inbound')) {
    const heading = document.getElementById('cs-scan-heading')
    assert.ok(heading)
    assert.strictEqual(heading.tagName, 'H2')
    assert.strictEqual(heading.textContent, '入荷処理')
    assert.ok(heading.classList.contains('cs-scan-heading'))
    assert.strictEqual(heading.nextElementSibling, document.querySelector('.cs-scan-card'))
    assert.ok(!document.querySelector('.cs-scan-card').textContent.includes('入荷処理'))
    assert.strictEqual(document.querySelector('.cs-scan-card').firstElementChild, top)
    const note = document.getElementById('cs-scope-note')
    const pick = document.getElementById('cs-customer-pick')
    const name = document.getElementById('cs-customer-name')
    const customerClear = document.getElementById('cs-customer-clear')
    const sitePick = document.getElementById('cs-site-pick')
    const siteClear = document.getElementById('cs-site-clear')
    const departmentPick = document.getElementById('cs-department-pick')
    const departmentClear = document.getElementById('cs-department-clear')
    const picks = document.querySelector('.cs-scope-picks')
    assert.ok(scanPane.contains(note))
    assert.ok(scanPane.contains(pick))
    assert.ok(scanPane.contains(sitePick))
    assert.ok(scanPane.contains(departmentPick))
    assert.ok(scanPane.contains(name))
    assert.ok(picks)
    assert.strictEqual(document.querySelector('.cs-scope-clears'), null)
    assert.ok(picks.contains(customerClear))
    assert.ok(picks.contains(siteClear))
    assert.ok(picks.contains(departmentClear))
    assert.strictEqual(pick.nextElementSibling, customerClear)
    assert.strictEqual(sitePick.nextElementSibling, siteClear)
    assert.strictEqual(departmentPick.nextElementSibling, departmentClear)
    assert.ok(result.compareDocumentPosition(count) & following)
    assert.ok(form.contains(document.getElementById('cs-record')))
    for (const id of ['cs-group', 'cs-group-start', 'cs-group-clear']) assert.strictEqual(document.getElementById(id), null)
    const category = document.getElementById('cs-category-pick')
    const categoryWrap = category.parentElement
    assert.strictEqual(departmentClear.nextElementSibling, categoryWrap)
    assert.ok(categoryWrap.classList.contains('cs-category-end'))
    assert.strictEqual(categoryWrap.hidden, true)
    assert.strictEqual(category.nextElementSibling, document.getElementById('cs-category-value'))
    assert.strictEqual(pick.compareDocumentPosition(sitePick) & following, following)
    assert.strictEqual(sitePick.compareDocumentPosition(departmentPick) & following, following)
    assert.strictEqual(departmentPick.compareDocumentPosition(category) & following, following)
    assert.ok(date.compareDocumentPosition(name) & following)
    assert.ok(name.compareDocumentPosition(pick) & following)
    assert.ok(pick.compareDocumentPosition(note) & following)
    assert.ok(note.compareDocumentPosition(result) & following)
  } else {
    const heading = document.getElementById('cs-scan-heading')
    assert.ok(heading)
    assert.strictEqual(heading.tagName, 'H2')
    assert.strictEqual(heading.textContent, '出荷処理')
    assert.ok(heading.classList.contains('cs-scan-heading'))
    assert.strictEqual(heading.nextElementSibling, document.querySelector('.cs-scan-card'))
    assert.ok(!document.querySelector('.cs-scan-card').textContent.includes('出荷処理'))
    assert.ok(!document.body.textContent.includes('入荷処理'))
    assert.ok(scanPane.contains(document.getElementById('cs-inbound-scope')))
    assert.ok(scanPane.contains(document.getElementById('cs-customer-pick')))
    assert.ok(scanPane.contains(document.getElementById('cs-customer-name')))
    assert.ok(scanPane.contains(document.getElementById('cs-customer-clear')))
    assert.ok(form.contains(document.getElementById('cs-record')))
    assert.ok(form.compareDocumentPosition(document.getElementById('cs-customer-pick')) & following)
    assert.ok(document.getElementById('cs-customer-clear').compareDocumentPosition(document.getElementById('cs-inbound-scope')) & following)
    assert.ok(sidePane.contains(document.getElementById('cs-outbound-compare')))
    assert.strictEqual(document.getElementById('cs-match-card'), null)
    assert.ok(sidePane.contains(document.getElementById('cs-confirm-rows')))
    assert.strictEqual(document.getElementById('cs-category-pick'), null)
    assert.strictEqual(document.getElementById('cs-history-rows'), null)
  }
}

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
  const outbound = options.page === 'outbound'
  const history = options.history || []
  let nextId = history.reduce((max, row) => Math.max(max, Number(row.id) || 0), 0)
  const records = []
  const cancelled = []
  const confirms = []
  const confirmations = options.confirmations || []
  const matchCalls = []
  const recordCalls = []
  let matchHold = options.holdMatch
  const customers = options.customers || []
  const counts = {
    unconfirmed_inbound: history.filter((row) => row.direction === '入荷' && !row.confirmed).length,
    unconfirmed_outbound: history.filter((row) => row.direction === '出荷' && !row.confirmed).length,
  }
  const catalog = options.catalog || {
    UNIT001: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者A', employee_code: 'EMP01', product_name: '白衣', size: 'M', site_id: 'site1', site_name: '札幌店', department: '営業', category: 'レンタル' },
    UNIT002: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者B', employee_code: 'EMP02', product_name: '白衣', size: 'M', site_id: 'site1', site_name: '札幌店', department: '製造', category: 'レンタル' },
    UNIT004: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者E', employee_code: 'EMP05', product_name: '白衣', size: 'M', site_id: 'site1', site_name: '札幌店', department: '営業', category: 'レンタル' },
    UNIT003: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者C', employee_code: 'EMP03', product_name: '白衣', size: 'M', site_id: 'site1', site_name: '札幌店', department: '営業', category: 'リース' },
    UNITB01: { customer_id: 2, customer_name: '顧客B', wearer_name: '着用者D', employee_code: 'EMP04', product_name: '白衣', size: 'M', site_id: 'site2', site_name: '函館店', department: '営業', category: 'レンタル' },
    UNITP01: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者P', employee_code: 'EMP07', product_name: 'パンツ', size: 'M', site_id: 'site1', site_name: '札幌店', department: '営業', category: 'レンタル' },
    UNITS2: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者S', employee_code: 'EMP06', product_name: '白衣', size: 'M', site_id: 'site1b', site_name: '旭川店', department: '営業', category: 'レンタル' },
    WAIT001: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者なし', employee_code: '', product_name: '白衣', size: 'M', site_id: '', site_name: '', department: '', category: '' },
    NOCUST1: { customer_id: null, customer_name: '', wearer_name: '着用者なし', employee_code: '', product_name: '白衣', size: 'M', site_id: '', site_name: '', department: '', category: 'レンタル' },
  }
  const group = {
    group_inbound: !!options.groupInbound,
    group_customer_id: null,
    group_customer_name: '',
    group_category: '',
  }
  const inboundCustomer = {
    inbound_scope_level: options.inboundLevel == null ? '' : options.inboundLevel,
    inbound_customer_id: options.inboundCustomerId == null ? null : options.inboundCustomerId,
    inbound_customer_name: options.inboundCustomerName || '',
    inbound_site_id: options.inboundSiteId || '',
    inbound_site_name: options.inboundSiteName || '',
    inbound_department: options.inboundDepartment || '',
    inbound_category: options.inboundCategory || '',
  }
  const outboundCustomer = {
    outbound_scope_level: options.outboundLevel == null ? '' : options.outboundLevel,
    outbound_customer_id: options.outboundCustomerId == null ? null : options.outboundCustomerId,
    outbound_customer_name: options.outboundCustomerName || '',
    outbound_site_id: options.outboundSiteId || '',
    outbound_site_name: options.outboundSiteName || '',
    outbound_department: options.outboundDepartment || '',
    outbound_inbound_date: options.outboundInboundDate || '',
    outbound_category: options.outboundCategory || '',
    outbound_batch_selected: !!options.outboundInboundDate,
  }
  const sitesByCustomer = {
    1: [{ id: 'site1', name: '札幌店' }, { id: 'site1b', name: '旭川店' }],
    2: [{ id: 'site2', name: '函館店' }],
  }
  const departmentsBySite = {
    site1: [{ name: '営業' }, { name: '製造' }],
    site1b: [{ name: '営業' }],
    site2: [{ name: '営業' }],
  }
  function scopeOf(direction) {
    return direction === '出荷' ? outboundCustomer : inboundCustomer
  }
  function scopePrefix(direction) {
    return direction === '出荷' ? 'outbound' : 'inbound'
  }
  function retargetScope(scope, prefix, level) {
    if (scope[prefix + '_scope_level'] === level) return
    scope[prefix + '_scope_level'] = level
    if (level === 'customer') {
      scope[prefix + '_site_id'] = ''
      scope[prefix + '_site_name'] = ''
      scope[prefix + '_department'] = ''
    } else if (level === 'site') {
      scope[prefix + '_department'] = ''
    }
  }
  function fillScope(direction, found) {
    const scope = scopeOf(direction)
    const prefix = scopePrefix(direction)
    if (direction === '入荷') {
      if (scope.inbound_customer_id != null) return
      if (!found.customer_id) return
      scope.inbound_scope_level = found.site_id ? 'site' : 'customer'
      scope.inbound_customer_id = found.customer_id
      scope.inbound_customer_name = found.customer_name
      scope.inbound_site_id = found.site_id || ''
      scope.inbound_site_name = found.site_id ? found.site_name : ''
      scope.inbound_department = ''
      return
    }
    const level = scope[prefix + '_scope_level']
    if (!level || !found.customer_id) return
    if (scope[prefix + '_customer_id'] == null) {
      scope[prefix + '_customer_id'] = found.customer_id
      scope[prefix + '_customer_name'] = found.customer_name
    }
    if ((level === 'site' || level === 'department') && !scope[prefix + '_site_id'] && found.site_id) {
      scope[prefix + '_site_id'] = found.site_id
      scope[prefix + '_site_name'] = found.site_name
    }
    if (level === 'department' && !scope[prefix + '_department'] && found.department && scope[prefix + '_site_id'] === found.site_id) {
      scope[prefix + '_department'] = found.department
    }
  }
  function scopeError(direction, found) {
    const scope = scopeOf(direction)
    const prefix = scopePrefix(direction)
    if (direction === '入荷' && scope.inbound_customer_id == null) {
      if (!found.customer_id) return '顧客が決まっていません。'
      return ''
    }
    if (direction === '出荷') {
      if (!found.customer_id) return '顧客が決まっていません。'
      if (scope.outbound_customer_id != null && found.customer_id !== scope.outbound_customer_id) {
        return '現在読み込み中の範囲の商品ではありません'
      }
      if (!outboundClassificationDecided()) return ''
    }
    const level = scope[prefix + '_scope_level']
    if (!level) return '範囲を選んでください。'
    if (!found.customer_id) return '顧客が決まっていません。'
    if (scope[prefix + '_customer_id'] != null && found.customer_id !== scope[prefix + '_customer_id']) {
      return '現在読み込み中の範囲の商品ではありません'
    }
    const needSite = level === 'site' || level === 'department'
    const siteDecided = !!scope[prefix + '_site_id']
    if (needSite) {
      if (!found.site_id) return '現在読み込み中の範囲の商品ではありません'
      if (siteDecided && found.site_id !== scope[prefix + '_site_id']) return '現在読み込み中の範囲の商品ではありません'
    }
    if (level === 'department') {
      if (!found.department) return '現在読み込み中の範囲の商品ではありません'
      if (scope[prefix + '_department'] && (found.site_id !== scope[prefix + '_site_id'] || found.department !== scope[prefix + '_department'])) {
        return '現在読み込み中の範囲の商品ではありません'
      }
    }
    return ''
  }
  const customerDirectory = options.customerDirectory || [
    { id: 1, name: '顧客A', kana: 'コキャクエー' },
    { id: 2, name: '顧客B', kana: 'コキャクビ' },
  ]
  const customerCalls = []
  const customerListCalls = []
  const inboundApiCalls = []
  const outboundApiCalls = []
  const pendingSignals = []
  const outboundCustomerCalls = []
  const confirmCalls = []
  function openRows() {
    return history.filter((row) => !cancelled.includes(row.id) && !row.confirmed)
  }
  function barcodeRow(row) {
    return {
      barcode: row.barcode,
      wearer_name: row.wearer_name,
      product_name: row.product_name,
      size: row.size,
    }
  }
  function barcodesMatch(inbound, outboundRows) {
    if (!inbound.length) return false
    return inbound.slice().sort().join('\0') === outboundRows.slice().sort().join('\0')
  }
  function outboundCustomerSelected() {
    return outboundCustomer.outbound_customer_id != null
  }
  function outboundBatchSelected() {
    return outboundCustomer.outbound_customer_id != null && !!outboundCustomer.outbound_inbound_date
  }
  function batchKeyFromInbound(row) {
    const day = String(row.recorded_at || '').slice(0, 10)
    const siteId = row.site_id || ''
    const siteName = row.site_name || (siteId ? '' : '拠点未設定')
    return [row.customer_id, day, siteId || siteName, row.department || '', row.category || ''].join('|')
  }
  function selectedBatchKey() {
    if (!outboundBatchSelected()) return ''
    return [
      outboundCustomer.outbound_customer_id,
      outboundCustomer.outbound_inbound_date,
      outboundCustomer.outbound_site_id || outboundCustomer.outbound_site_name,
      outboundCustomer.outbound_department || '',
      outboundCustomer.outbound_category || '',
    ].join('|')
  }
  function applyBatchFromInbound(inbound) {
    outboundCustomer.outbound_customer_id = inbound.customer_id
    outboundCustomer.outbound_customer_name = inbound.customer_name
    outboundCustomer.outbound_site_id = inbound.site_id || ''
    outboundCustomer.outbound_site_name = inbound.site_name || (inbound.site_id ? '' : '拠点未設定')
    outboundCustomer.outbound_department = inbound.department || ''
    outboundCustomer.outbound_inbound_date = String(inbound.recorded_at || '').slice(0, 10)
    outboundCustomer.outbound_category = inbound.category || ''
    outboundCustomer.outbound_scope_level = inbound.department ? 'department' : (inbound.site_id ? 'site' : 'customer')
    outboundCustomer.outbound_batch_selected = true
  }
  function pendingBatches() {
    const groups = {}
    openRows().filter((row) => row.direction === '入荷').forEach((row) => {
      groups[batchKeyFromInbound(row)] = row
    })
    return Object.values(groups)
  }
  function outboundClassificationDecided() {
    if (!outboundCustomerSelected()) return false
    if (outboundCustomer.outbound_scope_level === 'customer') return true
    if (outboundCustomer.outbound_scope_level === 'site') return !!outboundCustomer.outbound_site_id
    if (outboundCustomer.outbound_scope_level === 'department') {
      return !!outboundCustomer.outbound_site_id && !!outboundCustomer.outbound_department
    }
    return false
  }
  function outboundRangeDecided() {
    return outboundCustomerSelected()
  }
  function unconfirmedInbound(barcode) {
    return history.find((row) => row.barcode === barcode && row.direction === '入荷' && !cancelled.includes(row.id) && !row.confirmed)
  }
  function applyInboundOutboundScope(inbound) {
    const level = inbound.scope_level
    if (!level) return false
    outboundCustomer.outbound_scope_level = level
    outboundCustomer.outbound_customer_id = inbound.customer_id
    outboundCustomer.outbound_customer_name = inbound.customer_name
    outboundCustomer.outbound_site_id = (level === 'site' || level === 'department') ? (inbound.site_id || '') : ''
    outboundCustomer.outbound_site_name = (level === 'site' || level === 'department') ? (inbound.site_name || '') : ''
    outboundCustomer.outbound_department = level === 'department' ? (inbound.department || '') : ''
    return outboundClassificationDecided()
  }
  function outboundComparePayload() {
    const payload = { ...outboundCustomer }
    if (!outboundBatchSelected()) {
      return {
        ...payload,
        products: [],
        inbound_count: 0,
        outbound_count: 0,
        matched: false,
        inbound_barcodes: [],
        outbound_barcodes: [],
        remaining_inbound_count: 0,
        remaining_inbound_barcodes: [],
      }
    }
    const wanted = selectedBatchKey()
    const inboundRowsAll = openRows().filter((row) => row.direction === '入荷' && batchKeyFromInbound(row) === wanted)
    const inboundCodes = new Set(inboundRowsAll.map((row) => row.barcode))
    const rows = inboundRowsAll.concat(openRows().filter((row) => row.direction === '出荷' && inboundCodes.has(row.barcode)))
    const inboundRows = rows.filter((row) => row.direction === '入荷')
    const outboundRows = rows.filter((row) => row.direction === '出荷')
    const shipped = new Set(outboundRows.map((row) => row.barcode))
    const remainingRows = inboundRows.filter((row) => !shipped.has(row.barcode))
    const products = {}
    inboundRows.concat(outboundRows).forEach((row) => {
      const key = row.product_name || '—'
      products[key] = products[key] || { inbound: [], outbound: [] }
      if (row.direction === '入荷') products[key].inbound.push(row.barcode)
      else products[key].outbound.push(row.barcode)
    })
    const productRows = Object.keys(products).sort().map((name) => ({
      product_name: name,
      inbound_count: products[name].inbound.length,
      outbound_count: products[name].outbound.length,
      matched: barcodesMatch(products[name].inbound, products[name].outbound),
    }))
    return {
      ...payload,
      products: productRows,
      inbound_count: inboundRows.length,
      outbound_count: outboundRows.length,
      matched: barcodesMatch(inboundRows.map((row) => row.barcode), outboundRows.map((row) => row.barcode)),
      inbound_barcodes: inboundRows.map(barcodeRow),
      outbound_barcodes: outboundRows.map((row) => ({ ...barcodeRow(row), id: row.id, confirmed: !!row.confirmed, confirmation_id: row.confirmation_id == null ? null : row.confirmation_id })).concat(options.extraOutboundBarcodes || []),
      remaining_inbound_count: remainingRows.length,
      remaining_inbound_barcodes: remainingRows.map(barcodeRow),
    }
  }
  const html = outbound ? OUTBOUND_HTML : HTML
  const url = outbound ? 'http://127.0.0.1/cleaning-sort/outbound' : 'http://127.0.0.1/cleaning-sort'
  const dom = new JSDOM(html, {
    url,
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
      const open = history.filter((row) => !cancelled.includes(row.id))
      return jsonResponse(200, { rows: open.map((row) => withHistoryFields(row, open)), ...counts })
    }
    if (url === '/api/cleaning-sort/inbound-customer' && (!init.method || init.method === 'GET')) {
      inboundApiCalls.push(url)
      return jsonResponse(200, { ...group, ...inboundCustomer })
    }
    if (url === '/api/cleaning-sort/customers') {
      customerListCalls.push(Date.now())
      if (!outbound) inboundApiCalls.push(url)
      return jsonResponse(200, { customers: customerDirectory.slice() })
    }
    if (String(url).startsWith('/api/cleaning-sort/sites')) {
      const customerId = Number(new URL(url, 'http://127.0.0.1').searchParams.get('customer_id'))
      return jsonResponse(200, { sites: (sitesByCustomer[customerId] || []).slice() })
    }
    if (String(url).startsWith('/api/cleaning-sort/departments')) {
      const siteId = new URL(url, 'http://127.0.0.1').searchParams.get('site_id')
      return jsonResponse(200, { departments: (departmentsBySite[siteId] || []).slice() })
    }
    if (url === '/api/cleaning-sort/outbound-customer' && (!init.method || init.method === 'GET')) {
      outboundApiCalls.push(url)
      return jsonResponse(200, { ...outboundCustomer })
    }
    if (String(url).startsWith('/api/cleaning-sort/unconfirmed-inbound')) {
      outboundApiCalls.push(url)
      pendingSignals.push(init.signal)
      const inboundDate = new URL(url, 'http://127.0.0.1').searchParams.get('inbound_date')
      const groups = {}
      openRows().filter((row) => row.direction === '入荷').forEach((row) => {
        const day = String(row.recorded_at || '').slice(0, 10)
        if (inboundDate && day !== inboundDate) return
        const customer = customerDirectory.find((item) => item.id === row.customer_id)
        if (!customer) return
        const siteId = row.site_id || ''
        const savedSiteName = row.site_name || ''
        const siteName = savedSiteName || (siteId ? '' : '拠点未設定')
        const department = row.department || ''
        const category = row.category || ''
        const key = [row.customer_id, day, siteId || siteName, department, category].join('|')
        groups[key] = groups[key] || {
          customer_id: row.customer_id,
          customer_name: customer.name,
          site_id: siteId,
          site_name: siteName,
          department,
          category,
          count: 0,
          inbound_date: day,
        }
        groups[key].count += 1
        if (!groups[key].site_name && siteName) groups[key].site_name = siteName
      })
      const rows = Object.values(groups).sort((a, b) => (
        a.inbound_date.localeCompare(b.inbound_date)
        || a.customer_name.localeCompare(b.customer_name)
        || a.site_name.localeCompare(b.site_name)
        || a.department.localeCompare(b.department)
        || a.category.localeCompare(b.category)
      ))
      return jsonResponse(200, { rows })
    }
    if (url === '/api/cleaning-sort/outbound-compare') {
      outboundApiCalls.push(url)
      return jsonResponse(200, outboundComparePayload())
    }
    if (url === '/api/cleaning-sort/inbound-customer') {
      inboundApiCalls.push(url)
      const body = JSON.parse(init.body)
      customerCalls.push(body)
      if (body.action === 'select_category') {
        inboundCustomer.inbound_category = body.category
        return jsonResponse(200, { ...group, ...inboundCustomer })
      }
      if (body.action === 'level') {
        retargetScope(inboundCustomer, 'inbound', body.level)
        return jsonResponse(200, { ...group, ...inboundCustomer })
      }
      if (body.action === 'select') {
        const found = customerDirectory.find((row) => row.id === body.customer_id)
        if (!found) return jsonResponse(400, { error: '顧客を確認してください。' })
        inboundCustomer.inbound_scope_level = 'customer'
        inboundCustomer.inbound_customer_id = found.id
        inboundCustomer.inbound_customer_name = found.name
        inboundCustomer.inbound_site_id = ''
        inboundCustomer.inbound_site_name = ''
        inboundCustomer.inbound_department = ''
        return jsonResponse(200, { ...group, ...inboundCustomer })
      }
      if (body.action === 'select_site') {
        const found = (sitesByCustomer[inboundCustomer.inbound_customer_id] || []).find((row) => row.id === body.site_id)
        if (!found) return jsonResponse(400, { error: '拠点を確認してください。' })
        inboundCustomer.inbound_scope_level = 'site'
        inboundCustomer.inbound_site_id = found.id
        inboundCustomer.inbound_site_name = found.name
        inboundCustomer.inbound_department = ''
        return jsonResponse(200, { ...group, ...inboundCustomer })
      }
      if (body.action === 'select_department') {
        inboundCustomer.inbound_scope_level = 'department'
        inboundCustomer.inbound_department = body.department
        return jsonResponse(200, { ...group, ...inboundCustomer })
      }
      if (body.action === 'clear') {
        inboundCustomer.inbound_scope_level = ''
        inboundCustomer.inbound_customer_id = null
        inboundCustomer.inbound_customer_name = ''
        inboundCustomer.inbound_site_id = ''
        inboundCustomer.inbound_site_name = ''
        inboundCustomer.inbound_department = ''
        inboundCustomer.inbound_category = ''
        return jsonResponse(200, { ...group, ...inboundCustomer })
      }
      if (body.action === 'clear_department') {
        inboundCustomer.inbound_department = ''
        inboundCustomer.inbound_scope_level = inboundCustomer.inbound_site_id ? 'site' : (inboundCustomer.inbound_customer_id == null ? '' : 'customer')
        return jsonResponse(200, { ...group, ...inboundCustomer })
      }
      if (body.action === 'clear_site') {
        inboundCustomer.inbound_site_id = ''
        inboundCustomer.inbound_site_name = ''
        inboundCustomer.inbound_department = ''
        inboundCustomer.inbound_scope_level = inboundCustomer.inbound_customer_id == null ? '' : 'customer'
        return jsonResponse(200, { ...group, ...inboundCustomer })
      }
      return jsonResponse(400, { error: '顧客の操作を確認してください。' })
    }
    if (url === '/api/cleaning-sort/outbound-customer') {
      outboundApiCalls.push(url)
      const body = JSON.parse(init.body)
      outboundCustomerCalls.push(body)
      if (body.action === 'level') {
        retargetScope(outboundCustomer, 'outbound', body.level)
        return jsonResponse(200, { ...outboundCustomer })
      }
      if (body.action === 'select') {
        const found = customerDirectory.find((row) => row.id === body.customer_id)
        if (!found) return jsonResponse(400, { error: '顧客を確認してください。' })
        const matches = pendingBatches().filter((row) => row.customer_id === found.id)
        outboundCustomer.outbound_customer_id = found.id
        outboundCustomer.outbound_customer_name = found.name
        outboundCustomer.outbound_site_id = ''
        outboundCustomer.outbound_site_name = ''
        outboundCustomer.outbound_department = ''
        outboundCustomer.outbound_inbound_date = ''
        outboundCustomer.outbound_category = ''
        outboundCustomer.outbound_scope_level = ''
        outboundCustomer.outbound_batch_selected = false
        if (matches.length === 1) applyBatchFromInbound(matches[0])
        return jsonResponse(200, { ...outboundCustomer, matching_batch_count: matches.length })
      }
      if (body.action === 'select_batch') {
        const match = pendingBatches().find((row) => (
          row.customer_id === body.customer_id
          && String(row.recorded_at || '').slice(0, 10) === body.inbound_date
          && (row.site_id || '') === (body.site_id || '')
          && (row.department || '') === (body.department || '')
          && (row.category || '') === (body.category || '')
        ))
        if (!match) return jsonResponse(400, { error: 'このまとまりの未確定の入荷はありません。' })
        applyBatchFromInbound(match)
        return jsonResponse(200, { ...outboundCustomer })
      }
      if (body.action === 'select_site') {
        const found = (sitesByCustomer[outboundCustomer.outbound_customer_id] || []).find((row) => row.id === body.site_id)
        if (!found) return jsonResponse(400, { error: '拠点を確認してください。' })
        outboundCustomer.outbound_site_id = found.id
        outboundCustomer.outbound_site_name = found.name
        outboundCustomer.outbound_department = ''
        return jsonResponse(200, { ...outboundCustomer })
      }
      if (body.action === 'select_department') {
        outboundCustomer.outbound_department = body.department
        return jsonResponse(200, { ...outboundCustomer })
      }
      if (body.action === 'clear') {
        outboundCustomer.outbound_scope_level = ''
        outboundCustomer.outbound_customer_id = null
        outboundCustomer.outbound_customer_name = ''
        outboundCustomer.outbound_site_id = ''
        outboundCustomer.outbound_site_name = ''
        outboundCustomer.outbound_department = ''
        outboundCustomer.outbound_inbound_date = ''
        outboundCustomer.outbound_category = ''
        outboundCustomer.outbound_batch_selected = false
        return jsonResponse(200, { ...outboundCustomer })
      }
      return jsonResponse(400, { error: '顧客の操作を確認してください。' })
    }
    if (url === '/api/cleaning-sort/confirmations') {
      return jsonResponse(200, { rows: confirmations.slice() })
    }
    if (url === '/api/cleaning-sort/match') {
      matchCalls.push(Date.now())
      if (matchHold) await matchHold
      const grouped = {}
      history.filter((row) => !cancelled.includes(row.id) && !row.confirmed).forEach((row) => {
        const key = String(row.customer_id)
        grouped[key] = grouped[key] || {
          customer_id: row.customer_id,
          customer_name: row.customer_name,
          inbound: [],
          outbound: [],
          products: {},
        }
        if (row.direction === '入荷') grouped[key].inbound.push(row.barcode)
        else grouped[key].outbound.push(row.barcode)
        const product = row.product_name || '—'
        grouped[key].products[product] = grouped[key].products[product] || { inbound: 0, outbound: 0 }
        if (row.direction === '入荷') grouped[key].products[product].inbound += 1
        else grouped[key].products[product].outbound += 1
      })
      const list = Object.values(grouped).map((row) => {
        const inbound = row.inbound.slice().sort()
        const outboundRows = row.outbound.slice().sort()
        const products = Object.keys(row.products).sort().map((name) => ({
          product_name: name,
          inbound_count: row.products[name].inbound,
          outbound_count: row.products[name].outbound,
          matched: row.products[name].inbound === row.products[name].outbound,
        }))
        return {
          customer_id: row.customer_id,
          customer_name: row.customer_name,
          inbound_count: inbound.length,
          outbound_count: outboundRows.length,
          inbound_barcodes: inbound,
          outbound_barcodes: outboundRows,
          matched: inbound.length > 0 && inbound.join('\0') === outboundRows.join('\0'),
          products,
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
      if (body.recorded_date != null && !validRecordDate(body.recorded_date)) {
        return jsonResponse(400, { error: '日付を確認してください。' })
      }
      const found = catalog[body.barcode]
      if (!found) {
        return jsonResponse(400, { error: 'このバーコードは見つかりません。' })
      }
      if (body.direction === '出荷') {
        if (outboundCustomerSelected() && found.customer_id !== outboundCustomer.outbound_customer_id) {
          return jsonResponse(400, { error: '現在読み込み中の範囲の商品ではありません' })
        }
        const inbound = unconfirmedInbound(body.barcode)
        if (!inbound) {
          return jsonResponse(400, { error: '入荷時の区分けは残っていません' })
        }
        if (outboundBatchSelected() && batchKeyFromInbound(inbound) !== selectedBatchKey()) {
          return jsonResponse(400, { error: '選択中のまとまりのバーコードではありません。' })
        }
        if (!outboundBatchSelected()) applyBatchFromInbound(inbound)
      } else {
        const error = scopeError(body.direction, found)
        if (error) return jsonResponse(400, { error })
      }
      if (body.direction === '入荷' && inboundCustomer.inbound_category && found.category !== inboundCustomer.inbound_category) {
        return jsonResponse(400, { error: '選んだ区分の商品ではありません' })
      }
      const existing = history.find((row) => row.barcode === body.barcode && row.direction === body.direction && !cancelled.includes(row.id))
      if (existing) {
        return jsonResponse(200, { ...existing, stored: false, duplicate: true, ...counts, ...group, ...inboundCustomer, ...outboundCustomer })
      }
      const row = {
        id: ++nextId,
        barcode: body.barcode,
        direction: body.direction,
        recorded_at: (body.recorded_date || '2026-12-27') + ' 10:00:0' + records.length,
        customer_id: found.customer_id,
        customer_name: found.customer_name,
        wearer_name: found.wearer_name,
        employee_code: found.employee_code || '',
        product_name: found.product_name,
        size: found.size,
        site_name: found.site_name,
        site_id: found.site_id,
        department: found.department,
        inbound_date: body.direction === '出荷' ? inboundDateOf(history.filter((item) => !cancelled.includes(item.id)), body.barcode) : '',
        scope_level: body.direction === '入荷' ? (inboundCustomer.inbound_customer_id == null ? (found.site_id ? 'site' : 'customer') : inboundCustomer.inbound_scope_level) : '',
        category: body.direction === '入荷' ? (inboundCustomer.inbound_category || '') : '',
        confirmed: false,
      }
      records.push(row)
      history.unshift(row)
      if (body.direction === '入荷') counts.unconfirmed_inbound += 1
      else counts.unconfirmed_outbound += 1
      if (body.direction === '入荷') fillScope(body.direction, found)
      return jsonResponse(200, { ...row, stored: true, duplicate: false, ...counts, ...group, ...inboundCustomer, ...outboundCustomer })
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
      confirmCalls.push(body)
      const deliveryDate = String(body.delivery_date || '').trim()
      if (!validRecordDate(deliveryDate)) {
        return jsonResponse(400, { error: '日付を確認してください。' })
      }
      const batch = (body.batches && body.batches[0]) || body
      const wanted = [
        batch.customer_id,
        batch.inbound_date || '',
        batch.site_id || batch.site_name || '',
        batch.department || '',
        batch.category || '',
      ].join('|')
      const open = history.filter((row) => !cancelled.includes(row.id) && !row.confirmed)
      const inboundRows = open.filter((row) => row.direction === '入荷' && batchKeyFromInbound(row) === wanted)
      const inbound = inboundRows.map((row) => row.barcode).sort()
      const inboundCodes = new Set(inbound)
      const outboundRows = open.filter((row) => row.direction === '出荷' && inboundCodes.has(row.barcode)).map((row) => row.barcode).sort()
      if (!(inbound.length && inbound.join('\0') === outboundRows.join('\0'))) {
        return jsonResponse(400, { error: '点数とバーコードの中身が一致していないため、確定できません。' })
      }
      const confirmation = {
        id: confirmations.length + 1,
        customer_id: batch.customer_id,
        customer_name: '顧客A',
        site_name: batch.site_name || '',
        department: batch.department || '',
        delivery_date: deliveryDate,
        confirmed_at: '2026-12-27 18:00:00',
        inbound_count: inbound.length,
        outbound_count: outboundRows.length,
      }
      confirmations.unshift(confirmation)
      const confirmedCodes = new Set(inbound.concat(outboundRows))
      for (let i = history.length - 1; i >= 0; i -= 1) {
        if (confirmedCodes.has(history[i].barcode) && !cancelled.includes(history[i].id)) history.splice(i, 1)
      }
      counts.unconfirmed_inbound = history.filter((row) => row.direction === '入荷' && !cancelled.includes(row.id)).length
      counts.unconfirmed_outbound = history.filter((row) => row.direction === '出荷' && !cancelled.includes(row.id)).length
      const remaining = history.filter((row) => !cancelled.includes(row.id))
      return jsonResponse(200, { ok: true, confirmation, rows: remaining.map((row) => withHistoryFields(row, remaining)), ...counts })
    }
    throw new Error('unexpected ' + url)
  }
  window.eval(SRC)
  await delay(0)
  await delay(0)
  await delay(0)
  return { window, document: window.document, records, cancelled, confirms, recordCalls, matchCalls, confirmCalls, history, confirmations, counts, inboundCustomer, outboundCustomer, customerCalls, outboundCustomerCalls, customerListCalls, inboundApiCalls, outboundApiCalls, pendingSignals }
}

function scan(document, barcode) {
  document.getElementById('cs-barcode').value = barcode
  document.getElementById('cs-scan-form').dispatchEvent(new document.defaultView.Event('submit', { bubbles: true, cancelable: true }))
}

function todayValue() {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return now.getFullYear() + '-' + month + '-' + day
}

function validRecordDate(value) {
  const text = String(value || '').trim()
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return false
  const parts = text.split('-').map(Number)
  const parsed = new Date(parts[0], parts[1] - 1, parts[2])
  return parsed.getFullYear() === parts[0]
    && parsed.getMonth() === parts[1] - 1
    && parsed.getDate() === parts[2]
}

function inboundHistory(barcodes) {
  return barcodes.map((barcode, index) => ({
    id: 100 + index,
    barcode,
    direction: '入荷',
    recorded_at: '2026-12-01 10:00:00',
    customer_id: 1,
    customer_name: '顧客A',
    wearer_name: '着用者A',
    employee_code: 'EMP01',
    product_name: '白衣',
    size: 'M',
    site_id: 'site1',
    site_name: '札幌店',
    department: '営業',
    scope_level: 'customer',
    category: '',
    confirmed: false,
  }))
}

function mixedHistory() {
  return [
    {
      id: 21,
      barcode: 'UNIT001',
      direction: '入荷',
      recorded_at: '2026-12-01 10:00:00',
      customer_id: 1,
      customer_name: '顧客A',
      wearer_name: '着用者A',
      employee_code: 'EMP01',
      product_name: '白衣',
      size: 'M',
      site_name: '札幌店',
      department: '営業',
      confirmed: false,
    },
    {
      id: 22,
      barcode: 'UNIT001',
      direction: '出荷',
      recorded_at: '2026-12-01 11:00:00',
      customer_id: 1,
      customer_name: '顧客A',
      wearer_name: '着用者A',
      employee_code: 'EMP01',
      product_name: '白衣',
      size: 'M',
      site_name: '札幌店',
      department: '営業',
      inbound_date: '2026-12-01',
      confirmed: false,
    },
  ]
}

;(async () => {
  assert.ok(INDEX.includes('data-workspace="cleaning"'))
  assert.ok(INDEX.includes('クリーニング仕分け'))
  assert.ok(!INDEX.includes('data-workspace="factory"'))
  assert.ok(!INDEX.includes('06　工場フラグ'))
  assert.ok(!INDEX.includes('data-workspace="inbound"'))
  assert.ok(!INDEX.includes('入出荷を開く'))
  assert.ok(!INDEX.includes('06　入出荷'))
  assert.ok(!INDEX.includes('>入出荷<'))
  assert.ok(INDEX.indexOf('data-workspace="mark"') < INDEX.indexOf('data-workspace="cleaning"'))
  assert.ok(SWITCHER.includes("['cleaning','クリーニング仕分け'"))
  assert.ok(SWITCHER.includes("'/cleaning-sort','05'"))
  assert.ok(!SWITCHER.includes("['factory','工場フラグ'"))
  assert.ok(!SWITCHER.includes("'/factory-flags','06'"))
  assert.ok(!SWITCHER.includes("['inbound','入出荷'"))
  assert.ok(!SWITCHER.includes('/inbound-outbound'))
  assert.ok(HTML.includes('href="/factory-flags"'))
  assert.ok(OUTBOUND_HTML.includes('href="/factory-flags"'))
  const inboundNav = HTML.slice(HTML.indexOf('<nav class="cs-nav"'), HTML.indexOf('</nav>'))
  const outboundNav = OUTBOUND_HTML.slice(OUTBOUND_HTML.indexOf('<nav class="cs-nav"'), OUTBOUND_HTML.indexOf('</nav>'))
  assert.ok(inboundNav.indexOf('入荷') < inboundNav.indexOf('出荷'))
  assert.ok(inboundNav.indexOf('出荷') < inboundNav.indexOf('工場フラグ'))
  assert.ok(inboundNav.indexOf('工場フラグ') < inboundNav.indexOf('返却済にする'))
  assert.ok(inboundNav.indexOf('返却済にする') < inboundNav.indexOf('バーコード削除'))
  assert.ok(inboundNav.indexOf('バーコード削除') < inboundNav.indexOf('納品書発行'))
  assert.ok(!inboundNav.includes('削除したデータ'))
  assert.ok(outboundNav.indexOf('入荷') < outboundNav.indexOf('出荷'))
  assert.ok(outboundNav.indexOf('出荷') < outboundNav.indexOf('工場フラグ'))
  assert.ok(outboundNav.indexOf('工場フラグ') < outboundNav.indexOf('返却済にする'))
  assert.ok(outboundNav.indexOf('返却済にする') < outboundNav.indexOf('バーコード削除'))
  assert.ok(outboundNav.indexOf('バーコード削除') < outboundNav.indexOf('納品書発行'))
  assert.ok(!outboundNav.includes('削除したデータ'))
  assert.ok(!HTML.includes('同じ顧客の未確定分を突き合わせて確定する'))
  assert.ok(!HTML.includes('確定したまとまり'))
  assert.ok(!HTML.includes('id="cs-match-rows"'))
  assert.ok(!HTML.includes('id="cs-confirm-rows"'))
  assert.ok(!HTML.includes('data-scope-level'))
  assert.ok(!HTML.includes('>顧客まで<'))
  assert.ok(!HTML.includes('>拠点まで<'))
  assert.ok(!HTML.includes('>部署まで<'))
  assert.ok(!OUTBOUND_HTML.includes('顧客まで'))
  assert.ok(!OUTBOUND_HTML.includes('拠点まで'))
  assert.ok(!OUTBOUND_HTML.includes('部署まで'))
  assert.ok(HTML.includes(SCOPE_NOTE))
  assert.ok(!HTML.includes('範囲が決まっていないとき'))
  assert.ok(!OUTBOUND_HTML.includes(SCOPE_NOTE))
  assert.ok(!HTML.includes(OLD_SCOPE_NOTE))
  assert.ok(!OUTBOUND_HTML.includes(OLD_SCOPE_NOTE))
  assert.ok(HTML.includes('部署を解除'))
  assert.ok(HTML.includes('拠点を解除'))
  assert.ok(HTML.indexOf('id="cs-customer-pick"') < HTML.indexOf('id="cs-customer-clear"'))
  assert.ok(HTML.indexOf('id="cs-customer-clear"') < HTML.indexOf('id="cs-site-pick"'))
  assert.ok(HTML.indexOf('id="cs-site-pick"') < HTML.indexOf('id="cs-site-clear"'))
  assert.ok(HTML.indexOf('id="cs-site-clear"') < HTML.indexOf('id="cs-department-pick"'))
  assert.ok(HTML.indexOf('id="cs-department-pick"') < HTML.indexOf('id="cs-department-clear"'))
  assert.ok(HTML.indexOf('id="cs-department-clear"') < HTML.indexOf('id="cs-category-pick"'))
  assert.ok(HTML.includes('class="cs-category cs-category-end"'))
  assert.ok(!HTML.includes('cs-scope-clears'))
  assert.ok(HTML.includes('/cleaning-sort.css?v=20270102_unconfirmed_outbound'))
  assert.ok(OUTBOUND_HTML.includes('/cleaning-sort.css?v=20270102_unconfirmed_outbound'))
  assert.ok(!HTML.includes('id="brandtitle"'))
  assert.ok(!OUTBOUND_HTML.includes('id="brandtitle"'))
  assert.ok(HTML.indexOf('data-workspace-switch') < HTML.indexOf('<nav class="cs-nav"'))
  assert.ok(OUTBOUND_HTML.indexOf('data-workspace-switch') < OUTBOUND_HTML.indexOf('<nav class="cs-nav"'))
  assert.ok(HTML.includes('/cleaning-sort.js?v=20270102_unconfirmed_outbound'))
  assert.ok(OUTBOUND_HTML.includes('/cleaning-sort.js?v=20270102_unconfirmed_outbound'))
  assert.ok(HTML.includes('class="cs-topbar"'))
  assert.ok(OUTBOUND_HTML.includes('class="cs-topbar"'))
  assert.ok(!HTML.includes('class="cs-sidebar"'))
  assert.ok(!OUTBOUND_HTML.includes('class="cs-sidebar"'))
  assert.ok(HTML.includes('<h2 id="cs-scan-heading" class="cs-scan-heading">入荷処理</h2>'))
  assert.ok(HTML.indexOf('id="cs-scan-heading"') < HTML.indexOf('cs-scan-card'))
  assert.ok(HTML.indexOf('id="cs-scan-heading"') < HTML.indexOf('class="cs-scan-top"'))
  assert.ok(!OUTBOUND_HTML.includes('入荷処理'))
  assert.ok(OUTBOUND_HTML.includes('<h2 id="cs-scan-heading" class="cs-scan-heading">出荷処理</h2>'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-scan-heading"') < OUTBOUND_HTML.indexOf('cs-scan-card'))
  assert.ok(!HTML.includes('出荷処理'))
  assert.ok(!HTML.includes('<h1>入荷</h1>'))
  assert.ok(!HTML.includes('class="cs-eyebrow"'))
  assert.ok(!HTML.includes('>クリーニング仕分け</p>'))
  assert.ok(HTML.includes('入荷日'))
  assert.ok(OUTBOUND_HTML.includes('出荷日'))
  assert.ok(OUTBOUND_HTML.includes('id="cs-pending-inbound-date"'))
  assert.ok(OUTBOUND_HTML.includes('class="cs-pending-inbound-filters"'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-pending-inbound-title"') < OUTBOUND_HTML.indexOf('class="cs-pending-inbound-filters"'))
  assert.ok(OUTBOUND_HTML.indexOf('class="cs-pending-inbound-filters"') < OUTBOUND_HTML.indexOf('id="cs-pending-inbound-date"'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-pending-inbound-date"') < OUTBOUND_HTML.indexOf('id="cs-pending-inbound-search"'))
  assert.ok(!HTML.includes('id="cs-pending-inbound-date"'))
  assert.ok(HTML.includes('<p id="cs-count" class="cs-count">入荷: —</p>'))
  assert.ok(OUTBOUND_HTML.includes('<button type="button" id="cs-count" class="cs-count">未確定の出荷: —</button>'))
  assert.ok(OUTBOUND_HTML.includes('id="cs-unconfirmed-outbound-popup"'))
  assert.ok(!HTML.includes('id="cs-unconfirmed-outbound-popup"'))
  assert.ok(HTML.includes('id="cs-record-date"'))
  assert.ok(OUTBOUND_HTML.includes('id="cs-record-date"'))
  assert.ok(HTML.indexOf('id="cs-record-date"') < HTML.indexOf('id="cs-record"'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-record-date"') < OUTBOUND_HTML.indexOf('id="cs-record"'))
  assert.ok(CSS.includes('.cs-split{display:grid;grid-template-columns:minmax(280px,0.9fr) minmax(0,1.1fr)'))
  assert.ok(CSS.includes('body.cs-inbound .cs-split{grid-template-columns:minmax(240px,1fr) minmax(0,3fr)}'))
  assert.ok(CSS.includes('body.cs-outbound .cs-split{grid-template-columns:minmax(280px,1fr) minmax(0,2fr)}'))
  assert.ok(CSS.includes('.cs-history-table th,.cs-history-table td{border:1px solid #cfc8bc;'))
  assert.ok(CSS.includes('table.cs-fit-table{table-layout:fixed;width:100%;'))
  assert.ok(/\.cs-fit-table th,\.cs-fit-table td\{[^}]*white-space:nowrap;overflow:hidden;text-overflow:ellipsis/.test(CSS))
  assert.ok(CSS.includes('.cs-scope-picks,.cs-scope-levels{display:flex;gap:8px;flex-wrap:wrap;align-items:center}'))
  assert.ok(CSS.includes('.cs-scope-picks{width:100%}'))
  assert.ok(CSS.includes('.cs-category-end{margin-left:auto}'))
  assert.ok(!CSS.includes('.cs-scope-clears'))
  assert.ok(CSS.includes('.cs-scope-note{margin:10px 0 0;font-size:13px;color:#5c574f}'))
  assert.ok(CSS.includes('.cs-main{flex:1;min-width:0;padding:16px 20px 32px}'))
  assert.ok(CSS.includes('.cs-split{grid-template-columns:1fr}'))
  assert.ok(CSS.includes('body.cs-inbound .cs-split,\n  body.cs-outbound .cs-split{grid-template-columns:1fr}'))
  assert.ok(CSS.includes('.cs-card{background:transparent;border:0;border-radius:0;padding:0;margin:0;box-shadow:none}'))
  assert.ok(CSS.includes('.cs-scan-heading{margin:0 0 10px;font-size:13px;font-weight:600;line-height:1.3;letter-spacing:.04em;text-align:left;color:#2c2a27}'))
  assert.ok(CSS.includes('.cs-topbar{position:sticky;top:0;z-index:40;display:flex;flex-flow:row wrap;align-items:center;gap:6px 12px;padding:6px 16px;background:#2c2a27;color:#f7f5f1}'))
  assert.ok(CSS.includes('.cs-topbar:has(.cs-nav) .workspace-back{flex:0 0 auto}'))
  assert.ok(CSS.includes('.cs-nav{flex:1 1 100%;order:3}'))
  assert.ok(CSS.includes('.cs-count{margin:12px 0 0;font-weight:600}'))
  assert.ok(CSS.includes('button.cs-count{display:inline;padding:0;border:0;background:transparent;'))
  assert.ok(CSS.includes('body.cs-outbound #cs-pending-inbound .cs-pending-inbound-filters{display:flex;flex-wrap:nowrap;align-items:center;'))
  assert.ok(CSS.includes('body.cs-outbound #cs-pending-inbound .cs-pending-inbound-search{flex:1 1 auto;min-width:0}'))
  assert.ok(CSS.includes('body.cs-outbound #cs-pending-inbound .cs-pending-inbound-date input{width:11em;padding:2px 6px;font-size:12px;line-height:1.2}'))
  assert.ok(CSS.includes('#cs-message,#cs-match-message,#ff-message{min-height:1.5em;white-space:pre-wrap}'))
  assert.ok(CSS.includes('body.cs-inbound .cs-scan-card #cs-message,\nbody.cs-outbound .cs-scan-card #cs-message,\nbody.cs-returns .cs-scan-card #cs-message,\nbody.cs-barcode-delete .cs-scan-card #cs-message{margin:8px 0 0;min-height:0}'))
  assert.ok(CSS.includes('.cs-heading h1{margin:0 0 10px;font-size:18px;line-height:1.3;font-weight:600;letter-spacing:.02em}'))
  assert.ok(CSS.includes('.cs-nav-link.is-current{border-bottom-color:#f7f5f1}'))
  assert.ok(!HTML.includes('イレギュラー'))
  assert.ok(!OUTBOUND_HTML.includes('イレギュラー'))
  for (const id of ['cs-history-title', 'cs-history-rows', 'cs-history-empty']) {
    assert.ok(HTML.includes('id="' + id + '"'))
    assert.ok(!OUTBOUND_HTML.includes('id="' + id + '"'))
  }
  assert.ok(HTML.includes('記録した履歴'))
  assert.ok(!OUTBOUND_HTML.includes('記録した履歴'))
  assert.ok(OUTBOUND_HTML.indexOf('同じ顧客の未確定分を突き合わせて確定する') < OUTBOUND_HTML.indexOf('確定したまとまり'))
  assert.ok(!HTML.includes('<h1>入荷</h1>'))
  assert.ok(!OUTBOUND_HTML.includes('<h1>出荷</h1>'))
  assert.ok(!HTML.includes('id="cs-scan-title"'))
  assert.ok(!OUTBOUND_HTML.includes('id="cs-scan-title"'))
  assert.ok(!HTML.includes('id="cs-direction-mark"'))
  assert.ok(!OUTBOUND_HTML.includes('id="cs-direction-mark"'))
  assert.ok(HTML.includes('id="cs-barcode"'))
  assert.ok(OUTBOUND_HTML.includes('id="cs-barcode"'))
  assert.ok(HTML.includes('<span class="cs-sr-only">バーコード</span>'))
  assert.ok(OUTBOUND_HTML.includes('<span class="cs-sr-only">バーコード</span>'))
  assert.ok(HTML.indexOf('id="cs-record-date"') < HTML.indexOf('id="cs-barcode"'))
  assert.ok(HTML.indexOf('id="cs-barcode"') < HTML.indexOf('id="cs-result"'))
  assert.ok(HTML.indexOf('id="cs-result"') < HTML.indexOf('id="cs-count"'))
  assert.ok(HTML.indexOf('id="cs-count"') < HTML.indexOf('id="cs-message"'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-record-date"') < OUTBOUND_HTML.indexOf('id="cs-barcode"'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-barcode"') < OUTBOUND_HTML.indexOf('id="cs-result"'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-result"') < OUTBOUND_HTML.indexOf('id="cs-count"'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-count"') < OUTBOUND_HTML.indexOf('id="cs-message"'))
  assert.ok(!HTML.includes('name="cs-direction"'))
  assert.ok(!OUTBOUND_HTML.includes('name="cs-direction"'))
  assert.ok(!HTML.includes('type="radio"'))
  assert.ok(!OUTBOUND_HTML.includes('type="radio"'))
  assert.ok(!HTML.includes('グループ入荷'))
  assert.ok(HTML.includes('顧客を選ぶ'))
  assert.ok(!OUTBOUND_HTML.includes('グループ入荷'))
  assert.ok(OUTBOUND_HTML.includes('顧客を選ぶ'))
  assert.ok(!OUTBOUND_HTML.includes('拠点を選ぶ'))
  assert.ok(!OUTBOUND_HTML.includes('部署を選ぶ'))
  assert.ok(OUTBOUND_HTML.includes('解除'))
  assert.ok(!OUTBOUND_HTML.includes('同じ顧客の未確定分を突き合わせて確定する'))
  assert.ok(!OUTBOUND_HTML.includes('id="cs-match-card"'))
  assert.ok(OUTBOUND_HTML.includes('確定したまとまり'))
  assert.ok(OUTBOUND_HTML.includes('id="cs-customer-pick"'))
  assert.ok(OUTBOUND_HTML.includes('id="cs-outbound-remaining-count"'))
  assert.ok(OUTBOUND_HTML.includes('id="cs-pending-inbound-search"'))
  assert.ok(OUTBOUND_HTML.includes('href="/cleaning-sort/delivery-slips"'))
  assert.ok(OUTBOUND_HTML.includes('id="cs-delivery-date"'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-delivery-date"') < OUTBOUND_HTML.indexOf('id="cs-confirm"'))
  assert.ok(OUTBOUND_HTML.includes('id="cs-inbound-scope"'))
  assert.ok(OUTBOUND_HTML.includes('未出荷'))
  assert.ok(!OUTBOUND_HTML.includes('出荷済み'))
  assert.ok(OUTBOUND_HTML.includes('id="cs-outbound-product-rows"'))
  assert.ok(OUTBOUND_HTML.includes('<th>商品名</th>'))
  assert.ok(OUTBOUND_HTML.includes('<th>入荷点数</th>'))
  assert.ok(OUTBOUND_HTML.includes('<th>出荷点数</th>'))
  assert.ok(OUTBOUND_HTML.includes('<th>判定</th>'))
  assert.ok(OUTBOUND_HTML.includes('出荷したバーコード'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-barcode"') < OUTBOUND_HTML.indexOf('id="cs-customer-clear"'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-outbound-product-rows"') < OUTBOUND_HTML.indexOf('id="cs-outbound-remaining-count"'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-outbound-remaining-count"') < OUTBOUND_HTML.indexOf('id="cs-outbound-barcodes-open"'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-outbound-barcodes-open"') < OUTBOUND_HTML.indexOf('id="cs-delivery-date"'))
  assert.ok(!OUTBOUND_HTML.includes('id="cs-group-start"'))
  assert.ok(HTML.indexOf('id="cs-customer-name"') < HTML.indexOf('id="cs-customer-pick"'))
  assert.ok(OUTBOUND_HTML.indexOf('id="cs-customer-pick"') < OUTBOUND_HTML.indexOf('id="cs-customer-name"'))

  const page = await openPage()
  const { document } = page
  assert.strictEqual(document.querySelector('[data-workspace-switch]').textContent, '業務を切り替える')
  assertTopbar(document)
  assertScanLayout(document, '入荷日')
  assert.strictEqual(document.querySelector('a.cs-nav-link[href="/cleaning-sort"]').getAttribute('aria-current'), 'page')
  assert.strictEqual(document.querySelector('a.cs-nav-link[href="/cleaning-sort/outbound"]').textContent, '出荷')
  assert.strictEqual(document.querySelector('a.cs-nav-link[href="/factory-flags"]').textContent, '工場フラグ')
  assert.deepStrictEqual([...document.querySelectorAll('a.cs-nav-link')].map((link) => link.textContent), ['入荷', '出荷', '工場フラグ', '返却済にする', 'バーコード削除', '納品書発行'])
  assert.strictEqual(document.querySelectorAll('input[name="cs-direction"]').length, 0)
  assert.strictEqual(document.getElementById('cs-barcode').disabled, false)
  assert.deepStrictEqual(page.inboundApiCalls, ['/api/cleaning-sort/inbound-customer'])
  assert.ok(document.getElementById('cs-customer-pick'))
  assertScopeNote(document)
  assert.ok(document.getElementById('cs-count').textContent.includes('入荷: 0点'))
  assert.strictEqual(document.getElementById('cs-customer-pick').hidden, false)
  assert.strictEqual(document.getElementById('cs-record-date').value, todayValue())
  assert.ok(document.querySelector('label[for="cs-record-date"]').textContent.includes('入荷日'))
  scan(document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(page.recordCalls[0].direction, '入荷')
  assert.strictEqual(page.recordCalls[0].recorded_date, todayValue())
  const result = document.getElementById('cs-result').textContent
  assert.ok(result.includes('UNIT001'))
  assert.ok(result.includes('入荷'))
  assert.ok(result.includes('顧客A'))
  assert.ok(result.includes('着用者A'))
  assert.ok(result.includes('白衣'))
  assert.ok(result.includes('M'))
  assert.ok(result.includes('札幌店'))
  assert.strictEqual(document.getElementById('cs-result').hidden, false)
  assert.ok(document.querySelector('.cs-pane-scan').contains(document.getElementById('cs-result')))
  assert.ok(document.getElementById('cs-count').textContent.includes('入荷: 1点'))
  assert.ok(document.getElementById('cs-history-rows').textContent.includes('UNIT001'))
  assert.ok(document.getElementById('cs-history-rows').textContent.includes('入荷'))
  assert.deepStrictEqual(historyHeadLabels(document), ['バーコード', '顧客名', '拠点名', '部署名', '管理番号', '個人名', '商品名', 'サイズ', '状態', ''])
  assert.deepStrictEqual(historyCellTexts(historyItems(document)[0]).slice(0, 9), ['UNIT001', '顧客A', '札幌店', '営業', 'EMP01', '着用者A', '白衣', 'M', '工場入荷'])
  assert.ok(historyItems(document)[0].querySelector('[data-cancel-id]'))
  for (const table of document.querySelectorAll('table')) {
    assert.ok(table.classList.contains('cs-fit-table'))
    for (const cell of table.querySelectorAll('th,td')) assert.strictEqual(cell.title, cell.textContent)
  }
  assert.strictEqual(historyItems(document)[0].querySelector('[data-cancel-id]').textContent, '取り消す')
  assert.ok(document.querySelector('#cs-result dt'))
  assert.strictEqual(document.querySelector('#cs-result dt').textContent, 'バーコード')
  assert.ok(document.getElementById('cs-result').innerHTML.includes('<dt>着用者</dt>'))
  assertScopeNote(document)

  scan(document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(document.getElementById('cs-count').textContent.includes('入荷: 1点'))
  assert.strictEqual(historyItems(document).length, 1)

  scan(document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(document.getElementById('cs-count').textContent.includes('入荷: 2点'))

  const outboundPage = await openPage({
    page: 'outbound',
    history: page.history.map((row) => ({ ...row, scope_level: row.direction === '入荷' ? 'site' : '' })),
  })
  assertTopbar(outboundPage.document)
  assertScanLayout(outboundPage.document, '出荷日')
  assert.strictEqual(outboundPage.document.querySelector('a.cs-nav-link[href="/cleaning-sort/outbound"]').getAttribute('aria-current'), 'page')
  assert.strictEqual(outboundPage.document.querySelector('a.cs-nav-link[href="/factory-flags"]').textContent, '工場フラグ')
  assert.deepStrictEqual([...outboundPage.document.querySelectorAll('a.cs-nav-link')].map((link) => link.textContent), ['入荷', '出荷', '工場フラグ', '返却済にする', 'バーコード削除', '納品書発行'])
  assert.strictEqual(outboundPage.document.querySelectorAll('input[name="cs-direction"]').length, 0)
  assert.strictEqual(outboundPage.document.getElementById('cs-group-start'), null)
  assert.ok(outboundPage.document.getElementById('cs-customer-pick'))
  assert.strictEqual(outboundPage.document.getElementById('cs-customer-pick').hidden, false)
  assert.strictEqual(outboundPage.document.getElementById('cs-scope-levels'), null)
  assert.strictEqual(outboundPage.document.getElementById('cs-scope-note'), null)
  assert.ok(outboundPage.document.getElementById('cs-customer-bar'))
  assert.ok(outboundPage.document.getElementById('cs-customer-popup'))
  assert.strictEqual(outboundPage.document.getElementById('cs-outbound-compare').hidden, true)
  assert.strictEqual(outboundPage.inboundApiCalls.length, 0)
  assert.ok(outboundPage.outboundApiCalls.includes('/api/cleaning-sort/outbound-customer'))
  assert.ok(outboundPage.document.getElementById('cs-count').textContent.includes('未確定の出荷: 0点'))
  assert.strictEqual(outboundPage.document.getElementById('cs-record-date').value, todayValue())
  assert.strictEqual(outboundPage.document.getElementById('cs-delivery-date').value, todayValue())
  assert.ok(outboundPage.document.querySelector('label[for="cs-record-date"]').textContent.includes('出荷日'))
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(outboundPage.document.getElementById('cs-pending-inbound-search'))
  scan(outboundPage.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundPage.recordCalls[0].direction, '出荷')
  assert.strictEqual(outboundPage.recordCalls[0].recorded_date, todayValue())
  assert.ok(outboundPage.document.getElementById('cs-customer-name').textContent.includes('顧客A'))
  assert.strictEqual(outboundPage.document.getElementById('cs-customer-pick').hidden, true)
  assert.strictEqual(outboundPage.document.getElementById('cs-outbound-compare').hidden, false)
  assert.ok(!outboundPage.document.getElementById('cs-outbound-inbound-rows').textContent.includes('UNIT001'))
  assert.ok(!outboundPage.document.getElementById('cs-outbound-inbound-rows').textContent.includes('UNIT002'))
  assert.strictEqual(outboundPage.document.getElementById('cs-outbound-remaining-count').textContent, '未出荷: 0点')
  assert.strictEqual(outboundPage.document.getElementById('cs-result').hidden, true)
  assert.strictEqual(outboundPage.document.getElementById('cs-result').textContent, '')
  assert.ok(outboundPage.document.querySelector('.cs-pane-scan').contains(outboundPage.document.getElementById('cs-result')))
  assert.ok(outboundPage.document.getElementById('cs-count').textContent.includes('未確定の出荷: 1点'))
  assert.ok(outboundPage.document.getElementById('cs-message').textContent.includes('記録しました'))
  const productRow = [...outboundPage.document.querySelectorAll('#cs-outbound-product-rows tr')][0]
  assert.deepStrictEqual([...productRow.children].map((cell) => cell.textContent), ['白衣', '1', '1', '◎'])
  outboundPage.document.getElementById('cs-outbound-barcodes-open').click()
  assert.strictEqual(outboundPage.document.getElementById('cs-outbound-barcodes-popup').hidden, false)
  const shippedButton = outboundPage.document.querySelector('#cs-outbound-barcode-rows [data-cancel-id]')
  assert.strictEqual(shippedButton.textContent, '出荷取消')
  assert.strictEqual(shippedButton.closest('td'), shippedButton.closest('tr').lastElementChild)
  const mismatchButton = outboundPage.document.getElementById('cs-confirm')
  assert.ok(mismatchButton)
  assert.strictEqual(mismatchButton.disabled, false)
  for (const id of ['cs-outbound-barcode-rows', 'cs-pending-inbound-rows', 'cs-outbound-product-rows']) {
    assert.ok(outboundPage.document.querySelector('#' + id + ' td'), id)
  }
  for (const table of outboundPage.document.querySelectorAll('table')) {
    assert.ok(table.classList.contains('cs-fit-table'))
    for (const cell of table.querySelectorAll('th,td')) assert.strictEqual(cell.title, cell.textContent)
  }

  const pendingBefore = outboundPage.pendingSignals.length
  shippedButton.click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.deepStrictEqual(outboundPage.confirms, ['この出荷を取り消しますか？'])
  assert.strictEqual(outboundPage.cancelled.length, 1)
  assert.strictEqual(outboundPage.document.getElementById('cs-outbound-barcode-rows').children.length, 0)
  assert.strictEqual(outboundPage.pendingSignals.length, pendingBefore + 1)
  assert.ok(outboundPage.document.getElementById('cs-count').textContent.includes('未確定の出荷: 0点'))
  assert.ok(outboundPage.document.getElementById('cs-outbound-inbound-rows').textContent.includes('UNIT001'))
  assert.strictEqual(outboundPage.document.getElementById('cs-outbound-remaining-count').textContent, '未出荷: 1点')
  assert.deepStrictEqual([...outboundPage.document.querySelector('#cs-outbound-product-rows tr').children].map((cell) => cell.textContent), ['白衣', '1', '0', '×'])
  assert.strictEqual(outboundPage.document.getElementById('cs-confirm').disabled, true)

  scan(outboundPage.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  const matchButton = outboundPage.document.getElementById('cs-confirm')
  assert.ok(matchButton)
  assert.strictEqual(matchButton.disabled, false)
  assert.deepStrictEqual([...outboundPage.document.querySelector('#cs-outbound-product-rows tr').children].map((cell) => cell.textContent), ['白衣', '1', '1', '◎'])
  outboundPage.document.getElementById('cs-delivery-date').value = ''
  matchButton.click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundPage.confirmCalls.length, 0)
  assert.strictEqual(outboundPage.document.getElementById('cs-match-message').textContent, '日付を確認してください。')
  outboundPage.document.getElementById('cs-delivery-date').value = '2026-02-30'
  matchButton.click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundPage.confirmCalls.length, 0)
  outboundPage.document.getElementById('cs-delivery-date').value = '2026-12-30'
  matchButton.click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundPage.confirmCalls.length, 1)
  assert.strictEqual(outboundPage.confirmCalls[0].delivery_date, '2026-12-30')
  assert.ok(outboundPage.confirmCalls[0].batches)
  assert.ok(outboundPage.document.getElementById('cs-confirm-rows').textContent.includes('2026-12-30'))
  for (const table of outboundPage.document.querySelectorAll('table')) {
    assert.ok(table.classList.contains('cs-fit-table'))
    for (const cell of table.querySelectorAll('th,td')) assert.strictEqual(cell.title, cell.textContent)
  }
  assert.ok(outboundPage.document.getElementById('cs-match-message').textContent.includes('納品日'))
  assert.ok(outboundPage.document.getElementById('cs-pending-inbound-rows').textContent.includes('UNIT002') || outboundPage.document.getElementById('cs-pending-inbound-rows').textContent.includes('製造'))

  const inboundConfirm = await openPage({ history: mixedHistory() })
  assert.ok(inboundConfirm.document.getElementById('cs-history-rows').textContent.includes('工場入荷'))
  assert.ok(!inboundConfirm.document.getElementById('cs-history-rows').textContent.includes('出荷'))
  assert.strictEqual(historyItems(inboundConfirm.document).length, 1)
  assert.strictEqual(inboundConfirm.document.getElementById('cs-match-rows'), null)
  assert.strictEqual(inboundConfirm.document.getElementById('cs-confirm-rows'), null)

  const confirmedShipped = await openPage({
    page: 'outbound',
    history: mixedHistory(),
    outboundCustomerId: 1,
    outboundCustomerName: '顧客A',
    outboundInboundDate: '2026-12-01',
    outboundSiteName: '札幌店',
    outboundDepartment: '営業',
    extraOutboundBarcodes: [{ id: 99, barcode: 'UNIT009', confirmed: true, confirmation_id: 5 }],
  })
  confirmedShipped.document.getElementById('cs-outbound-barcodes-open').click()
  assert.ok(confirmedShipped.document.querySelector('#cs-outbound-barcode-rows [data-cancel-id="22"]'))
  assert.ok(confirmedShipped.document.getElementById('cs-outbound-barcode-rows').textContent.includes('UNIT009'))
  assert.strictEqual(confirmedShipped.document.querySelector('#cs-outbound-barcode-rows [data-cancel-id="99"]'), null)

  const inboundNoWearer = await openPage({
    history: [{
      id: 62,
      barcode: 'WAIT001',
      direction: '入荷',
      recorded_at: '2026-12-20 10:00:00',
      customer_id: 1,
      customer_name: '顧客A',
      wearer_name: '着用者なし',
      employee_code: '',
      product_name: '白衣',
      size: '',
      department: '',
      confirmed: true,
    }],
  })
  assert.deepStrictEqual(historyCellTexts(historyItems(inboundNoWearer.document)[0]).slice(0, 9), ['WAIT001', '顧客A', '拠点未設定', '—', '—', '着用者なし', '白衣', '—', '工場入荷'])
  assert.strictEqual(historyItems(inboundNoWearer.document)[0].querySelector('.cs-history-action').textContent, '確定済')

  const missing = await openPage({ recordError: 'このバーコードは見つかりません。' })
  scan(missing.document, 'NONE')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(missing.document.getElementById('cs-message').textContent, 'このバーコードは見つかりません。')
  assert.strictEqual(missing.document.getElementById('cs-result').hidden, true)

  const pulled = await openPage({ recordError: '引き上げ洗いか廃棄してください' })
  scan(pulled.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(pulled.document.getElementById('cs-message').textContent, '引き上げ洗いか廃棄してください')
  assert.strictEqual(pulled.document.getElementById('cs-result').hidden, true)
  assert.ok(pulled.document.getElementById('cs-count').textContent.includes('入荷: 0点'))
  assert.strictEqual(historyItems(pulled.document).length, 0)

  const pulledOut = await openPage({ page: 'outbound', recordError: '引き上げ洗いか廃棄してください' })
  scan(pulledOut.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(pulledOut.document.getElementById('cs-message').textContent, '引き上げ洗いか廃棄してください')
  assert.ok(pulledOut.document.getElementById('cs-count').textContent.includes('未確定の出荷: 0点'))

  const returnFailed = await openPage({ recordError: 'このバーコードを返却済にできませんでした。' })
  scan(returnFailed.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(returnFailed.document.getElementById('cs-message').textContent, 'このバーコードを返却済にできませんでした。')
  assert.ok(!returnFailed.document.getElementById('cs-message').textContent.includes('引き上げ洗いか廃棄してください'))

  let releaseMatch
  const held = new Promise((resolve) => { releaseMatch = resolve })
  const fast = await openPage({ holdMatch: held, recordDelay: 30 })
  scan(fast.document, 'UNIT001')
  assert.strictEqual(fast.document.getElementById('cs-barcode').value, '')
  assert.strictEqual(fast.document.getElementById('cs-barcode').disabled, false)
  scan(fast.document, 'UNIT002')
  assert.strictEqual(fast.document.getElementById('cs-barcode').value, '')
  await delay(160)
  assert.strictEqual(fast.recordCalls.length, 2)
  assert.deepStrictEqual(fast.recordCalls.map((row) => row.direction), ['入荷', '入荷'])
  assert.ok(fast.document.getElementById('cs-count').textContent.includes('入荷: 2点'))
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

  const grouped = await openPage({ groupInbound: true })
  assert.strictEqual(grouped.document.getElementById('cs-customer-bar').hidden, false)
  assert.strictEqual(grouped.document.getElementById('cs-customer-pick').hidden, false)
  assert.strictEqual(grouped.customerListCalls.length, 0)
  scan(grouped.document, 'UNIT001')
  await delay(20)
  assert.strictEqual(grouped.document.getElementById('cs-customer-name').hidden, false)
  assert.strictEqual(grouped.document.getElementById('cs-customer-name').textContent, '顧客A / 札幌店')
  assert.strictEqual(grouped.document.getElementById('cs-customer-pick').hidden, true)
  assert.strictEqual(grouped.document.getElementById('cs-customer-clear').hidden, false)
  assert.strictEqual(grouped.document.getElementById('cs-site-pick').hidden, true)
  assert.strictEqual(grouped.document.getElementById('cs-site-clear').hidden, false)
  assert.strictEqual(grouped.inboundCustomer.inbound_scope_level, 'site')
  assertScopeNote(grouped.document)
  scan(grouped.document, 'UNITB01')
  await delay(20)
  assert.strictEqual(grouped.document.getElementById('cs-message').textContent, '現在読み込み中の範囲の商品ではありません')
  scan(grouped.document, 'UNIT003')
  await delay(20)
  assert.ok(grouped.document.getElementById('cs-count').textContent.includes('入荷: 2点'))
  assert.ok(!grouped.document.getElementById('cs-history-rows').textContent.includes('UNITB01'))
  assert.ok(grouped.document.getElementById('cs-history-rows').textContent.includes('UNIT003'))

  const fresh = await openPage()
  const categoryValue = fresh.document.getElementById('cs-category-value')
  const categoryPopup = fresh.document.getElementById('cs-category-popup')
  const categoryWrap = fresh.document.querySelector('.cs-category')
  assert.strictEqual(categoryWrap.hidden, true)
  assert.strictEqual(fresh.document.getElementById('cs-customer-pick').hidden, false)
  fresh.document.getElementById('cs-customer-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  fresh.document.querySelector('#cs-customer-list [data-pick-customer-id="1"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(categoryWrap.hidden, false)
  assert.strictEqual(categoryValue.textContent, 'すべて')
  assert.strictEqual(categoryPopup.hidden, true)
  fresh.document.getElementById('cs-category-pick').click()
  assert.strictEqual(categoryPopup.hidden, false)
  assert.deepStrictEqual([...categoryPopup.querySelectorAll('[data-pick-category]')].map((button) => button.textContent), ['すべて', 'レンタル', 'リース', 'CL'])
  categoryPopup.querySelector('[data-pick-category="レンタル"]').click()
  await delay(20)
  assert.deepStrictEqual(fresh.customerCalls[0], { action: 'select', customer_id: 1 })
  assert.deepStrictEqual(fresh.customerCalls[1], { action: 'select_category', category: 'レンタル' })
  assert.strictEqual(categoryPopup.hidden, true)
  assert.strictEqual(categoryValue.textContent, 'レンタル')
  scan(fresh.document, 'UNIT003')
  await delay(20)
  assert.strictEqual(fresh.document.getElementById('cs-message').textContent, '選んだ区分の商品ではありません')
  assert.ok(!fresh.document.getElementById('cs-history-rows').textContent.includes('UNIT003'))
  scan(fresh.document, 'UNIT001')
  await delay(20)
  assert.strictEqual(fresh.document.getElementById('cs-customer-name').textContent, '顧客A')
  assert.strictEqual(categoryValue.textContent, 'レンタル')
  assert.strictEqual(categoryWrap.hidden, false)
  const reopened = await openPage({ inboundCategory: fresh.inboundCustomer.inbound_category })
  assert.strictEqual(reopened.document.getElementById('cs-category-value').textContent, 'レンタル')
  assert.strictEqual(reopened.document.querySelector('.cs-category').hidden, true)

  const outboundFree = await openPage({ page: 'outbound' })
  scan(outboundFree.document, 'UNITB01')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundFree.recordCalls[0].direction, '出荷')
  assert.strictEqual(outboundFree.document.getElementById('cs-message').textContent, '入荷時の区分けは残っていません')
  assert.ok(outboundFree.document.getElementById('cs-count').textContent.includes('未確定の出荷: 0点'))
  outboundFree.document.getElementById('cs-outbound-barcodes-open').click()
  assert.ok(!outboundFree.document.getElementById('cs-outbound-barcode-rows').textContent.includes('UNITB01'))

  fresh.document.getElementById('cs-customer-clear').click()
  await delay(20)
  assert.deepStrictEqual(fresh.customerCalls[fresh.customerCalls.length - 1], { action: 'clear' })
  assert.strictEqual(fresh.document.getElementById('cs-customer-name').hidden, true)
  assert.strictEqual(categoryWrap.hidden, true)
  assert.strictEqual(categoryValue.textContent, 'すべて')
  scan(fresh.document, 'UNITB01')
  await delay(20)
  assert.ok(fresh.document.getElementById('cs-history-rows').textContent.includes('UNITB01'))
  assert.strictEqual(fresh.document.getElementById('cs-customer-name').textContent, '顧客B / 函館店')

  const queued = await openPage({ recordDelay: 30 })
  scan(queued.document, 'UNIT001')
  assert.strictEqual(queued.document.getElementById('cs-barcode').value, '')
  assert.strictEqual(queued.document.getElementById('cs-barcode').disabled, false)
  scan(queued.document, 'UNIT002')
  assert.strictEqual(queued.document.getElementById('cs-barcode').disabled, false)
  await delay(90)
  assert.strictEqual(queued.recordCalls.length, 2)
  assert.ok(queued.document.getElementById('cs-count').textContent.includes('入荷: 2点'))

  const picked = await openPage({
    page: 'outbound',
    history: [{
      id: 71,
      barcode: 'UNITB01',
      direction: '入荷',
      recorded_at: '2026-12-01 10:00:00',
      customer_id: 2,
      customer_name: '顧客B',
      wearer_name: '着用者D',
      product_name: '白衣',
      size: 'M',
      site_name: '函館店',
      site_id: 'site2',
      department: '営業',
      scope_level: 'customer',
      confirmed: false,
    }],
  })
  scan(picked.document, 'UNITB01')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(picked.document.getElementById('cs-count').textContent.includes('未確定の出荷: 1点'))
  assert.strictEqual(picked.document.getElementById('cs-inbound-scope').textContent, '入荷時の区分け: 部署まで')
  const inboundPick = await openPage()
  assert.strictEqual(inboundPick.document.getElementById('cs-customer-bar').hidden, false)
  inboundPick.document.getElementById('cs-customer-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundPick.customerListCalls.length, 1)
  assert.strictEqual(inboundPick.document.getElementById('cs-customer-popup').hidden, false)
  inboundPick.document.getElementById('cs-customer-search').value = '顧客B'
  inboundPick.document.getElementById('cs-customer-search').dispatchEvent(new inboundPick.document.defaultView.Event('input'))
  assert.ok(inboundPick.document.getElementById('cs-customer-list').textContent.includes('顧客B'))
  assert.ok(!inboundPick.document.getElementById('cs-customer-list').textContent.includes('顧客A'))
  inboundPick.document.querySelector('#cs-customer-list [data-pick-customer-id="2"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.deepStrictEqual(inboundPick.customerCalls[0], { action: 'select', customer_id: 2 })
  assert.strictEqual(inboundPick.document.getElementById('cs-customer-popup').hidden, true)
  assert.strictEqual(inboundPick.document.getElementById('cs-customer-name').textContent, '顧客B')
  assert.strictEqual(inboundPick.document.querySelector('.cs-category').hidden, false)
  scan(inboundPick.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundPick.document.getElementById('cs-message').textContent, '現在読み込み中の範囲の商品ではありません')
  scan(inboundPick.document, 'UNITB01')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(inboundPick.document.getElementById('cs-history-rows').textContent.includes('UNITB01'))
  inboundPick.document.getElementById('cs-customer-clear').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundPick.document.querySelector('.cs-category').hidden, true)
  scan(inboundPick.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundPick.document.getElementById('cs-customer-name').textContent, '顧客A / 札幌店')

  const inboundKeeps = await openPage()
  inboundKeeps.document.getElementById('cs-customer-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  inboundKeeps.document.querySelector('#cs-customer-list [data-pick-customer-id="1"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundKeeps.document.getElementById('cs-customer-name').textContent, '顧客A')
  const outboundSeparate = await openPage({
    page: 'outbound',
    history: [{
      id: 72,
      barcode: 'UNIT001',
      direction: '入荷',
      recorded_at: '2026-12-01 10:00:00',
      customer_id: 1,
      customer_name: '顧客A',
      wearer_name: '着用者A',
      product_name: '白衣',
      size: 'M',
      site_name: '札幌店',
      site_id: 'site1',
      department: '営業',
      scope_level: 'customer',
      confirmed: false,
    }],
  })
  assert.ok(outboundSeparate.document.getElementById('cs-customer-pick'))
  assert.strictEqual(outboundSeparate.document.getElementById('cs-customer-pick').hidden, false)
  assert.strictEqual(outboundSeparate.document.getElementById('cs-customer-name').hidden, true)
  assert.strictEqual(outboundSeparate.outboundCustomer.outbound_customer_id, null)
  scan(outboundSeparate.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundSeparate.document.getElementById('cs-customer-name').hidden, false)
  assert.strictEqual(outboundSeparate.document.getElementById('cs-inbound-scope').textContent, '入荷時の区分け: 部署まで')
  assert.strictEqual(outboundSeparate.outboundCustomer.outbound_customer_id, 1)
  outboundSeparate.document.getElementById('cs-outbound-barcodes-open').click()
  assert.ok(outboundSeparate.document.getElementById('cs-outbound-barcode-rows').textContent.includes('UNIT001'))

  const outboundCustomerPick = await openPage({
    page: 'outbound',
    history: [
      {
        id: 73,
        barcode: 'UNIT001',
        direction: '入荷',
        recorded_at: '2026-12-01 10:00:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者A',
        product_name: '白衣',
        size: 'M',
        site_name: '札幌店',
        site_id: 'site1',
        department: '営業',
        scope_level: 'customer',
        confirmed: false,
      },
      {
        id: 74,
        barcode: 'UNIT002',
        direction: '入荷',
        recorded_at: '2026-12-01 10:01:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者B',
        product_name: '白衣',
        size: 'M',
        site_name: '札幌店',
        site_id: 'site1',
        department: '製造',
        scope_level: 'customer',
        confirmed: false,
      },
      {
        id: 75,
        barcode: 'UNITB01',
        direction: '入荷',
        recorded_at: '2026-12-01 10:02:00',
        customer_id: 2,
        customer_name: '顧客B',
        wearer_name: '着用者D',
        product_name: '白衣',
        size: 'M',
        site_name: '函館店',
        site_id: 'site2',
        department: '営業',
        scope_level: 'customer',
        confirmed: false,
      },
    ],
  })
  assert.strictEqual(outboundCustomerPick.document.getElementById('cs-outbound-compare').hidden, true)
  outboundCustomerPick.document.getElementById('cs-customer-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundCustomerPick.document.getElementById('cs-customer-popup').hidden, false)
  outboundCustomerPick.document.getElementById('cs-customer-search').value = '顧客A'
  outboundCustomerPick.document.getElementById('cs-customer-search').dispatchEvent(new outboundCustomerPick.document.defaultView.Event('input'))
  assert.ok(outboundCustomerPick.document.getElementById('cs-customer-list').textContent.includes('顧客A'))
  assert.ok(!outboundCustomerPick.document.getElementById('cs-customer-list').textContent.includes('顧客B'))
  outboundCustomerPick.document.querySelector('#cs-customer-list [data-pick-customer-id="1"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.deepStrictEqual(outboundCustomerPick.outboundCustomerCalls[0], { action: 'select', customer_id: 1 })
  assert.ok(outboundCustomerPick.document.getElementById('cs-customer-name').textContent.includes('顧客A'))
  assert.strictEqual(outboundCustomerPick.document.getElementById('cs-customer-pick').hidden, true)
  assert.strictEqual(outboundCustomerPick.document.getElementById('cs-customer-clear').hidden, false)
  assert.strictEqual(outboundCustomerPick.document.getElementById('cs-outbound-compare').hidden, true)
  outboundCustomerPick.document.getElementById('cs-pending-inbound-date').value = ''
  outboundCustomerPick.document.getElementById('cs-pending-inbound-date').dispatchEvent(new outboundCustomerPick.window.Event('change', { bubbles: true }))
  await delay(0)
  await delay(0)
  await delay(20)
  const filteredPending = [...outboundCustomerPick.document.querySelectorAll('#cs-pending-inbound-rows tr')].map((row) => row.children[0].textContent)
  assert.deepStrictEqual(filteredPending, ['顧客A', '顧客A'])
  outboundCustomerPick.document.querySelector('#cs-pending-inbound-rows tr').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundCustomerPick.document.getElementById('cs-outbound-compare').hidden, false)
  const pickedInbound = outboundCustomerPick.document.getElementById('cs-outbound-inbound-rows').textContent
  assert.ok(pickedInbound.includes('UNIT001') || pickedInbound.includes('UNIT002'))
  assert.ok(!pickedInbound.includes('UNITB01'))
  scan(outboundCustomerPick.document, pickedInbound.includes('UNIT001') ? 'UNIT001' : 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundCustomerPick.document.getElementById('cs-inbound-scope').textContent, '入荷時の区分け: 部署まで')
  assert.strictEqual(outboundCustomerPick.document.getElementById('cs-outbound-remaining-count').textContent, '未出荷: 0点')
  outboundCustomerPick.document.getElementById('cs-outbound-barcodes-open').click()
  const shippedRow = [...outboundCustomerPick.document.querySelectorAll('#cs-outbound-barcode-rows tr')][0]
  shippedRow.querySelector('[data-cancel-id]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundCustomerPick.document.getElementById('cs-outbound-remaining-count').textContent, '未出荷: 1点')
  outboundCustomerPick.document.getElementById('cs-customer-clear').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundCustomerPick.document.getElementById('cs-outbound-compare').hidden, true)
  assert.strictEqual(outboundCustomerPick.document.getElementById('cs-customer-pick').hidden, false)

  const outboundSitePick = await openPage({
    page: 'outbound',
    history: [
      {
        id: 76,
        barcode: 'UNIT001',
        direction: '入荷',
        recorded_at: '2026-12-01 10:00:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者A',
        product_name: '白衣',
        size: 'M',
        site_name: '札幌店',
        site_id: 'site1',
        department: '営業',
        scope_level: 'site',
        confirmed: false,
      },
      {
        id: 77,
        barcode: 'UNITS2',
        direction: '入荷',
        recorded_at: '2026-12-01 10:01:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者S',
        product_name: '白衣',
        size: 'M',
        site_name: '旭川店',
        site_id: 'site1b',
        department: '営業',
        scope_level: 'site',
        confirmed: false,
      },
    ],
  })
  outboundSitePick.document.getElementById('cs-customer-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  outboundSitePick.document.querySelector('#cs-customer-list [data-pick-customer-id="1"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundSitePick.document.getElementById('cs-outbound-compare').hidden, true)
  outboundSitePick.document.getElementById('cs-pending-inbound-date').value = ''
  outboundSitePick.document.getElementById('cs-pending-inbound-date').dispatchEvent(new outboundSitePick.window.Event('change', { bubbles: true }))
  await delay(0)
  await delay(0)
  await delay(20)
  const siteRows = [...outboundSitePick.document.querySelectorAll('#cs-pending-inbound-rows tr')]
  assert.strictEqual(siteRows.length, 2)
  siteRows.find((row) => row.textContent.includes('札幌店')).click()
  await delay(0)
  await delay(0)
  await delay(20)
  const sitePickedInbound = outboundSitePick.document.getElementById('cs-outbound-inbound-rows').textContent
  assert.ok(sitePickedInbound.includes('UNIT001'))
  assert.ok(!sitePickedInbound.includes('UNITS2'))
  assert.strictEqual(outboundSitePick.document.getElementById('cs-outbound-remaining-count').textContent, '未出荷: 1点')
  scan(outboundSitePick.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundSitePick.document.getElementById('cs-inbound-scope').textContent, '入荷時の区分け: 部署まで')
  assert.ok(!outboundSitePick.document.getElementById('cs-outbound-inbound-rows').textContent.includes('UNITS2'))
  assert.strictEqual(outboundSitePick.document.getElementById('cs-outbound-remaining-count').textContent, '未出荷: 0点')
  scan(outboundSitePick.document, 'UNITS2')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundSitePick.document.getElementById('cs-message').textContent, '選択中のまとまりのバーコードではありません。')

  const outboundCustomerLevel = await openPage({
    page: 'outbound',
    history: [
      {
        id: 78,
        barcode: 'UNIT001',
        direction: '入荷',
        recorded_at: '2026-12-01 10:00:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者A',
        product_name: '白衣',
        size: 'M',
        site_name: '札幌店',
        site_id: 'site1',
        department: '営業',
        scope_level: 'customer',
        confirmed: false,
      },
      {
        id: 79,
        barcode: 'UNITS2',
        direction: '入荷',
        recorded_at: '2026-12-01 10:01:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者S',
        product_name: '白衣',
        size: 'M',
        site_name: '旭川店',
        site_id: 'site1b',
        department: '営業',
        scope_level: 'customer',
        confirmed: false,
      },
    ],
  })
  scan(outboundCustomerLevel.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundCustomerLevel.document.getElementById('cs-inbound-scope').textContent, '入荷時の区分け: 部署まで')
  scan(outboundCustomerLevel.document, 'UNITS2')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundCustomerLevel.document.getElementById('cs-message').textContent, '選択中のまとまりのバーコードではありません。')
  outboundCustomerLevel.document.getElementById('cs-outbound-barcodes-open').click()
  assert.ok(!outboundCustomerLevel.document.getElementById('cs-outbound-barcode-rows').textContent.includes('UNITS2'))

  const outboundPick = await openPage({
    page: 'outbound',
    history: [
      {
        id: 31,
        barcode: 'UNIT001',
        direction: '入荷',
        recorded_at: '2026-12-01 10:00:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者A',
        product_name: '白衣',
        size: 'M',
        site_name: '札幌店',
        site_id: 'site1',
        department: '営業',
        scope_level: 'customer',
        confirmed: false,
      },
      {
        id: 32,
        barcode: 'UNITP01',
        direction: '入荷',
        recorded_at: '2026-12-01 10:01:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者P',
        product_name: 'パンツ',
        size: 'M',
        site_name: '札幌店',
        site_id: 'site1',
        department: '営業',
        scope_level: 'customer',
        confirmed: false,
      },
      {
        id: 33,
        barcode: 'UNIT002',
        direction: '出荷',
        recorded_at: '2026-12-01 11:00:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者B',
        product_name: '白衣',
        size: 'M',
        site_name: '札幌店',
        confirmed: false,
      },
    ],
  })
  scan(outboundPick.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundPick.document.getElementById('cs-inbound-scope').textContent, '入荷時の区分け: 部署まで')
  assert.ok(outboundPick.document.getElementById('cs-customer-name').textContent.includes('顧客A'))
  assert.strictEqual(outboundPick.document.getElementById('cs-outbound-compare').hidden, false)
  assert.ok(outboundPick.document.getElementById('cs-outbound-product-rows'))
  assert.ok(!outboundPick.document.body.textContent.includes('出荷済み'))
  const inboundList = outboundPick.document.getElementById('cs-outbound-inbound-rows').textContent
  assert.ok(!inboundList.includes('UNIT001'))
  assert.ok(inboundList.includes('UNITP01'))
  assert.ok(!inboundList.includes('着用者A'))
  assert.ok(inboundList.includes('着用者P'))
  assert.ok(!inboundList.includes('白衣'))
  assert.ok(inboundList.includes('パンツ'))
  assert.ok(inboundList.includes('M'))
  assert.strictEqual(outboundPick.document.querySelectorAll('#cs-outbound-inbound-rows tr').length, 1)
  assert.strictEqual(outboundPick.document.getElementById('cs-outbound-remaining-count').textContent, '未出荷: 1点')
  outboundPick.document.getElementById('cs-outbound-barcodes-open').click()
  assert.ok(outboundPick.document.getElementById('cs-outbound-barcode-rows').textContent.includes('UNIT001'))
  scan(outboundPick.document, 'UNITB01')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundPick.document.getElementById('cs-message').textContent, '現在読み込み中の範囲の商品ではありません')
  assert.ok(!outboundPick.document.getElementById('cs-outbound-barcode-rows').textContent.includes('UNITB01'))
  scan(outboundPick.document, 'UNITP01')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundPick.document.querySelectorAll('#cs-outbound-inbound-rows tr').length, 0)
  assert.strictEqual(outboundPick.document.getElementById('cs-outbound-remaining-count').textContent, '未出荷: 0点')
  const shipped = outboundPick.document.getElementById('cs-outbound-barcode-rows').textContent
  assert.ok(shipped.includes('UNIT001'))
  assert.ok(shipped.includes('UNITP01'))
  assert.ok(!shipped.includes('UNIT002'))
  outboundPick.document.getElementById('cs-customer-clear').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.deepStrictEqual(outboundPick.outboundCustomerCalls[outboundPick.outboundCustomerCalls.length - 1], { action: 'clear' })
  assert.strictEqual(outboundPick.document.getElementById('cs-outbound-compare').hidden, true)
  assert.strictEqual(outboundPick.document.getElementById('cs-inbound-scope').hidden, true)

  const outboundReload = await openPage({
    page: 'outbound',
    outboundLevel: 'customer',
    outboundCustomerId: 1,
    outboundCustomerName: '顧客A',
    outboundInboundDate: '2026-12-01',
    outboundSiteName: '札幌店',
    history: [
      {
        id: 41,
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
    ],
  })
  assert.ok(outboundReload.document.getElementById('cs-customer-name').textContent.includes('顧客A'))
  assert.strictEqual(outboundReload.document.getElementById('cs-outbound-compare').hidden, false)
  assert.ok(outboundReload.document.getElementById('cs-outbound-inbound-rows').textContent.includes('UNIT001'))
  assert.strictEqual(outboundReload.document.getElementById('cs-outbound-remaining-count').textContent, '未出荷: 1点')
  assert.strictEqual(outboundReload.document.getElementById('cs-customer-pick').hidden, true)

  const outboundNoInbound = await openPage({
    page: 'outbound',
    outboundLevel: 'customer',
    outboundCustomerId: 1,
    outboundCustomerName: '顧客A',
  })
  assert.strictEqual(outboundNoInbound.document.getElementById('cs-outbound-compare').hidden, true)

  const displayCatalog = {
    UNIT001: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者A', product_name: '顧客Aの白衣', size: 'M', site_id: 'site1', site_name: '札幌店', department: '営業', category: 'レンタル' },
    UNITB01: { customer_id: 2, customer_name: '顧客B', wearer_name: '着用者D', product_name: '顧客Bの白衣', size: 'M', site_id: 'site2', site_name: '函館店', department: '営業', category: 'レンタル' },
    UNITP01: { customer_id: 1, customer_name: '顧客A', wearer_name: '着用者P', product_name: '顧客Aの白衣', size: 'M', site_id: 'site1', site_name: '札幌店', department: '営業', category: 'レンタル' },
  }
  const inboundDisplay = await openPage({ catalog: displayCatalog })
  scan(inboundDisplay.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  const inboundDisplayResult = inboundDisplay.document.getElementById('cs-result').textContent
  assert.ok(inboundDisplayResult.includes('顧客Aの白衣'))
  assert.ok(!inboundDisplayResult.includes('顧客Bの白衣'))
  assert.ok(inboundDisplay.document.getElementById('cs-history-rows').textContent.includes('顧客Aの白衣'))
  assert.ok(!inboundDisplay.document.getElementById('cs-history-rows').textContent.includes('顧客Bの白衣'))

  const outboundDisplay = await openPage({
    page: 'outbound',
    catalog: displayCatalog,
    outboundLevel: 'customer',
    outboundCustomerId: 1,
    outboundCustomerName: '顧客A',
    history: [
      {
        id: 51,
        barcode: 'UNIT001',
        direction: '入荷',
        recorded_at: '2026-12-01 10:00:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者A',
        product_name: '顧客Aの白衣',
        size: 'M',
        site_name: '札幌店',
        confirmed: false,
      },
      {
        id: 52,
        barcode: 'UNITP01',
        direction: '入荷',
        recorded_at: '2026-12-01 10:01:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者P',
        product_name: '顧客Aの白衣',
        size: 'M',
        site_name: '札幌店',
        confirmed: false,
      },
    ],
  })
  scan(outboundDisplay.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundDisplay.document.getElementById('cs-result').hidden, true)
  assert.strictEqual(outboundDisplay.document.getElementById('cs-result').textContent, '')
  outboundDisplay.document.getElementById('cs-outbound-barcodes-open').click()
  assert.ok(outboundDisplay.document.getElementById('cs-outbound-barcode-rows').textContent.includes('顧客Aの白衣'))
  assert.ok(outboundDisplay.document.getElementById('cs-outbound-product-rows').textContent.includes('顧客Aの白衣'))
  assert.ok(!outboundDisplay.document.getElementById('cs-outbound-product-rows').textContent.includes('顧客Bの白衣'))
  assert.ok(!outboundDisplay.document.getElementById('cs-outbound-inbound-rows').textContent.includes('UNIT001'))
  assert.ok(outboundDisplay.document.getElementById('cs-outbound-inbound-rows').textContent.includes('UNITP01'))
  assert.strictEqual(outboundDisplay.document.getElementById('cs-outbound-remaining-count').textContent, '未出荷: 1点')
  assert.ok(outboundDisplay.document.getElementById('cs-outbound-barcode-rows').textContent.includes('顧客Aの白衣'))
  assert.ok(!outboundDisplay.document.getElementById('cs-outbound-barcode-rows').textContent.includes('顧客Bの白衣'))

  const countMatchBarcodeMiss = await openPage({
    page: 'outbound',
    outboundCustomerId: 1,
    outboundCustomerName: '顧客A',
    outboundInboundDate: '2026-12-01',
    outboundSiteName: '札幌店',
    history: [
      {
        id: 61,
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
        id: 62,
        barcode: 'UNIT002',
        direction: '出荷',
        recorded_at: '2026-12-01 11:00:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者B',
        product_name: '白衣',
        size: 'M',
        site_name: '札幌店',
        confirmed: false,
      },
      {
        id: 63,
        barcode: 'UNITP01',
        direction: '出荷',
        recorded_at: '2026-12-01 11:01:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者P',
        product_name: 'パンツ',
        size: 'M',
        site_name: '札幌店',
        confirmed: false,
      },
    ],
  })
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(countMatchBarcodeMiss.document.getElementById('cs-outbound-product-rows'))
  assert.deepStrictEqual([...countMatchBarcodeMiss.document.querySelector('#cs-outbound-product-rows tr').children].map((cell) => cell.textContent), ['白衣', '1', '0', '×'])
  countMatchBarcodeMiss.document.getElementById('cs-outbound-barcodes-open').click()
  assert.ok(!countMatchBarcodeMiss.document.getElementById('cs-outbound-barcode-rows').textContent.includes('UNITP01'))
  assert.strictEqual(countMatchBarcodeMiss.document.getElementById('cs-confirm').disabled, true)
  assert.strictEqual(countMatchBarcodeMiss.document.getElementById('cs-outbound-remaining-count').textContent, '未出荷: 1点')

  const inboundNoLevel = await openPage()
  assert.strictEqual(inboundNoLevel.document.getElementById('cs-customer-pick').hidden, false)
  scan(inboundNoLevel.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(inboundNoLevel.document.getElementById('cs-history-rows').textContent.includes('UNIT001'))
  assert.ok(inboundNoLevel.document.getElementById('cs-customer-name').textContent.includes('顧客A'))
  assert.ok(inboundNoLevel.document.getElementById('cs-customer-name').textContent.includes('札幌店'))
  assert.ok(!inboundNoLevel.document.getElementById('cs-customer-name').textContent.includes('営業'))
  assert.strictEqual(inboundNoLevel.inboundCustomer.inbound_scope_level, 'site')
  assert.strictEqual(inboundNoLevel.inboundCustomer.inbound_department, '')
  inboundNoLevel.document.getElementById('cs-customer-clear').click()
  await delay(20)
  scan(inboundNoLevel.document, 'WAIT001')
  await delay(20)
  assert.strictEqual(inboundNoLevel.document.getElementById('cs-message').textContent, '入荷を記録しました。')
  assert.strictEqual(inboundNoLevel.document.getElementById('cs-customer-name').textContent, '顧客A')

  const outboundNoLevel = await openPage({
    page: 'outbound',
    history: [{
      id: 81,
      barcode: 'UNIT001',
      direction: '入荷',
      recorded_at: '2026-12-01 10:00:00',
      customer_id: 1,
      customer_name: '顧客A',
      wearer_name: '着用者A',
      product_name: '白衣',
      size: 'M',
      site_name: '札幌店',
      site_id: 'site1',
      department: '営業',
      scope_level: 'site',
      confirmed: false,
    }],
  })
  scan(outboundNoLevel.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundNoLevel.document.getElementById('cs-inbound-scope').textContent, '入荷時の区分け: 部署まで')
  assert.ok(outboundNoLevel.document.getElementById('cs-customer-name').textContent.includes('顧客A'))
  scan(outboundNoLevel.document, 'UNITS2')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundNoLevel.document.getElementById('cs-message').textContent, '入荷時の区分けは残っていません')
  outboundNoLevel.document.getElementById('cs-outbound-barcodes-open').click()
  assert.ok(!outboundNoLevel.document.getElementById('cs-outbound-barcode-rows').textContent.includes('UNITS2'))
  scan(outboundNoLevel.document, 'UNITB01')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundNoLevel.document.getElementById('cs-message').textContent, '現在読み込み中の範囲の商品ではありません')

  const inboundSite = await openPage()
  inboundSite.document.getElementById('cs-customer-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  inboundSite.document.querySelector('#cs-customer-list [data-pick-customer-id="1"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundSite.document.getElementById('cs-site-pick').hidden, false)
  inboundSite.document.getElementById('cs-site-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  inboundSite.document.querySelector('#cs-customer-list [data-pick-site-id="site1"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(inboundSite.document.getElementById('cs-customer-name').textContent.includes('札幌店'))
  scan(inboundSite.document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(inboundSite.document.getElementById('cs-history-rows').textContent.includes('UNIT002'))
  scan(inboundSite.document, 'UNITS2')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundSite.document.getElementById('cs-message').textContent, '現在読み込み中の範囲の商品ではありません')

  const inboundCustomerOnly = await openPage()
  inboundCustomerOnly.document.getElementById('cs-customer-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  inboundCustomerOnly.document.querySelector('#cs-customer-list [data-pick-customer-id="1"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundCustomerOnly.document.getElementById('cs-site-pick').hidden, false)
  scan(inboundCustomerOnly.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundCustomerOnly.inboundCustomer.inbound_scope_level, 'customer')
  assert.strictEqual(inboundCustomerOnly.document.getElementById('cs-customer-name').textContent, '顧客A')
  scan(inboundCustomerOnly.document, 'UNITS2')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(inboundCustomerOnly.document.getElementById('cs-history-rows').textContent.includes('UNITS2'))

  const inboundDept = await openPage()
  inboundDept.document.getElementById('cs-customer-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  inboundDept.document.querySelector('#cs-customer-list [data-pick-customer-id="1"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  inboundDept.document.getElementById('cs-site-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  inboundDept.document.querySelector('#cs-customer-list [data-pick-site-id="site1"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundDept.document.getElementById('cs-department-pick').hidden, false)
  inboundDept.document.getElementById('cs-department-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  inboundDept.document.querySelector('#cs-customer-list [data-pick-department="営業"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.ok(inboundDept.document.getElementById('cs-customer-name').textContent.includes('営業'))
  assert.strictEqual(inboundDept.inboundCustomer.inbound_scope_level, 'department')
  scan(inboundDept.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  scan(inboundDept.document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundDept.document.getElementById('cs-message').textContent, '現在読み込み中の範囲の商品ではありません')

  const inboundKeepsScope = await openPage({ inboundCustomerId: 1, inboundCustomerName: '顧客A', inboundLevel: 'customer' })
  scan(inboundKeepsScope.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  const outboundKeepsScope = await openPage({ page: 'outbound' })
  assert.strictEqual(outboundKeepsScope.document.getElementById('cs-scope-levels'), null)
  assert.strictEqual(outboundKeepsScope.document.getElementById('cs-inbound-scope').hidden, true)
  assert.strictEqual(outboundKeepsScope.outboundCustomer.outbound_customer_id, null)

  const inboundSwitch = await openPage({
    inboundLevel: 'department',
    inboundCustomerId: 1,
    inboundCustomerName: '顧客A',
    inboundSiteId: 'site1',
    inboundSiteName: '札幌店',
    inboundDepartment: '営業',
  })
  assert.strictEqual(inboundSwitch.document.getElementById('cs-department-clear').hidden, false)
  assert.strictEqual(inboundSwitch.document.getElementById('cs-site-clear').hidden, false)
  inboundSwitch.document.getElementById('cs-department-clear').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_scope_level, 'site')
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_customer_id, 1)
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_site_id, 'site1')
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_department, '')
  assert.ok(inboundSwitch.document.getElementById('cs-customer-name').textContent.includes('顧客A'))
  assert.ok(inboundSwitch.document.getElementById('cs-customer-name').textContent.includes('札幌店'))
  assert.ok(!inboundSwitch.document.getElementById('cs-customer-name').textContent.includes('営業'))
  inboundSwitch.document.getElementById('cs-site-clear').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_scope_level, 'customer')
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_customer_id, 1)
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_site_id, '')
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_department, '')
  inboundSwitch.document.getElementById('cs-site-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  inboundSwitch.document.querySelector('#cs-customer-list [data-pick-site-id="site1"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  inboundSwitch.document.getElementById('cs-department-pick').click()
  await delay(0)
  await delay(0)
  await delay(20)
  inboundSwitch.document.querySelector('#cs-customer-list [data-pick-department="営業"]').click()
  await delay(0)
  await delay(0)
  await delay(20)
  inboundSwitch.document.getElementById('cs-site-clear').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_scope_level, 'customer')
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_site_id, '')
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_department, '')
  inboundSwitch.document.getElementById('cs-customer-clear').click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_scope_level, '')
  assert.strictEqual(inboundSwitch.inboundCustomer.inbound_customer_id, null)
  assert.strictEqual(inboundSwitch.document.getElementById('cs-customer-pick').hidden, false)

  const outboundMissingScope = await openPage({
    page: 'outbound',
    history: [{
      id: 91,
      barcode: 'UNIT001',
      direction: '入荷',
      recorded_at: '2026-12-01 10:00:00',
      customer_id: 1,
      customer_name: '顧客A',
      wearer_name: '着用者A',
      product_name: '白衣',
      size: 'M',
      site_name: '札幌店',
      site_id: 'site1',
      department: '営業',
      scope_level: '',
      confirmed: false,
    }],
  })
  scan(outboundMissingScope.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundMissingScope.document.getElementById('cs-message').textContent, '出荷を記録しました。')
  assert.strictEqual(outboundMissingScope.records.length, 1)

  const outboundDepartment = await openPage({
    page: 'outbound',
    history: [{
      id: 92,
      barcode: 'UNIT001',
      direction: '入荷',
      recorded_at: '2026-12-01 10:00:00',
      customer_id: 1,
      customer_name: '顧客A',
      wearer_name: '着用者A',
      product_name: '白衣',
      size: 'M',
      site_name: '札幌店',
      site_id: 'site1',
      department: '営業',
      scope_level: 'department',
      confirmed: false,
    }],
  })
  scan(outboundDepartment.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundDepartment.document.getElementById('cs-inbound-scope').textContent, '入荷時の区分け: 部署まで')
  assert.ok(outboundDepartment.document.getElementById('cs-customer-name').textContent.includes('顧客A'))
  scan(outboundDepartment.document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundDepartment.document.getElementById('cs-message').textContent, '入荷時の区分けは残っていません')
  outboundDepartment.document.getElementById('cs-outbound-barcodes-open').click()
  assert.ok(!outboundDepartment.document.getElementById('cs-outbound-barcode-rows').textContent.includes('UNIT002'))

  const inboundDatePage = await openPage()
  assert.strictEqual(inboundDatePage.document.getElementById('cs-record-date').value, todayValue())
  inboundDatePage.document.getElementById('cs-record-date').value = '2026-12-20'
  scan(inboundDatePage.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundDatePage.recordCalls[0].recorded_date, '2026-12-20')
  assert.ok(inboundDatePage.document.getElementById('cs-history-rows').textContent.includes('UNIT001'))
  assert.ok(inboundDatePage.document.getElementById('cs-history-rows').textContent.includes('工場入荷'))
  scan(inboundDatePage.document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(inboundDatePage.recordCalls[1].recorded_date, '2026-12-20')
  assert.strictEqual(inboundDatePage.document.getElementById('cs-record-date').value, '2026-12-20')

  const outboundDatePage = await openPage({ page: 'outbound', history: inboundHistory(['UNIT001', 'UNIT002']) })
  assert.strictEqual(outboundDatePage.document.getElementById('cs-record-date').value, todayValue())
  outboundDatePage.document.getElementById('cs-record-date').value = '2026-12-21'
  outboundDatePage.document.getElementById('cs-pending-inbound-date').value = ''
  outboundDatePage.document.getElementById('cs-pending-inbound-date').dispatchEvent(new outboundDatePage.window.Event('change', { bubbles: true }))
  await delay(0)
  await delay(0)
  await delay(20)
  scan(outboundDatePage.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundDatePage.recordCalls[0].recorded_date, '2026-12-21')
  assert.ok(outboundDatePage.document.getElementById('cs-pending-inbound-rows').textContent.includes('2026-12-01'))
  assert.ok(!outboundDatePage.document.getElementById('cs-pending-inbound-rows').textContent.includes('2026-12-21'))
  scan(outboundDatePage.document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(outboundDatePage.recordCalls[1].recorded_date, '2026-12-21')

  const inboundIndependent = await openPage()
  inboundIndependent.document.getElementById('cs-record-date').value = '2026-12-20'
  const outboundIndependent = await openPage({ page: 'outbound' })
  assert.strictEqual(outboundIndependent.document.getElementById('cs-record-date').value, todayValue())
  outboundIndependent.document.getElementById('cs-record-date').value = '2026-12-21'
  assert.strictEqual(inboundIndependent.document.getElementById('cs-record-date').value, '2026-12-20')

  const inboundDateReload = await openPage()
  assert.strictEqual(inboundDateReload.document.getElementById('cs-record-date').value, todayValue())
  const outboundDateReload = await openPage({ page: 'outbound' })
  assert.strictEqual(outboundDateReload.document.getElementById('cs-record-date').value, todayValue())

  const invalidDatePage = await openPage()
  invalidDatePage.document.getElementById('cs-record-date').value = ''
  scan(invalidDatePage.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(invalidDatePage.recordCalls.length, 0)
  assert.strictEqual(invalidDatePage.document.getElementById('cs-message').textContent, '日付を確認してください。')
  assert.strictEqual(invalidDatePage.document.getElementById('cs-barcode').value, '')
  assert.strictEqual(invalidDatePage.document.getElementById('cs-history-rows').textContent.includes('UNIT001'), false)
  invalidDatePage.document.getElementById('cs-record-date').value = '2026-02-30'
  scan(invalidDatePage.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(invalidDatePage.recordCalls.length, 0)
  assert.strictEqual(invalidDatePage.document.getElementById('cs-message').textContent, '日付を確認してください。')
  assert.strictEqual(invalidDatePage.document.getElementById('cs-barcode').value, '')
  invalidDatePage.document.getElementById('cs-record-date').value = todayValue()
  scan(invalidDatePage.document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(invalidDatePage.recordCalls.length, 1)
  assert.strictEqual(invalidDatePage.recordCalls[0].barcode, 'UNIT002')
  assert.ok(!invalidDatePage.recordCalls[0].barcode.includes('UNIT001'))

  const invalidOutboundDate = await openPage({ page: 'outbound', history: inboundHistory(['UNIT001', 'UNIT002']) })
  invalidOutboundDate.document.getElementById('cs-record-date').value = 'not-a-date'
  scan(invalidOutboundDate.document, 'UNIT001')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(invalidOutboundDate.recordCalls.length, 0)
  assert.strictEqual(invalidOutboundDate.document.getElementById('cs-message').textContent, '日付を確認してください。')
  assert.strictEqual(invalidOutboundDate.document.getElementById('cs-barcode').value, '')
  invalidOutboundDate.document.getElementById('cs-record-date').value = todayValue()
  scan(invalidOutboundDate.document, 'UNIT002')
  await delay(0)
  await delay(0)
  await delay(20)
  assert.strictEqual(invalidOutboundDate.recordCalls.length, 1)
  assert.strictEqual(invalidOutboundDate.recordCalls[0].barcode, 'UNIT002')
  assert.ok(!invalidOutboundDate.recordCalls[0].barcode.includes('UNIT001'))

  const settle = async () => { await delay(0); await delay(0); await delay(20) }
  const pendingHead = (doc) => [...doc.querySelectorAll('#cs-pending-inbound th')].map((cell) => cell.textContent)
  const emptyPending = await openPage({ page: 'outbound' })
  await settle()
  assert.deepStrictEqual(pendingHead(emptyPending.document), ['顧客名', '拠点', '部署', '区分', '点数', '入荷日'])
  assert.strictEqual(emptyPending.document.getElementById('cs-pending-inbound-date').value, todayValue())
  assert.strictEqual(emptyPending.document.getElementById('cs-pending-inbound-empty').hidden, false)
  assert.strictEqual(emptyPending.document.getElementById('cs-pending-inbound-empty').textContent, 'この日の未確定の入荷はありません。')
  assert.ok(emptyPending.document.querySelector('.cs-pane-scan').contains(emptyPending.document.getElementById('cs-pending-inbound')))

  const [first, second, third, fourth] = inboundHistory(['UNIT001', 'UNIT002', 'UNIT003', 'UNITB01'])
  const linked = await openPage({
    page: 'outbound',
    history: [
      { ...third, recorded_at: '2026-12-03 10:00:00' },
      { ...fourth, customer_id: 2, customer_name: '顧客B', site_id: 'site2', site_name: '函館店' },
      first,
      second,
    ],
  })
  await settle()
  linked.document.getElementById('cs-pending-inbound-date').value = ''
  linked.document.getElementById('cs-pending-inbound-date').dispatchEvent(new linked.window.Event('change', { bubbles: true }))
  await settle()
  const linkedDoc = linked.document
  const pending = () => [...linkedDoc.querySelectorAll('#cs-pending-inbound-rows tr')]
  assert.deepStrictEqual(pending().map((row) => [...row.children].map((cell) => cell.textContent)), [
    ['顧客A', '札幌店', '営業', '', '2', '2026-12-01'],
    ['顧客B', '函館店', '営業', '', '1', '2026-12-01'],
    ['顧客A', '札幌店', '営業', '', '1', '2026-12-03'],
  ])
  assert.strictEqual(pending()[0].children[0].title, '顧客A')
  assert.strictEqual(pending()[0].children[1].textContent, '札幌店')
  assert.strictEqual(pending()[0].children[3].textContent, '')
  assert.strictEqual(pending()[0].children[2].title, '営業')
  linkedDoc.getElementById('cs-pending-inbound-search').value = '函館'
  linkedDoc.getElementById('cs-pending-inbound-search').dispatchEvent(new linked.window.Event('input', { bubbles: true }))
  assert.strictEqual(pending().length, 1)
  assert.ok(pending()[0].textContent.includes('顧客B'))
  linkedDoc.getElementById('cs-pending-inbound-search').value = ''
  linkedDoc.getElementById('cs-pending-inbound-search').dispatchEvent(new linked.window.Event('input', { bubbles: true }))
  linkedDoc.getElementById('cs-customer-pick').click()
  await settle()
  assert.strictEqual(linkedDoc.getElementById('cs-customer-popup').hidden, false)
  linkedDoc.querySelector('#cs-customer-list [data-pick-customer-id="2"]').click()
  await settle()
  assert.deepStrictEqual(linked.outboundCustomerCalls[0], { action: 'select', customer_id: 2 })
  assert.ok(linkedDoc.getElementById('cs-customer-name').textContent.includes('顧客B'))
  assert.strictEqual(linkedDoc.getElementById('cs-outbound-compare').hidden, false)
  assert.ok(pending()[1].classList.contains('is-current'))
  linkedDoc.getElementById('cs-customer-clear').click()
  await settle()
  assert.strictEqual(linked.outboundCustomer.outbound_customer_id, null)
  linkedDoc.getElementById('cs-customer-pick').click()
  await settle()
  linkedDoc.querySelector('#cs-customer-list [data-pick-customer-id="1"]').click()
  await settle()
  assert.strictEqual(linkedDoc.getElementById('cs-outbound-compare').hidden, true)
  assert.deepStrictEqual(pending().map((row) => row.children[0].textContent), ['顧客A', '顧客A'])
  linkedDoc.getElementById('cs-customer-clear').click()
  await settle()
  pending().find((row) => row.textContent.includes('顧客B')).children[0].click()
  await settle()
  assert.strictEqual(linked.outboundCustomer.outbound_customer_id, 2)
  assert.ok(linkedDoc.getElementById('cs-customer-name').textContent.includes('顧客B'))
  const pendingCount = linked.pendingSignals.length
  scan(linkedDoc, 'UNITB01')
  await settle()
  assert.strictEqual(linked.pendingSignals.length, pendingCount + 1)
  linkedDoc.getElementById('cs-delivery-date').value = '2026-12-30'
  linkedDoc.getElementById('cs-confirm').click()
  await settle()
  assert.strictEqual(linked.pendingSignals.length, pendingCount + 2)
  assert.ok(!pending().some((row) => row.textContent.includes('顧客B')))
  assert.ok(pending().length >= 1)
  linked.window.dispatchEvent(new linked.window.Event('pagehide'))
  assert.ok(linked.pendingSignals.every((signal) => signal && signal.aborted))

  const scopedPending = await openPage({
    page: 'outbound',
    history: [
      { ...inboundHistory(['UNIT001'])[0], scope_level: 'site', site_id: 'site1', site_name: '札幌店', department: '営業', category: 'レンタル' },
      { ...inboundHistory(['UNIT002'])[0], id: 201, scope_level: 'site', site_id: 'site1', site_name: '札幌店', department: '製造', category: 'レンタル' },
      { ...inboundHistory(['UNITS2'])[0], id: 202, customer_id: 1, customer_name: '顧客A', scope_level: 'site', site_id: 'site1b', site_name: '旭川店', department: '営業', category: '' },
      { ...inboundHistory(['UNIT003'])[0], id: 203, scope_level: 'customer', site_id: 'site1', site_name: '札幌店', department: '', category: '' },
    ],
  })
  await settle()
  scopedPending.document.getElementById('cs-pending-inbound-date').value = ''
  scopedPending.document.getElementById('cs-pending-inbound-date').dispatchEvent(new scopedPending.window.Event('change', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(
    [...scopedPending.document.querySelectorAll('#cs-pending-inbound-rows tr')].map((row) => [...row.children].map((cell) => cell.textContent)),
    [
      ['顧客A', '旭川店', '営業', '', '1', '2026-12-01'],
      ['顧客A', '札幌店', '', '', '1', '2026-12-01'],
      ['顧客A', '札幌店', '営業', 'レンタル', '1', '2026-12-01'],
      ['顧客A', '札幌店', '製造', 'レンタル', '1', '2026-12-01'],
    ],
  )
  const scopedRows = [...scopedPending.document.querySelectorAll('#cs-pending-inbound-rows tr')]
  assert.strictEqual(scopedRows[2].children[1].title, '札幌店')
  assert.strictEqual(scopedRows[2].children[3].title, 'レンタル')
  scopedRows[1].children[0].click()
  await settle()
  assert.strictEqual(scopedPending.outboundCustomer.outbound_customer_id, 1)

  const unsetPending = await openPage({
    page: 'outbound',
    history: [
      { ...inboundHistory(['UNIT001'])[0], site_id: '', site_name: '', department: '総務', scope_level: 'customer' },
      { ...inboundHistory(['UNIT002'])[0], id: 401, site_id: 'site1', site_name: '札幌店', department: '営業', scope_level: 'customer' },
    ],
  })
  await settle()
  unsetPending.document.getElementById('cs-pending-inbound-date').value = ''
  unsetPending.document.getElementById('cs-pending-inbound-date').dispatchEvent(new unsetPending.window.Event('change', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(
    [...unsetPending.document.querySelectorAll('#cs-pending-inbound-rows tr')].map((row) => [...row.children].map((cell) => cell.textContent)),
    [
      ['顧客A', '拠点未設定', '総務', '', '1', '2026-12-01'],
      ['顧客A', '札幌店', '営業', '', '1', '2026-12-01'],
    ],
  )
  unsetPending.document.querySelector('#cs-pending-inbound-rows tr').children[0].click()
  await settle()
  assert.strictEqual(unsetPending.outboundCustomer.outbound_customer_id, 1)
  assert.strictEqual(unsetPending.outboundCustomerCalls.at(-1).action, 'select_batch')
  assert.strictEqual(unsetPending.document.getElementById('cs-outbound-compare').hidden, false)

  const today = todayValue()
  const dateFilter = await openPage({
    page: 'outbound',
    history: [
      { ...inboundHistory(['UNIT001'])[0], recorded_at: today + ' 10:00:00' },
      { ...inboundHistory(['UNIT002'])[0], id: 301, recorded_at: '2020-01-02 10:00:00' },
      { ...inboundHistory(['UNIT003'])[0], id: 302, recorded_at: '2020-01-03 10:00:00' },
    ],
  })
  await settle()
  const dateDoc = dateFilter.document
  const pendingDates = () => [...dateDoc.querySelectorAll('#cs-pending-inbound-rows tr')].map((row) => [...row.children].map((cell) => cell.textContent))
  const pendingUrl = () => dateFilter.outboundApiCalls.filter((url) => String(url).startsWith('/api/cleaning-sort/unconfirmed-inbound')).at(-1)
  assert.strictEqual(dateDoc.getElementById('cs-pending-inbound-date').value, today)
  assert.deepStrictEqual(pendingDates(), [['顧客A', '札幌店', '営業', '', '1', today]])
  assert.strictEqual(pendingUrl(), '/api/cleaning-sort/unconfirmed-inbound?inbound_date=' + today)
  dateDoc.getElementById('cs-pending-inbound-date').value = '2020-01-02'
  dateDoc.getElementById('cs-pending-inbound-date').dispatchEvent(new dateFilter.window.Event('change', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(pendingDates(), [['顧客A', '札幌店', '営業', '', '1', '2020-01-02']])
  assert.strictEqual(pendingUrl(), '/api/cleaning-sort/unconfirmed-inbound?inbound_date=2020-01-02')
  dateDoc.getElementById('cs-pending-inbound-date').value = ''
  dateDoc.getElementById('cs-pending-inbound-date').dispatchEvent(new dateFilter.window.Event('change', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(pendingDates(), [
    ['顧客A', '札幌店', '営業', '', '1', '2020-01-02'],
    ['顧客A', '札幌店', '営業', '', '1', '2020-01-03'],
    ['顧客A', '札幌店', '営業', '', '1', today],
  ])
  assert.strictEqual(pendingUrl(), '/api/cleaning-sort/unconfirmed-inbound')
  dateDoc.getElementById('cs-pending-inbound-date').value = '2020-01-04'
  dateDoc.getElementById('cs-pending-inbound-date').dispatchEvent(new dateFilter.window.Event('change', { bubbles: true }))
  await settle()
  assert.deepStrictEqual(pendingHead(dateDoc), ['顧客名', '拠点', '部署', '区分', '点数', '入荷日'])
  assert.strictEqual(dateDoc.getElementById('cs-pending-inbound-rows').children.length, 0)
  assert.strictEqual(dateDoc.getElementById('cs-pending-inbound-empty').hidden, false)
  assert.strictEqual(dateDoc.getElementById('cs-pending-inbound-empty').textContent, 'この日の未確定の入荷はありません。')
  const keptDate = dateDoc.getElementById('cs-pending-inbound-date').value
  scan(dateDoc, 'UNIT002')
  await settle()
  assert.strictEqual(dateDoc.getElementById('cs-pending-inbound-date').value, keptDate)
  assert.strictEqual(pendingUrl(), '/api/cleaning-sort/unconfirmed-inbound?inbound_date=2020-01-04')
  assert.strictEqual(dateDoc.getElementById('cs-pending-inbound-empty').textContent, 'この日の未確定の入荷はありません。')

  const inboundCountPage = await openPage()
  inboundCountPage.document.getElementById('cs-count').click()
  assert.strictEqual(inboundCountPage.document.getElementById('cs-unconfirmed-outbound-popup'), null)
  assert.ok(inboundCountPage.document.getElementById('cs-count').textContent.includes('入荷: 0点'))

  const unconfirmedPopup = await openPage({
    page: 'outbound',
    outboundCustomerId: 1,
    outboundCustomerName: '顧客A',
    outboundInboundDate: '2026-12-01',
    outboundSiteId: 'site1',
    outboundSiteName: '札幌店',
    outboundDepartment: '営業',
    history: [
      {
        id: 21,
        barcode: 'UNIT001',
        direction: '入荷',
        recorded_at: '2026-12-01 10:00:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者A',
        employee_code: 'EMP01',
        product_name: '白衣',
        size: 'M',
        site_id: 'site1',
        site_name: '札幌店',
        department: '営業',
        confirmed: false,
      },
      {
        id: 22,
        barcode: 'UNIT001',
        direction: '出荷',
        recorded_at: '2026-12-02 11:00:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者A',
        employee_code: 'EMP01',
        product_name: '白衣',
        size: 'M',
        site_id: 'site1',
        site_name: '札幌店',
        department: '営業',
        inbound_date: '2026-12-01',
        confirmed: false,
      },
      {
        id: 31,
        barcode: 'UNITB01',
        direction: '入荷',
        recorded_at: '2026-12-03 10:00:00',
        customer_id: 2,
        customer_name: '顧客B',
        wearer_name: '着用者D',
        employee_code: 'EMP04',
        product_name: '白衣',
        size: 'M',
        site_id: 'site2',
        site_name: '函館店',
        department: '営業',
        confirmed: false,
      },
      {
        id: 32,
        barcode: 'UNITB01',
        direction: '出荷',
        recorded_at: '2026-12-04 11:00:00',
        customer_id: 2,
        customer_name: '顧客B',
        wearer_name: '着用者D',
        employee_code: 'EMP04',
        product_name: '白衣',
        size: 'M',
        site_id: 'site2',
        site_name: '函館店',
        department: '営業',
        inbound_date: '2026-12-03',
        confirmed: false,
      },
      {
        id: 41,
        barcode: 'UNIT002',
        direction: '入荷',
        recorded_at: '2026-12-01 10:00:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者B',
        employee_code: 'EMP02',
        product_name: '白衣',
        size: 'M',
        site_id: 'site1',
        site_name: '札幌店',
        department: '製造',
        confirmed: false,
      },
      {
        id: 51,
        barcode: 'UNIT004',
        direction: '出荷',
        recorded_at: '2026-12-01 12:00:00',
        customer_id: 1,
        customer_name: '顧客A',
        wearer_name: '着用者E',
        employee_code: 'EMP05',
        product_name: '白衣',
        size: 'M',
        site_id: 'site1',
        site_name: '札幌店',
        department: '営業',
        confirmed: true,
        confirmation_id: 9,
      },
    ],
  })
  const pendingInboundHead = unconfirmedPopup.document.querySelector('#cs-pending-inbound .cs-pending-inbound-head')
  const pendingInboundFilters = unconfirmedPopup.document.querySelector('#cs-pending-inbound .cs-pending-inbound-filters')
  assert.ok(pendingInboundHead)
  assert.ok(pendingInboundFilters)
  assert.strictEqual(pendingInboundHead.firstElementChild.id, 'cs-pending-inbound-title')
  assert.strictEqual(pendingInboundHead.lastElementChild, pendingInboundFilters)
  assert.ok(pendingInboundFilters.contains(unconfirmedPopup.document.getElementById('cs-pending-inbound-date')))
  assert.ok(pendingInboundFilters.contains(unconfirmedPopup.document.getElementById('cs-pending-inbound-search')))
  assert.ok(unconfirmedPopup.document.getElementById('cs-count').textContent.includes('未確定の出荷: 2点'))
  unconfirmedPopup.document.getElementById('cs-count').click()
  await delay(0)
  await delay(0)
  await delay(20)
  const unconfirmedRows = [...unconfirmedPopup.document.querySelectorAll('#cs-unconfirmed-outbound-rows tr')]
  assert.strictEqual(unconfirmedPopup.document.getElementById('cs-unconfirmed-outbound-popup').hidden, false)
  assert.strictEqual(unconfirmedRows.length, 2)
  assert.deepStrictEqual(unconfirmedRows.map((row) => row.children[0].textContent), ['UNIT001', 'UNITB01'])
  assert.deepStrictEqual(unconfirmedRows.map((row) => row.children[1].textContent), ['顧客A', '顧客B'])
  assert.ok(!unconfirmedPopup.document.getElementById('cs-unconfirmed-outbound-rows').textContent.includes('UNIT002'))
  assert.ok(!unconfirmedPopup.document.getElementById('cs-unconfirmed-outbound-rows').textContent.includes('UNIT004'))
  assert.strictEqual(unconfirmedRows[0].querySelector('[data-cancel-id]').textContent, '出荷取消')
  unconfirmedPopup.document.getElementById('cs-unconfirmed-outbound-close').click()
  assert.strictEqual(unconfirmedPopup.document.getElementById('cs-unconfirmed-outbound-popup').hidden, true)
  unconfirmedPopup.document.getElementById('cs-count').click()
  await delay(0)
  await delay(0)
  await delay(20)
  unconfirmedPopup.document.dispatchEvent(new unconfirmedPopup.window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
  assert.strictEqual(unconfirmedPopup.document.getElementById('cs-unconfirmed-outbound-popup').hidden, true)
  unconfirmedPopup.document.getElementById('cs-count').click()
  await delay(0)
  await delay(0)
  await delay(20)
  const cancelFromCount = unconfirmedPopup.document.querySelector('#cs-unconfirmed-outbound-rows [data-cancel-id="22"]')
  cancelFromCount.click()
  await delay(0)
  await delay(0)
  await delay(20)
  assert.deepStrictEqual(unconfirmedPopup.confirms, ['この出荷を取り消しますか？'])
  assert.strictEqual(unconfirmedPopup.document.querySelectorAll('#cs-unconfirmed-outbound-rows tr').length, 1)
  assert.ok(unconfirmedPopup.document.getElementById('cs-count').textContent.includes('未確定の出荷: 1点'))
  assert.ok(unconfirmedPopup.document.getElementById('cs-outbound-inbound-rows').textContent.includes('UNIT001'))
  assert.strictEqual(unconfirmedPopup.document.getElementById('cs-outbound-remaining-count').textContent, '未出荷: 1点')
  assert.deepStrictEqual([...unconfirmedPopup.document.querySelector('#cs-outbound-product-rows tr').children].map((cell) => cell.textContent), ['白衣', '1', '0', '×'])

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
