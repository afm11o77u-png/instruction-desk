'use strict'
/**
 * 業務切り替えの「管理」分類と、指示書デスクのサイズ表作成（jsdom・ダミー利用者のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const SWITCHER = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')

const ADMIN_ITEMS = [
  ['manageusers', '利用者管理'],
  ['customer-data', '顧客・契約のデータ管理'],
  ['customerids', '顧客ID管理'],
  ['repair', '管理・修正'],
  ['stockmemo', '在庫メモ'],
  ['memo', '構想メモ'],
  ['procedure', '手順メモ'],
  ['olddata', '旧データの取り出し方'],
]
const DESK_OPEN = {
  manageusers: 'manageusers',
  repair: 'repair',
  stockmemo: 'stockmemo',
  memo: 'memo',
  procedure: 'procedure',
  olddata: 'olddata',
}
const HREFS = {
  manageusers: '/?module=desk&open=manageusers',
  'customer-data': '/customer-contracts?page=customer-data',
  customerids: '/customer-accounts',
  repair: '/?module=desk&open=repair',
  stockmemo: '/?module=desk&open=stockmemo',
  memo: '/?module=desk&open=memo',
  procedure: '/?module=desk&open=procedure',
  olddata: '/?module=desk&open=olddata',
}

function dummyUser(role, extra = {}) {
  return Object.assign({
    id: role === 'owner' ? 1 : 11,
    login: `${role}@example.test`,
    name: `${role}ダミー`,
    role,
    manage: 0,
    overview: 0,
    sales_manager: 0,
    mark_kintai: 0,
    must_change: 0,
    active: 1,
  }, extra)
}

function expectedAdmin(user) {
  const owner = user.role === 'owner'
  const manage = !!user.manage
  return ADMIN_ITEMS.filter(([key]) => {
    if (key === 'manageusers' || key === 'customerids') return owner || manage
    return owner
  }).map(([key]) => key)
}

function jsonResponse(window, body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }
}

function memoPayload(id) {
  const titles = {
    '03-kyudata-toridashi': '旧データの取り出し方',
    '04-mark-workflow': '手順メモ',
    '06-product-code-color-rules': '在庫メモ',
    '01-irai-web': '構想メモ',
  }
  return { id, title: titles[id] || id, markdown: `# ${titles[id] || id}\n本文` }
}

async function waitFor(fn, label) {
  for (let i = 0; i < 50; i++) {
    if (fn()) return
    await new Promise((resolve) => setTimeout(resolve, 40))
  }
  assert.fail(label)
}

async function bootDesk(user, url = 'http://127.0.0.1/?module=desk') {
  const html = INDEX.replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const calls = []
  const dom = new JSDOM(html, {
    url,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.SHOW_TOP_MENU = false
      window.confirm = () => true
      if (window.HTMLDialogElement) {
        window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); this.open = true }
        window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); this.open = false }
      }
      window.fetch = async (req) => {
        const pathName = String(req)
        calls.push(pathName)
        if (pathName === '/api/me') return jsonResponse(window, { user, show_top_menu: false })
        if (pathName === '/api/orders') return jsonResponse(window, [])
        if (pathName === '/api/assignees') return jsonResponse(window, [])
        if (pathName === '/api/users') return jsonResponse(window, [])
        if (pathName === '/api/audit') return jsonResponse(window, [])
        if (pathName === '/api/memos') {
          return jsonResponse(window, [
            { id: '01-irai-web', title: '構想メモ' },
            { id: '03-kyudata-toridashi', title: '旧データの取り出し方' },
            { id: '04-mark-workflow', title: '手順メモ' },
            { id: '06-product-code-color-rules', title: '在庫メモ' },
          ])
        }
        if (pathName.startsWith('/api/memos/')) return jsonResponse(window, memoPayload(pathName.slice('/api/memos/'.length)))
        return jsonResponse(window, { error: 'unmocked ' + pathName }, 404)
      }
    },
  })
  const { window } = dom
  window.showCatalog = async () => {}
  for (const file of ['app.js', 'size-sheets.js', 'memos.js', 'repair.js', 'account.js', 'workspace-switcher.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await waitFor(() => window.document.body.classList.contains('authenticated'), `${user.role} でログインできること: ${errors.join(' / ')}`)
  return { window, calls, errors }
}

async function openSwitcher(window) {
  const trigger = window.document.querySelector('[data-workspace-switch]')
  assert.ok(trigger, '業務を切り替える')
  trigger.click()
  await waitFor(() => {
    const panel = window.document.getElementById('workspace-switcher')
    return panel && panel.querySelector('.ws-status') && panel.querySelector('.ws-status').textContent === ''
  }, '業務切り替えが開くこと')
  return window.document.getElementById('workspace-switcher')
}

function adminGroup(panel) {
  return [...panel.querySelectorAll('.ws-registry')].find((box) => box.querySelector('.ws-registry-title')?.textContent === '管理') || null
}

function registryGroup(panel) {
  return [...panel.querySelectorAll('.ws-registry')].find((box) => box.querySelector('.ws-registry-title')?.textContent === '登録・管理') || null
}

async function testDeskMenu() {
  assert.ok(!INDEX.includes('desksettings'))
  assert.ok(!INDEX.includes('管理メニュー'))
  const { window } = await bootDesk(dummyUser('owner'))
  const nav = window.document.getElementById('desknav')
  const btn = window.document.getElementById('sizesheet-open')
  assert.strictEqual(window.document.getElementById('desksettings'), null)
  assert.ok(btn)
  assert.strictEqual(btn.parentElement, nav)
  assert.strictEqual(nav.lastElementChild, btn)
  assert.strictEqual(btn.hidden, false)
  for (const id of ['manageusers', 'customer-data-open', 'customerids-open', 'repair-open', 'stockmemo-open', 'memo-open', 'procedure-open', 'olddata-open']) {
    assert.strictEqual(window.document.getElementById(id), null, id)
  }
}

async function testVisibility() {
  const people = [
    dummyUser('owner', { manage: 1, overview: 1 }),
    dummyUser('sales', { manage: 1 }),
    dummyUser('floor', { manage: 1 }),
    dummyUser('sales'),
    dummyUser('floor'),
    dummyUser('floor2'),
    dummyUser('floor3'),
    dummyUser('warehouse'),
    dummyUser('floor', { overview: 1 }),
  ]
  for (const person of people) {
    const { window } = await bootDesk(person)
    const panel = await openSwitcher(window)
    const expected = expectedAdmin(person)
    const group = adminGroup(panel)
    if (!expected.length) {
      assert.strictEqual(group, null, `${person.role} manage=${person.manage} は管理見出しなし`)
      assert.strictEqual(panel.querySelector('#ws-admin-title'), null)
      continue
    }
    assert.ok(group, `${person.role} manage=${person.manage} は管理見出しあり`)
    assert.deepStrictEqual(
      [...group.querySelectorAll('[data-workspace-option]')].map((link) => link.dataset.workspaceOption),
      expected,
    )
    for (const [key, label] of ADMIN_ITEMS) {
      const link = group.querySelector(`[data-workspace-option="${key}"]`)
      if (!expected.includes(key)) {
        assert.strictEqual(link, null, `${person.role} に ${label} は出ない`)
        continue
      }
      assert.ok(link, label)
      assert.strictEqual(link.querySelector('strong').textContent, label)
      assert.strictEqual(link.getAttribute('href'), HREFS[key])
      if (DESK_OPEN[key]) assert.strictEqual(link.dataset.deskOpen, DESK_OPEN[key])
    }
    const registry = registryGroup(panel)
    assert.strictEqual(panel.querySelector('.ws-options').lastElementChild, group)
    if (registry) assert.ok(registry.compareDocumentPosition(group) & 4)
  }
}

async function testOpenFromDesk() {
  const { window } = await bootDesk(dummyUser('owner'))
  const checks = [
    ['manageusers', () => window.document.getElementById('accounts')?.open && window.document.getElementById('accounts').textContent.includes('利用者管理')],
    ['repair', () => window.document.getElementById('repairdesk')?.open && window.document.getElementById('repairdesk').textContent.includes('管理・修正')],
    ['stockmemo', () => window.document.getElementById('memodesk')?.open && window.document.getElementById('memodesk').textContent.includes('在庫メモ')],
    ['memo', () => window.document.getElementById('memodesk')?.open && window.document.getElementById('memodesk').textContent.includes('構想メモ')],
    ['procedure', () => window.document.getElementById('memodesk')?.open && window.document.getElementById('memodesk').textContent.includes('手順メモ')],
    ['olddata', () => window.document.getElementById('memodesk')?.open && window.document.getElementById('memodesk').textContent.includes('旧データの取り出し方')],
  ]
  for (const [key, opened] of checks) {
    window.document.querySelectorAll('dialog[open]').forEach((dialog) => dialog.close())
    const panel = await openSwitcher(window)
    const link = panel.querySelector(`[data-workspace-option="${key}"]`)
    assert.ok(link, key)
    link.click()
    await waitFor(opened, `${key} の画面が開くこと`)
  }
}

async function testOpenFromUrl() {
  for (const key of Object.keys(DESK_OPEN)) {
    const { window } = await bootDesk(dummyUser('owner'), `http://127.0.0.1/?module=desk&open=${key}`)
    if (key === 'manageusers') {
      await waitFor(() => window.document.getElementById('accounts')?.open, 'URLから利用者管理')
    } else if (key === 'repair') {
      await waitFor(() => window.document.getElementById('repairdesk')?.open, 'URLから管理・修正')
    } else {
      await waitFor(() => window.document.getElementById('memodesk')?.open, `URLから${key}`)
    }
  }
  const denied = await bootDesk(dummyUser('floor'), 'http://127.0.0.1/?module=desk&open=manageusers')
  await new Promise((resolve) => setTimeout(resolve, 80))
  assert.ok(!denied.window.document.getElementById('accounts')?.open)
  const deniedRepair = await bootDesk(dummyUser('sales', { manage: 1 }), 'http://127.0.0.1/?module=desk&open=repair')
  await new Promise((resolve) => setTimeout(resolve, 80))
  assert.ok(!deniedRepair.window.document.getElementById('repairdesk')?.open)
}

async function testOtherPageLinks() {
  const html = '<!doctype html><html><body><button type="button" data-workspace-switch>業務を切り替える</button></body></html>'
  const dom = new JSDOM(html, {
    url: 'http://127.0.0.1/cleaning-sort',
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  })
  const { window } = dom
  window.fetch = async () => ({
    ok: true,
    json: async () => ({ user: dummyUser('owner'), show_top_menu: true }),
  })
  window.eval(SWITCHER)
  window.document.querySelector('[data-workspace-switch]').click()
  await waitFor(() => {
    const panel = window.document.getElementById('workspace-switcher')
    return panel && panel.querySelector('.ws-status')?.textContent === ''
  }, '別ページの業務切り替え')
  const panel = window.document.getElementById('workspace-switcher')
  const group = adminGroup(panel)
  assert.ok(group)
  assert.strictEqual(group.querySelector('[data-workspace-option="manageusers"]').getAttribute('href'), '/?module=desk&open=manageusers')
  assert.strictEqual(group.querySelector('[data-workspace-option="customer-data"]').getAttribute('href'), '/customer-contracts?page=customer-data')
  assert.strictEqual(group.querySelector('[data-workspace-option="customerids"]').getAttribute('href'), '/customer-accounts')
}

;(async () => {
  await testDeskMenu()
  await testVisibility()
  await testOpenFromDesk()
  await testOpenFromUrl()
  await testOtherPageLinks()
  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
