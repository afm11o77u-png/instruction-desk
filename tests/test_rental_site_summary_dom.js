'use strict'
/**
 * 構成図の拠点クリックで概要の6項目を切り替え、図の高さバーが枠内に残ること。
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

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 20; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function summaryMap(state) {
  return {
    company: {
      sites: 2, active_wearers: 3, units: 8, loaned: 4, assigned: 1, in_use: 5,
      in_use_by_service: [
        { service_type: 'レンタル', count: 3 },
        { service_type: 'リース', count: 1 },
        { service_type: 'CL', count: 1 },
      ],
      return_pending: 1, off_master_size: 2,
    },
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
    __direct__: {
      sites: 1, active_wearers: 2, units: 3, loaned: 2, assigned: 1, in_use: 3,
      in_use_by_service: [
        { service_type: 'レンタル', count: 1 },
        { service_type: 'リース', count: 1 },
        { service_type: 'CL', count: 1 },
      ],
      return_pending: 1, off_master_size: 1, category_id: '__direct__',
    },
    r1: {
      sites: 1, active_wearers: 1, units: 1, loaned: 1, assigned: 0, in_use: 1,
      in_use_by_service: [
        { service_type: 'レンタル', count: 1 },
        { service_type: 'リース', count: 0 },
        { service_type: 'CL', count: 0 },
      ],
      return_pending: 0, off_master_size: 0, category_id: 'r1',
    },
  }[state]
}

function makeFetch(state) {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers,
          products: [],
          handles: [],
          sites: [
            { id: 's1', customer_id: 1, name: '本店' },
            { id: 's2', customer_id: 1, name: '札幌店' },
            { id: 's3', customer_id: 2, name: '乙本店' },
          ],
          presets: [],
          department_orders: {
            1: { all: ['営業', '管理', '倉庫'], sites: { s1: ['営業', '管理'], s2: ['倉庫'] } },
            2: { all: ['総務'], sites: { s3: ['総務'] } },
          },
          common_contracts: [
            {
              ref: '1:dep-common:k0', customer_id: 1, node_id: '', department_id: 'dep-common',
              department: '共通', scope_name: '顧客共通',
              contract: { id: 'k0', name: '共通レンタル', service_type: 'レンタル', active: true, uniforms: [] },
            },
            {
              ref: '1:dep-site:k1', customer_id: 1, node_id: 's1', department_id: 'dep-site',
              department: '本店営業', scope_name: '本店',
              contract: { id: 'k1', name: '本店レンタル', service_type: 'レンタル', active: true, uniforms: [] },
            },
          ],
          contract_masters: [
            {
              ref: '1:dep-site:k1', source_ref: '1:dep-site:k1', customer_id: 1,
              department_id: 'dep-site', contract_key: 'k1', origin: 'company',
              applies: [{ node_id: 's1', name: '本店' }],
              service_type: 'レンタル', start_date: '2026-01-01', end_date: '', active: true,
              contract: { id: 'k1', name: '本店レンタル', service_type: 'レンタル', kind: '個人レンタル', start_date: '2026-01-01', end_date: '', active: true, uniforms: [] },
              lines: [],
            },
          ],
          sharedContracts: true,
          canWrite: true,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/organization?')) {
      const customerId = new URL(u, 'http://local').searchParams.get('customer_id')
      let nodes = []
      if (Number(customerId) === 1) {
        nodes = [
          { id: 'c1', parent_id: null, kind: 'company', name: 'ダミー顧客甲', direct_group_name: '直轄' },
          { id: 's1', parent_id: 'c1', kind: 'site', name: '本店' },
          { id: 'r1', parent_id: 'c1', kind: 'region', name: '北海道' },
          { id: 's2', parent_id: 'r1', kind: 'site', name: '札幌店' },
        ]
      } else if (Number(customerId) === 2) {
        nodes = state.noSites
          ? [{ id: 'c2', parent_id: null, kind: 'company', name: 'ダミー顧客乙' }]
          : [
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
        const siteId = q.get('site_id')
        const categoryId = q.get('category_id')
        state.summaryCalls.push({ customerId: q.get('customer_id'), siteId, categoryId })
        if (state.delayCategory && categoryId) await sleep(state.delayCategory)
        const payload = siteId ? summaryMap(siteId) : (categoryId ? summaryMap(categoryId) : summaryMap('company'))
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
  const state = { summaryCalls: [], noSites: !!extra.noSites, delayCategory: extra.delayCategory || 0 }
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
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

function statLabels(document) {
  return [...document.querySelectorAll('#summary .stat span')].map((el) => el.textContent)
}

function statValue(document, label) {
  const card = [...document.querySelectorAll('#summary .stat')].find((el) => el.querySelector('span')?.textContent === label)
  return card?.querySelector('strong')?.textContent.replace(/\s+/g, ' ').trim() || ''
}

;(async () => {
  const ctx = await boot()
  const { $, document, window } = ctx

  const size = $('#structure-diagram-size')
  const body = $('#structure-body')
  const root = body.querySelector('.rental-structure-root')
  const head = body.querySelector('.rental-structure-head')
  assert.ok(size)
  assert.ok(body.contains(size))
  assert.ok(head)
  assert.ok(head.contains(root))
  assert.ok(head.contains(size))
  assert.strictEqual(root.getAttribute('tabindex'), '0')
  assert.strictEqual($('#structure-diagram-height').value, '520')

  assert.deepStrictEqual(statLabels(document), ['拠点', '在籍の着用者', '制服個体', '使用中', '退職者の返却待ち', '在庫にないサイズ'])
  assert.ok(statValue(document, '拠点').includes('2'))
  assert.strictEqual($('#summary .summary-site-caption'), null)

  const home = body.querySelector('[data-structure-site="s1"]')
  assert.strictEqual(home.getAttribute('role'), 'button')
  assert.strictEqual(home.getAttribute('tabindex'), '0')
  home.click()
  await settle()
  assert.ok(ctx.state.summaryCalls.some((c) => c.siteId === 's1'))
  assert.ok($('#summary .summary-site-caption').textContent.includes('本店の内訳'))
  assert.deepStrictEqual(statLabels(document), ['部署', '在籍の着用者', '制服個体', '使用中', '退職者の返却待ち', '在庫にないサイズ'])
  assert.ok(statValue(document, '部署').includes('2'))
  assert.ok(statValue(document, '在籍の着用者').includes('2'))
  assert.ok(statValue(document, '制服個体').includes('3'))
  assert.ok(home.classList.contains('is-selected'))

  const contract = body.querySelector('[data-structure-ref="1:dep-site:k1"]')
  contract.click()
  await settle()
  assert.strictEqual($('#structure-contract-detail').hidden, false)
  assert.ok($('#structure-contract-detail').textContent.includes('本店レンタル'))
  assert.ok(home.classList.contains('is-selected'))
  assert.ok($('#summary .summary-site-caption').textContent.includes('本店の内訳'))

  home.click()
  await settle()
  assert.strictEqual($('#summary .summary-site-caption'), null)
  assert.deepStrictEqual(statLabels(document)[0], '拠点')
  assert.ok(!home.classList.contains('is-selected'))

  home.click()
  await settle()
  body.querySelector('.rental-structure-root').click()
  await settle()
  assert.strictEqual($('#summary .summary-site-caption'), null)
  assert.deepStrictEqual(statLabels(document)[0], '拠点')

  home.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
  await settle()
  assert.ok($('#summary .summary-site-caption').textContent.includes('本店の内訳'))
  body.querySelector('.rental-structure-root').dispatchEvent(new window.KeyboardEvent('keydown', { key: ' ', bubbles: true }))
  await settle()
  assert.strictEqual($('#summary .summary-site-caption'), null)

  home.click()
  await settle()
  $('#menu-customer-name').click()
  document.querySelector('[data-list-customer="2"]').click()
  await settle()
  assert.strictEqual($('#summary .summary-site-caption'), null)
  assert.deepStrictEqual(statLabels(document)[0], '拠点')

  const again = await boot()
  again.$('[data-structure-site="s1"]').click()
  await settle()
  assert.ok(again.$('#summary .summary-site-caption'))
  again.$('.rental-menu [data-tab="uniforms"]').click()
  await settle()
  again.$('.rental-menu [data-tab="home"]').click()
  await settle()
  assert.strictEqual(again.$('#summary .summary-site-caption'), null)
  assert.deepStrictEqual(statLabels(again.document)[0], '拠点')

  const height = again.$('#structure-diagram-height')
  height.value = '700'
  height.dispatchEvent(new again.window.Event('input', { bubbles: true }))
  assert.strictEqual(again.$('#structure-diagram-height-value').textContent, '700px')
  again.document.querySelector('[data-structure-view="category"]').click()
  await settle()
  const sizeAfter = again.$('#structure-diagram-size')
  assert.ok(again.$('#structure-body').contains(sizeAfter))
  assert.strictEqual(again.$('#structure-diagram-height').value, '700')
  again.$('#structure-diagram-height-reset').click()
  assert.strictEqual(again.$('#structure-diagram-height').value, '520')

  const empty = await boot('/rental?customer_id=2&tab=home', { noSites: true })
  assert.ok(empty.$('#structure-body').textContent.includes('拠点の登録はありません'))
  assert.ok(empty.$('#structure-body').contains(empty.$('#structure-diagram-size')))
  empty.$('#structure-diagram-height').value = '600'
  empty.$('#structure-diagram-height').dispatchEvent(new empty.window.Event('input', { bubbles: true }))
  assert.strictEqual(empty.$('#structure-diagram-height-value').textContent, '600px')

  const category = await boot()
  const commonHead = category.$('.rental-structure-common .rental-structure-group-head')
  assert.ok(commonHead)
  assert.strictEqual(commonHead.getAttribute('role'), null)
  const allHead = category.$('.rental-structure-group:not(.rental-structure-common) .rental-structure-group-head')
  assert.ok(allHead)
  assert.strictEqual(allHead.getAttribute('role'), 'button')
  assert.strictEqual(allHead.getAttribute('tabindex'), '0')
  assert.strictEqual(allHead.getAttribute('data-structure-category'), '__direct__')

  category.$('[data-structure-view="category"]').click()
  await settle()
  assert.ok(category.state.summaryCalls.some((c) => c.categoryId === '__direct__'))
  assert.ok(category.$('#summary .summary-site-caption').textContent.includes('直轄の内訳'))
  assert.deepStrictEqual(statLabels(category.document), ['拠点', '在籍の着用者', '制服個体', '使用中', '退職者の返却待ち', '在庫にないサイズ'])
  assert.ok(statValue(category.document, '拠点').includes('1'))
  assert.ok(statValue(category.document, '在籍の着用者').includes('2'))
  const categoryHead = category.$('.rental-structure-group:not(.rental-structure-common) .rental-structure-group-head')
  assert.strictEqual(categoryHead.getAttribute('role'), 'button')
  assert.strictEqual(categoryHead.getAttribute('tabindex'), '0')
  assert.strictEqual(category.$('.rental-structure-common .rental-structure-group-head').getAttribute('role'), null)

  category.$('#structure-category-btn').click()
  category.$('[data-structure-category="r1"]').click()
  await settle()
  assert.ok(category.state.summaryCalls.some((c) => c.categoryId === 'r1'))
  assert.ok(category.$('#summary .summary-site-caption').textContent.includes('北海道の内訳'))
  assert.ok(statValue(category.document, '在籍の着用者').includes('1'))

  category.$('#structure-category-btn').click()
  category.$('[data-structure-category="__direct__"]').click()
  await settle()
  assert.ok(category.$('#summary .summary-site-caption').textContent.includes('直轄の内訳'))

  const categoryHome = category.$('[data-structure-site="s1"]')
  categoryHome.click()
  await settle()
  assert.ok(category.$('#summary .summary-site-caption').textContent.includes('本店の内訳'))
  assert.deepStrictEqual(statLabels(category.document)[0], '部署')
  categoryHome.click()
  await settle()
  assert.ok(category.$('#summary .summary-site-caption').textContent.includes('直轄の内訳'))
  assert.deepStrictEqual(statLabels(category.document)[0], '拠点')

  categoryHome.click()
  await settle()
  category.$('.rental-structure-group:not(.rental-structure-common) .rental-structure-group-head').click()
  await settle()
  assert.ok(category.$('#summary .summary-site-caption').textContent.includes('直轄の内訳'))

  categoryHome.click()
  await settle()
  category.$('.rental-structure-group:not(.rental-structure-common) .rental-structure-group-head')
    .dispatchEvent(new category.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
  await settle()
  assert.ok(category.$('#summary .summary-site-caption').textContent.includes('直轄の内訳'))

  category.$('.rental-structure-common .rental-structure-group-head').click()
  await settle()
  assert.ok(category.$('#summary .summary-site-caption').textContent.includes('直轄の内訳'))

  category.$('.rental-structure-root').click()
  await settle()
  assert.strictEqual(category.$('#summary .summary-site-caption'), null)
  assert.deepStrictEqual(statLabels(category.document)[0], '拠点')
  assert.ok(statValue(category.document, '拠点').includes('2'))

  category.$('[data-structure-view="category"]').click()
  await settle()
  category.$('[data-structure-view="all"]').click()
  await settle()
  assert.strictEqual(category.$('#summary .summary-site-caption'), null)
  assert.ok(statValue(category.document, '拠点').includes('2'))

  category.$('[data-structure-view="category"]').click()
  await settle()
  category.$('.rental-menu [data-tab="home"]').click()
  await settle()
  assert.ok(category.$('#summary .summary-site-caption').textContent.includes('直轄の内訳'))

  const delayed = await boot('/rental?customer_id=1&tab=home', { delayCategory: 80 })
  delayed.$('[data-structure-view="category"]').click()
  delayed.$('#menu-customer-name').click()
  delayed.document.querySelector('[data-list-customer="2"]').click()
  await settle()
  await sleep(120)
  await settle()
  assert.strictEqual(delayed.$('#summary .summary-site-caption'), null)
  assert.deepStrictEqual(statLabels(delayed.document)[0], '拠点')

  const allView = await boot()
  const allDirect = allView.$('[data-structure-category="__direct__"]')
  const allRegion = allView.$('[data-structure-category="r1"]')
  assert.ok(allDirect)
  assert.ok(allRegion)
  assert.strictEqual(allView.$('[data-structure-view="all"]').getAttribute('aria-pressed'), 'true')
  assert.strictEqual(allView.$('.rental-structure-common .rental-structure-group-head').getAttribute('role'), null)
  allDirect.click()
  await settle()
  assert.ok(allView.state.summaryCalls.some((c) => c.categoryId === '__direct__' && !c.siteId))
  assert.ok(allView.$('#summary .summary-site-caption').textContent.includes('直轄の内訳'))
  assert.ok(statValue(allView.document, '在籍の着用者').includes('2'))
  assert.strictEqual(allView.$('[data-structure-view="all"]').getAttribute('aria-pressed'), 'true')
  assert.ok(allView.$('#structure-body').textContent.includes('北海道'))
  assert.ok(allDirect.classList.contains('is-selected'))
  assert.ok(!allRegion.classList.contains('is-selected'))

  allRegion.click()
  await settle()
  assert.ok(allView.$('#summary .summary-site-caption').textContent.includes('北海道の内訳'))
  assert.ok(statValue(allView.document, '在籍の着用者').includes('1'))
  assert.ok(allRegion.classList.contains('is-selected'))
  assert.ok(!allView.$('[data-structure-category="__direct__"]').classList.contains('is-selected'))

  allView.$('[data-structure-category="r1"]').dispatchEvent(new allView.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
  await settle()
  assert.strictEqual(allView.$('#summary .summary-site-caption'), null)
  assert.deepStrictEqual(statLabels(allView.document)[0], '拠点')
  assert.ok(!allView.$('[data-structure-category="r1"]').classList.contains('is-selected'))

  allView.$('[data-structure-category="__direct__"]').dispatchEvent(new allView.window.KeyboardEvent('keydown', { key: ' ', bubbles: true }))
  await settle()
  assert.ok(allView.$('#summary .summary-site-caption').textContent.includes('直轄の内訳'))
  allView.$('.rental-structure-root').click()
  await settle()
  assert.strictEqual(allView.$('#summary .summary-site-caption'), null)
  assert.ok(statValue(allView.document, '拠点').includes('2'))

  allView.$('[data-structure-category="r1"]').click()
  await settle()
  allView.$('[data-structure-site="s2"]').click()
  await settle()
  assert.ok(allView.$('#summary .summary-site-caption').textContent.includes('札幌店の内訳'))
  assert.ok(allView.$('[data-structure-site="s2"]').classList.contains('is-selected'))
  allView.$('[data-structure-site="s2"]').click()
  await settle()
  assert.ok(allView.$('#summary .summary-site-caption').textContent.includes('北海道の内訳'))
  assert.ok(!allView.$('[data-structure-site="s2"]').classList.contains('is-selected'))
  assert.ok(allView.$('[data-structure-category="r1"]').classList.contains('is-selected'))

  allView.$('[data-structure-site="s1"]').click()
  await settle()
  assert.ok(allView.$('#summary .summary-site-caption').textContent.includes('本店の内訳'))
  allView.$('[data-structure-category="__direct__"]').click()
  await settle()
  assert.ok(allView.$('#summary .summary-site-caption').textContent.includes('直轄の内訳'))
  assert.ok(!allView.$('[data-structure-site="s1"]').classList.contains('is-selected'))

  allView.$('.rental-menu [data-tab="home"]').click()
  await settle()
  assert.ok(allView.$('#summary .summary-site-caption').textContent.includes('直轄の内訳'))
  assert.strictEqual(allView.$('[data-structure-view="all"]').getAttribute('aria-pressed'), 'true')

  allView.$('#menu-customer-name').click()
  allView.document.querySelector('[data-list-customer="2"]').click()
  await settle()
  assert.strictEqual(allView.$('#summary .summary-site-caption'), null)
  assert.deepStrictEqual(statLabels(allView.document)[0], '拠点')

  const delayedAll = await boot('/rental?customer_id=1&tab=home', { delayCategory: 80 })
  delayedAll.$('[data-structure-category="r1"]').click()
  delayedAll.$('#menu-customer-name').click()
  delayedAll.document.querySelector('[data-list-customer="2"]').click()
  await settle()
  await sleep(120)
  await settle()
  assert.strictEqual(delayedAll.$('#summary .summary-site-caption'), null)
  assert.deepStrictEqual(statLabels(delayedAll.document)[0], '拠点')

  console.log('ok')
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
