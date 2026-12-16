'use strict'
/**
 * 旧データ取り込みの部署取り込み（jsdom・ダミー応答のみ）。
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
  for (let i = 0; i < 40; i++) {
    await sleep(10)
    await new Promise((resolve) => setImmediate(resolve))
  }
}

function missingOnlyPlan() {
  return {
    department_source: 'customer_name',
    site_departments: [],
    missing_departments: [
      {
        old_code: 'B1', master_name: '札幌店', customer_id: 1, customer_name: '会社A',
        site_id: 'site-sap', site_name: '札幌店', original: '', name: '',
        status: '', editable: true,
      },
      {
        old_code: 'B2', master_name: '函館店', customer_id: 1, customer_name: '会社A',
        site_id: 'site-hak', site_name: '函館店', original: '', name: '製造',
        status: '割当済み', editable: false,
      },
    ],
    unmapped: [],
    counts: { skip_no_department: 2, added: 0, assigned: 0 },
    customer_file_hash: 'hash-customer',
    file_hash: '',
    versions: { 1: { version: 0, organization_version: 2, target_versions: { 'site-sap': 0 } } },
    site_map: { B1: { customer_id: 1, site_id: 'site-sap' }, B2: { customer_id: 1, site_id: 'site-hak' } },
    customers: [{ id: 1, name: '会社A', customerCode: 'A' }],
    sites: [
      { id: 'site-sap', name: '札幌店', customer_id: 1, office_code: '' },
      { id: 'site-hak', name: '函館店', customer_id: 1, office_code: '' },
    ],
  }
}

function planFor(body) {
  if (body.customer_filename === 'missing.xlsx') return missingOnlyPlan()
  const source = body.file ? 'column' : 'customer_name'
  if (source === 'column') {
    return {
      department_source: source,
      site_departments: [{
        customer_id: 1,
        customer_name: '会社A',
        site_id: 'site-sap',
        site_name: '札幌店',
        departments: [
          { name: '製造', original: '製造', source: '部署名列', status: '新規部署', item_key: '1|site-sap|製造', editable: true },
          { name: '営業', original: '営業', source: '部署名列', status: '割当済み', item_key: '1|site-sap|営業', editable: false },
          { name: '総務', original: '総務', source: '部署名列', status: '既存部署を拠点へ割当', item_key: '1|site-sap|総務', editable: true },
        ],
      }],
      unmapped: [],
      counts: { skip_no_department: 0, added: 1, assigned: 2 },
      customer_file_hash: 'hash-customer',
      file_hash: 'hash-contract',
      versions: { 1: { version: 0, organization_version: 2, target_versions: { 'site-sap': 0 } } },
      site_map: {},
      customers: [{ id: 1, name: '会社A', customerCode: 'A' }],
      sites: [{ id: 'site-sap', name: '札幌店', customer_id: 1, office_code: '' }],
    }
  }
  return {
    department_source: source,
    site_departments: [
      {
        customer_id: 1,
        customer_name: '会社A',
        site_id: 'site-sap',
        site_name: '札幌店',
        departments: [
          { name: '営業部', original: '営業部', source: '顧客名', status: '新規部署', item_key: '1|site-sap|営業部', match: 'auto_name', editable: true },
          { name: '製造', original: '製造', source: '顧客名', status: '割当済み', item_key: '1|site-sap|製造', match: 'auto_code', editable: false },
        ],
      },
      {
        customer_id: 1,
        customer_name: '会社A',
        site_id: 'site-hak',
        site_name: '函館店',
        departments: [
          { name: '営業部', original: '営業部', source: '顧客名', status: '新規部署', item_key: '1|site-hak|営業部', match: 'auto_code_fuzzy', editable: true },
          { name: '総務', original: '総務', source: '顧客名', status: '既存部署を拠点へ割当', item_key: '1|site-hak|総務', match: 'auto_name_fuzzy', editable: true },
        ],
      },
    ],
    unmapped: [{
      old_code: 'OLDX',
      master_name: '未知店',
      department: '総務',
      source: 'none',
      similar: [],
    }],
    counts: { skip_no_department: 1, added: 1, assigned: 3 },
    customer_file_hash: 'hash-customer',
    file_hash: '',
    versions: { 1: { version: 0, organization_version: 2, target_versions: { 'site-sap': 0 } } },
    site_map: { OLD1: { customer_id: 1, site_id: 'site-sap' }, OLDX: null },
    customers: [{ id: 1, name: '会社A', customerCode: 'A' }],
    sites: [{ id: 'site-sap', name: '札幌店', customer_id: 1, office_code: '' }],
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
          customers: [{ id: 1, name: '会社A', kana: '' }],
          products: [], handles: [], sites: [], presets: [],
          canWrite: false, canImport: true, user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/legacy_department_import_preview')) {
      return { ok: true, json: async () => planFor(body) }
    }
    if (u.includes('/api/rental/legacy_department_import')) {
      return { ok: true, json: async () => ({ ok: true, added: 1, assigned: 1 }) }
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
  window.FileReader = class {
    readAsDataURL() {
      this.result = 'data:application/octet-stream;base64,QQ=='
      queueMicrotask(() => this.onload && this.onload())
    }
  }
  new window.Function(APP).call(window)
  await settle()
  return window
}

function setFile(window, id, name) {
  const input = window.document.querySelector('#' + id)
  const file = new window.File(['dummy'], name)
  Object.defineProperty(input, 'files', { configurable: true, value: [file] })
  input.dispatchEvent(new window.Event('change'))
}

;(async () => {
  const state = { calls: [] }
  const window = await boot(state)
  const document = window.document
  const html = document.getElementById('legacy-import').innerHTML
  assert.ok(html.indexOf('id="legacy-dept-import"') < html.indexOf('id="legacy-import-file"'))
  assert.ok(html.indexOf('id="legacy-import-file"') < html.indexOf('id="idcode-import-file"'))
  for (const id of [
    'legacy-dept-customer-file', 'legacy-dept-contract-file', 'legacy-dept-preview',
    'legacy-import-file', 'legacy-customer-file', 'legacy-import-preview',
    'idcode-import-file', 'wearer-reset-open',
  ]) {
    assert.ok(document.getElementById(id), id)
  }

  setFile(window, 'legacy-dept-customer-file', 'customer.xlsx')
  document.getElementById('legacy-dept-preview').click()
  await settle()
  const customerOnly = state.calls.filter((call) => call.url.includes('/api/rental/legacy_department_import_preview'))
  assert.strictEqual(customerOnly.length, 1)
  assert.ok(customerOnly[0].body.customer_file)
  assert.strictEqual(Object.prototype.hasOwnProperty.call(customerOnly[0].body, 'file'), false)
  const result = document.getElementById('legacy-dept-result').textContent
  assert.strictEqual(result.includes('顧客名から部署名を取り込む'), false)
  assert.strictEqual(result.includes('契約マスタの部署名列から取り込む'), false)
  assert.ok(result.includes('新規部署'))
  assert.ok(result.includes('札幌店'))
  assert.ok(result.includes('部署なし 1'))
  function deptRow(site, name) {
    return [...document.querySelectorAll('#legacy-dept-result tbody tr')].find((tr) => {
      const cells = [...tr.children]
      const field = cells[2].querySelector('input[data-dept-name]')
      const label = cells[2].querySelector('small.legacy-dept-label')
      const shown = field
        ? field.value
        : cells[2].textContent.replace(label ? label.textContent : '', '')
      return cells[1].textContent.includes(site) && shown === name
    })
  }
  assert.strictEqual(deptRow('札幌店', '営業部').querySelector('td:nth-child(3) small.legacy-dept-label').textContent, '顧客名')
  assert.strictEqual(deptRow('札幌店', '営業部').querySelector('input[data-dept-name]').value, '営業部')
  assert.strictEqual(deptRow('札幌店', '営業部').textContent.includes('ほぼ一致'), false)
  assert.strictEqual(deptRow('札幌店', '製造').textContent.includes('ほぼ一致'), false)
  assert.ok(deptRow('函館店', '営業部').textContent.includes('（コードほぼ一致）'))
  assert.ok(deptRow('函館店', '総務').textContent.includes('（名前ほぼ一致）'))
  assert.ok(deptRow('函館店', '総務').querySelector('small.legacy-dept-label'))
  assert.ok(result.includes('拠点未対応'))
  assert.deepStrictEqual(
    [...document.querySelectorAll('#legacy-dept-result .legacy-import-actions button')].map((btn) => btn.textContent),
    ['確認して部署を取り込む', 'プレビューを更新', 'やめる'],
  )
  const select = document.querySelector('[data-dept-code="OLDX"]')
  assert.ok(select)
  assert.ok([...select.options].some((opt) => opt.value === 'site-sap'))

  function deptSummary() {
    return document.querySelector('#legacy-dept-result .legacy-import-summary').textContent
  }
  function deptBox(key) {
    return [...document.querySelectorAll('#legacy-dept-result input[data-dept-item]')].find((box) => box.value === key) || null
  }
  const done = [...document.querySelectorAll('#legacy-dept-result tbody tr')].find((tr) => tr.textContent.includes('割当済み'))
  assert.ok(done)
  assert.strictEqual(done.querySelector('input'), null)
  assert.ok(deptBox('1|site-sap|営業部').checked)
  assert.ok(deptBox('1|site-hak|営業部').checked)
  assert.ok(deptBox('1|site-hak|総務').checked)
  const all = document.getElementById('legacy-dept-check-all')
  assert.ok(all)
  assert.strictEqual(all.checked, true)
  assert.strictEqual(all.indeterminate, false)
  assert.strictEqual(deptSummary(), '部署なし 1 ／ 新規部署 1 ／ 拠点へ割当 3')

  deptBox('1|site-hak|営業部').click()
  assert.strictEqual(deptSummary(), '部署なし 1 ／ 新規部署 1 ／ 拠点へ割当 2')
  assert.strictEqual(all.indeterminate, true)
  deptBox('1|site-sap|営業部').click()
  assert.strictEqual(deptSummary(), '部署なし 1 ／ 新規部署 0 ／ 拠点へ割当 1')
  deptBox('1|site-hak|総務').click()
  assert.strictEqual(deptSummary(), '部署なし 1 ／ 新規部署 0 ／ 拠点へ割当 0')
  assert.strictEqual(document.getElementById('legacy-dept-apply').disabled, true)
  const beforeApply = state.calls.filter((call) => call.url === '/api/rental/legacy_department_import').length
  document.getElementById('legacy-dept-apply').click()
  assert.strictEqual(state.calls.filter((call) => call.url === '/api/rental/legacy_department_import').length, beforeApply)

  all.click()
  assert.strictEqual(document.getElementById('legacy-dept-apply').disabled, false)
  assert.strictEqual(deptBox('1|site-sap|営業部').checked, true)
  assert.strictEqual(deptBox('1|site-hak|営業部').checked, true)
  assert.strictEqual(deptBox('1|site-hak|総務').checked, true)
  assert.strictEqual(all.checked, true)
  assert.strictEqual(all.indeterminate, false)
  assert.strictEqual(deptSummary(), '部署なし 1 ／ 新規部署 1 ／ 拠点へ割当 3')
  all.click()
  assert.strictEqual(deptBox('1|site-sap|営業部').checked, false)
  assert.strictEqual(document.getElementById('legacy-dept-apply').disabled, true)
  all.click()
  assert.strictEqual(document.getElementById('legacy-dept-apply').disabled, false)

  setFile(window, 'legacy-dept-contract-file', 'contract.xlsx')
  document.getElementById('legacy-dept-preview').click()
  await settle()
  const both = state.calls.filter((call) => call.url.includes('/api/rental/legacy_department_import_preview'))
  assert.strictEqual(both.length, 2)
  assert.ok(both[1].body.customer_file)
  assert.ok(both[1].body.file)
  const column = document.getElementById('legacy-dept-result').textContent
  assert.strictEqual(column.includes('契約マスタの部署名列から取り込む'), false)
  assert.strictEqual(deptRow('札幌店', '製造').querySelector('td:nth-child(3) small.legacy-dept-label').textContent, '部署名列')
  assert.strictEqual(deptRow('札幌店', '製造').querySelector('input[data-dept-name]').value, '製造')
  assert.strictEqual(column.includes('ほぼ一致'), false)
  const doneColumn = [...document.querySelectorAll('#legacy-dept-result tbody tr')].find((tr) => tr.textContent.includes('割当済み'))
  assert.ok(doneColumn)
  assert.strictEqual(doneColumn.querySelector('input'), null)
  assert.strictEqual(document.querySelector('#legacy-dept-result .legacy-import-summary').textContent, '部署なし 0 ／ 新規部署 1 ／ 拠点へ割当 2')

  let confirmMessage = ''
  window.confirm = (message) => { confirmMessage = message; return true }
  deptBox('1|site-sap|総務').click()
  assert.strictEqual(document.querySelector('#legacy-dept-result .legacy-import-summary').textContent, '部署なし 0 ／ 新規部署 1 ／ 拠点へ割当 1')
  document.getElementById('legacy-dept-apply').click()
  await settle()
  const applied = state.calls.filter((call) => call.url === '/api/rental/legacy_department_import')
  assert.strictEqual(applied.length, 1)
  assert.strictEqual(confirmMessage, '新規部署1件、拠点への割り当て1件を取り込みます。よろしいですか？')
  assert.deepStrictEqual(applied[0].body.excluded, ['1|site-sap|総務'])
  assert.strictEqual(applied[0].body.confirm, true)
  assert.strictEqual(applied[0].body.customer_file_hash, 'hash-customer')
  assert.strictEqual(applied[0].body.file_hash, 'hash-contract')
  assert.ok(applied[0].body.file)
  assert.strictEqual(applied[0].body.versions['1'].version, 0)
  assert.strictEqual(applied[0].body.versions['1'].organization_version, 2)
  assert.ok(state.calls.filter((call) => call.url.startsWith('/api/rental/catalog')).length >= 2)
  assert.ok(document.getElementById('notice').textContent.includes('1件追加'))
  assert.ok(document.getElementById('notice').textContent.includes('1件割り当て'))

  const missingState = { calls: [] }
  const missingWindow = await boot(missingState)
  const missingDocument = missingWindow.document
  setFile(missingWindow, 'legacy-dept-customer-file', 'missing.xlsx')
  missingDocument.getElementById('legacy-dept-preview').click()
  await settle()
  const applyButton = missingDocument.getElementById('legacy-dept-apply')
  assert.strictEqual(applyButton.disabled, true)
  const doneOnly = [...missingDocument.querySelectorAll('#legacy-dept-result .legacy-import-map-row')]
    .find((row) => row.textContent.includes('B2'))
  assert.ok(doneOnly)
  assert.strictEqual(doneOnly.querySelector('input'), null)
  assert.ok(doneOnly.textContent.includes('製造'))
  assert.ok(doneOnly.textContent.includes('割当済み'))
  const nameInput = missingDocument.querySelector('#legacy-dept-result input[data-dept-name]')
  assert.ok(nameInput)
  assert.strictEqual(nameInput.getAttribute('data-old-code'), 'B1')
  nameInput.value = '営業部'
  nameInput.dispatchEvent(new missingWindow.Event('input', { bubbles: true }))
  assert.strictEqual(applyButton.disabled, false)
  assert.strictEqual(
    missingDocument.querySelector('#legacy-dept-result .legacy-import-summary').textContent,
    '部署なし 2 ／ 新規部署 1 ／ 拠点へ割当 1',
  )
  nameInput.value = ' '
  nameInput.dispatchEvent(new missingWindow.Event('input', { bubbles: true }))
  assert.strictEqual(applyButton.disabled, true)
  nameInput.value = '営業部'
  nameInput.dispatchEvent(new missingWindow.Event('input', { bubbles: true }))
  let missingConfirm = ''
  missingWindow.confirm = (message) => { missingConfirm = message; return true }
  applyButton.click()
  await settle()
  const missingApplied = missingState.calls.filter((call) => call.url === '/api/rental/legacy_department_import')
  assert.strictEqual(missingApplied.length, 1)
  assert.strictEqual(missingConfirm, '新規部署1件、拠点への割り当て1件を取り込みます。よろしいですか？')
  assert.deepStrictEqual(missingApplied[0].body.department_names, [{
    site_id: 'site-sap', old_code: 'B1', original: '', name: '営業部',
  }])
  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
