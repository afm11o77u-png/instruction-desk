'use strict'
/**
 * 構成図の契約詳細、契約台帳の写真付き詳細、顧客一覧でも選択を残す DOM テスト。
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

const counts = [
  { customer_id: 1, contracts: 2, wearers: 0, units: 0, loaned: 0, assigned: 0, return_pending: 0 },
  { customer_id: 2, contracts: 1, wearers: 0, units: 0, loaned: 0, assigned: 0, return_pending: 0 },
]

const rentalContract = {
  id: 'k-rental',
  name: '本店レンタル',
  service_type: 'レンタル',
  kind: '個人レンタル',
  start_date: '0001-01-01',
  end_date: '',
  active: true,
  uniforms: [
    { id: 'u-photo', customer_product_id: 10, display_name: '作業白衣', default_qty: 3, active: true },
    { id: 'u-nophoto', customer_product_id: 11, display_name: '', default_qty: 2, active: true },
    { id: 'u-cl', customer_product_id: null, display_name: 'エプロン', default_qty: null, active: true },
  ],
}

const clContract = {
  id: 'k-cl',
  name: 'CL品目',
  service_type: 'CL',
  kind: 'その他',
  start_date: '2026-04-01',
  end_date: '2027-03-31',
  active: true,
  uniforms: [
    { id: 'u-towel', customer_product_id: null, display_name: '名入れタオル', default_qty: 4, active: true },
  ],
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 20; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function makeFetch(state) {
  return async (url, opts = {}) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push({ url: u, body: opts.body ? JSON.parse(opts.body) : null, method: opts.method || 'GET' })
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers: state.customers,
          products: [
            { id: 1, code: 'A01', name: '白衣', color: '白' },
            { id: 2, code: 'B02', name: '帽子', color: '青' },
          ],
          handles: [
            { id: 10, customer_id: 1, product_id: 1, embroidery: '社名' },
            { id: 11, customer_id: 1, product_id: 2, embroidery: '' },
          ],
          productDisplay: { 1: { display_name: 'WEB白衣', photo_version: 4 } },
          sites: [],
          presets: [],
          common_contracts: [
            {
              ref: '1:dep1:k-rental', customer_id: 1, node_id: 's1', department_id: 'dep1',
              department: '本店営業', scope_name: '本店', contract: rentalContract,
            },
            {
              ref: '1:dep1:k-cl', customer_id: 1, node_id: 's1', department_id: 'dep1',
              department: '本店営業', scope_name: '本店', contract: clContract,
            },
          ],
          contract_masters: [
            {
              ref: '1:dep1:k-rental',
              source_ref: '1:dep1:k-rental',
              customer_id: 1,
              node_id: null,
              department_id: 'dep1',
              department: '本店営業',
              contract_key: 'k-rental',
              scope_name: '顧客共通',
              origin: 'company',
              applies: [{ node_id: 's1', name: '本店' }, { node_id: 's9', name: '支店' }],
              contract: rentalContract,
            },
            {
              ref: 'scope:s2:1:dep1:k-custom',
              source_ref: 'scope:s2:1:dep1:k-custom',
              customer_id: 1,
              node_id: 's2',
              department_id: 'dep1',
              department: '本店営業',
              contract_key: 'k-custom',
              scope_name: '札幌店',
              origin: 'site_custom',
              applies: [{ node_id: 's2', name: '札幌店' }],
              contract: {
                id: 'k-custom', name: '札幌特別', service_type: 'リース', kind: 'リース',
                start_date: '2026-01-01', end_date: '', active: false,
                uniforms: rentalContract.uniforms,
              },
            },
          ],
          sharedContracts: true,
          canWrite: state.canWrite,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/organization?')) {
      const customerId = new URL(u, 'http://local').searchParams.get('customer_id')
      const nodes = Number(customerId) === 1
        ? [
          { id: 'c1', parent_id: null, kind: 'company', name: 'ダミー顧客甲', direct_group_name: '直轄' },
          { id: 's1', parent_id: 'c1', kind: 'site', name: '本店' },
        ]
        : [{ id: 'c2', parent_id: null, kind: 'company', name: 'ダミー顧客乙' }]
      return { ok: true, json: async () => ({ customer_id: Number(customerId), nodes }) }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const customerId = q.get('customer_id')
      state.recordCalls.push({
        entity,
        customerId,
        view: q.get('view'),
        q: q.get('q'),
        status: q.get('status'),
      })
      if (entity === 'summary') {
        return { ok: true, json: async () => ({ sites: 1, active_wearers: 0, units: 0, in_use: 0, in_use_by_service: [], return_pending: 0, off_master_size: 0 }) }
      }
      if (entity === 'customer_counts') {
        return { ok: true, json: async () => ({ rows: counts }) }
      }
      if (entity === 'contracts' && q.get('view') === 'master') {
        const catalog = state.masters
        return { ok: true, json: async () => ({ rows: catalog, total: catalog.length, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers' || entity === 'units' || entity === 'loans' || entity === 'events' || entity === 'contracts') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: false, json: async () => ({ error: 'unknown entity ' + entity }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search = '/rental', { canWrite = true, lastCustomer = undefined } = {}) {
  const masters = [
    {
      ref: '1:dep1:k-rental',
      source_ref: '1:dep1:k-rental',
      customer_id: 1,
      department_id: 'dep1',
      department: '本店営業',
      contract_key: 'k-rental',
      origin: 'company',
      applies: [{ node_id: 's1', name: '本店' }, { node_id: 's9', name: '支店' }],
      service_type: 'レンタル',
      start_date: '0001-01-01',
      end_date: '',
      active: true,
      contract: rentalContract,
      lines: [],
    },
    {
      ref: 'scope:s2:1:dep1:k-custom',
      source_ref: 'scope:s2:1:dep1:k-custom',
      customer_id: 1,
      department_id: 'dep1',
      department: '本店営業',
      contract_key: 'k-custom',
      origin: 'site_custom',
      applies: [{ node_id: 's2', name: '札幌店' }],
      service_type: 'リース',
      start_date: '2026-01-01',
      end_date: '',
      active: false,
      contract: {
        id: 'k-custom', name: '札幌特別', service_type: 'リース', kind: 'リース',
        start_date: '2026-01-01', end_date: '', active: false,
        uniforms: [{ id: 'u-photo', customer_product_id: 10, product_id: 1, display_name: '作業白衣', default_qty: 3, active: true }],
      },
      lines: [],
    },
  ]
  const state = { calls: [], recordCalls: [], canWrite, customers, masters, scrolls: [] }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() { this.open = false }
  window.confirm = () => true
  window.fetch = makeFetch(state)
  window.HTMLElement.prototype.scrollIntoView = function scrollIntoView(opts) {
    state.scrolls.push({ id: this.id, block: opts && opts.block })
  }
  if (lastCustomer !== undefined) {
    window.localStorage.setItem('instruction-desk.rental.last-customer-id', String(lastCustomer))
  }
  const stack = [new URL(search, 'http://local').href]
  let index = 0
  const applyUrl = (url) => { dom.reconfigure({ url: new URL(url, 'http://local').href }) }
  window.history.replaceState = (a, b, url) => {
    applyUrl(url)
    stack[index] = new URL(url, 'http://local').href
  }
  window.history.pushState = (a, b, url) => {
    applyUrl(url)
    stack.splice(index + 1)
    stack.push(new URL(url, 'http://local').href)
    index = stack.length - 1
  }
  window.history.back = () => {
    if (index <= 0) return
    index -= 1
    applyUrl(stack[index])
    window.dispatchEvent(new window.PopStateEvent('popstate', { state: null }))
  }
  window.history.forward = () => {
    if (index >= stack.length - 1) return
    index += 1
    applyUrl(stack[index])
    window.dispatchEvent(new window.PopStateEvent('popstate', { state: null }))
  }
  new window.Function(HEIGHT).call(window)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

function cardText(card, label) {
  const row = [...card.querySelectorAll('div')].find((el) => el.querySelector('dt')?.textContent === label)
  return row?.querySelector('dd')?.textContent || ''
}

;(async () => {
  {
    const ctx = await boot('/rental?customer_id=1&tab=home')
    const { $ } = ctx
    const names = [...ctx.document.querySelectorAll('.rental-structure-dep-contract')].map((el) => el.textContent)
    assert.deepStrictEqual(names, ['本店レンタル', 'CL品目'])
    const rental = ctx.document.querySelector('[data-structure-ref="1:dep1:k-rental"]')
    assert.strictEqual(rental.getAttribute('role'), 'button')
    assert.strictEqual(rental.getAttribute('tabindex'), '0')
    assert.strictEqual(rental.textContent, '本店レンタル')
    assert.ok(!rental.classList.contains('is-selected'))
    const beforeScroll = ctx.state.scrolls.length
    rental.click()
    await settle()
    assert.ok(rental.classList.contains('is-selected'))
    assert.ok(ctx.state.scrolls.slice(beforeScroll).some((s) => s.id === 'structure-contract-detail' && s.block === 'nearest'))
    const detail = $('#structure-contract-detail')
    assert.strictEqual(detail.hidden, false)
    assert.ok(detail.textContent.includes('本店レンタル'))
    assert.ok(detail.textContent.includes('レンタル'))
    assert.ok(detail.textContent.includes('開始日未設定'))
    assert.ok(detail.textContent.includes('有効'))
    const cards = [...detail.querySelectorAll('.uniform-card')]
    assert.strictEqual(cards.length, 3)
    const photo = cards[0].querySelector('img')
    assert.strictEqual(photo.getAttribute('loading'), 'lazy')
    assert.ok(photo.getAttribute('src').includes('/api/web-request/product-photo/1?v=4'))
    assert.strictEqual(cardText(cards[0], '品番'), 'A01')
    assert.strictEqual(cardText(cards[0], '商品名'), '作業白衣')
    assert.strictEqual(cardText(cards[0], '色'), '白')
    assert.strictEqual(cardText(cards[0], '加工'), '社名')
    assert.strictEqual(cardText(cards[0], '標準枚数'), '3枚')
    assert.strictEqual(cards[1].querySelectorAll('img').length, 0)
    assert.ok(cards[1].querySelector('.uniform-thumb-empty'))
    assert.strictEqual(cardText(cards[1], '品番'), 'B02')
    assert.strictEqual(cardText(cards[1], '商品名'), '帽子')
    assert.strictEqual(cardText(cards[1], '色'), '青')
    assert.strictEqual(cardText(cards[1], '加工'), '加工なし')
    assert.strictEqual(cards[2].querySelectorAll('img').length, 0)
    assert.ok(cards[2].querySelector('.uniform-thumb-empty'))
    assert.strictEqual(cardText(cards[2], '商品名'), 'エプロン')
    assert.strictEqual(cardText(cards[2], '品番'), '—')
    photo.dispatchEvent(new ctx.window.Event('error'))
    assert.strictEqual(cards[0].querySelectorAll('img').length, 0)
    assert.ok(cards[0].querySelector('.uniform-thumb-empty'))
    rental.dispatchEvent(new ctx.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    await settle()
    assert.strictEqual($('#structure-contract-detail').hidden, true)
    assert.ok(!rental.classList.contains('is-selected'))
    rental.click()
    await settle()
    assert.strictEqual($('#structure-contract-detail').hidden, false)
    rental.click()
    await settle()
    assert.strictEqual($('#structure-contract-detail').hidden, true)
    const cl = ctx.document.querySelector('[data-structure-ref="1:dep1:k-cl"]')
    cl.dispatchEvent(new ctx.window.KeyboardEvent('keydown', { key: ' ', bubbles: true }))
    await settle()
    assert.strictEqual($('#structure-contract-detail').hidden, false)
    assert.ok($('#structure-contract-detail').textContent.includes('受注時に指定'))
    assert.ok($('#structure-contract-detail').textContent.includes('名入れタオル'))
    assert.ok($('#structure-contract-detail').querySelector('.uniform-thumb-empty'))
    $('#change-customer').click()
    await settle()
    assert.strictEqual($('#structure-contract-detail').hidden, true)
    assert.strictEqual($('#customer-pick').hidden, false)
    ctx.document.querySelector('[data-pick-customer="2"]').click()
    await settle()
    assert.strictEqual($('#structure-contract-detail').hidden, true)
    assert.ok(!$('#structure-contract-detail').textContent.includes('本店レンタル'))
  }

  {
    const ctx = await boot('/rental?customer_id=1&tab=home')
    const { $, state, window } = ctx
    $('#change-customer').click()
    await settle()
    assert.strictEqual($('#customer-pick').hidden, false)
    assert.strictEqual($('#customer-workspace').hidden, true)
    assert.strictEqual($('#customer-nav').hidden, false)
    assert.strictEqual($('#menu-customer-name').textContent, 'ダミー顧客甲')
    assert.strictEqual(ctx.document.querySelector('[data-pick-customer="1"]').getAttribute('aria-current'), 'true')
    assert.ok(window.location.search.includes('customer_id=1'))
    assert.ok(window.location.search.includes('view=pick'))
    const summary = state.recordCalls.filter((call) => call.entity === 'summary')
    assert.ok(summary.some((call) => call.customerId === ''))
    $('.rental-menu [data-tab="home"]').click()
    await settle()
    assert.strictEqual($('#customer-workspace').hidden, false)
    assert.strictEqual($('#customer-pick').hidden, true)
    assert.ok(!window.location.search.includes('view=pick'))
    assert.ok(window.location.search.includes('customer_id=1'))
    assert.ok($('#customer-name').textContent.includes('ダミー顧客甲'))
    $('#change-customer').click()
    await settle()
    window.history.back()
    await settle()
    assert.strictEqual($('#customer-workspace').hidden, false)
    assert.ok(!window.location.search.includes('view=pick'))
    window.history.forward()
    await settle()
    assert.strictEqual($('#customer-pick').hidden, false)
    assert.strictEqual($('#customer-nav').hidden, false)
    assert.strictEqual($('#menu-customer-name').textContent, 'ダミー顧客甲')
  }

  {
    const ctx = await boot('/rental?customer_id=1&tab=contracts')
    await settle()
    assert.ok(ctx.state.recordCalls.some((call) => call.entity === 'contracts' && call.view === 'master' && call.customerId === '1'))
    const text = ctx.$('#rows').textContent
    assert.ok(text.includes('本店営業／本店レンタル'))
    assert.ok(text.includes('2拠点'))
    assert.ok(text.includes('拠点カスタム'))
    assert.ok(text.includes('本店営業／札幌特別'))
    assert.ok(text.includes('札幌店'))
    assert.ok(text.includes('停止'))
    ctx.document.querySelector('[data-detail-ref="1:dep1:k-rental"]').click()
    await settle()
    assert.strictEqual(ctx.$('#detail').open, true)
    assert.ok(ctx.$('#detail-body').textContent.includes('作業白衣'))
    assert.ok(ctx.$('#detail-body').querySelector('img').getAttribute('src').includes('/api/web-request/product-photo/1?v=4'))
    assert.ok(ctx.$('#detail-body').querySelector('.uniform-thumb-empty'))
    assert.strictEqual(ctx.$('#detail-actions').textContent.trim(), '顧客・契約管理で変更')
  }

  {
    const remembered = await boot('/rental', { lastCustomer: 1 })
    assert.strictEqual(remembered.$('#customer-workspace').hidden, false)
    assert.ok(remembered.$('#customer-name').textContent.includes('ダミー顧客甲'))
    assert.ok(remembered.window.location.search.includes('customer_id=1'))
    assert.ok(remembered.window.location.search.includes('tab=home'))
    assert.strictEqual(remembered.window.localStorage.getItem('instruction-desk.rental.last-customer-id'), '1')

    const missing = await boot('/rental', { lastCustomer: 999 })
    assert.strictEqual(missing.$('#customer-pick').hidden, false)
    assert.strictEqual(missing.$('#customer-workspace').hidden, true)
    assert.strictEqual(missing.window.localStorage.getItem('instruction-desk.rental.last-customer-id'), null)

    const invalid = await boot('/rental?customer_id=999&tab=home', { lastCustomer: 1 })
    assert.strictEqual(invalid.$('#customer-pick').hidden, false)
    assert.strictEqual(invalid.$('#customer-workspace').hidden, true)
    assert.ok(invalid.$('#error').textContent.includes('顧客'))
    assert.ok(!invalid.window.location.search.includes('customer_id=1'))
    assert.strictEqual(invalid.window.localStorage.getItem('instruction-desk.rental.last-customer-id'), '1')
  }

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exitCode = 1
})
