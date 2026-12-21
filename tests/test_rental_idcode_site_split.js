'use strict'
/**
 * 識別コード取込の「拠点別に分ける」「まとめる」（jsdom・ダミーデータのみ）。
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

function unsplitGroups() {
  return [
    {
      customer_id: 1,
      customer_name: 'ダミー商事',
      old_product_code: 'OLD-01',
      old_product_name: '冬ジャンパー',
      count: 3,
      service_label: 'レンタル',
      selected_label: '',
      base_key: '1|レンタル|OLD-01',
      site_split: false,
      site_id: '',
      site_name: '',
      site_count: 2,
      sizes: [
        { old_size: 'LL', size: '', needs_pick: true, options: ['M', 'L', '__keep_old__'], rows: [2] },
      ],
    },
    {
      customer_id: 1,
      customer_name: 'ダミー商事',
      old_product_code: 'OLD-02',
      old_product_name: '帽子',
      count: 1,
      service_label: 'レンタル',
      selected_label: '',
      base_key: '1|レンタル|OLD-02',
      site_split: false,
      site_id: '',
      site_name: '',
      site_count: 1,
      sizes: [],
    },
  ]
}

function splitGroups() {
  return [
    {
      customer_id: 1,
      customer_name: 'ダミー商事',
      old_product_code: 'OLD-01',
      old_product_name: '冬ジャンパー',
      count: 2,
      service_label: 'レンタル',
      selected_label: '',
      base_key: '1|レンタル|OLD-01',
      site_split: true,
      site_id: 'site-a',
      site_name: '本店',
      site_count: 2,
      sizes: [
        { old_size: 'LL', size: '', needs_pick: true, options: ['M', 'L', '__keep_old__'], rows: [2] },
      ],
    },
    {
      customer_id: 1,
      customer_name: 'ダミー商事',
      old_product_code: 'OLD-01',
      old_product_name: '冬ジャンパー',
      count: 1,
      service_label: 'レンタル',
      selected_label: '',
      base_key: '1|レンタル|OLD-01',
      site_split: true,
      site_id: '',
      site_name: '拠点未設定',
      site_count: 2,
      sizes: [
        { old_size: 'LL', size: '', needs_pick: true, options: ['M', 'L', '__keep_old__'], rows: [3] },
      ],
    },
    {
      customer_id: 1,
      customer_name: 'ダミー商事',
      old_product_code: 'OLD-02',
      old_product_name: '帽子',
      count: 1,
      service_label: 'レンタル',
      selected_label: '',
      base_key: '1|レンタル|OLD-02',
      site_split: false,
      site_id: '',
      site_name: '',
      site_count: 1,
      sizes: [],
    },
  ]
}

function previewBody(extra = {}) {
  return {
    counts: {
      rows: 4, import_new: 4, deleted: 0, skip_conflict: 0, skip_excluded: 0, errors: 0,
      unresolved_products: 0, unresolved_sizes: 0, off_master_size: 0,
    },
    errors: [],
    error_summary: [],
    product_groups: unsplitGroups(),
    split_site_keys: [],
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
        label: 'S-2 ／ 帽子',
        code: 'S-2', name: '帽子',
        color: '', embroidery: '', search: 'S-2 帽子',
      },
    ],
    contracts: [{
      contract_id: 5, customer_id: 1, name: '年間契約', kind: '個人レンタル',
      service_type: 'レンタル', service_label: 'レンタル',
      products: [
        product({ id: 11, customer_id: 1, contract_id: 5, code: 'J-1', name: '作業ジャンパー', label: 'J-1 ／ 作業ジャンパー' }),
        product({ id: 14, customer_id: 1, contract_id: 5, code: 'S-2', name: '帽子', label: 'S-2 ／ 帽子' }),
      ],
    }],
    can_apply: true,
    keep_old_size: '__keep_old__',
    file_hash: 'hash-idcode',
    product_file_hash: '',
    contract_file_hash: '',
    ledger_file_hash: '',
    product_map: {},
    size_map: {},
    ...extra,
  }
}

const posted = []
const applied = []
let previewImpl = () => previewBody()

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
    if (u === '/api/rental/idcode_import') {
      applied.push(JSON.parse(opts.body))
      return { ok: true, json: async () => ({ ok: true, saved: 3 }) }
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
  window.confirm = () => true
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(HEIGHT).call(window)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261222_dept_default_sticky_actions'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261222_dept_default_sticky_actions'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(APP.includes('拠点別に分ける'))
  assert.ok(APP.includes('まとめる'))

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
  assert.strictEqual(posted.length, 1)
  assert.ok(!Object.prototype.hasOwnProperty.call(posted[0], 'split_site_keys'))

  const rows = [...document.querySelectorAll('.legacy-import-map-row')]
  assert.strictEqual(rows.length, 2)
  assert.ok(rows[0].textContent.includes('拠点別に分ける'))
  assert.ok(!rows[1].textContent.includes('拠点別に分ける'))
  assert.ok(!rows[0].textContent.includes('まとめる'))

  previewImpl = (body) => previewBody({
    product_groups: splitGroups(),
    split_site_keys: body.split_site_keys || [],
    product_map: body.product_map || {},
    size_map: body.size_map || {},
  })
  document.querySelector('[data-idcode-split-site="1|レンタル|OLD-01"]').click()
  await settle()
  assert.strictEqual(posted.length, 2)
  assert.deepStrictEqual(posted[1].split_site_keys, ['1|レンタル|OLD-01'])
  assert.strictEqual(posted[1].save_maps, true)

  const splitRows = [...document.querySelectorAll('.legacy-import-map-row')]
  assert.strictEqual(splitRows.length, 3)
  assert.ok(splitRows[0].textContent.includes('拠点: 本店'))
  assert.ok(splitRows[1].textContent.includes('拠点: 拠点未設定'))
  assert.ok(splitRows[0].textContent.includes('まとめる'))
  assert.ok(splitRows[1].textContent.includes('まとめる'))
  assert.ok(!splitRows[2].textContent.includes('まとめる'))
  assert.ok(!splitRows[0].textContent.includes('拠点別に分ける'))

  const pickButtons = () => [...document.querySelectorAll('[data-idcode-product]')]
  assert.strictEqual(pickButtons()[0].getAttribute('data-idcode-product'), '1|レンタル|OLD-01@@site@@site-a')
  pickButtons()[0].click()
  ;[...$('#idcode-product-pick').querySelectorAll('[data-idcode-hid]')]
    .find((btn) => btn.getAttribute('data-idcode-hid') === '11').click()
  await settle()
  pickButtons()[1].click()
  $('#idcode-product-pick-skip').click()
  await settle()
  pickButtons()[2].click()
  ;[...$('#idcode-product-pick').querySelectorAll('[data-idcode-hid]')]
    .find((btn) => btn.getAttribute('data-idcode-hid') === '14').click()
  await settle()

  const sizeA = document.querySelector('[data-idcode-size="1|OLD-01@@site@@site-a|LL"]')
  assert.ok(sizeA)
  sizeA.value = 'L'
  sizeA.dispatchEvent(new window.Event('change', { bubbles: true }))
  await settle()

  previewImpl = (body) => previewBody({
    product_groups: splitGroups().map((g) => {
      if (g.site_id === 'site-a' && g.old_product_code === 'OLD-01') {
        return {
          ...g,
          selected_label: '年間契約 ／ 作業ジャンパー',
          contract_id: 5,
          customer_product_id: 11,
          sizes: [{ old_size: 'LL', size: 'L', needs_pick: true, options: ['M', 'L', '__keep_old__'], rows: [2] }],
        }
      }
      if (g.site_split && g.old_product_code === 'OLD-01') {
        return { ...g, excluded: true, selected_label: '取り込まない', sizes: [] }
      }
      return {
        ...g,
        selected_label: '年間契約 ／ 帽子',
        contract_id: 5,
        customer_product_id: 14,
      }
    }),
    split_site_keys: body.split_site_keys || [],
    product_map: body.product_map || {},
    size_map: body.size_map || {},
  })
  $('#idcode-import-refresh').click()
  await settle()
  const refresh = posted[posted.length - 1]
  assert.deepStrictEqual(refresh.split_site_keys, ['1|レンタル|OLD-01'])
  assert.strictEqual(refresh.product_map['1|レンタル|OLD-01@@site@@site-a'], '5|11')
  assert.strictEqual(refresh.product_map['1|レンタル|OLD-01@@site@@'], '__skip__')
  assert.strictEqual(refresh.product_map['1|レンタル|OLD-02'], '5|14')
  assert.strictEqual(refresh.size_map['1|OLD-01@@site@@site-a|LL'], 'L')

  $('#idcode-import-apply').click()
  await settle()
  assert.strictEqual(applied.length, 1)
  assert.deepStrictEqual(applied[0].split_site_keys, ['1|レンタル|OLD-01'])
  assert.strictEqual(applied[0].product_map['1|レンタル|OLD-01@@site@@site-a'], '5|11')
  assert.strictEqual(applied[0].product_map['1|レンタル|OLD-01@@site@@'], '__skip__')
  assert.strictEqual(applied[0].size_map['1|OLD-01@@site@@site-a|LL'], 'L')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
