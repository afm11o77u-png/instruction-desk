'use strict'
/**
 * 識別コード取込「在庫の商品を選ぶ」の契約切替（jsdom・ダミーデータのみ）。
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
    service_label: 'レンタル',
    selected_label: '年間契約 ／ 作業ジャンパー（在庫）',
    contract_id: 5,
    customer_product_id: 11,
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

function product(partial) {
  return {
    color: '',
    embroidery: '',
    sizes: [],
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
      rows: 7, import_new: 0, deleted: 0, skip_conflict: 0, errors: 4,
      unresolved_products: 3, unresolved_sizes: 0, off_master_size: 0,
    },
    errors: [
      {
        row: 8, reason: '着用者に契約が紐づいていません',
        barcode: 'MC-NC', kid: 'K2', customer_name: 'ダミー興業',
        wearer_name: '佐藤', employee_code: 'E2',
        old_product_code: 'OLD-02', old_product_name: '夏用シャツ',
        old_size: 'M', inseam: '70',
        contract_names: [], product_label: 'OLD-02 夏用シャツ → S-2 / 夏シャツ',
      },
      {
        row: 9, reason: '対応商品が着用者の契約にありません',
        barcode: 'MC-CON', kid: 'K1', customer_name: 'ダミー商事<script>',
        wearer_name: '山田', employee_code: 'E1',
        old_product_code: 'OLD-01', old_product_name: '冬ジャンパー&防寒',
        old_size: 'L', inseam: '78cm',
        contract_names: ['年間契約', '予備契約'],
        product_label: 'OLD-01 冬ジャンパー&防寒 → J-1 / 作業ジャンパー',
      },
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
        count: 2,
      },
      {
        reason: '対応商品が着用者の契約にありません',
        customer_name: 'ダミー運輸',
        contract_names: ['配送契約'],
        product_label: 'OLD-03 → J-1 / 作業ジャンパー',
        count: 1,
      },
    ],
    product_groups: groups,
    handles: [
      {
        id: 11, customer_id: 1, customer_product_id: 11,
        service_types: ['レンタル', 'CL'],
        label: 'J-1 ／ 作業ジャンパー&防寒 ／ 紺 ／ ネーム&刺繍',
        code: 'J-1', name: '作業ジャンパー&防寒',
        color: '紺', embroidery: 'ネーム&刺繍', search: 'J-1 作業ジャンパー&防寒 紺 ネーム&刺繍',
      },
      {
        id: 13, customer_id: 1, customer_product_id: 13,
        service_types: ['レンタル'],
        label: 'J-1 ／ 作業ジャンパー',
        code: 'J-1', name: '作業ジャンパー',
        color: '', embroidery: '', search: 'J-1 作業ジャンパー',
      },
      {
        id: 12, customer_id: 1, customer_product_id: 12,
        service_types: ['CL'],
        label: 'C-1 ／ クリーニング ／ 白 ／ プレス',
        code: 'C-1', name: 'クリーニング',
        color: '白', embroidery: 'プレス', search: 'C-1 クリーニング 白 プレス',
      },
      {
        id: 14, customer_id: 1, customer_product_id: 14,
        service_types: ['レンタル'],
        label: 'S-2 ／ 夏シャツ ／ プリント',
        code: 'S-2', name: '夏シャツ',
        color: '', embroidery: 'プリント', search: 'S-2 夏シャツ プリント',
      },
      {
        id: 21, customer_id: 2, customer_product_id: 21,
        service_types: ['レンタル'],
        label: 'S-2 ／ 夏シャツ ／ 水色',
        code: 'S-2', name: '夏シャツ',
        color: '水色', embroidery: '', processing: '', search: 'S-2 夏シャツ 水色',
      },
    ],
    contracts: [
      {
        contract_id: 5, customer_id: 1, name: '年間契約', kind: '個人レンタル',
        service_type: 'レンタル', service_label: 'レンタル',
        products: [
          product({ id: 13, customer_id: 1, contract_id: 5, code: 'J-1', name: '作業ジャンパー', label: 'J-1 ／ 作業ジャンパー' }),
          product({
            id: 11, customer_id: 1, contract_id: 5, code: 'J-1', name: '作業ジャンパー&防寒',
            color: '紺', embroidery: 'ネーム&刺繍',
            label: 'J-1 ／ 作業ジャンパー&防寒 ／ 紺 ／ ネーム&刺繍',
          }),
        ],
      },
      {
        contract_id: 6, customer_id: 1, name: '予備契約', kind: '個人レンタル',
        service_type: 'レンタル', service_label: 'レンタル',
        products: [
          product({
            id: 11, customer_id: 1, contract_id: 6, code: 'J-1', name: '作業ジャンパー&防寒',
            color: '紺', embroidery: 'ネーム&刺繍', unit_price: 320,
            label: 'J-1 ／ 作業ジャンパー&防寒 ／ 紺 ／ ネーム&刺繍',
          }),
          product({
            id: 14, customer_id: 1, contract_id: 6, code: 'S-2', name: '夏シャツ',
            embroidery: 'プリント', label: 'S-2 ／ 夏シャツ ／ プリント',
          }),
        ],
      },
      {
        contract_id: 7, customer_id: 1, name: 'CL契約', kind: 'その他',
        service_type: 'CL', service_label: 'CL',
        products: [
          product({
            id: 12, customer_id: 1, contract_id: 7, code: 'C-1', name: 'クリーニング',
            color: '白', embroidery: 'プレス', label: 'C-1 ／ クリーニング ／ 白 ／ プレス',
          }),
        ],
      },
      {
        contract_id: 8, customer_id: 2, name: 'B契約', kind: '個人レンタル',
        service_type: 'レンタル', service_label: 'レンタル',
        products: [
          product({
            id: 21, customer_id: 2, contract_id: 8, code: 'S-2', name: '夏シャツ',
            color: '水色', label: 'S-2 ／ 夏シャツ ／ 水色',
          }),
        ],
      },
    ],
    can_apply: false,
    keep_old_size: '__keep_old__',
    file_hash: 'dummy',
  }
}

const posted = []
let previewSource = previewBody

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
      return { ok: true, json: async () => previewSource() }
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
  assert.strictEqual($('#idcode-product-pick-search'), null)
  assert.ok($('#idcode-product-pick-contract'))
  assert.ok($('#idcode-product-pick-skip'))
  assert.strictEqual($('#idcode-product-pick-skip').textContent, '取り込まない（割り当てない）')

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
  assert.strictEqual(document.querySelectorAll('[data-idcode-detail]').length, 3)
  assert.strictEqual(document.querySelector('.idcode-price'), null)

  const tables = [...document.querySelectorAll('#idcode-import-result table')]
  assert.strictEqual(tables.length, 1)
  const heads = [...tables[0].querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(heads, ['行', 'バーコード', '顧客', 'KID／着用者', '旧商品', 'サイズ', '総丈', '理由', '操作'])
  const errRows = [...tables[0].querySelectorAll('tbody tr')]
  assert.strictEqual(errRows.length, 2)
  assert.deepStrictEqual([...errRows[0].querySelectorAll('td')].map((td) => td.textContent), [
    '8行目', 'MC-NC', 'ダミー興業', 'K2／E2／佐藤', 'OLD-02 夏用シャツ', 'M', '70',
    '着用者に契約が紐づいていません（OLD-02 夏用シャツ → S-2 / 夏シャツ）',
    '',
  ])
  assert.deepStrictEqual([...errRows[1].querySelectorAll('td')].map((td) => td.textContent), [
    '9行目', 'MC-CON', 'ダミー商事<script>', 'K1／E1／山田', 'OLD-01 冬ジャンパー&防寒', 'L', '78cm',
    '対応商品が着用者の契約にありません（年間契約、予備契約 / OLD-01 冬ジャンパー&防寒 → J-1 / 作業ジャンパー）',
    '',
  ])
  assert.strictEqual(tables[0].querySelector('script'), null)
  assert.ok(tables[0].innerHTML.includes('&lt;script&gt;'))
  assert.ok(tables[0].innerHTML.includes('冬ジャンパー&amp;防寒'))
  assert.strictEqual(document.querySelector('[data-idcode-error-detail]'), null)
  assert.ok(![...document.querySelectorAll('#idcode-import-result th')].some((th) => th.textContent === '契約・商品'))
  const details = document.querySelector('#idcode-import-result details')
  const summaryBtn = details.querySelector('summary [data-idcode-error-summary]')
  assert.ok(summaryBtn)
  assert.strictEqual(summaryBtn.textContent, '理由別件数')
  const detailsOpen = details.open
  summaryBtn.click()
  assert.strictEqual(details.open, detailsOpen)
  assert.strictEqual($('#idcode-detail').open, true)
  assert.ok($('#idcode-detail-target').textContent.includes('総エラー 4件'))
  const reasonHeads = [...$('#idcode-detail').querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(reasonHeads, ['理由', '件数'])
  const reasonRows = [...$('#idcode-detail').querySelectorAll('tbody tr')]
  assert.strictEqual(reasonRows.length, 2)
  assert.deepStrictEqual([...reasonRows[0].querySelectorAll('td')].map((td) => td.textContent), [
    '対応商品が着用者の契約にありません', '3',
  ])
  assert.deepStrictEqual([...reasonRows[1].querySelectorAll('td')].map((td) => td.textContent), [
    '着用者に契約が紐づいていません', '1',
  ])
  $('#idcode-detail-close').click()

  const mapRows = () => [...document.querySelectorAll('.legacy-import-map-row')]
  assert.strictEqual(
    mapRows()[0].children[1].textContent,
    '年間契約 ／ J-1 ／ 作業ジャンパー&防寒 ／ 紺 ／ ネーム&刺繍'
  )
  assert.ok(mapRows()[0].children[1].innerHTML.includes('ネーム&amp;刺繍'))
  assert.strictEqual(mapRows()[0].children[1].querySelector('script'), null)
  assert.strictEqual(mapRows()[1].children[1].textContent, '未選択')

  buttons[0].click()
  const dlg = $('#idcode-product-pick')
  assert.strictEqual(dlg.open, true)
  assert.strictEqual(
    targetText($),
    '対象：ダミー商事<script> ／ OLD-01 冬ジャンパー&防寒・レンタル・4件\n現在：年間契約 ／ 作業ジャンパー（在庫）'
  )
  const contractSel = $('#idcode-product-pick-contract')
  assert.strictEqual(contractSel.disabled, false)
  assert.deepStrictEqual([...contractSel.options].map((opt) => opt.value), ['5', '6'])
  assert.strictEqual(contractSel.value, '5')
  const pickButtons = () => [...dlg.querySelectorAll('[data-idcode-hid]')]
  assert.strictEqual(pickButtons().length, 2)
  assert.deepStrictEqual(pickButtons().map((btn) => btn.getAttribute('data-idcode-contract')), ['5', '5'])
  assert.deepStrictEqual(pickButtons().map((btn) => btn.getAttribute('data-idcode-hid')), ['13', '11'])
  assert.strictEqual(pickButtons()[0].textContent, 'J-1 ／ 作業ジャンパー')
  assert.ok(!pickButtons()[0].textContent.includes('／ ／'))
  assert.ok(!pickButtons()[0].textContent.endsWith('／'))
  assert.strictEqual(pickButtons()[1].textContent, 'J-1 ／ 作業ジャンパー&防寒 ／ 紺 ／ ネーム&刺繍')
  assert.strictEqual(pickButtons()[1].querySelector('script'), null)
  assert.ok(pickButtons()[1].innerHTML.includes('作業ジャンパー&amp;防寒'))
  assert.ok(pickButtons()[1].innerHTML.includes('ネーム&amp;刺繍'))
  assert.ok(!dlg.innerHTML.includes('CL契約'))
  assert.ok(!dlg.innerHTML.includes('プレス'))
  assert.strictEqual(dlg.querySelector('#idcode-product-pick-target script'), null)
  assert.ok(!$('#idcode-product-pick-target').innerHTML.includes('<script>'))
  assert.ok($('#idcode-product-pick-target').innerHTML.includes('&lt;script&gt;'))
  assert.ok($('#idcode-product-pick-target').innerHTML.includes('冬ジャンパー&amp;防寒'))

  contractSel.value = '6'
  contractSel.dispatchEvent(new window.Event('change', { bubbles: true }))
  assert.deepStrictEqual(pickButtons().map((btn) => btn.getAttribute('data-idcode-hid')), ['11', '14'])
  assert.deepStrictEqual(pickButtons().map((btn) => btn.getAttribute('data-idcode-contract')), ['6', '6'])
  assert.strictEqual(pickButtons()[0].textContent, 'J-1 ／ 作業ジャンパー&防寒 ／ 紺 ／ ネーム&刺繍 ／ 320円')
  assert.strictEqual(pickButtons()[1].textContent, 'S-2 ／ 夏シャツ ／ プリント')
  const postedBeforePick = posted.length
  pickButtons().find((btn) => btn.getAttribute('data-idcode-hid') === '11').click()
  await settle()
  assert.strictEqual(posted.length, postedBeforePick)
  assert.ok(document.querySelector('.legacy-import-map-row').children[1].textContent.includes('作業ジャンパー&防寒'))
  assert.strictEqual($('#idcode-import-apply').disabled, true)
  $('#idcode-import-refresh').click()
  await settle()
  const sent = posted[posted.length - 1]
  assert.strictEqual(sent.product_map['1|レンタル|OLD-01'], '6|11')

  $('#idcode-product-pick-close').click()
  assert.strictEqual(dlg.open, false)
  assert.strictEqual(targetText($), '')

  buttons[1].click()
  assert.strictEqual(dlg.open, true)
  assert.strictEqual(targetText($), '対象：ダミー興業 ／ OLD-02 夏用シャツ・2件')
  assert.deepStrictEqual([...$('#idcode-product-pick-contract').options].map((opt) => opt.value), ['8'])
  assert.strictEqual($('#idcode-product-pick-contract').value, '8')
  assert.strictEqual(pickButtons().length, 1)
  assert.strictEqual(pickButtons()[0].getAttribute('data-idcode-contract'), '8')
  assert.strictEqual(pickButtons()[0].getAttribute('data-idcode-hid'), '21')
  assert.strictEqual(pickButtons()[0].textContent, 'S-2 ／ 夏シャツ ／ 水色')
  assert.ok(!pickButtons()[0].textContent.includes('／ ／'))
  assert.ok(!targetText($).includes('OLD-01'))
  assert.ok(!targetText($).includes('ダミー商事'))
  assert.ok(!targetText($).includes('現在：'))

  $('#idcode-product-pick-close').click()
  buttons[2].click()
  assert.strictEqual(targetText($), '対象：ダミー運輸 ／ OLD-03・1件')
  assert.ok(!targetText($).includes('現在：'))
  assert.strictEqual($('#idcode-product-pick-contract').options.length, 0)
  assert.strictEqual($('#idcode-product-pick-list').textContent, 'この顧客に該当する有効契約がありません。')
  assert.ok($('#idcode-product-pick-skip'))
  assert.strictEqual($('#idcode-product-pick-skip').disabled, false)
  previewSource = () => {
    const body = previewBody()
    body.product_groups = groups.map((g) => (
      g.old_product_code === 'OLD-03'
        ? { ...g, excluded: true, selected_label: '取り込まない', sizes: [] }
        : g
    ))
    body.counts = { ...body.counts, skip_excluded: 1, unresolved_products: 2 }
    body.product_map = { '3|OLD-03': '__skip__' }
    return body
  }
  const postedBeforeSkip = posted.length
  $('#idcode-product-pick-skip').click()
  await settle()
  assert.strictEqual(posted.length, postedBeforeSkip)
  assert.strictEqual(dlg.open, false)
  const skipRowLocal = mapRows()[2]
  assert.strictEqual(skipRowLocal.children[1].textContent, '取り込まない')
  assert.ok(skipRowLocal.textContent.includes('今回は取り込みません'))
  assert.strictEqual(skipRowLocal.querySelector('select'), null)
  $('#idcode-import-refresh').click()
  await settle()
  const skipSent = posted[posted.length - 1]
  assert.strictEqual(skipSent.product_map['3|OLD-03'], '__skip__')
  const skipRow = mapRows()[2]
  assert.strictEqual(skipRow.children[1].textContent, '取り込まない')
  assert.ok(skipRow.textContent.includes('今回は取り込みません'))
  assert.strictEqual(skipRow.querySelector('select'), null)
  assert.ok(document.querySelector('.legacy-import-summary').textContent.includes('取り込まない 1'))

  previewSource = previewBody
  $('#idcode-import-preview').click()
  await settle()
  const buttonsAfterSkip = [...document.querySelectorAll('[data-idcode-product]')]
  buttonsAfterSkip[0].setAttribute('data-idcode-product', '9|MISSING')
  buttonsAfterSkip[0].setAttribute('data-idcode-cid', '9')
  buttonsAfterSkip[0].click()
  assert.strictEqual(dlg.open, true)
  assert.strictEqual(targetText($), '')
  assert.strictEqual($('#idcode-product-pick-title').textContent, '在庫の商品を選ぶ')
  assert.strictEqual($('#idcode-product-pick-list').textContent, 'この顧客に該当する有効契約がありません。')

  $('#idcode-product-pick-close').click()
  assert.strictEqual(dlg.open, false)
  assert.strictEqual(targetText($), '')

  const lines = []
  for (let i = 0; i < 200; i++) {
    const unmatched = i === 4
    const blank = i === 5
    lines.push({
      department: i === 0 ? '営業<script>' : '部署' + i,
      wearer_name: i === 0 ? '山田&田' : '名' + i,
      employee_code: 'E' + i,
      kid: 'K' + i,
      master_code: 'MC' + String(i + 1).padStart(4, '0'),
      size: 'L',
      ledger_code: 'LD' + i,
      unit_price1: unmatched || blank ? null : (i === 3 ? 0 : 240),
      unit_price2: unmatched || blank ? null : (i === 3 ? 0 : 100),
      ledger_matched: !unmatched,
    })
  }
  const detailGroup = {
    customer_id: 1,
    customer_name: 'ダミー商事',
    old_product_code: 'OLD-01',
    old_product_name: '冬ジャンパー',
    count: 201,
    service_label: 'レンタル',
    selected_label: '年間契約 ／ 作業ジャンパー（在庫）',
    contract_id: 5,
    customer_product_id: 11,
    sizes: [],
    lines,
    unit_price1_summary: '0円 / 240円 / 空 / 未一致',
    unit_price2_summary: '0円 / 100円 / 空',
  }
  const detailHandle = {
    id: 11, customer_id: 1, customer_product_id: 11,
    service_types: ['レンタル'],
    label: 'J-1 ／ 作業ジャンパー',
    code: 'J-1', name: '作業ジャンパー',
    color: '', embroidery: '', search: 'J-1 作業ジャンパー',
  }
  function detailPreview(ledgerLoaded) {
    return {
      counts: {
        rows: 201, import_new: 201, deleted: 0, skip_conflict: 0, errors: 0,
        unresolved_products: 0, unresolved_sizes: 0, off_master_size: 0,
      },
      errors: [],
      error_summary: [],
      product_groups: [{
        ...detailGroup,
        count: ledgerLoaded ? 201 : 200,
      }],
      handles: [detailHandle],
      contracts: [{
        contract_id: 5, customer_id: 1, name: '年間契約', kind: '個人レンタル',
        service_type: 'レンタル', service_label: 'レンタル',
        products: [
          product({ id: 11, customer_id: 1, contract_id: 5, code: 'J-1', name: '作業ジャンパー', label: 'J-1 ／ 作業ジャンパー' }),
        ],
      }],
      can_apply: true,
      keep_old_size: '__keep_old__',
      file_hash: 'dummy',
      ledger_loaded: ledgerLoaded,
      ledger_file_hash: ledgerLoaded ? 'ledger-hash' : '',
    }
  }

  const ledgerFile = new window.File(['ledger'], 'ledger.csv')
  ledgerFile.arrayBuffer = async () => new TextEncoder().encode('台帳').buffer
  const ledgerInput = $('#idcode-ledger-file')
  Object.defineProperty(ledgerInput, 'files', { configurable: true, value: [ledgerFile] })
  ledgerInput.dispatchEvent(new window.Event('change', { bubbles: true }))
  previewSource = () => detailPreview(true)
  $('#idcode-import-preview').click()
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  const sentLedger = posted[posted.length - 1]
  assert.strictEqual(sentLedger.ledger_filename, 'ledger.csv')
  assert.ok(sentLedger.ledger_file.length > 0)

  const price = document.querySelector('.idcode-price')
  assert.ok(price)
  assert.ok(price.textContent.includes('顧客単価 0円 / 240円 / 空 / 未一致'))
  assert.ok(price.querySelector('.muted').textContent.includes('工場単価 0円 / 100円 / 空'))
  assert.strictEqual(price.querySelector('script'), null)
  const detailRow = document.querySelector('.legacy-import-map-row')
  assert.ok(detailRow.children[0].textContent.includes('顧客単価'))
  assert.ok(!detailRow.children[1].textContent.includes('顧客単価'))
  assert.ok(detailRow.children[1].textContent.includes('年間契約'))
  assert.ok(detailRow.children[1].textContent.includes('作業ジャンパー'))
  assert.strictEqual(detailRow.querySelector('[data-idcode-product]').textContent, '商品を選ぶ')

  detailRow.querySelector('[data-idcode-detail]').click()
  const detailDlg = $('#idcode-detail')
  assert.strictEqual(detailDlg.open, true)
  assert.ok($('#idcode-detail-target').textContent.includes('OLD-01'))
  assert.ok($('#idcode-detail-target').textContent.includes('201件'))
  assert.strictEqual($('#idcode-detail-note').hidden, false)
  assert.strictEqual($('#idcode-detail-note').textContent, '全201件中200件を表示')
  const head = [...detailDlg.querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(head, ['部署', '着用者', 'KID', 'バーコード', 'サイズ', '台帳コード', '顧客単価', '工場単価'])
  const bodyRows = [...detailDlg.querySelectorAll('tbody tr')]
  assert.strictEqual(bodyRows.length, 200)
  const firstCells = [...bodyRows[0].querySelectorAll('td')].map((td) => td.textContent)
  assert.deepStrictEqual(firstCells, ['営業<script>', 'E0／山田&田', 'K0', 'MC0001', 'L', 'LD0', '240円', '100円'])
  assert.strictEqual(bodyRows[0].querySelector('script'), null)
  assert.ok(bodyRows[0].innerHTML.includes('営業&lt;script&gt;'))
  assert.ok(bodyRows[0].innerHTML.includes('山田&amp;田'))
  const zeroCells = [...bodyRows[3].querySelectorAll('td')].map((td) => td.textContent)
  assert.strictEqual(zeroCells[6], '0円')
  assert.strictEqual(zeroCells[7], '0円')
  const missCells = [...bodyRows[4].querySelectorAll('td')].map((td) => td.textContent)
  assert.strictEqual(missCells[6], '未一致')
  assert.strictEqual(missCells[7], '未一致')
  const blankCells = [...bodyRows[5].querySelectorAll('td')].map((td) => td.textContent)
  assert.strictEqual(blankCells[6], '空')
  assert.strictEqual(blankCells[7], '空')
  assert.strictEqual(bodyRows[199].querySelector('td:nth-child(4)').textContent, 'MC0200')

  $('#idcode-detail-close').click()
  assert.strictEqual(detailDlg.open, false)

  detailRow.querySelector('[data-idcode-product]').click()
  assert.strictEqual($('#idcode-product-pick').open, true)
  assert.ok(targetText($).includes('OLD-01'))
  $('#idcode-product-pick-close').click()
  assert.strictEqual($('#idcode-product-pick').open, false)

  previewSource = () => detailPreview(false)
  $('#idcode-import-preview').click()
  await settle()
  assert.strictEqual(document.querySelector('.idcode-price'), null)
  document.querySelector('[data-idcode-detail]').click()
  assert.strictEqual($('#idcode-detail').open, true)
  assert.strictEqual($('#idcode-detail-note').hidden, true)
  assert.strictEqual($('#idcode-detail-note').textContent, '')
  const plainHead = [...$('#idcode-detail').querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(plainHead, ['部署', '着用者', 'KID', 'バーコード', 'サイズ', '台帳コード'])
  assert.strictEqual($('#idcode-detail').querySelectorAll('tbody tr').length, 200)
  $('#idcode-detail-close').click()

  previewSource = () => ({
    counts: {
      rows: 2, import_new: 2, deleted: 0, skip_conflict: 0, errors: 0,
      unresolved_products: 0, unresolved_sizes: 0, off_master_size: 0,
    },
    errors: [],
    error_summary: [],
    product_groups: [{
      customer_id: 1,
      customer_name: 'ダミー商事',
      old_product_code: 'OLD-CL',
      old_product_name: '名入れタオル',
      count: 2,
      service_label: 'CL',
      selected_label: 'CL契約 ／ 白衣',
      contract_id: 7,
      customer_product_id: 0,
      custom_item_key: 'cl:白衣',
      is_custom: true,
      sizes: [
        { old_size: 'LL', size: 'LL', needs_pick: true, options: ['L', '__keep_old__'], rows: [2] },
        { old_size: '', size: '', needs_pick: true, options: ['__keep_old__'], rows: [3] },
      ],
    }],
    handles: [
      {
        id: 12, customer_id: 1, customer_product_id: 12,
        service_types: ['CL'], is_custom: false,
        label: 'C-1 ／ クリーニング',
        code: 'C-1', name: 'クリーニング', color: '', embroidery: '', search: 'C-1 クリーニング',
      },
      {
        id: 'cl:白衣', customer_id: 1, customer_product_id: 0,
        custom_item_key: 'cl:白衣', is_custom: true, display_name: '白衣',
        service_types: ['CL'], sizes: [],
        label: '白衣', code: '', name: '白衣', color: '', embroidery: '', search: '白衣',
      },
    ],
    contracts: [{
      contract_id: 7, customer_id: 1, name: 'CL契約', kind: 'その他',
      service_type: 'CL', service_label: 'CL',
      products: [
        product({
          id: 12, customer_id: 1, contract_id: 7, customer_product_id: 12,
          code: 'C-1', name: 'クリーニング', label: 'C-1 ／ クリーニング',
        }),
        product({
          id: 'cl:白衣', customer_id: 1, contract_id: 7, customer_product_id: 0,
          custom_item_key: 'cl:白衣', is_custom: true, display_name: '白衣',
          name: '白衣', label: '白衣',
        }),
      ],
    }],
    can_apply: true,
    keep_old_size: '__keep_old__',
    file_hash: 'dummy-cl',
    product_map: { '1|CL|OLD-CL': '7|cl:白衣' },
  })
  $('#idcode-import-preview').click()
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  const customRow = document.querySelector('.legacy-import-map-row')
  assert.ok(customRow.textContent.includes('CL契約 ／ CL品目（在庫に紐づかない） ／ 白衣'))
  assert.ok(customRow.textContent.includes('Excelのサイズをそのまま取り込み（空欄は空のまま）'))
  assert.strictEqual(customRow.querySelector('select'), null)
  customRow.querySelector('[data-idcode-product]').click()
  assert.strictEqual($('#idcode-product-pick-contract').value, '7')
  const customButtons = () => [...$('#idcode-product-pick').querySelectorAll('[data-idcode-hid]')]
  assert.deepStrictEqual(customButtons().map((btn) => btn.getAttribute('data-idcode-hid')), ['12', 'cl:白衣'])
  assert.strictEqual(customButtons()[1].textContent, 'CL品目（在庫に紐づかない） ／ 白衣')
  const postedBeforeCustom = posted.length
  customButtons().find((btn) => btn.getAttribute('data-idcode-hid') === 'cl:白衣').click()
  await settle()
  assert.strictEqual(posted.length, postedBeforeCustom)
  assert.ok(document.querySelector('.legacy-import-map-row').textContent.includes('白衣'))
  $('#idcode-import-refresh').click()
  await settle()
  const customSent = posted[posted.length - 1]
  assert.strictEqual(customSent.product_map['1|CL|OLD-CL'], '7|cl:白衣')
  assert.strictEqual(typeof customSent.product_map['1|CL|OLD-CL'], 'string')

  $('#idcode-import-clear').click()
  assert.strictEqual($('#idcode-import-result').textContent, '')
  assert.strictEqual($('#idcode-ledger-file').value, '')
  assert.strictEqual($('#idcode-detail').open, false)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
