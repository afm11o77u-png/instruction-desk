'use strict'
/**
 * レンタル料金の顧客確認（jsdom・ダミー応答のみ）。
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

function customersPayload(overrides) {
  return Object.assign({
    month: currentMonth(),
    can_write: true,
    customers: [
      {
        customer_id: 1,
        name: '甲会社',
        closing_day: 20,
        billed: false,
        sites: [
          {
            site_id: 'site-a',
            name: '本店',
            category_name: '北海道',
            closing_day: 20,
            closing_inherited: true,
            billed: false,
          },
          {
            site_id: 'site-b',
            name: '札幌店',
            category_name: '北海道',
            closing_day: 31,
            closing_inherited: false,
            billed: true,
          },
        ],
      },
      {
        customer_id: 3,
        name: '丙会社',
        closing_day: null,
        billed: true,
        sites: [
          {
            site_id: '',
            name: '',
            category_name: '',
            closing_day: null,
            closing_inherited: false,
            billed: true,
          },
        ],
      },
    ],
  }, overrides)
}

function makeFetch(state) {
  return async (url, options) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push({ url: u, options: options || null })
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers,
          products: [],
          handles: [],
          sites: [],
          presets: [],
          common_contracts: [],
          sharedContracts: true,
          canWrite: state.canWrite !== false,
          canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/rental_fees')) {
      return {
        ok: true,
        json: async () => ({
          customer_id: 1,
          month: currentMonth(),
          divisor: 'month_days',
          can_write: true,
          rows: [],
          people: [],
          subtotal: 0,
          tax: 0,
          total: 0,
        }),
      }
    }
    if (u.startsWith('/api/rental/rental_fee_customers')) {
      if (options && options.method === 'POST') {
        const body = options.body ? JSON.parse(options.body) : {}
        state.posts.push(body)
        return { ok: true, json: async () => state.payload }
      }
      return { ok: true, json: async () => state.payload }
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

async function boot(search, { canWrite = true, payload } = {}) {
  const state = {
    calls: [],
    posts: [],
    canWrite,
    payload: payload || customersPayload({ can_write: canWrite }),
  }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270102_barcode_issue_merge2'))
  assert.ok(HTML_RAW.includes('id="rental-fees-customers-btn"'))
  assert.ok(HTML_RAW.includes('id="rental-fees-customers"'))
  const workspace = HTML_RAW.split('id="customer-workspace"')[1]
  assert.ok(workspace.indexOf('id="rental-fees-customers-bar"') < workspace.indexOf('id="rental-fees-customers"'))
  assert.ok(workspace.indexOf('id="rental-fees-customers"') < workspace.indexOf('id="customer-empty"'))
  assert.ok(workspace.indexOf('id="rental-fees-customers"') < workspace.indexOf('id="customer-selected"'))
  assert.ok(HTML_RAW.indexOf('id="rental-fees-customers"') < HTML_RAW.indexOf('id="rental-fees"'))
  assert.ok(CSS.includes('.rental-fees-unbilled'))

  const empty = await boot('/rental/rental-fees')
  assert.strictEqual(empty.$('#customer-empty').hidden, false)
  assert.strictEqual(empty.$('#rental-fees').hidden, true)
  assert.strictEqual(empty.$('#rental-fees-customers-bar').hidden, false)
  assert.strictEqual(empty.$('#rental-fees-customers').hidden, true)
  assert.strictEqual(empty.$('#rental-fees-customers-bar').nextElementSibling.id, 'rental-fees-customers')
  let scrolled = 0
  empty.$('#rental-fees-customers').scrollIntoView = () => { scrolled += 1 }
  empty.$('#rental-fees-customers-btn').click()
  await settle()
  assert.strictEqual(empty.$('#rental-fees-customers').hidden, false)
  assert.ok(scrolled >= 1)
  assert.strictEqual(empty.$('#rental-fees-customers-month').value, currentMonth())
  const listText = empty.$('#rental-fees-customers-rows').textContent
  assert.ok(listText.includes('甲会社'))
  assert.ok(listText.includes('丙会社'))
  assert.ok(listText.includes('未請求'))
  assert.ok(listText.includes('請求済'))
  const unbilled = empty.document.querySelector('[data-rental-fee-customer="1"]')
  const billed = empty.document.querySelector('[data-rental-fee-customer="3"]')
  assert.ok(unbilled.classList.contains('rental-fees-unbilled'))
  assert.ok(!billed.classList.contains('rental-fees-unbilled'))
  assert.ok(!empty.$('#rental-fees-customers-rows').textContent.includes('本店'))
  unbilled.click()
  await settle()
  const opened = empty.$('#rental-fees-customers-rows').textContent
  assert.ok(opened.includes('本店'))
  assert.ok(opened.includes('札幌店'))
  assert.ok(opened.includes('北海道'))
  const siteUnbilled = empty.document.querySelector('[data-rental-fee-site-row="site-a"]')
  const siteBilled = empty.document.querySelector('[data-rental-fee-site-row="site-b"]')
  assert.ok(siteUnbilled.classList.contains('rental-fees-unbilled'))
  assert.ok(!siteBilled.classList.contains('rental-fees-unbilled'))
  const inherited = empty.document.querySelector('[data-rental-fee-closing="1"][data-rental-fee-closing-site="site-a"]')
  assert.strictEqual(inherited.value, '')
  assert.ok(inherited.textContent.includes('会社と同じ'))
  const ownDay = empty.document.querySelector('[data-rental-fee-closing="1"][data-rental-fee-closing-site="site-b"]')
  assert.strictEqual(ownDay.value, '31')
  empty.$('#rental-fees-customers-btn').click()
  await settle()
  assert.strictEqual(empty.$('#rental-fees-customers').hidden, true)

  const withCustomer = await boot('/rental/rental-fees?customer_id=1')
  assert.strictEqual(withCustomer.$('#rental-fees').hidden, false)
  assert.ok(withCustomer.$('#rental-fees-need-site').textContent.includes('拠点を選んでください'))
  assert.ok(!withCustomer.state.calls.some((c) => String(c.url).startsWith('/api/rental/rental_fees')))
  withCustomer.$('#rental-fees-customers-btn').click()
  await settle()
  assert.strictEqual(withCustomer.$('#rental-fees-customers').hidden, false)
  assert.ok(withCustomer.$('#rental-fees-customers-rows').textContent.includes('甲会社'))
  assert.ok(withCustomer.state.calls.some((c) => String(c.url).startsWith('/api/rental/rental_fee_customers')))

  const overview = await boot('/rental')
  assert.strictEqual(overview.$('#rental-fees-customers-bar').hidden, true)

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
