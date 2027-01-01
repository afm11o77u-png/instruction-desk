'use strict'
/**
 * 料金画面の区分切り替え（jsdom・ダミー応答のみ）。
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

function payloadFor(kind) {
  const month = currentMonth()
  if (kind === 'CL') {
    return {
      customer_id: 1,
      month,
      kind: 'CL',
      divisor: 'month_days',
      can_write: true,
      rows: [],
      people: [],
      monthly_subtotal: 0,
      cleaning_rows: [
        { product_name: '白衣', quantity: 2, unit_price: 150, fee_unset: false, amount: 300 },
        { product_name: 'ズボン', quantity: 1, unit_price: null, fee_unset: true, amount: 0 },
      ],
      cleaning_unset_count: 1,
      cleaning_subtotal: 300,
      subtotal: 300,
      tax: 30,
      total: 330,
    }
  }
  if (kind === 'リース') {
    return {
      customer_id: 1,
      month,
      kind: 'リース',
      divisor: 'month_days',
      can_write: true,
      rows: [{
        department: '営業部',
        contract_id: 12,
        contract_name: '春リース',
        service_type: 'リース',
        monthly_fee: 7000,
        headcount: 1,
        subtotal: 7000,
        people: [],
        members: [],
      }],
      people: [],
      monthly_subtotal: 7000,
      cleaning_rows: [
        { product_name: '白衣', quantity: 3, unit_price: 200, fee_unset: false, amount: 600 },
      ],
      cleaning_unset_count: 0,
      cleaning_subtotal: 600,
      subtotal: 7600,
      tax: 760,
      total: 8360,
    }
  }
  return {
    customer_id: 1,
    month,
    kind: 'レンタル',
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
    cleaning_unset_count: 0,
    cleaning_subtotal: 0,
    subtotal: 10000,
    tax: 1000,
    total: 11000,
  }
}

function makeFetch(state) {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push(u)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers, products: [], handles: [], sites: [{ id: 'site-a', customer_id: 1, name: '本店' }], presets: [],
          common_contracts: [], sharedContracts: true, canWrite: true,
          canImport: false, user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/rental_fees')) {
      const kind = new URL(u, 'http://local').searchParams.get('kind') || 'レンタル'
      return { ok: true, json: async () => payloadFor(kind) }
    }
    if (u.startsWith('/api/rental/delivery_view')) {
      return { ok: true, json: async () => ({ month: currentMonth(), days: [], product_rows: [], person_groups: [], daily_totals: [], grand_total: 0 }) }
    }
    if (u.startsWith('/api/rental/rental_invoice')) {
      return { ok: true, json: async () => ({ status: 'draft', scope: 'site', sites: [], people: [], cleaning_rows: [], subtotal: 0, tax: 0, total: 0, can_write: true }) }
    }
    if (u.startsWith('/api/rental/records?')) {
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
  window.fetch = makeFetch(state)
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
  assert.ok(HTML_RAW.includes('>料金・請求</a>'))
  assert.ok(HTML_RAW.includes('data-rental-fee-kind="レンタル"'))
  const page = await boot('/rental/rental-fees?customer_id=1&site_id=all')
  assert.strictEqual(page.document.title, '料金・請求 | 指示書デスク')
  assert.ok(page.$('#rental-fees-rows').textContent.includes('夏レンタル'))
  assert.strictEqual(page.$('#rental-fees-cleaning').hidden, true)
  assert.ok(page.state.calls.some((u) => String(u).includes('kind=' + encodeURIComponent('レンタル')) || String(u).includes('kind=レンタル')))

  page.document.querySelector('[data-rental-fee-kind="リース"]').click()
  await settle()
  assert.strictEqual(page.document.querySelector('[data-rental-fee-kind="リース"]').getAttribute('aria-pressed'), 'true')
  assert.ok(page.$('#rental-fees-rows').textContent.includes('春リース'))
  assert.strictEqual(page.$('#rental-fees-cleaning').hidden, false)
  assert.ok(page.$('#rental-fees-cleaning-rows').textContent.includes('白衣'))
  assert.ok(page.$('#rental-fees-monthly-subtotal').textContent.includes('7,000'))
  assert.ok(page.$('#rental-fees-cleaning-subtotal').textContent.includes('600'))
  const qtyLink = page.document.querySelector('.rental-fees-cleaning-qty a')
  assert.ok(qtyLink)
  assert.ok(qtyLink.getAttribute('href').includes('#delivery-view'))

  page.document.querySelector('[data-rental-fee-kind="CL"]').click()
  await settle()
  assert.strictEqual(page.$('#rental-fees-monthly').hidden, true)
  assert.strictEqual(page.$('#rental-fees-cleaning').hidden, false)
  assert.ok(page.$('#rental-fees-cleaning-rows').textContent.includes('単価未設定'))
  assert.ok(page.$('#rental-fees-cleaning-unset').textContent.includes('1'))
  assert.ok(page.$('#rental-fees-subtotal').textContent.includes('300'))
  assert.ok(!page.$('#rental-fees-divisor-wrap') || page.$('#rental-fees-divisor-wrap').hidden)

  page.document.querySelector('[data-rental-fee-kind="レンタル"]').click()
  await settle()
  assert.strictEqual(page.document.querySelector('[data-rental-fee-kind="レンタル"]').getAttribute('aria-pressed'), 'true')
  assert.strictEqual(page.document.querySelector('[data-rental-fee-kind="CL"]').getAttribute('aria-pressed'), 'false')
  assert.ok(page.$('#rental-fees-rows').textContent.includes('夏レンタル'))
  page.document.querySelector('[data-rental-fee-kind="CL"]').click()
  await settle()
  page.document.querySelector('[data-rental-fee-kind="リース"]').click()
  await settle()
  assert.strictEqual(page.document.querySelector('[data-rental-fee-kind="リース"]').getAttribute('aria-pressed'), 'true')
  assert.ok(page.$('#rental-fees-rows').textContent.includes('春リース'))

  const opened = await boot('/rental/rental-fees?customer_id=1&kind=CL&site_id=all')
  assert.strictEqual(opened.document.querySelector('[data-rental-fee-kind="CL"]').getAttribute('aria-pressed'), 'true')
  assert.ok(opened.state.calls.some((u) => String(u).includes('kind=CL')))
  opened.document.querySelector('[data-rental-fee-kind="レンタル"]').click()
  await settle()
  assert.strictEqual(opened.document.querySelector('[data-rental-fee-kind="レンタル"]').getAttribute('aria-pressed'), 'true')
  opened.document.querySelector('[data-rental-fee-kind="リース"]').click()
  await settle()
  assert.strictEqual(opened.document.querySelector('[data-rental-fee-kind="リース"]').getAttribute('aria-pressed'), 'true')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
