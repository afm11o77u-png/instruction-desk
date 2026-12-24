'use strict'
/**
 * 着用者クリック時に一覧の本人情報を使い、制服一覧だけを取る（jsdom・ダミー応答のみ）。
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
  joined_date: '2024-04-01',
  service_start_date: '2024-04-15',
  left_date: '',
  size_notes: '白衣M',
  name_label: 'ダミー太郎',
  barcode_color: '青',
  name_color: '黒',
  effective_barcode_color: '青',
  effective_barcode_color_source: '個人',
  effective_name_color: '黒',
  effective_name_color_source: '個人',
  contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
  contract_ids: [1],
  loan_count: 1,
  version: 1,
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
      return {
        ok: true,
        json: async () => ({
          rows: [rosterRow],
          total: 1,
          products: [],
          departments: ['営業部'],
          department_unassigned_count: 0,
          site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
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
        state.wearerStarts.push(Date.now())
        state.inflight += 1
        state.maxInflight = Math.max(state.maxInflight, state.inflight)
        if (state.detailDelayMs) await sleep(state.detailDelayMs)
        state.inflight -= 1
        const row = String(wearer.id) === String(q.get('id')) ? wearer : null
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        const query = String(q.get('q') || '')
        const rows = query && !wearer.name.includes(query) && !String(wearer.employee_code).includes(query) ? [] : [wearer]
        return {
          ok: true,
          json: async () => ({
            rows,
            total: rows.length,
            page: 1,
            pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
            departments: ['営業部'],
            department_unassigned_count: 0,
          }),
        }
      }
      if (entity === 'loans' && q.get('wearer_id')) {
        state.loanStarts.push(Date.now())
        state.inflight += 1
        state.maxInflight = Math.max(state.maxInflight, state.inflight)
        if (state.loanDelayMs) await sleep(state.loanDelayMs)
        state.inflight -= 1
        const rows = String(q.get('wearer_id')) === '7' ? loans : []
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 500 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, extra = {}) {
  const state = {
    calls: [],
    wearerStarts: [],
    loanStarts: [],
    inflight: 0,
    maxInflight: 0,
    loanDelayMs: extra.loanDelayMs || 0,
    detailDelayMs: extra.detailDelayMs || 0,
  }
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

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261225_issue_new_contract_products'))

  const uniforms = await boot('/rental/uniforms?customer_id=1', { loanDelayMs: 80 })
  assert.strictEqual(wearerIdCalls(uniforms.state), 0, '起動時に着用者1人分を先読みしない')
  assert.strictEqual(loanCalls(uniforms.state), 0, '起動時に制服一覧を先読みしない')

  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  assert.strictEqual(uniforms.$('#uniforms-wearer-title').textContent, 'ダミー太郎（E1）')
  const meta = uniforms.$('#uniforms-wearer-meta').textContent
  assert.ok(meta.includes('夏契約'), meta)
  assert.ok(meta.includes('バーコード色 青（個人）'), meta)
  assert.ok(meta.includes('ネーム色 黒（個人）'), meta)
  assert.ok(uniforms.$('#uniforms-active').textContent.includes('読み込み中...'), uniforms.$('#uniforms-active').textContent)
  await settle()
  assert.ok(uniforms.$('#uniforms-active').textContent.includes('BC-TARO'))
  assert.strictEqual(wearerIdCalls(uniforms.state), 0, '一覧の行があるときは本人情報を再取得しない')
  assert.strictEqual(loanCalls(uniforms.state), 1, '制服一覧だけを取る')
  assert.strictEqual(uniforms.$('#uniforms-wearer-title').textContent, 'ダミー太郎（E1）')
  const metaAfter = uniforms.$('#uniforms-wearer-meta').textContent
  assert.ok(metaAfter.includes('夏契約'), metaAfter)
  assert.ok(metaAfter.includes('バーコード色 青（個人）'), metaAfter)
  assert.ok(metaAfter.includes('ネーム色 黒（個人）'), metaAfter)

  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  assert.strictEqual(wearerIdCalls(uniforms.state), 0, '2回目も本人情報を取りに行かない')
  assert.strictEqual(loanCalls(uniforms.state), 1, '2回目はサーバーへ取りに行かない')
  assert.ok(uniforms.$('#uniforms-active').textContent.includes('BC-TARO'))

  const roster = await boot('/rental/wearers?customer_id=1', { loanDelayMs: 80 })
  assert.strictEqual(wearerIdCalls(roster.state), 0, '着用者一覧の起動時も1人分を先読みしない')
  assert.strictEqual(loanCalls(roster.state), 0, '着用者一覧の起動時も制服一覧を先読みしない')
  roster.document.querySelector('[data-roster-wearer="7"]').click()
  assert.strictEqual(roster.$('#wearer-roster-dialog-title').textContent, 'ダミー太郎')
  assert.ok(roster.$('#wearer-roster-dialog-loans').textContent.includes('読み込み中...'))
  await settle()
  assert.strictEqual(roster.$('#wearer-roster-dialog-title').textContent, 'ダミー太郎')
  assert.ok(roster.$('#wearer-roster-dialog-loans').textContent.includes('BC-TARO'))
  assert.strictEqual(wearerIdCalls(roster.state), 0, '着用者一覧の行クリックでは本人情報を再取得しない')
  assert.strictEqual(loanCalls(roster.state), 1, '着用者一覧でも制服一覧だけを取る')

  roster.$('#wearer-roster-dialog-close').click()
  roster.document.querySelector('[data-roster-wearer="7"]').click()
  await settle()
  assert.strictEqual(loanCalls(roster.state), 1, '着用者一覧の2回目もサーバーへ取りに行かない')
  assert.strictEqual(wearerIdCalls(roster.state), 0)

  roster.$('#wearer-roster-dialog-close').click()
  roster.document.querySelector('[data-roster-detail="7"]').click()
  await settle()
  const detailText = roster.$('#wearer-roster-detail-body').textContent
  assert.ok(detailText.includes('ダミー太郎'), detailText)
  assert.ok(detailText.includes('ダミータロウ'), detailText)
  assert.ok(detailText.includes('S001'), detailText)
  assert.ok(detailText.includes('E1'), detailText)
  assert.ok(detailText.includes('本店'), detailText)
  assert.ok(detailText.includes('営業部'), detailText)
  assert.ok(detailText.includes('在籍'), detailText)
  assert.ok(detailText.includes('青'), detailText)
  assert.ok(detailText.includes('黒'), detailText)
  assert.ok(detailText.includes('2024-04-01'), detailText)
  assert.ok(detailText.includes('2024-04-15'), detailText)
  assert.ok(detailText.includes('白衣M'), detailText)
  assert.ok(detailText.includes('特記メモ'), detailText)
  assert.strictEqual(wearerIdCalls(roster.state), 1, '詳細は本人情報をid指定で取る')

  const parallel = await boot('/rental/uniforms?customer_id=1', { loanDelayMs: 80, detailDelayMs: 80 })
  parallel.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  parallel.state.maxInflight = 0
  parallel.state.wearerStarts = []
  parallel.state.loanStarts = []
  parallel.$('#search').value = '該当なし'
  parallel.$('#search').dispatchEvent(new parallel.window.Event('input'))
  await sleep(280)
  await settle()
  assert.ok(parallel.state.wearerStarts.length >= 1, '一覧に本人情報がないときは着用者を取る')
  assert.ok(parallel.state.loanStarts.length >= 1, '一覧に本人情報がないときは制服一覧も取る')
  assert.ok(parallel.state.maxInflight >= 2, '本人情報と制服一覧は同時に取る')
  const started = Math.max(parallel.state.wearerStarts[0], parallel.state.loanStarts[0])
  const firstStart = Math.min(parallel.state.wearerStarts[0], parallel.state.loanStarts[0])
  assert.ok(started - firstStart < 40, '2回の通信を順番に待たない')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
