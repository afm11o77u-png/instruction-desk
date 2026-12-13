'use strict'
/**
 * 着用者・バーコード・貸与の全消去ボタン。確認欄が「全消去」のときだけ実行できる。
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

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

async function settle() {
  for (let i = 0; i < 20; i++) {
    await sleep(10)
    await new Promise((resolve) => setImmediate(resolve))
  }
}

function makeFetch(state) {
  return async (url, opts = {}) => {
    const target = typeof url === 'string' ? url : String(url)
    if (target.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers: [{ id: 1, name: 'ダミー顧客', kana: 'ダミー', tradeTypes: ['レンタル'] }],
          products: [],
          handles: [],
          sites: [],
          presets: [],
          common_contracts: [],
          sharedContracts: true,
          canWrite: true,
          canImport: state.canImport,
          user: { name: 'テスト' },
        }),
      }
    }
    if (target.includes('/api/rental/records?')) {
      const entity = new URL(target, 'http://local').searchParams.get('entity')
      state.records.push(entity)
      if (entity === 'customer_counts') {
        return { ok: true, json: async () => ({ rows: [] }) }
      }
      if (entity === 'summary') {
        return {
          ok: true,
          json: async () => ({
            contracts: 1, wearers: 0, active_wearers: 0, sites: 0, units: 0,
            loaned: 0, assigned: 0, in_use: 0, in_use_by_service: [], return_pending: 0,
          }),
        }
      }
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1 }) }
    }
    if (target === '/api/rental/reset_wearers_units') {
      state.resetBody = opts.body ? JSON.parse(opts.body) : null
      return {
        ok: true,
        json: async () => ({
          ok: true,
          deleted: { wearers: 2, units: 1, loans: 1 },
          backup: 'rental-before-reset-wearers-units-test.sqlite3',
        }),
      }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + target }) }
  }
}

async function boot(canImport) {
  const state = { canImport, records: [], resetBody: null }
  const dom = new JSDOM(HTML, { url: 'http://local/rental', runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() { this.open = false }
  window.fetch = makeFetch(state)
  window.history.replaceState = () => {}
  window.history.pushState = () => {}
  new window.Function(HEIGHT).call(window)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, state, $: (s) => window.document.querySelector(s) }
}

function typeConfirm($, value) {
  const input = $('#wearer-reset-confirm')
  input.value = value
  input.dispatchEvent(new input.ownerDocument.defaultView.Event('input', { bubbles: true }))
}

;(async () => {
  {
    const { $, state } = await boot(false)
    assert.strictEqual($('#legacy-import').hidden, true)
    assert.strictEqual($('#wearer-reset-open').hidden, true)
    assert.strictEqual(state.resetBody, null)
  }
  {
    const { $, state } = await boot(true)
    assert.strictEqual($('#legacy-import').hidden, true)
    assert.strictEqual($('#menu-legacy-import').hidden, false)
    $('#menu-legacy-import').click()
    assert.strictEqual($('#legacy-import').hidden, false)
    assert.strictEqual($('#wearer-reset-open').hidden, false)
    const line = $('#wearer-reset-dialog p').textContent
    assert.strictEqual(line, '消去するのは着用者・個体・貸与です。顧客・契約・対応付け記憶は残します。')
    assert.strictEqual($('#wearer-reset-dialog').open, false)
    $('#wearer-reset-open').click()
    assert.strictEqual($('#wearer-reset-dialog').open, true)
    assert.strictEqual($('#wearer-reset-run').disabled, true)
    typeConfirm($, '消去')
    assert.strictEqual($('#wearer-reset-run').disabled, true)
    $('#wearer-reset-run').click()
    assert.strictEqual(state.resetBody, null)
    typeConfirm($, '全消去')
    assert.strictEqual($('#wearer-reset-run').disabled, false)
    $('#wearer-reset-run').click()
    await settle()
    assert.deepStrictEqual(state.resetBody, { confirm: '全消去' })
    assert.strictEqual($('#wearer-reset-dialog').open, false)
    assert.ok($('#notice').textContent.includes('着用者2件'))
    assert.ok($('#notice').textContent.includes('個体1件'))
    assert.ok($('#notice').textContent.includes('貸与1件'))
  }
  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
