'use strict'
/**
 * 識別コード取込プレビューの連続選択とハッシュ再計算（jsdom・ダミーデータのみ）。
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

function previewBody(extra = {}) {
  return {
    counts: {
      rows: 3, import_new: 3, deleted: 0, skip_conflict: 0, skip_excluded: 0, errors: 0,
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
        count: 1,
        service_label: 'レンタル',
        selected_label: '',
        sizes: [
          { old_size: 'LL', size: '', needs_pick: true, options: ['M', 'L', '__keep_old__'], rows: [2] },
        ],
      },
      {
        customer_id: 1,
        customer_name: 'ダミー商事',
        old_product_code: 'OLD-02',
        old_product_name: '夏シャツ',
        count: 1,
        service_label: 'レンタル',
        selected_label: '',
        sizes: [
          { old_size: 'XL', size: '', needs_pick: true, options: ['M', 'L', '__keep_old__'], rows: [3] },
        ],
      },
      {
        customer_id: 1,
        customer_name: 'ダミー商事',
        old_product_code: 'OLD-03',
        old_product_name: '帽子',
        count: 1,
        service_label: 'レンタル',
        selected_label: '',
        sizes: [],
      },
    ],
    handles: [
      {
        id: 11, customer_id: 1, customer_product_id: 11,
        service_types: ['レンタル'],
        label: 'J-1 ／ 作業ジャンパー',
        code: 'J-1', name: '作業ジャンパー',
        color: '', embroidery: '', search: 'J-1 作業ジャンパー',
      },
      {
        id: 14, customer_id: 1, customer_product_id: 14,
        service_types: ['レンタル'],
        label: 'S-2 ／ 夏シャツ',
        code: 'S-2', name: '夏シャツ',
        color: '', embroidery: '', search: 'S-2 夏シャツ',
      },
    ],
    contracts: [{
      contract_id: 5, customer_id: 1, name: '年間契約', kind: '個人レンタル',
      service_type: 'レンタル', service_label: 'レンタル',
      products: [
        product({ id: 11, customer_id: 1, contract_id: 5, code: 'J-1', name: '作業ジャンパー', label: 'J-1 ／ 作業ジャンパー' }),
        product({ id: 14, customer_id: 1, contract_id: 5, code: 'S-2', name: '夏シャツ', label: 'S-2 ／ 夏シャツ' }),
      ],
    }],
    can_apply: true,
    keep_old_size: '__keep_old__',
    file_hash: 'hash-idcode',
    product_file_hash: 'hash-product',
    contract_file_hash: '',
    ledger_file_hash: '',
    product_map: {},
    size_map: {},
    ...extra,
  }
}

const posted = []
let previewImpl = () => previewBody()
let conversions = 0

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
      const body = JSON.parse(opts.body)
      posted.push(body)
      return { ok: true, json: async () => previewImpl(body) }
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

function mapRows(document) {
  return [...document.querySelectorAll('.legacy-import-map-row')]
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(APP.includes('idcodePreviewDirty'))
  assert.ok(APP.includes('未反映の変更があります。プレビューを更新してから取り込んでください。'))

  const { window, $, document } = await boot()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)

  const file = new window.File(['dummy-idcode'], 'idcode.xlsx')
  file.arrayBuffer = async () => {
    conversions += 1
    return new TextEncoder().encode('dummy-idcode').buffer
  }
  const productFile = new window.File(['dummy-product'], 'product.xlsx')
  productFile.arrayBuffer = async () => {
    conversions += 1
    return new TextEncoder().encode('dummy-product').buffer
  }
  const input = $('#idcode-import-file')
  Object.defineProperty(input, 'files', { configurable: true, value: [file] })
  input.dispatchEvent(new window.Event('change', { bubbles: true }))
  const productInput = $('#idcode-product-file')
  Object.defineProperty(productInput, 'files', { configurable: true, value: [productFile] })
  productInput.dispatchEvent(new window.Event('change', { bubbles: true }))
  $('#idcode-import-preview').click()
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  assert.strictEqual(posted.length, 1)
  assert.ok(!posted[0].save_maps)
  assert.ok(posted[0].file.length > 0)
  assert.ok(posted[0].product_file.length > 0)
  assert.strictEqual(conversions, 2)
  assert.strictEqual($('#idcode-import-apply').disabled, false)

  const pickButtons = () => [...document.querySelectorAll('[data-idcode-product]')]
  pickButtons()[0].click()
  ;[...$('#idcode-product-pick').querySelectorAll('[data-idcode-hid]')]
    .find((btn) => btn.getAttribute('data-idcode-hid') === '11').click()
  await settle()
  pickButtons()[1].click()
  ;[...$('#idcode-product-pick').querySelectorAll('[data-idcode-hid]')]
    .find((btn) => btn.getAttribute('data-idcode-hid') === '14').click()
  await settle()
  pickButtons()[2].click()
  $('#idcode-product-pick-skip').click()
  await settle()

  const size1 = document.querySelector('[data-idcode-size="1|OLD-01|LL"]')
  const size2 = document.querySelector('[data-idcode-size="1|OLD-02|XL"]')
  assert.ok(size1)
  assert.ok(size2)
  size1.value = 'L'
  size1.dispatchEvent(new window.Event('change', { bubbles: true }))
  await settle()
  const size2After = document.querySelector('[data-idcode-size="1|OLD-02|XL"]')
  size2After.value = '__keep_old__'
  size2After.dispatchEvent(new window.Event('change', { bubbles: true }))
  await settle()

  assert.strictEqual(posted.length, 1)
  const rows = mapRows(document)
  assert.ok(rows[0].children[1].textContent.includes('作業ジャンパー'))
  assert.ok(rows[1].children[1].textContent.includes('夏シャツ'))
  assert.strictEqual(rows[2].children[1].textContent, '取り込まない')
  assert.ok(rows[2].textContent.includes('今回は取り込みません'))
  assert.strictEqual(document.querySelector('[data-idcode-size="1|OLD-01|LL"]').value, 'L')
  assert.strictEqual(document.querySelector('[data-idcode-size="1|OLD-02|XL"]').value, '__keep_old__')
  assert.strictEqual($('#idcode-import-apply').disabled, true)
  assert.ok(document.body.textContent.includes('未反映の変更があります。プレビューを更新してから取り込んでください。'))
  assert.ok($('#idcode-import-refresh-top'))
  assert.ok($('#idcode-import-refresh').classList.contains('idcode-preview-refresh-hot'))

  previewImpl = (body) => previewBody({
    product_map: body.product_map || {},
    size_map: body.size_map || {},
    product_groups: previewBody().product_groups.map((g) => {
      if (g.old_product_code === 'OLD-01') {
        return {
          ...g,
          selected_label: '年間契約 ／ 作業ジャンパー',
          contract_id: 5,
          customer_product_id: 11,
          sizes: [{ old_size: 'LL', size: 'L', needs_pick: true, options: ['M', 'L', '__keep_old__'], rows: [2] }],
        }
      }
      if (g.old_product_code === 'OLD-02') {
        return {
          ...g,
          selected_label: '年間契約 ／ 夏シャツ',
          contract_id: 5,
          customer_product_id: 14,
          sizes: [{ old_size: 'XL', size: '__keep_old__', needs_pick: true, options: ['M', 'L', '__keep_old__'], rows: [3] }],
        }
      }
      return { ...g, excluded: true, selected_label: '取り込まない', sizes: [] }
    }),
  })
  $('#idcode-import-refresh-top').click()
  await settle()
  assert.strictEqual(posted.length, 2)
  assert.strictEqual(posted[1].file, '')
  assert.strictEqual(posted[1].product_file, '')
  assert.strictEqual(posted[1].save_maps, true)
  assert.strictEqual(posted[1].file_hash, 'hash-idcode')
  assert.strictEqual(posted[1].product_file_hash, 'hash-product')
  assert.strictEqual(posted[1].product_map['1|レンタル|OLD-01'], '5|11')
  assert.strictEqual(posted[1].product_map['1|レンタル|OLD-02'], '5|14')
  assert.strictEqual(posted[1].product_map['1|レンタル|OLD-03'], '__skip__')
  assert.strictEqual(posted[1].size_map['1|OLD-01|LL'], 'L')
  assert.strictEqual(posted[1].size_map['1|OLD-02|XL'], '__keep_old__')
  assert.strictEqual(conversions, 2)
  assert.strictEqual($('#idcode-import-apply').disabled, false)
  assert.ok(!document.body.textContent.includes('未反映の変更があります。プレビューを更新してから取り込んでください。'))
  assert.strictEqual($('#idcode-import-refresh-top'), null)

  let missOnce = true
  previewImpl = (body) => {
    if (missOnce && !body.file) {
      missOnce = false
      return { cache_miss: true }
    }
    return previewBody({
      product_map: body.product_map || {},
      size_map: body.size_map || {},
    })
  }
  pickButtons()[0].click()
  ;[...$('#idcode-product-pick').querySelectorAll('[data-idcode-hid]')]
    .find((btn) => btn.getAttribute('data-idcode-hid') === '11').click()
  await settle()
  assert.strictEqual($('#idcode-import-apply').disabled, true)
  $('#idcode-import-refresh').click()
  await settle()
  assert.strictEqual(posted.length, 4)
  assert.strictEqual(posted[2].file, '')
  assert.strictEqual(posted[2].save_maps, true)
  assert.strictEqual(posted[2].file_hash, 'hash-idcode')
  assert.ok(posted[3].file.length > 0)
  assert.strictEqual(posted[3].save_maps, true)
  assert.ok(posted[3].product_file.length > 0)
  assert.strictEqual(posted[3].product_map['1|レンタル|OLD-01'], '5|11')
  assert.strictEqual(conversions, 2)
  assert.strictEqual($('#idcode-import-apply').disabled, false)

  $('#idcode-import-clear').click()
  assert.strictEqual($('#idcode-import-result').textContent, '')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
