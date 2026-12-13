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
          common_contracts: state.commonContracts || [
            {
              ref: '1:dep1:k-rental', customer_id: 1, node_id: 's1', department_id: 'dep1',
              department: '本店営業', scope_name: '本店', contract_key: 'k-rental', contract: rentalContract,
            },
            {
              ref: '1:dep1:k-cl', customer_id: 1, node_id: 's1', department_id: 'dep1',
              department: '本店営業', scope_name: '本店', contract_key: 'k-cl', contract: clContract,
            },
          ],
          contract_masters: state.contractMasters || [],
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

function defaultContractMasters() {
  return [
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
    {
      ref: '1:dep1:k-cl',
      source_ref: '1:dep1:k-cl',
      customer_id: 1,
      node_id: null,
      department_id: 'dep1',
      department: '本店営業',
      contract_key: 'k-cl',
      scope_name: '顧客共通',
      origin: 'company',
      applies: [],
      service_type: 'CL',
      start_date: '2026-04-01',
      end_date: '2027-03-31',
      active: true,
      contract: clContract,
      lines: [],
    },
    {
      ref: '1:dep-spare:k-spare',
      source_ref: '1:dep-spare:k-spare',
      customer_id: 1,
      node_id: null,
      department_id: 'dep-spare',
      department: '予備',
      contract_key: 'k-spare',
      scope_name: '顧客共通',
      origin: 'company',
      applies: [],
      service_type: 'レンタル',
      start_date: '2026-04-01',
      end_date: '',
      active: true,
      contract: {
        id: 'k-spare', name: '予備契約', service_type: 'レンタル', kind: '個人レンタル',
        start_date: '2026-04-01', end_date: '', active: true, uniforms: [],
      },
      lines: [],
    },
    {
      ref: '2:dep1:k-float',
      source_ref: '2:dep1:k-float',
      customer_id: 2,
      node_id: null,
      department_id: 'dep1',
      department: '本社',
      contract_key: 'k-float',
      scope_name: '顧客共通',
      origin: 'company',
      applies: [{ node_id: 'ghost', name: '架空店' }],
      service_type: 'レンタル',
      start_date: '2026-05-01',
      end_date: '',
      active: true,
      contract: {
        id: 'k-float', name: '浮き契約', service_type: 'レンタル', kind: '個人レンタル',
        start_date: '2026-05-01', end_date: '', active: true,
        uniforms: [{ id: 'u-float', customer_product_id: 10, display_name: '作業白衣', default_qty: 1, active: true }],
      },
      lines: [],
    },
  ]
}

async function boot(search = '/rental', { canWrite = true, lastCustomer = undefined, contractMasters = undefined, commonContracts = undefined } = {}) {
  const masters = contractMasters || defaultContractMasters()
  const state = { calls: [], recordCalls: [], canWrite, customers, masters, contractMasters: masters, commonContracts, scrolls: [] }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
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
    const unlisted = $('#structure-unlisted-contracts')
    assert.ok($('#structure-body').compareDocumentPosition(unlisted) & 4)
    assert.ok(unlisted.compareDocumentPosition($('#structure-contract-detail')) & 4)
    assert.strictEqual(unlisted.hidden, false)
    assert.ok(unlisted.textContent.includes('構成図に未配置・停止中の契約'))
    assert.strictEqual(unlisted.querySelectorAll('.rental-structure-dep-contract').length, 0)
    assert.strictEqual(unlisted.querySelector('[data-structure-ref="1:dep1:k-rental"]'), null)
    assert.strictEqual(unlisted.querySelector('[data-structure-ref="1:dep1:k-cl"]'), null)
    const stoppedChip = unlisted.querySelector('[data-structure-ref="scope:s2:1:dep1:k-custom"]')
    const spareChip = unlisted.querySelector('[data-structure-ref="1:dep-spare:k-spare"]')
    assert.ok(stoppedChip.textContent.includes('札幌特別'))
    assert.deepStrictEqual([...stoppedChip.querySelectorAll('.structure-unlisted-status')].map((el) => el.textContent), ['停止中'])
    assert.ok(spareChip.textContent.includes('予備契約'))
    assert.deepStrictEqual([...spareChip.querySelectorAll('.structure-unlisted-status')].map((el) => el.textContent), ['未割当'])
    assert.strictEqual(stoppedChip.getAttribute('role'), 'button')
    assert.strictEqual(stoppedChip.getAttribute('tabindex'), '0')
    const rental = ctx.document.querySelector('.rental-structure-dep-contract[data-structure-ref="1:dep1:k-rental"]')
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
    assert.strictEqual(cardText(detail, '適用先'), '2拠点（本店、支店）')
    assert.ok(![...detail.querySelectorAll('.badge')].some((el) => el.textContent === '拠点カスタム' || el.textContent === '停止中'))
    const rentalEdit = detail.querySelector('a')
    assert.strictEqual(rentalEdit.textContent, '顧客・契約管理で変更')
    assert.ok(rentalEdit.getAttribute('href').includes('/customer-contracts'))
    assert.ok(rentalEdit.getAttribute('href').includes('contract_key=k-rental'))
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
    assert.strictEqual(cardText($('#structure-contract-detail'), '適用先'), '未割当')
    stoppedChip.click()
    await settle()
    assert.ok(stoppedChip.classList.contains('is-selected'))
    assert.ok(!cl.classList.contains('is-selected'))
    const stoppedDetail = $('#structure-contract-detail')
    assert.strictEqual(stoppedDetail.hidden, false)
    assert.strictEqual(cardText(stoppedDetail, '適用先'), '札幌店')
    assert.ok([...stoppedDetail.querySelectorAll('.badge')].some((el) => el.textContent === '拠点カスタム'))
    assert.ok([...stoppedDetail.querySelectorAll('.badge')].some((el) => el.textContent === '停止中'))
    assert.ok(stoppedDetail.textContent.includes('作業白衣'))
    assert.ok(stoppedDetail.querySelector('img').getAttribute('src').includes('/api/web-request/product-photo/1?v=4'))
    const stoppedEdit = stoppedDetail.querySelector('a')
    assert.strictEqual(stoppedEdit.textContent, '顧客・契約管理で変更')
    assert.ok(stoppedEdit.getAttribute('href').includes('/customer-contracts'))
    assert.ok(stoppedEdit.getAttribute('href').includes('contract_key=k-custom'))
    stoppedChip.dispatchEvent(new ctx.window.KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    await settle()
    assert.strictEqual($('#structure-contract-detail').hidden, true)
    assert.ok(!stoppedChip.classList.contains('is-selected'))
    stoppedChip.dispatchEvent(new ctx.window.KeyboardEvent('keydown', { key: ' ', bubbles: true }))
    await settle()
    assert.strictEqual($('#structure-contract-detail').hidden, false)
    assert.ok(stoppedChip.classList.contains('is-selected'))
    $('#menu-customer-name').click()
    await settle()
    assert.strictEqual($('#customer-list').open, true)
    assert.strictEqual($('#structure-contract-detail').hidden, false)
    ctx.document.querySelector('[data-list-customer="2"]').click()
    await settle()
    assert.strictEqual($('#customer-list').open, false)
    assert.strictEqual($('#structure-contract-detail').hidden, true)
    assert.ok(!$('#structure-contract-detail').textContent.includes('本店レンタル'))
    const floatBox = $('#structure-unlisted-contracts')
    assert.strictEqual(floatBox.hidden, false)
    const floatChip = floatBox.querySelector('[data-structure-ref="2:dep1:k-float"]')
    assert.ok(floatChip.textContent.includes('浮き契約'))
    assert.deepStrictEqual([...floatChip.querySelectorAll('.structure-unlisted-status')].map((el) => el.textContent), ['未配置'])
    assert.strictEqual($('#structure-body').querySelectorAll('.rental-structure-dep-contract').length, 0)
    assert.ok(!$('#structure-body').textContent.includes('浮き契約'))
    floatChip.click()
    await settle()
    assert.ok(floatChip.classList.contains('is-selected'))
    assert.strictEqual($('#structure-contract-detail').hidden, false)
    assert.strictEqual(cardText($('#structure-contract-detail'), '適用先'), '架空店')
    assert.ok($('#structure-contract-detail').textContent.includes('浮き契約'))
    assert.ok($('#structure-contract-detail').querySelector('a').getAttribute('href').includes('contract_key=k-float'))
  }

  {
    const ctx = await boot('/rental?customer_id=1&tab=home')
    const { $, state, window } = ctx
    $('#menu-customer-name').click()
    await settle()
    assert.strictEqual($('#customer-list').open, true)
    assert.strictEqual($('#customer-workspace').hidden, false)
    assert.strictEqual($('#customer-nav').hidden, false)
    assert.strictEqual($('#menu-customer-value').textContent, 'ダミー顧客甲')
    assert.strictEqual(ctx.document.querySelector('[data-list-customer="1"]').getAttribute('aria-current'), 'true')
    assert.ok(window.location.search.includes('customer_id=1'))
    assert.ok(!window.location.search.includes('view=pick'))
    $('#customer-list-close').click()
    assert.strictEqual($('#customer-list').open, false)
    assert.ok($('#customer-name').textContent.includes('ダミー顧客甲'))
    $('#menu-customer-name').click()
    ctx.document.querySelector('[data-list-customer="2"]').click()
    await settle()
    assert.ok(window.location.search.includes('customer_id=2'))
    assert.strictEqual($('#menu-customer-value').textContent, 'ダミー顧客乙')
    window.history.back()
    await settle()
    assert.strictEqual($('#customer-workspace').hidden, false)
    assert.ok(window.location.search.includes('customer_id=1'))
    assert.ok(!window.location.search.includes('view=pick'))
    assert.ok($('#customer-name').textContent.includes('ダミー顧客甲'))
    window.history.forward()
    await settle()
    assert.ok(window.location.search.includes('customer_id=2'))
    assert.strictEqual($('#customer-nav').hidden, false)
    assert.strictEqual($('#menu-customer-value').textContent, 'ダミー顧客乙')
    assert.strictEqual(state.recordCalls.filter((call) => call.entity === 'summary' && call.customerId === '').length, 0)
  }

  {
    const ctx = await boot('/rental?customer_id=1&tab=contracts')
    await settle()
    assert.ok(!ctx.state.recordCalls.some((call) => call.entity === 'contracts'))
    assert.ok(ctx.window.location.search.includes('tab=home'))
    assert.ok(!ctx.window.location.search.includes('tab=contracts'))
    assert.ok(ctx.$('.rental-menu [data-tab="home"]').classList.contains('active'))
    assert.strictEqual(ctx.$('.rental-menu [data-tab="contracts"]'), null)
    assert.strictEqual(ctx.$('#home').hidden, false)
    assert.strictEqual(ctx.$('#ledger').hidden, true)
    assert.ok(!ctx.$('#structure-panel').hidden)
    ctx.document.querySelector('.rental-structure-dep-contract[data-structure-ref="1:dep1:k-rental"]').click()
    await settle()
    const detail = ctx.$('#structure-contract-detail')
    assert.strictEqual(detail.hidden, false)
    assert.strictEqual(cardText(detail, '適用先'), '2拠点（本店、支店）')
    assert.ok(detail.querySelector('img').getAttribute('src').includes('/api/web-request/product-photo/1?v=4'))
    assert.ok(detail.querySelector('.uniform-thumb-empty'))
    assert.strictEqual(detail.querySelector('a').textContent, '顧客・契約管理で変更')
  }

  {
    const quiet = await boot('/rental?customer_id=1&tab=home', { canWrite: false })
    await settle()
    quiet.document.querySelector('.rental-structure-dep-contract[data-structure-ref="1:dep1:k-rental"]').click()
    await settle()
    assert.strictEqual(quiet.$('#structure-contract-detail').querySelector('a'), null)
    assert.ok(!quiet.$('#structure-contract-detail').textContent.includes('顧客・契約管理で変更'))
  }

  {
    const placedOnly = [{
      ref: '1:dep1:k-rental',
      source_ref: '1:dep1:k-rental',
      customer_id: 1,
      department_id: 'dep1',
      department: '本店営業',
      contract_key: 'k-rental',
      origin: 'company',
      applies: [],
      contract: rentalContract,
    }]
    const hidden = await boot('/rental?customer_id=1&tab=home', { contractMasters: placedOnly })
    await settle()
    assert.strictEqual(hidden.$('#structure-unlisted-contracts').hidden, true)
    assert.strictEqual(hidden.$('#structure-unlisted-contracts').textContent.trim(), '')
    hidden.document.querySelector('.rental-structure-dep-contract[data-structure-ref="1:dep1:k-rental"]').click()
    await settle()
    assert.strictEqual(cardText(hidden.$('#structure-contract-detail'), '適用先'), '未割当')
  }

  {
    const remembered = await boot('/rental', { lastCustomer: 1 })
    assert.strictEqual(remembered.$('#customer-workspace').hidden, false)
    assert.strictEqual(remembered.$('#customer-list').open, false)
    assert.ok(remembered.$('#customer-name').textContent.includes('ダミー顧客甲'))
    assert.ok(remembered.window.location.search.includes('customer_id=1'))
    assert.ok(remembered.window.location.search.includes('tab=home'))
    assert.strictEqual(remembered.window.localStorage.getItem('instruction-desk.rental.last-customer-id'), '1')

    const missing = await boot('/rental', { lastCustomer: 999 })
    assert.strictEqual(missing.$('#customer-empty').hidden, false)
    assert.ok(missing.$('#customer-empty').textContent.includes('顧客を選択してください'))
    assert.strictEqual(missing.$('#customer-workspace').hidden, false)
    assert.strictEqual(missing.$('#customer-list').open, true)
    assert.strictEqual(missing.$('#menu-customer-value').textContent, '未選択（クリックして選択）')
    assert.strictEqual(missing.window.localStorage.getItem('instruction-desk.rental.last-customer-id'), null)

    const invalid = await boot('/rental?customer_id=999&tab=home', { lastCustomer: 1 })
    assert.strictEqual(invalid.$('#customer-empty').hidden, false)
    assert.strictEqual(invalid.$('#customer-workspace').hidden, false)
    assert.strictEqual(invalid.$('#customer-list').open, true)
    assert.ok(invalid.$('#error').textContent.includes('顧客'))
    assert.ok(!invalid.window.location.search.includes('customer_id=1'))
    assert.strictEqual(invalid.window.localStorage.getItem('instruction-desk.rental.last-customer-id'), '1')
  }

  {
    const scopeRental = {
      ref: 'scope:s1:1:dep1:k-rental',
      customer_id: 1,
      node_id: 's1',
      department_id: 'dep1',
      department: '本店営業',
      scope_name: '本店',
      contract_key: 'k-rental',
      contract: rentalContract,
    }
    const companyRental = {
      ref: '1:dep1:k-rental',
      source_ref: '1:dep1:k-rental',
      customer_id: 1,
      node_id: null,
      department_id: 'dep1',
      department: '本店営業',
      contract_key: 'k-rental',
      scope_name: '顧客共通',
      origin: 'company',
      applies: [{ node_id: 's1', name: '本店' }],
      active: true,
      contract: rentalContract,
      lines: [],
    }
    const placedOnly = await boot('/rental?customer_id=1&tab=home', {
      contractMasters: [companyRental],
      commonContracts: [scopeRental],
    })
    assert.ok(placedOnly.document.querySelector('.rental-structure-dep-contract[data-structure-ref="scope:s1:1:dep1:k-rental"]'))
    assert.strictEqual(placedOnly.$('#structure-unlisted-contracts').hidden, true)
    assert.strictEqual(placedOnly.$('#structure-unlisted-contracts').textContent.trim(), '')
    assert.strictEqual(placedOnly.$('#structure-unlisted-contracts').querySelector('[data-structure-ref="1:dep1:k-rental"]'), null)
    placedOnly.document.querySelector('.rental-structure-dep-contract[data-structure-ref="scope:s1:1:dep1:k-rental"]').click()
    await settle()
    assert.strictEqual(cardText(placedOnly.$('#structure-contract-detail'), '適用先'), '本店')
    assert.ok(placedOnly.$('#structure-contract-detail').textContent.includes('本店レンタル'))

    const sales = {
      ref: '1:dep-sales:k-same',
      source_ref: '1:dep-sales:k-same',
      customer_id: 1,
      node_id: null,
      department_id: 'dep-sales',
      department: '営業',
      contract_key: 'k-same',
      origin: 'company',
      applies: [],
      active: true,
      contract: {
        id: 'k-same-sales', name: '共通名契約', service_type: 'レンタル', kind: '個人レンタル',
        start_date: '2026-04-01', end_date: '', active: true, uniforms: [],
      },
      lines: [],
    }
    const localContract = {
      id: 'k-local', name: '配置済みカスタム', service_type: 'レンタル', kind: '個人レンタル',
      start_date: '2026-04-01', end_date: '', active: true, uniforms: [],
    }
    const mixed = await boot('/rental?customer_id=1&tab=home', {
      contractMasters: [
        {
          ref: '1:dep-stop:k-stop',
          source_ref: '1:dep-stop:k-stop',
          customer_id: 1,
          node_id: null,
          department_id: 'dep-stop',
          department: '整備',
          contract_key: 'k-stop',
          origin: 'company',
          applies: [{ node_id: 's1', name: '整備棟' }],
          active: false,
          contract: {
            id: 'k-stop', name: '停止契約', service_type: 'レンタル', kind: '個人レンタル',
            start_date: '2026-01-01', end_date: '', active: false, uniforms: [],
          },
          lines: [],
        },
        companyRental,
        sales,
        Object.assign({}, sales),
        {
          ref: '1:dep-admin:k-same',
          source_ref: '1:dep-admin:k-same',
          customer_id: 1,
          node_id: null,
          department_id: 'dep-admin',
          department: '総務',
          contract_key: 'k-same',
          origin: 'company',
          applies: [],
          active: true,
          contract: {
            id: 'k-same-admin', name: '共通名契約', service_type: 'レンタル', kind: '個人レンタル',
            start_date: '2026-04-01', end_date: '', active: true, uniforms: [],
          },
          lines: [],
        },
        {
          ref: 'scope:s9:1:dep-field:k-field',
          source_ref: 'scope:s9:1:dep-field:k-field',
          customer_id: 1,
          node_id: 's9',
          department_id: 'dep-field',
          department: '現場',
          contract_key: 'k-field',
          scope_name: '出張所',
          origin: 'site_custom',
          applies: [{ node_id: 's9', name: '出張所' }],
          active: true,
          contract: {
            id: 'k-field', name: '現場特別', service_type: 'レンタル', kind: '個人レンタル',
            start_date: '2026-04-01', end_date: '', active: true, uniforms: [],
          },
          lines: [],
        },
        {
          ref: 'placed-site-custom-alias',
          source_ref: 'placed-site-custom-alias',
          customer_id: 1,
          node_id: 's1',
          department_id: 'dep-local',
          department: '本店営業',
          contract_key: 'k-local',
          scope_name: '本店',
          origin: 'site_custom',
          applies: [{ node_id: 's1', name: '本店' }],
          active: true,
          contract: localContract,
          lines: [],
        },
      ],
      commonContracts: [
        scopeRental,
        {
          ref: 'scope:s1:1:dep-local:k-local',
          customer_id: 1,
          node_id: 's1',
          department_id: 'dep-local',
          department: '本店営業',
          contract_key: 'k-local',
          contract: localContract,
        },
      ],
    })
    const box = mixed.$('#structure-unlisted-contracts')
    assert.strictEqual(box.hidden, false)
    const chips = [...box.querySelectorAll('.structure-unlisted-contract')]
    const chipLabel = (el) => [...el.childNodes].filter((node) => node.nodeType === 3).map((node) => node.textContent).join('').trim()
    assert.deepStrictEqual(chips.map((el) => el.getAttribute('data-structure-ref')), [
      '1:dep-stop:k-stop',
      '1:dep-sales:k-same',
      '1:dep-admin:k-same',
      'scope:s9:1:dep-field:k-field',
    ])
    assert.strictEqual(new Set(chips.map((el) => el.getAttribute('data-structure-ref'))).size, chips.length)
    assert.strictEqual(box.querySelectorAll('[data-structure-ref="1:dep-sales:k-same"]').length, 1)
    assert.deepStrictEqual(chips.map(chipLabel), [
      '停止契約（整備）',
      '共通名契約（営業）',
      '共通名契約（総務）',
      '現場特別（現場／出張所）',
    ])
    assert.deepStrictEqual(chips.map((el) => [...el.querySelectorAll('.structure-unlisted-status')].map((status) => status.textContent)), [
      ['停止中'],
      ['未割当'],
      ['未割当'],
      ['未配置'],
    ])
    assert.strictEqual(box.querySelector('[data-structure-ref="1:dep1:k-rental"]'), null)
    assert.strictEqual(box.querySelector('[data-structure-ref="placed-site-custom-alias"]'), null)
    assert.ok(!box.textContent.includes('本店レンタル'))
    assert.ok(!box.textContent.includes('配置済みカスタム'))
    mixed.document.querySelector('.rental-structure-dep-contract[data-structure-ref="scope:s1:1:dep1:k-rental"]').click()
    await settle()
    const detail = mixed.$('#structure-contract-detail')
    assert.strictEqual(detail.hidden, false)
    assert.strictEqual(cardText(detail, '適用先'), '本店')
    assert.ok(detail.textContent.includes('本店レンタル'))
    assert.ok(![...detail.querySelectorAll('.badge')].some((el) => el.textContent === '拠点カスタム'))
  }

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exitCode = 1
})
