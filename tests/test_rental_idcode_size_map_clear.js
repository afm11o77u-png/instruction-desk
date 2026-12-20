'use strict'
/**
 * 識別コード取込で商品を選び直したとき、対象グループの size_map だけ消す（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HEIGHT = fs.readFileSync(path.join(ROOT, 'org-diagram-height.js'), 'utf8')
const HTML = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
  .replace(/<script[\s\S]*?<\/script>/g, '')

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 30; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function product(partial) {
  return {
    color: '',
    embroidery: '',
    sizes: ['M', 'L'],
    is_custom: false,
    custom_item_key: '',
    display_name: '',
    customer_product_id: partial.id,
    ...partial,
  }
}

function previewBody() {
  return {
    counts: {
      rows: 3, import_new: 0, deleted: 0, skip_conflict: 0, errors: 0,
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
        count: 2,
        service_label: 'レンタル',
        selected_label: '年間契約 ／ 作業ジャンパー',
        contract_id: 5,
        customer_product_id: 11,
        sizes: [
          { old_size: 'M', size: '__keep_old__', needs_pick: true, options: ['M', 'L', '__keep_old__'], rows: [2] },
        ],
      },
      {
        customer_id: 1,
        customer_name: 'ダミー商事',
        old_product_code: 'OLD-02',
        old_product_name: '夏シャツ',
        count: 1,
        service_label: 'レンタル',
        selected_label: '年間契約 ／ 夏シャツ',
        contract_id: 5,
        customer_product_id: 14,
        sizes: [
          { old_size: 'L', size: 'L', needs_pick: false, options: ['M', 'L', '__keep_old__'], rows: [3] },
        ],
      },
    ],
    handles: [
      {
        id: 11, customer_id: 1, customer_product_id: 11,
        service_types: ['レンタル'],
        label: 'J-1 ／ 作業ジャンパー',
        code: 'J-1', name: '作業ジャンパー',
        color: '', embroidery: '', search: 'J-1 作業ジャンパー',
        sizes: ['M', 'L'],
      },
      {
        id: 13, customer_id: 1, customer_product_id: 13,
        service_types: ['レンタル'],
        label: 'J-2 ／ 別ジャンパー',
        code: 'J-2', name: '別ジャンパー',
        color: '', embroidery: '', search: 'J-2 別ジャンパー',
        sizes: ['M', 'L'],
      },
      {
        id: 14, customer_id: 1, customer_product_id: 14,
        service_types: ['レンタル'],
        label: 'S-2 ／ 夏シャツ',
        code: 'S-2', name: '夏シャツ',
        color: '', embroidery: '', search: 'S-2 夏シャツ',
        sizes: ['M', 'L'],
      },
    ],
    contracts: [
      {
        contract_id: 5, customer_id: 1, name: '年間契約', kind: '個人レンタル',
        service_type: 'レンタル', service_label: 'レンタル',
        products: [
          product({ id: 11, customer_id: 1, contract_id: 5, code: 'J-1', name: '作業ジャンパー', label: 'J-1 ／ 作業ジャンパー' }),
          product({ id: 13, customer_id: 1, contract_id: 5, code: 'J-2', name: '別ジャンパー', label: 'J-2 ／ 別ジャンパー' }),
          product({ id: 14, customer_id: 1, contract_id: 5, code: 'S-2', name: '夏シャツ', label: 'S-2 ／ 夏シャツ' }),
        ],
      },
    ],
    can_apply: false,
    keep_old_size: '__keep_old__',
    file_hash: 'dummy',
    product_map: { '1|レンタル|OLD-01': '5|11', '1|レンタル|OLD-02': '5|14' },
    size_map: {
      '1|OLD-01|M': '__keep_old__',
      '1|OLD-01|L': 'S',
      '1|OLD-02|L': 'L',
      '1|OLD-02|M': 'M',
    },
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

async function previewOnce(window, $) {
  const file = new window.File(['dummy-idcode'], 'idcode.xlsx')
  file.arrayBuffer = async () => new TextEncoder().encode('dummy-idcode').buffer
  const input = $('#idcode-import-file')
  Object.defineProperty(input, 'files', { configurable: true, value: [file] })
  input.dispatchEvent(new window.Event('change', { bubbles: true }))
  $('#idcode-import-preview').click()
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
}

;(async () => {
  const { window, $, document } = await boot()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  await previewOnce(window, $)

  const buttons = [...document.querySelectorAll('[data-idcode-product]')]
  assert.strictEqual(buttons.length, 2)
  buttons[0].click()
  const dlg = $('#idcode-product-pick')
  assert.strictEqual(dlg.open, true)
  const pickButtons = () => [...dlg.querySelectorAll('[data-idcode-hid]')]
  const postedBeforePick = posted.length
  pickButtons().find((btn) => btn.getAttribute('data-idcode-hid') === '13').click()
  await settle()
  assert.strictEqual(posted.length, postedBeforePick)
  $('#idcode-import-refresh').click()
  await settle()
  const sent = posted[posted.length - 1]
  assert.strictEqual(sent.product_map['1|レンタル|OLD-01'], '5|13')
  assert.ok(!Object.prototype.hasOwnProperty.call(sent.size_map, '1|OLD-01|M'))
  assert.ok(!Object.prototype.hasOwnProperty.call(sent.size_map, '1|OLD-01|L'))
  assert.strictEqual(sent.size_map['1|OLD-02|L'], 'L')
  assert.strictEqual(sent.size_map['1|OLD-02|M'], 'M')

  const { window: window2, $: $2, document: document2 } = await boot()
  await previewOnce(window2, $2)
  const buttons2 = [...document2.querySelectorAll('[data-idcode-product]')]
  buttons2[0].click()
  assert.strictEqual($2('#idcode-product-pick').open, true)
  const postedBeforeSkip = posted.length
  $2('#idcode-product-pick-skip').click()
  await settle()
  assert.strictEqual(posted.length, postedBeforeSkip)
  $2('#idcode-import-refresh').click()
  await settle()
  const skipSent = posted[posted.length - 1]
  assert.strictEqual(skipSent.product_map['1|レンタル|OLD-01'], '__skip__')
  assert.ok(!Object.prototype.hasOwnProperty.call(skipSent.size_map, '1|OLD-01|M'))
  assert.ok(!Object.prototype.hasOwnProperty.call(skipSent.size_map, '1|OLD-01|L'))
  assert.strictEqual(skipSent.size_map['1|OLD-02|L'], 'L')
  assert.strictEqual(skipSent.size_map['1|OLD-02|M'], 'M')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
