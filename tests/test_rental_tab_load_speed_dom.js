'use strict'
/**
 * タブ再表示のキャッシュ破棄・古い応答・請求確定ロック（jsdom・ダミー応答のみ）。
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
]
const sites = [
  { id: 'site-a', customer_id: 1, name: '本店' },
  { id: 'site-b', customer_id: 1, name: '支店' },
  { id: 'site-c', customer_id: 2, name: '乙店' },
]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle(times = 20) {
  for (let i = 0; i < times; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function currentMonth() {
  const d = new Date()
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0')
}

function rosterPayload(customerId, name) {
  return {
    rows: [{
      id: customerId,
      customer_id: customerId,
      name,
      status: '在籍',
      site_id: customerId === 1 ? 'site-a' : 'site-c',
      department: '営業部',
      contracts: [],
      items: [],
      unreturned_count: 0,
      version: 1,
    }],
    total: 1,
    products: [],
    departments: ['営業部'],
    department_unassigned_count: 0,
    site_counts: { sites: [{ site_id: customerId === 1 ? 'site-a' : 'site-c', active: 1 }], unassigned: 0 },
  }
}

function feePayload() {
  return {
    customer_id: 1,
    month: currentMonth(),
    kind: 'レンタル',
    site_id: 'all',
    department: 'all',
    departments: ['営業部'],
    department_unassigned: 0,
    divisor: 'month_days',
    can_write: true,
    rows: [],
    people: [],
    monthly_subtotal: 10000,
    cleaning_rows: [],
    cleaning_subtotal: 0,
    subtotal: 10000,
    tax: 1000,
    total: 11000,
  }
}

function deliveryPayload() {
  return {
    customer_id: 1,
    month: currentMonth(),
    month_days: 31,
    days: Array.from({ length: 31 }, (_, i) => i + 1),
    site_id: 'all',
    service_type: 'レンタル',
    product_rows: [],
    person_groups: [],
    daily_totals: Array(31).fill(0),
    grand_total: 0,
  }
}

function invoicePayload(total) {
  return {
    customer_id: 1,
    customer_name: 'ダミー顧客甲',
    month: currentMonth(),
    kind: 'レンタル',
    scope: 'site',
    site_id: 'all',
    site_name: 'すべて',
    split_by_site: true,
    status: 'draft',
    can_write: true,
    invoices: [{
      customer_id: 1,
      customer_name: 'ダミー顧客甲',
      month: currentMonth(),
      kind: 'レンタル',
      scope: 'site',
      site_id: 'site-a',
      site_name: '本店',
      status: 'draft',
      people: [],
      cleaning_rows: [],
      subtotal: total,
      tax: Math.floor(total * 0.1),
      total: total + Math.floor(total * 0.1),
    }],
    people: [],
    cleaning_rows: [],
    subtotal: total,
    tax: Math.floor(total * 0.1),
    total: total + Math.floor(total * 0.1),
  }
}

function makeFetch(state) {
  return async (url, options) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push(u)
    if (options && options.method === 'POST') {
      state.posts.push(u)
      if (u.startsWith('/api/rental/rental_invoice')) {
        return { ok: true, json: async () => invoicePayload(state.invoiceTotal) }
      }
      return { ok: true, json: async () => ({ ok: true }) }
    }
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers, products: [], handles: [], sites, presets: [],
          common_contracts: [], sharedContracts: true, canWrite: true,
          canImport: false, user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      const q = new URL(u, 'http://local').searchParams
      const customerId = Number(q.get('customer_id') || 1)
      if (state.delayRoster) {
        await new Promise((resolve) => state.rosterWaiters.push(resolve))
      }
      if (state.rosterQueue.length) return { ok: true, json: async () => state.rosterQueue.shift() }
      const payload = rosterPayload(customerId, state.rosterName || (customerId === 1 ? '着用者甲' : '着用者乙'))
      return { ok: true, json: async () => payload }
    }
    if (u.startsWith('/api/rental/rental_fees')) {
      return { ok: true, json: async () => feePayload() }
    }
    if (u.startsWith('/api/rental/delivery_view')) {
      return { ok: true, json: async () => deliveryPayload() }
    }
    if (u.startsWith('/api/rental/rental_invoice')) {
      if (state.delayInvoice) {
        await new Promise((resolve) => state.invoiceWaiters.push(resolve))
      }
      return { ok: true, json: async () => invoicePayload(state.invoiceTotal) }
    }
    if (u.startsWith('/api/rental/wearer_transfers')) {
      return { ok: true, json: async () => ({ rows: [], total: 0 }) }
    }
    if (u.startsWith('/api/rental/wearer_transfer_process')) {
      return { ok: true, json: async () => ({ wearers: [], sites: [], departments: [], contracts: [], plan: null }) }
    }
    if (u.startsWith('/api/rental/organization')) {
      return { ok: true, json: async () => ({ customer_id: 1, nodes: [] }) }
    }
    if (u.startsWith('/api/rental/records?')) {
      return {
        ok: true,
        json: async () => ({
          sites: 2, active_wearers: 1, units: 1, loaned: 1, assigned: 0, in_use: 1,
          in_use_by_service: [], return_pending: 0, off_master_size: 0, rows: [], total: 0, page: 1, pageSize: 50,
        }),
      }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search) {
  const state = {
    calls: [],
    posts: [],
    rosterName: '',
    rosterQueue: [],
    delayRoster: false,
    rosterWaiters: [],
    delayInvoice: false,
    invoiceWaiters: [],
    invoiceTotal: 10000,
  }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.fetch = makeFetch(state)
  window.confirm = () => true
  const applyUrl = (url) => {
    const next = new URL(url, 'http://local')
    dom.reconfigure({ url: next.href })
  }
  window.history.replaceState = (a, b, url) => { if (url) applyUrl(url) }
  window.history.pushState = (a, b, url) => { if (url) applyUrl(url) }
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_tab_speed_frames'))
  assert.ok(APP.includes('Promise.all'))
  assert.ok(APP.includes('tabViewCache'))
  assert.ok(APP.includes('clearTabViewCache'))

  const roster = await boot('/rental/wearers?customer_id=1')
  assert.ok(roster.$('#wearers-roster-rows').textContent.includes('着用者甲'))
  roster.document.querySelector('.rental-menu a[data-tab="home"]').click()
  await settle()
  roster.state.delayRoster = true
  roster.document.querySelector('.rental-menu a[data-tab="wearers_roster"]').click()
  await settle(4)
  assert.ok(roster.$('#wearers-roster-rows').textContent.includes('着用者甲'))
  roster.state.rosterName = '着用者甲更新'
  roster.state.delayRoster = false
  roster.state.rosterWaiters.splice(0).forEach((resolve) => resolve())
  await settle()
  assert.ok(roster.$('#wearers-roster-rows').textContent.includes('着用者甲更新'))

  const stale = await boot('/rental/wearers?customer_id=1')
  stale.state.delayRoster = true
  stale.$('#search').value = '旧'
  stale.$('#search').dispatchEvent(new stale.window.Event('input'))
  await sleep(280)
  await settle(4)
  stale.state.delayRoster = false
  stale.state.rosterName = '新しい着用者'
  stale.$('#search').value = '新'
  stale.$('#search').dispatchEvent(new stale.window.Event('input'))
  await sleep(280)
  await settle()
  stale.state.rosterWaiters.splice(0).forEach((resolve) => resolve())
  await settle()
  assert.ok(stale.$('#wearers-roster-rows').textContent.includes('新しい着用者'))
  assert.ok(!stale.$('#wearers-roster-rows').textContent.includes('着用者甲') || stale.$('#wearers-roster-rows').textContent.includes('新しい着用者'))

  const switched = await boot('/rental/wearers?customer_id=1')
  assert.ok(switched.$('#wearers-roster-rows').textContent.includes('着用者甲'))
  switched.$('#menu-customer-name').click()
  switched.document.querySelector('[data-list-customer="2"]').click()
  await settle()
  assert.ok(switched.$('#wearers-roster-rows').textContent.includes('着用者乙'))
  assert.ok(!switched.$('#wearers-roster-rows').textContent.includes('着用者甲'))

  const wrote = await boot('/rental/wearers?customer_id=1')
  assert.ok(wrote.$('#wearers-roster-rows').textContent.includes('着用者甲'))
  wrote.document.querySelector('.rental-menu a[data-tab="rental_fees"]').click()
  await settle()
  wrote.$('#rental-fees-site-btn').click()
  wrote.document.querySelector('[data-rental-fees-site="all"]').click()
  await settle()
  const writeConfirm = wrote.document.querySelector('[data-rental-invoice-confirm-site="site-a"]')
  assert.ok(writeConfirm)
  writeConfirm.click()
  await settle()
  assert.ok(wrote.state.posts.some((u) => String(u).includes('/api/rental/rental_invoice')))
  wrote.state.rosterName = '保存後着用者'
  wrote.state.delayRoster = true
  wrote.document.querySelector('.rental-menu a[data-tab="wearers_roster"]').click()
  await settle(4)
  assert.ok(!wrote.$('#wearers-roster-rows').textContent.includes('着用者甲'))
  wrote.state.delayRoster = false
  wrote.state.rosterWaiters.splice(0).forEach((resolve) => resolve())
  await settle()
  assert.ok(wrote.$('#wearers-roster-rows').textContent.includes('保存後着用者'))
  assert.ok(APP.includes('if (body) clearTabViewCache()'))

  const fees = await boot('/rental/rental-fees?customer_id=1&site_id=all')
  const confirmBtn = fees.document.querySelector('[data-rental-invoice-confirm-site="site-a"]')
  assert.ok(confirmBtn)
  assert.strictEqual(confirmBtn.disabled, false)
  fees.state.delayInvoice = true
  fees.state.invoiceTotal = 20000
  fees.document.querySelector('.rental-menu a[data-tab="rental_fees"]').click()
  await settle(4)
  const staleConfirm = fees.document.querySelector('[data-rental-invoice-confirm-site="site-a"]')
  assert.ok(staleConfirm)
  assert.strictEqual(staleConfirm.disabled, true)
  staleConfirm.click()
  await settle(2)
  assert.strictEqual(fees.state.posts.length, 0)
  fees.state.delayInvoice = false
  fees.state.invoiceWaiters.splice(0).forEach((resolve) => resolve())
  await settle()
  const freshConfirm = fees.document.querySelector('[data-rental-invoice-confirm-site="site-a"]')
  assert.ok(freshConfirm)
  assert.strictEqual(freshConfirm.disabled, false)
  assert.ok(fees.$('#rental-invoice-sheet').textContent.includes('22,000'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
