'use strict'
/**
 * バーコード発行の新規発行フォーム（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [{ id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' }]
const sites = [{ id: 'site-a', customer_id: 1, name: '本店' }]
const products = [
  { id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M', 'L'] },
  { id: 2, code: 'P2', name: '帽子', color: '白', sizes: ['F'] },
  { id: 3, code: 'P3', name: '対象外シャツ', color: '白', sizes: ['S'] },
]
const handles = [
  { id: 10, customer_id: 1, product_id: 1, embroidery: '' },
  { id: 11, customer_id: 1, product_id: 2, embroidery: 'ネーム' },
  { id: 12, customer_id: 1, product_id: 3, embroidery: '' },
]
const wearers = [
  {
    id: 7,
    customer_id: 1,
    name: 'ダミー太郎',
    employee_code: 'E1',
    staff_code: '',
    kana: '',
    department: '営業部',
    status: '在籍',
    site_id: 'site-a',
    notes: '',
    size_notes: '',
    effective_barcode_color: '',
    effective_barcode_color_source: '未設定',
    effective_name_color: '',
    effective_name_color_source: '未設定',
    contracts: [
      { id: 1, name: '夏契約', service_type: 'レンタル', customer_product_ids: [10] },
      { id: 2, name: 'CL契約', service_type: 'クリーニングのみ', customer_product_ids: [10, 11] },
    ],
    contract_ids: [1, 2],
    loan_count: 0,
    version: 1,
  },
  {
    id: 8,
    customer_id: 1,
    name: 'ダミー次郎',
    employee_code: 'E2',
    staff_code: '',
    kana: '',
    department: '総務部',
    status: '在籍',
    site_id: 'site-a',
    notes: '',
    size_notes: '',
    effective_barcode_color: '',
    effective_barcode_color_source: '未設定',
    effective_name_color: '',
    effective_name_color_source: '未設定',
    contracts: [
      { id: 3, name: 'リース契約', service_type: 'リース', customer_product_ids: [12] },
    ],
    contract_ids: [3],
    loan_count: 0,
    version: 1,
  },
  {
    id: 9,
    customer_id: 1,
    name: 'ダミー三郎',
    employee_code: 'E3',
    staff_code: '',
    kana: '',
    department: '製造部',
    status: '在籍',
    site_id: 'site-a',
    notes: '',
    size_notes: '',
    effective_barcode_color: '',
    effective_barcode_color_source: '未設定',
    effective_name_color: '',
    effective_name_color_source: '未設定',
    contracts: [],
    contract_ids: [],
    loan_count: 0,
    version: 1,
  },
]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 20; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function optionTexts(select) {
  return [...select.options].map((opt) => opt.textContent)
}

function optionValues(select) {
  return [...select.options].map((opt) => opt.value).filter(Boolean)
}

function makeFetch(state) {
  return async (url, init) => {
    const u = typeof url === 'string' ? url : String(url)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers,
          products,
          handles,
          sites,
          presets: [],
          common_contracts: [],
          sharedContracts: true,
          canWrite: true,
          canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const id = q.get('id')
      const wearerId = q.get('wearer_id')
      if (entity === 'wearers' && id) {
        const row = wearers.find((w) => String(w.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        return {
          ok: true,
          json: async () => ({
            rows: wearers,
            total: wearers.length,
            page: 1,
            pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 3 }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'loans') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 500 }) }
      }
      if (entity === 'units' && id) {
        return {
          ok: true,
          json: async () => ({
            rows: [{ id: Number(id), barcode: '80000001', customer_id: 1, customer_product_id: 10, product_id: 1, size: 'M' }],
            total: 1,
            page: 1,
            pageSize: 50,
          }),
        }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    if (u === '/api/rental/save') {
      const body = JSON.parse(init.body)
      state.saves.push(body)
      if (state.failSave) {
        return { ok: false, json: async () => ({ error: '登録に失敗しました。' }) }
      }
      return { ok: true, json: async () => ({ ok: true, id: 90, unit_id: 900, barcode: '80000001', asset_code: 'RU-00000900' }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot() {
  const state = { saves: [], failSave: false }
  const dom = new JSDOM(HTML, { url: 'http://local/rental/uniforms?customer_id=1', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.alert = () => {}
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('id="issue-new-dialog"'))

  const ctx = await boot()
  const { $, document, state, window } = ctx
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)
  assert.ok($('#issue-new-dialog'))
  assert.strictEqual($('#issue-new-dialog').open, false)

  document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  $('#issue-new-toggle').click()
  await settle()

  assert.strictEqual($('#issue-new-dialog').open, true)
  assert.strictEqual($('#issue-new-title').textContent, '新規発行')
  assert.strictEqual($('#uniforms-issue').hidden, true)
  assert.strictEqual($('#uniforms-issue').innerHTML, '')
  assert.ok(!$('#uniforms-issue').querySelector('#issue-new-form'))
  assert.ok($('#issue-new-dialog').contains($('#issue-new-form')))

  const form = $('#issue-new-form')
  assert.ok(form)
  assert.strictEqual(form.querySelector('[name=contract_id]'), null)
  assert.strictEqual(form.querySelector('[name=ownership]'), null)
  assert.strictEqual(form.querySelector('[name=barcode]'), null)
  assert.ok(!$('#issue-new-dialog').textContent.includes('適用する契約'))
  assert.ok(!$('#issue-new-dialog').textContent.includes('所有区分'))
  assert.ok(!$('#issue-new-dialog').textContent.includes('バーコード（空欄なら自動発行）'))
  assert.strictEqual(form.querySelector('[name=issued_date]'), null)
  assert.ok(form.querySelector('[name=quantity]'))
  assert.strictEqual(form.querySelector('[name=quantity]').value, '1')
  assert.ok(form.querySelector('[name=customer_product_id]'))
  assert.ok(form.querySelector('[name=size]'))
  assert.ok(form.querySelector('[name=inseam_cm]'))
  assert.strictEqual(form.querySelector('[name=inseam_cm]').required, false)
  assert.ok(form.querySelector('[name=notes]'))
  assert.strictEqual(form.querySelector('button[type=submit]').textContent, '登録して渡す')
  assert.strictEqual($('#issue-cancel').textContent, '閉じる')
  assert.ok($('#issue-new-dialog').textContent.includes('在庫にないサイズで登録する'))

  $('#issue-cancel').click()
  await settle()
  assert.strictEqual($('#issue-new-dialog').open, false)
  assert.strictEqual(state.saves.length, 0)
  assert.strictEqual($('#issue-new-form'), null)

  $('#issue-new-toggle').click()
  await settle()
  const formAfterReopen = $('#issue-new-form')
  const productSelect = formAfterReopen.querySelector('[name=customer_product_id]')
  const sizeSelect = formAfterReopen.querySelector('[name=size]')
  assert.deepStrictEqual(optionValues(productSelect), ['10', '11'])
  assert.ok(!optionValues(productSelect).includes('12'))
  const labels = optionTexts(productSelect)
  assert.ok(labels.some((text) => text.includes('作業ズボン') && text.includes('レンタル・CL')), labels.join(' | '))
  assert.ok(labels.some((text) => text.includes('帽子') && text.includes('CL')), labels.join(' | '))
  assert.ok(!labels.some((text) => text.includes('対象外シャツ')), labels.join(' | '))
  assert.ok(!labels.some((text) => text.includes('クリーニングのみ')), labels.join(' | '))

  productSelect.value = '10'
  productSelect.dispatchEvent(new window.Event('change', { bubbles: true }))
  await settle()
  assert.strictEqual(formAfterReopen.querySelector('#issue-inseam-wrap').hidden, false)
  assert.strictEqual(formAfterReopen.querySelector('[name=inseam_cm]').required, false)
  productSelect.value = '11'
  productSelect.dispatchEvent(new window.Event('change', { bubbles: true }))
  await settle()
  assert.strictEqual(formAfterReopen.querySelector('#issue-inseam-wrap').hidden, true)
  productSelect.value = '10'
  productSelect.dispatchEvent(new window.Event('change', { bubbles: true }))
  await settle()
  assert.strictEqual($('#issue-product-service').hidden, false)
  assert.ok($('#issue-product-service').textContent.includes('レンタル・CL'), $('#issue-product-service').textContent)
  assert.ok(!$('#issue-product-service').querySelector('select'))
  assert.deepStrictEqual(optionValues(sizeSelect), ['M', 'L', '__off_master__'])
  assert.ok(optionTexts(sizeSelect).includes('在庫にないサイズ（手入力）'))

  productSelect.value = '11'
  productSelect.dispatchEvent(new window.Event('change', { bubbles: true }))
  await settle()
  assert.ok($('#issue-product-service').textContent.includes('CL'), $('#issue-product-service').textContent)
  assert.ok(!$('#issue-product-service').textContent.includes('レンタル'), $('#issue-product-service').textContent)
  assert.deepStrictEqual(optionValues(sizeSelect), ['F', '__off_master__'])

  state.failSave = true
  sizeSelect.value = 'F'
  formAfterReopen.querySelector('[name=quantity]').value = '1'
  formAfterReopen.dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual($('#issue-new-dialog').open, true)
  assert.ok($('#issue-new-form'))
  assert.ok($('#issue-form-error').textContent.includes('登録に失敗しました。'), $('#issue-form-error').textContent)
  assert.strictEqual(state.saves.length, 1)

  state.failSave = false
  formAfterReopen.dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(state.saves.length, 2)
  const saved = state.saves[1]
  assert.strictEqual(saved.action, 'issue_new')
  assert.strictEqual(saved.customer_product_id, 11)
  assert.strictEqual(saved.size, 'F')
  assert.strictEqual(saved.wearer_id, 7)
  assert.ok(!Object.prototype.hasOwnProperty.call(saved, 'contract_id'))
  assert.ok(!Object.prototype.hasOwnProperty.call(saved, 'ownership'))
  assert.ok(!Object.prototype.hasOwnProperty.call(saved, 'barcode'))
  assert.strictEqual($('#issue-new-dialog').open, false)
  assert.ok($('#notice').textContent.includes('制服を登録し、渡しました。バーコード：80000001'), $('#notice').textContent)

  document.querySelector('[data-select-wearer="8"]').click()
  await settle()
  $('#issue-new-toggle').click()
  await settle()
  assert.strictEqual($('#issue-new-dialog').open, true)
  const otherProducts = optionValues($('#issue-new-form [name=customer_product_id]'))
  assert.deepStrictEqual(otherProducts, ['12'])
  assert.ok(optionTexts($('#issue-new-form [name=customer_product_id]')).some((text) => text.includes('リース')))
  $('#issue-cancel').click()
  await settle()

  document.querySelector('[data-select-wearer="9"]').click()
  await settle()
  $('#issue-new-toggle').click()
  await settle()
  assert.strictEqual($('#issue-new-dialog').open, false)
  assert.strictEqual($('#issue-new-form'), null)
  assert.ok($('#notice').textContent.includes('先に着用者へ利用契約を付けてください。'), $('#notice').textContent)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
