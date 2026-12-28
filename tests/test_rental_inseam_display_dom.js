'use strict'
/**
 * 個体一覧・貸出一覧・個体詳細・個体編集で、数値の股下だけ cm を付け、文字列はそのまま出す（jsdom・ダミーデータのみ）。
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
const products = [{ id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M'] }]
const handles = [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }]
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
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 2,
    version: 1,
  },
]
const loans = [
  {
    id: 70,
    unit_id: 700,
    barcode: 'BC-NUM',
    asset_code: 'A-NUM',
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    inseam_cm: 72,
    wash_count: 1,
    branch_no: '',
    relabel_needed: false,
    issued_snapshot: { unit: { ownership: '自社所有' } },
    contract_id: 1,
    contract_display_name: '作業ズボン',
    custom_item_key: '',
    custom_item_name: '',
    relation_type: '貸与',
    wearer_name: 'ダミー太郎',
    employee_code: 'E1',
    issued_date: '2026-01-01',
  },
  {
    id: 71,
    unit_id: 701,
    barcode: 'BC-TXT',
    asset_code: 'A-TXT',
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    inseam_cm: '袖10丈3詰',
    wash_count: 0,
    branch_no: '',
    relabel_needed: false,
    issued_snapshot: { unit: { ownership: '自社所有' } },
    contract_id: 1,
    contract_display_name: '作業ズボン',
    custom_item_key: '',
    custom_item_name: '',
    relation_type: '貸与',
    wearer_name: 'ダミー太郎',
    employee_code: 'E1',
    issued_date: '2026-01-02',
  },
]
const units = [
  {
    id: 800,
    customer_id: 1,
    asset_code: 'U-NUM',
    barcode: 'UN-NUM',
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    status: '待機',
    ownership: '自社所有',
    inseam_cm: '80',
    wash_count: 0,
    branch_no: '',
    relabel_needed: false,
    notes: '',
    version: 1,
    custom_item_key: '',
    custom_item_name: '',
    contract_display_name: '作業ズボン',
  },
  {
    id: 801,
    customer_id: 1,
    asset_code: 'U-TXT',
    barcode: 'UN-TXT',
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    status: '待機',
    ownership: '自社所有',
    inseam_cm: '袖10丈3詰',
    wash_count: 0,
    branch_no: '',
    relabel_needed: false,
    notes: '',
    version: 1,
    custom_item_key: '',
    custom_item_name: '',
    contract_display_name: '作業ズボン',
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

function makeFetch() {
  return async (url) => {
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
            site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'loans') {
        return { ok: true, json: async () => ({ rows: loans, total: loans.length, page: 1, pageSize: 50 }) }
      }
      if (entity === 'units') {
        return { ok: true, json: async () => ({ rows: units, total: units.length, page: 1, pageSize: 50 }) }
      }
      if (entity === 'events') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot() {
  const dom = new JSDOM(HTML, { url: 'http://local/rental/uniforms?customer_id=1', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch()
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261229_roster_dialog_product_name'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))
  assert.ok(APP.includes('function formatInseamCm(value)'))
  assert.ok(APP.includes("['股下', formatInseamCm(r.inseam_cm)]"))
  assert.ok(!APP.includes('inputmode="decimal"'))

  const { $, document } = await boot()
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)

  assert.strictEqual($('#unassigned-panel').hidden, true)

  document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  const loanText = $('#uniforms-active').textContent
  assert.ok(loanText.includes('72cm'), loanText)
  assert.ok(loanText.includes('袖10丈3詰'), loanText)
  assert.ok(!loanText.includes('股下 72cm'), loanText)
  assert.ok(!loanText.includes('股下 袖10丈3詰'), loanText)
  assert.ok(!loanText.includes('袖10丈3詰cm'), loanText)
  const loanRows = [...document.querySelectorAll('#uniforms-active tbody tr')]
  const numRow = loanRows.find((tr) => tr.textContent.includes('BC-NUM'))
  const txtRow = loanRows.find((tr) => tr.textContent.includes('BC-TXT'))
  assert.ok(numRow && txtRow)
  assert.ok(!numRow.children[2].querySelector('.roster-inseam'))
  assert.strictEqual(numRow.children[3].querySelector('small.roster-inseam').textContent, '72cm')
  assert.strictEqual(txtRow.children[3].querySelector('small.roster-inseam').textContent, '袖10丈3詰')

  const formatSrc = APP.match(/function isNumericInseam\(value\) \{[\s\S]*?\n  function inseamSmallHtml\(value\) \{[\s\S]*?\n  \}/)
  assert.ok(formatSrc)
  const helpers = new Function(`const esc = (s) => String(s ?? ''); ${formatSrc[0]}; return { formatInseamCm, inseamSmallHtml };`)()
  assert.strictEqual(helpers.formatInseamCm(72), '72cm')
  assert.strictEqual(helpers.formatInseamCm('80'), '80cm')
  assert.strictEqual(helpers.formatInseamCm('袖10丈3詰'), '袖10丈3詰')
  assert.ok(helpers.inseamSmallHtml(72).includes('股下 72cm'))
  assert.ok(helpers.inseamSmallHtml('袖10丈3詰').includes('股下 袖10丈3詰'))
  assert.ok(!helpers.inseamSmallHtml('袖10丈3詰').includes('袖10丈3詰cm'))

  const register = $('#register-unassigned')
  register.hidden = false
  register.click()
  await settle()
  const inseamInput = document.querySelector('[name=inseam_cm]')
  assert.ok(inseamInput)
  assert.strictEqual(inseamInput.getAttribute('type'), 'text')
  assert.strictEqual(inseamInput.getAttribute('inputmode'), null)
  inseamInput.value = '袖10丈3詰'
  assert.strictEqual(inseamInput.value, '袖10丈3詰')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
