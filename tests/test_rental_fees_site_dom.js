'use strict'
/**
 * レンタル料金の拠点絞り込み（jsdom・ダミー応答のみ）。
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
const sites = [
  { id: 'site-a', customer_id: 1, name: '本店' },
  { id: 'site-b', customer_id: 1, name: '札幌店' },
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

function payloadFor(siteId) {
  const allPeople = [
    { id: 1, name: '本店太郎', show_detail: false, department: '営業部', rental_contract_ids: [10], site_id: 'site-a' },
    { id: 2, name: '札幌花子', show_detail: false, department: '営業部', rental_contract_ids: [10], site_id: 'site-b' },
    { id: 3, name: '未設定次郎', show_detail: false, department: '営業部', rental_contract_ids: [10], site_id: '' },
  ]
  const people = !siteId || siteId === 'all'
    ? allPeople
    : siteId === '__unassigned__'
      ? allPeople.filter((p) => !p.site_id)
      : allPeople.filter((p) => p.site_id === siteId)
  const subtotal = people.length * 10000
  const tax = Math.floor(subtotal * 0.1)
  return {
    customer_id: 1,
    month: currentMonth(),
    month_days: 31,
    divisor: 'month_days',
    divisor_days: 31,
    can_write: true,
    site_id: siteId || 'all',
    site_unassigned: 1,
    subtotal,
    tax,
    total: subtotal + tax,
    people,
    rows: [{
      department: '営業部',
      contract_id: 10,
      contract_name: '夏レンタル',
      service_type: 'レンタル',
      monthly_fee: 10000,
      headcount: people.length,
      adjustment: 0,
      subtotal,
      people: [],
      members: people,
    }],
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
          customers, products: [], handles: [], sites, presets: [],
          common_contracts: [], sharedContracts: true, canWrite: true,
          canImport: false, user: { name: 'テスト' },
        }),
      }
    }
    if (u.startsWith('/api/rental/rental_fees')) {
      const q = new URL(u, 'http://local').searchParams
      return { ok: true, json: async () => payloadFor(q.get('site_id') || 'all') }
    }
    if (u.startsWith('/api/rental/delivery_view')) {
      return { ok: true, json: async () => ({ month: currentMonth(), days: [], product_rows: [], person_groups: [], daily_totals: [], grand_total: 0, site_id: 'all' }) }
    }
    if (u.startsWith('/api/rental/rental_invoice')) {
      return { ok: true, json: async () => ({ status: 'draft', scope: 'site', sites: [], people: [], cleaning_rows: [], subtotal: 0, tax: 0, total: 0, can_write: true, site_name: 'すべて' }) }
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
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('id="rental-fees-site-btn"'))
  assert.ok(!HTML_RAW.includes('日割りの調整額'))
  const page = await boot('/rental/rental-fees?customer_id=1')
  assert.strictEqual(page.$('#error').textContent, '', page.$('#error').textContent)
  assert.strictEqual(page.$('#rental-fees-site-btn').textContent, '拠点：すべて ▾')
  const feeHeaders = Array.from(page.document.querySelectorAll('#rental-fees-monthly thead th')).map((th) => th.textContent.trim())
  assert.deepStrictEqual(feeHeaders, ['', '部署', '取引区分', '契約', '月額', '対象人数', '小計'])
  assert.ok(page.$('#rental-fees-rows').textContent.includes('レンタル'))
  assert.ok(page.$('#rental-fees-subtotal').textContent.includes('30,000'))
  assert.ok(page.$('#rental-fees-tax').textContent.includes('3,000'))
  assert.ok(page.$('#rental-fees-total').textContent.includes('33,000'))
  assert.ok(page.$('#rental-fees-rows').textContent.includes('3'))
  assert.ok(!page.state.calls.some((u) => String(u).includes('site_id=')))

  page.$('#rental-fees-site-btn').click()
  assert.strictEqual(page.$('#rental-fees-site-pop').hidden, false)
  const options = [...page.document.querySelectorAll('#rental-fees-site-options [data-rental-fees-site]')].map((el) => el.textContent)
  assert.deepStrictEqual(options, ['すべて', '本店', '札幌店', '拠点未設定'])
  page.$('#rental-fees-site-search').value = '札'
  page.$('#rental-fees-site-search').dispatchEvent(new page.window.Event('input', { bubbles: true }))
  const filtered = [...page.document.querySelectorAll('#rental-fees-site-options [data-rental-fees-site]')].map((el) => el.textContent)
  assert.deepStrictEqual(filtered, ['札幌店'])

  page.document.querySelector('[data-rental-fees-site="site-b"]').click()
  await settle()
  assert.strictEqual(page.$('#rental-fees-site-btn').textContent, '拠点：札幌店 ▾')
  assert.ok(page.state.calls.some((u) => String(u).includes('site_id=site-b')))
  assert.ok(page.$('#rental-fees-subtotal').textContent.includes('10,000'))
  assert.ok(page.$('#rental-fees-tax').textContent.includes('1,000'))
  assert.ok(page.$('#rental-fees-total').textContent.includes('11,000'))
  page.document.querySelector('.rental-fees-department').click()
  await settle()
  const opened = page.$('#rental-fees-rows').textContent
  assert.ok(opened.includes('札幌花子'), opened)
  assert.ok(!opened.includes('本店太郎'), opened)
  assert.ok(!opened.includes('未設定次郎'), opened)
  assert.strictEqual(page.document.querySelector('.rental-fees-detail td').getAttribute('colspan'), '7')
  assert.ok(page.$('#rental-fees-rows').textContent.includes('10,000'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
