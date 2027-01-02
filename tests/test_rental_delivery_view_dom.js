'use strict'
/**
 * データ閲覧画面（jsdom・ダミー応答のみ）。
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

function payload(overrides) {
  const days = Array.from({ length: 31 }, (_, i) => i + 1)
  const zeros = () => Array(31).fill(0)
  const shirt = zeros()
  shirt[2] = 2
  const pants = zeros()
  pants[2] = 1
  const daily = zeros()
  daily[2] = 3
  return Object.assign({
    customer_id: 1,
    customer_name: 'ダミー顧客甲',
    month: '2026-12',
    month_days: 31,
    days,
    period_start: '2026-12-01',
    period_end: '2026-12-31',
    site_id: 'all',
    service_type: 'all',
    site_unassigned: 0,
    product_rows: [
      { product_name: '白衣', counts: shirt, total: 2 },
      { product_name: 'ズボン', counts: pants, total: 1 },
    ],
    person_groups: [
      {
        department: '営業部',
        counts: daily,
        total: 3,
        wearers: [
          {
            employee_code: 'A1',
            wearer_name: '着用者A',
            wearer_label: 'A1 着用者A',
            counts: daily,
            total: 3,
            products: [
              { product_name: '白衣', counts: shirt, total: 2 },
              { product_name: 'ズボン', counts: pants, total: 1 },
            ],
          },
        ],
      },
    ],
    daily_totals: daily,
    grand_total: 3,
  }, overrides || {})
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
          products: [],
          handles: [],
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
    if (u.startsWith('/api/rental/delivery_view')) {
      const parsed = new URL(u, 'http://local')
      const service = parsed.searchParams.get('service_type') || 'all'
      const next = payload({ service_type: service, month: parsed.searchParams.get('month') || '2026-12' })
      if (service === 'レンタル') {
        next.product_rows = [{ product_name: '白衣', counts: next.product_rows[0].counts, total: 2 }]
        next.grand_total = 2
      }
      return { ok: true, json: async () => next }
    }
    if (u.startsWith('/api/rental/rental_fees')) {
      const parsed = new URL(u, 'http://local')
      return {
        ok: true,
        json: async () => ({
          customer_id: 1,
          month: parsed.searchParams.get('month') || '2026-12',
          month_days: 31,
          divisor: 'month_days',
          can_write: true,
          kind: parsed.searchParams.get('kind') || 'レンタル',
          subtotal: 0,
          tax: 0,
          total: 0,
          people: [],
          rows: [],
        }),
      }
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270102_barcode_issue_merge2'))
  const menu = HTML_RAW.split('id="customer-nav"')[1].split('</div>')[0]
  assert.ok(menu.includes('料金・請求'))
  assert.ok(!menu.includes('データ閲覧'))
  assert.ok(HTML_RAW.includes('data-delivery-view="person"'))
  assert.ok(CSS.includes('.delivery-view-table .dv-name'))
  assert.ok(CSS.includes('position:sticky'))

  const empty = await boot('/rental/data-view')
  assert.strictEqual(empty.document.title, '料金・請求 | 指示書デスク')
  assert.strictEqual(empty.$('#customer-empty').hidden, false)
  assert.strictEqual(empty.$('#delivery-view').hidden, true)

  const waiting = await boot('/rental/data-view?customer_id=1&month=2026-12')
  assert.strictEqual(waiting.$('#customer-empty').hidden, true)
  assert.strictEqual(waiting.$('#delivery-view').hidden, false)
  assert.ok(waiting.$('#rental-fees-need-site').textContent.includes('拠点を選んでください'))
  assert.ok(!waiting.state.calls.some((u) => String(u).includes('/api/rental/delivery_view?')))
  assert.ok(!waiting.state.calls.some((u) => String(u).includes('/api/rental/rental_fees?')))

  const page = await boot('/rental/data-view?customer_id=1&month=2026-12&site_id=all')
  assert.strictEqual(page.$('#customer-empty').hidden, true)
  assert.strictEqual(page.$('#delivery-view').hidden, false)
  assert.strictEqual(page.$('#home').hidden, true)
  assert.strictEqual(page.$('#rental-fees').hidden, false)
  assert.strictEqual(page.$('#rental-fees-month').value, '2026-12')
  assert.ok(page.$('#delivery-view-head').textContent.includes('31'))
  assert.ok(page.$('#delivery-view-rows').textContent.includes('白衣'))
  assert.ok(page.$('#delivery-view-rows').textContent.includes('日別合計'))
  assert.ok(!page.$('#delivery-view-rows').textContent.includes('個人合計'))
  assert.ok(page.state.calls.some((u) => String(u).includes('/api/rental/delivery_view?') && String(u).includes('month=2026-12') && String(u).includes('site_id=all')))

  page.$('[data-delivery-view="person"]').click()
  await settle()
  assert.ok(page.$('#delivery-view-rows').textContent.includes('A1 着用者A'))
  assert.ok(page.$('#delivery-view-rows').textContent.includes('個人合計'))
  assert.ok(page.$('#delivery-view-rows').textContent.includes('部署合計'))
  assert.ok(page.$('#delivery-view-head').textContent.includes('着用者'))

  page.$('[data-delivery-view="product"]').click()
  await settle()
  page.$('[data-delivery-service="レンタル"]').click()
  await settle()
  assert.ok(page.state.calls.some((u) => String(u).includes('service_type=' + encodeURIComponent('レンタル')) || String(u).includes('service_type=レンタル')))
  assert.ok(page.$('#delivery-view-rows').textContent.includes('白衣'))
  assert.ok(!page.$('#delivery-view-rows').textContent.includes('ズボン'))

  page.$('[data-delivery-service="CL"]').click()
  await settle()
  assert.strictEqual(page.$('[data-delivery-service="CL"]').getAttribute('aria-pressed'), 'true')
  assert.ok(page.window.location.search.includes('kind=CL') || page.window.location.search.includes('service_type=CL'))
  for (const next of ['all', 'レンタル', 'リース']) {
    page.$(`[data-delivery-service="${next}"]`).click()
    await settle()
    assert.strictEqual(page.$(`[data-delivery-service="${next}"]`).getAttribute('aria-pressed'), 'true', next)
    assert.strictEqual(page.$('[data-delivery-service="CL"]').getAttribute('aria-pressed'), 'false', next)
    const last = [...page.state.calls].reverse().find((u) => String(u).includes('/api/rental/delivery_view?'))
    assert.ok(String(last).includes('service_type=' + next) || String(last).includes('service_type=' + encodeURIComponent(next)), next)
    page.$('[data-delivery-service="CL"]').click()
    await settle()
  }

  const fromFees = await boot('/rental/data-view?customer_id=1&month=2026-12&service_type=CL&site_id=all')
  assert.strictEqual(fromFees.$('[data-delivery-service="CL"]').getAttribute('aria-pressed'), 'true')
  assert.ok(fromFees.state.calls.some((u) => String(u).includes('service_type=CL')))
  fromFees.$('[data-delivery-service="all"]').click()
  await settle()
  assert.strictEqual(fromFees.$('[data-delivery-service="all"]').getAttribute('aria-pressed'), 'true')
  assert.strictEqual(fromFees.$('[data-delivery-service="CL"]').getAttribute('aria-pressed'), 'false')
  fromFees.$('[data-delivery-service="リース"]').click()
  await settle()
  assert.strictEqual(fromFees.$('[data-delivery-service="リース"]').getAttribute('aria-pressed'), 'true')

  const fees = await boot('/rental/rental-fees?customer_id=1&site_id=site-a')
  fees.$('#rental-fees-month').value = '2026-11'
  fees.$('#rental-fees-month').dispatchEvent(new fees.window.Event('change'))
  await settle()
  assert.ok(fees.state.calls.some((u) => String(u).includes('/api/rental/delivery_view?') && String(u).includes('month=2026-11') && String(u).includes('site_id=site-a')))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
