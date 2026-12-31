'use strict'
/**
 * 着用者編集の契約選択肢の開閉（jsdom・ダミー応答のみ）。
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
const sites = [{ id: 'site-a', customer_id: 1, name: '本店' }]
const contracts = [
  { id: 11, customer_id: 1, name: '営業レンタル', service_type: 'レンタル', source_ref: '1:company:k-sales', active: 1 },
  { id: 12, customer_id: 1, name: '総務レンタル', service_type: 'レンタル', source_ref: '1:company:k-office', active: 1 },
]
const wearers = [
  {
    id: 8, customer_id: 1, name: 'ダミー次郎', employee_code: 'E2', staff_code: '', kana: '',
    department: '', status: '在籍', site_id: 'site-a', notes: '',
    contracts: [{ id: 12, name: '総務レンタル', service_type: 'レンタル' }],
    contract_ids: [12], version: 1,
  },
]
const libraries = [{
  customer_id: 1,
  draft: {
    company_contracts: [
      { id: 'k-sales', name: '営業レンタル' },
      { id: 'k-office', name: '総務レンタル' },
    ],
    departments: [
      { id: 'dep-sales', name: '営業部', contract_ids: ['k-sales'], contracts: [] },
      { id: 'dep-office', name: '総務部', contract_ids: ['k-office'], contracts: [] },
    ],
  },
}]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 20; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function makeFetch() {
  return async (url) => {
    const u = typeof url === 'string' ? url : String(url)
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers, products: [], handles: [], sites, presets: [],
          common_contracts: contracts.map((k) => ({
            ref: k.source_ref, customer_id: 1, contract_key: k.source_ref.split(':').slice(2).join(':'),
            contract: { id: k.source_ref, name: k.name, active: true },
          })),
          departmentLibraries: libraries,
          sharedContracts: true, canWrite: true, canImport: false, user: { name: 'テスト' },
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const id = q.get('id')
      if (entity === 'wearers' && id) {
        const row = wearers.find((w) => String(w.id) === String(id))
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        return {
          ok: true,
          json: async () => ({
            rows: wearers, total: wearers.length, page: 1, pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 2 }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'contracts') {
        const rows = id ? contracts.filter((k) => String(k.id) === String(id)) : contracts
        return { ok: true, json: async () => ({ rows, total: rows.length, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans' || entity === 'units') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot() {
  const dom = new JSDOM(HTML, { url: 'http://local/rental/uniforms?customer_id=1', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch()
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

function selectedIds(document) {
  return [...document.querySelectorAll('#wearer-contracts input[name=contract_ids]:checked')].map((el) => el.value).sort()
}

function click(el) {
  el.dispatchEvent(new el.ownerDocument.defaultView.MouseEvent('click', { bubbles: true }))
}

;(async () => {
  const ctx = await boot()
  const { $, document, window } = ctx

  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261231_import_contract_changes'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261231_import_contract_changes'))

  $('#create').click()
  await settle()
  $('#wearer-contract-btn').click()
  await settle()
  const officeFirst = document.querySelector('#wearer-contract-options input[name=contract_ids][value="12"]')
  assert.ok(officeFirst, '総務レンタルのチェックがある')
  officeFirst.click()
  await settle()

  assert.ok($('#wearer-contract-btn'), '契約選択ボタンがある')
  assert.strictEqual($('#wearer-contract-pop').hidden, true)
  $('#wearer-contract-btn').click()
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, false, '契約ボタンで選択肢が開く')
  assert.strictEqual($('#wearer-contract-btn').getAttribute('aria-expanded'), 'true')

  $('#wearer-contract-btn').click()
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, true, '同じボタンでもう一度閉じる')

  $('#wearer-contract-btn').click()
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, false)
  $('[name=name]').dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, true, '編集画面の他の項目クリックで閉じる')

  $('#wearer-contract-btn').click()
  await settle()
  $('[name=department]').dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, true, '部署欄クリックで閉じる')

  $('#wearer-contract-btn').click()
  await settle()
  $('#fields').dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, true, '編集画面の余白クリックで閉じる')

  $('#wearer-contract-btn').click()
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, false)
  const sales = document.querySelector('#wearer-contract-options input[name=contract_ids][value="11"]')
  assert.ok(sales, '営業レンタルのチェックがある')
  sales.click()
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, true, '契約をクリックすると閉じる')
  assert.ok($('#wearer-contract-selected').textContent.includes('営業レンタル'), $('#wearer-contract-selected').textContent)
  assert.ok($('#wearer-contract-selected').textContent.includes('総務レンタル'), $('#wearer-contract-selected').textContent)
  assert.deepStrictEqual(selectedIds(document), ['11', '12'])

  $('#wearer-contract-btn').click()
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, false)
  assert.deepStrictEqual(selectedIds(document), ['11', '12'], '閉じたあとも選択が残る')
  const office = document.querySelector('#wearer-contract-options input[name=contract_ids][value="12"]')
  assert.ok(office && office.checked, '総務レンタルが選択されたまま')
  office.click()
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, true, 'チェックを外しても閉じる')
  assert.ok($('#wearer-contract-selected').textContent.includes('営業レンタル'), $('#wearer-contract-selected').textContent)
  assert.ok(!$('#wearer-contract-selected').textContent.includes('総務レンタル'), $('#wearer-contract-selected').textContent)
  assert.deepStrictEqual(selectedIds(document), ['11'])

  $('#wearer-contract-btn').click()
  await settle()
  const salesLabel = [...document.querySelectorAll('#wearer-contract-options .contract-check')]
    .find((el) => el.textContent.includes('営業レンタル'))
  assert.ok(salesLabel, '営業レンタルの行がある')
  click(salesLabel)
  await settle()
  if (!$('#wearer-contract-pop').hidden) {
    const salesBox = document.querySelector('#wearer-contract-options input[name=contract_ids][value="11"]')
    assert.ok(salesBox, '営業レンタルのチェックがある')
    salesBox.click()
    await settle()
  }
  assert.strictEqual($('#wearer-contract-pop').hidden, true, '契約行クリックでも閉じる')
  assert.deepStrictEqual(selectedIds(document), [], '外した選択が残る')
  assert.strictEqual($('#wearer-contract-selected').textContent, '未選択')

  $('#wearer-contract-btn').click()
  await settle()
  $('#wearer-contract-search').dispatchEvent(new window.MouseEvent('click', { bubbles: true }))
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, false, '検索欄クリックでは閉じない')

  const search = $('#wearer-contract-search')
  search.value = '営業'
  search.dispatchEvent(new window.Event('input', { bubbles: true }))
  await settle()
  assert.strictEqual($('#wearer-contract-pop').hidden, false, '検索入力では閉じない')
  assert.ok($('#wearer-contract-search'), '検索後も検索欄がある')
  assert.strictEqual($('#wearer-contract-search').value, '営業')
  const filtered = [...document.querySelectorAll('#wearer-contract-options .contract-check')].map((el) => el.textContent.trim())
  assert.ok(filtered.some((name) => name.includes('営業レンタル')), filtered.join(','))
  assert.ok(!filtered.some((name) => name.includes('総務レンタル')), filtered.join(','))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
