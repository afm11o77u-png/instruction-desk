'use strict'
/**
 * ユニフォーム管理・顧客選択起点の DOM テスト（jsdom）。
 * a〜h: 未選択の案内／顧客ポップアップ／顧客オープン／URL／権限。契約タブはなく、?tab=contracts は概要へ戻す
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
  { id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ', tradeTypes: ['レンタル', 'CL'] },
  { id: 2, name: 'ダミー顧客乙', kana: 'ダミーオツ', tradeTypes: [] },
  { id: 3, name: 'ダミー顧客丙', kana: 'ダミーヘイ', tradeTypes: [] },
]

const counts = [
  { customer_id: 1, contracts: 1, wearers: 2, units: 3, loaned: 1, assigned: 0, return_pending: 1 },
  { customer_id: 2, contracts: 0, wearers: 0, units: 0, loaned: 0, assigned: 0, return_pending: 0 },
  { customer_id: 3, contracts: 1, wearers: 0, units: 0, loaned: 0, assigned: 0, return_pending: 0 },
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

function activeMenu(document) {
  return [...document.querySelectorAll('.rental-menu .active')].map((el) => el.id || el.dataset.tab)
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
          products: [],
          handles: [],
          sites: [],
          presets: [],
          common_contracts: state.commonContracts || [
            {
              ref: '1:dep-site:k1', customer_id: 1, node_id: 's1', department_id: 'dep-site',
              department: '本店営業', scope_name: '本店',
              contract: { id: 'k1', name: '本店レンタル', active: true },
            },
            {
              ref: '1:dep-site:k1b', customer_id: 1, node_id: 's1', department_id: 'dep-site',
              department: '本店営業', scope_name: '本店',
              contract: { id: 'k1b', name: '本店リース', active: true },
            },
            {
              ref: '1:dep-site2:k1c', customer_id: 1, node_id: 's1', department_id: 'dep-site2',
              department: '本店管理', scope_name: '本店',
              contract: { id: 'k1c', name: '管理CL', active: true },
            },
            {
              ref: '1:dep-region:k2', customer_id: 1, node_id: 'r1', department_id: 'dep-region',
              department: '北海道事務', scope_name: '北海道',
              contract: { id: 'k2', name: '北海道CL', active: true },
            },
            {
              ref: '1:dep-common:k3', customer_id: 1, node_id: null, department_id: 'dep-common',
              department: '共通総務', scope_name: '顧客共通',
              contract: { id: 'k3', name: '全社リース', active: true },
            },
            {
              ref: '1:dep-site:k-off', customer_id: 1, node_id: 's1', department_id: 'dep-site',
              department: '本店営業', scope_name: '本店',
              contract: { id: 'k-off', name: '停止契約', active: false },
            },
          ],
          sharedContracts: true,
          canWrite: state.canWrite,
          canImport: !!state.canImport,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/organization?')) {
      const q = new URL(u, 'http://local').searchParams
      const customerId = q.get('customer_id')
      state.orgCalls.push({ customerId })
      if (state.blockOrg) {
        await new Promise((resolve) => { state.orgWaiters.push(resolve) })
      }
      if (state.failOrg) {
        return { ok: false, json: async () => ({ error: '構成図の取得に失敗しました' }) }
      }
      let nodes = []
      if (Number(customerId) === 1) {
        nodes = [
          { id: 'c1', parent_id: null, kind: 'company', name: 'ダミー顧客甲', site_type: '', direct_group_name: '直轄' },
          { id: 's1', parent_id: 'c1', kind: 'site', name: '本店', site_type: 'その他', direct_group_name: '' },
          { id: 'r1', parent_id: 'c1', kind: 'region', name: '北海道', site_type: '', direct_group_name: '' },
          { id: 's2', parent_id: 'r1', kind: 'site', name: '札幌店', site_type: '店舗', direct_group_name: '' },
        ]
      } else if (Number(customerId) === 3) {
        nodes = [
          { id: 'c3', parent_id: null, kind: 'company', name: 'ダミー顧客丙', site_type: '', direct_group_name: '' },
          { id: 's3', parent_id: 'c3', kind: 'site', name: '丙本店', site_type: '店舗', direct_group_name: '' },
        ]
      }
      return { ok: true, json: async () => ({ customer_id: Number(customerId), nodes }) }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const customerId = q.get('customer_id')
      state.recordCalls.push({ entity, customerId, status: q.get('status'), q: q.get('q') })
      if (entity === 'summary') {
        return {
          ok: true,
          json: async () => ({
            contracts: customerId ? 1 : 2,
            wearers: customerId ? 2 : 3,
            active_wearers: customerId ? 1 : 2,
            sites: customerId ? 1 : 2,
            units: customerId ? 3 : 4,
            loaned: customerId ? 1 : 1,
            assigned: 0,
            in_use: customerId ? 1 : 1,
            in_use_by_service: [
              { service_type: 'レンタル', count: customerId ? 1 : 1 },
              { service_type: 'リース', count: 0 },
              { service_type: 'CL', count: 0 },
            ],
            return_pending: customerId ? 1 : 1,
          }),
        }
      }
      if (entity === 'customer_counts') {
        return { ok: true, json: async () => ({ rows: counts }) }
      }
      if (entity === 'contracts') {
        return {
          ok: true,
          json: async () => ({
            rows: customerId
              ? [{ id: 10, customer_id: Number(customerId), name: '契約', service_type: 'レンタル', kind: '個人レンタル', start_date: '2026-01-01', end_date: '', active: 1, lines: [] }]
              : [],
            total: customerId ? 1 : 0,
            page: 1,
            pageSize: 50,
          }),
        }
      }
      if (entity === 'wearers' || entity === 'units' || entity === 'loans' || entity === 'events') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: false, json: async () => ({ error: 'unknown entity ' + entity }) }
    }
    if (u === '/api/rental/save') {
      state.saves.push(JSON.parse(opts.body))
      return { ok: true, json: async () => ({ ok: true, id: 99 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search = '/rental', { canWrite = true, canImport = false, customerList = customers, blockOrg = false, failOrg = false, lastCustomer = undefined } = {}) {
  const state = {
    calls: [], recordCalls: [], orgCalls: [], saves: [], canWrite, canImport, customers: customerList,
    blockOrg, failOrg, orgWaiters: [],
  }
  state.releaseOrg = () => {
    const waiters = state.orgWaiters.splice(0, state.orgWaiters.length)
    waiters.forEach((resolve) => resolve())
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
  if (lastCustomer !== undefined) {
    window.localStorage.setItem('instruction-desk.rental.last-customer-id', String(lastCustomer))
  }
  state.scrolls = []
  window.HTMLElement.prototype.scrollIntoView = function scrollIntoView(opts) {
    state.scrolls.push({ id: this.id, block: opts && opts.block })
  }
  const stack = [new URL(search, 'http://local').href]
  let index = 0
  const applyUrl = (url) => {
    const next = new URL(url, 'http://local')
    dom.reconfigure({ url: next.href })
  }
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

;(async () => {
  // a: no customer_id → empty prompt and the customer popup, no full-screen picker
  {
    const { $, document } = await boot('/rental')
    assert.strictEqual($('#customer-pick'), null)
    assert.strictEqual($('#pick-customer'), null)
    assert.strictEqual($('#change-customer'), null)
    assert.strictEqual($('#menu-change-customer'), null)
    assert.strictEqual($('#customer-workspace').hidden, false)
    assert.strictEqual($('#customer-empty').hidden, false)
    assert.ok($('#customer-empty').textContent.includes('顧客を選択してください'))
    assert.strictEqual($('#workspace-pick-customer').textContent, '顧客を選ぶ')
    assert.strictEqual($('#customer-selected').hidden, true)
    assert.strictEqual($('#customer-list').open, true)
    assert.ok($('#customer-list-search'))
    assert.ok($('#customer-list-index'))
    assert.ok($('#customer-list-grid'))
    assert.strictEqual($('#menu-customer-name').tagName, 'BUTTON')
    assert.strictEqual($('#menu-customer-value').textContent, '未選択')
    assert.strictEqual($('#menu-customer-hint').hidden, false)
    assert.strictEqual($('#menu-customer-hint').textContent, '選択')
    assert.ok(!$('#tabs'))
    assert.ok(!$('#customer-nav').hidden)
    assert.deepStrictEqual(activeMenu(document), ['home'])
    assert.strictEqual($('.rental-menu [data-tab="home"]').getAttribute('href'), '/rental')
    assert.strictEqual($('.rental-menu [data-tab="contracts"]'), null)
    assert.strictEqual($('.rental-menu [data-tab="uniforms"]').getAttribute('href'), '/rental/uniforms')
    assert.strictEqual(document.querySelector('.start-cards'), null)
    assert.ok(!document.body.textContent.includes('この顧客の登録を始める'))
    assert.ok(!document.body.textContent.includes('この土台でできること'))
    assert.strictEqual(document.querySelectorAll('[data-workspace-switch]').length, 1)

    $('#customer-list-close').click()
    assert.strictEqual($('#customer-list').open, false)
    $('#workspace-pick-customer').click()
    assert.strictEqual($('#customer-list').open, true)
    const dlg = $('#customer-list')
    dlg.dispatchEvent(new document.defaultView.MouseEvent('click', { bubbles: true, clientX: 8, clientY: 8 }))
    assert.strictEqual(dlg.open, false)
    $('#menu-customer-name').click()
    assert.strictEqual(dlg.open, true)
    dlg.dispatchEvent(new document.defaultView.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
    assert.strictEqual(dlg.open, false)
  }

  // b: the popup lists every customer and filters from its search box
  {
    const { $, document } = await boot('/rental')
    const ids = () => [...document.querySelectorAll('[data-list-customer]')].map((el) => Number(el.dataset.listCustomer)).sort((a, b) => a - b)
    assert.deepStrictEqual(ids(), [1, 2, 3])
    $('#customer-list-search').value = '丙'
    $('#customer-list-search').dispatchEvent(new document.defaultView.Event('input', { bubbles: true }))
    assert.deepStrictEqual(ids(), [3])
    $('#customer-list-search').value = ''
    $('#customer-list-search').dispatchEvent(new document.defaultView.Event('input', { bubbles: true }))
    assert.deepStrictEqual(ids(), [1, 2, 3])
  }

  // c: choosing a customer in the popup closes it and opens that customer's overview
  {
    const ctx = await boot('/rental')
    const { $, document, state, window } = ctx
    assert.strictEqual($('#customer-list').open, true)
    document.querySelector('[data-list-customer="1"]').click()
    await settle()
    assert.strictEqual($('#customer-list').open, false)
    assert.strictEqual($('#customer-workspace').hidden, false)
    assert.strictEqual($('#customer-empty').hidden, true)
    assert.ok($('#customer-name').textContent.includes('ダミー顧客甲'))
    assert.ok($('#customer-trades').hidden)
    assert.strictEqual($('#menu-customer-value').textContent, 'ダミー顧客甲')
    assert.strictEqual($('#menu-customer-hint').hidden, false)
    assert.strictEqual($('#menu-customer-hint').textContent, '変更')
    assert.ok(!$('#customer-nav').hidden)
    assert.deepStrictEqual(activeMenu(document), ['home'])
    assert.ok($('.rental-menu [data-tab="home"]').classList.contains('active'))
    assert.ok(window.location.search.includes('customer_id=1'))
    assert.ok(window.location.search.includes('tab=home'))
    assert.strictEqual(window.location.pathname, '/rental')
    assert.strictEqual($('.rental-menu [data-tab="home"]').getAttribute('href'), '/rental?customer_id=1&tab=home')
    assert.strictEqual($('.rental-menu [data-tab="contracts"]'), null)
    assert.strictEqual($('.rental-menu [data-tab="uniforms"]').getAttribute('href'), '/rental/uniforms?customer_id=1')
    assert.ok(!state.recordCalls.some((c) => c.entity === 'contracts'))
    assert.strictEqual(window.location.pathname, '/rental')
    assert.ok(window.location.search.includes('tab=home'))
    assert.ok($('.rental-menu [data-tab="home"]').classList.contains('active'))
    assert.strictEqual($('.rental-menu [data-tab="home"]').getAttribute('aria-current'), 'page')
  }

  // d: overview ignores uniforms query (server redirects those); invalid customer stays on the pick list
  {
    const ignored = await boot('/rental?customer_id=1&tab=uniforms')
    assert.ok(ignored.$('.rental-menu [data-tab="home"]').classList.contains('active'))
    assert.ok(ignored.window.location.search.includes('tab=home'))
    assert.strictEqual(ignored.window.location.pathname, '/rental')
    assert.strictEqual(ignored.$('#home').hidden, false)

    const bad = await boot('/rental/uniforms?customer_id=999')
    assert.strictEqual(bad.$('#customer-workspace').hidden, false)
    assert.strictEqual(bad.$('#customer-empty').hidden, false)
    assert.ok(bad.$('#customer-empty').textContent.includes('顧客を選択してください'))
    assert.ok(bad.$('#error').textContent.includes('顧客'))
    assert.strictEqual(bad.$('#customer-list').open, true)
    assert.strictEqual(bad.$('#menu-customer-value').textContent, '未選択')
    assert.strictEqual(bad.window.location.pathname, '/rental/uniforms')
    assert.strictEqual(bad.$('#home').hidden, true)
    assert.ok(!bad.$('#customer-nav').hidden)
    assert.deepStrictEqual(activeMenu(bad.document), ['uniforms'])
  }

  // e: editor customer locked; save payload customer_id matches
  {
    const { $, document, state, window } = await boot('/rental/uniforms?customer_id=1')
    await settle()
    $('#create').click()
    await settle()
    assert.ok($('#editor').open)
    assert.ok($('.editor-customer-locked'))
    assert.strictEqual($('[name=customer_id]').value, '1')
    assert.ok(!$('#editor-customer-list'))
    $('[name=employee_code]').value = 'E-1'
    $('[name=name]').value = '新規着用者'
    $('#edit-form').dispatchEvent(new window.Event('submit', { bubbles: true, cancelable: true }))
    // form onsubmit is assigned; trigger via requestSubmit if available
    if ($('#edit-form').requestSubmit) $('#edit-form').requestSubmit()
    else {
      const ev = new window.Event('submit', { bubbles: true, cancelable: true })
      $('#edit-form').dispatchEvent(ev)
    }
    await settle()
    assert.ok(state.saves.length >= 1)
    assert.strictEqual(Number(state.saves[state.saves.length - 1].customer_id), 1)
  }

  // f: ?tab=contracts falls back to the overview. Shared contracts link stays on the banner.
  {
    const ctx = await boot('/rental?customer_id=1&tab=contracts')
    const { $ } = ctx
    await settle()
    assert.ok(ctx.window.location.search.includes('tab=home'))
    assert.ok(!ctx.window.location.search.includes('tab=contracts'))
    assert.strictEqual($('.rental-menu [data-tab="contracts"]'), null)
    assert.ok($('.rental-menu [data-tab="home"]').classList.contains('active'))
    assert.strictEqual($('#home').hidden, false)
    assert.strictEqual($('#ledger').hidden, true)
    assert.ok(!$('#structure-panel').hidden)
    assert.ok(!ctx.state.recordCalls.some((c) => c.entity === 'contracts'))
    assert.strictEqual($('#shared-contracts-open').hidden, false)
    assert.ok($('#shared-contracts-open').href.includes('/customer-contracts'))
  }

  // g: the selected-customer card opens the popup without leaving the workspace
  {
    const { $ } = await boot('/rental?customer_id=1&tab=home')
    await settle()
    assert.strictEqual($('#customer-list').open, false)
    $('#menu-customer-name').click()
    await settle()
    assert.strictEqual($('#customer-list').open, true)
    assert.strictEqual($('#customer-workspace').hidden, false)
    assert.strictEqual($('#customer-empty').hidden, true)
    assert.strictEqual($('#menu-customer-value').textContent, 'ダミー顧客甲')
    $('#customer-list-close').click()
    assert.strictEqual($('#customer-list').open, false)
    assert.ok($('#customer-name').textContent.includes('ダミー顧客甲'))
  }

  // h: canWrite false → no create / return actions
  {
    const { $, document } = await boot('/rental/uniforms?customer_id=1', { canWrite: false })
    await settle()
    assert.strictEqual($('#create').hidden, true)
    assert.strictEqual($('#shared-contracts-open').hidden, true)
  }

  // i: structure loads on deep link home, side-menu return, history, and customer change
  {
    const deep = await boot('/rental?customer_id=1&tab=home')
    await settle()
    assert.ok(deep.state.orgCalls.some((c) => c.customerId === '1'))
    assert.ok(!deep.$('#structure-panel').hidden)
    assert.ok(deep.$('#structure-body').textContent.includes('本店'))
    const size = deep.$('#structure-diagram-size')
    const body = deep.$('#structure-body')
    assert.ok(size)
    assert.ok(body.contains(size))
    assert.ok(deep.$('#summary .stat-main .stat-breakdown'))

    assert.strictEqual(deep.$('.rental-menu [data-tab="home"]').getAttribute('href'), '/rental?customer_id=1&tab=home')
    assert.strictEqual(deep.$('.rental-menu [data-tab="contracts"]'), null)
    assert.strictEqual(deep.$('.rental-menu [data-tab="uniforms"]').getAttribute('href'), '/rental/uniforms?customer_id=1')

    const hist = await boot('/rental?customer_id=1&tab=home')
    await settle()
    hist.$('#menu-customer-name').click()
    hist.document.querySelector('[data-list-customer="3"]').click()
    await settle()
    assert.ok(hist.$('#structure-body').textContent.includes('丙本店'))
    const beforeBack = hist.state.orgCalls.length
    hist.window.history.back()
    await settle()
    assert.ok(hist.window.location.search.includes('customer_id=1'))
    assert.ok(hist.window.location.search.includes('tab=home'))
    assert.ok(hist.state.orgCalls.slice(beforeBack).some((c) => c.customerId === '1'))
    assert.ok(hist.$('#structure-body').textContent.includes('本店'))
    assert.strictEqual(hist.$('#menu-customer-value').textContent, 'ダミー顧客甲')

    const swap = await boot('/rental')
    await settle()
    assert.strictEqual(swap.$('#customer-list').open, true)
    swap.document.querySelector('[data-list-customer="1"]').click()
    await settle()
    assert.ok(swap.$('#structure-body').textContent.includes('本店'))
    const beforeSwap = swap.state.orgCalls.length
    swap.$('#menu-customer-name').click()
    swap.document.querySelector('[data-list-customer="3"]').click()
    await settle()
    assert.strictEqual(swap.$('#customer-list').open, false)
    assert.ok(swap.state.orgCalls.slice(beforeSwap).some((c) => c.customerId === '3'))
    assert.ok(swap.$('#structure-body').textContent.includes('丙本店'))
    assert.ok(!swap.$('#structure-body').textContent.includes('本店レンタル'))
    assert.ok(!swap.$('#structure-body').textContent.includes('ダミー顧客甲'))
    assert.strictEqual(swap.$('#menu-customer-value').textContent, 'ダミー顧客丙')
  }

  // j: pageshow(persisted) reloads structure when customer is on home
  {
    const ctx = await boot('/rental?customer_id=1&tab=home')
    await settle()
    assert.ok(ctx.$('#structure-body').textContent.includes('本店'))
    const before = ctx.state.orgCalls.length
    const ev = new ctx.window.Event('pageshow')
    Object.defineProperty(ev, 'persisted', { value: true })
    ctx.window.dispatchEvent(ev)
    await settle()
    assert.ok(ctx.state.orgCalls.slice(before).some((c) => c.customerId === '1'))
    assert.ok(!ctx.$('#structure-panel').hidden)
    assert.ok(ctx.$('#structure-body').textContent.includes('本店'))
    assert.ok(!/読み込み中/.test(ctx.$('#structure-body').textContent))

    // uniforms のときは読み直さない
    const uni = await boot('/rental/uniforms?customer_id=1')
    await settle()
    const beforeUni = uni.state.orgCalls.length
    const ev2 = new uni.window.Event('pageshow')
    Object.defineProperty(ev2, 'persisted', { value: true })
    uni.window.dispatchEvent(ev2)
    await settle()
    assert.strictEqual(uni.state.orgCalls.length, beforeUni)
  }

  // k: 応答前でも枠が出て中身が空でない（直接・tabなし・一覧・popstate・pageshow）
  async function assertPanelWhileBlocked(label, start) {
    const ctx = await start
    await settle()
    assert.ok(!ctx.$('#structure-panel').hidden, label + ': panel visible before org')
    assert.ok(String(ctx.$('#structure-body').innerHTML || '').trim(), label + ': body not empty')
    assert.ok(/読み込み中/.test(ctx.$('#structure-body').textContent), label + ': loading')
    ctx.state.releaseOrg()
    await settle()
    assert.ok(ctx.$('#structure-body').textContent.includes('本店') || ctx.$('#structure-body').textContent.includes('拠点'), label + ': after load')
    return ctx
  }

  await assertPanelWhileBlocked('deep-home', boot('/rental?customer_id=1&tab=home', { blockOrg: true }))
  await assertPanelWhileBlocked('deep-no-tab', boot('/rental?customer_id=1', { blockOrg: true }))

  {
    const pick = await boot('/rental', { blockOrg: true })
    await settle()
    assert.ok(pick.$('#structure-panel').hidden, 'no customer: panel hidden')
    pick.document.querySelector('[data-list-customer="1"]').click()
    await settle()
    assert.ok(!pick.$('#structure-panel').hidden, 'popup select: panel visible')
    assert.ok(String(pick.$('#structure-body').innerHTML || '').trim(), 'popup select: body not empty')
    pick.state.releaseOrg()
    await settle()
    assert.ok(pick.$('#structure-body').textContent.includes('本店'))
  }

  {
    const hist = await boot('/rental?customer_id=1&tab=home')
    await settle()
    hist.$('.rental-menu [data-tab="uniforms"]').click()
    await settle()
    assert.ok(hist.$('#structure-panel').hidden, 'uniforms: panel hidden')
    hist.state.blockOrg = true
    hist.window.history.back()
    await settle()
    assert.ok(!hist.$('#structure-panel').hidden, 'popstate home: panel visible')
    assert.ok(String(hist.$('#structure-body').innerHTML || '').trim(), 'popstate home: body not empty')
    hist.state.releaseOrg()
    await settle()
  }

  {
    const ctx = await boot('/rental?customer_id=1&tab=home')
    await settle()
    ctx.state.blockOrg = true
    const before = ctx.state.orgCalls.length
    const ev = new ctx.window.Event('pageshow')
    Object.defineProperty(ev, 'persisted', { value: true })
    ctx.window.dispatchEvent(ev)
    await settle()
    assert.ok(!ctx.$('#structure-panel').hidden, 'pageshow: panel visible')
    assert.ok(String(ctx.$('#structure-body').innerHTML || '').trim(), 'pageshow: body not empty')
    assert.ok(ctx.state.orgCalls.length > before)
    ctx.state.releaseOrg()
    await settle()
  }

  // l: API失敗でも枠が残り、再読み込みが出る／タブ切替で枠の表示が切り替わる
  {
    const fail = await boot('/rental?customer_id=1&tab=home', { failOrg: true })
    await settle()
    assert.ok(!fail.$('#structure-panel').hidden)
    assert.ok(fail.$('#structure-body').textContent.includes('構成図'))
    assert.ok(fail.$('[data-structure-reload]'))
    fail.state.failOrg = false
    fail.$('[data-structure-reload]').click()
    await settle()
    assert.ok(fail.$('#structure-body').textContent.includes('本店'))

    fail.$('.rental-menu [data-tab="uniforms"]').click()
    await settle()
    assert.ok(fail.$('#structure-panel').hidden)
    assert.deepStrictEqual(activeMenu(fail.document), ['uniforms'])
    fail.$('.rental-menu [data-tab="home"]').click()
    await settle()
    assert.ok(!fail.$('#structure-panel').hidden)
    assert.ok(String(fail.$('#structure-body').innerHTML || '').trim())
    assert.deepStrictEqual(activeMenu(fail.document), ['home'])
  }

  // m: 部署ボックス・拠点見出しなし・初期は全体、カテゴリ別へ切り替え
  {
    const ctx = await boot('/rental?customer_id=1&tab=home')
    await settle()
    const body = () => ctx.$('#structure-body').textContent
    assert.ok(!ctx.$('#structure-view-bar').hidden, 'toggle visible when 2+ categories')
    assert.strictEqual(ctx.$('[data-structure-view="all"]').getAttribute('aria-pressed'), 'true')
    assert.strictEqual(ctx.$('[data-structure-view="category"]').getAttribute('aria-pressed'), 'false')
    assert.ok(body().includes('直轄'))
    assert.ok(body().includes('北海道'), 'all view shows every category')
    assert.ok(body().includes('札幌店'))
    assert.ok(body().includes('本店レンタル'))
    assert.ok(body().includes('顧客共通'))
    assert.ok(!body().includes('停止契約'))
    ctx.$('[data-structure-view="category"]').click()
    await settle()
    assert.strictEqual(ctx.$('[data-structure-view="category"]').getAttribute('aria-pressed'), 'true')
    assert.strictEqual(ctx.$('[data-structure-view="all"]').getAttribute('aria-pressed'), 'false')
    assert.ok(body().includes('直轄'))
    assert.ok(body().includes('本店'))
    assert.ok(!body().includes('停止契約'))
    assert.ok(!body().includes('その他'), 'site_type is not shown')
    assert.ok(![...ctx.$('#structure-body').querySelectorAll('.rental-structure-site')].some((el) =>
      el.textContent.includes('拠点') || el.querySelector('.kind') || el.querySelector('small')
    ), 'no 拠点 label or site type under sites')
    const depRows = [...ctx.$('#structure-body').querySelectorAll('.rental-structure-dep')]
    assert.ok(depRows.length >= 3, 'one box per department (本店営業/本店管理/共通総務)')
    const sales = depRows.find((el) => el.querySelector('.rental-structure-dep-name')?.textContent === '本店営業')
    assert.ok(sales, 'department box for 本店営業')
    const salesContracts = [...sales.querySelectorAll('.rental-structure-dep-contract')].map((el) => el.textContent)
    assert.deepStrictEqual(salesContracts, ['本店レンタル', '本店リース'], 'one contract per line')
    assert.ok(!sales.textContent.includes('本店レンタル・本店リース'), 'no joined ・ line in box')
    assert.ok(!sales.querySelector('.rental-structure-dep-contracts'))
    assert.strictEqual(sales.getAttribute('title'), '本店営業：本店レンタル・本店リース')
    const manage = depRows.find((el) => el.querySelector('.rental-structure-dep-name')?.textContent === '本店管理')
    assert.ok(manage)
    assert.deepStrictEqual(
      [...manage.querySelectorAll('.rental-structure-dep-contract')].map((el) => el.textContent),
      ['管理CL']
    )
    assert.strictEqual(manage.getAttribute('title'), '本店管理：管理CL')
    const common = depRows.find((el) => el.querySelector('.rental-structure-dep-name')?.textContent === '共通総務')
    assert.ok(common)
    assert.deepStrictEqual(
      [...common.querySelectorAll('.rental-structure-dep-contract')].map((el) => el.textContent),
      ['全社リース']
    )
    assert.strictEqual(common.getAttribute('title'), '共通総務：全社リース')
    assert.ok(!ctx.$('#structure-body').querySelector('.rental-structure-dep .kind'))
    assert.ok(!depRows.some((el) => el.textContent.includes('部署')))
    assert.ok(!body().includes('北海道'), 'category mode shows first category only')
    assert.ok(body().includes('顧客共通'), 'common shown in category view')
    assert.strictEqual((body().match(/顧客共通/g) || []).length, 1, 'common heading once')
    assert.ok(ctx.$('#structure-category-btn').textContent.includes('直轄'))

    const beforeOrg = ctx.state.orgCalls.length
    ctx.$('#structure-category-btn').click()
    await settle()
    assert.ok(!ctx.$('#structure-category-pop').hidden)
    ctx.document.querySelector('[data-structure-category="r1"]').click()
    await settle()
    assert.strictEqual(ctx.state.orgCalls.length, beforeOrg, 'category switch does not refetch')
    assert.ok(body().includes('北海道'))
    assert.ok(body().includes('札幌店'))
    assert.ok(body().includes('北海道事務'))
    assert.ok(body().includes('北海道CL'))
    assert.ok(!body().includes('本店レンタル'))
    assert.ok(!body().includes('店舗'), 'site_type 店舗 not shown')
    assert.ok(body().includes('顧客共通'), 'common remains after category change')
    assert.ok(body().includes('全社リース'))
    assert.strictEqual((body().match(/顧客共通/g) || []).length, 1)

    ctx.$('[data-structure-view="all"]').click()
    await settle()
    assert.strictEqual(ctx.state.orgCalls.length, beforeOrg, 'all view does not refetch')
    assert.ok(body().includes('直轄'))
    assert.ok(body().includes('北海道'))
    assert.ok(body().includes('顧客共通'))
    assert.ok(body().includes('全社リース'))
    assert.ok(body().includes('本店レンタル'))
    assert.ok(!body().includes('停止契約'))
    assert.ok(!body().includes('その他'))
    assert.strictEqual((body().match(/顧客共通/g) || []).length, 1)
    const allDeps = [...ctx.$('#structure-body').querySelectorAll('.rental-structure-dep')]
    assert.ok(allDeps.every((el) => el.matches('li.rental-structure-dep')))
    assert.ok(allDeps.every((el) => (el.getAttribute('title') || '').includes('：')))

    const single = await boot('/rental?customer_id=3&tab=home')
    await settle()
    assert.ok(single.$('#structure-view-bar').hidden, 'toggle hidden when <=1 category')
    assert.ok(single.$('#structure-body').textContent.includes('丙本店'))
  }

  // n: /rental/uniforms is the wearer page, keeps the customer, and restores the last one
  {
    const ok = await boot('/rental/uniforms?customer_id=1', { canImport: true })
    await settle()
    assert.strictEqual(ok.window.location.pathname, '/rental/uniforms')
    assert.ok(ok.window.location.search.includes('customer_id=1'))
    assert.ok(!ok.window.location.search.includes('tab='))
    assert.ok(!ok.window.location.search.includes('view=pick'))
    assert.strictEqual(ok.$('#customer-workspace').hidden, false)
    assert.strictEqual(ok.$('#ledger').hidden, false)
    assert.strictEqual(ok.$('#uniforms-panel').hidden, false)
    assert.strictEqual(ok.$('#home').hidden, true)
    assert.strictEqual(ok.$('#legacy-import').hidden, true)
    assert.strictEqual(ok.$('#shared-contracts-open').hidden, true)
    assert.strictEqual(ok.$('#structure-panel').hidden, true)
    assert.ok(ok.$('.rental-menu [data-tab="uniforms"]').classList.contains('active'))
    assert.strictEqual(ok.$('.rental-menu [data-tab="uniforms"]').getAttribute('aria-current'), 'page')
    assert.strictEqual(ok.document.title, 'バーコード発行 | 指示書デスク')
    assert.strictEqual(ok.$('h1').textContent, 'バーコード発行')
    assert.ok(ok.$('.page-title p:not(.eyebrow)').textContent.includes('着用者'))
    assert.ok(ok.state.recordCalls.some((c) => c.entity === 'wearers' && c.customerId === '1'))
    assert.strictEqual(ok.$('.rental-menu [data-tab="home"]').getAttribute('href'), '/rental?customer_id=1&tab=home')
    assert.strictEqual(ok.$('.rental-menu [data-tab="contracts"]'), null)
    assert.strictEqual(ok.$('.rental-menu [data-tab="uniforms"]').getAttribute('href'), '/rental/uniforms?customer_id=1')
    const homeClick = new ok.window.MouseEvent('click', { bubbles: true, cancelable: true, button: 0 })
    ok.$('.rental-menu [data-tab="home"]').dispatchEvent(homeClick)
    await settle()
    assert.strictEqual(homeClick.defaultPrevented, true)
    assert.strictEqual(ok.window.location.pathname, '/rental')
    assert.strictEqual(ok.document.title, 'ユニフォーム管理 | 指示書デスク')
    assert.strictEqual(ok.$('h1').textContent, 'ユニフォーム管理')
    ok.$('.rental-menu [data-tab="uniforms"]').click()
    await settle()
    assert.strictEqual(ok.window.location.pathname, '/rental/uniforms')

    ok.$('#menu-customer-name').click()
    await settle()
    assert.strictEqual(ok.$('#customer-list').open, true)
    assert.strictEqual(ok.window.location.pathname, '/rental/uniforms')
    assert.ok(ok.window.location.search.includes('customer_id=1'))
    assert.ok(!ok.window.location.search.includes('view=pick'))
    assert.ok(!ok.window.location.search.includes('tab='))
    assert.strictEqual(ok.$('#customer-workspace').hidden, false)
    assert.strictEqual(ok.$('#home').hidden, true)
    assert.strictEqual(ok.$('#legacy-import').hidden, true)
    assert.strictEqual(ok.$('#customer-nav').hidden, false)
    assert.deepStrictEqual(activeMenu(ok.document), ['uniforms'])
    ok.document.querySelector('[data-list-customer="3"]').click()
    await settle()
    assert.strictEqual(ok.$('#customer-list').open, false)
    assert.strictEqual(ok.window.location.pathname, '/rental/uniforms')
    assert.ok(ok.window.location.search.includes('customer_id=3'))
    assert.ok(!ok.window.location.search.includes('view=pick'))
    assert.ok(!ok.window.location.search.includes('tab='))
    assert.strictEqual(ok.$('#ledger').hidden, false)
    assert.strictEqual(ok.$('#home').hidden, true)
    assert.strictEqual(ok.$('#uniforms-panel').hidden, false)
    assert.ok(ok.$('#customer-name').textContent.includes('ダミー顧客丙'))
    assert.strictEqual(ok.window.localStorage.getItem('instruction-desk.rental.last-customer-id'), '3')

    const restored = await boot('/rental/uniforms', { lastCustomer: 1 })
    assert.strictEqual(restored.window.location.pathname, '/rental/uniforms')
    assert.ok(restored.window.location.search.includes('customer_id=1'))
    assert.ok(!restored.window.location.search.includes('tab='))
    assert.strictEqual(restored.$('#customer-workspace').hidden, false)
    assert.strictEqual(restored.$('#ledger').hidden, false)
    assert.strictEqual(restored.$('#uniforms-panel').hidden, false)
    assert.strictEqual(restored.$('#home').hidden, true)
    assert.ok(restored.$('#customer-name').textContent.includes('ダミー顧客甲'))
    assert.strictEqual(restored.window.localStorage.getItem('instruction-desk.rental.last-customer-id'), '1')

    const plain = await boot('/rental?customer_id=1&tab=contracts')
    const modified = new plain.window.MouseEvent('click', {
      bubbles: true, cancelable: true, button: 0, ctrlKey: true,
    })
    try {
      plain.$('.rental-menu [data-tab="home"]').dispatchEvent(modified)
    } catch (err) {
      if (!/navigation|Not implemented/i.test(String(err && err.message || err))) throw err
    }
    assert.strictEqual(modified.defaultPrevented, false)
    assert.ok(plain.window.location.search.includes('tab=home'))
    assert.ok(!plain.window.location.search.includes('tab=contracts'))
  }

  // o: 構成図は全体が初期表示。契約名クリックで選択中になり、詳細が開いて見える位置へ動く
  {
    const ctx = await boot('/rental?customer_id=1&tab=home')
    await settle()
    assert.strictEqual(ctx.$('[data-structure-view="all"]').getAttribute('aria-pressed'), 'true')
    assert.ok(ctx.$('#structure-body').textContent.includes('北海道'))
    assert.ok(ctx.$('#structure-body').textContent.includes('直轄'))
    assert.ok(ctx.document.body.textContent.includes('契約名をクリックすると下に詳細が表示されます'))
    const rental = ctx.document.querySelector('[data-structure-ref="1:dep-site:k1"]')
    const common = ctx.document.querySelector('[data-structure-ref="1:dep-common:k3"]')
    assert.strictEqual(rental.textContent, '本店レンタル')
    assert.strictEqual(common.textContent, '全社リース')
    assert.ok(!rental.classList.contains('is-selected'))
    const before = ctx.state.scrolls.length
    rental.click()
    await settle()
    assert.ok(rental.classList.contains('is-selected'))
    assert.ok(!common.classList.contains('is-selected'))
    assert.strictEqual(ctx.$('#structure-contract-detail').hidden, false)
    assert.ok(ctx.$('#structure-contract-detail').textContent.includes('本店レンタル'))
    assert.ok(ctx.state.scrolls.slice(before).some((s) => s.id === 'structure-contract-detail' && s.block === 'nearest'))
    common.click()
    await settle()
    assert.ok(!rental.classList.contains('is-selected'))
    assert.ok(common.classList.contains('is-selected'))
    assert.ok(ctx.$('#structure-contract-detail').textContent.includes('全社リース'))
    common.click()
    await settle()
    assert.strictEqual(ctx.$('#structure-contract-detail').hidden, true)
    assert.ok(!common.classList.contains('is-selected'))
  }

  // p: データ取込は canImport のときだけ出て、顧客を保持したまま取り込み欄を開く
  {
    const denied = await boot('/rental?customer_id=1&tab=home', { canImport: false })
    await settle()
    assert.strictEqual(denied.$('#menu-legacy-import').hidden, true)
    assert.strictEqual(denied.$('#legacy-import').hidden, true)

    const ctx = await boot('/rental?customer_id=1&tab=contracts', { canImport: true })
    await settle()
    assert.ok(ctx.window.location.search.includes('tab=home'))
    assert.ok(!ctx.window.location.search.includes('tab=contracts'))
    assert.strictEqual(ctx.$('.rental-menu [data-tab="contracts"]'), null)
    const menu = ctx.$('#menu-legacy-import')
    assert.strictEqual(menu.hidden, false)
    assert.strictEqual(menu.textContent, 'データ取込')
    assert.strictEqual(menu.previousElementSibling.getAttribute('data-workspace-switch'), '')
    assert.ok(!ctx.$('.rental-side-nav #menu-legacy-import'))
    assert.strictEqual(menu.getAttribute('href'), '#legacy-import')
    assert.strictEqual(ctx.$('#legacy-import').hidden, true)
    assert.strictEqual(ctx.$('#customer-nav').hidden, false)
    const before = ctx.state.scrolls.length
    assert.deepStrictEqual(activeMenu(ctx.document), ['home'])
    menu.click()
    await settle()
    assert.strictEqual(ctx.$('#legacy-import').hidden, false)
    assert.strictEqual(ctx.$('#customer-workspace').hidden, true)
    assert.strictEqual(ctx.$('#customer-nav').hidden, false)
    assert.strictEqual(ctx.$('#menu-customer-value').textContent, 'ダミー顧客甲')
    assert.ok(ctx.window.location.search.includes('customer_id=1'))
    assert.ok(!ctx.window.location.search.includes('view=pick'))
    assert.strictEqual(ctx.window.location.hash, '#legacy-import')
    assert.strictEqual(ctx.$('.rental-menu [data-tab="home"]').getAttribute('href'), '/rental?customer_id=1&tab=home')
    assert.deepStrictEqual(activeMenu(ctx.document), ['menu-legacy-import'])
    assert.ok(ctx.state.scrolls.slice(before).some((s) => s.id === 'legacy-import' && s.block === 'nearest'))
    ctx.$('.rental-menu [data-tab="home"]').click()
    await settle()
    assert.strictEqual(ctx.$('#customer-workspace').hidden, false)
    assert.strictEqual(ctx.$('#legacy-import').hidden, true)
    assert.ok(!ctx.window.location.search.includes('view=pick'))
    assert.ok(ctx.window.location.search.includes('customer_id=1'))
    assert.ok(ctx.window.location.search.includes('tab=home'))
    assert.ok(ctx.$('#customer-name').textContent.includes('ダミー顧客甲'))
    assert.strictEqual(ctx.window.location.hash, '')
    assert.deepStrictEqual(activeMenu(ctx.document), ['home'])

    const pick = await boot('/rental', { canImport: true })
    await settle()
    assert.strictEqual(pick.$('#menu-legacy-import').hidden, false)
    assert.strictEqual(pick.$('#legacy-import').hidden, true)
    assert.strictEqual(pick.$('#customer-list').open, true)
    const pickBefore = pick.state.scrolls.length
    pick.$('#menu-legacy-import').click()
    await settle()
    assert.strictEqual(pick.$('#customer-list').open, false)
    assert.strictEqual(pick.window.location.hash, '#legacy-import')
    assert.strictEqual(pick.$('#legacy-import').hidden, false)
    assert.deepStrictEqual(activeMenu(pick.document), ['menu-legacy-import'])
    assert.ok(pick.state.scrolls.slice(pickBefore).some((s) => s.id === 'legacy-import' && s.block === 'nearest'))

    const landed = await boot('/rental?customer_id=1&view=pick#legacy-import', { canImport: true })
    await settle()
    assert.strictEqual(landed.$('#legacy-import').hidden, false)
    assert.strictEqual(landed.$('#customer-list').open, false)
    assert.strictEqual(landed.$('#customer-nav').hidden, false)
    assert.strictEqual(landed.$('#menu-customer-value').textContent, 'ダミー顧客甲')
    assert.strictEqual(landed.window.location.hash, '#legacy-import')
    assert.ok(landed.window.location.search.includes('customer_id=1'))
    assert.ok(!landed.window.location.search.includes('view=pick'))
    assert.strictEqual(landed.$('.rental-menu [data-tab="home"]').getAttribute('href'), '/rental?customer_id=1&tab=home')
    assert.deepStrictEqual(activeMenu(landed.document), ['menu-legacy-import'])
    assert.ok(landed.state.scrolls.some((s) => s.id === 'legacy-import' && s.block === 'nearest'))

    const uniforms = await boot('/rental/uniforms?customer_id=1', { canImport: true })
    await settle()
    const link = uniforms.$('#menu-legacy-import')
    assert.strictEqual(link.hidden, false)
    assert.strictEqual(link.getAttribute('href'), '#legacy-import')
    assert.strictEqual(uniforms.$('#legacy-import').hidden, true)
    assert.deepStrictEqual(activeMenu(uniforms.document), ['uniforms'])
    const jump = new uniforms.window.MouseEvent('click', { bubbles: true, cancelable: true, button: 0 })
    link.dispatchEvent(jump)
    await settle()
    assert.strictEqual(jump.defaultPrevented, true)
    assert.strictEqual(uniforms.window.location.pathname, '/rental/uniforms')
    assert.strictEqual(uniforms.window.location.hash, '#legacy-import')
    assert.strictEqual(uniforms.$('#legacy-import').hidden, false)
    assert.deepStrictEqual(activeMenu(uniforms.document), ['menu-legacy-import'])
    uniforms.$('.rental-menu [data-tab="uniforms"]').click()
    await settle()
    assert.strictEqual(uniforms.$('#legacy-import').hidden, true)
    assert.strictEqual(uniforms.$('#ledger').hidden, false)
    assert.deepStrictEqual(activeMenu(uniforms.document), ['uniforms'])
    assert.strictEqual(uniforms.window.location.hash, '')

    const uniformsDenied = await boot('/rental/uniforms?customer_id=1', { canImport: false })
    await settle()
    assert.strictEqual(uniformsDenied.$('#menu-legacy-import').hidden, true)

    const uniformsBare = await boot('/rental/uniforms', { canImport: true })
    await settle()
    assert.strictEqual(uniformsBare.$('#menu-legacy-import').getAttribute('href'), '#legacy-import')
    assert.strictEqual(uniformsBare.$('#customer-list').open, true)
    assert.strictEqual(uniformsBare.$('#menu-customer-value').textContent, '未選択')
  }

  // q: 概要とバーコード発行は通常クリックで画面内切替。修飾キーと中クリックはページ遷移のまま
  {
    const ctx = await boot('/rental?customer_id=1&tab=home')
    await settle()
    const overviewTitle = ctx.document.title
    const overviewHeading = ctx.$('h1').textContent
    const overviewLead = ctx.$('.page-title > div > p:not(.eyebrow)').textContent
    assert.strictEqual(overviewTitle, 'ユニフォーム管理 | 指示書デスク')
    assert.strictEqual(overviewHeading, 'ユニフォーム管理')
    assert.ok(ctx.$('#structure-body').textContent.includes('本店'))
    assert.strictEqual(ctx.$('#home').hidden, false)
    assert.strictEqual(ctx.$('#ledger').hidden, true)

    const toUniforms = new ctx.window.MouseEvent('click', { bubbles: true, cancelable: true, button: 0 })
    ctx.$('.rental-menu [data-tab="uniforms"]').dispatchEvent(toUniforms)
    await settle()
    assert.strictEqual(toUniforms.defaultPrevented, true)
    assert.strictEqual(ctx.window.location.pathname, '/rental/uniforms')
    assert.ok(ctx.window.location.search.includes('customer_id=1'))
    assert.ok(!ctx.window.location.search.includes('tab='))
    assert.strictEqual(ctx.$('#ledger').hidden, false)
    assert.strictEqual(ctx.$('#home').hidden, true)
    assert.strictEqual(ctx.document.title, 'バーコード発行 | 指示書デスク')
    assert.strictEqual(ctx.$('h1').textContent, 'バーコード発行')
    assert.ok(ctx.$('.page-title > div > p:not(.eyebrow)').textContent.includes('使っている制服'))
    assert.ok(ctx.$('.rental-menu [data-tab="uniforms"]').classList.contains('active'))

    const backHome = new ctx.window.MouseEvent('click', { bubbles: true, cancelable: true, button: 0 })
    ctx.state.blockOrg = true
    const orgBefore = ctx.state.orgCalls.length
    ctx.$('.rental-menu [data-tab="home"]').dispatchEvent(backHome)
    await settle()
    assert.strictEqual(backHome.defaultPrevented, true)
    assert.strictEqual(ctx.window.location.pathname, '/rental')
    assert.ok(ctx.window.location.search.includes('customer_id=1'))
    assert.ok(ctx.window.location.search.includes('tab=home'))
    assert.strictEqual(ctx.document.title, overviewTitle)
    assert.strictEqual(ctx.$('h1').textContent, overviewHeading)
    assert.strictEqual(ctx.$('.page-title > div > p:not(.eyebrow)').textContent, overviewLead)
    assert.strictEqual(ctx.$('#home').hidden, false)
    assert.strictEqual(ctx.$('#ledger').hidden, true)
    assert.ok(ctx.$('#structure-body').textContent.includes('本店'))
    assert.ok(!/読み込み中/.test(ctx.$('#structure-body').textContent), 'cached structure stays visible')
    assert.ok(ctx.state.orgCalls.length > orgBefore, 'structure refetches behind the cache')
    ctx.state.releaseOrg()
    await settle()
    assert.ok(ctx.$('#structure-body').textContent.includes('本店'))
    assert.ok(!/読み込み中/.test(ctx.$('#structure-body').textContent))

    ctx.window.history.back()
    await settle()
    assert.strictEqual(ctx.window.location.pathname, '/rental/uniforms')
    assert.strictEqual(ctx.$('#ledger').hidden, false)
    assert.strictEqual(ctx.$('#home').hidden, true)
    assert.strictEqual(ctx.document.title, 'バーコード発行 | 指示書デスク')
    assert.strictEqual(ctx.$('h1').textContent, 'バーコード発行')

    ctx.window.history.back()
    await settle()
    assert.strictEqual(ctx.window.location.pathname, '/rental')
    assert.ok(ctx.window.location.search.includes('tab=home'))
    assert.strictEqual(ctx.document.title, overviewTitle)
    assert.strictEqual(ctx.$('h1').textContent, overviewHeading)
    assert.strictEqual(ctx.$('.page-title > div > p:not(.eyebrow)').textContent, overviewLead)
    assert.strictEqual(ctx.$('#home').hidden, false)
    assert.strictEqual(ctx.$('#ledger').hidden, true)

    ctx.window.history.forward()
    await settle()
    assert.strictEqual(ctx.window.location.pathname, '/rental/uniforms')
    assert.strictEqual(ctx.document.title, 'バーコード発行 | 指示書デスク')
    assert.strictEqual(ctx.$('#home').hidden, true)

    const ctrl = new ctx.window.MouseEvent('click', {
      bubbles: true, cancelable: true, button: 0, ctrlKey: true,
    })
    try {
      ctx.$('.rental-menu [data-tab="home"]').dispatchEvent(ctrl)
    } catch (err) {
      if (!/navigation|Not implemented/i.test(String(err && err.message || err))) throw err
    }
    assert.strictEqual(ctrl.defaultPrevented, false)
    assert.strictEqual(ctx.window.location.pathname, '/rental/uniforms')

    const middle = new ctx.window.MouseEvent('click', { bubbles: true, cancelable: true, button: 1 })
    try {
      ctx.$('.rental-menu [data-tab="home"]').dispatchEvent(middle)
    } catch (err) {
      if (!/navigation|Not implemented/i.test(String(err && err.message || err))) throw err
    }
    assert.strictEqual(middle.defaultPrevented, false)
    assert.strictEqual(ctx.window.location.pathname, '/rental/uniforms')

    const meta = new ctx.window.MouseEvent('click', {
      bubbles: true, cancelable: true, button: 0, metaKey: true,
    })
    try {
      ctx.$('.rental-menu [data-tab="uniforms"]').dispatchEvent(meta)
    } catch (err) {
      if (!/navigation|Not implemented/i.test(String(err && err.message || err))) throw err
    }
    assert.strictEqual(meta.defaultPrevented, false)

    ctx.window.history.back()
    await settle()
    assert.strictEqual(ctx.window.location.pathname, '/rental')
    const ctrlUniforms = new ctx.window.MouseEvent('click', {
      bubbles: true, cancelable: true, button: 0, ctrlKey: true,
    })
    try {
      ctx.$('.rental-menu [data-tab="uniforms"]').dispatchEvent(ctrlUniforms)
    } catch (err) {
      if (!/navigation|Not implemented/i.test(String(err && err.message || err))) throw err
    }
    assert.strictEqual(ctrlUniforms.defaultPrevented, false)
    assert.strictEqual(ctx.window.location.pathname, '/rental')
    const middleUniforms = new ctx.window.MouseEvent('click', { bubbles: true, cancelable: true, button: 1 })
    try {
      ctx.$('.rental-menu [data-tab="uniforms"]').dispatchEvent(middleUniforms)
    } catch (err) {
      if (!/navigation|Not implemented/i.test(String(err && err.message || err))) throw err
    }
    assert.strictEqual(middleUniforms.defaultPrevented, false)
    assert.strictEqual(ctx.window.location.pathname, '/rental')
  }

  // r: 顧客を選んでいるときは名前と「変更」、未選択のときは「未選択」と「選択」。押すと顧客一覧が開く
  {
    const none = await boot('/rental')
    none.$('#customer-list-close').click()
    const band = none.$('#menu-customer-name')
    assert.strictEqual(band.tagName, 'BUTTON')
    assert.strictEqual(band.getAttribute('aria-haspopup'), 'dialog')
    assert.strictEqual(band.getAttribute('aria-controls'), 'customer-list')
    assert.strictEqual(band.getAttribute('aria-expanded'), 'false')
    assert.strictEqual(none.$('#menu-customer-value').textContent, '未選択')
    assert.strictEqual(none.$('#menu-customer-hint').textContent, '選択')
    assert.strictEqual(none.$('#menu-customer-hint').hidden, false)
    assert.strictEqual(none.$('#customer-list').open, false)
    band.click()
    assert.strictEqual(none.$('#customer-list').open, true)
    assert.strictEqual(band.getAttribute('aria-expanded'), 'true')

    const picked = await boot('/rental?customer_id=1&tab=home')
    await settle()
    assert.strictEqual(picked.$('#menu-customer-value').textContent, 'ダミー顧客甲')
    assert.strictEqual(picked.$('#menu-customer-hint').textContent, '変更')
    assert.strictEqual(picked.$('#menu-customer-hint').hidden, false)
    assert.strictEqual(picked.$('#customer-list').open, false)
    assert.strictEqual(picked.$('#menu-customer-name').getAttribute('aria-expanded'), 'false')
    assert.ok(picked.$('#menu-customer-name').getAttribute('aria-label').includes('ダミー顧客甲'))
    picked.$('#menu-customer-name').click()
    assert.strictEqual(picked.$('#customer-list').open, true)
    assert.strictEqual(picked.$('#menu-customer-name').getAttribute('aria-expanded'), 'true')
  }

  console.log('ok')
})().catch((e) => {
  console.error(e)
  process.exitCode = 1
})
