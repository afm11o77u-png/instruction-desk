'use strict'
/**
 * 着用者一覧の部署ポップアップと制服一覧の商品名表示（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [
  { id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' },
  { id: 2, name: 'ダミー顧客乙', kana: 'ダミーオツ' },
  { id: 3, name: 'ダミー顧客丙', kana: 'ダミーヘイ' },
]
const sites = [
  { id: 'site-a', customer_id: 1, name: '本店' },
  { id: 'site-b', customer_id: 1, name: '札幌店' },
  { id: 'site-d', customer_id: 2, name: '函館店' },
  { id: 'site-e', customer_id: 3, name: '旭川店' },
]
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
    loan_count: 1,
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
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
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
    department: '',
    status: '在籍',
    site_id: 'site-a',
    notes: '',
    contracts: [],
    contract_ids: [],
    loan_count: 0,
    version: 1,
  },
  {
    id: 10,
    customer_id: 3,
    name: 'ダミー未設定',
    employee_code: 'E10',
    staff_code: '',
    kana: '',
    department: '',
    status: '在籍',
    site_id: 'site-e',
    notes: '',
    contracts: [],
    contract_ids: [],
    loan_count: 0,
    version: 1,
  },
]
const loans = [
  {
    id: 70,
    unit_id: 700,
    barcode: 'BC-RENT',
    asset_code: 'RU-00000700',
    customer_id: 1,
    customer_product_id: 10,
    product_id: 1,
    size: 'M',
    inseam_cm: 72,
    wash_count: 0,
    branch_no: 'B1',
    relabel_needed: true,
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
  },
]
const loanDetail = {
  ...loans[0],
  issued_snapshot: {
    wearer: { name: 'ダミー太郎', department: '営業部' },
    unit: { ownership: '自社所有' },
    contract: { name: '夏契約', service_type: 'レンタル', start_date: '2026-01-01', end_date: '' },
  },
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

function listCalls(state) {
  return state.recordCalls.filter((c) => c.entity === 'wearers' && !c.id)
}

function rosterCalls(state) {
  return state.rosterCalls
}

function optionNames(document) {
  return [...document.querySelectorAll('#wearer-department-options [data-wearer-department]')].map((el) => ({
    id: el.getAttribute('data-wearer-department'),
    name: el.textContent,
  }))
}

function filteredWearers(call) {
  let rows = wearers.filter((w) => String(w.customer_id) === String(call.customerId))
  if (call.siteId && call.siteId !== '__unassigned__') {
    rows = rows.filter((w) => String(w.site_id) === String(call.siteId))
  }
  if (call.status) rows = rows.filter((w) => w.status === call.status)
  const department = call.department
  if (department && department !== 'all') {
    if (department === '__empty__') rows = rows.filter((w) => !String(w.department || '').trim())
    else rows = rows.filter((w) => String(w.department || '').trim() === department)
  }
  return rows
}

function departmentPayload(call) {
  let rows = wearers.filter((w) => String(w.customer_id) === String(call.customerId))
  if (call.siteId && call.siteId !== '__unassigned__') {
    rows = rows.filter((w) => String(w.site_id) === String(call.siteId))
  }
  if (call.status) rows = rows.filter((w) => w.status === call.status)
  const names = [...new Set(rows.map((w) => String(w.department || '').trim()).filter(Boolean))]
  names.sort((a, b) => {
    const order = ['総務部', '営業部']
    const ai = order.indexOf(a)
    const bi = order.indexOf(b)
    if (ai === -1 && bi === -1) return a.localeCompare(b, 'ja')
    if (ai === -1) return 1
    if (bi === -1) return -1
    return ai - bi
  })
  const unassigned = rows.filter((w) => !String(w.department || '').trim()).length
  return { departments: names, department_unassigned_count: unassigned }
}

function makeFetch(state) {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push(u)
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
    if (u.startsWith('/api/rental/wearer_roster')) {
      const q = new URL(u, 'http://local').searchParams
      const call = {
        customerId: q.get('customer_id'),
        status: q.get('status'),
        siteId: q.get('site_id'),
        department: q.get('department'),
        q: q.get('q'),
      }
      state.rosterCalls.push(call)
      const extra = departmentPayload(call)
      const rows = filteredWearers(call).map((w) => ({
        ...w,
        items: [],
        unreturned_count: 0,
      }))
      return {
        ok: true,
        json: async () => ({
          rows,
          total: rows.length,
          products: [],
          site_counts: {
            sites: [{ site_id: 'site-a', active: 3 }, { site_id: 'site-b', active: 0 }],
            unassigned: 0,
          },
          ...extra,
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const call = {
        entity,
        customerId: q.get('customer_id'),
        status: q.get('status'),
        q: q.get('q'),
        siteId: q.get('site_id'),
        department: q.get('department'),
        page: q.get('page'),
        id: q.get('id'),
        wearerId: q.get('wearer_id'),
      }
      state.recordCalls.push(call)
      if (entity === 'wearers' && call.id) {
        const row = wearers.find((w) => String(w.id) === String(call.id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        const rows = filteredWearers(call)
        const extra = departmentPayload(call)
        return {
          ok: true,
          json: async () => ({
            rows,
            total: rows.length,
            page: Number(call.page || 1),
            pageSize: 50,
            site_counts: {
              sites: [{ site_id: 'site-a', active: 3 }, { site_id: 'site-b', active: 0 }],
              unassigned: 0,
            },
            ...extra,
          }),
        }
      }
      if (entity === 'loans' && call.id) {
        return { ok: true, json: async () => ({ rows: [loanDetail], total: 1, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans') {
        const rows = String(call.wearerId) === '7' ? loans : []
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search) {
  const state = { calls: [], recordCalls: [], rosterCalls: [] }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch(state)
  const applyUrl = (url) => {
    dom.reconfigure({ url: new URL(url, 'http://local').href })
  }
  window.history.replaceState = (_a, _b, url) => applyUrl(url)
  window.history.pushState = (_a, _b, url) => applyUrl(url)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261225_issue_new_contract_products'))
  assert.ok(HTML_RAW.includes('id="wearer-department-wrap"'))
  assert.ok(HTML_RAW.includes('/org-diagram-height.js?v=20261212_idcode_pick_target'))

  const ctx = await boot('/rental/uniforms?customer_id=1')
  const { $, document, state, window } = ctx
  assert.strictEqual($('#ledger').hidden, false)
  assert.strictEqual($('#wearer-department-wrap').hidden, false)
  assert.strictEqual($('#wearer-department-btn').textContent, '部署：総務部 ▾')
  const first = listCalls(state).at(-1)
  assert.strictEqual(first.department, '総務部')
  assert.strictEqual(first.siteId, 'site-a')
  assert.strictEqual(first.page, '1')
  assert.ok(listCalls(state).some((c) => c.department === 'all'))
  assert.ok(document.querySelector('[data-select-wearer="8"]'))
  assert.ok(!document.querySelector('[data-select-wearer="7"]'))
  assert.ok(!document.querySelector('[data-select-wearer="9"]'))

  $('#wearer-department-btn').click()
  document.querySelector('#wearer-department-options [data-wearer-department="all"]').click()
  await settle()
  assert.strictEqual($('#wearer-department-btn').textContent, '部署：すべて ▾')
  assert.strictEqual(listCalls(state).at(-1).department, 'all')

  document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  const activeText = $('#uniforms-active').textContent
  assert.ok(activeText.includes('作業ズボン'), activeText)
  assert.ok(activeText.includes('ラベル替え'), activeText)
  assert.ok(activeText.includes('枝番 B1'), activeText)
  assert.ok(!activeText.includes('洗濯 0'), activeText)
  assert.ok(!activeText.includes('P1 /'), activeText)
  assert.ok(!activeText.includes('/ 紺 /'), activeText)
  assert.ok(!activeText.includes('加工なし'), activeText)
  const productCell = $('#uniforms-active tbody tr td.wrap')
  assert.ok(productCell)
  assert.ok(productCell.childNodes[0].textContent === '作業ズボン', productCell.textContent)

  $('#uniforms-active [data-detail-loan="70"]').click()
  await settle()
  const detail = $('#detail-body').textContent
  assert.ok(detail.includes('P1 / 作業ズボン / 紺 / 加工なし'), detail)
  $('#detail-close').click()
  await settle()

  $('#search').value = 'ダミー'
  $('#search').dispatchEvent(new window.Event('input', { bubbles: true }))
  await settle()
  await new Promise((r) => setTimeout(r, 300))
  await settle()
  assert.strictEqual($('#wearer-department-btn').textContent, '部署：すべて ▾')
  assert.strictEqual(listCalls(state).at(-1).department, 'all')
  $('#search').value = ''
  $('#search').dispatchEvent(new window.Event('input', { bubbles: true }))
  await settle()
  await new Promise((r) => setTimeout(r, 300))
  await settle()
  assert.strictEqual($('#wearer-department-btn').textContent, '部署：すべて ▾')

  document.querySelector('.rental-menu [data-tab="wearers_roster"]').click()
  await settle()
  assert.strictEqual($('#wearer-department-btn').textContent, '部署：すべて ▾')
  assert.strictEqual(rosterCalls(state).at(-1).department, 'all')
  document.querySelector('.rental-menu [data-tab="uniforms"]').click()
  await settle()
  assert.strictEqual($('#wearer-department-btn').textContent, '部署：すべて ▾')
  assert.strictEqual(listCalls(state).at(-1).department, 'all')

  document.querySelector('[data-select-wearer="7"]').click()
  await settle()

  $('#wearer-department-btn').click()
  assert.strictEqual($('#wearer-department-pop').hidden, false)
  assert.deepStrictEqual(optionNames(document), [
    { id: '総務部', name: '総務部' },
    { id: '営業部', name: '営業部' },
    { id: '__empty__', name: '未設定' },
    { id: 'all', name: 'すべて' },
  ])
  $('#wearer-department-search').value = '総'
  $('#wearer-department-search').dispatchEvent(new window.Event('input', { bubbles: true }))
  assert.deepStrictEqual(optionNames(document), [{ id: '総務部', name: '総務部' }])
  document.querySelector('#wearer-department-options [data-wearer-department="総務部"]').click()
  await settle()
  const switched = listCalls(state).at(-1)
  assert.strictEqual(switched.department, '総務部')
  assert.strictEqual(switched.page, '1')
  assert.strictEqual($('#wearer-department-pop').hidden, true)
  assert.strictEqual($('#wearer-department-btn').textContent, '部署：総務部 ▾')
  assert.ok(!document.querySelector('[data-select-wearer="7"]'))
  assert.ok(document.querySelector('[data-select-wearer="8"]'))
  assert.strictEqual($('#uniforms-wearer-title').textContent, '着用者を選ぶと、使っている制服が表示されます')

  $('#wearer-department-btn').click()
  assert.deepStrictEqual(optionNames(document).map((x) => x.name), ['総務部', '営業部', '未設定', 'すべて'])
  document.querySelector('#wearer-department-options [data-wearer-department="__empty__"]').click()
  await settle()
  assert.strictEqual(listCalls(state).at(-1).department, '__empty__')
  assert.strictEqual($('#wearer-department-btn').textContent, '部署：未設定 ▾')
  assert.ok(document.querySelector('[data-select-wearer="9"]'))

  document.body.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
  $('#wearer-department-btn').click()
  assert.strictEqual($('#wearer-department-pop').hidden, false)
  document.body.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
  assert.strictEqual($('#wearer-department-pop').hidden, true)
  $('#wearer-department-btn').click()
  document.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
  assert.strictEqual($('#wearer-department-pop').hidden, true)

  $('#wearer-site-btn').click()
  assert.strictEqual($('#wearer-site-pop').hidden, false)
  $('#wearer-department-btn').click()
  assert.strictEqual($('#wearer-site-pop').hidden, true)
  assert.strictEqual($('#wearer-department-pop').hidden, false)
  $('#wearer-site-btn').click()
  assert.strictEqual($('#wearer-department-pop').hidden, true)
  assert.strictEqual($('#wearer-site-pop').hidden, false)
  document.querySelector('#wearer-site-options [data-wearer-site="site-b"]').click()
  await settle()
  assert.strictEqual($('#wearer-department-btn').textContent, '部署：すべて ▾')
  assert.strictEqual(listCalls(state).at(-1).department, 'all')
  assert.strictEqual(listCalls(state).at(-1).siteId, 'site-b')

  $('#menu-customer-name').click()
  document.querySelector('[data-list-customer="2"]').click()
  await settle()
  assert.strictEqual($('#wearer-department-btn').textContent, '部署：すべて ▾')
  assert.strictEqual(listCalls(state).at(-1).customerId, '2')
  assert.strictEqual(listCalls(state).at(-1).department, 'all')

  const home = await boot('/rental?customer_id=1')
  assert.strictEqual(home.$('#wearer-department-wrap').hidden, true)
  assert.ok(!listCalls(home.state).length)

  const roster = await boot('/rental/wearers?customer_id=1')
  assert.strictEqual(roster.$('#wearer-department-btn').textContent, '部署：総務部 ▾')
  assert.strictEqual(rosterCalls(roster.state).at(-1).department, '総務部')
  assert.ok(roster.document.querySelector('[data-roster-wearer="8"]'))
  assert.ok(!roster.document.querySelector('[data-roster-wearer="7"]'))
  roster.$('#wearer-department-btn').click()
  assert.deepStrictEqual(optionNames(roster.document).map((x) => x.name), ['総務部', '営業部', '未設定', 'すべて'])

  const unassignedOnly = await boot('/rental/uniforms?customer_id=3')
  assert.strictEqual(unassignedOnly.$('#wearer-department-btn').textContent, '部署：未設定 ▾')
  assert.strictEqual(listCalls(unassignedOnly.state).at(-1).department, '__empty__')
  assert.ok(unassignedOnly.document.querySelector('[data-select-wearer="10"]'))

  const emptyCustomer = await boot('/rental/uniforms?customer_id=2')
  assert.strictEqual(emptyCustomer.$('#wearer-department-btn').textContent, '部署：すべて ▾')
  assert.strictEqual(listCalls(emptyCustomer.state).at(-1).department, 'all')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
