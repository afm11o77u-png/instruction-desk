'use strict'
/**
 * 着用者一覧とバーコード発行の契約枚数差の目印（jsdom・ダミー応答のみ）。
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
  { id: 2, code: 'P2', name: '作業白衣', color: '白', sizes: ['M'] },
]
const handles = [
  { id: 10, customer_id: 1, product_id: 1, embroidery: '' },
  { id: 11, customer_id: 1, product_id: 2, embroidery: '' },
]
const wearers = [
  {
    id: 7, customer_id: 1, name: '多い太郎', employee_code: 'E1', staff_code: '', kana: '',
    department: '営業部', status: '在籍', site_id: 'site-a', notes: '',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1], loan_count: 3, version: 1, qty_over: true, qty_under: false,
    qty_marks: [{ key: 'h:10', name: '作業ズボン', mark: 'over' }],
  },
  {
    id: 8, customer_id: 1, name: '少ない花子', employee_code: 'E2', staff_code: '', kana: '',
    department: '営業部', status: '在籍', site_id: 'site-a', notes: '',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1], loan_count: 1, version: 1, qty_over: false, qty_under: true,
    qty_marks: [
      { key: 'h:10', name: '作業ズボン', mark: 'under' },
      { key: 'h:11', name: '作業白衣', mark: 'under' },
    ],
  },
  {
    id: 9, customer_id: 1, name: '一致次郎', employee_code: 'E3', staff_code: '', kana: '',
    department: '営業部', status: '在籍', site_id: 'site-a', notes: '',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1], loan_count: 2, version: 1, qty_over: false, qty_under: false,
    qty_marks: [],
  },
]
const rosterPayload = {
  rows: [
    {
      id: 7, staff_code: '', employee_code: 'E1', name: '多い太郎', kana: '', status: '在籍',
      site_id: 'site-a', department: '営業部', notes: '',
      contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
      unreturned_count: 0,
      items: [{ key: 'h:10', name: '作業ズボン', sizes: [{ size: 'M', count: 3 }], count: 3, size_label: 'M(3)' }],
      qty_over: true, qty_under: false,
      qty_marks: [{ key: 'h:10', name: '作業ズボン', mark: 'over' }],
    },
    {
      id: 8, staff_code: '', employee_code: 'E2', name: '少ない花子', kana: '', status: '在籍',
      site_id: 'site-a', department: '営業部', notes: '',
      contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
      unreturned_count: 1,
      items: [{ key: 'h:10', name: '作業ズボン', sizes: [{ size: 'M', count: 1 }], count: 1, size_label: 'M' }],
      qty_over: false, qty_under: true,
      qty_marks: [
        { key: 'h:10', name: '作業ズボン', mark: 'under' },
        { key: 'h:11', name: '作業白衣', mark: 'under' },
      ],
    },
    {
      id: 9, staff_code: '', employee_code: 'E3', name: '一致次郎', kana: '', status: '在籍',
      site_id: 'site-a', department: '営業部', notes: '',
      contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
      unreturned_count: 0,
      items: [{ key: 'h:10', name: '作業ズボン', sizes: [{ size: 'M', count: 2 }], count: 2, size_label: 'M(2)' }],
      qty_over: false, qty_under: false, qty_marks: [],
    },
  ],
  total: 3,
  products: [{ key: 'h:10', name: '作業ズボン', code: 'P1' }],
  departments: ['営業部'],
  department_unassigned_count: 0,
  site_counts: { sites: [{ site_id: 'site-a', active: 3 }], unassigned: 0 },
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
          customers, products, handles, sites, presets: [], common_contracts: [],
          sharedContracts: true, canWrite: true, canImport: false, user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      return { ok: true, json: async () => rosterPayload }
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
            rows: wearers, total: wearers.length, page: 1, pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 3 }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'loans') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261229_roster_dialog_product_name'))
  assert.ok(CSS.includes('.qty-mark-over'))
  assert.ok(CSS.includes('.qty-mark-under'))
  assert.ok(!APP.includes('qty_flag'))

  const roster = await boot('/rental/wearers?customer_id=1')
  assert.strictEqual(roster.$('#error').textContent, '', roster.$('#error').textContent)
  const overRow = roster.document.querySelector('[data-roster-wearer="7"]')
  const underRow = roster.document.querySelector('[data-roster-wearer="8"]')
  const matchRow = roster.document.querySelector('[data-roster-wearer="9"]')
  const overCount = overRow.querySelector('td.roster-count')
  const underCount = underRow.querySelector('td.roster-count')
  const matchCount = matchRow.querySelector('td.roster-count')
  assert.ok(overCount.querySelector('.qty-mark-over'))
  assert.strictEqual(overCount.querySelector('.qty-mark-over').textContent, '多い')
  assert.ok(!overCount.querySelector('.qty-mark-under'))
  assert.ok(underCount.querySelector('.qty-mark-under'))
  assert.strictEqual(underCount.querySelector('.qty-mark-under').textContent, '少ない')
  assert.ok(!underCount.querySelector('.qty-mark-over'))
  assert.ok(!matchCount.querySelector('.qty-mark'))
  assert.ok(!matchRow.textContent.includes('多い'))
  assert.ok(!matchRow.textContent.includes('少ない'))
  const extra = underRow.querySelector('.roster-qty-extra')
  assert.ok(extra)
  assert.ok(extra.textContent.includes('作業白衣'))
  assert.ok(extra.querySelector('.qty-mark-under'))
  assert.ok(!roster.document.querySelector('#wearers-roster-head').textContent.includes('作業白衣'))

  const uniforms = await boot('/rental/uniforms?customer_id=1')
  assert.strictEqual(uniforms.$('#error').textContent, '', uniforms.$('#error').textContent)
  const overWearer = uniforms.document.querySelector('[data-select-wearer="7"]')
  const underWearer = uniforms.document.querySelector('[data-select-wearer="8"]')
  const matchWearer = uniforms.document.querySelector('[data-select-wearer="9"]')
  assert.ok(overWearer.querySelector('.qty-mark-over'))
  assert.ok(!overWearer.querySelector('.qty-mark-under'))
  assert.ok(underWearer.querySelector('.qty-mark-under'))
  assert.ok(!underWearer.querySelector('.qty-mark-over'))
  assert.ok(!matchWearer.querySelector('.qty-mark'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
