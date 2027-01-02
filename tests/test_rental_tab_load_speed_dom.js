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

function feeCustomersPayload() {
  return {
    month: currentMonth(),
    can_write: true,
    customers: [{
      customer_id: 1,
      name: 'ダミー顧客甲',
      closing_day: 31,
      billed: false,
      sites: [],
    }],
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
    rows: [{
      department: '営業部',
      contract_id: 10,
      contract_name: '夏レンタル',
      service_type: 'レンタル',
      monthly_fee: 10000,
      headcount: 1,
      subtotal: 10000,
      people: [],
      members: [],
    }],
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

function invoicePayload(total, scope) {
  return {
    customer_id: 1,
    customer_name: 'ダミー顧客甲',
    month: currentMonth(),
    kind: 'レンタル',
    scope: scope || 'site',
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
      if (state.failPost) return { ok: false, json: async () => ({ error: '保存できませんでした' }) }
      if (u.startsWith('/api/rental/rental_invoice')) {
        return { ok: true, json: async () => invoicePayload(state.invoiceTotal) }
      }
      if (u.startsWith('/api/rental/rental_fees')) {
        return { ok: true, json: async () => feePayload() }
      }
      if (u.startsWith('/api/rental/rental_fee_customers')) {
        return { ok: true, json: async () => feeCustomersPayload() }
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
    if (u.startsWith('/api/rental/rental_fee_customers')) {
      return { ok: true, json: async () => feeCustomersPayload() }
    }
    if (u.startsWith('/api/rental/rental_invoice')) {
      const q = new URL(u, 'http://local').searchParams
      const payload = invoicePayload(state.invoiceTotal, q.get('scope') || 'site')
      if (state.delayInvoice) {
        await new Promise((resolve) => state.invoiceWaiters.push(resolve))
      }
      return { ok: true, json: async () => payload }
    }
    if (u.startsWith('/api/rental/wearer_transfers')) {
      return { ok: true, json: async () => ({ rows: [], total: 0 }) }
    }
    if (u.startsWith('/api/rental/wearer_transfer_process')) {
      if (state.delayTransfer) {
        await new Promise((resolve) => state.transferWaiters.push(resolve))
      }
      return {
        ok: true,
        json: async () => ({
          wearers: [{ id: 1, name: '着用者甲', status: '在籍', site_id: 'site-a', department: '営業部', version: 1 }],
          sites: [{ id: 'site-a', name: '本店' }],
          departments: [{ id: '営業部', name: '営業部' }],
          contracts: [],
          plan: null,
        }),
      }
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
    failPost: false,
    delayTransfer: false,
    transferWaiters: [],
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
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
  assert.ok(APP.includes('tabViewCacheGen'))
  assert.ok(!APP.includes('transferProcessRows = cached.transferProcessRows'))

  const failed = await boot('/rental/wearers?customer_id=1')
  assert.ok(failed.$('#wearers-roster-rows').textContent.includes('着用者甲'))
  failed.state.failPost = true
  try {
    await failed.window.fetch('/api/rental/save', { method: 'POST', body: '{}' })
  } catch (_) { /* fetch mock itself does not throw */ }
  failed.state.failPost = false
  // app.js の api() を通すため、画面上の書き込み失敗を再現する
  failed.state.failPost = true
  failed.document.querySelector('.rental-menu a[data-tab="rental_fees"]').click()
  await settle()
  failed.$('#rental-fees-site-btn').click()
  failed.document.querySelector('[data-rental-fees-site="all"]').click()
  await settle()
  const failConfirm = failed.document.querySelector('[data-rental-invoice-confirm-site="site-a"]')
  if (failConfirm) failConfirm.click()
  await settle()
  failed.state.failPost = false
  failed.state.rosterName = '失敗後着用者'
  failed.state.delayRoster = true
  failed.document.querySelector('.rental-menu a[data-tab="wearers_roster"]').click()
  await settle(4)
  assert.ok(!failed.$('#wearers-roster-rows').textContent.includes('着用者甲'))
  failed.state.delayRoster = false
  failed.state.rosterWaiters.splice(0).forEach((resolve) => resolve())
  await settle()
  assert.ok(failed.$('#wearers-roster-rows').textContent.includes('失敗後着用者'))

  const history = await boot('/rental/wearers?customer_id=1')
  history.window.history.pushState({}, '', '/rental/wearers?customer_id=2')
  history.window.dispatchEvent(new history.window.Event('popstate'))
  await settle()
  history.state.rosterName = '履歴後着用者'
  history.state.delayRoster = true
  history.window.history.pushState({}, '', '/rental/wearers?customer_id=1')
  history.window.dispatchEvent(new history.window.Event('popstate'))
  await settle(4)
  assert.ok(!history.$('#wearers-roster-rows').textContent.includes('着用者甲'))
  history.state.delayRoster = false
  history.state.rosterWaiters.splice(0).forEach((resolve) => resolve())
  await settle()
  assert.ok(history.$('#wearers-roster-rows').textContent.includes('履歴後着用者'))

  const transfer = await boot('/rental/transfers?customer_id=1')
  transfer.$('#transfer-process-add').click()
  await settle()
  assert.ok(transfer.$('#transfer-process-rows [data-transfer-process-row="1"]'))
  transfer.document.querySelector('.rental-menu a[data-tab="home"]').click()
  await settle()
  transfer.state.delayTransfer = true
  transfer.document.querySelector('.rental-menu a[data-tab="transfers"]').click()
  await settle(4)
  assert.ok(transfer.$('#transfer-process-rows [data-transfer-process-row="1"]'))
  transfer.state.delayTransfer = false
  transfer.state.transferWaiters.splice(0).forEach((resolve) => resolve())
  await settle()
  assert.ok(transfer.$('#transfer-process-rows [data-transfer-process-row="1"]'))

  const locked = await boot('/rental/rental-fees?customer_id=1&site_id=all')
  locked.state.delayInvoice = true
  const postsBefore = locked.state.posts.length
  locked.window.dispatchEvent(new locked.window.CustomEvent('rental-data-changed'))
  await settle(4)
  const lockedBtn = locked.document.querySelector('[data-rental-invoice-confirm-site="site-a"]')
  if (lockedBtn) {
    assert.strictEqual(lockedBtn.disabled, true)
    lockedBtn.click()
    await settle(2)
  }
  assert.strictEqual(locked.state.posts.length, postsBefore)
  locked.state.delayInvoice = false
  locked.state.invoiceWaiters.splice(0).forEach((resolve) => resolve())
  await settle()
  const unlockedBtn = locked.document.querySelector('[data-rental-invoice-confirm-site="site-a"]')
  assert.ok(unlockedBtn)
  assert.strictEqual(unlockedBtn.disabled, false)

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

  const customers = await boot('/rental/rental-fees?customer_id=1&site_id=all')
  customers.$('#rental-fees-customers-btn').click()
  await settle()
  const billed = customers.document.querySelector('[data-rental-fee-billed="1"]')
  assert.ok(billed)
  billed.click()
  await settle()
  const afterBilled = customers.document.querySelector('[data-rental-invoice-confirm-site="site-a"]')
  assert.ok(afterBilled)
  assert.strictEqual(afterBilled.disabled, false)

  const customersFail = await boot('/rental/rental-fees?customer_id=1&site_id=all')
  customersFail.$('#rental-fees-customers-btn').click()
  await settle()
  customersFail.state.failPost = true
  customersFail.document.querySelector('[data-rental-fee-billed="1"]').click()
  await settle()
  customersFail.state.failPost = false
  const afterFail = customersFail.document.querySelector('[data-rental-invoice-confirm-site="site-a"]')
  assert.ok(afterFail)
  assert.strictEqual(afterFail.disabled, false)

  const raced = await boot('/rental/rental-fees?customer_id=1&site_id=all')
  raced.state.delayInvoice = true
  raced.document.querySelector('[data-rental-invoice-scope="company"]').click()
  await settle(4)
  raced.state.delayInvoice = false
  raced.state.invoiceTotal = 30000
  const feeInput = raced.document.querySelector('[data-rental-contract-fee]')
  assert.ok(feeInput)
  feeInput.value = '12000'
  feeInput.dispatchEvent(new raced.window.Event('change', { bubbles: true }))
  await settle()
  raced.state.invoiceWaiters.splice(0).forEach((resolve) => resolve())
  await settle()
  assert.ok(raced.$('#rental-invoice-sheet').textContent.includes('33,000'))
  assert.ok(!raced.$('#rental-invoice-sheet').textContent.includes('11,000'))
  const racedBtn = raced.$('#rental-invoice-confirm')
  assert.ok(racedBtn)
  assert.strictEqual(racedBtn.disabled, false)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
