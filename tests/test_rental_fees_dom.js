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
      { id: 1, name: '在籍太郎', show_detail: false, department: '営業部', rental_contract_ids: [10] },
      { id: 2, name: '途中入社', show_detail: true, department: '営業部', rental_contract_ids: [10] },
      { id: 3, name: '未設定花子', show_detail: true, department: '営業部', rental_contract_ids: [10] },
      { id: 4, name: '満額次郎', show_detail: false, department: '営業部', rental_contract_ids: [10] },
      { id: 5, name: '別契約三郎', show_detail: false, department: '総務部', rental_contract_ids: [11] },
    ],
    rows: [
      {
        department: '営業部',
        contract_id: 10,
        contract_name: '夏レンタル',
        monthly_fee: 10001,
        headcount: 4,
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
            monthly_fee: 10001,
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
            monthly_fee: null,
            fee_unset: true,
            amount: null,
            prorated: false,
          },
        ],
        members: [
          {
            id: 1,
            name: '在籍太郎',
            employee_code: 'A1',
            period_start: '2026-12-01',
            period_end: '2026-12-31',
            wearer_monthly_fee: null,
            monthly_fee: 10001,
            fee_unset: false,
            amount: 10001,
            prorated: false,
          },
          {
            id: 2,
            name: '途中入社',
            employee_code: 'B1',
            period_start: '2026-12-10',
            period_end: '2026-12-31',
            wearer_monthly_fee: null,
            monthly_fee: 10001,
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
            monthly_fee: null,
            fee_unset: true,
            amount: null,
            prorated: false,
          },
          {
            id: 4,
            name: '満額次郎',
            employee_code: 'D4',
            period_start: '2026-12-01',
            period_end: '2026-12-31',
            wearer_monthly_fee: 9000,
            monthly_fee: 9000,
            fee_unset: false,
            amount: 9000,
            prorated: false,
          },
        ],
      },
      {
        department: '総務部',
        contract_id: 11,
        contract_name: '冬レンタル',
        monthly_fee: 8000,
        headcount: 1,
        adjustment: 0,
        subtotal: 8000,
        people: [],
        members: [
          {
            id: 5,
            name: '別契約三郎',
            employee_code: 'E5',
            period_start: '2026-12-01',
            period_end: '2026-12-31',
            wearer_monthly_fee: null,
            monthly_fee: 8000,
            fee_unset: false,
            amount: 8000,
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
        if (body.action === 'save_wearer_fee') {
          const apply = (person) => {
            if (Number(person.id) !== Number(body.wearer_id)) return person
            const next = Object.assign({}, person, {
              wearer_monthly_fee: body.monthly_fee,
              monthly_fee: body.monthly_fee == null ? person.monthly_fee : body.monthly_fee,
              show_detail: true,
            })
            return next
          }
          state.payload.people = (state.payload.people || []).map(apply)
          state.payload.rows = (state.payload.rows || []).map((row) => {
            const members = (row.members || []).map(apply)
            const people = members.filter((person) => person.show_detail || (row.people || []).some((item) => Number(item.id) === Number(person.id)))
            return Object.assign({}, row, { members, people })
          })
        }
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261227_unit_transfer_batch'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261227_unit_transfer_batch'))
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
  assert.ok(!opened.includes('満額次郎'))
  assert.ok(!opened.includes('別契約三郎'))
  assert.ok(page.document.querySelector('[data-rental-period-start="2"]'))
  assert.ok(page.document.querySelector('[data-rental-period-end="2"]'))
  assert.ok(page.document.querySelector('[data-rental-fee-pick]'))
  assert.strictEqual(page.$('#rental-fees-wearer-pick').open, false)

  page.document.querySelector('[data-rental-fee-pick]').click()
  await settle()
  assert.strictEqual(page.$('#rental-fees-wearer-pick').open, true)
  const pickText = page.$('#rental-fees-wearer-pick-list').textContent
  assert.ok(pickText.includes('在籍太郎'))
  assert.ok(pickText.includes('満額次郎'))
  assert.ok(pickText.includes('途中入社'))
  assert.ok(!pickText.includes('別契約三郎'))
  page.$('#rental-fees-wearer-pick-search').value = '満額'
  page.$('#rental-fees-wearer-pick-search').dispatchEvent(new page.window.Event('input'))
  await settle()
  const filtered = page.$('#rental-fees-wearer-pick-list').textContent
  assert.ok(filtered.includes('満額次郎'))
  assert.ok(!filtered.includes('在籍太郎'))
  page.document.querySelector('[data-rental-fee-pick-wearer="4"]').click()
  await settle()
  assert.strictEqual(page.$('#rental-fees-wearer-pick').open, false)
  const afterPick = page.$('#rental-fees-rows').textContent
  assert.ok(afterPick.includes('満額次郎'))
  assert.ok(!afterPick.includes('在籍太郎'))
  const feeInput = page.document.querySelector('[data-rental-wearer-fee="4"]')
  assert.ok(feeInput)
  assert.strictEqual(feeInput.value, '9000')
  assert.strictEqual(page.document.querySelector('[data-rental-period-start="4"]').value, '2026-12-01')
  assert.strictEqual(page.document.querySelector('[data-rental-period-end="4"]').value, '2026-12-31')

  page.document.querySelector('[data-rental-fee-pick]').click()
  await settle()
  page.$('#rental-fees-wearer-pick-search').value = ''
  page.$('#rental-fees-wearer-pick-search').dispatchEvent(new page.window.Event('input'))
  page.document.querySelector('[data-rental-fee-pick-wearer="1"]').click()
  await settle()
  const blankFee = page.document.querySelector('[data-rental-wearer-fee="1"]')
  assert.ok(blankFee)
  assert.strictEqual(blankFee.value, '')
  assert.ok(page.$('#rental-fees-rows').textContent.includes('契約の月額'))
  blankFee.value = '7500'
  blankFee.dispatchEvent(new page.window.Event('change', { bubbles: true }))
  await settle()
  assert.ok(page.state.posts.some((body) => body.action === 'save_wearer_fee' && body.wearer_id === 1 && body.monthly_fee === 7500))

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
  assert.ok(!readonly.document.querySelector('[data-rental-fee-pick]'))
  assert.ok(!readonly.document.querySelector('[data-rental-wearer-fee]'))
  assert.ok(readonly.$('#rental-fees-rows').textContent.includes('途中入社'))
  assert.ok(!readonly.$('#rental-fees-rows').textContent.includes('在籍太郎'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
