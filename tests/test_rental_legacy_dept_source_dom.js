'use strict'
/**
 * 旧データ取り込みの部署表示（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
  .replace(/<script[\s\S]*?<\/script>/g, '')

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function settle() {
  for (let i = 0; i < 30; i++) {
    await sleep(10)
    await new Promise((resolve) => setImmediate(resolve))
  }
}

function planFor(body) {
  const renamed = (body.department_names || []).find((row) => row && row.original === '営業部')
  const department = renamed ? renamed.name : '営業部'
  return {
    counts: {
      rows: 2, import_new: 2, import_update: 0, deleted: 0, errors: 0,
      skip_existing_kid: 0, skip_unmapped_customer: 0, employee_code_empty: 0,
    },
    old_customers: [{
      old_code: 'OLD1',
      count: 1,
      master_name: '札幌店 営業部',
      customer_id: 1,
      site_id: 'site-sap',
      source: 'auto_name',
      similar: [],
      resolved_department: '営業部',
      department_origin: '顧客名',
      departments: [{ name: department, source: '顧客名', original: '営業部' }],
    }, {
      old_code: 'NONE',
      count: 1,
      master_name: '函館店',
      customer_id: 1,
      site_id: 'site-hak',
      source: 'auto_name',
      similar: [],
      resolved_department: '',
      department_origin: '',
      departments: [],
    }, {
      old_code: 'FZC',
      count: 1,
      master_name: '1234店',
      customer_id: 1,
      site_id: 'site-sap',
      source: 'auto_code_fuzzy',
      similar: [],
      resolved_department: '',
      department_origin: '部署名列',
      departments: [
        { name: '製造', source: '部署名列', original: '製造' },
        { name: '営業', source: '部署名列', original: '営業' },
      ],
    }, {
      old_code: 'FZN',
      count: 1,
      master_name: 'テスト札幌',
      customer_id: 1,
      site_id: 'site-sap',
      source: 'auto_name_fuzzy',
      similar: [],
      resolved_department: '',
      department_origin: '',
      departments: [],
    }],
    site_map: {
      OLD1: { customer_id: 1, site_id: 'site-sap' },
      NONE: { customer_id: 1, site_id: 'site-hak' },
      FZC: { customer_id: 1, site_id: 'site-sap' },
      FZN: { customer_id: 1, site_id: 'site-sap' },
    },
    customers: [{ id: 1, name: '会社A', customerCode: 'COMP-A' }],
    sites: [
      { id: 'site-sap', name: '札幌店', customer_id: 1, office_code: 'S001' },
      { id: 'site-hak', name: '函館店', customer_id: 1, office_code: '' },
    ],
    department_groups: [{
      customer_id: 1,
      customer_name: '会社A',
      site_id: 'site-sap',
      site_name: '札幌店',
      rows: [{
        original: '営業部',
        name: department,
        old_code: '',
        source: '顧客名',
        status: '新規部署',
        editable: true,
      }],
    }],
    versions: { 1: { version: 0, organization_version: 1, target_versions: {} } },
    existing_kid_policy: body.existing_kid_policy || 'skip',
    employee_code_mode: body.employee_code_mode === 'none' ? 'none' : 'auto',
    file_hash: 'hash-contract',
    customer_file_hash: 'hash-customer',
    errors: [],
    employee_codes: [],
    unknown_service_types: [],
    notes_split: {},
  }
}

function makeFetch(state) {
  return async (url, opts = {}) => {
    const u = typeof url === 'string' ? url : String(url)
    const body = opts.body ? JSON.parse(opts.body) : null
    state.calls.push({ url: u, body })
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers: [{ id: 1, name: '会社A', kana: 'カイシャエー' }],
          products: [], handles: [], sites: [], presets: [],
          canWrite: false, canImport: true, user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/legacy_import_preview')) {
      const plan = planFor(body)
      const extra = state.errorPlan
      if (extra) {
        plan.errors = extra.errors
        plan.error_summary = extra.error_summary
        plan.error_overflow = extra.error_overflow || 0
        plan.counts.errors = extra.total
      }
      if (state.kidPlan) {
        const requested = body.existing_kid_actions && typeof body.existing_kid_actions === 'object'
          ? body.existing_kid_actions
          : {}
        const rows = state.kidPlan.rows.map((row) => {
          const action = row.changed && requested[row.kid] === 'update' ? 'update' : 'skip'
          return Object.assign({}, row, { action })
        })
        const updates = rows.filter((row) => row.action === 'update').length
        plan.existing_kid_rows = rows
        plan.existing_kid_overflow = state.kidPlan.overflow
        plan.existing_kid_summary = state.kidPlan.summary
        plan.counts.import_new = 0
        plan.counts.import_update = updates
        plan.counts.skip_existing_kid = (state.kidPlan.summary.total || 0) - updates
      }
      return { ok: true, json: async () => plan }
    }
    if (u.includes('/api/rental/legacy_import')) {
      return { ok: true, json: async () => ({ ok: true, saved: 1 }) }
    }
    if (u.includes('/api/rental/records?')) {
      return { ok: true, json: async () => ({ rows: [], total: 0 }) }
    }
    if (u.includes('/api/rental/organization')) {
      return { ok: true, json: async () => ({ customer_id: 1, nodes: [] }) }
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
  window.HTMLElement.prototype.scrollIntoView = function scrollIntoView() {}
  const file = new window.File(['dummy'], 'contract.xlsx')
  window.FileReader = class {
    readAsDataURL() {
      this.result = 'data:application/octet-stream;base64,QQ=='
      queueMicrotask(() => this.onload && this.onload())
    }
  }
  new window.Function(APP).call(window)
  await settle()
  const document = window.document
  const $ = (sel) => document.querySelector(sel)
  for (const id of ['legacy-import-file', 'legacy-customer-file']) {
    const input = $(`#${id}`)
    Object.defineProperty(input, 'files', { configurable: true, value: [file] })
    input.dispatchEvent(new window.Event('change'))
  }
  return { window, document, $ }
}

;(async () => {
  const state = { calls: [] }
  const { document, $ } = await boot(state)
  assert.strictEqual(document.querySelector('input[name="legacy-department-source"]'), null)
  assert.strictEqual(document.querySelector('.legacy-dept-source'), null)

  $('#legacy-import-preview').click()
  await settle()
  const previews = state.calls.filter((call) => call.url.includes('/api/rental/legacy_import_preview'))
  assert.strictEqual(previews.length, 1)
  assert.strictEqual(previews[0].body.employee_code_mode, 'auto')
  assert.strictEqual(Object.prototype.hasOwnProperty.call(previews[0].body, 'department_source'), false)
  const mode = document.querySelector('#legacy-employee-code-mode')
  assert.ok(mode)
  assert.strictEqual(mode.value, 'auto')
  assert.deepStrictEqual(
    [...mode.options].map((option) => option.value + ':' + option.textContent),
    ['auto:個人コードから取り出す', 'none:取り込まない（空欄にする）'],
  )
  assert.ok(mode.closest('label').textContent.includes('管理番号'))
  const pageHtml = document.documentElement.innerHTML
  const previewAt = pageHtml.indexOf('id="legacy-import-preview"')
  const modeAt = pageHtml.indexOf('id="legacy-employee-code-mode"')
  const resultAt = pageHtml.indexOf('id="legacy-import-result"')
  assert.strictEqual(document.querySelector('#legacy-kid-policy'), null)
  assert.strictEqual(pageHtml.includes('同じKIDが既にあるとき'), false)
  assert.ok(previewAt >= 0 && previewAt < modeAt && modeAt < resultAt)
  const resultHtml = $('#legacy-import-result').innerHTML
  assert.strictEqual(resultHtml.includes('id="legacy-kid-policy"'), false)
  assert.strictEqual(resultHtml.includes('id="legacy-employee-code-mode"'), false)
  assert.ok(resultHtml.includes('旧顧客コードの行き先'))
  const wearer = $('#legacy-import-result').textContent
  assert.ok(wearer.includes('部署：営業部（顧客名）'))
  assert.ok(wearer.includes('部署：製造、営業（部署名列）'))
  assert.ok(wearer.includes('部署なし'))
  assert.strictEqual(wearer.includes('自動（営業所コード）'), false)
  assert.ok(wearer.includes('自動（コードほぼ一致）'))
  assert.ok(wearer.includes('自動（名前ほぼ一致）'))
  assert.ok(wearer.includes('自動（店名）'))
  const closedKid = [...document.querySelectorAll('#legacy-import-result details')].find((el) =>
    el.querySelector('summary').textContent.includes('既存のKID'))
  assert.ok(closedKid)
  assert.strictEqual(closedKid.hasAttribute('open'), false)
  assert.strictEqual(closedKid.classList.contains('legacy-kid-changed'), false)
  assert.ok(closedKid.querySelector('summary').textContent.includes('既存のKIDと一致した行（0件：変更あり 0件・変更なし 0件）'))
  assert.strictEqual(document.querySelector('#legacy-kid-update-all'), null)
  assert.strictEqual(document.querySelector('#legacy-kid-skip-all'), null)
  const headings = [...document.querySelectorAll('#legacy-import-result h3')].map((el) => el.textContent)
  assert.ok(headings.indexOf('旧顧客コードの行き先') < headings.indexOf('部署'))
  const input = document.querySelector('#legacy-import-result input[data-dept-name]')
  assert.ok(input)
  assert.strictEqual(input.value, '営業部')
  input.value = '営業一課'

  $('#legacy-import-refresh').click()
  await settle()
  const again = state.calls.filter((call) => call.url.includes('/api/rental/legacy_import_preview'))
  assert.strictEqual(again.length, 2)
  assert.strictEqual(Object.prototype.hasOwnProperty.call(again[1].body, 'department_source'), false)
  assert.ok(again[1].body.site_map)
  assert.deepStrictEqual(again[1].body.department_names, [{
    site_id: 'site-sap', old_code: '', original: '営業部', name: '営業一課',
  }])
  assert.strictEqual(again[1].body.employee_code_mode, 'auto')
  const switched = document.querySelector('#legacy-employee-code-mode')
  switched.value = 'none'
  switched.dispatchEvent(new document.defaultView.Event('change'))
  await settle()
  const afterMode = state.calls.filter((call) => call.url.includes('/api/rental/legacy_import_preview'))
  assert.strictEqual(afterMode.length, 3)
  assert.strictEqual(afterMode[2].body.employee_code_mode, 'none')
  assert.deepStrictEqual(afterMode[2].body.department_names, [{
    site_id: 'site-sap', old_code: '', original: '営業部', name: '営業一課',
  }])
  assert.strictEqual(document.querySelector('#legacy-employee-code-mode').value, 'none')

  $('#legacy-import-apply').click()
  await settle()
  const applied = state.calls.filter((call) => call.url === '/api/rental/legacy_import')
  assert.strictEqual(applied.length, 1)
  assert.strictEqual(Object.prototype.hasOwnProperty.call(applied[0].body, 'department_source'), false)
  assert.strictEqual(applied[0].body.confirm, true)
  assert.strictEqual(applied[0].body.employee_code_mode, 'none')
  assert.strictEqual(applied[0].body.department_names[0].name, '営業一課')

  const errState = {
    calls: [],
    errorPlan: {
      total: 3,
      error_overflow: 1,
      error_summary: [
        { reason: 'KIDが空です', count: 1 },
        { reason: '退社フラグの値が解釈できません', count: 2 },
      ],
      errors: [{
        row: 4,
        reason: '退社フラグの値が解釈できません',
        old_customer_code: 'A&B',
        customer_name: '店<名>',
        kid: "K'1",
        name: '山"田',
        personal_code: '1',
        employee_code: '1',
        detail: '退社フラグ: <img src=x>',
      }],
    },
  }
  const err = await boot(errState)
  err.$('#legacy-import-preview').click()
  await settle()
  const block = err.document.querySelector('#legacy-import-result details[open]')
  assert.ok(block)
  assert.ok(block.querySelector('summary').textContent.includes('エラー行（3）'))
  const tables = [...block.querySelectorAll('table')]
  assert.strictEqual(tables.length, 2)
  const head = (table) => [...table.querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(head(tables[0]), ['理由', '件数'])
  assert.deepStrictEqual(head(tables[1]), ['行', '顧客（旧顧客コード・顧客名）', '個人名', 'KID', '理由', '原因の値'])
  assert.ok(block.innerHTML.indexOf('理由ごとの内訳') < block.innerHTML.indexOf('原因の値'))
  assert.deepStrictEqual(
    [...tables[0].querySelectorAll('tbody td')].map((td) => td.textContent),
    ['退社フラグの値が解釈できません', '2', 'KIDが空です', '1'],
  )
  const cells = [...tables[1].querySelectorAll('tbody td')].map((td) => td.textContent)
  assert.deepStrictEqual(cells, [
    '4行目', 'A&B・店<名>', '山"田', "K'1", '退社フラグの値が解釈できません', '退社フラグ: <img src=x>',
  ])
  assert.strictEqual(block.querySelector('img, script'), null)
  assert.ok(tables[1].innerHTML.includes('&amp;'))
  assert.ok(tables[1].innerHTML.includes('&lt;img'))
  assert.ok(!tables[1].innerHTML.includes('<img'))
  assert.ok(block.textContent.includes('ほかに1件（総数 3）'))

  const kidState = {
    calls: [],
    kidPlan: {
      overflow: 1,
      summary: { total: 3, changed: 1, same: 2 },
      rows: [
        {
          row: 4,
          kid: 'K&1',
          customer_name: '会社<A>',
          site_name: '札幌店',
          existing_name: '山"田',
          new_name: '山田',
          changed: true,
          changes: [
            { field: '部署', before: '営業&部', after: '<img src=x>' },
            { field: '個人名', before: '山"田', after: '山田' },
          ],
        },
        {
          row: 5,
          kid: 'K2',
          customer_name: '会社A',
          site_name: '函館店',
          existing_name: '佐藤',
          new_name: '佐藤',
          changed: false,
          changes: [],
        },
      ],
    },
  }
  const kid = await boot(kidState)
  kid.$('#legacy-import-preview').click()
  await settle()
  const kidBlock = [...kid.document.querySelectorAll('#legacy-import-result details')].find((el) =>
    el.querySelector('summary').textContent.includes('既存のKID'))
  assert.ok(kidBlock.hasAttribute('open'))
  assert.ok(kidBlock.classList.contains('legacy-kid-changed'))
  assert.strictEqual(
    kidBlock.querySelector('summary').textContent,
    '既存のKIDと一致した行（3件：変更あり 1件・変更なし 2件）',
  )
  const kidHeads = [...kidBlock.querySelectorAll('th')].map((th) => th.textContent)
  assert.deepStrictEqual(kidHeads, ['行', 'KID', '会社／拠点', '個人名', '差分', '変更内容', '対応'])
  const kidRows = [...kidBlock.querySelectorAll('tbody tr')]
  const kidText = (tr) => [...tr.querySelectorAll('td')].slice(0, 6).map((td) => td.textContent)
  assert.deepStrictEqual(kidText(kidRows[0]), [
    '4行目', 'K&1', '会社<A> / 札幌店', '山"田 → 山田', '変更あり',
    '部署: 営業&部 → <img src=x>、個人名: 山"田 → 山田',
  ])
  assert.deepStrictEqual(kidText(kidRows[1]), ['5行目', 'K2', '会社A / 函館店', '佐藤', '変更なし', '変更なし'])
  const changedSelect = kidRows[0].querySelector('select[data-legacy-kid-action]')
  assert.ok(changedSelect)
  assert.strictEqual(changedSelect.value, 'skip')
  assert.strictEqual(changedSelect.getAttribute('data-kid'), 'K&1')
  assert.deepStrictEqual(
    [...changedSelect.options].map((option) => option.value + ':' + option.textContent),
    ['skip:飛ばす', 'update:更新する'],
  )
  assert.strictEqual(kidRows[1].querySelector('select'), null)
  assert.strictEqual(kidRows[1].querySelector('td:last-child').textContent, '変更なし（飛ばす）')
  const updateAll = kid.$('#legacy-kid-update-all')
  const skipAll = kid.$('#legacy-kid-skip-all')
  assert.strictEqual(updateAll.textContent, '変更ありをすべて更新')
  assert.strictEqual(skipAll.textContent, 'すべて飛ばす')
  assert.ok(kidBlock.innerHTML.indexOf('id="legacy-kid-update-all"') < kidBlock.innerHTML.indexOf('<table'))
  assert.strictEqual(kidBlock.querySelector('img, script'), null)
  assert.ok(kidBlock.innerHTML.includes('&amp;'))
  assert.ok(kidBlock.innerHTML.includes('&lt;img'))
  assert.ok(!kidBlock.innerHTML.includes('<img'))
  assert.ok(kidBlock.textContent.includes('ほかに1件（総数 3）'))
  const summaries = [...kid.document.querySelectorAll('#legacy-import-result summary')].map((el) => el.textContent)
  const codeAt = summaries.findIndex((text) => text.startsWith('取り出す管理番号'))
  const errAt = summaries.findIndex((text) => text.startsWith('エラー行'))
  const kidAt = summaries.findIndex((text) => text.startsWith('既存のKID'))
  assert.ok(codeAt >= 0 && codeAt < errAt && errAt < kidAt)
  assert.strictEqual(kid.$('#legacy-import-apply').disabled, true)
  assert.ok(kid.$('#legacy-import-result').textContent.includes('更新 0'))
  assert.ok(kid.$('#legacy-import-result').textContent.includes('既存KIDスキップ 3'))
  const kidPreviewCount = () => kidState.calls.filter((call) => call.url.includes('/api/rental/legacy_import_preview')).length
  assert.strictEqual(kidPreviewCount(), 1)
  changedSelect.value = 'update'
  changedSelect.dispatchEvent(new kid.window.Event('change'))
  assert.strictEqual(kidPreviewCount(), 1)
  assert.strictEqual(kid.$('#legacy-import-apply').disabled, false)
  assert.ok(kid.$('#legacy-import-result').textContent.includes('更新 1'))
  assert.ok(kid.$('#legacy-import-result').textContent.includes('既存KIDスキップ 2'))
  skipAll.click()
  assert.strictEqual(kidPreviewCount(), 1)
  assert.strictEqual(kid.document.querySelector('select[data-legacy-kid-action]').value, 'skip')
  assert.strictEqual(kid.$('#legacy-import-apply').disabled, true)
  assert.ok(kid.$('#legacy-import-result').textContent.includes('更新 0'))
  assert.ok(kid.$('#legacy-import-result').textContent.includes('既存KIDスキップ 3'))
  updateAll.click()
  assert.strictEqual(kidPreviewCount(), 1)
  assert.strictEqual(kid.document.querySelector('select[data-legacy-kid-action]').value, 'update')
  assert.strictEqual(kid.$('#legacy-import-apply').disabled, false)
  assert.ok(kid.$('#legacy-import-result').textContent.includes('更新 1'))
  kid.$('#legacy-import-refresh').click()
  await settle()
  const kidPreviews = kidState.calls.filter((call) => call.url.includes('/api/rental/legacy_import_preview'))
  assert.strictEqual(kidPreviews.length, 2)
  assert.deepStrictEqual(kidPreviews[1].body.existing_kid_actions, { 'K&1': 'update' })
  assert.strictEqual(kid.document.querySelector('select[data-legacy-kid-action]').value, 'update')
  kid.$('#legacy-import-apply').click()
  await settle()
  const kidApplied = kidState.calls.filter((call) => call.url === '/api/rental/legacy_import')
  assert.strictEqual(kidApplied.length, 1)
  assert.deepStrictEqual(kidApplied[0].body.existing_kid_actions, { 'K&1': 'update' })
  assert.strictEqual(kidApplied[0].body.expected.import_update, 1)

  const resetState = { calls: [], kidPlan: kidState.kidPlan }
  const reset = await boot(resetState)
  reset.$('#legacy-import-preview').click()
  await settle()
  const resetSelect = reset.document.querySelector('select[data-legacy-kid-action]')
  resetSelect.value = 'update'
  resetSelect.dispatchEvent(new reset.window.Event('change'))
  assert.strictEqual(reset.$('#legacy-import-apply').disabled, false)
  reset.$('#legacy-import-file').dispatchEvent(new reset.window.Event('change'))
  assert.strictEqual(reset.$('#legacy-import-result').textContent, '')
  reset.$('#legacy-import-preview').click()
  await settle()
  const resetPreviews = resetState.calls.filter((call) => call.url.includes('/api/rental/legacy_import_preview'))
  assert.strictEqual(resetPreviews.length, 2)
  assert.strictEqual(Object.prototype.hasOwnProperty.call(resetPreviews[1].body, 'existing_kid_actions'), false)
  assert.strictEqual(reset.document.querySelector('select[data-legacy-kid-action]').value, 'skip')
  assert.strictEqual(reset.$('#legacy-import-apply').disabled, true)

  const optState = { calls: [] }
  const opt = await boot(optState)
  const legacyCalls = () => optState.calls.filter((call) => call.url.includes('/api/rental/legacy_import'))
  assert.strictEqual(legacyCalls().length, 0)
  assert.strictEqual(opt.$('#legacy-kid-policy'), null)
  assert.strictEqual(opt.$('#legacy-employee-code-mode').value, 'auto')
  const callsBefore = optState.calls.length
  opt.$('#legacy-employee-code-mode').value = 'none'
  opt.$('#legacy-employee-code-mode').dispatchEvent(new opt.window.Event('change'))
  await settle()
  assert.strictEqual(optState.calls.length, callsBefore)
  assert.strictEqual(legacyCalls().length, 0)

  opt.$('#legacy-import-preview').click()
  await settle()
  const first = legacyCalls()
  assert.strictEqual(first.length, 1)
  assert.strictEqual(first[0].url, '/api/rental/legacy_import_preview')
  assert.strictEqual(Object.prototype.hasOwnProperty.call(first[0].body, 'existing_kid_policy'), false)
  assert.strictEqual(Object.prototype.hasOwnProperty.call(first[0].body, 'existing_kid_actions'), false)
  assert.strictEqual(first[0].body.employee_code_mode, 'none')
  assert.strictEqual(opt.$('#legacy-import-result').innerHTML.includes('id="legacy-kid-policy"'), false)
  assert.strictEqual(opt.$('#legacy-import-result').innerHTML.includes('id="legacy-employee-code-mode"'), false)

  opt.$('#legacy-employee-code-mode').value = 'auto'
  opt.$('#legacy-employee-code-mode').dispatchEvent(new opt.window.Event('change'))
  await settle()
  const replayed = legacyCalls()
  assert.strictEqual(replayed.length, 2)
  assert.strictEqual(replayed[1].body.employee_code_mode, 'auto')
  assert.deepStrictEqual(replayed[1].body.existing_kid_actions, {})
  assert.strictEqual(opt.$('#legacy-employee-code-mode').value, 'auto')

  opt.$('#legacy-import-apply').click()
  await settle()
  const appliedOpt = optState.calls.filter((call) => call.url === '/api/rental/legacy_import')
  assert.strictEqual(appliedOpt.length, 1)
  assert.strictEqual(Object.prototype.hasOwnProperty.call(appliedOpt[0].body, 'existing_kid_policy'), false)
  assert.deepStrictEqual(appliedOpt[0].body.existing_kid_actions, {})
  assert.strictEqual(appliedOpt[0].body.employee_code_mode, opt.$('#legacy-employee-code-mode').value)
  assert.strictEqual(appliedOpt[0].body.employee_code_mode, replayed[1].body.employee_code_mode)
  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
