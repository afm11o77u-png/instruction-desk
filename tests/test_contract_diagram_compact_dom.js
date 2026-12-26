'use strict'
/**
 * ② 部署・契約・制服の部署割り当て図を小さく表示する（jsdom・ダミーデータのみ。実データは読まない）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')

function dummyDraft(departments = []) {
  return {
    primary_user_id: null,
    backup_user_id: null,
    delivery_to: '',
    receive_place: '',
    customer_note: '',
    request_types: ['新規'],
    departments,
  }
}

const DEPTS = [
  { id: 'dep-a', name: '製造部', no_department: false, contracts: [] },
  { id: 'dep-b', name: 'とても長い部署名の省略確認用ダミー部署', no_department: false, contracts: [] },
]

const SITES = Array.from({ length: 8 }, (_, i) => ({
  id: 'site-' + (i + 1),
  parent_id: 'region-1',
  kind: 'site',
  name: 'ダミー拠点' + (i + 1),
  customer_id: 11,
  site_type: '店舗',
}))

const SETTINGS = {
  customers: [{ id: 11, name: 'ダミー商事', kana: 'ダミーショウジ', active: true }],
  products: [],
  handles: [],
  profiles: [
    { customer_id: 11, version: 1, draft: dummyDraft(DEPTS), publication: null, status: 'draft' },
  ],
  staff: [],
  requestTypes: ['新規'],
  isAdmin: true,
  userId: 1,
  manageCommonCustomerIds: [11],
  allowedNodeIds: ['co-11', 'region-1', ...SITES.map((s) => s.id)],
  organizations: {
    version: 1,
    nodes: [
      { id: 'co-11', parent_id: null, kind: 'company', name: 'ダミー商事', customer_id: 11, site_type: '', personnel_registration: true },
      { id: 'region-1', parent_id: 'co-11', kind: 'region', name: '北海道', customer_id: 11, site_type: '' },
      ...SITES,
    ],
    customer_scopes: [],
    staff_scopes: [],
    accounts: [],
    request_pages: [],
  },
  departmentLibraries: [
    { customer_id: 11, version: 1, draft: dummyDraft(DEPTS) },
  ],
  departmentAssignments: [
    { node_id: 'co-11', department_ids: ['dep-a'], version: 1 },
    { node_id: 'site-1', department_ids: ['dep-a', 'dep-b'], version: 1 },
    { node_id: 'site-2', department_ids: ['dep-a'], version: 1 },
  ],
  scopeProfiles: [],
}

function jsonResponse(body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    blob: async () => Buffer.from('xlsx'),
  }
}

async function settle(window, times = 40) {
  for (let i = 0; i < times; i++) {
    await new Promise((resolve) => setTimeout(resolve, 15))
    await new Promise((resolve) => window.queueMicrotask(resolve))
  }
}

function polyfill(window) {
  if (!window.HTMLDialogElement) return
  window.HTMLDialogElement.prototype.showModal = function () { this.open = true }
  window.HTMLDialogElement.prototype.close = function () { this.open = false }
  window.HTMLElement.prototype.scrollIntoView = function () {}
  window.confirm = () => true
  window.alert = () => {}
  if (!window.ResizeObserver) {
    window.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
  }
}

async function boot() {
  const html = fs.readFileSync(path.join(ROOT, 'request-web.html'), 'utf8').replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const posted = []
  const dom = new JSDOM(html, {
    url: 'http://desk.example/customer-contracts?page=settings&customer_id=11',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      polyfill(window)
      window.fetch = async (input, init = {}) => {
        const href = String(input)
        if (init && init.method && init.method !== 'GET') posted.push({ href, body: init.body })
        if (href.startsWith('/api/web-request/settings')) return jsonResponse(SETTINGS)
        if (href.startsWith('/api/web-request/requests')) return jsonResponse({ requests: [] })
        if (href.startsWith('/api/customer-directory')) {
          return jsonResponse({
            customers: [{ id: 11, name: 'ダミー商事', kana: 'ダミーショウジ', officeCode: '', staffNames: [], regions: 1, sites: 8, contractCount: 0, active: true, webEnabled: false, rentalEnabled: false, stockEnabled: false }],
            canWrite: true,
            isOwner: true,
          })
        }
        if (href.startsWith('/api/customer-accounts')) return jsonResponse({ accounts: [], customers: SETTINGS.customers })
        return jsonResponse({ error: 'unmocked ' + href }, 404)
      }
    },
  })
  const { window } = dom
  const style = window.document.createElement('style')
  style.textContent = fs.readFileSync(path.join(ROOT, 'request-web.css'), 'utf8')
  window.document.head.appendChild(style)
  for (const file of ['request-web.js', 'customer-directory.js', 'request-organizations.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await settle(window, 60)
  return { window, errors, posted }
}

function $(window, sel) {
  return window.document.querySelector(sel)
}

;(async () => {
  const css = fs.readFileSync(path.join(ROOT, 'request-web.css'), 'utf8')
  const rentalCss = fs.readFileSync(path.join(ROOT, 'rental_management/style.css'), 'utf8')
  assert.ok(css.includes('#contract-diagram{max-height:800px'), '図の高さ上限は800pxのまま')
  assert.ok(css.includes('.contract-sites{display:grid;grid-template-columns:repeat(auto-fill,minmax(110px,1fr));gap:6px'), '拠点カードは概要に近い小ささ')
  assert.ok(css.includes('.contract-node{display:flex;flex-direction:column;text-align:left;gap:2px;width:100%;background:#fff;border:1px solid #c4d8cb;padding:6px 7px'), 'カード余白は6〜8px')
  assert.ok(css.includes('.contract-node strong{font-size:13px;line-height:1.3}'), '拠点名は13px前後')
  assert.ok(css.includes('#contract-diagram .contract-name-line{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;text-align:left;font-size:11px'), '部署名は小さく省略表示')
  assert.ok(css.includes('.contract-node.selected{border:2px solid #28764a;background:#e4f1e7;box-shadow:inset 4px 0 #28764a}'), '選択中の色は維持')
  assert.ok(css.includes('#contract-diagram .bulk-selected{outline:3px solid #287cba;outline-offset:-3px}'), 'まとめて選択中の色は維持')
  assert.ok(css.includes('#contract-diagram .department-assigned{background:#e5f3e9}'), '割り当て済みの色は維持')
  assert.ok(css.includes('#org-tree .org-wrapped-sites{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,205px),1fr));gap:12px'), '①の構成図は変更しない')
  assert.ok(rentalCss.includes('.rental-structure-sites{display:grid;grid-template-columns:repeat(auto-fill,minmax(110px,1fr));gap:6px'), 'ユニフォーム管理の概要CSSは変更しない')
  assert.ok(!css.includes('.contract-sites{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px'), '旧い大きい拠点カード指定は残さない')

  const html = fs.readFileSync(path.join(ROOT, 'request-web.html'), 'utf8')
  assert.ok(html.includes('request-web.css?v=20261227_contract_diagram_compact'))
  assert.ok(html.includes('request-web.js?v=20261227_contract_diagram_compact'))

  const { window, errors, posted } = await boot()
  assert.ok($(window, '#settings') && !$(window, '#settings').hidden, '②が表示される: ' + errors.join(' | '))
  assert.strictEqual($(window, '#contract-diagram-panel h2').textContent, '部署を割り当てる拠点を図から選択')

  const sites = [...window.document.querySelectorAll('#contract-diagram .contract-sites .contract-node[data-kind="site"]')]
  assert.strictEqual(sites.length, 8, 'ダミー拠点が図に出る')
  const first = window.document.querySelector('#contract-diagram [data-contract-node="site-1"]')
  assert.ok(first, '拠点カードがある')
  assert.ok(first.textContent.includes('製造部'), '割り当て済み部署名が残る')
  assert.ok(first.querySelector('.contract-name-line'), '部署名は省略表示用の行')
  assert.ok(first.textContent.includes('とても長い部署名の省略確認用ダミー部署'))

  const company = window.document.querySelector('#contract-diagram [data-kind="company"]')
  assert.ok(company, '会社カードがある')
  assert.ok($(window, '#company-personnel'), '会社自体で人員を管理するチェックが残る')
  assert.ok($(window, '#import-departments'), 'Excel取り込みボタンが残る')
  assert.ok($(window, '#department-assignment-panel'), '右の割り当て欄が残る')
  assert.ok($(window, '#assign-select-all'), '全て選択が残る')
  assert.ok($(window, '#assign-select-none'), '選択解除が残る')
  assert.ok($(window, '#assign-add'), '選択先に入れるが残る')
  assert.ok($(window, '#assign-remove'), '選択先から外すが残る')
  assert.ok($(window, '#assign-departments input[type="checkbox"]'), '部署チェックが残る')

  first.click()
  await settle(window, 20)
  assert.ok(window.document.querySelector('#contract-diagram [data-contract-node="site-1"]').classList.contains('bulk-selected'), '拠点カードのクリックで選択できる')

  $(window, '#assign-select-none').click()
  await settle(window, 20)
  assert.ok(!window.document.querySelector('#contract-diagram [data-contract-node="site-1"]').classList.contains('bulk-selected'), '選択解除できる')

  window.document.querySelector('[data-category-select="region-1"]').click()
  await settle(window, 20)
  const selected = [...window.document.querySelectorAll('#contract-diagram .contract-node.bulk-selected[data-kind="site"]')]
  assert.strictEqual(selected.length, 8, 'カテゴリの全選択ができる')

  window.document.querySelector('[data-category-clear="region-1"]').click()
  await settle(window, 20)
  assert.strictEqual(window.document.querySelectorAll('#contract-diagram .contract-node.bulk-selected[data-kind="site"]').length, 0, 'カテゴリの選択解除ができる')

  const depCheck = $(window, '#assign-departments input[type="checkbox"]')
  depCheck.checked = true
  depCheck.dispatchEvent(new window.Event('change', { bubbles: true }))
  await settle(window, 20)
  const assigned = window.document.querySelector('#contract-diagram [data-contract-node="site-1"]')
  assert.ok(assigned.classList.contains('department-assigned'), '割り当て済みの印が付く')

  const sitesStyle = window.getComputedStyle($(window, '#contract-diagram .contract-sites'))
  if (sitesStyle.gridTemplateColumns) {
    assert.ok(String(sitesStyle.gridTemplateColumns).includes('110px') || css.includes('minmax(110px,1fr)'), '拠点グリッドの最小幅')
  }
  const cardStyle = window.getComputedStyle(first)
  if (cardStyle.paddingTop && cardStyle.paddingTop !== '') {
    const pad = parseFloat(cardStyle.paddingTop)
    if (!Number.isNaN(pad) && pad > 0) assert.ok(pad <= 8, 'カード上余白は8px以下: ' + cardStyle.paddingTop)
  }

  assert.strictEqual(posted.length, 0, '表示確認では保存APIを呼ばない')
  console.log('ok')
})().catch((err) => {
  console.error(err && err.stack ? err.stack : err)
  process.exit(1)
})
