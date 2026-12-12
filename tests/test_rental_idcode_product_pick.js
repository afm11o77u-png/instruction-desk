'use strict'
/**
 * 識別コード取込「在庫の商品を選ぶ」の対象表示（jsdom・ダミーデータのみ）。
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

const groups = [
  {
    customer_id: 1,
    customer_name: 'ダミー商事<script>',
    old_product_code: 'OLD-01',
    old_product_name: '冬ジャンパー&防寒',
    count: 4,
    selected_label: '作業ジャンパー（在庫）',
    sizes: [],
  },
  {
    customer_id: 2,
    customer_name: 'ダミー興業',
    old_product_code: 'OLD-02',
    old_product_name: '夏用シャツ',
    count: 2,
    selected_label: '',
    sizes: [],
  },
  {
    customer_id: 3,
    customer_name: 'ダミー運輸',
    old_product_code: 'OLD-03',
    old_product_name: '',
    count: 1,
    selected_label: '   ',
    sizes: [],
  },
]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 30; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function previewBody() {
  return {
    counts: {
      rows: 7, import_new: 0, deleted: 0, skip_conflict: 0, errors: 4,
      unresolved_products: 3, unresolved_sizes: 0, off_master_size: 0,
    },
    errors: [
      { row: 8, reason: '着用者に契約が紐づいていません' },
      { row: 9, reason: '対応商品が着用者の契約にありません' },
    ],
    error_summary: [
      {
        reason: '着用者に契約が紐づいていません',
        customer_name: 'ダミー興業',
        contract_names: [],
        product_label: 'OLD-02 夏用シャツ → S-2 / 夏シャツ',
        count: 1,
      },
      {
        reason: '対応商品が着用者の契約にありません',
        customer_name: 'ダミー商事<script>',
        contract_names: ['年間契約', '予備契約'],
        product_label: 'OLD-01 冬ジャンパー&防寒 → J-1 / 作業ジャンパー',
        count: 3,
      },
    ],
    product_groups: groups,
    handles: [
      {
        id: 11,
        customer_id: 1,
        label: '作業ジャンパー<script>',
        code: 'J-1',
        name: '作業ジャンパー',
        search: 'J-1 作業ジャンパー',
        contract_names: ['年間<script>契約', '予備&契約'],
      },
      {
        id: 12,
        customer_id: 1,
        label: '夏シャツ',
        code: 'S-2',
        name: '夏シャツ',
        search: 'S-2 夏シャツ',
        contract_names: ['スポット契約'],
      },
      {
        id: 21,
        customer_id: 2,
        label: '夏シャツ',
        code: 'S-2',
        name: '夏シャツ',
        search: '',
        contract_names: ['乙契約'],
      },
    ],
    can_apply: false,
    keep_old_size: '__keep_old__',
    file_hash: 'dummy',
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

function targetText($) {
  return $('#idcode-product-pick-target').textContent
}

;(async () => {
  const { window, $, document } = await boot()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  assert.ok(!document.body.textContent.includes('旧商品コードに対応する制服を選びます。'))
  assert.strictEqual(targetText($), '')

  const file = new window.File(['dummy-idcode'], 'idcode.xlsx')
  file.arrayBuffer = async () => new TextEncoder().encode('dummy-idcode').buffer
  const input = $('#idcode-import-file')
  Object.defineProperty(input, 'files', { configurable: true, value: [file] })
  input.dispatchEvent(new window.Event('change', { bubbles: true }))
  $('#idcode-import-preview').click()
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)

  const buttons = [...document.querySelectorAll('[data-idcode-product]')]
  assert.strictEqual(buttons.length, 3)

  const tables = [...document.querySelectorAll('#idcode-import-result table')]
  assert.strictEqual(tables.length, 2)
  assert.strictEqual(tables[0].querySelector('th').textContent, '行')
  const heads = [...tables[1].querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(heads, ['理由', '顧客', '契約・商品', '件数'])
  const summary = [...tables[1].querySelectorAll('tbody tr')]
  assert.strictEqual(summary.length, 2)
  assert.deepStrictEqual([...summary[0].querySelectorAll('td')].map((td) => td.textContent), [
    '対応商品が着用者の契約にありません',
    'ダミー商事<script>',
    '年間契約、予備契約 / OLD-01 冬ジャンパー&防寒 → J-1 / 作業ジャンパー',
    '3',
  ])
  assert.deepStrictEqual([...summary[1].querySelectorAll('td')].map((td) => td.textContent), [
    '着用者に契約が紐づいていません',
    'ダミー興業',
    'OLD-02 夏用シャツ → S-2 / 夏シャツ',
    '1',
  ])
  assert.strictEqual(tables[1].querySelector('script'), null)
  assert.ok(tables[1].innerHTML.includes('&lt;script&gt;'))
  assert.ok(tables[1].innerHTML.includes('冬ジャンパー&amp;防寒'))
  const detailsHtml = document.querySelector('#idcode-import-result details').innerHTML
  assert.ok(detailsHtml.indexOf('>行<') < detailsHtml.indexOf('契約・商品'))

  buttons[0].click()
  const dlg = $('#idcode-product-pick')
  assert.strictEqual(dlg.open, true)
  assert.strictEqual(
    targetText($),
    '対象：ダミー商事<script> ／ OLD-01 冬ジャンパー&防寒・4件\n現在：作業ジャンパー（在庫）'
  )
  assert.strictEqual(dlg.querySelector('#idcode-product-pick-target script'), null)
  assert.ok(!$('#idcode-product-pick-target').innerHTML.includes('<script>'))
  assert.ok($('#idcode-product-pick-target').innerHTML.includes('&lt;script&gt;'))
  assert.ok($('#idcode-product-pick-target').innerHTML.includes('冬ジャンパー&amp;防寒'))

  const pickButtons = () => [...$('#idcode-product-pick-list').querySelectorAll('button')]
  assert.strictEqual(pickButtons().length, 2)
  assert.strictEqual(pickButtons()[0].textContent, '作業ジャンパー<script>（年間<script>契約、予備&契約）')
  assert.strictEqual(pickButtons()[1].textContent, '夏シャツ（スポット契約）')
  assert.strictEqual(pickButtons()[0].querySelector('script'), null)
  assert.ok(pickButtons()[0].innerHTML.includes('作業ジャンパー&lt;script&gt;'))
  assert.ok(pickButtons()[0].innerHTML.includes('年間&lt;script&gt;契約'))
  assert.ok(pickButtons()[0].innerHTML.includes('予備&amp;契約'))

  const search = $('#idcode-product-pick-search')
  search.value = '予備'
  search.dispatchEvent(new window.Event('input', { bubbles: true }))
  assert.deepStrictEqual(pickButtons().map((btn) => btn.getAttribute('data-idcode-hid')), ['11'])
  search.value = 'スポット'
  search.dispatchEvent(new window.Event('input', { bubbles: true }))
  assert.deepStrictEqual(pickButtons().map((btn) => btn.getAttribute('data-idcode-hid')), ['12'])
  search.value = 'zzzz'
  search.dispatchEvent(new window.Event('input', { bubbles: true }))
  assert.strictEqual(pickButtons().length, 0)
  assert.strictEqual($('#idcode-product-pick-list').textContent, '候補がありません。')
  assert.ok(!$('#idcode-product-pick-list').textContent.includes('この顧客の契約に登録された商品がありません。'))

  $('#idcode-product-pick-close').click()
  assert.strictEqual(dlg.open, false)
  assert.strictEqual(targetText($), '')

  buttons[1].click()
  assert.strictEqual(dlg.open, true)
  assert.strictEqual(targetText($), '対象：ダミー興業 ／ OLD-02 夏用シャツ・2件')
  assert.strictEqual(pickButtons().length, 1)
  assert.strictEqual(pickButtons()[0].textContent, '夏シャツ（乙契約）')
  assert.ok(!targetText($).includes('OLD-01'))
  assert.ok(!targetText($).includes('ダミー商事'))
  assert.ok(!targetText($).includes('現在：'))

  $('#idcode-product-pick-close').click()
  buttons[2].click()
  assert.strictEqual(targetText($), '対象：ダミー運輸 ／ OLD-03・1件')
  assert.ok(!targetText($).includes('現在：'))
  assert.strictEqual($('#idcode-product-pick-list').textContent, 'この顧客の契約に登録された商品がありません。')
  search.value = '夏'
  search.dispatchEvent(new window.Event('input', { bubbles: true }))
  assert.strictEqual($('#idcode-product-pick-list').textContent, '候補がありません。')

  $('#idcode-product-pick-close').click()
  assert.strictEqual(targetText($), '')
  buttons[0].setAttribute('data-idcode-product', '9|MISSING')
  buttons[0].setAttribute('data-idcode-cid', '9')
  buttons[0].click()
  assert.strictEqual(dlg.open, true)
  assert.strictEqual(targetText($), '')
  assert.strictEqual($('#idcode-product-pick-title').textContent, '在庫の商品を選ぶ')

  $('#idcode-product-pick-close').click()
  assert.strictEqual(dlg.open, false)
  assert.strictEqual(targetText($), '')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
