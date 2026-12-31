'use strict'
/**
 * 着用者編集の初期表示と、値を変えずに保存したときの保持（jsdom・ダミー応答のみ）。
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
  {
    id: 1,
    customer_id: 1,
    name: '夏契約',
    service_type: 'レンタル',
    barcode_color: '契約青',
    name_color: '契約黒',
    active: 1,
  },
]

function fullWearer(overrides = {}) {
  return {
    id: 7,
    customer_id: 1,
    employee_code: 'E1',
    staff_code: 'S001',
    name: 'ダミー太郎',
    kana: 'ダミータロウ',
    site_id: 'site-a',
    department: '営業部',
    status: '在籍',
    joined_date: '2024-04-01',
    service_start_date: '2024-04-15',
    left_date: '2026-03-31',
    size_notes: '白衣M',
    notes: '特記メモ',
    name_label: 'ダミー太郎ラベル',
    barcode_color: '青',
    name_color: '黒',
    effective_barcode_color: '青',
    effective_barcode_color_source: '個人',
    effective_name_color: '黒',
    effective_name_color_source: '個人',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 0,
    version: 3,
    ...overrides,
  }
}

function incompleteListWearer() {
  return {
    id: 7,
    customer_id: 1,
    name: 'ダミー太郎',
    employee_code: 'E1',
    staff_code: 'S001',
    kana: 'ダミータロウ',
    department: '営業部',
    status: '在籍',
    site_id: 'site-a',
    notes: '',
    size_notes: '',
    effective_barcode_color: '契約青',
    effective_barcode_color_source: '契約初期値',
    effective_name_color: '契約黒',
    effective_name_color_source: '契約初期値',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    contract_ids: [1],
    loan_count: 0,
    version: 3,
  }
}

function incompleteRosterRow() {
  return {
    id: 7,
    customer_id: 1,
    staff_code: 'S001',
    employee_code: 'E1',
    name: 'ダミー太郎',
    kana: 'ダミータロウ',
    status: '在籍',
    site_id: 'site-a',
    department: '営業部',
    notes: '特記メモ',
    contracts: [{ id: 1, name: '夏契約', service_type: 'レンタル' }],
    unreturned_count: 0,
    items: [],
    version: 3,
  }
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 24; i++) {
    await sleep(10)
    await new Promise((r) => setImmediate(r))
  }
}

function makeFetch(state) {
  return async (url, init) => {
    const u = typeof url === 'string' ? url : String(url)
    state.calls.push({ url: u, init: init || null })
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
    if (u.startsWith('/api/rental/wearer_roster')) {
      return {
        ok: true,
        json: async () => ({
          rows: [incompleteRosterRow()],
          total: 1,
          products: [],
          departments: ['営業部'],
          department_unassigned_count: 0,
          site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
        }),
      }
    }
    if (u.includes('/api/rental/records?')) {
      const q = new URL(u, 'http://local').searchParams
      const entity = q.get('entity')
      const id = q.get('id')
      if (entity === 'wearers' && id) {
        state.detailIds.push(id)
        const row = state.details[id] || state.details[String(id)]
        return { ok: true, json: async () => ({ rows: row ? [row] : [], total: row ? 1 : 0, page: 1, pageSize: 50 }) }
      }
      if (entity === 'wearers') {
        return {
          ok: true,
          json: async () => ({
            rows: [state.listWearer],
            total: 1,
            page: 1,
            pageSize: 50,
            site_counts: { sites: [{ site_id: 'site-a', active: 1 }], unassigned: 0 },
          }),
        }
      }
      if (entity === 'contracts') {
        return { ok: true, json: async () => ({ rows: contracts, total: contracts.length, page: 1, pageSize: 50 }) }
      }
      if (entity === 'loans' || entity === 'units') {
        return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    if (u === '/api/rental/save') {
      const body = JSON.parse(init.body)
      state.saves.push(body)
      return { ok: true, json: async () => ({ ok: true, id: body.id }) }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(url, options = {}) {
  const state = {
    calls: [],
    saves: [],
    detailIds: [],
    listWearer: options.listWearer || incompleteListWearer(),
    details: options.details || { 7: fullWearer() },
  }
  const dom = new JSDOM(HTML, { url: 'http://local' + url, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.alert = () => {}
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

function fieldValues($) {
  return {
    employee_code: $('[name=employee_code]').value,
    staff_code: $('[name=staff_code]').value,
    name: $('[name=name]').value,
    kana: $('[name=kana]').value,
    site_id: $('[name=site_id]').value,
    department: $('[name=department]').value,
    status: $('[name=status]').value,
    service_start_date: $('[name=service_start_date]').value,
    left_date: $('[name=left_date]').value,
    size_notes: $('[name=size_notes]').value,
    barcode_color: $('[name=barcode_color]').value,
    name_color: $('[name=name_color]').value,
    name_label: $('[name=name_label]').value,
    notes: $('[name=notes]').value,
    contract_ids: [...($('[name=employee_code]').ownerDocument.querySelectorAll('#wearer-contracts input[name=contract_ids]:checked'))].map((el) => el.value),
  }
}

function documentCheckedContracts($) {
  return $('[name=employee_code]').ownerDocument.querySelectorAll('#wearer-contracts input[name=contract_ids]:checked')
}

function assertRegisteredForm($, expectedStart) {
  const values = fieldValues($)
  assert.strictEqual(values.employee_code, 'E1')
  assert.strictEqual(values.staff_code, 'S001')
  assert.strictEqual(values.name, 'ダミー太郎')
  assert.strictEqual(values.kana, 'ダミータロウ')
  assert.strictEqual(values.site_id, 'site-a')
  assert.strictEqual(values.department, '営業部')
  assert.strictEqual(values.status, '在籍')
  assert.strictEqual(values.service_start_date, expectedStart)
  assert.strictEqual(values.left_date, '2026-03-31')
  assert.strictEqual(values.size_notes, '白衣M')
  assert.strictEqual(values.barcode_color, '青')
  assert.strictEqual(values.name_color, '黒')
  assert.strictEqual(values.name_label, 'ダミー太郎ラベル')
  assert.strictEqual(values.notes, '特記メモ')
  assert.ok($('#editor').textContent.includes('変更は異動から'))
  assert.ok(!$('[name=site_id]') || $('[name=site_id]').type === 'hidden')
  assert.ok(!$('[name=department]') || $('[name=department]').type === 'hidden')
  assert.ok(!$('#wearer-contract-btn'))
  assert.ok($('#editor').textContent.includes('夏契約'))
}

;(async () => {
  assert.ok(HTML_RAW.includes('/rental/app.js?v=20261231_import_contract_changes'))
  assert.ok(HTML_RAW.includes('/rental/style.css?v=20261231_import_contract_changes'))

  const uniforms = await boot('/rental/uniforms?customer_id=1')
  uniforms.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  uniforms.document.querySelector('#uniforms-wearer-actions [data-edit-wearer="7"]').click()
  await settle()
  assert.strictEqual(uniforms.$('#editor').open, true)
  assert.strictEqual(uniforms.$('#editor-title').textContent, '着用者を編集')
  assert.ok(uniforms.state.detailIds.includes('7'), uniforms.state.detailIds.join(','))
  assertRegisteredForm(uniforms.$, '2024-04-15')

  uniforms.$('#edit-form').dispatchEvent(new uniforms.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(uniforms.state.saves.length, 1)
  const saved = uniforms.state.saves[0]
  assert.strictEqual(saved.entity, 'wearer')
  assert.strictEqual(saved.id, 7)
  assert.strictEqual(saved.employee_code, 'E1')
  assert.strictEqual(saved.staff_code, 'S001')
  assert.strictEqual(saved.name, 'ダミー太郎')
  assert.strictEqual(saved.kana, 'ダミータロウ')
  assert.strictEqual(saved.site_id, 'site-a')
  assert.strictEqual(saved.department, '営業部')
  assert.strictEqual(saved.status, '在籍')
  assert.strictEqual(saved.service_start_date, '2024-04-15')
  assert.strictEqual(saved.left_date, '2026-03-31')
  assert.strictEqual(saved.size_notes, '白衣M')
  assert.strictEqual(saved.barcode_color, '青')
  assert.strictEqual(saved.name_color, '黒')
  assert.strictEqual(saved.name_label, 'ダミー太郎ラベル')
  assert.strictEqual(saved.notes, '特記メモ')
  assert.deepStrictEqual(saved.contract_ids, [1])

  const slash = await boot('/rental/uniforms?customer_id=1', {
    details: { 7: fullWearer({ service_start_date: '2024/04/15', left_date: '2026/03/31' }) },
  })
  slash.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  slash.document.querySelector('#uniforms-wearer-actions [data-edit-wearer="7"]').click()
  await settle()
  assert.strictEqual(slash.$('[name=service_start_date]').value, '2024-04-15')
  assert.strictEqual(slash.$('[name=left_date]').value, '2026-03-31')

  const timed = await boot('/rental/uniforms?customer_id=1', {
    details: { 7: fullWearer({ service_start_date: '2024-04-15T09:30:00', left_date: '2026-03-31 18:00:00' }) },
  })
  timed.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  timed.document.querySelector('#uniforms-wearer-actions [data-edit-wearer="7"]').click()
  await settle()
  assert.strictEqual(timed.$('[name=service_start_date]').value, '2024-04-15')
  assert.strictEqual(timed.$('[name=left_date]').value, '2026-03-31')

  const joinedFallback = await boot('/rental/uniforms?customer_id=1', {
    details: { 7: fullWearer({ service_start_date: '', joined_date: '2024/04/01', left_date: '' }) },
  })
  joinedFallback.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  joinedFallback.document.querySelector('#uniforms-wearer-actions [data-edit-wearer="7"]').click()
  await settle()
  assert.strictEqual(joinedFallback.$('[name=service_start_date]').value, '2024-04-01')
  assert.strictEqual(joinedFallback.$('[name=left_date]').value, '')

  const emptyDates = await boot('/rental/uniforms?customer_id=1', {
    details: { 7: fullWearer({ service_start_date: '', joined_date: '', left_date: '' }) },
  })
  emptyDates.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  emptyDates.document.querySelector('#uniforms-wearer-actions [data-edit-wearer="7"]').click()
  await settle()
  assert.strictEqual(emptyDates.$('[name=service_start_date]').value, '')
  assert.strictEqual(emptyDates.$('[name=left_date]').value, '')

  const personalEmpty = await boot('/rental/uniforms?customer_id=1', {
    details: {
      7: fullWearer({
        barcode_color: '',
        name_color: '',
        effective_barcode_color: '契約青',
        effective_barcode_color_source: '契約初期値',
        effective_name_color: '契約黒',
        effective_name_color_source: '契約初期値',
      }),
    },
  })
  personalEmpty.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  personalEmpty.document.querySelector('#uniforms-wearer-actions [data-edit-wearer="7"]').click()
  await settle()
  assert.strictEqual(personalEmpty.$('[name=barcode_color]').value, '')
  assert.strictEqual(personalEmpty.$('[name=name_color]').value, '')

  const roster = await boot('/rental/wearers?customer_id=1')
  roster.document.querySelector('[data-roster-ops="7"]').click()
  await settle()
  roster.document.querySelector('#roster-ops-menu [data-edit-wearer="7"]').click()
  await settle()
  assert.strictEqual(roster.$('#editor').open, true)
  assert.ok(roster.state.detailIds.includes('7'), roster.state.detailIds.join(','))
  assertRegisteredForm(roster.$, '2024-04-15')

  const cleared = await boot('/rental/uniforms?customer_id=1')
  cleared.document.querySelector('[data-select-wearer="7"]').click()
  await settle()
  cleared.document.querySelector('#uniforms-wearer-actions [data-edit-wearer="7"]').click()
  await settle()
  cleared.$('[name=size_notes]').value = ''
  cleared.$('[name=notes]').value = ''
  cleared.$('#edit-form').dispatchEvent(new cleared.window.Event('submit', { bubbles: true, cancelable: true }))
  await settle()
  assert.strictEqual(cleared.state.saves.length, 1)
  assert.strictEqual(cleared.state.saves[0].size_notes, '')
  assert.strictEqual(cleared.state.saves[0].notes, '')
  assert.strictEqual(cleared.state.saves[0].service_start_date, '2024-04-15')
  assert.strictEqual(cleared.state.saves[0].name, 'ダミー太郎')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
