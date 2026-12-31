'use strict'
/**
 * ユニフォーム管理のバーコード発行メニュー非表示と embed 表示（jsdom・ダミーデータのみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HTML_RAW = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const HTML = HTML_RAW.replace(/<script[\s\S]*?<\/script>/g, '')
const CSS = fs.readFileSync(path.join(ROOT, 'rental_management/style.css'), 'utf8')

const customers = [
  { id: 1, name: 'ダミー顧客甲', kana: 'ダミーコウ', tradeTypes: ['レンタル'] },
]

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms))
}

async function settle() {
  for (let i = 0; i < 12; i++) {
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
          customers,
          products: [],
          handles: [],
          sites: [{ id: 'site-a', customer_id: 1, name: '本店' }],
          presets: [],
          common_contracts: [],
          canWrite: true,
          canImport: false,
          user: { name: '検証者' },
        }),
      }
    }
    if (u.startsWith('/api/rental/organization')) {
      return { ok: true, json: async () => ({ customer_id: 1, nodes: [], sites: [] }) }
    }
    if (u.startsWith('/api/rental/records?')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    if (u.startsWith('/api/rental/wearer_roster')) {
      return {
        ok: true,
        json: async () => ({
          rows: [],
          total: 0,
          page: 1,
          pageSize: 50,
          site_counts: { sites: [], unassigned: 0 },
          departments: [],
        }),
      }
    }
    return { ok: false, json: async () => ({ error: 'unexpected ' + u }) }
  }
}

async function boot(search) {
  const dom = new JSDOM(HTML, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  window.HTMLDialogElement.prototype.showModal = function showModal() { this.open = true }
  window.HTMLDialogElement.prototype.close = function close() {
    this.open = false
    this.dispatchEvent(new window.Event('close'))
  }
  window.confirm = () => true
  window.fetch = makeFetch()
  const applyUrl = (url) => {
    dom.reconfigure({ url: new URL(url, 'http://local').href })
  }
  window.history.replaceState = (_a, _b, url) => applyUrl(url)
  window.history.pushState = (_a, _b, url) => applyUrl(url)
  new window.Function(APP).call(window)
  await settle()
  return { window, document: window.document, $: (s) => window.document.querySelector(s) }
}

;(async () => {
  assert.ok(HTML_RAW.includes('<a data-tab="uniforms" href="/rental/uniforms" hidden>バーコード発行</a>'))
  assert.ok(HTML_RAW.includes("location.replace('/?module=info&view=barcode-issue')"))
  assert.ok(HTML_RAW.includes("q.get('embed') !== '1'"))
  assert.ok(!HTML_RAW.includes('契約とバーコード発行・着用者一覧'))
  assert.ok(HTML_RAW.includes('契約と着用者一覧を確認します。'))
  assert.ok(CSS.includes('.rental-side-nav a[hidden]{display:none!important}'))
  assert.ok(APP.includes("url.searchParams.set('embed', '1')"))
  assert.ok(APP.includes("uniforms: 'バーコード発行'"))

  const overview = await boot('/rental?customer_id=1&tab=home')
  const uniformsLink = overview.$('.rental-menu [data-tab="uniforms"]')
  assert.ok(uniformsLink)
  assert.strictEqual(uniformsLink.hidden, true)
  assert.strictEqual(overview.$('.rental-menu [data-tab="home"]').hidden, false)
  assert.strictEqual(overview.$('.rental-menu [data-tab="wearers_roster"]').hidden, false)
  assert.strictEqual(overview.$('.rental-menu [data-tab="transfers"]').hidden, false)
  assert.strictEqual(overview.$('.page-title > div > p:not(.eyebrow)').textContent, '顧客を選んでから、契約と着用者一覧を確認します。')
  overview.$('.rental-menu [data-tab="wearers_roster"]').click()
  await settle()
  assert.strictEqual(overview.window.location.pathname, '/rental/wearers')
  assert.ok(overview.window.location.search.includes('customer_id=1'))
  assert.strictEqual(overview.$('h1').textContent, '着用者一覧')
  overview.$('.rental-menu [data-tab="home"]').click()
  await settle()
  assert.strictEqual(overview.window.location.pathname, '/rental')
  assert.strictEqual(overview.$('h1').textContent, 'ユニフォーム管理')

  const embed = await boot('/rental/uniforms?embed=1&customer_id=1')
  assert.strictEqual(embed.window.location.pathname, '/rental/uniforms')
  assert.ok(embed.window.location.search.includes('embed=1'))
  assert.ok(embed.window.location.search.includes('customer_id=1'))
  assert.strictEqual(embed.$('h1').textContent, 'バーコード発行')
  assert.strictEqual(embed.document.title, 'バーコード発行 | 指示書デスク')
  assert.strictEqual(embed.$('#uniforms-panel').hidden, false)
  assert.strictEqual(embed.$('.rental-menu [data-tab="uniforms"]').hidden, true)
  assert.ok(embed.$('.rental-menu [data-tab="uniforms"]').getAttribute('href').includes('embed=1'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
