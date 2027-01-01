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
      { id: 6, name: 'リース花子', show_detail: false, department: '営業部', rental_contract_ids: [12] },
    ],
    rows: [
      {
        department: '営業部',
        contract_id: 10,
        contract_name: '夏レンタル',
        service_type: 'レンタル',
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
        service_type: 'レンタル',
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
      {
        department: '営業部',
        contract_id: 12,
        contract_name: '春リース',
        service_type: 'リース',
        monthly_fee: 7000,
        headcount: 1,
        adjustment: 0,
        subtotal: 7000,
        people: [],
        members: [
          {
            id: 6,
            name: 'リース花子',
            employee_code: 'F6',
            period_start: '2026-12-01',
            period_end: '2026-12-31',
            wearer_monthly_fee: null,
            monthly_fee: 7000,
            fee_unset: false,
            amount: 7000,
            prorated: false,
          },
        ],
      },
    ],
  }, overrides)
}

function applyPerson(person, item, contractFee) {
  if (Number(person.id) !== Number(item.wearer_id)) return person
  const next = Object.assign({}, person)
  if (item.fee_changed) {
    const fee = item.monthly_fee
    if (fee == null || (person.wearer_monthly_fee == null && Number(fee) === Number(contractFee))) {
      next.wearer_monthly_fee = null
      next.monthly_fee = contractFee
    } else if (Number(fee) === Number(contractFee)) {
      next.wearer_monthly_fee = null
      next.monthly_fee = contractFee
    } else {
      next.wearer_monthly_fee = fee
      next.monthly_fee = fee
    }
  }
  if (item.period_changed) {
    next.period_start = item.start_date
    next.period_end = item.end_date
  }
  return next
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
          sites: [{ id: 'site-a', customer_id: 1, name: '本店' }],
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
      const parsed = new URL(u, 'http://local')
      let kind = parsed.searchParams.get('kind') || 'レンタル'
      if (options && options.method === 'POST') {
        const body = options.body ? JSON.parse(options.body) : {}
        kind = body.kind || kind
        state.posts.push(body)
        if (body.action === 'save_divisor') state.payload.divisor = body.divisor
        if (body.action === 'save_contract_fee') {
          state.payload.rows = (state.payload.rows || []).map((row) => (
            Number(row.contract_id) === Number(body.contract_id)
              ? Object.assign({}, row, { monthly_fee: body.monthly_fee })
              : row
          ))
        }
        if (body.action === 'save_people') {
          const items = body.people || []
          state.payload.rows = (state.payload.rows || []).map((row) => {
            const members = (row.members || []).map((person) => {
              const item = items.find((entry) => Number(entry.wearer_id) === Number(person.id))
              return item ? applyPerson(person, item, row.monthly_fee) : person
            })
            return Object.assign({}, row, { members })
          })
        }
      }
      const rows = (state.payload.rows || []).filter((row) => {
        if (kind === 'CL') return false
        if (kind === 'リース') return row.service_type === 'リース'
        return row.service_type !== 'リース'
      })
      return {
        ok: true,
        json: async () => Object.assign({}, state.payload, {
          kind,
          rows,
          monthly_subtotal: state.payload.subtotal,
          cleaning_rows: kind === 'レンタル' ? [] : (state.payload.cleaning_rows || []),
        }),
      }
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
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20270101_exchange_pending_btn'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20270101_exchange_pending_btn'))
  assert.ok(HTML_RAW.includes('>料金・請求</a>'))
  const menu = HTML_RAW.split('id="customer-nav"')[1].split('</div>')[0]
  assert.ok(menu.indexOf('異動処理') < menu.indexOf('>料金・請求</a>'))
  assert.ok(CSS.includes('.rental-fees-toolbar'))
  assert.ok(!HTML_RAW.includes('id="rental-fees-wearer-pick"'))
  assert.ok(!HTML_RAW.includes('data-rental-fee-pick'))
  assert.ok(!HTML_RAW.includes('日割りの調整額'))
  assert.ok(HTML_RAW.includes('<th>取引区分</th>'))
  assert.ok(HTML_RAW.includes('data-rental-fee-kind="レンタル"'))
  assert.ok(HTML_RAW.includes('data-rental-fee-kind="リース"'))
  assert.ok(HTML_RAW.includes('data-rental-fee-kind="CL"'))

  const empty = await boot('/rental/rental-fees')
  assert.strictEqual(empty.document.title, '料金・請求 | 指示書デスク')
  assert.strictEqual(empty.$('#customer-empty').hidden, false)
  assert.strictEqual(empty.$('#rental-fees').hidden, true)
  assert.ok(!empty.state.calls.some((c) => String(c.url).startsWith('/api/rental/wearer_roster')))

  const waiting = await boot('/rental/rental-fees?customer_id=1')
  assert.strictEqual(waiting.$('#customer-empty').hidden, true)
  assert.strictEqual(waiting.$('#rental-fees').hidden, false)
  assert.ok(waiting.$('#rental-fees-need-site').textContent.includes('拠点を選んでください'))
  assert.ok(!waiting.state.calls.some((c) => String(c.url).startsWith('/api/rental/rental_fees')))
  assert.ok(!waiting.state.calls.some((c) => String(c.url).startsWith('/api/rental/delivery_view')))

  const page = await boot('/rental/rental-fees?customer_id=1&site_id=all')
  assert.strictEqual(page.$('#customer-empty').hidden, true)
  assert.strictEqual(page.$('#rental-fees').hidden, false)
  assert.strictEqual(page.$('#home').hidden, true)
  assert.strictEqual(page.$('#ledger').hidden, true)
  assert.strictEqual(page.$('#rental-fees-month').value, currentMonth())
  assert.strictEqual(page.$('#rental-fees-divisor').value, 'month_days')
  const tableText = page.$('#rental-fees-rows').textContent
  const feeHeaders = Array.from(page.document.querySelectorAll('#rental-fees-monthly thead th')).map((th) => th.textContent.trim())
  assert.deepStrictEqual(feeHeaders, ['', '部署', '取引区分', '契約', '月額', '対象人数', '小計'])
  assert.ok(!feeHeaders.includes('日割りの調整額'))
  assert.ok(tableText.includes('営業部'))
  assert.ok(tableText.includes('夏レンタル'))
  assert.ok(tableText.includes('レンタル'))
  assert.ok(!tableText.includes('春リース'))
  assert.ok(!tableText.includes('在籍太郎'))
  assert.ok(!tableText.includes('途中入社'))
  assert.ok(!tableText.includes('リース花子'))
  const rentalRow = page.document.querySelector('[data-rental-fee-row]')
  assert.strictEqual(rentalRow.querySelectorAll('td').length, 7)
  assert.ok(rentalRow.textContent.includes('10,001'))
  assert.ok(!rentalRow.textContent.includes('-1,000'))
  assert.ok(page.$('#rental-fees-subtotal').textContent.includes('10,001'))
  assert.ok(page.$('#rental-fees-tax').textContent.includes('1,000'))
  assert.ok(page.$('#rental-fees-total').textContent.includes('11,001'))
  assert.ok(!page.state.calls.some((c) => String(c.url).startsWith('/api/rental/wearer_roster')))

  const emptyRows = await boot('/rental/rental-fees?customer_id=1&site_id=all', {
    payload: feePayload({ rows: [], people: [], subtotal: 0, tax: 0, total: 0 }),
  })
  const emptyCell = emptyRows.$('#rental-fees-rows td.empty')
  assert.strictEqual(emptyCell.getAttribute('colspan'), '7')
  assert.ok(emptyCell.textContent.includes('表示できるレンタル契約がありません。'))

  page.document.querySelector('.rental-fees-department').click()
  await settle()
  const opened = page.$('#rental-fees-rows').textContent
  assert.ok(opened.includes('在籍太郎'))
  assert.ok(opened.includes('途中入社'))
  assert.ok(opened.includes('未設定花子'))
  assert.ok(opened.includes('満額次郎'))
  assert.ok(opened.includes('料金未設定'))
  assert.ok(!opened.includes('別契約三郎'))
  assert.ok(!opened.includes('この行で確認する対象者はいません。'))
  assert.ok(!page.document.querySelector('[data-rental-fee-pick]'))
  assert.ok(!page.$('#rental-fees-wearer-pick'))
  assert.ok(!opened.includes('着用者を選ぶ'))
  const headers = Array.from(page.document.querySelectorAll('.rental-fees-people th')).map((th) => th.textContent)
  assert.deepStrictEqual(headers, ['名前', '管理番号', '開始日', '終了日', '着用者の月額', '金額'])
  assert.strictEqual(page.document.querySelector('.rental-fees-detail td').getAttribute('colspan'), '7')
  assert.strictEqual(page.document.querySelectorAll('[data-rental-fee-person]').length, 4)
  assert.strictEqual(page.document.querySelector('[data-rental-wearer-fee="1"]').value, '10001')
  assert.strictEqual(page.document.querySelector('[data-rental-wearer-fee="2"]').value, '10001')
  assert.strictEqual(page.document.querySelector('[data-rental-wearer-fee="3"]').value, '')
  assert.strictEqual(page.document.querySelector('[data-rental-wearer-fee="4"]').value, '9000')
  assert.strictEqual(page.document.querySelector('[data-rental-period-start="2"]').value, '2026-12-10')
  assert.strictEqual(page.document.querySelector('[data-rental-period-end="2"]').value, '2026-12-31')
  assert.strictEqual(page.document.querySelectorAll('[data-rental-fee-save]').length, 1)

  const feeInput = page.document.querySelector('[data-rental-wearer-fee="1"]')
  feeInput.value = '7500'
  feeInput.dispatchEvent(new page.window.Event('change', { bubbles: true }))
  feeInput.dispatchEvent(new page.window.Event('blur', { bubbles: true }))
  await settle()
  assert.strictEqual(page.state.posts.length, 0)
  assert.strictEqual(page.document.querySelector('[data-rental-wearer-fee="1"]').value, '7500')

  const startInput = page.document.querySelector('[data-rental-period-start="2"]')
  startInput.value = '2026-12-15'
  startInput.dispatchEvent(new page.window.Event('change', { bubbles: true }))
  await settle()
  assert.strictEqual(page.state.posts.length, 0)

  page.document.querySelector('[data-rental-fee-save]').click()
  await settle()
  assert.strictEqual(page.state.posts.length, 1)
  const saved = page.state.posts[0]
  assert.strictEqual(saved.action, 'save_people')
  assert.strictEqual(saved.people.length, 2)
  const savedIds = saved.people.map((item) => item.wearer_id).sort()
  assert.deepStrictEqual(savedIds, [1, 2])
  const savedFirst = saved.people.find((item) => item.wearer_id === 1)
  assert.strictEqual(savedFirst.fee_changed, true)
  assert.strictEqual(savedFirst.monthly_fee, 7500)
  assert.ok(!savedFirst.period_changed)
  const savedSecond = saved.people.find((item) => item.wearer_id === 2)
  assert.ok(!savedSecond.fee_changed)
  assert.strictEqual(savedSecond.period_changed, true)
  assert.strictEqual(savedSecond.start_date, '2026-12-15')
  assert.ok(page.document.querySelector('[data-rental-fee-detail]'))
  assert.ok(page.$('#rental-fees-rows').textContent.includes('在籍太郎'))
  assert.strictEqual(page.document.querySelector('[data-rental-wearer-fee="1"]').value, '7500')

  const sameFee = page.document.querySelector('[data-rental-wearer-fee="2"]')
  assert.strictEqual(sameFee.value, '10001')
  page.document.querySelector('[data-rental-fee-save]').click()
  await settle()
  const lastSave = page.state.posts[page.state.posts.length - 1]
  assert.strictEqual(lastSave.action, 'save_people')
  assert.deepStrictEqual(lastSave.people, [])
  assert.ok(!page.state.posts.some((body) => (body.people || []).some((item) => item.wearer_id === 2 && item.fee_changed)))

  page.document.querySelector('.rental-fees-department').click()
  await settle()
  assert.ok(!page.$('#rental-fees-rows').textContent.includes('在籍太郎'))

  page.document.querySelector('[data-rental-fee-toggle]').click()
  await settle()
  assert.ok(page.$('#rental-fees-rows').textContent.includes('満額次郎'))

  page.$('#rental-fees-divisor').value = 'thirty'
  page.$('#rental-fees-divisor').dispatchEvent(new page.window.Event('change'))
  await settle()
  assert.ok(page.state.posts.some((body) => body.action === 'save_divisor' && body.divisor === 'thirty'))

  page.document.querySelector('[data-rental-fee-kind="リース"]').click()
  await settle()
  assert.strictEqual(page.document.querySelector('[data-rental-fee-kind="リース"]').getAttribute('aria-pressed'), 'true')
  assert.ok(page.$('#rental-fees-rows').textContent.includes('春リース'))
  assert.strictEqual(page.$('#rental-fees-cleaning').hidden, false)
  const leaseFee = page.document.querySelector('[data-rental-contract-fee="12"]')
  leaseFee.value = '7500'
  leaseFee.dispatchEvent(new page.window.Event('change', { bubbles: true }))
  await settle()
  assert.ok(page.state.posts.some((body) => (
    body.action === 'save_contract_fee' && Number(body.contract_id) === 12 && Number(body.monthly_fee) === 7500
  )))
  assert.strictEqual(page.document.querySelector('[data-rental-contract-fee="12"]').value, '7500')

  const readonly = await boot('/rental/rental-fees?customer_id=1&site_id=all', { canWrite: false })
  assert.strictEqual(readonly.$('#rental-fees-divisor').disabled, true)
  assert.ok(!readonly.document.querySelector('[data-rental-contract-fee]'))
  readonly.document.querySelector('.rental-fees-department').click()
  await settle()
  assert.ok(!readonly.document.querySelector('[data-rental-period-start]'))
  assert.ok(!readonly.document.querySelector('[data-rental-fee-pick]'))
  assert.ok(!readonly.document.querySelector('[data-rental-wearer-fee]'))
  assert.ok(!readonly.document.querySelector('[data-rental-fee-save]'))
  assert.ok(readonly.$('#rental-fees-rows').textContent.includes('途中入社'))
  assert.ok(readonly.$('#rental-fees-rows').textContent.includes('在籍太郎'))
  assert.ok(readonly.$('#rental-fees-rows').textContent.includes('満額次郎'))
  assert.ok(!readonly.$('#rental-fees-rows').textContent.includes('着用者を選ぶ'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
