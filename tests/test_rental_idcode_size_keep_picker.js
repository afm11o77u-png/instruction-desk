'use strict'
/**
 * 在庫にない旧サイズへ在庫サイズを割り当てたあとも確認欄を残す（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HEIGHT = fs.readFileSync(path.join(ROOT, 'org-diagram-height.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const CSS = fs.readFileSync(path.join(ROOT, 'rental_management/style.css'), 'utf8')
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
  return {
    counts: {
      rows: 3, import_new: 3, deleted: 0, skip_conflict: 0, errors: 0,
      unresolved_products: 0, unresolved_sizes: 0, off_master_size: 0,
    },
    errors: [],
    error_summary: [],
    product_groups: [{
      customer_id: 1,
      customer_name: 'ダミー商事',
      old_product_code: 'OLD-01',
      old_product_name: '冬ジャンパー',
      count: 3,
      service_label: 'レンタル',
      selected_label: '年間契約 ／ 作業ジャンパー',
      contract_id: 5,
      customer_product_id: 11,
      lines: [
        line({ master_code: 'MC-M1', size: 'M' }),
        line({ master_code: 'MC-LL1', size: 'LL' }),
        line({ master_code: 'MC-LL2', size: 'LL' }),
      ],
      sizes: [
        { old_size: 'M', size: 'M', needs_pick: false, options: ['M', 'L', '__keep_old__'], rows: [2] },
        {
          old_size: 'LL',
          size: 'L',
          needs_pick: true,
          options: ['M', 'L', '__keep_old__'],
          rows: [3, 4],
          count: 2,
          lines: [
            line({ master_code: 'MC-LL1', size: 'LL' }),
            line({ master_code: 'MC-LL2', size: 'LL' }),
          ],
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
    size_map: { '1|OLD-01|M': 'M', '1|OLD-01|LL': 'L' },
  }
}

const posted = []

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
      posted.push(JSON.parse(opts.body))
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(CSS.includes('.legacy-import-map{display:grid;gap:12px;margin:12px 0}'))
  assert.ok(CSS.includes('padding:12px 14px;border:1px solid #c9dad0;border-radius:10px;background:#fbfdfb'))
  assert.ok(CSS.includes('.legacy-import-map-row .wide{padding-top:8px;border-top:1px solid #e3ebe5;display:grid;gap:6px}'))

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

  const summary = document.querySelector('.legacy-import-summary')
  assert.ok(summary)
  assert.ok(summary.textContent.includes('在庫にないサイズで取り込む：0枚'))

  const row = document.querySelector('.legacy-import-map-row')
  assert.ok(row)
  const wide = row.querySelector('.wide')
  assert.ok(wide)
  assert.ok(wide.textContent.includes('M → M'))
  assert.ok(!wide.querySelector('[data-idcode-size="1|OLD-01|M"]'))

  const llSelect = wide.querySelector('[data-idcode-size="1|OLD-01|LL"]')
  assert.ok(llSelect)
  assert.strictEqual(llSelect.value, 'L')
  assert.strictEqual(llSelect.selectedOptions[0].textContent, 'L')
  const llPick = llSelect.closest('.legacy-import-size-pick')
  assert.ok(llPick)
  const llDetail = llPick.querySelector('[data-idcode-size-detail][data-idcode-size-value="LL"]')
  assert.ok(llDetail)
  assert.strictEqual(llDetail.textContent, '内訳（2件）')
  assert.ok(llPick.textContent.includes('元の行：3, 4'))
  assert.strictEqual(wide.querySelectorAll('[data-idcode-size]').length, 1)

  llDetail.click()
  assert.strictEqual($('#idcode-detail').open, true)
  assert.ok($('#idcode-detail-target').textContent.includes('サイズ：LL'))
  const llCodes = [...$('#idcode-detail').querySelectorAll('tbody tr td:nth-child(4)')].map((td) => td.textContent)
  assert.deepStrictEqual(llCodes, ['MC-LL1', 'MC-LL2'])
  $('#idcode-detail-close').click()

  const postedBeforeSize = posted.length
  llSelect.value = '__keep_old__'
  llSelect.dispatchEvent(new window.Event('change', { bubbles: true }))
  await settle()
  assert.strictEqual(posted.length, postedBeforeSize)
  const llSelectAfter = document.querySelector('[data-idcode-size="1|OLD-01|LL"]')
  assert.ok(llSelectAfter)
  assert.strictEqual(llSelectAfter.value, '__keep_old__')
  $('#idcode-import-refresh').click()
  await settle()
  const sent = posted[posted.length - 1]
  assert.strictEqual(sent.size_map['1|OLD-01|LL'], '__keep_old__')
  assert.strictEqual(sent.size_map['1|OLD-01|M'], 'M')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
