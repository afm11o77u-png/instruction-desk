'use strict'
/**
 * 概要カードの内訳ポップアップ（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HEIGHT = fs.readFileSync(path.join(ROOT, 'org-diagram-height.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [{ id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' }]
const wearer = {
  id: 21,
  customer_id: 1,
  name: '退職花子',
  employee_code: 'H2',
  staff_code: 'S002',
  kana: '',
  department: '管理',
  status: '退職',
  site_id: 's1',
  notes: '',
  left_date: '2026-11-20',
  contracts: [],
  contract_ids: [],
  version: 1,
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

function companySummary() {
  return {
    sites: 2, active_wearers: 1, units: 3, loaned: 2, assigned: 0, in_use: 2,
    in_use_by_service: [
      { service_type: 'レンタル', count: 2 },
      { service_type: 'リース', count: 0 },
      { service_type: 'CL', count: 0 },
    ],
    return_pending: 1, off_master_size: 2,
  }
}

function siteSummary(siteId) {
  return {
    s1: {
      departments: 2, sites: 2, active_wearers: 1, units: 2, loaned: 2, assigned: 0, in_use: 2,
      in_use_by_service: [
        { service_type: 'レンタル', count: 2 },
        { service_type: 'リース', count: 0 },
        { service_type: 'CL', count: 0 },
      ],
      return_pending: 1, off_master_size: 1, site_id: 's1', site_name: '本店',
    },
    s2: {
      departments: 1, sites: 1, active_wearers: 0, units: 0, loaned: 0, assigned: 0, in_use: 0,
      in_use_by_service: [
        { service_type: 'レンタル', count: 0 },
        { service_type: 'リース', count: 0 },
        { service_type: 'CL', count: 0 },
      ],
      return_pending: 0, off_master_size: 0, site_id: 's2', site_name: '札幌店',
    },
  }[siteId]
}

function alertRows(kind, siteId) {
  if (kind === 'return_pending') {
    if (siteId === 's2') return []
    return [{
      unit_id: 2, barcode: 'R2', size: 'LL', customer_product_id: 10, product_id: 1,
      custom_item_key: '', custom_item_name: '', wearer_id: 21, wearer_name: '退職花子',
      staff_code: 'S002', employee_code: 'H2', department: '管理', site_id: 's1',
      left_date: '2026-11-20',
    }]
  }
  if (siteId === 's2') return []
  const issued = {
    unit_id: 2, barcode: 'R2', size: 'LL', customer_product_id: 10, product_id: 1,
    custom_item_key: '', custom_item_name: '', wearer_id: 21, wearer_name: '退職花子',
    staff_code: 'S002', employee_code: 'H2', department: '管理', site_id: 's1',
    left_date: '2026-11-20',
  }
  if (siteId === 's1') return [issued]
  return [
    issued,
    {
      unit_id: 9, barcode: 'OFF-STOCK', size: 'LL', customer_product_id: 10, product_id: 1,
      custom_item_key: '', custom_item_name: '', wearer_id: null, wearer_name: '',
      staff_code: '', employee_code: '', department: '', site_id: '', left_date: '',
    },
  ]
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
          products: [{ id: 1, code: 'A01', name: '白衣', color: '白', sizes: ['M', 'L'] }],
          handles: [{ id: 10, customer_id: 1, product_id: 1, embroidery: '' }],
          sites: [
            { id: 's1', customer_id: 1, name: '本店' },
            { id: 's2', customer_id: 1, name: '札幌店' },
          ],
          presets: [],
          common_contracts: [],
          contract_masters: [],
          sharedContracts: true,
          canWrite: true,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/organization?')) {
      return {
        ok: true,
        json: async () => ({
          customer_id: 1,
          nodes: [
            { id: 'c1', parent_id: null, kind: 'company', name: 'ダミー顧客甲', direct_group_name: '直轄' },
            { id: 's1', parent_id: 'c1', kind: 'site', name: '本店' },
            { id: 's2', parent_id: 'c1', kind: 'site', name: '札幌店' },
          ],
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      if (entity === 'summary') {
        const siteId = q.get('site_id')
        return { ok: true, json: async () => (siteId ? siteSummary(siteId) : companySummary()) }
      }
      if (entity === 'summary_units') {
        const kind = q.get('kind')
        const siteId = q.get('site_id')
        state.alertCalls.push({ kind, siteId, categoryId: q.get('category_id'), customerId: q.get('customer_id') })
        const rows = alertRows(kind, siteId)
        return { ok: true, json: async () => ({ kind, rows, total: rows.length }) }
      }
      if (entity === 'wearers' && q.get('id')) {
        return { ok: true, json: async () => ({ rows: [wearer], total: 1, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 500 }) }
      }
      if (entity === 'customer_counts') {
        return { ok: true, json: async () => ({ rows: [{ customer_id: 1, contracts: 1, wearers: 2, units: 3, loaned: 2, assigned: 0, return_pending: 1 }] }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot() {
  const state = { calls: [], alertCalls: [] }
  const dom = new JSDOM(HTML, { url: 'http://local/rental?customer_id=1&tab=home', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch(state)
  new window.Function(HEIGHT).call(window)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

function statCard(document, label) {
  return [...document.querySelectorAll('#summary .stat')].find((el) => el.querySelector('span')?.textContent === label)
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270102_barcode_issue_merge2'))
  assert.ok(!HTML_RAW.includes('/rental/app.js?v=20270101_list_speed'))
  assert.ok(!HTML_RAW.includes('/rental/style.css?v=20270101_ui_fonts'))

  const ctx = await boot()
  const pending = statCard(ctx.document, '退職者の返却待ち')
  const off = statCard(ctx.document, '在庫にないサイズ')
  const sites = statCard(ctx.document, '拠点')
  assert.strictEqual(pending.getAttribute('data-summary-alert'), 'return_pending')
  assert.strictEqual(pending.getAttribute('role'), 'button')
  assert.strictEqual(off.getAttribute('data-summary-alert'), 'off_master_size')
  assert.strictEqual(sites.getAttribute('data-summary-alert'), null)
  assert.ok(!sites.classList.contains('is-clickable'))

  pending.click()
  await settle()
  assert.ok(ctx.$('#summary-alert-dialog').open)
  assert.strictEqual(ctx.$('#summary-alert-title').textContent, '退職者の返却待ち')
  const pendingRows = [...ctx.document.querySelectorAll('#summary-alert-body tbody tr')]
  assert.strictEqual(pendingRows.length, 1)
  assert.ok(pendingRows[0].textContent.includes('S002'))
  assert.ok(pendingRows[0].textContent.includes('退職花子'))
  assert.ok(pendingRows[0].textContent.includes('本店'))
  assert.ok(pendingRows[0].textContent.includes('管理'))
  assert.ok(pendingRows[0].textContent.includes('白衣'))
  assert.ok(pendingRows[0].textContent.includes('LL'))
  assert.ok(pendingRows[0].textContent.includes('R2'))
  assert.ok(pendingRows[0].textContent.includes('2026-11-20'))
  assert.ok(ctx.$('#summary-alert-body').textContent.includes('退職日'))
  assert.deepStrictEqual(ctx.state.alertCalls[0], {
    kind: 'return_pending', siteId: null, categoryId: null, customerId: '1',
  })

  pendingRows[0].click()
  await settle()
  assert.ok(!ctx.$('#summary-alert-dialog').open)
  assert.ok(ctx.$('#wearer-roster-dialog').open)
  assert.ok(ctx.$('#wearer-roster-dialog-title').textContent.includes('退職花子'))

  ctx.$('#wearer-roster-dialog-close').click()
  await settle()
  off.click()
  await settle()
  const offRows = [...ctx.document.querySelectorAll('#summary-alert-body tbody tr')]
  assert.strictEqual(offRows.length, 2)
  assert.ok(!ctx.$('#summary-alert-body').textContent.includes('退職日'))
  assert.strictEqual(offRows.filter((row) => row.dataset.summaryAlertWearer).length, 1)

  ctx.$('#summary-alert-close').click()
  ctx.$('[data-structure-site="s2"]').click()
  await settle()
  const zeroPending = statCard(ctx.document, '退職者の返却待ち')
  const zeroOff = statCard(ctx.document, '在庫にないサイズ')
  assert.strictEqual(zeroPending.getAttribute('data-summary-alert'), null)
  assert.strictEqual(zeroOff.getAttribute('data-summary-alert'), null)
  assert.ok(!zeroPending.classList.contains('is-clickable'))
  assert.ok(!zeroOff.classList.contains('is-clickable'))
  const before = ctx.state.alertCalls.length
  zeroPending.click()
  zeroOff.click()
  await settle()
  assert.strictEqual(ctx.state.alertCalls.length, before)
  assert.ok(!ctx.$('#summary-alert-dialog').open)

  console.log('ok')
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
