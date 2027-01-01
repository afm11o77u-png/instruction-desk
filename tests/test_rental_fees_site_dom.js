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

function payloadFor(siteId, department) {
  const allPeople = [
    { id: 1, name: '本店太郎', show_detail: false, department: '営業部', rental_contract_ids: [10], site_id: 'site-a' },
    { id: 2, name: '札幌花子', show_detail: false, department: '営業部', rental_contract_ids: [10], site_id: 'site-b' },
    { id: 3, name: '未設定次郎', show_detail: false, department: '営業部', rental_contract_ids: [10], site_id: '' },
    { id: 4, name: '本店総務', show_detail: false, department: '総務部', rental_contract_ids: [10], site_id: 'site-a' },
    { id: 5, name: '札幌経理', show_detail: false, department: '経理部', rental_contract_ids: [10], site_id: 'site-b' },
  ]
  const sitePeople = !siteId || siteId === 'all'
    ? allPeople
    : siteId === '__unassigned__'
      ? allPeople.filter((p) => !p.site_id)
      : allPeople.filter((p) => p.site_id === siteId)
  const departments = [...new Set(sitePeople.map((p) => p.department).filter(Boolean))]
  const people = !department || department === 'all'
    ? sitePeople
    : sitePeople.filter((p) => p.department === department)
  const subtotal = people.length * 10000
  const tax = Math.floor(subtotal * 0.1)
  const rowsByDept = {}
  people.forEach((person) => {
    const key = person.department
    if (!rowsByDept[key]) {
      rowsByDept[key] = {
        department: key,
        contract_id: 10,
        contract_name: '夏レンタル',
        service_type: 'レンタル',
        monthly_fee: 10000,
        headcount: 0,
        adjustment: 0,
        subtotal: 0,
        people: [],
        members: [],
      }
    }
    rowsByDept[key].members.push(person)
    rowsByDept[key].headcount += 1
    rowsByDept[key].subtotal += 10000
  })
  return {
    customer_id: 1,
    month: currentMonth(),
    month_days: 31,
    divisor: 'month_days',
    divisor_days: 31,
    can_write: true,
    site_id: siteId || 'all',
    site_unassigned: 1,
    department: department || 'all',
    departments,
    department_unassigned: 0,
    subtotal,
    tax,
    total: subtotal + tax,
    people,
    rows: Object.values(rowsByDept),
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
      return { ok: true, json: async () => payloadFor(q.get('site_id') || 'all', q.get('department') || 'all') }
    }
    if (u.startsWith('/api/rental/delivery_view')) {
      const q = new URL(u, 'http://local').searchParams
      return { ok: true, json: async () => ({ month: currentMonth(), days: [], product_rows: [], person_groups: [], daily_totals: [], grand_total: 0, site_id: q.get('site_id') || 'all', department: q.get('department') || 'all' }) }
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
  assert.ok(HTML_RAW.includes('id="rental-fees-department-btn"'))
  assert.ok(HTML_RAW.includes('拠点を選んでください'))
  assert.ok(!HTML_RAW.includes('日割りの調整額'))
  const page = await boot('/rental/rental-fees?customer_id=1')
  assert.strictEqual(page.$('#error').textContent, '', page.$('#error').textContent)
  assert.strictEqual(page.$('#rental-fees-site-btn').textContent, '拠点：選んでください ▾')
  assert.strictEqual(page.$('#rental-fees-department-btn').textContent, '部署：すべて ▾')
  assert.strictEqual(page.$('#rental-fees-need-site').hidden, false)
  assert.ok(page.$('#rental-fees-need-site').textContent.includes('拠点を選んでください'))
  assert.strictEqual(page.$('#rental-fees-monthly').hidden, true)
  assert.ok(!page.$('#rental-fees-rows').textContent.includes('夏レンタル'))
  assert.ok(!page.state.calls.some((u) => String(u).includes('/api/rental/rental_fees')))
  assert.ok(!page.state.calls.some((u) => String(u).includes('/api/rental/delivery_view')))
  assert.ok(!page.state.calls.some((u) => String(u).includes('/api/rental/rental_invoice')))

  page.$('#rental-fees-site-btn').click()
  assert.strictEqual(page.$('#rental-fees-site-pop').hidden, false)
  const options = [...page.document.querySelectorAll('#rental-fees-site-options [data-rental-fees-site]')].map((el) => el.textContent)
  assert.deepStrictEqual(options, ['本店', '札幌店', '拠点未設定', 'すべて'])
  page.$('#rental-fees-site-search').value = '札'
  page.$('#rental-fees-site-search').dispatchEvent(new page.window.Event('input', { bubbles: true }))
  const filtered = [...page.document.querySelectorAll('#rental-fees-site-options [data-rental-fees-site]')].map((el) => el.textContent)
  assert.deepStrictEqual(filtered, ['札幌店'])

  page.document.querySelector('[data-rental-fees-site="site-b"]').click()
  await settle()
  assert.strictEqual(page.$('#rental-fees-site-btn').textContent, '拠点：札幌店 ▾')
  assert.strictEqual(page.$('#rental-fees-need-site').hidden, true)
  assert.ok(page.state.calls.some((u) => String(u).includes('/api/rental/rental_fees?') && String(u).includes('site_id=site-b')))
  assert.ok(page.state.calls.some((u) => String(u).includes('/api/rental/delivery_view?') && String(u).includes('site_id=site-b')))
  assert.ok(!page.state.calls.some((u) => String(u).includes('/api/rental/rental_fees?') && !String(u).includes('site_id=')))
  const feeHeaders = Array.from(page.document.querySelectorAll('#rental-fees-monthly thead th')).map((th) => th.textContent.trim())
  assert.deepStrictEqual(feeHeaders, ['', '部署', '取引区分', '契約', '月額', '対象人数', '小計'])
  assert.ok(page.$('#rental-fees-rows').textContent.includes('レンタル'))
  assert.ok(page.$('#rental-fees-subtotal').textContent.includes('20,000'))
  page.$('#rental-fees-department-btn').click()
  const deptOptions = [...page.document.querySelectorAll('#rental-fees-department-options [data-rental-fees-department]')].map((el) => el.textContent)
  assert.deepStrictEqual(deptOptions, ['すべて', '営業部', '経理部'])
  assert.ok(!deptOptions.includes('総務部'))
  page.document.querySelector('[data-rental-fees-department="経理部"]').click()
  await settle()
  assert.strictEqual(page.$('#rental-fees-department-btn').textContent, '部署：経理部 ▾')
  assert.ok(page.state.calls.some((u) => String(u).includes('site_id=site-b') && String(u).includes('department=' + encodeURIComponent('経理部'))))
  assert.ok(page.$('#rental-fees-rows').textContent.includes('経理部'))
  assert.ok(!page.$('#rental-fees-rows').textContent.includes('営業部'))
  assert.ok(page.$('#rental-fees-subtotal').textContent.includes('10,000'))
  page.document.querySelector('.rental-fees-department').click()
  await settle()
  const opened = page.$('#rental-fees-rows').textContent
  assert.ok(opened.includes('札幌経理'), opened)
  assert.ok(!opened.includes('札幌花子'), opened)
  assert.ok(!opened.includes('本店太郎'), opened)
  assert.ok(!opened.includes('未設定次郎'), opened)
  assert.strictEqual(page.document.querySelector('.rental-fees-detail td').getAttribute('colspan'), '7')
  assert.ok(page.$('#rental-fees-rows').textContent.includes('10,000'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
