'use strict'
/**
 * 料金・請求画面（jsdom・ダミー応答のみ）。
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
const sites = [
  { id: 'site-a', customer_id: 1, name: '本店' },
  { id: 'site-b', customer_id: 1, name: '支店' },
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

function currentMonth() {
  const d = new Date()
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0')
}

function feePayload(kind, siteId, month) {
  const subtotal = kind === 'CL' ? 300 : kind === 'リース' ? 7600 : 10000
  return {
    customer_id: 1,
    month: month || currentMonth(),
    kind,
    site_id: siteId || 'all',
    department: 'all',
    departments: ['営業部'],
    department_unassigned: 0,
    divisor: 'month_days',
    can_write: true,
    rows: kind === 'CL' ? [] : [{
      department: '営業部',
      contract_id: kind === 'リース' ? 12 : 10,
      contract_name: kind === 'リース' ? '春リース' : '夏レンタル',
      service_type: kind === 'リース' ? 'リース' : 'レンタル',
      monthly_fee: kind === 'リース' ? 7000 : 10000,
      headcount: 1,
      subtotal: kind === 'リース' ? 7000 : 10000,
      people: [],
      members: [],
    }],
    people: kind === 'CL' ? [] : [{
      id: 1, name: '着用者A', employee_code: 'A1', department: '営業部', days: 31,
      amount: kind === 'リース' ? 7000 : 10000, fee_unset: false,
    }],
    monthly_subtotal: kind === 'CL' ? 0 : (kind === 'リース' ? 7000 : 10000),
    cleaning_rows: kind === 'レンタル' ? [] : [
      { product_name: '白衣', quantity: kind === 'CL' ? 2 : 3, unit_price: kind === 'CL' ? 150 : 200, fee_unset: false, amount: kind === 'CL' ? 300 : 600 },
    ],
    cleaning_subtotal: kind === 'レンタル' ? 0 : (kind === 'CL' ? 300 : 600),
    subtotal,
    tax: Math.floor(subtotal * 0.1),
    total: subtotal + Math.floor(subtotal * 0.1),
  }
}

function deliveryPayload(service, siteId, month) {
  const days = Array.from({ length: 31 }, (_, i) => i + 1)
  const zeros = () => Array(31).fill(0)
  const shirt = zeros()
  shirt[2] = service === 'CL' ? 2 : 1
  return {
    customer_id: 1,
    customer_name: 'ダミー顧客甲',
    month: month || '2026-12',
    month_days: 31,
    days,
    period_start: (month || '2026-12') + '-01',
    period_end: (month || '2026-12') + '-31',
    site_id: siteId || 'all',
    service_type: service || 'all',
    site_unassigned: 0,
    product_rows: [{ product_name: service === 'CL' ? '帽子' : '白衣', counts: shirt, total: shirt[2] }],
    person_groups: [],
    daily_totals: shirt,
    grand_total: shirt[2],
  }
}

function siteInvoice(siteId, month, kind, status) {
  const siteName = siteId === 'site-b' ? '支店' : siteId === '__unassigned__' ? '拠点未設定' : '本店'
  const subtotal = siteId === 'site-b' ? 5000 : siteId === '__unassigned__' ? 0 : 10000
  return {
    customer_id: 1,
    customer_name: 'ダミー顧客甲',
    month: month || currentMonth(),
    kind: kind || 'レンタル',
    scope: 'site',
    site_id: siteId,
    site_name: siteName,
    status: status || 'draft',
    can_write: true,
    people: siteId === '__unassigned__' ? [] : [{ name: '着用者A', employee_code: 'A1', department: '営業部', days: 31, amount: subtotal, fee_unset: false }],
    cleaning_rows: [],
    sites: [],
    subtotal,
    tax: Math.floor(subtotal * 0.1),
    total: subtotal + Math.floor(subtotal * 0.1),
  }
}

function invoicePayload(scope, siteId, month, kind) {
  if (scope === 'company') {
    return {
      customer_id: 1,
      customer_name: 'ダミー顧客甲',
      month: month || currentMonth(),
      kind: kind || 'レンタル',
      scope: 'company',
      site_id: '',
      site_name: '会社',
      status: 'draft',
      can_write: true,
      sites: [
        { site_id: 'site-a', site_name: '本店', people: [], cleaning_rows: [], subtotal: 10000, tax: 1000, total: 11000 },
        { site_id: 'site-b', site_name: '支店', people: [], cleaning_rows: [], subtotal: 5000, tax: 500, total: 5500 },
      ],
      subtotal: 15000,
      tax: 1500,
      total: 16500,
    }
  }
  if (!siteId || siteId === 'all') {
    return {
      customer_id: 1,
      customer_name: 'ダミー顧客甲',
      month: month || currentMonth(),
      kind: kind || 'レンタル',
      scope: 'site',
      site_id: '',
      site_name: 'すべて',
      split_by_site: true,
      status: 'draft',
      can_write: true,
      invoices: [
        siteInvoice('site-a', month, kind),
        siteInvoice('site-b', month, kind),
        siteInvoice('__unassigned__', month, kind),
      ],
      legacy_invoice: null,
      sites: [],
      people: [],
      cleaning_rows: [],
    }
  }
  return siteInvoice(siteId, month, kind)
}

function makeFetch(state) {
  return async (url, options) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push(u)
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
    if (u.startsWith('/api/rental/rental_fees')) {
      const q = new URL(u, 'http://local').searchParams
      return { ok: true, json: async () => feePayload(q.get('kind') || 'レンタル', q.get('site_id') || 'all', q.get('month')) }
    }
    if (u.startsWith('/api/rental/delivery_view')) {
      const q = new URL(u, 'http://local').searchParams
      return { ok: true, json: async () => deliveryPayload(q.get('service_type') || 'all', q.get('site_id') || 'all', q.get('month')) }
    }
    if (u.startsWith('/api/rental/rental_invoice')) {
      if (options && options.method === 'POST') {
        const body = options.body ? JSON.parse(options.body) : {}
        state.posts.push(body)
        const next = invoicePayload(body.scope, body.site_id, body.month, body.kind)
        if (!next.split_by_site) next.status = body.action === 'confirm' ? 'confirmed' : 'draft'
        return { ok: true, json: async () => next }
      }
      const q = new URL(u, 'http://local').searchParams
      return { ok: true, json: async () => invoicePayload(q.get('scope') || 'site', q.get('site_id') || 'all', q.get('month'), q.get('kind')) }
    }
    if (u.startsWith('/api/rental/records?')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, options) {
  const state = { calls: [], posts: [], confirms: [], confirmResult: true }
  if (options && options.confirmResult === false) state.confirmResult = false
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.fetch = makeFetch(state)
  window.confirm = (message) => {
    state.confirms.push(String(message || ''))
    return state.confirmResult
  }
  window.print = () => { state.printed = true }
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270101_exchange_pending_btn'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270101_exchange_pending_btn'))
  assert.ok(HTML_RAW.includes('>料金・請求</a>'))
  assert.ok(!HTML_RAW.includes('>料金</a>'))
  assert.ok(!HTML_RAW.includes('データ閲覧'))
  assert.ok(CSS.includes('size:A4'))
  assert.ok(CSS.includes('page-break-before:always'))
  const menu = HTML_RAW.split('id="customer-nav"')[1].split('</div>')[0]
  assert.ok(menu.includes('料金・請求'))
  assert.ok(!menu.includes('データ閲覧'))

  const waiting = await boot('/rental/rental-fees?customer_id=1&month=2026-12')
  assert.ok(waiting.$('#rental-fees-need-site').textContent.includes('拠点を選んでください'))
  assert.strictEqual(waiting.$('#rental-invoice').hidden, true)
  assert.strictEqual(waiting.document.querySelectorAll('#rental-invoice-sheet .rental-invoice-page').length, 0)
  assert.strictEqual(waiting.$('#rental-invoice-sheet').textContent.trim(), '')
  assert.ok(!waiting.state.calls.some((u) => String(u).includes('/api/rental/rental_invoice')))

  const oneSite = await boot('/rental/rental-fees?customer_id=1&month=2026-12')
  oneSite.$('#rental-fees-site-btn').click()
  oneSite.document.querySelector('[data-rental-fees-site="site-b"]').click()
  await settle()
  assert.strictEqual(oneSite.$('#rental-invoice').hidden, false)
  const oneSitePages = [...oneSite.document.querySelectorAll('#rental-invoice-sheet .rental-invoice-page')]
  assert.strictEqual(oneSitePages.length, 1)
  assert.ok(oneSitePages[0].textContent.includes('支店'))
  assert.ok(!oneSite.$('#rental-invoice-sheet').textContent.includes('本店'))
  assert.ok(!oneSite.$('#rental-invoice-sheet').textContent.includes('拠点未設定'))
  const oneSiteInvoice = [...oneSite.state.calls].reverse().find((u) => String(u).includes('/api/rental/rental_invoice?'))
  assert.ok(String(oneSiteInvoice).includes('site_id=site-b'))
  assert.ok(!String(oneSiteInvoice).includes('department='))
  oneSite.$('#rental-fees-department-btn').click()
  const deptOpt = oneSite.document.querySelector('[data-rental-fees-department="all"]')
  if (deptOpt) deptOpt.click()
  await settle()
  const afterDeptInvoice = [...oneSite.state.calls].reverse().find((u) => String(u).includes('/api/rental/rental_invoice?'))
  assert.ok(!String(afterDeptInvoice).includes('department='))
  assert.ok(oneSite.$('#rental-invoice-sheet').textContent.includes('5,500'))

  waiting.$('#rental-fees-site-btn').click()
  waiting.document.querySelector('[data-rental-fees-site="all"]').click()
  await settle()
  const page = waiting
  assert.strictEqual(page.document.title, '料金・請求 | 指示書デスク')
  assert.strictEqual(page.$('#rental-fees').hidden, false)
  assert.strictEqual(page.$('#delivery-view').hidden, false)
  assert.strictEqual(page.$('#rental-invoice').hidden, false)
  const splitPages = [...page.document.querySelectorAll('#rental-invoice-sheet .rental-invoice-page')]
  assert.strictEqual(splitPages.length, 3)
  assert.ok(splitPages[0].textContent.includes('本店'))
  assert.ok(splitPages[1].textContent.includes('支店'))
  assert.ok(splitPages[2].textContent.includes('拠点未設定'))
  assert.strictEqual(page.$('#rental-invoice-confirm').hidden, true)
  assert.ok(page.document.querySelector('[data-rental-invoice-confirm-site="site-a"]'))
  assert.ok(page.$('#rental-fees-rows').textContent.includes('夏レンタル'))
  assert.ok(page.$('#delivery-view-rows').textContent.includes('白衣'))
  assert.ok(page.state.calls.some((u) => String(u).includes('/api/rental/rental_fees?') && String(u).includes('kind=')))
  assert.ok(page.state.calls.some((u) => String(u).includes('/api/rental/delivery_view?')))

  page.document.querySelector('[data-rental-fee-kind="CL"]').click()
  await settle()
  assert.ok(page.$('#rental-fees-cleaning-rows').textContent.includes('白衣'))
  assert.ok(page.$('#delivery-view-rows').textContent.includes('帽子'))
  const lastFees = [...page.state.calls].reverse().find((u) => String(u).includes('/api/rental/rental_fees?'))
  const lastData = [...page.state.calls].reverse().find((u) => String(u).includes('/api/rental/delivery_view?'))
  assert.ok(String(lastFees).includes('kind=CL'))
  assert.ok(String(lastData).includes('service_type=CL'))
  assert.ok(String(lastFees).includes('month=2026-12'))
  assert.ok(String(lastData).includes('month=2026-12'))

  page.$('#rental-fees-site-btn').click()
  page.document.querySelector('[data-rental-fees-site="site-b"]').click()
  await settle()
  const siteFees = [...page.state.calls].reverse().find((u) => String(u).includes('/api/rental/rental_fees?'))
  const siteData = [...page.state.calls].reverse().find((u) => String(u).includes('/api/rental/delivery_view?'))
  assert.ok(String(siteFees).includes('site_id=site-b'))
  assert.ok(String(siteData).includes('site_id=site-b'))
  assert.ok(page.$('#rental-invoice-sheet').textContent.includes('支店'))

  page.$('#rental-fees-month').value = '2026-11'
  page.$('#rental-fees-month').dispatchEvent(new page.window.Event('change'))
  await settle()
  const monthFees = [...page.state.calls].reverse().find((u) => String(u).includes('/api/rental/rental_fees?'))
  const monthData = [...page.state.calls].reverse().find((u) => String(u).includes('/api/rental/delivery_view?'))
  assert.ok(String(monthFees).includes('month=2026-11'))
  assert.ok(String(monthData).includes('month=2026-11'))

  page.document.querySelector('[data-rental-invoice-scope="company"]').click()
  await settle()
  assert.strictEqual(page.document.querySelector('[data-rental-invoice-scope="company"]').getAttribute('aria-pressed'), 'true')
  assert.ok(page.$('#rental-invoice-sheet').textContent.includes('本店'))
  assert.ok(page.$('#rental-invoice-sheet').textContent.includes('支店'))
  assert.ok(page.$('#rental-invoice-sheet').textContent.includes('拠点小計'))
  assert.ok(page.$('#rental-invoice-total').textContent.includes('16,500'))
  const companyCall = [...page.state.calls].reverse().find((u) => String(u).includes('/api/rental/rental_invoice?'))
  assert.ok(String(companyCall).includes('scope=company'))

  page.document.querySelector('[data-rental-invoice-scope="site"]').click()
  await settle()
  assert.ok(page.$('#rental-invoice-sheet').textContent.includes('支店'))
  assert.ok(!page.$('#rental-invoice-sheet').textContent.includes('拠点小計'))

  const cancelPage = await boot('/rental/rental-fees?customer_id=1&month=2026-12&site_id=all', { confirmResult: false })
  cancelPage.document.querySelector('[data-rental-invoice-confirm-site="site-a"]').click()
  await settle()
  assert.strictEqual(cancelPage.state.confirms.length, 1)
  assert.ok(cancelPage.state.confirms[0].includes('ダミー顧客甲'))
  assert.ok(cancelPage.state.confirms[0].includes('本店'))
  assert.ok(cancelPage.state.confirms[0].includes('2026年12月'))
  assert.ok(cancelPage.state.confirms[0].includes('レンタル'))
  assert.ok(cancelPage.state.confirms[0].includes('11,000円'))
  assert.strictEqual(cancelPage.state.posts.length, 0)

  const confirmPage = await boot('/rental/rental-fees?customer_id=1&month=2026-12&site_id=all')
  confirmPage.document.querySelector('[data-rental-invoice-confirm-site="site-b"]').click()
  await settle()
  assert.strictEqual(confirmPage.state.confirms.length, 1)
  assert.ok(confirmPage.state.confirms[0].includes('支店'))
  assert.ok(confirmPage.state.confirms[0].includes('5,500円'))
  assert.strictEqual(confirmPage.state.posts.length, 1)
  assert.strictEqual(confirmPage.state.posts[0].action, 'confirm')
  assert.strictEqual(confirmPage.state.posts[0].site_id, 'site-b')

  const companyConfirm = await boot('/rental/rental-fees?customer_id=1&month=2026-12&site_id=all')
  companyConfirm.document.querySelector('[data-rental-invoice-scope="company"]').click()
  await settle()
  companyConfirm.$('#rental-invoice-confirm').click()
  await settle()
  assert.ok(companyConfirm.state.confirms[0].includes('会社まとめ'))
  assert.ok(companyConfirm.state.confirms[0].includes('16,500円'))
  assert.strictEqual(companyConfirm.state.posts[0].scope, 'company')

  const legacy = await boot('/rental/data-view?customer_id=1&month=2026-12&service_type=CL&site_id=all')
  assert.ok(legacy.window.location.pathname.includes('/rental/rental-fees'))
  assert.ok(legacy.window.location.hash.includes('delivery-view'))
  assert.strictEqual(legacy.$('#rental-fees').hidden, false)
  assert.strictEqual(legacy.$('#delivery-view').hidden, false)
  assert.strictEqual(legacy.document.querySelector('[data-rental-fee-kind="CL"]').getAttribute('aria-pressed'), 'true')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
