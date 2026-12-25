'use strict'
/**
 * レンタル料金画面（jsdom・ダミー応答のみ）。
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

function feePayload(overrides) {
  return Object.assign({
    customer_id: 1,
    month: currentMonth(),
    month_days: 31,
    divisor: 'month_days',
    divisor_days: 31,
    can_write: true,
    subtotal: 10001,
    tax: 1000,
    total: 11001,
    people: [
      { id: 1, name: '在籍太郎', show_detail: false },
      { id: 2, name: '途中入社', show_detail: true },
      { id: 3, name: '未設定花子', show_detail: true },
    ],
    rows: [
      {
        department: '営業部',
        contract_id: 10,
        contract_name: '夏レンタル',
        monthly_fee: 10001,
        headcount: 3,
        adjustment: -1000,
        subtotal: 10001,
        people: [
          {
            id: 2,
            name: '途中入社',
            employee_code: 'B1',
            period_start: '2026-12-10',
            period_end: '2026-12-31',
            wearer_monthly_fee: null,
            fee_unset: false,
            amount: 7097,
            prorated: true,
          },
          {
            id: 3,
            name: '未設定花子',
            employee_code: 'C2',
            period_start: '2026-12-01',
            period_end: '2026-12-31',
            wearer_monthly_fee: null,
            fee_unset: true,
            amount: null,
            prorated: false,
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
      if (options && options.method === 'POST') {
        const body = options.body ? JSON.parse(options.body) : {}
        state.posts.push(body)
        if (body.action === 'save_divisor') state.payload.divisor = body.divisor
        return { ok: true, json: async () => state.payload }
      }
      return { ok: true, json: async () => state.payload }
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
    payload: payload || feePayload({ can_write: canWrite }),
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261226_rental_fees'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261226_rental_fees'))
  assert.ok(HTML_RAW.includes('>レンタル料金</a>'))
  const menu = HTML_RAW.split('id="customer-nav"')[1].split('</div>')[0]
  assert.ok(menu.indexOf('異動一覧') < menu.indexOf('レンタル料金'))
  assert.ok(CSS.includes('.rental-fees-toolbar'))

  const empty = await boot('/rental/rental-fees')
  assert.strictEqual(empty.document.title, 'レンタル料金 | 指示書デスク')
  assert.strictEqual(empty.$('#customer-empty').hidden, false)
  assert.strictEqual(empty.$('#rental-fees').hidden, true)
  assert.ok(!empty.state.calls.some((c) => String(c.url).startsWith('/api/rental/wearer_roster')))

  const page = await boot('/rental/rental-fees?customer_id=1')
  assert.strictEqual(page.$('#customer-empty').hidden, true)
  assert.strictEqual(page.$('#rental-fees').hidden, false)
  assert.strictEqual(page.$('#home').hidden, true)
  assert.strictEqual(page.$('#ledger').hidden, true)
  assert.strictEqual(page.$('#rental-fees-month').value, currentMonth())
  assert.strictEqual(page.$('#rental-fees-divisor').value, 'month_days')
  const tableText = page.$('#rental-fees-rows').textContent
  assert.ok(tableText.includes('営業部'))
  assert.ok(tableText.includes('夏レンタル'))
  assert.ok(!tableText.includes('在籍太郎'))
  assert.ok(!tableText.includes('途中入社'))
  assert.ok(page.$('#rental-fees-subtotal').textContent.includes('10,001'))
  assert.ok(page.$('#rental-fees-tax').textContent.includes('1,000'))
  assert.ok(page.$('#rental-fees-total').textContent.includes('11,001'))
  assert.ok(!page.state.calls.some((c) => String(c.url).startsWith('/api/rental/wearer_roster')))

  page.document.querySelector('[data-rental-fee-toggle]').click()
  await settle()
  const opened = page.$('#rental-fees-rows').textContent
  assert.ok(opened.includes('途中入社'))
  assert.ok(opened.includes('未設定花子'))
  assert.ok(opened.includes('料金未設定'))
  assert.ok(!opened.includes('在籍太郎'))
  assert.ok(page.document.querySelector('[data-rental-period-start="2"]'))
  assert.ok(page.document.querySelector('[data-rental-period-end="2"]'))

  page.$('#rental-fees-divisor').value = 'thirty'
  page.$('#rental-fees-divisor').dispatchEvent(new page.window.Event('change'))
  await settle()
  assert.ok(page.state.posts.some((body) => body.action === 'save_divisor' && body.divisor === 'thirty'))

  const readonly = await boot('/rental/rental-fees?customer_id=1', { canWrite: false })
  assert.strictEqual(readonly.$('#rental-fees-divisor').disabled, true)
  assert.ok(!readonly.document.querySelector('[data-rental-contract-fee]'))
  readonly.document.querySelector('[data-rental-fee-toggle]').click()
  await settle()
  assert.ok(!readonly.document.querySelector('[data-rental-period-start]'))
  assert.ok(readonly.$('#rental-fees-rows').textContent.includes('途中入社'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
