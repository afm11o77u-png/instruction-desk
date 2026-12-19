'use strict'
/**
 * 識別コード取込プレビューで、エラー行の詳細とエラー集計の内訳を開く（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HEIGHT = fs.readFileSync(path.join(ROOT, 'org-diagram-height.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 30; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function errorLine(partial) {
  return {
    barcode: '',
    kid: '',
    customer_name: '',
    wearer_name: '',
    employee_code: '',
    service_label: '',
    old_product_code: '',
    old_product_name: '',
    old_size: '',
    inseam: '',
    ...partial,
  }
}

function previewBody() {
  const missingLines = Array.from({ length: 200 }, (_, i) => errorLine({
    row: i + 2,
    reason: 'KIDに対応する着用者がありません',
    barcode: `MC-M${String(i + 1).padStart(3, '0')}`,
    kid: 'NOBODY',
    old_product_code: 'OLD-01',
    old_product_name: '冬ジャンパー',
    old_size: 'LL',
  }))
  return {
    counts: {
      rows: 205, import_new: 1, deleted: 0, skip_conflict: 0, errors: 204,
      unresolved_products: 0, unresolved_sizes: 1, off_master_size: 0,
    },
    errors: [
      errorLine({
        row: 2,
        reason: 'KIDに対応する着用者がありません',
        barcode: 'MC-M001',
        kid: 'NOBODY',
        old_product_code: 'OLD-01',
        old_product_name: '冬ジャンパー',
        old_size: 'LL',
      }),
      errorLine({
        row: 203,
        reason: '返却フラグの値が解釈できません',
        barcode: 'MC-FLAG',
        kid: 'K1',
        customer_name: 'ダミー商事',
        wearer_name: '山田',
        employee_code: 'E1',
        old_product_code: 'OLD-01',
        old_product_name: '冬ジャンパー',
        old_size: 'M',
      }),
      errorLine({
        row: 204,
        reason: '総丈が数値ではありません',
        barcode: 'MC-INS',
        kid: 'K1',
        customer_name: 'ダミー商事',
        wearer_name: '山田',
        employee_code: 'E1',
        old_product_code: 'OLD-01',
        old_product_name: '冬ジャンパー',
        old_size: 'L',
        inseam: '約78cm<script>',
      }),
    ],
    error_summary: [
      {
        reason: 'KIDに対応する着用者がありません',
        customer_name: '',
        contract_names: [],
        product_label: '',
        count: 201,
        lines: missingLines,
      },
      {
        reason: '返却フラグの値が解釈できません',
        customer_name: '',
        contract_names: [],
        product_label: '',
        count: 1,
        lines: [
          errorLine({
            row: 203,
            reason: '返却フラグの値が解釈できません',
            barcode: 'MC-FLAG',
            kid: 'K1',
            wearer_name: '山田',
            employee_code: 'E1',
            old_product_code: 'OLD-01',
            old_product_name: '冬ジャンパー',
            old_size: 'M',
          }),
        ],
      },
      {
        reason: 'この顧客の契約に登録された商品ではありません',
        customer_name: 'ダミー商事',
        contract_names: ['年間契約'],
        product_label: 'OLD-01 冬ジャンパー → J-1 / 作業ジャンパー',
        count: 1,
        lines: [
          errorLine({
            row: 204,
            reason: 'この顧客の契約に登録された商品ではありません',
            barcode: 'MC-CON',
            kid: 'K1',
            customer_name: 'ダミー商事',
            wearer_name: '山田',
            employee_code: 'E1',
            old_product_code: 'OLD-01',
            old_product_name: '冬ジャンパー',
            old_size: 'L',
          }),
        ],
      },
      {
        reason: '総丈が数値ではありません',
        customer_name: '',
        contract_names: [],
        product_label: '',
        count: 1,
        lines: [
          errorLine({
            row: 204,
            reason: '総丈が数値ではありません',
            barcode: 'MC-INS',
            kid: 'K1',
            wearer_name: '山田',
            employee_code: 'E1',
            old_product_code: 'OLD-01',
            old_product_name: '冬ジャンパー',
            old_size: 'L',
            inseam: '約78cm<script>',
          }),
        ],
      },
    ],
    product_groups: [{
      customer_id: 1,
      customer_name: 'ダミー商事',
      old_product_code: 'OLD-01',
      old_product_name: '冬ジャンパー',
      count: 2,
      service_label: 'レンタル',
      selected_label: '年間契約 ／ 作業ジャンパー',
      contract_id: 5,
      customer_product_id: 11,
      lines: [
        {
          department: '営業', wearer_name: '山田', employee_code: 'E1', kid: 'K1',
          master_code: 'MC-OK', size: 'M', ledger_code: '',
        },
        {
          department: '営業', wearer_name: '山田', employee_code: 'E1', kid: 'K1',
          master_code: 'MC-LL', size: 'LL', ledger_code: '',
        },
      ],
      sizes: [
        { old_size: 'M', size: 'M', needs_pick: false, options: ['M', 'L', '__keep_old__'], rows: [205] },
        {
          old_size: 'LL',
          size: '__keep_old__',
          needs_pick: true,
          options: ['M', 'L', '__keep_old__'],
          rows: [206],
          count: 1,
          lines: [{
            department: '営業', wearer_name: '山田', employee_code: 'E1', kid: 'K1',
            master_code: 'MC-LL', size: 'LL', ledger_code: '',
          }],
        },
      ],
    }],
    handles: [{
      id: 11, customer_id: 1, customer_product_id: 11,
      service_types: ['レンタル'],
      label: 'J-1 ／ 作業ジャンパー',
      code: 'J-1', name: '作業ジャンパー',
      color: '', embroidery: '', search: 'J-1 作業ジャンパー',
    }],
    contracts: [{
      contract_id: 5, customer_id: 1, name: '年間契約', kind: '個人レンタル',
      service_type: 'レンタル', service_label: 'レンタル',
      products: [{
        id: 11, customer_id: 1, contract_id: 5, customer_product_id: 11,
        code: 'J-1', name: '作業ジャンパー', label: 'J-1 ／ 作業ジャンパー',
        color: '', embroidery: '', sizes: ['M', 'L'], is_custom: false, custom_item_key: '', display_name: '',
      }],
    }],
    can_apply: true,
    keep_old_size: '__keep_old__',
    file_hash: 'dummy',
    product_map: { '1|レンタル|OLD-01': '5|11' },
  }
}

function makeFetch() {
  return async (url, opts = {}) => {
    const u = typeof url === 'string' ? url : String(url)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers: [{ id: 1, name: 'ダミー商事', kana: 'ダミーショウジ' }],
          products: [],
          handles: [],
          sites: [],
          presets: [],
          canWrite: true,
          canImport: true,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const entity = new URL(u, 'http://local').searchParams.get('entity')
      if (entity === 'summary') {
        return {
          ok: true,
          json: async () => ({
            sites: 1, active_wearers: 1, units: 1, in_use: 0, in_use_by_service: [],
            return_pending: 0, off_master_size: 0, loaned: 0, assigned: 0,
          }),
        }
      }
      if (entity === 'customer_counts') {
        return { ok: true, json: async () => ({ rows: [] }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    if (u === '/api/rental/idcode_import_preview') {
      assert.strictEqual(opts.method, 'POST')
      return { ok: true, json: async () => previewBody() }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot() {
  const dom = new JSDOM(HTML, { url: 'http://local/rental', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.fetch = makeFetch()
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(HEIGHT).call(window)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261219_idcode_error_inseam'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))

  const { window, $, document } = await boot()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)

  const file = new window.File(['dummy-idcode'], 'idcode.xlsx')
  file.arrayBuffer = async () => new TextEncoder().encode('dummy-idcode').buffer
  const input = $('#idcode-import-file')
  Object.defineProperty(input, 'files', { configurable: true, value: [file] })
  input.dispatchEvent(new window.Event('change', { bubbles: true }))
  $('#idcode-import-preview').click()
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)

  const tables = [...document.querySelectorAll('#idcode-import-result table')]
  assert.ok(tables.length >= 2)
  const errHeads = [...tables[0].querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(errHeads, ['行', 'バーコード', 'KID／着用者', '旧商品', 'サイズ', '総丈', '理由'])
  const errRows = [...tables[0].querySelectorAll('tbody tr')]
  assert.strictEqual(errRows.length, 3)
  assert.deepStrictEqual([...errRows[0].querySelectorAll('td')].map((td) => td.textContent), [
    '2行目', 'MC-M001', 'NOBODY', 'OLD-01 冬ジャンパー', 'LL', '', 'KIDに対応する着用者がありません',
  ])
  assert.deepStrictEqual([...errRows[1].querySelectorAll('td')].map((td) => td.textContent), [
    '203行目', 'MC-FLAG', 'K1／E1／山田', 'OLD-01 冬ジャンパー', 'M', '', '返却フラグの値が解釈できません',
  ])
  assert.deepStrictEqual([...errRows[2].querySelectorAll('td')].map((td) => td.textContent), [
    '204行目', 'MC-INS', 'K1／E1／山田', 'OLD-01 冬ジャンパー', 'L', '約78cm<script>', '総丈が数値ではありません',
  ])
  assert.strictEqual(errRows[2].querySelector('script'), null)
  assert.ok(errRows[2].innerHTML.includes('約78cm&lt;script&gt;'))

  const summaryHeads = [...tables[1].querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(summaryHeads, ['理由', '顧客', '契約・商品', '件数', '内訳'])
  const summaryRows = [...tables[1].querySelectorAll('tbody tr')]
  assert.strictEqual(summaryRows.length, 4)
  assert.strictEqual(summaryRows[0].querySelector('td').textContent, 'KIDに対応する着用者がありません')
  const missingBtn = summaryRows[0].querySelector('[data-idcode-error-detail]')
  const flagBtn = summaryRows[1].querySelector('[data-idcode-error-detail]')
  const contractBtn = summaryRows[2].querySelector('[data-idcode-error-detail]')
  const inseamBtn = summaryRows[3].querySelector('[data-idcode-error-detail]')
  assert.ok(missingBtn)
  assert.ok(flagBtn)
  assert.ok(contractBtn)
  assert.ok(inseamBtn)
  assert.strictEqual(missingBtn.textContent, '内訳')

  missingBtn.click()
  assert.strictEqual($('#idcode-detail').open, true)
  const missingTarget = $('#idcode-detail-target').textContent
  assert.ok(missingTarget.includes('KIDに対応する着用者がありません'))
  assert.ok(missingTarget.includes('201件'))
  assert.strictEqual($('#idcode-detail-note').hidden, false)
  assert.strictEqual($('#idcode-detail-note').textContent, '全201件中200件を表示')
  const missingHeads = [...$('#idcode-detail').querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(missingHeads, ['行', 'バーコード', 'KID／着用者', '旧商品', 'サイズ', '総丈', '理由'])
  const missingDetailRows = [...$('#idcode-detail').querySelectorAll('tbody tr')]
  assert.strictEqual(missingDetailRows.length, 200)
  assert.strictEqual(missingDetailRows[0].querySelector('td:nth-child(2)').textContent, 'MC-M001')
  assert.ok(missingDetailRows.every((tr) => tr.querySelector('td:nth-child(7)').textContent === 'KIDに対応する着用者がありません'))
  assert.ok(!missingDetailRows.some((tr) => tr.querySelector('td:nth-child(2)').textContent === 'MC-FLAG'))
  $('#idcode-detail-close').click()

  flagBtn.click()
  assert.strictEqual($('#idcode-detail').open, true)
  assert.ok($('#idcode-detail-target').textContent.includes('返却フラグの値が解釈できません'))
  assert.ok($('#idcode-detail-target').textContent.includes('1件'))
  assert.strictEqual($('#idcode-detail-note').hidden, true)
  const flagRows = [...$('#idcode-detail').querySelectorAll('tbody tr')]
  assert.strictEqual(flagRows.length, 1)
  assert.deepStrictEqual([...flagRows[0].querySelectorAll('td')].map((td) => td.textContent), [
    '203行目', 'MC-FLAG', 'K1／E1／山田', 'OLD-01 冬ジャンパー', 'M', '', '返却フラグの値が解釈できません',
  ])
  $('#idcode-detail-close').click()

  contractBtn.click()
  assert.strictEqual($('#idcode-detail').open, true)
  const contractTarget = $('#idcode-detail-target').textContent
  assert.ok(contractTarget.includes('この顧客の契約に登録された商品ではありません'))
  assert.ok(contractTarget.includes('ダミー商事'))
  assert.ok(contractTarget.includes('年間契約'))
  assert.ok(contractTarget.includes('OLD-01 冬ジャンパー → J-1 / 作業ジャンパー'))
  assert.ok(contractTarget.includes('1件'))
  const contractRows = [...$('#idcode-detail').querySelectorAll('tbody tr')]
  assert.strictEqual(contractRows.length, 1)
  assert.strictEqual(contractRows[0].querySelector('td:nth-child(2)').textContent, 'MC-CON')
  $('#idcode-detail-close').click()

  inseamBtn.click()
  assert.strictEqual($('#idcode-detail').open, true)
  assert.ok($('#idcode-detail-target').textContent.includes('総丈が数値ではありません'))
  assert.ok($('#idcode-detail-target').textContent.includes('1件'))
  const inseamHeads = [...$('#idcode-detail').querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(inseamHeads, ['行', 'バーコード', 'KID／着用者', '旧商品', 'サイズ', '総丈', '理由'])
  const inseamRows = [...$('#idcode-detail').querySelectorAll('tbody tr')]
  assert.strictEqual(inseamRows.length, 1)
  assert.deepStrictEqual([...inseamRows[0].querySelectorAll('td')].map((td) => td.textContent), [
    '204行目', 'MC-INS', 'K1／E1／山田', 'OLD-01 冬ジャンパー', 'L', '約78cm<script>', '総丈が数値ではありません',
  ])
  assert.strictEqual(inseamRows[0].querySelector('script'), null)
  assert.ok(inseamRows[0].innerHTML.includes('約78cm&lt;script&gt;'))
  $('#idcode-detail-close').click()

  const groupDetail = document.querySelector('[data-idcode-detail]')
  assert.ok(groupDetail)
  groupDetail.click()
  assert.strictEqual($('#idcode-detail').open, true)
  assert.ok($('#idcode-detail-target').textContent.includes('OLD-01'))
  assert.ok($('#idcode-detail-target').textContent.includes('2件'))
  const groupHeads = [...$('#idcode-detail').querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(groupHeads, ['部署', '着用者', 'KID', 'バーコード', 'サイズ', '台帳コード'])
  const groupCodes = [...$('#idcode-detail').querySelectorAll('tbody tr td:nth-child(4)')].map((td) => td.textContent)
  assert.deepStrictEqual(groupCodes, ['MC-OK', 'MC-LL'])
  $('#idcode-detail-close').click()

  const sizeBtn = document.querySelector('[data-idcode-size-detail][data-idcode-size-value="LL"]')
  assert.ok(sizeBtn)
  sizeBtn.click()
  assert.strictEqual($('#idcode-detail').open, true)
  assert.ok($('#idcode-detail-target').textContent.includes('サイズ：LL'))
  const sizeCodes = [...$('#idcode-detail').querySelectorAll('tbody tr td:nth-child(4)')].map((td) => td.textContent)
  assert.deepStrictEqual(sizeCodes, ['MC-LL'])
  $('#idcode-detail-close').click()

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
