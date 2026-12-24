'use strict'
/**
 * 識別コード取込プレビューで未対応の商品・サイズを強調し、取込できない理由を出す（jsdom・ダミーデータのみ）。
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

function catalogFetch() {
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

function recordsFetch(url) {
  const entity = new URL(url, 'http://local').searchParams.get('entity')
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

function handle() {
  return {
    id: 11, customer_id: 1, customer_product_id: 11,
    service_types: ['レンタル'],
    label: 'J-1 ／ 作業ジャンパー',
    code: 'J-1', name: '作業ジャンパー',
    color: '', embroidery: '', search: 'J-1 作業ジャンパー',
  }
}

function contract() {
  return {
    contract_id: 5, customer_id: 1, name: '年間契約', kind: '個人レンタル',
    service_type: 'レンタル', service_label: 'レンタル',
    products: [{
      id: 11, customer_id: 1, contract_id: 5, customer_product_id: 11,
      code: 'J-1', name: '作業ジャンパー', label: 'J-1 ／ 作業ジャンパー',
      color: '', embroidery: '', sizes: ['M', 'L'], is_custom: false, custom_item_key: '', display_name: '',
    }],
  }
}

function mixedPreview() {
  return {
    counts: {
      rows: 8, import_new: 3, deleted: 0, skip_conflict: 0, skip_excluded: 1, errors: 0,
      unresolved_products: 1, unresolved_sizes: 1, off_master_size: 0,
    },
    errors: [],
    error_summary: [],
    product_groups: [
      {
        customer_id: 1,
        customer_name: 'ダミー商事',
        old_product_code: 'OLD-UNMAPPED',
        old_product_name: '未対応ジャンパー',
        count: 2,
        service_label: 'レンタル',
        selected_label: '',
        customer_product_id: null,
        sizes: [
          { old_size: 'M', size: '', needs_pick: false, options: [], rows: [2] },
        ],
      },
      {
        customer_id: 1,
        customer_name: 'ダミー商事',
        old_product_code: 'OLD-SIZE',
        old_product_name: 'サイズ未選択',
        count: 2,
        service_label: 'レンタル',
        selected_label: '年間契約 ／ 作業ジャンパー',
        contract_id: 5,
        customer_product_id: 11,
        sizes: [
          { old_size: 'M', size: 'M', needs_pick: false, options: ['M', 'L', '__keep_old__'], rows: [3] },
          {
            old_size: 'LL',
            size: '',
            needs_pick: true,
            options: ['M', 'L', '__keep_old__'],
            rows: [4],
            count: 1,
          },
        ],
      },
      {
        customer_id: 1,
        customer_name: 'ダミー商事',
        old_product_code: 'OLD-OK',
        old_product_name: '対応済み',
        count: 1,
        service_label: 'レンタル',
        selected_label: '年間契約 ／ 作業ジャンパー',
        contract_id: 5,
        customer_product_id: 11,
        sizes: [
          { old_size: 'M', size: 'M', needs_pick: false, options: ['M', 'L'], rows: [5] },
          {
            old_size: 'LL',
            size: 'L',
            needs_pick: true,
            options: ['M', 'L', '__keep_old__'],
            rows: [6],
            count: 1,
          },
        ],
      },
      {
        customer_id: 1,
        customer_name: 'ダミー商事',
        old_product_code: 'OLD-SKIP',
        old_product_name: '取り込まない商品',
        count: 1,
        service_label: 'レンタル',
        selected_label: '取り込まない',
        excluded: true,
        customer_product_id: null,
        sizes: [],
      },
      {
        customer_id: 1,
        customer_name: 'ダミー商事',
        old_product_code: 'OLD-CUSTOM',
        old_product_name: 'カスタム品',
        count: 2,
        service_label: 'CL',
        selected_label: '特注ベスト',
        is_custom: true,
        custom_item_key: 'cl:vest',
        customer_product_id: 0,
        sizes: [
          { old_size: 'LL', size: 'LL', needs_pick: false, options: [], rows: [7] },
        ],
      },
    ],
    handles: [handle()],
    contracts: [contract()],
    can_apply: false,
    keep_old_size: '__keep_old__',
    file_hash: 'dummy',
    product_map: { '1|レンタル|OLD-SIZE': '5|11', '1|レンタル|OLD-OK': '5|11' },
    size_map: { '1|OLD-SIZE|M': 'M', '1|OLD-OK|M': 'M', '1|OLD-OK|LL': 'L' },
  }
}

function readyPreview() {
  const body = mixedPreview()
  body.counts = {
    ...body.counts,
    import_new: 5,
    skip_excluded: 1,
    unresolved_products: 0,
    unresolved_sizes: 0,
  }
  body.product_groups = body.product_groups.filter((g) => g.old_product_code !== 'OLD-UNMAPPED' && g.old_product_code !== 'OLD-SIZE')
  body.can_apply = true
  return body
}

function unresolvedProductPreview() {
  return {
    counts: {
      rows: 2, import_new: 0, deleted: 0, skip_conflict: 0, errors: 0,
      unresolved_products: 2, unresolved_sizes: 0, off_master_size: 0,
    },
    errors: [],
    product_groups: [{
      customer_id: 1,
      customer_name: 'ダミー商事',
      old_product_code: 'OLD-UNMAPPED',
      old_product_name: '未対応ジャンパー',
      count: 2,
      service_label: 'レンタル',
      selected_label: '',
      customer_product_id: null,
      sizes: [],
    }],
    handles: [handle()],
    contracts: [contract()],
    can_apply: false,
    keep_old_size: '__keep_old__',
    file_hash: 'dummy',
    product_map: {},
    size_map: {},
  }
}

function unresolvedSizePreview() {
  return {
    counts: {
      rows: 2, import_new: 2, deleted: 0, skip_conflict: 0, errors: 0,
      unresolved_products: 0, unresolved_sizes: 3, off_master_size: 0,
    },
    errors: [],
    product_groups: [{
      customer_id: 1,
      customer_name: 'ダミー商事',
      old_product_code: 'OLD-SIZE',
      old_product_name: 'サイズ未選択',
      count: 2,
      service_label: 'レンタル',
      selected_label: '年間契約 ／ 作業ジャンパー',
      contract_id: 5,
      customer_product_id: 11,
      sizes: [{
        old_size: 'LL',
        size: '',
        needs_pick: true,
        options: ['M', 'L', '__keep_old__'],
        rows: [2, 3],
        count: 2,
      }],
    }],
    handles: [handle()],
    contracts: [contract()],
    can_apply: false,
    keep_old_size: '__keep_old__',
    file_hash: 'dummy',
    product_map: { '1|レンタル|OLD-SIZE': '5|11' },
    size_map: {},
  }
}

function emptyTargetPreview() {
  return {
    counts: {
      rows: 2, import_new: 0, deleted: 0, skip_conflict: 0, skip_excluded: 0, errors: 2,
      unresolved_products: 0, unresolved_sizes: 0, off_master_size: 0,
    },
    errors: [],
    product_groups: [],
    handles: [],
    contracts: [],
    can_apply: false,
    keep_old_size: '__keep_old__',
    file_hash: 'dummy',
    product_map: {},
    size_map: {},
  }
}

let previewSource = mixedPreview

function makeFetch() {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    if (u.startsWith('/api/rental/catalog')) return catalogFetch()
    if (u.includes('/api/rental/records?')) return recordsFetch(u)
    if (u === '/api/rental/idcode_import_preview') {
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

async function loadPreview(window, $) {
  const file = new window.File(['dummy-idcode'], 'idcode.xlsx')
  file.arrayBuffer = async () => new TextEncoder().encode('dummy-idcode').buffer
  const input = $('#idcode-import-file')
  Object.defineProperty(input, 'files', { configurable: true, value: [file] })
  input.dispatchEvent(new window.Event('change', { bubbles: true }))
  $('#idcode-import-preview').click()
  await settle()
}

function rowByCode(document, code) {
  return [...document.querySelectorAll('.legacy-import-map-row')].find((row) => row.textContent.includes(code))
}

function applyReason(document) {
  return document.querySelector('#idcode-import-result .idcode-apply-block-reason')
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(CSS.includes('.legacy-import-map-row.idcode-map-row-unresolved'))
  assert.ok(CSS.includes('.idcode-map-label-unresolved'))
  assert.ok(CSS.includes('.legacy-import-size-pick.idcode-size-pick-unresolved'))
  assert.ok(CSS.includes('.legacy-import-size-pick select.idcode-size-pick-unresolved'))
  assert.ok(CSS.includes('.idcode-apply-block-reason'))
  assert.ok(CSS.includes('padding:12px 14px;border:1px solid #c9dad0;border-radius:10px;background:#fbfdfb'))

  previewSource = mixedPreview
  {
    const { window, $, document } = await boot()
    assert.strictEqual($('#error').textContent, '', $('#error').textContent)
    await loadPreview(window, $)
    assert.strictEqual($('#error').textContent, '', $('#error').textContent)

    const unmapped = rowByCode(document, 'OLD-UNMAPPED')
    assert.ok(unmapped)
    assert.ok(unmapped.classList.contains('idcode-map-row-unresolved'))
    assert.ok(unmapped.children[1].classList.contains('idcode-map-label-unresolved'))
    assert.strictEqual(unmapped.children[1].textContent, '未選択')

    const sizeRow = rowByCode(document, 'OLD-SIZE')
    assert.ok(sizeRow)
    assert.ok(sizeRow.classList.contains('idcode-map-row-unresolved'))
    assert.ok(!sizeRow.children[1].classList.contains('idcode-map-label-unresolved'))
    const emptySelect = sizeRow.querySelector('[data-idcode-size="1|OLD-SIZE|LL"]')
    assert.ok(emptySelect)
    assert.strictEqual(emptySelect.value, '')
    assert.ok(emptySelect.classList.contains('idcode-size-pick-unresolved'))
    const emptyPick = emptySelect.closest('.legacy-import-size-pick')
    assert.ok(emptyPick.classList.contains('idcode-size-pick-unresolved'))

    const okRow = rowByCode(document, 'OLD-OK')
    assert.ok(okRow)
    assert.ok(!okRow.classList.contains('idcode-map-row-unresolved'))
    assert.ok(!okRow.children[1].classList.contains('idcode-map-label-unresolved'))
    const pickedSelect = okRow.querySelector('[data-idcode-size="1|OLD-OK|LL"]')
    assert.ok(pickedSelect)
    assert.strictEqual(pickedSelect.value, 'L')
    assert.ok(!pickedSelect.classList.contains('idcode-size-pick-unresolved'))
    assert.ok(!pickedSelect.closest('.legacy-import-size-pick').classList.contains('idcode-size-pick-unresolved'))

    const skipRow = rowByCode(document, 'OLD-SKIP')
    assert.ok(skipRow)
    assert.ok(!skipRow.classList.contains('idcode-map-row-unresolved'))
    assert.ok(!skipRow.children[1].classList.contains('idcode-map-label-unresolved'))
    assert.strictEqual(skipRow.children[1].textContent, '取り込まない')

    const customRow = rowByCode(document, 'OLD-CUSTOM')
    assert.ok(customRow)
    assert.ok(!customRow.classList.contains('idcode-map-row-unresolved'))
    assert.ok(!customRow.children[1].classList.contains('idcode-map-label-unresolved'))

    assert.strictEqual($('#idcode-import-apply').disabled, true)
    const mixedReason = applyReason(document)
    assert.ok(mixedReason)
    assert.strictEqual(mixedReason.textContent, '未対応の商品が1件・サイズが1件残っているため取り込めません。')
    const actions = document.querySelector('#idcode-import-result .legacy-import-actions')
    assert.ok(actions)
    assert.strictEqual(actions.nextElementSibling, mixedReason)

    emptySelect.value = 'L'
    emptySelect.dispatchEvent(new window.Event('change', { bubbles: true }))
    await settle()
    const sizeRowAfter = rowByCode(document, 'OLD-SIZE')
    assert.ok(!sizeRowAfter.classList.contains('idcode-map-row-unresolved'))
    const selectAfter = sizeRowAfter.querySelector('[data-idcode-size="1|OLD-SIZE|LL"]')
    assert.strictEqual(selectAfter.value, 'L')
    assert.ok(!selectAfter.classList.contains('idcode-size-pick-unresolved'))
    assert.ok(!selectAfter.closest('.legacy-import-size-pick').classList.contains('idcode-size-pick-unresolved'))
    assert.ok(rowByCode(document, 'OLD-UNMAPPED').classList.contains('idcode-map-row-unresolved'))
    assert.strictEqual(
      applyReason(document).textContent,
      '未反映の変更があるため、先に「プレビューを更新」を押してください。',
    )
  }

  previewSource = unresolvedProductPreview
  {
    const { window, $, document } = await boot()
    await loadPreview(window, $)
    assert.strictEqual($('#idcode-import-apply').disabled, true)
    assert.strictEqual(
      applyReason(document).textContent,
      '未対応の商品が2件残っているため取り込めません。',
    )
    const row = rowByCode(document, 'OLD-UNMAPPED')
    assert.ok(row.classList.contains('idcode-map-row-unresolved'))
    row.querySelector('[data-idcode-product]').click()
    const pick = [...document.querySelectorAll('#idcode-product-pick [data-idcode-hid]')]
      .find((btn) => btn.getAttribute('data-idcode-hid') === '11')
    assert.ok(pick)
    pick.click()
    await settle()
    const mapped = rowByCode(document, 'OLD-UNMAPPED')
    assert.ok(!mapped.classList.contains('idcode-map-row-unresolved'))
    assert.ok(!mapped.children[1].classList.contains('idcode-map-label-unresolved'))
    assert.ok(mapped.children[1].textContent.includes('作業ジャンパー'))
  }

  previewSource = unresolvedSizePreview
  {
    const { window, $, document } = await boot()
    await loadPreview(window, $)
    assert.strictEqual($('#idcode-import-apply').disabled, true)
    assert.strictEqual(
      applyReason(document).textContent,
      '未対応のサイズが3件残っているため取り込めません。',
    )
  }

  previewSource = emptyTargetPreview
  {
    const { window, $, document } = await boot()
    await loadPreview(window, $)
    assert.strictEqual($('#idcode-import-apply').disabled, true)
    assert.strictEqual(
      applyReason(document).textContent,
      '取り込み対象が0件のため取り込めません。',
    )
  }

  previewSource = readyPreview
  {
    const { window, $, document } = await boot()
    await loadPreview(window, $)
    assert.strictEqual($('#idcode-import-apply').disabled, false)
    assert.strictEqual(applyReason(document), null)
    const okRow = rowByCode(document, 'OLD-OK')
    const pickedSelect = okRow.querySelector('[data-idcode-size="1|OLD-OK|LL"]')
    pickedSelect.value = 'M'
    pickedSelect.dispatchEvent(new window.Event('change', { bubbles: true }))
    await settle()
    assert.strictEqual($('#idcode-import-apply').disabled, true)
    assert.strictEqual(
      applyReason(document).textContent,
      '未反映の変更があるため、先に「プレビューを更新」を押してください。',
    )
    assert.ok(!rowByCode(document, 'OLD-OK').classList.contains('idcode-map-row-unresolved'))
  }

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
