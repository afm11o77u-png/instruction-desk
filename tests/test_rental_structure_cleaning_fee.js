'use strict'
/**
 * 構成図の契約詳細で、対象制服カードにクリーニング料金を出す。ダミー顧客だけを使う。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
  .replace(/<script[\s\S]*?<\/script>/g, '')

const customers = [{ id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ' }]

const products = [
  { id: 1, code: 'A01', name: '白衣', color: '白' },
  { id: 2, code: 'B02', name: '帽子', color: '青' },
]
const handles = [
  { id: 10, customer_id: 1, product_id: 1, embroidery: '社名' },
  { id: 11, customer_id: 1, product_id: 2, embroidery: '' },
]

function contract(id, name, serviceType, uniforms) {
  return {
    id,
    name,
    service_type: serviceType,
    kind: serviceType,
    start_date: '2026-04-01',
    end_date: '',
    active: true,
    uniforms,
  }
}

function entry(key, contractRow) {
  return {
    ref: 'scope:s1:1:dep1:' + key,
    customer_id: 1,
    node_id: 's1',
    department_id: 'dep1',
    department: '本店営業',
    contract_key: key,
    contract: contractRow,
  }
}

const lease = contract('k-lease', 'リース契約', 'リース', [
  { id: 'u-fee', customer_product_id: 10, display_name: '作業白衣', default_qty: 2, active: true, cleaning_fee: 1200 },
  { id: 'u-zero', customer_product_id: 11, display_name: '帽子ゼロ', default_qty: 1, active: true, cleaning_fee: 0 },
  { id: 'u-none', customer_product_id: null, display_name: '料金なし', default_qty: 1, active: true },
  { id: 'u-null', customer_product_id: null, display_name: '料金null', default_qty: 1, active: true, cleaning_fee: null },
])

const rental = contract('k-rental', 'レンタル契約', 'レンタル', [
  { id: 'u-rent', customer_product_id: 10, display_name: '作業白衣', default_qty: 1, active: true, cleaning_fee: 1200 },
])

const clOnly = contract('k-cl', 'CL契約', 'CL', [
  { id: 'u-cl', customer_product_id: null, display_name: 'タオル', default_qty: null, active: true, cleaning_fee: 800 },
])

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
    state.calls.push(u)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers,
          products,
          handles,
          productDisplay: {},
          sites: [],
          presets: [],
          common_contracts: state.commonContracts,
          contract_masters: [],
          sharedContracts: true,
          canWrite: false,
          cleaningFeeServiceTypes: state.feeTypes,
          user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/organization?')) {
      return {
        ok: true,
        json: async () => ({
          customer_id: 1,
          nodes: [
            { id: 'c1', parent_id: null, kind: 'company', name: 'ダミー顧客甲' },
            { id: 'cat', parent_id: 'c1', kind: 'region', name: '営業' },
            { id: 's1', parent_id: 'cat', kind: 'site', name: '本店' },
          ],
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      return {
        ok: true,
        json: async () => ({ sites: 1, active_wearers: 0, units: 0, in_use: 0, in_use_by_service: [], return_pending: 0, off_master_size: 0, rows: [], total: 0, page: 1 }),
      }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(feeTypes, commonContracts) {
  const state = { calls: [], feeTypes, commonContracts }
  const dom = new JSDOM(HTML, { url: 'http://local/rental?customer_id=1&tab=home', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() { this.open = false }
  window.fetch = makeFetch(state)
  window.HTMLElement.prototype.scrollIntoView = function scrollIntoView() {}
  const applyUrl = (url) => { dom.reconfigure({ url: new URL(url, 'http://local').href }) }
  window.history.replaceState = (_a, _b, url) => { if (url) applyUrl(url) }
  window.history.pushState = (_a, _b, url) => { if (url) applyUrl(url) }
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

function fact(card, label) {
  const row = [...card.querySelectorAll('dl > div')].find((el) => el.querySelector('dt')?.textContent === label)
  if (!row) return null
  return row.querySelector('dd')?.textContent ?? ''
}

function cardByName(detail, name) {
  const card = [...detail.querySelectorAll('.uniform-card')].find((el) => fact(el, '商品名') === name)
  assert.ok(card, name)
  return card
}

async function openContract(ctx, ref) {
  const el = ctx.document.querySelector('[data-structure-ref="' + ref + '"]')
  assert.ok(el, ref)
  el.click()
  await settle()
  const detail = ctx.$('#structure-contract-detail')
  assert.strictEqual(detail.hidden, false)
  return detail
}

;(async () => {
  {
    const ctx = await boot(['リース', 'CL', 'クリーニングのみ'], [
      entry('k-lease', lease),
      entry('k-rental', rental),
    ])
    const detail = await openContract(ctx, 'scope:s1:1:dep1:k-lease')
    assert.strictEqual(detail.querySelector('a'), null)
    const priced = cardByName(detail, '作業白衣')
    const labels = [...priced.querySelectorAll('dl > div dt')].map((el) => el.textContent)
    assert.strictEqual(labels.at(-2), '標準枚数')
    assert.strictEqual(labels.at(-1), 'クリーニング料金')
    assert.strictEqual(fact(priced, 'クリーニング料金'), '1,200円')
    assert.strictEqual(priced.querySelector('input, textarea, select'), null)
    assert.strictEqual(fact(cardByName(detail, '帽子ゼロ'), 'クリーニング料金'), '0円')
    assert.strictEqual(fact(cardByName(detail, '料金なし'), 'クリーニング料金'), '未設定')
    assert.strictEqual(fact(cardByName(detail, '料金null'), 'クリーニング料金'), '未設定')

    const rentalDetail = await openContract(ctx, 'scope:s1:1:dep1:k-rental')
    const rentalCard = cardByName(rentalDetail, '作業白衣')
    assert.strictEqual(fact(rentalCard, 'クリーニング料金'), null)
    assert.ok(!rentalDetail.textContent.includes('クリーニング料金'))
    assert.ok(!rentalDetail.textContent.includes('1,200円'))
  }

  {
    const ctx = await boot(['CL'], [
      entry('k-lease', lease),
      entry('k-cl', clOnly),
    ])
    const leaseDetail = await openContract(ctx, 'scope:s1:1:dep1:k-lease')
    assert.strictEqual(fact(cardByName(leaseDetail, '作業白衣'), 'クリーニング料金'), null)
    assert.ok(!leaseDetail.textContent.includes('クリーニング料金'))
    const clDetail = await openContract(ctx, 'scope:s1:1:dep1:k-cl')
    assert.strictEqual(fact(cardByName(clDetail, 'タオル'), 'クリーニング料金'), '800円')
  }

  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
