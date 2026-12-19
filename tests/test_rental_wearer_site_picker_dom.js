'use strict'
/**
 * 着用者一覧の拠点ポップアップ（jsdom・ダミー応答のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
  .replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [
  { id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' },
  { id: 2, name: 'ダミー顧客乙', kana: 'ダミーオツ' },
  { id: 3, name: 'ダミー顧客丙', kana: 'ダミーヘイ' },
]
const sites = [
  { id: 'site-a', customer_id: 1, name: '本店' },
  { id: 'site-b', customer_id: 1, name: '札幌店' },
  { id: 'site-c', customer_id: 1, name: '旭川店' },
  { id: 'site-d', customer_id: 2, name: '函館店' },
]
const wearer = {
  id: 7,
  customer_id: 1,
  name: 'ダミー着用者',
  employee_code: 'E1',
  staff_code: '',
  kana: '',
  department: '',
  status: '在籍',
  site_id: 'site-a',
  notes: '',
  contracts: [],
  contract_ids: [],
  loan_count: 0,
  version: 1,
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

function listCalls(state) {
  return state.recordCalls.filter((c) => c.entity === 'wearers' && !c.id)
}

function optionNames(document) {
  return [...document.querySelectorAll('#wearer-site-options [data-wearer-site]')].map((el) => ({
    id: el.getAttribute('data-wearer-site'),
    name: el.textContent,
  }))
}

function makeFetch(state) {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push(u)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers,
          products: [],
          handles: [],
          sites,
          presets: [],
          common_contracts: [],
          sharedContracts: true,
          canWrite: true,
          canImport: false,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const call = {
        entity,
        customerId: q.get('customer_id'),
        status: q.get('status'),
        q: q.get('q'),
        siteId: q.get('site_id'),
        page: q.get('page'),
        id: q.get('id'),
      }
      state.recordCalls.push(call)
      if (entity === 'wearers' && call.id) {
        return { ok: true, json: async () => ({ rows: [wearer], total: 1, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        const counts = (state.counts && state.counts[call.customerId]) || { sites: [], unassigned: 0 }
        return {
          ok: true,
          json: async () => ({
            rows: call.customerId === '1' ? [wearer] : [],
            total: call.customerId === '1' ? 60 : 0,
            page: Number(call.page || 1),
            pageSize: 50,
            site_counts: counts,
          }),
        }
      }
      if (entity === 'contracts' || entity === 'units' || entity === 'loans') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search, { counts } = {}) {
  const state = { calls: [], recordCalls: [], counts: counts || {} }
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch(state)
  const applyUrl = (url) => {
    dom.reconfigure({ url: new URL(url, 'http://local').href })
  }
  window.history.replaceState = (_a, _b, url) => applyUrl(url)
  window.history.pushState = (_a, _b, url) => applyUrl(url)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

const countsNone = {
  1: { sites: [{ site_id: 'site-a', active: 2 }, { site_id: 'site-b', active: 1 }], unassigned: 0 },
  2: { sites: [{ site_id: 'site-d', active: 1 }], unassigned: 0 },
  3: { sites: [], unassigned: 0 },
}
const countsSome = {
  1: { sites: [{ site_id: 'site-a', active: 2 }], unassigned: 2 },
  3: { sites: [], unassigned: 1 },
}

;(async () => {
  const ctx = await boot('/rental/uniforms?customer_id=1', { counts: countsNone })
  const { $, document, state, window } = ctx
  assert.strictEqual($('#ledger').hidden, false)
  assert.strictEqual($('#wearer-site-wrap').hidden, false)
  assert.strictEqual($('#status').value, '在籍')
  assert.strictEqual($('#wearer-site-btn').textContent, '拠点：本店 ▾')
  const first = listCalls(state).at(-1)
  assert.strictEqual(first.siteId, 'site-a')
  assert.strictEqual(first.status, '在籍')
  assert.strictEqual(first.page, '1')
  assert.strictEqual(first.customerId, '1')

  $('#next').click()
  await settle()
  assert.strictEqual(listCalls(state).at(-1).page, '2')
  assert.strictEqual(listCalls(state).at(-1).siteId, 'site-a')

  $('#status').value = '休止'
  $('#status').dispatchEvent(new window.Event('change', { bubbles: true }))
  await settle()
  assert.strictEqual(listCalls(state).at(-1).status, '休止')
  assert.strictEqual(listCalls(state).at(-1).siteId, 'site-a')
  assert.strictEqual(listCalls(state).at(-1).page, '1')

  $('#search').value = '山田'
  $('#search').dispatchEvent(new window.Event('input', { bubbles: true }))
  await sleep(400)
  await settle()
  assert.strictEqual(listCalls(state).at(-1).q, '山田')
  assert.strictEqual(listCalls(state).at(-1).siteId, 'site-a')

  document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  assert.ok($('#uniforms-wearer-title').textContent.includes('ダミー着用者'))

  $('#wearer-site-btn').click()
  assert.strictEqual($('#wearer-site-pop').hidden, false)
  assert.deepStrictEqual(optionNames(document), [
    { id: 'site-a', name: '本店' },
    { id: 'site-b', name: '札幌店' },
    { id: 'site-c', name: '旭川店' },
  ])
  $('#wearer-site-search').value = '札'
  $('#wearer-site-search').dispatchEvent(new window.Event('input', { bubbles: true }))
  assert.deepStrictEqual(optionNames(document), [{ id: 'site-b', name: '札幌店' }])
  document.querySelector('#wearer-site-options [data-wearer-site="site-b"]').click()
  await settle()
  const switched = listCalls(state).at(-1)
  assert.strictEqual(switched.siteId, 'site-b')
  assert.strictEqual(switched.page, '1')
  assert.strictEqual(switched.status, '休止')
  assert.strictEqual(switched.q, '山田')
  assert.strictEqual($('#wearer-site-pop').hidden, true)
  assert.strictEqual($('#wearer-site-btn').textContent, '拠点：札幌店 ▾')
  assert.strictEqual($('#uniforms-wearer-title').textContent, '着用者を選ぶと、使っている制服が表示されます')

  document.body.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
  $('#wearer-site-btn').click()
  assert.strictEqual($('#wearer-site-pop').hidden, false)
  document.body.dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
  assert.strictEqual($('#wearer-site-pop').hidden, true)
  $('#wearer-site-btn').click()
  document.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }))
  assert.strictEqual($('#wearer-site-pop').hidden, true)

  $('#create').click()
  await settle()
  assert.strictEqual($('[name=site_id]').value, 'site-b')
  $('#editor-close').click()

  document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  document.querySelector('#uniforms-wearer-actions [data-edit-wearer="7"]').click()
  await settle()
  assert.strictEqual($('[name=site_id]').value, 'site-a')
  $('#editor-close').click()

  $('#menu-customer-name').click()
  document.querySelector('[data-list-customer="2"]').click()
  await settle()
  assert.strictEqual($('#status').value, '在籍')
  assert.strictEqual($('#wearer-site-btn').textContent, '拠点：函館店 ▾')
  assert.strictEqual(listCalls(state).at(-1).customerId, '2')
  assert.strictEqual(listCalls(state).at(-1).siteId, 'site-d')
  assert.strictEqual(listCalls(state).at(-1).status, '在籍')
  $('#wearer-site-btn').click()
  assert.deepStrictEqual(optionNames(document), [{ id: 'site-d', name: '函館店' }])

  const home = await boot('/rental?customer_id=1', { counts: countsNone })
  assert.strictEqual(home.$('#wearer-site-wrap').hidden, true)
  assert.ok(!listCalls(home.state).length)

  const withMissing = await boot('/rental/uniforms?customer_id=1', { counts: countsSome })
  withMissing.$('#wearer-site-btn').click()
  assert.deepStrictEqual(optionNames(withMissing.document).map((x) => x.name), ['本店', '札幌店', '旭川店', '拠点未設定'])
  assert.strictEqual(optionNames(withMissing.document).at(-1).id, '__unassigned__')
  withMissing.document.querySelector('#wearer-site-options [data-wearer-site="__unassigned__"]').click()
  await settle()
  assert.strictEqual(listCalls(withMissing.state).at(-1).siteId, '__unassigned__')
  assert.strictEqual(listCalls(withMissing.state).at(-1).page, '1')
  assert.strictEqual(withMissing.$('#wearer-site-btn').textContent, '拠点：拠点未設定 ▾')
  withMissing.$('#create').click()
  await settle()
  assert.strictEqual(withMissing.$('[name=site_id]').value, '')

  const noSites = await boot('/rental/uniforms?customer_id=3', { counts: countsSome })
  assert.strictEqual(listCalls(noSites.state).at(-1).siteId, '__unassigned__')
  assert.strictEqual(listCalls(noSites.state).at(-1).status, '在籍')
  assert.strictEqual(noSites.$('#wearer-site-btn').textContent, '拠点：拠点未設定 ▾')
  noSites.$('#wearer-site-btn').click()
  assert.deepStrictEqual(optionNames(noSites.document), [{ id: '__unassigned__', name: '拠点未設定' }])

  const none = await boot('/rental/uniforms?customer_id=3', { counts: countsNone })
  assert.strictEqual(listCalls(none.state).at(-1).siteId, '__unassigned__')
  none.$('#wearer-site-btn').click()
  assert.deepStrictEqual(optionNames(none.document), [])
  assert.strictEqual(none.$('#wearer-site-btn').textContent, '拠点：— ▾')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
