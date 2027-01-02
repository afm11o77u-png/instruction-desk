'use strict'
/**
 * 納品書発行画面の jsdom テスト（ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const HTML = fs.readFileSync(path.join(ROOT, 'cleaning-sort-delivery-slips.html'), 'utf8')
const SRC = fs.readFileSync(path.join(ROOT, 'cleaning-sort-delivery-slips.js'), 'utf8')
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

function todayValue() {
  const now = new Date()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return now.getFullYear() + '-' + month + '-' + day
}

async function waitForPage() {
  await delay(0)
  await delay(0)
  await delay(20)
}

async function openPage(options = {}) {
  const slips = options.slips || {
    '2026-12-30': [
      { confirmation_id: 11, customer_id: 1, customer_name: '顧客A', party_name: '顧客A　札幌店', site_id: 'site1', site_name: '札幌店', department: '', scope_level: 'site', delivery_date: '2026-12-30', outbound_count: 2, address: '札幌市北区1条', customer_code: 'CP-A', vehicle_no: '5号車', quantity_total: 2, amount_total: 120, copy_flag: 1, slip_key: 'a11', lines: [{ product_name: '白衣', quantity: 2, unit_price: 60, amount: 120 }], receipt_lines: [{ product_name: '白衣', inbound_count: 2, outbound_count: 2 }] },
      { confirmation_id: 12, customer_id: 1, customer_name: '顧客A', party_name: '顧客A　札幌店　製造', site_id: 'site1', site_name: '札幌店', department: '製造', scope_level: 'department', delivery_date: '2026-12-30', outbound_count: 1, address: '', customer_code: 'CP-A', vehicle_no: '', quantity_total: 1, amount_total: 0, copy_flag: 0, slip_key: 'a12', lines: [{ product_name: '帽子', quantity: 1, unit_price: 0, amount: 0 }], receipt_lines: [{ product_name: '帽子', inbound_count: 1, outbound_count: 1 }] },
      { confirmation_id: 13, customer_id: 2, customer_name: '顧客B', party_name: '顧客B', site_id: '', site_name: '', department: '', scope_level: 'customer', delivery_date: '2026-12-30', outbound_count: 3, address: '', customer_code: '', vehicle_no: '', quantity_total: 10, amount_total: 0, copy_flag: 1, slip_key: 'b13', lines: Array.from({ length: 10 }, (_, i) => ({ product_name: '品' + (i + 1), quantity: 1, unit_price: 0, amount: 0 })), receipt_lines: Array.from({ length: 27 }, (_, i) => ({ product_name: '品' + (i + 1), inbound_count: 1, outbound_count: 1 })) },
    ],
    '2026-12-29': [
      { confirmation_id: 9, customer_id: 3, customer_name: '顧客C', delivery_date: '2026-12-29', outbound_count: 4 },
      { confirmation_id: 21, customer_id: 1, customer_name: '顧客A', party_name: '顧客A　札幌店', site_id: 'site1', site_name: '札幌店', department: '', scope_level: 'site', delivery_date: '2026-12-29', outbound_count: 1, copy_flag: 1, slip_key: 'a21', lines: [{ product_name: '白衣', quantity: 1, unit_price: 0, amount: 0 }], receipt_lines: [{ product_name: '白衣', inbound_count: 1, outbound_count: 1 }] },
    ],
  }
  const details = options.details || {
    11: {
      confirmation_id: 11,
      customer_id: 1,
      customer_name: '顧客A',
      party_name: '顧客A　札幌店',
      site_id: 'site1',
      site_name: '札幌店',
      department: '',
      scope_level: 'site',
      delivery_date: '2026-12-30',
      outbound_count: 2,
      address: '札幌市北区1条',
      customer_code: 'CP-A',
      vehicle_no: '5号車',
      quantity_total: 2,
      amount_total: 120,
      copy_flag: 1,
      slip_key: 'a11',
      lines: [{ product_name: '白衣', quantity: 2, unit_price: 60, amount: 120 }],
      receipt_lines: [{ product_name: '白衣', inbound_count: 2, outbound_count: 2 }],
      copy_slip: {
        confirmation_id: 11,
        customer_id: 1,
        customer_name: '顧客A',
        party_name: '顧客A　札幌店',
        site_id: 'site1',
        site_name: '札幌店',
        department: '',
        scope_level: 'site',
        delivery_date: '2026-12-30',
        outbound_count: 2,
        address: '札幌市北区1条',
        customer_code: 'CP-A',
        vehicle_no: '5号車',
        quantity_total: 2,
        amount_total: 120,
        copy_flag: 1,
        slip_key: 'a11',
        lines: [{ product_name: '白衣', quantity: 2, unit_price: 60, amount: 120 }],
      },
      rows: [
        { barcode: 'UNIT001', site_name: '札幌店', department: '営業', wearer_name: '着用者A', product_name: '白衣', size: 'M' },
        { barcode: 'UNIT003', site_name: '札幌店', department: '営業', wearer_name: '着用者C', product_name: '白衣', size: 'M' },
      ],
    },
    12: {
      confirmation_id: 12,
      customer_id: 1,
      customer_name: '顧客A',
      party_name: '顧客A　札幌店　製造',
      site_id: 'site1',
      department: '製造',
      scope_level: 'department',
      delivery_date: '2026-12-30',
      outbound_count: 1,
      copy_flag: 0,
      copy_slip: null,
      slip_key: 'a12',
      receipt_lines: [{ product_name: '帽子', inbound_count: 1, outbound_count: 1 }],
      rows: [
        { barcode: 'UNIT002', department: '製造', wearer_name: '着用者B', product_name: '白衣', size: 'M', direction: '出荷' },
      ],
    },
  }
  const listCalls = []
  const printCalls = []
  const dom = new JSDOM(HTML, {
    url: 'http://127.0.0.1/cleaning-sort/delivery-slips',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  const { window } = dom
  window.print = () => {
    printCalls.push(window.document.getElementById('cs-delivery-print').innerHTML)
  }
  window.fetch = async (url, options) => {
    if (url === '/api/me') {
      return jsonResponse(200, { user: { name: '現場担当', role: 'floor', must_change: 0 } })
    }
    const parsed = new URL(url, 'http://127.0.0.1')
    if (options && options.method === 'POST' && parsed.pathname === '/api/cleaning-sort/delivery-slip-override') {
      return jsonResponse(200, { ok: true })
    }
    if (parsed.pathname === '/api/cleaning-sort/delivery-slips') {
      const date = parsed.searchParams.get('delivery_date')
      const dateFrom = parsed.searchParams.get('date_from')
      listCalls.push(date || dateFrom)
      let rows = (slips[date] || []).slice()
      if (dateFrom) {
        const customer = parsed.searchParams.get('customer_name') || ''
        rows = Object.values(slips).flat().filter((row) => !customer || String(row.customer_name || '').includes(customer))
      }
      return jsonResponse(200, {
        delivery_date: date,
        today: todayValue(),
        rows,
        copy_rows: rows.filter((row) => Number(row.copy_flag) === 1),
      })
    }
    if (parsed.pathname === '/api/cleaning-sort/delivery-slip-override') {
      return jsonResponse(200, { ok: true })
    }
    if (parsed.pathname === '/api/cleaning-sort/delivery-slip') {
      const id = Number(parsed.searchParams.get('confirmation_id'))
      if (!details[id]) return jsonResponse(400, { error: '確定を確認してください。' })
      return jsonResponse(200, details[id])
    }
    throw new Error('unexpected ' + url)
  }
  window.eval(SRC)
  await waitForPage()
  return { window, document: window.document, listCalls, printCalls }
}

function rowNames(document) {
  return [...document.querySelectorAll('#cs-delivery-rows tr')].map((row) => row.children[1].textContent)
}

function printSheets(html) {
  const wrap = documentFor(html)
  return [...wrap.querySelectorAll('.cs-slip-sheet')]
}

function receiptSheets(html) {
  const wrap = documentFor(html)
  return [...wrap.querySelectorAll('.cs-receipt-sheet')]
}

function documentFor(html) {
  return new JSDOM('<div id="root">' + html + '</div>').window.document.getElementById('root')
}

;(async () => {
  assert.ok(HTML.includes('href="/cleaning-sort/delivery-slips"'))
  assert.ok(HTML.includes('/cleaning-sort.css?v=20270102_slip_review'))
  assert.ok(!HTML.includes('id="brandtitle"'))
  assert.ok(HTML.indexOf('data-workspace-switch') < HTML.indexOf('<nav class="cs-nav"'))
  assert.ok(HTML.includes('/cleaning-sort-delivery-slips.js?v=20270102_slip_review'))
  assert.ok(CSS.includes('@page{size:A4 portrait;margin:0}'))
  assert.ok(CSS.includes('.cs-slip-vertical{'))
  assert.ok(CSS.includes('.cs-cols-delivery th:nth-child(5){width:5.5em}'))
  assert.ok(!CSS.includes('.cs-cols-delivery th:nth-child(4){width:5.5em}'))
  const nav = HTML.slice(HTML.indexOf('<nav class="cs-nav"'), HTML.indexOf('</nav>'))
  assert.ok(nav.indexOf('バーコード削除') < nav.indexOf('納品書発行'))
  assert.ok(!nav.includes('削除したデータ'))

  const page = await openPage()
  const { document } = page
  assert.strictEqual(document.querySelector('h1').textContent, '納品書発行')
  assert.strictEqual([...document.querySelectorAll('h2')].filter((node) => node.textContent === '納品日').length, 0)
  assert.strictEqual(document.querySelector('label[for="cs-delivery-slip-date"]').childNodes[0].textContent.trim(), '納品日')
  assert.ok(document.getElementById('cs-delivery-search'))
  assert.ok(document.getElementById('cs-delivery-from').value)
  assert.ok(document.getElementById('cs-delivery-to').value)
  assert.ok(document.getElementById('cs-delivery-period-customer'))
  assert.ok(document.getElementById('cs-delivery-period-site'))
  assert.ok(document.getElementById('cs-delivery-period-department'))
  assert.ok(document.querySelector('.cs-topbar'))
  assert.strictEqual(document.getElementById('brandtitle'), null)
  assert.strictEqual(document.querySelector('.cs-topbar').firstElementChild, document.querySelector('[data-workspace-switch]'))
  assert.strictEqual(document.querySelector('.cs-sidebar'), null)
  assert.strictEqual(document.querySelector('[data-workspace-switch]').textContent, '業務を切り替える')
  assert.deepStrictEqual([...document.querySelectorAll('a.cs-nav-link')].map((link) => link.textContent), NAV)
  assert.strictEqual(document.querySelector('a.cs-nav-link[href="/cleaning-sort/delivery-slips"]').getAttribute('aria-current'), 'page')
  assert.strictEqual(document.getElementById('cs-delivery-slip-date').value, todayValue())
  assert.deepStrictEqual([...document.querySelectorAll('#cs-delivery-list-title')].map((node) => node.textContent), ['確定した顧客'])
  assert.deepStrictEqual([...document.querySelectorAll('#cs-delivery-rows')].length, 1)
  assert.deepStrictEqual([...document.querySelectorAll('thead th')].slice(0, 6).map((node) => node.textContent), ['チェック', '顧客名', '拠点名', '部署名', '納品数', '印刷'])
  assert.strictEqual(document.getElementById('cs-delivery-print-all').textContent, '納品書(三枚複写)を一括印刷')
  assert.strictEqual(document.getElementById('cs-delivery-print-all-receipt').textContent, '納品書を一括印刷')
  assert.ok(HTML.indexOf('cs-delivery-print-all') < HTML.indexOf('cs-delivery-print-all-receipt'))

  document.getElementById('cs-delivery-slip-date').value = '2026-12-30'
  document.getElementById('cs-delivery-slip-date').dispatchEvent(new document.defaultView.Event('change', { bubbles: true }))
  await waitForPage()
  assert.deepStrictEqual(rowNames(document), ['顧客A', '顧客A', '顧客B'])
  assert.deepStrictEqual([...document.querySelectorAll('#cs-delivery-rows tr')].map((row) => row.children[3].textContent), ['', '製造', ''])
  assert.deepStrictEqual([...document.querySelectorAll('#cs-delivery-rows tr')].map((row) => row.children[4].textContent), ['2', '1', '3'])
  assert.ok(!document.getElementById('cs-delivery-rows').textContent.includes('顧客C'))

  document.getElementById('cs-delivery-search').value = '顧客B'
  document.getElementById('cs-delivery-search').dispatchEvent(new document.defaultView.Event('input', { bubbles: true }))
  assert.deepStrictEqual(rowNames(document), ['顧客B'])
  document.getElementById('cs-delivery-search').value = '顧客A'
  document.getElementById('cs-delivery-search').dispatchEvent(new document.defaultView.Event('input', { bubbles: true }))
  assert.deepStrictEqual(rowNames(document), ['顧客A', '顧客A'])

  document.querySelector('#cs-delivery-rows tr[data-confirmation-id="11"]').click()
  await waitForPage()
  assert.strictEqual(document.getElementById('cs-delivery-detail').hidden, false)
  assert.deepStrictEqual(
    [...document.querySelectorAll('#cs-delivery-detail thead th')].map((node) => node.textContent),
    ['バーコード', '拠点名', '部署名', '個人名', '商品名', 'サイズ'],
  )
  assert.deepStrictEqual(
    [...document.querySelectorAll('#cs-delivery-detail-rows tr')].map((row) => [...row.children].map((cell) => cell.textContent)),
    [
      ['UNIT001', '札幌店', '営業', '着用者A', '白衣', 'M'],
      ['UNIT003', '札幌店', '営業', '着用者C', '白衣', 'M'],
    ],
  )
  assert.strictEqual(document.querySelectorAll('#cs-delivery-detail-rows tr').length, 2)
  for (const table of document.querySelectorAll('table')) {
    assert.ok(table.classList.contains('cs-fit-table'))
    for (const cell of table.querySelectorAll('th,td')) assert.strictEqual(cell.title, cell.textContent)
  }

  document.getElementById('cs-delivery-search').value = '顧客B'
  document.getElementById('cs-delivery-search').dispatchEvent(new document.defaultView.Event('input', { bubbles: true }))
  document.getElementById('cs-delivery-print-all').click()
  assert.strictEqual(page.printCalls.length, 1)
  const bulk = printSheets(page.printCalls[0])
  assert.strictEqual(bulk.length, 3)
  assert.deepStrictEqual(bulk.map((sheet) => sheet.dataset.confirmationId), ['11', '13', '13'])

  document.getElementById('cs-delivery-search').value = ''
  document.getElementById('cs-delivery-search').dispatchEvent(new document.defaultView.Event('input', { bubbles: true }))
  document.querySelector('#cs-delivery-rows input[data-row-key="2026-12-30:a12"]').checked = true
  document.getElementById('cs-delivery-print-checked').click()
  assert.strictEqual(page.printCalls.length, 1)
  document.querySelector('#cs-delivery-rows input[data-row-key="2026-12-30:a11"]').checked = true
  document.getElementById('cs-delivery-print-checked').click()
  assert.strictEqual(page.printCalls.length, 2)
  const checked = printSheets(page.printCalls[1])
  assert.strictEqual(checked.length, 1)
  assert.strictEqual(checked[0].dataset.confirmationId, '11')

  document.getElementById('cs-delivery-print-one').click()
  assert.strictEqual(page.printCalls.length, 3)
  const one = printSheets(page.printCalls[2])
  assert.strictEqual(one.length, 1)
  assert.strictEqual(one[0].dataset.confirmationId, '11')

  const copies = [...one[0].querySelectorAll('.cs-slip-copy')]
  assert.deepStrictEqual(copies.map((copy) => copy.dataset.slipTitle), ['売上伝票', '受領書', '納品書'])
  copies.forEach((copy) => {
    assert.ok(copy.querySelector('.cs-slip-title').textContent.includes(' '))
    assert.ok(copy.textContent.includes('コード:'))
    assert.ok(copy.textContent.includes('号車:'))
    assert.ok(copy.textContent.includes('CP-A'))
    assert.ok(copy.textContent.includes('5号車'))
    assert.ok(copy.textContent.includes('1 / 1'))
    assert.ok(copy.textContent.includes('札幌市北区1条'))
    assert.ok(copy.textContent.includes('顧客A　札幌店'))
    assert.strictEqual(copy.querySelector('.cs-slip-date').textContent, '2026/12/30')
    assert.ok(copy.textContent.includes('品　　名'))
    assert.ok(copy.textContent.includes('数 量'))
    assert.ok(copy.textContent.includes('単　価'))
    assert.ok(copy.textContent.includes('金額（円）：税別'))
    assert.ok(copy.textContent.includes('白衣'))
    assert.ok(copy.textContent.includes('合　計'))
    const leftRows = [...copy.querySelectorAll('.cs-slip-col')[0].querySelectorAll('tbody tr')]
    assert.strictEqual(leftRows.length, 5)
    assert.deepStrictEqual([...leftRows[0].children].map((cell) => cell.textContent), ['白衣', '2', '60', '120'])
    const rightRows = [...copy.querySelectorAll('.cs-slip-col')[1].querySelectorAll('tbody tr')]
    assert.strictEqual(rightRows.length, 5)
    assert.deepStrictEqual([...rightRows[4].children].map((cell) => cell.textContent), ['合　計', '2', '', '120'])
    assert.ok(copy.textContent.includes('摘要'))
    assert.ok(copy.textContent.includes('株式会社　エンパイアー　札幌発寒支店'))
    assert.ok(copy.textContent.includes('札幌市西区発寒16条2丁目3番30　TEL(011)215-5703'))
    assert.ok(copy.textContent.includes('左記の通り納品しますので御引合わせ願います。'))
    assert.strictEqual(copy.querySelectorAll('.cs-slip-tables table').length, 2)
  })
  assert.strictEqual(copies[0].querySelector('.cs-slip-stamp'), null)
  assert.strictEqual(copies[1].querySelector('.cs-slip-stamp').textContent, '受領印')
  assert.strictEqual(copies[2].querySelector('.cs-slip-stamp'), null)
  assert.ok(!one[0].textContent.includes('UNIT001'))

  document.getElementById('cs-delivery-print-all').click()
  const allSheets = printSheets(page.printCalls[page.printCalls.length - 1])
  assert.strictEqual(allSheets.length, 3)
  assert.deepStrictEqual(allSheets.map((sheet) => sheet.dataset.confirmationId), ['11', '13', '13'])
  assert.strictEqual(allSheets[1].dataset.page, '1')
  assert.strictEqual(allSheets[2].dataset.page, '2')
  assert.ok(allSheets[1].textContent.includes('1 / 2'))
  assert.ok(allSheets[2].textContent.includes('2 / 2'))
  const firstPageTotal = [...allSheets[1].querySelector('.cs-slip-copy').querySelectorAll('.cs-slip-total-row td')].map((cell) => cell.textContent)
  assert.deepStrictEqual(firstPageTotal, ['合　計', '', '', ''])
  const lastPageTotal = [...allSheets[2].querySelector('.cs-slip-copy').querySelectorAll('.cs-slip-total-row td')].map((cell) => cell.textContent)
  assert.deepStrictEqual(lastPageTotal, ['合　計', '10', '', '0'])
  assert.ok(!allSheets[0].textContent.includes('顧客A　札幌店　製造'))

  const copyButtons = [...document.querySelectorAll('#cs-delivery-rows button[data-print-format="copy"]')]
  assert.deepStrictEqual(copyButtons.map((button) => button.dataset.rowKey), ['2026-12-30:a11', '2026-12-30:b13'])
  const receiptButtons = [...document.querySelectorAll('#cs-delivery-rows button[data-print-format="receipt"]')]
  assert.deepStrictEqual(receiptButtons.map((button) => button.dataset.rowKey), ['2026-12-30:a11', '2026-12-30:a12', '2026-12-30:b13'])

  document.getElementById('cs-delivery-print-all-receipt').click()
  const receiptAll = receiptSheets(page.printCalls[page.printCalls.length - 1])
  assert.strictEqual(receiptAll.length, 4)
  assert.deepStrictEqual(receiptAll.map((sheet) => sheet.dataset.confirmationId), ['11', '12', '13', '13'])
  assert.ok(receiptAll[0].textContent.includes('納 品 書'))
  assert.ok(receiptAll[0].textContent.includes('納品日: 2026/12/30'))
  assert.ok(receiptAll[0].textContent.includes('顧客A　札幌店　御中'))
  assert.ok(!receiptAll[0].textContent.includes('CP-A'))
  assert.ok(!receiptAll[0].querySelector('.cs-receipt-code'))
  assert.ok(receiptAll[0].textContent.includes('㈱エンパイアー札幌発寒支店'))
  assert.ok(receiptAll[0].textContent.includes('〒 063-0836'))
  assert.ok(receiptAll[0].textContent.includes('札幌市西区発寒１６条２丁目３-３０'))
  assert.ok(receiptAll[0].textContent.includes('TEL：011-215-5703'))
  assert.deepStrictEqual([...receiptAll[0].querySelectorAll('thead th')].map((node) => node.textContent), ['品名', '預り数', '', '納品数'])
  assert.deepStrictEqual([...receiptAll[0].querySelectorAll('tbody tr')[0].children].map((cell) => cell.textContent), ['白衣', '2', '⇒', '2'])
  assert.strictEqual(receiptAll[0].querySelector('.cs-receipt-stamp').textContent, '印')
  assert.ok(/^\d{4}\/\d{2}\/\d{2} \d{2}:\d{2}:\d{2}$/.test(receiptAll[0].querySelector('.cs-receipt-printed').textContent))
  assert.strictEqual(receiptAll[0].querySelector('.cs-receipt-page').textContent, '1')
  assert.ok(receiptAll[1].textContent.includes('顧客A　札幌店　製造　御中'))
  assert.strictEqual(receiptAll[2].dataset.page, '1')
  assert.strictEqual(receiptAll[3].dataset.page, '2')
  assert.strictEqual(receiptAll[2].querySelectorAll('tbody tr').length, 25)
  assert.strictEqual(receiptAll[3].querySelectorAll('tbody tr').length, 2)
  const pageItems = Number((SRC.match(/RECEIPT_PAGE_ITEMS = (\d+)/) || [])[1])
  assert.strictEqual(pageItems, 25)
  assert.ok(CSS.includes('height:5.7mm'))
  assert.ok(CSS.includes('box-sizing:border-box'))
  assert.ok(CSS.includes('top:207.6mm'))
  assert.ok(CSS.includes('text-overflow:ellipsis'))
  assert.ok(CSS.includes('.cs-cols-delivery-detail th:nth-child(5){width:30%}'))
  assert.ok(!CSS.includes('.cs-cols-delivery-detail th:nth-child(5){width:4.5em}'))
  const borderMm = 1 / 96 * 25.4
  assert.ok(49.4 + 5.7 * (pageItems + 1) <= 207.6)
  assert.ok(49.4 + (5.7 + borderMm) * (pageItems + 1) <= 207.6)
  assert.ok(receiptAll[2].textContent.includes('納品日: 2026/12/30'))
  assert.ok(receiptAll[3].querySelector('.cs-receipt-stamp'))
  assert.strictEqual(receiptAll[3].querySelector('.cs-receipt-page').textContent, '2')

  document.querySelector('#cs-delivery-rows button[data-print-format="receipt"][data-row-key="2026-12-30:a12"]').click()
  const oneReceipt = receiptSheets(page.printCalls[page.printCalls.length - 1])
  assert.strictEqual(oneReceipt.length, 1)
  assert.strictEqual(oneReceipt[0].dataset.confirmationId, '12')
  assert.strictEqual(printSheets(page.printCalls[page.printCalls.length - 1]).length, 0)

  document.querySelector('#cs-delivery-rows tr[data-row-key="2026-12-30:a12"]').click()
  await waitForPage()
  assert.strictEqual(document.getElementById('cs-delivery-print-one').hidden, true)
  document.getElementById('cs-delivery-print-one-receipt').click()
  assert.strictEqual(receiptSheets(page.printCalls[page.printCalls.length - 1])[0].dataset.confirmationId, '12')

  document.querySelector('#cs-delivery-rows button[data-edit-format="receipt"][data-row-key="2026-12-30:a11"]').click()
  await waitForPage()
  assert.strictEqual(document.getElementById('cs-delivery-edit').hidden, false)
  assert.strictEqual(document.getElementById('cs-delivery-edit-format').textContent, '納品書')
  document.getElementById('cs-delivery-edit-add').click()
  assert.strictEqual(document.querySelectorAll('#cs-delivery-edit-rows tr').length, 2)
  document.querySelector('#cs-delivery-edit-rows button[data-edit-delete="1"]').click()
  assert.strictEqual(document.querySelectorAll('#cs-delivery-edit-rows tr').length, 1)
  document.querySelector('#cs-delivery-edit-rows input[data-field="product_name"]').value = ''
  document.getElementById('cs-delivery-edit-save').click()
  assert.strictEqual(document.getElementById('cs-message').textContent, '品名を確認してください。')
  document.getElementById('cs-delivery-edit-close').click()
  assert.strictEqual(document.getElementById('cs-delivery-edit').hidden, true)

  document.querySelector('#cs-delivery-rows button[data-edit-format="copy"][data-row-key="2026-12-30:a11"]').click()
  await waitForPage()
  document.querySelector('#cs-delivery-edit-rows input[data-field="quantity"]').value = ''
  document.getElementById('cs-delivery-edit-save').click()
  assert.strictEqual(document.getElementById('cs-message').textContent, '数量を確認してください。')
  document.getElementById('cs-delivery-edit-close').click()

  document.getElementById('cs-delivery-slip-date').value = ''
  document.getElementById('cs-delivery-slip-date').dispatchEvent(new document.defaultView.Event('change', { bubbles: true }))
  await waitForPage()
  const beforeEmptyBulk = page.printCalls.length
  document.getElementById('cs-delivery-print-all-receipt').click()
  assert.strictEqual(page.printCalls.length, beforeEmptyBulk)
  document.getElementById('cs-delivery-slip-date').value = '2026-12-30'
  document.getElementById('cs-delivery-slip-date').dispatchEvent(new document.defaultView.Event('change', { bubbles: true }))
  await waitForPage()

  const to = document.getElementById('cs-delivery-to').value
  const from = document.getElementById('cs-delivery-from').value
  const toDate = new Date(to + 'T00:00:00')
  const prevMonthLast = new Date(toDate.getFullYear(), toDate.getMonth(), 0).getDate()
  const expectDay = Math.min(toDate.getDate(), prevMonthLast)
  const expectMonth = toDate.getMonth() === 0 ? 12 : toDate.getMonth()
  const expectYear = toDate.getMonth() === 0 ? toDate.getFullYear() - 1 : toDate.getFullYear()
  assert.strictEqual(from, expectYear + '-' + String(expectMonth).padStart(2, '0') + '-' + String(expectDay).padStart(2, '0'))

  document.getElementById('cs-delivery-period-customer').value = '顧客A'
  document.getElementById('cs-delivery-period-search').click()
  await waitForPage()
  const dateLoadsBeforeSave = page.listCalls.filter((value) => value === '2026-12-30').length
  document.querySelector('#cs-delivery-rows button[data-edit-format="receipt"][data-row-key="2026-12-30:a11"]').click()
  await waitForPage()
  document.getElementById('cs-delivery-edit-save').click()
  await waitForPage()
  assert.ok(page.listCalls.filter((value) => value === '2026-12-30').length > dateLoadsBeforeSave)
  document.querySelector('#cs-delivery-rows button[data-print-format="copy"][data-row-key="2026-12-30:a11"]').click()
  const datedCopy = printSheets(page.printCalls[page.printCalls.length - 1])
  assert.deepStrictEqual(datedCopy.map((sheet) => sheet.dataset.confirmationId), ['11'])
  document.querySelector('#cs-delivery-rows input[data-row-key="2026-12-30:a12"]').checked = true
  const beforeChecked = page.printCalls.length
  document.getElementById('cs-delivery-print-checked').click()
  assert.strictEqual(page.printCalls.length, beforeChecked)
  const beforeBulk = page.printCalls.length
  document.getElementById('cs-delivery-print-all-receipt').click()
  const bulkReceipt = receiptSheets(page.printCalls[page.printCalls.length - 1])
  assert.ok(bulkReceipt.every((sheet) => sheet.dataset.confirmationId !== '21'))
  assert.ok(page.printCalls.length === beforeBulk + 1)

  document.getElementById('cs-delivery-period-customer').value = '顧客B'
  document.getElementById('cs-delivery-period-search').click()
  await waitForPage()
  assert.deepStrictEqual([...document.querySelectorAll('#cs-delivery-rows tr.cs-delivery-row')].map((row) => row.children[1].textContent), ['顧客B'])
  assert.ok(document.querySelector('.cs-delivery-date-group'))

  document.getElementById('cs-delivery-slip-date').value = '2026-12-29'
  document.getElementById('cs-delivery-slip-date').dispatchEvent(new document.defaultView.Event('change', { bubbles: true }))
  await waitForPage()
  assert.deepStrictEqual(rowNames(document), ['顧客C', '顧客A'])

  for (const id of ['cs-delivery-import-card', 'cs-delivery-import', 'cs-delivery-import-file', 'cs-delivery-customer-search', 'cs-delivery-customer', 'cs-delivery-site', 'cs-delivery-factory', 'cs-delivery-copy-flag', 'cs-delivery-save-setting']) {
    assert.strictEqual(document.getElementById(id), null, id)
  }
  assert.ok(!document.body.textContent.includes('担当工場'))
  assert.ok(!/customer-delivery-flags|site-delivery-setting|subcontractor-options/.test(SRC))

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
