'use strict'
/**
 * 概要の起動時 home_summary と拠点内訳キャッシュ（jsdom・ダミーデータのみ）。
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

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle(times = 20) {
  for (let i = 0; i < times; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function companySummary() {
  return {
    sites: 2, active_wearers: 3, units: 8, loaned: 4, assigned: 1, in_use: 5,
    in_use_by_service: [
      { service_type: 'レンタル', count: 3 },
      { service_type: 'リース', count: 1 },
      { service_type: 'CL', count: 1 },
    ],
    return_pending: 1, off_master_size: 2,
  }
}

function siteSummary(siteId) {
  return {
    s1: {
      departments: 2, sites: 2, active_wearers: 2, units: 3, loaned: 2, assigned: 1, in_use: 3,
      in_use_by_service: [
        { service_type: 'レンタル', count: 1 },
        { service_type: 'リース', count: 1 },
        { service_type: 'CL', count: 1 },
      ],
      return_pending: 1, off_master_size: 1, site_id: 's1', site_name: '本店',
    },
    s2: {
      departments: 1, sites: 1, active_wearers: 1, units: 1, loaned: 1, assigned: 0, in_use: 1,
      in_use_by_service: [
        { service_type: 'レンタル', count: 1 },
        { service_type: 'リース', count: 0 },
        { service_type: 'CL', count: 0 },
      ],
      return_pending: 0, off_master_size: 0, site_id: 's2', site_name: '札幌店',
    },
  }[siteId]
}

function catalogPayload(state, url) {
  const q = new URL(url, 'http://local').searchParams
  state.catalogCalls.push({
    customerId: q.get('customer_id'),
    includeSummary: q.get('include_summary'),
  })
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
    common_contracts: [],
    contract_masters: [],
    sharedContracts: true,
    canWrite: true,
    user: { name: 'テスト' },
  }
  if (state.homeSummary && q.get('include_summary') === '1' && q.get('customer_id') === '1') {
    payload.home_summary = companySummary()
  }
  return payload
}

function makeFetch(state) {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push(u)
    if (u.startsWith('/api/rental/catalog')) {
      return { ok: true, json: async () => catalogPayload(state, u) }
    }
    if (u.includes('/api/rental/organization?')) {
      if (state.delayOrg) {
        await new Promise((resolve) => { state.orgWaiters.push(resolve) })
      }
      const customerId = new URL(u, 'http://local').searchParams.get('customer_id')
      let nodes = []
      if (Number(customerId) === 1) {
        nodes = [
          { id: 'c1', parent_id: null, kind: 'company', name: 'ダミー顧客甲', direct_group_name: '直轄' },
          { id: 's1', parent_id: 'c1', kind: 'site', name: '本店' },
          { id: 's2', parent_id: 'c1', kind: 'site', name: '札幌店' },
        ]
      } else if (Number(customerId) === 2) {
        nodes = [
          { id: 'c2', parent_id: null, kind: 'company', name: 'ダミー顧客乙' },
          { id: 's3', parent_id: 'c2', kind: 'site', name: '乙本店' },
        ]
      }
      return { ok: true, json: async () => ({ customer_id: Number(customerId), nodes }) }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      if (entity === 'summary') {
        const call = {
          customerId: q.get('customer_id'),
          siteId: q.get('site_id'),
          includeSites: q.get('include_sites'),
        }
        state.summaryCalls.push(call)
        if (call.includeSites) {
          if (state.failSites) {
            return { ok: false, json: async () => ({ error: '拠点内訳を取得できません' }) }
          }
          if (state.delaySites) {
            await new Promise((resolve) => { state.siteWaiters.push(resolve) })
          }
          const payload = Object.assign(companySummary(), {
            site_summaries: { s1: siteSummary('s1'), s2: siteSummary('s2') },
          })
          return { ok: true, json: async () => payload }
        }
        if (state.delaySiteId && call.siteId) {
          await new Promise((resolve) => { state.siteIdWaiters.push(resolve) })
        }
        const payload = call.siteId ? siteSummary(call.siteId) : companySummary()
        return { ok: true, json: async () => payload }
      }
      if (entity === 'customer_counts') {
        return {
          ok: true,
          json: async () => ({
            rows: [
              { customer_id: 1, contracts: 1, wearers: 3, units: 8, loaned: 4, assigned: 1, return_pending: 1 },
              { customer_id: 2, contracts: 0, wearers: 0, units: 0, loaned: 0, assigned: 0, return_pending: 0 },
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
    summaryCalls: [],
    homeSummary: extra.homeSummary !== false,
    delaySites: !!extra.delaySites,
    failSites: !!extra.failSites,
    delaySiteId: !!extra.delaySiteId,
    delayOrg: !!extra.delayOrg,
    siteWaiters: [],
    siteIdWaiters: [],
    orgWaiters: [],
    lastCustomerId: extra.lastCustomerId || null,
  }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  if (state.lastCustomerId) {
    window.localStorage.setItem('instruction-desk.rental.last-customer-id', String(state.lastCustomerId))
  }
  window.fetch = makeFetch(state)
  new window.Function(HEIGHT).call(window)
  new window.Function(APP).call(window)
  if (!extra.skipSettle) await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

function statLabels(document) {
  return [...document.querySelectorAll('#summary .stat span')].map((el) => el.textContent)
}

function statValue(document, label) {
  const card = [...document.querySelectorAll('#summary .stat')].find((el) => el.querySelector('span')?.textContent === label)
  return card?.querySelector('strong')?.textContent.replace(/\s+/g, ' ').trim() || ''
}

function companySummaryFetches(state) {
  return state.summaryCalls.filter((c) => !c.siteId && !c.includeSites)
}

;(async () => {
  const bootHome = await boot()
  assert.deepStrictEqual(bootHome.state.catalogCalls, [{ customerId: '1', includeSummary: '1' }])
  assert.deepStrictEqual(statLabels(bootHome.document), ['拠点', '在籍の着用者', '制服個体', '使用中', '退職者の返却待ち', '在庫にないサイズ'])
  assert.ok(statValue(bootHome.document, '拠点').includes('2'))
  assert.ok(statValue(bootHome.document, '在籍の着用者').includes('3'))
  assert.ok(statValue(bootHome.document, '使用中').includes('5'))
  assert.strictEqual(companySummaryFetches(bootHome.state).length, 0)
  assert.ok(bootHome.state.summaryCalls.some((c) => c.includeSites === '1'))
  const bootCalls = bootHome.state.calls.filter((u) =>
    u.startsWith('/api/rental/catalog')
    || u.includes('/api/rental/organization?')
    || (u.includes('/api/rental/records?') && u.includes('entity=summary'))
  )
  const catalogAt = bootCalls.findIndex((u) => u.startsWith('/api/rental/catalog'))
  const organizationAt = bootCalls.findIndex((u) => u.includes('/api/rental/organization?'))
  const prefetchAt = bootCalls.findIndex((u) => u.includes('include_sites=1'))
  assert.ok(catalogAt >= 0)
  assert.ok(organizationAt > catalogAt)
  assert.ok(prefetchAt > organizationAt)

  const delayedOrg = await boot('/rental?customer_id=1&tab=home', { delayOrg: true, skipSettle: true })
  await settle(8)
  assert.deepStrictEqual(delayedOrg.state.catalogCalls, [{ customerId: '1', includeSummary: '1' }])
  assert.ok(delayedOrg.state.calls.some((u) => u.includes('/api/rental/organization?')))
  assert.ok(!delayedOrg.state.summaryCalls.some((c) => c.includeSites === '1'))
  assert.ok(statValue(delayedOrg.document, '拠点').includes('2'))
  delayedOrg.state.orgWaiters.splice(0).forEach((resolve) => resolve())
  await settle()
  assert.ok(delayedOrg.state.summaryCalls.some((c) => c.includeSites === '1'))
  const delayedOrgCalls = delayedOrg.state.calls.filter((u) =>
    u.includes('/api/rental/organization?')
    || (u.includes('/api/rental/records?') && u.includes('include_sites=1'))
  )
  assert.ok(delayedOrgCalls.findIndex((u) => u.includes('include_sites=1')) > delayedOrgCalls.findIndex((u) => u.includes('/api/rental/organization?')))
  delayedOrg.$('[data-structure-site="s1"]').click()
  await settle()
  assert.ok(delayedOrg.$('#summary .summary-site-caption').textContent.includes('本店の内訳'))
  delayedOrg.$('[data-structure-site="s1"]').click()
  await settle()
  assert.strictEqual(delayedOrg.$('#summary .summary-site-caption'), null)
  delayedOrg.$('[data-structure-site="s1"]').click()
  await settle()
  delayedOrg.$('.rental-structure-root').click()
  await settle()
  assert.strictEqual(delayedOrg.$('#summary .summary-site-caption'), null)
  assert.deepStrictEqual(statLabels(delayedOrg.document)[0], '拠点')

  const cached = await boot('/rental?customer_id=1&tab=home')
  const beforeClick = cached.state.summaryCalls.length
  cached.$('[data-structure-site="s1"]').click()
  assert.ok(cached.$('#summary .summary-site-caption').textContent.includes('本店の内訳'))
  assert.deepStrictEqual(statLabels(cached.document), ['部署', '在籍の着用者', '制服個体', '使用中', '退職者の返却待ち', '在庫にないサイズ'])
  assert.ok(statValue(cached.document, '部署').includes('2'))
  assert.ok(statValue(cached.document, '制服個体').includes('3'))
  assert.strictEqual(cached.state.summaryCalls.length, beforeClick)
  assert.ok(!cached.state.summaryCalls.some((c) => c.siteId === 's1'))

  cached.$('[data-structure-site="s1"]').click()
  await settle()
  assert.strictEqual(cached.$('#summary .summary-site-caption'), null)
  cached.$('[data-structure-site="s1"]').click()
  cached.$('.rental-structure-root').click()
  await settle()
  assert.strictEqual(cached.$('#summary .summary-site-caption'), null)
  assert.deepStrictEqual(statLabels(cached.document)[0], '拠点')

  const delayed = await boot('/rental?customer_id=1&tab=home', { delaySites: true, skipSettle: true })
  await settle(8)
  assert.ok(statValue(delayed.document, '拠点').includes('2'))
  delayed.$('[data-structure-site="s1"]').click()
  await settle(8)
  assert.ok(delayed.state.summaryCalls.some((c) => c.siteId === 's1'))
  delayed.state.siteWaiters.splice(0).forEach((resolve) => resolve())
  await settle()
  assert.ok(delayed.$('#summary .summary-site-caption').textContent.includes('本店の内訳'))
  assert.ok(statValue(delayed.document, '部署').includes('2'))

  const failed = await boot('/rental?customer_id=1&tab=home', { failSites: true })
  assert.strictEqual(failed.$('#error').hidden, true)
  failed.$('[data-structure-site="s2"]').click()
  await settle()
  assert.ok(failed.state.summaryCalls.some((c) => c.siteId === 's2'))
  assert.ok(failed.$('#summary .summary-site-caption').textContent.includes('札幌店の内訳'))
  assert.ok(statValue(failed.document, '部署').includes('1'))
  assert.strictEqual(failed.$('#error').hidden, true)

  const fallback = await boot('/rental?customer_id=1&tab=home', { homeSummary: false })
  assert.ok(companySummaryFetches(fallback.state).length >= 1)
  assert.ok(statValue(fallback.document, '拠点').includes('2'))

  const remembered = await boot('/rental?tab=home', { lastCustomerId: 1 })
  assert.deepStrictEqual(remembered.state.catalogCalls[0], { customerId: '1', includeSummary: '1' })
  assert.strictEqual(companySummaryFetches(remembered.state).length, 0)
  assert.ok(statValue(remembered.document, '在籍の着用者').includes('3'))

  const switched = await boot()
  switched.$('#menu-customer-name').click()
  switched.document.querySelector('[data-list-customer="2"]').click()
  await settle()
  assert.ok(switched.state.summaryCalls.some((c) => c.customerId === '2' && !c.siteId && !c.includeSites))
  assert.strictEqual(switched.$('#summary .summary-site-caption'), null)

  console.log('ok')
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
