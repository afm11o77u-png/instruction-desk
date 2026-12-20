'use strict'
/**
 * 識別コード取込のプレビュー／更新／取込ボタンが処理中表示になること（jsdom・ダミーデータのみ）。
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

async function waitFor(fn, label) {
  for (let i = 0; i < 80; i++) {
    if (fn()) return
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
  throw new Error('timeout: ' + label)
}

function previewBody(extra = {}) {
  return {
    counts: {
      rows: 1, import_new: 1, deleted: 0, skip_conflict: 0, skip_excluded: 0, errors: 0,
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
        selected_label: '年間契約 ／ 作業ジャンパー',
        contract_id: 5,
        customer_product_id: 11,
        sizes: [
          { old_size: 'LL', size: 'L', needs_pick: true, options: ['M', 'L'], rows: [2] },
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
    size_map: { '1|OLD-01|LL': 'L' },
    ...extra,
  }
}

function deferred() {
  let resolve
  const promise = new Promise((r) => { resolve = r })
  return { promise, resolve }
}

const state = {
  previewHold: null,
  applyHold: null,
  previewError: '',
  applyError: '',
  previewCalls: 0,
  applyCalls: 0,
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
      state.previewCalls += 1
      if (state.previewHold) await state.previewHold.promise
      if (state.previewError) {
        return { ok: false, json: async () => ({ error: state.previewError }) }
      }
      return { ok: true, json: async () => previewBody() }
    }
    if (u === '/api/rental/idcode_import') {
      assert.strictEqual(opts.method, 'POST')
      state.applyCalls += 1
      if (state.applyHold) await state.applyHold.promise
      if (state.applyError) {
        return { ok: false, json: async () => ({ error: state.applyError }) }
      }
      return { ok: true, json: async () => ({ saved: 1 }) }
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

async function chooseFile(window, $) {
  const file = new window.File(['dummy-idcode'], 'idcode.xlsx')
  file.arrayBuffer = async () => new TextEncoder().encode('dummy-idcode').buffer
  const input = $('#idcode-import-file')
  Object.defineProperty(input, 'files', { configurable: true, value: [file] })
  input.dispatchEvent(new window.Event('change', { bubbles: true }))
}

function assertPreviewIdle($) {
  assert.strictEqual($('#idcode-import-preview').disabled, false)
  assert.strictEqual($('#idcode-import-preview').textContent, 'プレビュー')
}

function assertRefreshIdle($) {
  const refresh = $('#idcode-import-refresh')
  assert.ok(refresh)
  assert.strictEqual(refresh.disabled, false)
  assert.strictEqual(refresh.textContent, 'プレビューを更新')
  const top = $('#idcode-import-refresh-top')
  if (top) {
    assert.strictEqual(top.disabled, false)
    assert.strictEqual(top.textContent, 'プレビューを更新')
  }
}

function assertApplyIdle($, enabled) {
  const apply = $('#idcode-import-apply')
  assert.ok(apply)
  assert.strictEqual(apply.textContent, 'この内容で取り込む')
  assert.strictEqual(apply.disabled, !enabled)
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261221_wearer_department_product_name'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(APP.includes('プレビュー作成中…'))
  assert.ok(APP.includes('更新中…'))
  assert.ok(APP.includes('取り込み中…'))

  const { window, $ } = await boot()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  await chooseFile(window, $)

  state.previewHold = deferred()
  $('#idcode-import-preview').click()
  await waitFor(() => state.previewCalls === 1, 'preview request')
  assert.strictEqual($('#idcode-import-preview').disabled, true)
  assert.strictEqual($('#idcode-import-preview').textContent, 'プレビュー作成中…')
  state.previewHold.resolve()
  state.previewHold = null
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  assertPreviewIdle($)
  assertRefreshIdle($)
  assertApplyIdle($, true)
  assert.strictEqual($('#idcode-import-clear').disabled, false)

  state.previewHold = deferred()
  $('#idcode-import-refresh').click()
  await waitFor(() => state.previewCalls === 2, 'refresh request')
  assert.strictEqual($('#idcode-import-preview').disabled, true)
  assert.strictEqual($('#idcode-import-preview').textContent, 'プレビュー作成中…')
  assert.strictEqual($('#idcode-import-refresh').disabled, true)
  assert.strictEqual($('#idcode-import-refresh').textContent, '更新中…')
  assert.strictEqual($('#idcode-import-apply').disabled, true)
  assert.strictEqual($('#idcode-import-clear').disabled, true)
  state.previewHold.resolve()
  state.previewHold = null
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  assertPreviewIdle($)
  assertRefreshIdle($)
  assertApplyIdle($, true)

  const size = window.document.querySelector('[data-idcode-size="1|OLD-01|LL"]')
  assert.ok(size)
  size.value = 'M'
  size.dispatchEvent(new window.Event('change', { bubbles: true }))
  await settle()
  assert.ok($('#idcode-import-refresh-top'))
  assert.strictEqual($('#idcode-import-apply').disabled, true)

  state.previewHold = deferred()
  $('#idcode-import-refresh-top').click()
  await waitFor(() => state.previewCalls === 3, 'refresh-top request')
  assert.strictEqual($('#idcode-import-refresh-top').disabled, true)
  assert.strictEqual($('#idcode-import-refresh-top').textContent, '更新中…')
  assert.strictEqual($('#idcode-import-refresh').disabled, true)
  assert.strictEqual($('#idcode-import-refresh').textContent, '更新中…')
  assert.strictEqual($('#idcode-import-preview').disabled, true)
  assert.strictEqual($('#idcode-import-apply').disabled, true)
  assert.strictEqual($('#idcode-import-clear').disabled, true)
  state.previewHold.resolve()
  state.previewHold = null
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  assertPreviewIdle($)
  assertRefreshIdle($)
  assert.strictEqual($('#idcode-import-refresh-top'), null)
  assertApplyIdle($, true)

  state.applyHold = deferred()
  $('#idcode-import-apply').click()
  await waitFor(() => state.applyCalls === 1, 'apply request')
  assert.strictEqual($('#idcode-import-apply').disabled, true)
  assert.strictEqual($('#idcode-import-apply').textContent, '取り込み中…')
  assert.strictEqual($('#idcode-import-preview').disabled, true)
  assert.strictEqual($('#idcode-import-refresh').disabled, true)
  assert.strictEqual($('#idcode-import-clear').disabled, true)
  state.applyHold.resolve()
  state.applyHold = null
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  assertPreviewIdle($)
  assert.strictEqual($('#idcode-import-apply'), null)
  assert.strictEqual($('#idcode-import-result').textContent, '')

  await chooseFile(window, $)
  $('#idcode-import-preview').click()
  await settle()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  assertApplyIdle($, true)

  state.previewError = 'プレビューに失敗しました。'
  state.previewHold = deferred()
  $('#idcode-import-refresh').click()
  await waitFor(() => state.previewCalls === 5, 'preview error request')
  assert.strictEqual($('#idcode-import-preview').disabled, true)
  assert.strictEqual($('#idcode-import-preview').textContent, 'プレビュー作成中…')
  assert.strictEqual($('#idcode-import-refresh').textContent, '更新中…')
  state.previewHold.resolve()
  state.previewHold = null
  await settle()
  state.previewError = ''
  assert.ok($('#error').textContent.includes('プレビューに失敗しました。'), $('#error').textContent)
  assertPreviewIdle($)
  assert.strictEqual($('#idcode-import-refresh'), null)
  assert.strictEqual($('#idcode-import-apply'), null)

  $('#idcode-import-preview').click()
  await settle()
  assert.ok($('#idcode-import-apply'))
  assertPreviewIdle($)
  assertApplyIdle($, true)

  state.applyError = '取り込みに失敗しました。'
  state.applyHold = deferred()
  $('#idcode-import-apply').click()
  await waitFor(() => state.applyCalls === 2, 'apply error request')
  assert.strictEqual($('#idcode-import-apply').disabled, true)
  assert.strictEqual($('#idcode-import-apply').textContent, '取り込み中…')
  assert.strictEqual($('#idcode-import-preview').disabled, true)
  state.applyHold.resolve()
  state.applyHold = null
  await settle()
  state.applyError = ''
  assert.ok($('#error').textContent.includes('取り込みに失敗しました。'), $('#error').textContent)
  assertPreviewIdle($)
  assertRefreshIdle($)
  assertApplyIdle($, true)
  assert.strictEqual($('#idcode-import-clear').disabled, false)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
