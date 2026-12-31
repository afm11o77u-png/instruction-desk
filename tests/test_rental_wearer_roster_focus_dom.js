'use strict'
/**
 * 着用者一覧の行フォーカス枠（jsdom・ダミー応答のみ）。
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
const products = [{ id: 1, code: 'P1', name: '作業ズボン', color: '紺', sizes: ['M'] }]
const handles = [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }]
const wearer = {
  id: 7,
  customer_id: 1,
  name: 'ダミー太郎',
  employee_code: 'E1',
  staff_code: 'S001',
  kana: 'ダミータロウ',
  department: '営業部',
  status: '在籍',
  site_id: 'site-a',
  notes: '',
  contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
  contract_ids: [1],
  loan_count: 0,
  version: 1,
}
const rosterRow = {
  id: 7,
  name: 'ダミー太郎',
  kana: 'ダミータロウ',
  department: '営業部',
  status: '在籍',
  site_id: 'site-a',
  site_name: '本店',
  unreturned_count: 0,
  contracts: wearer.contracts,
  items: [{ key: '10', size_label: 'M', count: 1 }],
}

function settle() {
  return new Promise((resolve) => setTimeout(resolve, 20))
}

function makeFetch() {
  return async (url) => {
    const u = String(url)
    if (u === '/api/session') {
      return { ok: true, json: async () => ({ user: { id: 1, name: '管理者', role: 'owner', rental_role: 'owner' } }) }
    }
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers, sites, products, handles, presets: [],
          common_contracts: [],
          sharedContracts: true,
          canWrite: true,
          canImport: false,
          productDisplay: {},
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/wearer_roster.xlsx')) {
      return {
        ok: true,
        blob: async () => ({ type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }),
        json: async () => ({}),
      }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      return {
        ok: true,
        json: async () => ({
          rows: [rosterRow],
          total: 1,
          products: [{ key: '10', customer_product_id: 10, product_id: 1, code: 'P1', name: '作業ズボン', color: '紺', display_name: '作業ズボン' }],
          departments: ['営業部'],
          department_unassigned_count: 0,
          site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
        }),
      }
    }
    if (u.startsWith('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      if (entity === 'wearers') {
        return {
          ok: true,
          json: async () => ({
            rows: [wearer],
            total: 1,
            page: 1,
            pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
            departments: ['営業部'],
            department_unassigned_count: 0,
          }),
        }
      }
      if (entity === 'loans') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 500 }) }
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
  window.URL.createObjectURL = () => 'blob:dummy'
  window.URL.revokeObjectURL = () => {}
  const style = window.document.createElement('style')
  style.textContent = CSS
  window.document.head.appendChild(style)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261231_data_view_fee_customers'))
  assert.ok(!CSS.includes('#wearers-roster-rows tr[data-roster-wearer]:focus{outline:2px solid #287050'))
  assert.ok(CSS.includes('#wearers-roster-rows tr[data-roster-wearer]:focus td{box-shadow:inset 0 2px 0 #287050,inset 0 -2px 0 #287050}'))
  assert.ok(CSS.includes('#wearers-roster-rows tr[data-roster-wearer]:hover td{background:#e7f3ea}'))
  assert.ok(CSS.includes('box-shadow:-4px 0 8px -4px rgba(0,0,0,.12)'))
  assert.ok(CSS.includes('#rows tr[data-select-wearer]:focus{outline:2px solid #287050;outline-offset:-2px}'))

  const roster = await boot('/rental/wearers?customer_id=1')
  const { document, window } = roster
  assert.strictEqual(roster.$('#error').textContent, '', roster.$('#error').textContent)
  const row = document.querySelector('[data-roster-wearer="7"]')
  assert.ok(row)
  assert.strictEqual(row.getAttribute('tabindex'), '0')
  const cells = [...row.querySelectorAll('td')]
  assert.ok(cells.length >= 2)
  assert.ok(cells[0].classList.contains('check-cell'))
  assert.ok(row.querySelector('td.roster-name'))
  assert.ok(cells[cells.length - 1].classList.contains('roster-actions'))

  row.click()
  await settle()
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, true)
  roster.$('#wearer-roster-dialog-close').click()
  await settle()

  row.focus()
  assert.strictEqual(document.activeElement, row)
  assert.ok(row.matches(':focus'))
  assert.ok(row.matches('tr[data-roster-wearer]:focus'))

  const firstShadow = window.getComputedStyle(cells[0]).boxShadow
  const lastShadow = window.getComputedStyle(cells[cells.length - 1]).boxShadow
  if (firstShadow && firstShadow !== 'none') {
    assert.ok(firstShadow.includes('inset') || firstShadow.includes('#287050') || firstShadow.includes('rgb(40, 112, 80)'), firstShadow)
  }
  if (lastShadow && lastShadow !== 'none') {
    assert.ok(
      lastShadow.includes('-4px') || lastShadow.includes('rgba(0, 0, 0, 0.12)') || lastShadow.includes('inset'),
      lastShadow,
    )
  }

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
