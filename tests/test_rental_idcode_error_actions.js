'use strict'
/**
 * 識別コード取込プレビューのエラー行から、KID除外と総丈修正を行う（jsdom・ダミーデータのみ）。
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

function errorLine(partial) {
  return {
    barcode: '',
    kid: '',
    customer_name: '',
    wearer_name: '',
    employee_code: '',
    service_label: '',
    old_product_code: '',
    old_product_name: '',
    old_size: '',
    inseam: '',
    contract_names: [],
    product_label: '',
    ...partial,
  }
}

function basePreview(errors, extra = {}) {
  return {
    counts: {
      rows: errors.length, import_new: 0, deleted: 0, skip_conflict: 0, errors: errors.length,
      unresolved_products: 0, unresolved_sizes: 0, off_master_size: 0, ignored_missing_kid: 0,
    },
    errors,
    error_summary: errors.map((item) => ({
      reason: item.reason,
      customer_name: '',
      contract_names: [],
      product_label: '',
      count: 1,
      lines: [item],
    })),
    product_groups: [],
    handles: [],
    contracts: [],
    can_apply: false,
    keep_old_size: '__keep_old__',
    file_hash: 'dummy',
    product_map: {},
    ignored_kids: [],
    inseam_overrides: {},
    ...extra,
  }
}

function missingKidPreview(ignored) {
  if (ignored) {
    return basePreview([], {
      counts: {
        rows: 2, import_new: 0, deleted: 0, skip_conflict: 0, errors: 0,
        unresolved_products: 0, unresolved_sizes: 0, off_master_size: 0, ignored_missing_kid: 2,
      },
      ignored_kids: ['NOBODY'],
    })
  }
  return basePreview([
    errorLine({
      row: 2,
      reason: 'KIDに対応する着用者がありません',
      barcode: 'MC-M001',
      kid: 'NOBODY',
      old_product_code: 'OLD-01',
      old_product_name: '冬ジャンパー',
      old_size: 'LL',
      inseam: '82',
    }),
    errorLine({
      row: 3,
      reason: 'KIDに対応する着用者がありません',
      barcode: 'MC-M002',
      kid: 'NOBODY',
      old_product_code: 'OLD-01',
      old_product_name: '冬ジャンパー',
      old_size: 'LL',
      inseam: '80',
    }),
  ])
}

function inseamPreview(fixed) {
  if (fixed) {
    return basePreview([], {
      counts: {
        rows: 1, import_new: 1, deleted: 0, skip_conflict: 0, errors: 0,
        unresolved_products: 0, unresolved_sizes: 0, off_master_size: 0, ignored_missing_kid: 0,
      },
      can_apply: true,
      inseam_overrides: { INS1: { target: 'inseam', value: '78' } },
    })
  }
  return basePreview([
    errorLine({
      row: 2,
      reason: '総丈が数値ではありません',
      barcode: 'INS1',
      kid: 'K1',
      customer_name: 'ダミー商事',
      wearer_name: '山田',
      employee_code: 'E1',
      old_product_code: 'OLD-01',
      old_product_name: '冬ジャンパー',
      old_size: 'M',
      inseam: '78cm',
    }),
  ])
}

function makeFetch(state) {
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
    if (u === '/api/rental/idcode-import/ignored-kids') {
      assert.strictEqual(opts.method, 'POST')
      const body = JSON.parse(opts.body)
      state.ignoredCalls.push(body)
      if (body.action === 'add') state.ignored = true
      if (body.action === 'remove') state.ignored = false
      return {
        ok: true,
        json: async () => ({ ok: true, ignored_kids: state.ignored ? ['NOBODY'] : [] }),
      }
    }
    if (u === '/api/rental/idcode_import_preview') {
      assert.strictEqual(opts.method, 'POST')
      const body = JSON.parse(opts.body)
      state.previewBodies.push(body)
      if (state.mode === 'kid') return { ok: true, json: async () => missingKidPreview(state.ignored) }
      const overrides = body.inseam_overrides || {}
      const fixed = !!(overrides.INS1 && overrides.INS1.target === 'inseam' && overrides.INS1.value === '78')
      return { ok: true, json: async () => inseamPreview(fixed) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(state) {
  const dom = new JSDOM(HTML, { url: 'http://local/rental', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.fetch = makeFetch(state)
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
  $('#idcode-import-preview').click()
  await settle()
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261220_idcode_error_actions'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))

  const kidState = { mode: 'kid', ignored: false, ignoredCalls: [], previewBodies: [] }
  const kidApp = await boot(kidState)
  await chooseFile(kidApp.window, kidApp.$)
  assert.strictEqual(kidApp.$('#error').textContent, '', kidApp.$('#error').textContent)
  const ignoreBtns = [...kidApp.document.querySelectorAll('[data-idcode-ignore-kid]')]
  assert.strictEqual(ignoreBtns.length, 2)
  assert.strictEqual(ignoreBtns[0].textContent, '確認済み（KID除外）')
  assert.strictEqual(ignoreBtns[0].getAttribute('data-idcode-ignore-kid'), 'NOBODY')
  ignoreBtns[0].click()
  await settle()
  assert.deepStrictEqual(kidState.ignoredCalls, [{ action: 'add', kid: 'NOBODY' }])
  assert.ok(kidState.previewBodies.length >= 2)
  assert.strictEqual(kidApp.document.querySelectorAll('[data-idcode-ignore-kid]').length, 0)
  const ignoredBtn = kidApp.document.querySelector('[data-idcode-ignored-kids]')
  assert.ok(ignoredBtn)
  assert.strictEqual(ignoredBtn.textContent, '確認済みKID（1件）')
  const details = kidApp.document.querySelector('#idcode-import-result details')
  const detailsOpen = details.open
  ignoredBtn.click()
  assert.strictEqual(details.open, detailsOpen)
  assert.strictEqual(kidApp.$('#idcode-detail').open, true)
  assert.ok(kidApp.$('#idcode-detail-target').textContent.includes('確認済みKID 1件'))
  const unignore = kidApp.document.querySelector('[data-idcode-unignore-kid="NOBODY"]')
  assert.ok(unignore)
  assert.strictEqual(unignore.textContent, '解除')
  unignore.click()
  await settle()
  assert.deepStrictEqual(kidState.ignoredCalls, [
    { action: 'add', kid: 'NOBODY' },
    { action: 'remove', kid: 'NOBODY' },
  ])
  assert.strictEqual(kidApp.document.querySelectorAll('[data-idcode-ignore-kid]').length, 2)
  assert.strictEqual(kidApp.document.querySelector('[data-idcode-ignored-kids]'), null)

  const inseamState = { mode: 'inseam', ignored: false, ignoredCalls: [], previewBodies: [] }
  const inseamApp = await boot(inseamState)
  await chooseFile(inseamApp.window, inseamApp.$)
  assert.strictEqual(inseamApp.$('#error').textContent, '', inseamApp.$('#error').textContent)
  const target = inseamApp.document.querySelector('[data-idcode-inseam-target="INS1"]')
  const value = inseamApp.document.querySelector('[data-idcode-inseam-value="INS1"]')
  const apply = inseamApp.document.querySelector('[data-idcode-inseam-apply="INS1"]')
  assert.ok(target)
  assert.ok(value)
  assert.ok(apply)
  assert.strictEqual(apply.textContent, '適用')
  assert.deepStrictEqual([...target.options].map((opt) => opt.textContent), ['総丈に登録', '備考に登録'])
  assert.strictEqual(value.value, '78cm')
  value.value = '78'
  apply.click()
  await settle()
  const lastPreview = inseamState.previewBodies[inseamState.previewBodies.length - 1]
  assert.deepStrictEqual(lastPreview.inseam_overrides, { INS1: { target: 'inseam', value: '78' } })
  assert.strictEqual(inseamApp.document.querySelector('[data-idcode-inseam-apply]'), null)
  const fixedBtn = inseamApp.document.querySelector('[data-idcode-inseam-overrides]')
  assert.ok(fixedBtn)
  assert.strictEqual(fixedBtn.textContent, '総丈修正済み（1件）')
  const inseamDetails = inseamApp.document.querySelector('#idcode-import-result details')
  const inseamOpen = inseamDetails.open
  fixedBtn.click()
  assert.strictEqual(inseamDetails.open, inseamOpen)
  assert.strictEqual(inseamApp.$('#idcode-detail').open, true)
  const modalHeads = [...inseamApp.$('#idcode-detail').querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(modalHeads, ['バーコード', '登録先', '値', '操作'])
  const modalCells = [...inseamApp.$('#idcode-detail').querySelectorAll('tbody tr td')].map((td) => td.textContent)
  assert.deepStrictEqual(modalCells, ['INS1', '総丈', '78', '取消'])
  inseamApp.document.querySelector('[data-idcode-inseam-cancel="INS1"]').click()
  await settle()
  const afterCancel = inseamState.previewBodies[inseamState.previewBodies.length - 1]
  assert.deepStrictEqual(afterCancel.inseam_overrides, {})
  assert.ok(inseamApp.document.querySelector('[data-idcode-inseam-apply="INS1"]'))
  assert.strictEqual(inseamApp.document.querySelector('[data-idcode-inseam-overrides]'), null)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
