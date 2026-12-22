'use strict'
/**
 * 起動 catalog の contract_masters が顧客単位でも、切り替え後の未配置・停止中契約が同じこと。
 * ダミー顧客だけを使う。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HEIGHT = fs.readFileSync(path.join(ROOT, 'org-diagram-height.js'), 'utf8')
const HTML = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
  .replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [
  { id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' },
  { id: 2, name: 'ダミー顧客乙', kana: 'ダミーオツ' },
]

const mastersByCustomer = {
  1: [
    {
      ref: '1:dep-spare:k-spare', source_ref: '1:dep-spare:k-spare', customer_id: 1,
      department_id: 'dep-spare', department: '予備', contract_key: 'k-spare',
      origin: 'company', applies: [],
      contract: { id: 'k-spare', name: '予備契約', service_type: 'レンタル', active: true, uniforms: [] },
    },
    {
      ref: 'scope:s2:1:dep1:k-stop', source_ref: 'scope:s2:1:dep1:k-stop', customer_id: 1,
      node_id: 's2', department_id: 'dep1', department: '本店営業', contract_key: 'k-stop',
      origin: 'site_custom', applies: [{ node_id: 's2', name: '札幌店' }],
      contract: { id: 'k-stop', name: '停止契約', service_type: 'レンタル', active: false, uniforms: [] },
    },
  ],
  2: [
    {
      ref: '2:dep1:k-float', source_ref: '2:dep1:k-float', customer_id: 2,
      department_id: 'dep1', department: '本社', contract_key: 'k-float',
      origin: 'company', applies: [{ node_id: 'ghost', name: '架空店' }],
      contract: { id: 'k-float', name: '浮き契約', service_type: 'レンタル', active: true, uniforms: [] },
    },
    {
      ref: '2:dep-stop:k-off', source_ref: '2:dep-stop:k-off', customer_id: 2,
      department_id: 'dep-stop', department: '停止部署', contract_key: 'k-off',
      origin: 'company', applies: [],
      contract: { id: 'k-off', name: '乙停止', service_type: 'レンタル', active: false, uniforms: [] },
    },
  ],
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle(times = 20) {
  for (let i = 0; i < times; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function catalogFor(url, state) {
  const q = new URL(url, 'http://local').searchParams
  const customerId = q.get('customer_id')
  const includeSummary = q.get('include_summary')
  let masters = [...mastersByCustomer[1], ...mastersByCustomer[2]]
  if (includeSummary === '1' && customerId) {
    masters = mastersByCustomer[Number(customerId)] || []
  }
  const payload = {
    customers,
    products: [],
    handles: [],
    sites: [
      { id: 's1', customer_id: 1, name: '本店' },
      { id: 's2', customer_id: 1, name: '札幌店' },
      { id: 's3', customer_id: 2, name: '乙本店' },
    ],
    presets: [],
    common_contracts: [
      {
        ref: '1:dep1:k1', customer_id: 1, node_id: 's1', department_id: 'dep1',
        department: '本店営業', contract_key: 'k1',
        contract: { id: 'k1', name: '本店レンタル', service_type: 'レンタル', active: true, uniforms: [] },
      },
    ],
    contract_masters: masters,
    sharedContracts: true,
    canWrite: true,
    user: { name: 'テスト' },
  }
  if (includeSummary === '1' && customerId === '1') {
    payload.home_summary = {
      sites: 2, active_wearers: 1, units: 1, loaned: 1, assigned: 0, in_use: 1,
      in_use_by_service: [], return_pending: 0, off_master_size: 0,
    }
  }
  return payload
}

function makeFetch(state) {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push(u)
    if (u.startsWith('/api/rental/catalog')) {
      const q = new URL(u, 'http://local').searchParams
      state.catalogCalls.push({
        customerId: q.get('customer_id'),
        includeSummary: q.get('include_summary'),
      })
      if (state.delayCustomer && q.get('customer_id') === String(state.delayCustomer)) {
        await new Promise((resolve) => { state.catalogWaiters.push(resolve) })
      }
      return { ok: true, json: async () => catalogFor(u, state) }
    }
    if (u.includes('/api/rental/organization?')) {
      const customerId = new URL(u, 'http://local').searchParams.get('customer_id')
      const nodes = Number(customerId) === 1
        ? [
          { id: 'c1', parent_id: null, kind: 'company', name: 'ダミー顧客甲', direct_group_name: '直轄' },
          { id: 's1', parent_id: 'c1', kind: 'site', name: '本店' },
          { id: 's2', parent_id: 'c1', kind: 'site', name: '札幌店' },
        ]
        : [
          { id: 'c2', parent_id: null, kind: 'company', name: 'ダミー顧客乙' },
          { id: 's3', parent_id: 'c2', kind: 'site', name: '乙本店' },
        ]
      return { ok: true, json: async () => ({ customer_id: Number(customerId), nodes }) }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      if (q.get('entity') === 'summary') {
        return {
          ok: true,
          json: async () => ({
            sites: 1, active_wearers: 0, units: 0, loaned: 0, assigned: 0, in_use: 0,
            in_use_by_service: [], return_pending: 0, off_master_size: 0,
            site_summaries: {},
          }),
        }
      }
      if (q.get('entity') === 'customer_counts') {
        return {
          ok: true,
          json: async () => ({
            rows: [
              { customer_id: 1, contracts: 1, wearers: 1, units: 1, loaned: 1, assigned: 0, return_pending: 0 },
              { customer_id: 2, contracts: 1, wearers: 0, units: 0, loaned: 0, assigned: 0, return_pending: 0 },
            ],
          }),
        }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search = '/rental?customer_id=1&tab=home', extra = {}) {
  const state = {
    calls: [],
    catalogCalls: [],
    catalogWaiters: [],
    delayCustomer: extra.delayCustomer || null,
  }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch(state)
  new window.Function(HEIGHT).call(window)
  new window.Function(APP).call(window)
  if (!extra.skipSettle) await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

function unlistedLabels(document) {
  return [...document.querySelectorAll('#structure-unlisted-contracts .structure-unlisted-contract')].map((el) => el.textContent)
}

;(async () => {
  const bootHome = await boot()
  assert.deepStrictEqual(bootHome.state.catalogCalls, [{ customerId: '1', includeSummary: '1' }])
  const bootUnlisted = bootHome.$('#structure-unlisted-contracts')
  assert.strictEqual(bootUnlisted.hidden, false)
  assert.ok(bootUnlisted.textContent.includes('構成図に未配置・停止中の契約'))
  assert.ok(unlistedLabels(bootHome.document).some((text) => text.includes('予備契約')))
  assert.ok(unlistedLabels(bootHome.document).some((text) => text.includes('停止契約')))
  assert.ok(!bootUnlisted.textContent.includes('浮き契約'))
  bootHome.$('[data-structure-site="s1"]').click()
  await settle()
  assert.ok(bootHome.$('#summary .summary-site-caption').textContent.includes('本店の内訳'))

  const switched = await boot('/rental?customer_id=1&tab=home', { delayCustomer: 2, skipSettle: true })
  await settle()
  switched.$('#menu-customer-name').click()
  switched.document.querySelector('[data-list-customer="2"]').click()
  await settle(8)
  assert.ok(switched.state.catalogCalls.some((call) => call.customerId === '2' && call.includeSummary === '1'))
  assert.strictEqual(switched.$('#structure-unlisted-contracts').hidden, true)
  assert.ok(!switched.$('#structure-unlisted-contracts').textContent.includes('予備契約'))
  assert.ok(!switched.$('#structure-unlisted-contracts').textContent.includes('浮き契約'))
  switched.state.catalogWaiters.splice(0).forEach((resolve) => resolve())
  await settle()
  const after = switched.$('#structure-unlisted-contracts')
  assert.strictEqual(after.hidden, false)
  assert.ok(after.textContent.includes('構成図に未配置・停止中の契約'))
  assert.ok(unlistedLabels(switched.document).some((text) => text.includes('浮き契約')))
  assert.ok(unlistedLabels(switched.document).some((text) => text.includes('乙停止')))
  assert.ok(!after.textContent.includes('予備契約'))
  assert.ok(!after.textContent.includes('停止契約'))
  const keptFirst = switched.state.catalogCalls.filter((call) => call.customerId === '1' && call.includeSummary === '1')
  assert.ok(keptFirst.length >= 1)
  switched.$('#menu-customer-name').click()
  switched.document.querySelector('[data-list-customer="1"]').click()
  await settle()
  assert.ok(unlistedLabels(switched.document).some((text) => text.includes('予備契約')))
  assert.ok(!switched.$('#structure-unlisted-contracts').textContent.includes('浮き契約'))
  const customerTwoFetches = switched.state.catalogCalls.filter((call) => call.customerId === '2' && call.includeSummary === '1')
  assert.strictEqual(customerTwoFetches.length, 1)

  const uniforms = await boot('/rental/uniforms?customer_id=1')
  assert.deepStrictEqual(uniforms.state.catalogCalls[0], { customerId: '1', includeSummary: '1' })
  uniforms.window.history.pushState({ rental: true }, '', '/rental?customer_id=1&tab=home')
  uniforms.window.dispatchEvent(new uniforms.window.PopStateEvent('popstate', { state: null }))
  await settle()
  assert.ok(unlistedLabels(uniforms.document).some((text) => text.includes('予備契約')))

  console.log('ok')
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
