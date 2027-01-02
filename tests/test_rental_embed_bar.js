'use strict'
/**
 * 営業デスク内ユニフォーム管理の上枠: 顧客選択が先頭、データ取込は右端。
 * 直接表示の既存配置は崩さない。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const HTML = fs.readFileSync(path.join(ROOT, 'rental_management/index.html'), 'utf8')
const CSS = fs.readFileSync(path.join(ROOT, 'rental_management/style.css'), 'utf8')
const APP = fs.readFileSync(path.join(ROOT, 'rental_management/app.js'), 'utf8')
const HEIGHT = fs.readFileSync(path.join(ROOT, 'org-diagram-height.js'), 'utf8')

async function boot(search) {
  const stripped = HTML.replace(/<script[\s\S]*?<\/script>/g, '')
  const dom = new JSDOM(stripped, { url: 'http://local' + search, runScripts: 'outside-only' })
  const { window } = dom
  if (new URL(search, 'http://local').searchParams.get('embed') === '1') {
    window.document.documentElement.dataset.rentalEmbed = '1'
  }
  window.HTMLDialogElement.prototype.showModal = function () { this.open = true }
  window.HTMLDialogElement.prototype.close = function () { this.open = false }
  window.confirm = () => true
  window.fetch = async (url) => {
    const u = String(url)
    if (u.startsWith('/api/me')) {
      return { ok: true, json: async () => ({ user: { id: 1, name: '検証者', role: 'owner', manage: 0 } }) }
    }
    if (u.startsWith('/api/rental/catalog')) {
      return {
        ok: true,
        json: async () => ({
          customers: [{ id: 1, name: 'ダミー顧客甲', kana: 'ダミー', tradeTypes: [] }],
          products: [],
          handles: [],
          sites: [],
          presets: [],
          canWrite: true,
          canImport: true,
        }),
      }
    }
    if (u.startsWith('/api/rental/get')) {
      return { ok: true, json: async () => ({ rows: [], total: 0, page: 1, pageSize: 50 }) }
    }
    return { ok: true, json: async () => ({}) }
  }
  window.eval(HEIGHT)
  window.eval(APP)
  for (let i = 0; i < 20; i++) await new Promise((resolve) => setTimeout(resolve, 20))
  return window
}

;(async () => {
  assert.ok(HTML.includes('/rental/style.css?v=20270102_barcode_issue_merge2'))
  assert.ok(CSS.includes('html[data-rental-embed="1"] .rental-side-nav{order:0'))
  assert.ok(CSS.includes('html[data-rental-embed="1"] .rental-brand{display:flex;align-items:center;gap:8px;order:1;margin-left:auto'))
  assert.ok(CSS.includes('html[data-rental-embed="1"] #menu-legacy-import{order:0;margin-left:0}'))
  assert.ok(CSS.includes('.rental-side-nav{order:1'))
  assert.ok(CSS.includes('#menu-legacy-import{order:2'))
  assert.ok(CSS.includes('.rental-brand{display:contents}'))

  const embed = await boot('/rental?embed=1')
  const embedMenu = embed.document.querySelector('.rental-menu')
  const customer = embed.document.getElementById('menu-customer-name')
  const legacy = embed.document.getElementById('menu-legacy-import')
  assert.ok(customer)
  assert.ok(legacy)
  assert.strictEqual(legacy.hidden, false)
  assert.ok(embedMenu.contains(customer))
  assert.ok(embedMenu.contains(legacy))
  assert.strictEqual(embed.document.documentElement.dataset.rentalEmbed, '1')
  const embedKids = [...embedMenu.children]
  const navIndex = embedKids.findIndex((node) => node.classList.contains('rental-side-nav'))
  const brandIndex = embedKids.findIndex((node) => node.classList.contains('rental-brand'))
  assert.ok(navIndex >= 0 && brandIndex >= 0)
  assert.ok(customer.closest('.rental-side-nav'))
  assert.ok(legacy.closest('.rental-brand'))

  const direct = await boot('/rental')
  assert.notStrictEqual(direct.document.documentElement.dataset.rentalEmbed, '1')
  assert.ok(direct.document.getElementById('menu-customer-name'))
  assert.strictEqual(direct.document.getElementById('menu-legacy-import').hidden, false)
  assert.ok(direct.document.querySelector('.rental-brand .workspace-back'))
  assert.ok(direct.document.querySelector('.rental-side-nav #customer-nav'))

  const denied = await boot('/rental?embed=1')
  denied.document.getElementById('menu-legacy-import').hidden = true
  assert.strictEqual(denied.document.getElementById('menu-legacy-import').hidden, true)
  assert.ok(denied.document.getElementById('menu-customer-name'))

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
