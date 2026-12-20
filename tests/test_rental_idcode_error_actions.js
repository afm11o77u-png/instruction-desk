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

function missingKidBulkPreview(ignored) {
  if (ignored) {
    return basePreview([], {
      counts: {
        rows: 3, import_new: 0, deleted: 0, skip_conflict: 0, errors: 0,
        unresolved_products: 0, unresolved_sizes: 0, off_master_size: 0, ignored_missing_kid: 3,
      },
      ignored_kids: ['NOBODY', 'OTHER'],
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
    errorLine({
      row: 4,
      reason: 'KIDに対応する着用者がありません',
      barcode: 'MC-M003',
      kid: 'OTHER',
      old_product_code: 'OLD-01',
      old_product_name: '冬ジャンパー',
      old_size: 'LL',
      inseam: '78',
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

function inseamBulkPreview(fixed) {
  if (fixed) {
    return basePreview([], {
      counts: {
        rows: 2, import_new: 2, deleted: 0, skip_conflict: 0, errors: 0,
        unresolved_products: 0, unresolved_sizes: 0, off_master_size: 0, ignored_missing_kid: 0,
      },
      can_apply: true,
      inseam_overrides: {
        INS1: { target: 'notes', value: '78cm-edit' },
        INS2: { target: 'inseam', value: '81' },
      },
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
    errorLine({
      row: 3,
      reason: '総丈が数値ではありません',
      barcode: 'INS2',
      kid: 'K1',
      customer_name: 'ダミー商事',
      wearer_name: '山田',
      employee_code: 'E1',
      old_product_code: 'OLD-01',
      old_product_name: '冬ジャンパー',
      old_size: 'M',
      inseam: '81cm',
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
      const ignoredKids = state.mode === 'kid-bulk' ? ['NOBODY', 'OTHER'] : ['NOBODY']
      return {
        ok: true,
        json: async () => ({ ok: true, ignored_kids: state.ignored ? ignoredKids : [] }),
      }
    }
    if (u === '/api/rental/idcode_import_preview') {
      assert.strictEqual(opts.method, 'POST')
      const body = JSON.parse(opts.body)
      state.previewBodies.push(body)
      if (state.mode === 'kid') return { ok: true, json: async () => missingKidPreview(state.ignored) }
      if (state.mode === 'kid-bulk') return { ok: true, json: async () => missingKidBulkPreview(state.ignored) }
      const overrides = body.inseam_overrides || {}
      if (state.mode === 'inseam-bulk') {
        const first = overrides.INS1 || {}
        const second = overrides.INS2 || {}
        const fixed = first.target === 'notes' && first.value === '78cm-edit'
          && second.target === 'inseam' && second.value === '81'
        return { ok: true, json: async () => inseamBulkPreview(fixed) }
      }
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
  window.confirm = () => true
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261220_idcode_inseam_text_and_return_flag'))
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
  assert.strictEqual(target.value, 'notes')
  assert.strictEqual(value.value, '78cm')
  target.value = 'inseam'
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
  assert.strictEqual(inseamApp.document.querySelector('[data-idcode-inseam-target="INS1"]').value, 'notes')
  assert.strictEqual(inseamApp.document.querySelector('[data-idcode-inseam-overrides]'), null)

  const bulkInseamState = { mode: 'inseam-bulk', ignored: false, ignoredCalls: [], previewBodies: [] }
  const bulkInseamApp = await boot(bulkInseamState)
  await chooseFile(bulkInseamApp.window, bulkInseamApp.$)
  assert.strictEqual(bulkInseamApp.$('#error').textContent, '', bulkInseamApp.$('#error').textContent)
  const bulkTarget = bulkInseamApp.document.querySelector('[data-idcode-inseam-bulk-target]')
  const applyAll = bulkInseamApp.document.querySelector('[data-idcode-inseam-apply-all]')
  const rowTargets = [...bulkInseamApp.document.querySelectorAll('[data-idcode-inseam-target]')]
  const rowValues = [...bulkInseamApp.document.querySelectorAll('[data-idcode-inseam-value]')]
  assert.ok(bulkTarget)
  assert.ok(applyAll)
  assert.strictEqual(bulkTarget.value, 'notes')
  assert.deepStrictEqual([...bulkTarget.options].map((opt) => opt.textContent), ['備考に登録', '総丈に登録'])
  assert.strictEqual(applyAll.textContent, '総丈エラーを一括適用（2件）')
  assert.strictEqual(rowTargets.length, 2)
  assert.deepStrictEqual(rowTargets.map((sel) => sel.value), ['notes', 'notes'])
  assert.deepStrictEqual(rowValues.map((input) => input.value), ['78cm', '81cm'])
  rowValues[0].value = '78cm-edit'
  rowValues[1].value = '81'
  bulkTarget.value = 'inseam'
  bulkTarget.dispatchEvent(new bulkInseamApp.window.Event('change', { bubbles: true }))
  assert.deepStrictEqual(
    [...bulkInseamApp.document.querySelectorAll('[data-idcode-inseam-target]')].map((sel) => sel.value),
    ['inseam', 'inseam'],
  )
  assert.deepStrictEqual(
    [...bulkInseamApp.document.querySelectorAll('[data-idcode-inseam-value]')].map((input) => input.value),
    ['78cm-edit', '81'],
  )
  bulkInseamApp.document.querySelector('[data-idcode-inseam-target="INS1"]').value = 'notes'
  const previewCountBeforeApply = bulkInseamState.previewBodies.length
  applyAll.click()
  await settle()
  assert.strictEqual(bulkInseamState.previewBodies.length, previewCountBeforeApply + 1)
  const bulkPreview = bulkInseamState.previewBodies[bulkInseamState.previewBodies.length - 1]
  assert.deepStrictEqual(bulkPreview.inseam_overrides, {
    INS1: { target: 'notes', value: '78cm-edit' },
    INS2: { target: 'inseam', value: '81' },
  })
  assert.strictEqual(bulkInseamApp.document.querySelector('[data-idcode-inseam-apply-all]'), null)
  assert.strictEqual(bulkInseamApp.document.querySelector('[data-idcode-inseam-overrides]').textContent, '総丈修正済み（2件）')

  const bulkKidState = { mode: 'kid-bulk', ignored: false, ignoredCalls: [], previewBodies: [] }
  const bulkKidApp = await boot(bulkKidState)
  await chooseFile(bulkKidApp.window, bulkKidApp.$)
  assert.strictEqual(bulkKidApp.$('#error').textContent, '', bulkKidApp.$('#error').textContent)
  const ignoreAll = bulkKidApp.document.querySelector('[data-idcode-ignore-kid-all]')
  assert.ok(ignoreAll)
  assert.strictEqual(ignoreAll.textContent, '表示中の未登録KIDを一括除外（2件）')
  assert.strictEqual(bulkKidApp.document.querySelectorAll('[data-idcode-ignore-kid]').length, 3)
  const previewCountBeforeIgnore = bulkKidState.previewBodies.length
  ignoreAll.click()
  await settle()
  assert.deepStrictEqual(bulkKidState.ignoredCalls, [{ action: 'add', kids: ['NOBODY', 'OTHER'] }])
  assert.strictEqual(bulkKidState.previewBodies.length, previewCountBeforeIgnore + 1)
  assert.strictEqual(bulkKidApp.document.querySelectorAll('[data-idcode-ignore-kid]').length, 0)
  assert.strictEqual(bulkKidApp.document.querySelector('[data-idcode-ignore-kid-all]'), null)
  assert.strictEqual(bulkKidApp.document.querySelector('[data-idcode-ignored-kids]').textContent, '確認済みKID（2件）')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
