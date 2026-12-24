'use strict'
/**
 * 着用者一覧の総丈・品番リンクと、バーコード一覧の股下・洗濯回数列（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')
const CSS = fs.readFileSync(path.join(ROOT, 'rental_management/style.css'), 'utf8')

const customers = [{ id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' }]
const sites = [{ id: 'site-a', customer_id: 1, name: '本店' }]
const products = [
  { id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M'] },
  { id: 2, code: 'LONG-CODE-ABCDEFGHIJKLMNOPQRSTUVWXYZ-999', name: '作業白衣', color: '白', sizes: ['M'] },
  { id: 3, code: '', name: 'カスタム相当', color: '', sizes: ['F'] },
]
const handles = [
  { id: 10, customer_id: 1, product_id: 1, embroidery: '' },
  { id: 11, customer_id: 1, product_id: 2, embroidery: '' },
  { id: 12, customer_id: 1, product_id: 3, embroidery: '' },
]
const rosterPayload = {
  rows: [{
    id: 7,
    customer_id: 1,
    staff_code: 'S001',
    employee_code: 'E1',
    name: 'ダミー太郎',
    kana: 'ダミータロウ',
    status: '在籍',
    site_id: 'site-a',
    department: '営業部',
    notes: '',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    unreturned_count: 0,
    inseam_cm: 76,
    inseam_product_key: 'h:10',
    items: [
      {
        key: 'h:10',
        name: '作業ズボン',
        code: 'P1',
        sizes: [{ size: 'M', count: 1 }],
        count: 1,
        size_label: 'M',
      },
      {
        key: 'h:11',
        name: '作業白衣',
        code: 'LONG-CODE-ABCDEFGHIJKLMNOPQRSTUVWXYZ-999',
        sizes: [{ size: 'M', count: 2 }],
        count: 2,
        size_label: 'M(2)',
      },
      {
        key: 'h:12',
        name: 'カスタム相当',
        code: '',
        sizes: [{ size: 'F', count: 1 }],
        count: 1,
        size_label: 'F',
      },
    ],
  }, {
    id: 8,
    customer_id: 1,
    staff_code: 'S002',
    employee_code: 'E2',
    name: 'ダミー花子',
    kana: '',
    status: '在籍',
    site_id: 'site-a',
    department: '',
    notes: '',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    unreturned_count: 0,
    inseam_cm: null,
    inseam_product_key: '',
    items: [{
      key: 'h:10',
      name: '作業ズボン',
      code: 'P1',
      sizes: [{ size: 'M', count: 1 }],
      count: 1,
      size_label: 'M',
    }],
  }],
  total: 2,
  products: [
    { key: 'h:10', name: '作業ズボン', code: 'P1' },
    { key: 'h:11', name: '作業白衣', code: 'LONG-CODE-ABCDEFGHIJKLMNOPQRSTUVWXYZ-999' },
    { key: 'h:12', name: 'カスタム相当', code: '' },
  ],
  departments: ['営業部'],
  department_unassigned_count: 1,
  site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
}
const loansByWearer = {
  7: [{
    id: 70,
    unit_id: 700,
    barcode: 'BC-IN',
    asset_code: 'RU-00000700',
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    inseam_cm: 76,
    wash_count: 7,
    branch_no: '',
    relabel_needed: false,
    unreturned: 0,
    unit_status: '貸与中',
    issued_snapshot: null,
    contract_id: 1,
    contract_name: '夏契約',
    contract_service_type: 'レンタル',
    contract_display_name: '作業ズボン',
    custom_item_key: '',
    custom_item_name: '',
    relation_type: '貸与',
    wearer_name: 'ダミー太郎',
    employee_code: 'E1',
    issued_date: '2026-01-15',
    returned_date: null,
    return_notes: '',
  }],
}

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
          customers, products, handles, sites, presets: [],
          common_contracts: [], sharedContracts: true, canWrite: true, canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      return { ok: true, json: async () => rosterPayload }
    }
    if (u.startsWith('/api/rental/organization')) {
      return { ok: true, json: async () => ({ nodes: sites }) }
    }
    if (u.startsWith('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      if (q.get('entity') === 'loans') {
        const wearerId = Number(q.get('wearer_id') || 0)
        const rows = loansByWearer[wearerId] || []
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 500 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: true, json: async () => ({ rows: [], total: 0 }) }
  }
}

async function boot(search) {
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261225_issue_new_contract_products'))
  assert.ok(CSS.includes('th.roster-product-group'))
  assert.ok(CSS.includes('max-width:10rem'))
  assert.ok(CSS.includes('.roster-product-code'))
  assert.ok(CSS.includes('.roster-inseam'))
  assert.ok(CSS.includes('max-width:100%'))
  assert.ok(CSS.includes('overflow-wrap:anywhere'))
  assert.ok(!CSS.includes('roster-product-code') || !/\.roster-product-code\{[^}]*min-width:\s*\d/.test(CSS))
  assert.ok(APP.includes("closest('button, a, input, select, textarea')"))

  const roster = await boot('/rental/wearers?customer_id=1')
  const { $, document } = roster
  assert.strictEqual($('#error').textContent, '', $('#error').textContent)

  const heads = [...document.querySelectorAll('#wearers-roster-head th.roster-product-group')]
  assert.strictEqual(heads.length, 3)
  assert.strictEqual(heads[0].querySelector('.roster-product-name').textContent, '作業ズボン')
  const pantsLink = heads[0].querySelector('a.roster-product-code')
  assert.ok(pantsLink)
  assert.strictEqual(pantsLink.textContent, 'P1')
  assert.strictEqual(pantsLink.getAttribute('target'), '_blank')
  assert.ok(pantsLink.getAttribute('href').includes('module=stock'))
  assert.ok(pantsLink.getAttribute('href').includes('customerId=1'))
  assert.ok(pantsLink.getAttribute('href').includes('code=P1'))
  const longLink = heads[1].querySelector('a.roster-product-code')
  assert.ok(longLink)
  assert.strictEqual(longLink.textContent, 'LONG-CODE-ABCDEFGHIJKLMNOPQRSTUVWXYZ-999')
  assert.ok(!heads[2].querySelector('a.roster-product-code'))
  assert.ok(!heads[2].querySelector('.roster-product-code'))
  assert.strictEqual(heads[2].textContent, 'カスタム相当')

  const row = document.querySelector('[data-roster-wearer="7"]')
  const nameCell = row.querySelector('td.roster-name')
  assert.ok(!nameCell.textContent.includes('股下'), nameCell.textContent)
  assert.ok(!nameCell.textContent.includes('76cm'), nameCell.textContent)
  assert.ok(!nameCell.querySelector('.roster-inseam'))
  const sizeCells = [...row.querySelectorAll('td.roster-size-col')]
  assert.ok(sizeCells[0].textContent.startsWith('M'), sizeCells[0].textContent)
  const pantsInseam = sizeCells[0].querySelector('small.roster-inseam')
  assert.ok(pantsInseam)
  assert.strictEqual(pantsInseam.textContent, '76cm')
  assert.ok(!pantsInseam.textContent.includes('股下'))
  assert.strictEqual(sizeCells[0].querySelectorAll('.roster-inseam').length, 1)
  assert.strictEqual(sizeCells[1].textContent, 'M(2)')
  assert.ok(!sizeCells[1].querySelector('.roster-inseam'))
  assert.strictEqual(sizeCells[2].textContent, 'F')
  assert.ok(!sizeCells[2].querySelector('.roster-inseam'))
  assert.strictEqual(row.querySelectorAll('.roster-inseam').length, 1)
  assert.ok(!$('#wearers-roster-rows').textContent.includes('股下'))
  assert.ok(!row.querySelector('.roster-wash'))
  assert.ok(!$('#wearers-roster-rows').textContent.includes('3 / 5'))
  assert.ok(!APP.includes('rosterWashHtml'))
  assert.ok(!APP.includes('roster-wash'))
  assert.ok(!APP.includes("'股下 ' + esc(formatted)"))

  const other = document.querySelector('[data-roster-wearer="8"]')
  assert.ok(!other.querySelector('td.roster-name').textContent.includes('股下'))
  assert.ok(!other.querySelector('.roster-inseam'))
  const otherSizes = [...other.querySelectorAll('td.roster-size-col')]
  assert.strictEqual(otherSizes[0].textContent, 'M')
  assert.ok(!other.querySelector('.roster-wash'))
  assert.strictEqual(otherSizes[1].textContent, '')
  assert.strictEqual(otherSizes[2].textContent, '')

  pantsLink.click()
  await settle()
  assert.strictEqual($('#wearer-roster-dialog').open, false)

  row.click()
  await settle()
  assert.strictEqual($('#wearer-roster-dialog').open, true)
  const dialogHeads = [...document.querySelectorAll('#wearer-roster-dialog-loans thead th')].map((th) => th.textContent)
  assert.ok(dialogHeads.includes('洗濯回数'), dialogHeads.join(','))
  assert.ok(dialogHeads.includes('股下'), dialogHeads.join(','))
  const dialogRows = [...document.querySelectorAll('#wearer-roster-dialog-loans tbody tr')]
  assert.strictEqual(dialogRows.length, 1)
  const washIndex = dialogHeads.indexOf('洗濯回数')
  const inseamIndex = dialogHeads.indexOf('股下')
  assert.strictEqual(dialogRows[0].children[washIndex].textContent, '7')
  assert.strictEqual(dialogRows[0].children[inseamIndex].textContent, '76cm')
  assert.ok($('#wearer-roster-dialog-loans').textContent.includes('BC-IN'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
