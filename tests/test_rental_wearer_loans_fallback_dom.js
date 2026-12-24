'use strict'
/**
 * 一覧にいない着用者のフォールバックで loans を配列にする（jsdom・ダミー応答のみ）。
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
  notes: '特記メモ',
  size_notes: '白衣M',
  name_label: 'ダミー太郎',
  effective_barcode_color: '青',
  effective_barcode_color_source: '個人',
  effective_name_color: '黒',
  effective_name_color_source: '個人',
  contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
  contract_ids: [1],
  loan_count: 1,
  version: 1,
}
const otherWearer = {
  ...wearer,
  id: 8,
  name: 'ダミー花子',
  employee_code: 'E2',
  staff_code: 'S002',
  kana: 'ダミーハナコ',
}
const rosterRow = {
  id: 7,
  staff_code: 'S001',
  employee_code: 'E1',
  name: 'ダミー太郎',
  kana: 'ダミータロウ',
  status: '在籍',
  site_id: 'site-a',
  department: '営業部',
  notes: '特記メモ',
  contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
  unreturned_count: 0,
  items: [],
}
const loans = [{
  id: 70,
  unit_id: 700,
  barcode: 'BC-TARO',
  asset_code: 'RU-00000700',
  customer_id: 1,
  customer_product_id: 10,
  product_id: 1,
  size: 'M',
  inseam_cm: null,
  wash_count: 0,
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
  version: 1,
}]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 25; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function recordQuery(url) {
  return new URL(url, 'http://local').searchParams
}

function wearerIdCalls(state) {
  return state.calls.filter((u) => {
    if (!u.includes('/api/rental/records?')) return false
    const q = recordQuery(u)
    return q.get('entity') === 'wearers' && q.get('id')
  }).length
}

function loanCalls(state) {
  return state.calls.filter((u) => {
    if (!u.includes('/api/rental/records?')) return false
    const q = recordQuery(u)
    return q.get('entity') === 'loans' && q.get('wearer_id')
  }).length
}

function listedWearers(q) {
  const query = String(q.get('q') || '')
  const status = String(q.get('status') || '')
  const page = Number(q.get('page') || 1)
  if (query && !wearer.name.includes(query) && !String(wearer.employee_code).includes(query)) return []
  if (status && status !== wearer.status) return []
  if (page > 1) return [otherWearer]
  return [wearer]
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
      const query = String(q.get('q') || '')
      const rows = query && !rosterRow.name.includes(query) && !String(rosterRow.employee_code).includes(query)
        ? []
        : [rosterRow]
      return {
        ok: true,
        json: async () => ({
          rows,
          total: rows.length,
          products: [],
          departments: ['営業部'],
          department_unassigned_count: 0,
          site_counts: { sites: [{ site_id: 'site-a', active: rows.length }], unassigned: 0 },
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      if (entity === 'idcode_skipped') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 0 }) }
      }
      if (entity === 'wearers' && q.get('id')) {
        const id = String(q.get('id'))
        const row = id === '7' ? wearer : id === '8' ? otherWearer : null
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        const rows = listedWearers(q)
        const page = Number(q.get('page') || 1)
        const filtered = String(q.get('q') || '') || (q.get('status') && q.get('status') !== wearer.status)
        return {
          ok: true,
          json: async () => ({
            rows,
            total: filtered ? rows.length : 51,
            page,
            pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
            departments: ['営業部'],
            department_unassigned_count: 0,
          }),
        }
      }
      if (entity === 'loans' && q.get('wearer_id')) {
        const rows = String(q.get('wearer_id')) === '7' ? loans : []
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 500 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search) {
  const state = { calls: [] }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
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
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

function assertNoWearerViewError(view, label) {
  const err = view.$('#error')
  const text = err ? String(err.textContent || '') : ''
  assert.ok(!text.includes('activeLoans.map is not a function'), label + ': ' + text)
  assert.ok(!text.includes('is not a function'), label + ': ' + text)
  assert.ok(!err || err.hidden || !text, label + ': ' + text)
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261225_issue_new_contract_products'))
  assert.ok(APP.includes('const view = { wearer, loans: loans.rows || [], complete: true };'))
  assert.ok(APP.includes('loans: await fetchWearerLoans(wearerId)'))

  const listed = await boot('/rental/uniforms?customer_id=1')
  listed.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  assert.strictEqual(wearerIdCalls(listed.state), 0, '一覧にいる着用者は本人情報を再取得しない')
  assert.strictEqual(loanCalls(listed.state), 1, '一覧にいる着用者は制服一覧だけを取る')
  assert.ok(listed.$('#uniforms-active').textContent.includes('BC-TARO'))
  assert.strictEqual(listed.$('#uniforms-wearer-title').textContent, 'ダミー太郎（E1）')
  assertNoWearerViewError(listed, '一覧クリック')

  const searched = await boot('/rental/uniforms?customer_id=1')
  searched.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  searched.$('#search').value = '該当なし'
  searched.$('#search').dispatchEvent(new searched.window.Event('input'))
  await sleep(280)
  await settle()
  assert.ok(!searched.document.querySelector('[data-select-wearer="7"]'), '検索後は左側一覧から外れる')
  assert.ok(wearerIdCalls(searched.state) >= 1, '一覧にいない着用者は本人情報を取る')
  assertNoWearerViewError(searched, '検索後')
  assert.strictEqual(searched.$('#uniforms-wearer-title').textContent, 'ダミー太郎（E1）')
  assert.ok(searched.$('#uniforms-active').textContent.includes('BC-TARO'), searched.$('#uniforms-active').textContent)

  const paged = await boot('/rental/uniforms?customer_id=1')
  paged.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  assert.strictEqual(paged.$('#next').disabled, false)
  paged.$('#next').click()
  await settle()
  assert.ok(!paged.document.querySelector('[data-select-wearer="7"]'), 'ページ送り後は左側一覧から外れる')
  assert.ok(paged.document.querySelector('[data-select-wearer="8"]'))
  assertNoWearerViewError(paged, 'ページ送り後')
  assert.strictEqual(paged.$('#uniforms-wearer-title').textContent, 'ダミー太郎（E1）')
  assert.ok(paged.$('#uniforms-active').textContent.includes('BC-TARO'), paged.$('#uniforms-active').textContent)

  const filtered = await boot('/rental/uniforms?customer_id=1')
  filtered.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  filtered.$('#status').value = '退職'
  filtered.$('#status').dispatchEvent(new filtered.window.Event('change'))
  await settle()
  assert.ok(!filtered.document.querySelector('[data-select-wearer="7"]'), '状態の絞り込み後は左側一覧から外れる')
  assertNoWearerViewError(filtered, '状態絞り込み後')
  assert.strictEqual(filtered.$('#uniforms-wearer-title').textContent, 'ダミー太郎（E1）')
  assert.ok(filtered.$('#uniforms-active').textContent.includes('BC-TARO'), filtered.$('#uniforms-active').textContent)

  const roster = await boot('/rental/wearers?customer_id=1')
  roster.$('#search').value = '該当なし'
  roster.$('#search').dispatchEvent(new roster.window.Event('input'))
  await sleep(280)
  await settle()
  assert.ok(!roster.document.querySelector('[data-roster-wearer="7"]'), '着用者一覧からも外れる')
  const body = roster.$('#wearers-roster-rows')
  body.innerHTML = '<tr data-roster-wearer="7" tabindex="0"><td>ダミー太郎</td></tr>'
  roster.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  assert.ok(wearerIdCalls(roster.state) >= 1, '一覧の行にいない着用者は本人情報を取る')
  assertNoWearerViewError(roster, '着用者一覧ダイアログ')
  assert.strictEqual(roster.$('#wearer-roster-dialog').open, true)
  assert.strictEqual(roster.$('#wearer-roster-dialog-title').textContent, 'ダミー太郎')
  assert.ok(roster.$('#wearer-roster-dialog-loans').textContent.includes('BC-TARO'), roster.$('#wearer-roster-dialog-loans').textContent)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
