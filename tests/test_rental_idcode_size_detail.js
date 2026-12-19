'use strict'
/**
 * 識別コード取込プレビューで、在庫にないサイズ行だけの内訳を開く（jsdom・ダミーデータのみ）。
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

function line(partial) {
  return {
    department: '営業',
    wearer_name: '山田',
    employee_code: 'E1',
    kid: 'K1',
    ledger_code: '',
    ...partial,
  }
}

function previewBody() {
  const groupLines = [
    line({ master_code: 'MC-M1', size: 'M' }),
    line({ master_code: 'MC-LL1', size: 'LL', wearer_name: '佐藤', employee_code: 'E2', kid: 'K2' }),
    line({ master_code: 'MC-M2', size: 'M' }),
    line({ master_code: 'MC-LL2', size: 'LL', wearer_name: '佐藤', employee_code: 'E2', kid: 'K2' }),
    line({ master_code: 'MC-EMPTY', size: '', wearer_name: '鈴木', employee_code: 'E3', kid: 'K3' }),
  ]
  return {
    counts: {
      rows: 5, import_new: 5, deleted: 0, skip_conflict: 0, errors: 0,
      unresolved_products: 0, unresolved_sizes: 0, off_master_size: 3,
    },
    errors: [],
    error_summary: [],
    product_groups: [{
      customer_id: 1,
      customer_name: 'ダミー商事',
      old_product_code: 'OLD-01',
      old_product_name: '冬ジャンパー',
      count: 5,
      service_label: 'レンタル',
      selected_label: '年間契約 ／ 作業ジャンパー',
      contract_id: 5,
      customer_product_id: 11,
      lines: groupLines,
      sizes: [
        { old_size: 'M', size: 'M', needs_pick: false, options: ['M', 'L', '__keep_old__'], rows: [2, 4] },
        {
          old_size: 'LL',
          size: '__keep_old__',
          needs_pick: true,
          options: ['M', 'L', '__keep_old__'],
          rows: [3, 5],
          count: 2,
          lines: [
            line({ master_code: 'MC-LL1', size: 'LL', wearer_name: '佐藤', employee_code: 'E2', kid: 'K2' }),
            line({ master_code: 'MC-LL2', size: 'LL', wearer_name: '佐藤', employee_code: 'E2', kid: 'K2' }),
          ],
        },
        {
          old_size: '',
          size: '__keep_old__',
          needs_pick: true,
          options: ['M', 'L', '__keep_old__'],
          rows: [6],
          count: 201,
          lines: Array.from({ length: 200 }, (_, i) => line({
            master_code: `MC-E${String(i + 1).padStart(3, '0')}`,
            size: '',
            wearer_name: '鈴木',
            employee_code: 'E3',
            kid: 'K3',
          })),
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261220_idcode_inseam_text_and_return_flag'))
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

  const row = document.querySelector('.legacy-import-map-row')
  assert.ok(row)
  const groupDetail = row.querySelector('[data-idcode-detail]')
  assert.ok(groupDetail)
  assert.strictEqual(groupDetail.textContent, '内訳')
  assert.strictEqual(row.querySelectorAll('[data-idcode-size-detail]').length, 2)
  assert.strictEqual(row.querySelectorAll('[data-idcode-size]').length, 2)

  const llBtn = row.querySelector('[data-idcode-size-detail][data-idcode-size-value="LL"]')
  const emptyBtn = [...row.querySelectorAll('[data-idcode-size-detail]')]
    .find((btn) => btn.getAttribute('data-idcode-size-value') === '')
  assert.ok(llBtn)
  assert.ok(emptyBtn)
  assert.strictEqual(llBtn.textContent, '内訳（2件）')
  assert.strictEqual(emptyBtn.textContent, '内訳（201件）')
  assert.ok(llBtn.previousElementSibling && llBtn.previousElementSibling.tagName === 'LABEL')
  assert.ok(llBtn.previousElementSibling.querySelector('[data-idcode-size]'))

  groupDetail.click()
  assert.strictEqual($('#idcode-detail').open, true)
  assert.ok($('#idcode-detail-target').textContent.includes('OLD-01'))
  assert.ok($('#idcode-detail-target').textContent.includes('5件'))
  assert.ok(!$('#idcode-detail-target').textContent.includes('サイズ：'))
  assert.strictEqual($('#idcode-detail-note').hidden, true)
  const groupCodes = [...$('#idcode-detail').querySelectorAll('tbody tr td:nth-child(4)')].map((td) => td.textContent)
  assert.deepStrictEqual(groupCodes, ['MC-M1', 'MC-LL1', 'MC-M2', 'MC-LL2', 'MC-EMPTY'])
  $('#idcode-detail-close').click()
  assert.strictEqual($('#idcode-detail').open, false)

  llBtn.click()
  assert.strictEqual($('#idcode-detail').open, true)
  assert.ok($('#idcode-detail-target').textContent.includes('ダミー商事'))
  assert.ok($('#idcode-detail-target').textContent.includes('OLD-01'))
  assert.ok($('#idcode-detail-target').textContent.includes('サイズ：LL'))
  assert.strictEqual($('#idcode-detail-note').hidden, true)
  const llRows = [...$('#idcode-detail').querySelectorAll('tbody tr')]
  assert.strictEqual(llRows.length, 2)
  const llCodes = llRows.map((tr) => tr.querySelector('td:nth-child(4)').textContent)
  assert.deepStrictEqual(llCodes, ['MC-LL1', 'MC-LL2'])
  assert.ok(llRows.every((tr) => tr.querySelector('td:nth-child(5)').textContent === 'LL'))
  assert.ok(!llCodes.includes('MC-M1'))
  assert.ok(!llCodes.includes('MC-EMPTY'))
  $('#idcode-detail-close').click()

  emptyBtn.click()
  assert.strictEqual($('#idcode-detail').open, true)
  assert.ok($('#idcode-detail-target').textContent.includes('サイズ：(空)'))
  assert.strictEqual($('#idcode-detail-note').hidden, false)
  assert.strictEqual($('#idcode-detail-note').textContent, '全201件中200件を表示')
  const emptyRows = [...$('#idcode-detail').querySelectorAll('tbody tr')]
  assert.strictEqual(emptyRows.length, 200)
  assert.strictEqual(emptyRows[0].querySelector('td:nth-child(4)').textContent, 'MC-E001')
  assert.strictEqual(emptyRows[199].querySelector('td:nth-child(4)').textContent, 'MC-E200')
  assert.ok(emptyRows.every((tr) => tr.querySelector('td:nth-child(5)').textContent === ''))
  $('#idcode-detail-close').click()

  groupDetail.click()
  assert.strictEqual($('#idcode-detail').open, true)
  assert.ok(!$('#idcode-detail-target').textContent.includes('サイズ：'))
  assert.strictEqual($('#idcode-detail').querySelectorAll('tbody tr').length, 5)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
