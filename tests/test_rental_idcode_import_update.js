'use strict'
/**
 * 識別コード取込プレビューの更新件数表示と、取込時の expected.import_update 送信（jsdom・ダミーデータのみ）。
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

function previewBody(extra = {}) {
  return {
    counts: {
      rows: 5, import_new: 2, import_update: 3, deleted: 0, skip_conflict: 0, skip_excluded: 0, errors: 0,
      skip_unchanged: 1, factory_flag_changes: 2, return_to_returned: 1, return_to_unreturned: 1,
      return_to_loaned: 1, return_to_relabel: 0, return_to_discard: 0, keep_closed: 1,
      unresolved_products: 0, unresolved_sizes: 0, off_master_size: 0,
    },
    errors: [],
    error_summary: [],
    product_groups: [
      {
        customer_id: 1,
        customer_name: 'ダミー商事',
        old_product_code: 'OLD-01',
        old_product_name: '冬ジャンパー',
        count: 5,
        service_label: 'レンタル',
        selected_label: '年間契約 ／ 作業ジャンパー',
        contract_id: 5,
        customer_product_id: 11,
        sizes: [
          { old_size: 'M', size: 'M', needs_pick: false, options: ['M', 'L'], rows: [2, 3, 4, 5, 6] },
        ],
      },
    ],
    handles: [],
    contracts: [],
    can_apply: true,
    keep_old_size: '__keep_old__',
    file_hash: 'hash-idcode',
    product_file_hash: '',
    contract_file_hash: '',
    ledger_file_hash: '',
    product_map: { '1|レンタル|OLD-01': '5|11' },
    size_map: { '1|OLD-01|M': 'M' },
    ...extra,
  }
}

const applied = []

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
    if (u === '/api/rental/idcode_import') {
      assert.strictEqual(opts.method, 'POST')
      applied.push(JSON.parse(opts.body))
      return { ok: true, json: async () => ({ ok: true, saved: 5 }) }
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(APP.includes('更新 ${n.import_update || 0}'))
  assert.ok(APP.includes('import_update: n.import_update || 0'))
  assert.ok(!APP.includes('import_update: 0, errors: n.errors || 0'))

  const { window, $ } = await boot()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)

  const file = new window.File(['dummy-idcode'], 'idcode.xlsx')
  file.arrayBuffer = async () => new TextEncoder().encode('dummy-idcode').buffer
  const input = $('#idcode-import-file')
  Object.defineProperty(input, 'files', { configurable: true, value: [file] })
  input.dispatchEvent(new window.Event('change', { bubbles: true }))
  $('#idcode-import-preview').click()
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)

  const summary = window.document.querySelector('#idcode-import-result .legacy-import-summary')
  assert.ok(summary)
  assert.ok(summary.textContent.includes('取込 2'), summary.textContent)
  assert.ok(summary.textContent.includes('更新 3'), summary.textContent)
  assert.ok(summary.textContent.includes('取込 2 ／ 更新 3'), summary.textContent)
  assert.ok(summary.textContent.includes('工場フラグ変更 2'), summary.textContent)
  assert.ok(summary.textContent.includes('返却 1'), summary.textContent)
  assert.ok(summary.textContent.includes('未返却 1'), summary.textContent)
  assert.ok(summary.textContent.includes('貸与中 1'), summary.textContent)
  assert.ok(summary.textContent.includes('変更なし 1'), summary.textContent)
  assert.ok(summary.textContent.includes('返却済みのため変更しない 1'), summary.textContent)

  const apply = $('#idcode-import-apply')
  assert.ok(apply)
  assert.strictEqual(apply.disabled, false)
  apply.click()
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  assert.strictEqual(applied.length, 1)
  assert.strictEqual(applied[0].expected.import_new, 2)
  assert.strictEqual(applied[0].expected.import_update, 3)
  assert.strictEqual(applied[0].expected.errors, 0)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
