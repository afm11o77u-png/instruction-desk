'use strict'
/**
 * 総合管理ページと業務切り替えの「総合管理」（jsdom・ダミー利用者のみ）。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const HTML = fs.readFileSync(path.join(ROOT, 'general-admin.html'), 'utf8')
const SWITCHER = fs.readFileSync(path.join(ROOT, 'workspace-switcher.js'), 'utf8')

const ITEMS = [
  ['users', '利用者管理'],
  ['customer-data', '顧客・契約のデータ管理'],
  ['repair', '管理・修正'],
  ['stockmemo', '在庫メモ'],
  ['memo', '構想メモ'],
  ['procedure', '手順メモ'],
  ['olddata', '旧データの取り出し方'],
]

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

function expectedItems(user) {
  const owner = user.role === 'owner'
  const manage = !!user.manage
  return ITEMS.filter(([key]) => {
    if (key === 'users') return owner || manage
    return owner
  }).map(([key]) => key)
}

function jsonResponse(body, status = 200) {
  return { ok: status >= 200 && status < 300, status, json: async () => body }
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
  for (let i = 0; i < 60; i++) {
    if (fn()) return
    await new Promise((resolve) => setTimeout(resolve, 40))
  }
  assert.fail(label)
}

function modalDialogs(document) {
  return [...document.querySelectorAll('dialog[open]')].filter((dialog) => dialog.id !== 'secret')
}

async function bootAdmin(user, url = 'http://127.0.0.1/general-admin') {
  const html = HTML.replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const calls = []
  const replaced = []
  const dom = new JSDOM(html, {
    url,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.confirm = () => true
      try {
        Object.defineProperty(window.location, 'replace', { configurable: true, value: (next) => { replaced.push(String(next)) } })
      } catch (e) {}
      if (window.HTMLDialogElement) {
        window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); this.open = true }
        window.HTMLDialogElement.prototype.close = function () { this.removeAttribute('open'); this.open = false }
      }
      window.fetch = async (req) => {
        const pathName = String(req)
        calls.push(pathName)
        if (pathName === '/api/me') return jsonResponse({ user, show_top_menu: false })
        if (pathName === '/api/users') return jsonResponse([])
        if (pathName === '/api/audit') return jsonResponse([])
        if (pathName === '/api/customer-accounts') return jsonResponse({ customers: [], accounts: [] })
        if (pathName === '/api/subcontractors') return jsonResponse({ rows: [] })
        if (pathName === '/api/orders') return jsonResponse([])
        if (pathName === '/api/templates/admin') return jsonResponse({ templates: [], users: [] })
        if (pathName === '/api/memos') {
          return jsonResponse([
            { id: '01-irai-web', title: '構想メモ' },
            { id: '03-kyudata-toridashi', title: '旧データの取り出し方' },
            { id: '04-mark-workflow', title: '手順メモ' },
            { id: '06-product-code-color-rules', title: '在庫メモ' },
          ])
        }
        if (pathName.startsWith('/api/memos/')) return jsonResponse(memoPayload(pathName.slice('/api/memos/'.length)))
        return jsonResponse({ error: 'unmocked ' + pathName }, 404)
      }
    },
  })
  const { window } = dom
  const inline = window.document.createElement('script')
  inline.textContent = `
    const $ = (s) => document.querySelector(s)
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]))
    let dirty = false
    let orders = []
    async function api(path, data) {
      const headers = { 'X-Desk-Request': '1' }
      if (data) headers['Content-Type'] = 'application/json'
      const r = await fetch(path, data ? { method: 'POST', headers, body: JSON.stringify(data) } : { headers })
      const result = await r.json()
      if (!r.ok) {
        const err = Error(result.error || '処理できませんでした。')
        err.status = r.status
        throw err
      }
      return result
    }
    function toast(s) {
      const box = $('#toast')
      box.textContent = s
    }
  `
  window.document.body.appendChild(inline)
  for (const file of ['memos.js', 'repair.js', 'users-admin.js', 'account.js', 'workspace-switcher.js', 'general-admin.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await waitFor(() => calls.includes('/api/me') || replaced.length, `${user.role} で総合管理を開けること: ${errors.join(' / ')}`)
  await waitFor(() => {
    const layout = window.document.getElementById('ga-layout')
    if (!layout) return false
    if (!layout.hidden) return window.document.querySelector('#ga-menu a')
    return window.document.getElementById('ga-menu').children.length === 0 && !window.document.body.classList.contains('authenticated')
  }, `${user.role} の総合管理表示: ${errors.join(' / ')}`)
  await new Promise((resolve) => setTimeout(resolve, 80))
  return { window, calls, errors, replaced }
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

function menuKeys(window) {
  return [...window.document.querySelectorAll('#ga-menu a')].map((link) => link.dataset.page)
}

async function testMenuVisibility() {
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
    const expected = expectedItems(person)
    const { window } = await bootAdmin(person)
    if (!expected.length) {
      assert.strictEqual(window.document.getElementById('ga-layout').hidden, true, `${person.role} は中身なし`)
      assert.strictEqual(window.document.getElementById('ga-content').textContent.trim(), '')
      assert.deepStrictEqual(menuKeys(window), [])
      continue
    }
    assert.strictEqual(window.document.getElementById('ga-layout').hidden, false)
    assert.deepStrictEqual(menuKeys(window), expected)
    for (const [key, label] of ITEMS) {
      const link = window.document.querySelector(`#ga-menu a[data-page="${key}"]`)
      if (!expected.includes(key)) {
        assert.strictEqual(link, null, `${person.role} に ${label} は出ない`)
        continue
      }
      assert.ok(link, label)
      assert.strictEqual(link.textContent, label)
    }
    assert.strictEqual(window.document.querySelector('#ga-menu a[aria-current="page"]').dataset.page, expected[0])
  }
}

async function testOpenInline() {
  const { window } = await bootAdmin(dummyUser('owner'))
  const checks = [
    ['users', () => window.document.getElementById('ga-content').textContent.includes('利用者管理') && window.document.getElementById('accounts') && window.document.querySelector('[data-user-tab="employees"]') && window.document.querySelector('[data-user-tab="customers"]') && window.document.querySelector('[data-user-tab="subcontractors"]')],
    ['customer-data', () => window.document.querySelector('#ga-content iframe')?.getAttribute('src') === '/customer-contracts?page=customer-data&embed=1'],
    ['repair', () => window.document.getElementById('ga-content').textContent.includes('管理・修正') && window.document.getElementById('repairdesk')],
    ['stockmemo', () => window.document.getElementById('ga-content').textContent.includes('在庫メモ')],
    ['memo', () => window.document.getElementById('ga-content').textContent.includes('構想メモ')],
    ['procedure', () => window.document.getElementById('ga-content').textContent.includes('手順メモ')],
    ['olddata', () => window.document.getElementById('ga-content').textContent.includes('旧データの取り出し方')],
  ]
  for (const [key, opened] of checks) {
    const link = window.document.querySelector(`#ga-menu a[data-page="${key}"]`)
    assert.ok(link, key + ' link')
    link.click()
    await waitFor(opened, `${key} の中身が右側に出ること`)
    assert.strictEqual(window.document.querySelector(`#ga-menu a[data-page="${key}"]`).getAttribute('aria-current'), 'page')
    assert.strictEqual(new URL(window.location.href).searchParams.get('page'), key)
    assert.strictEqual(modalDialogs(window.document).length, 0, `${key} でダイアログが開かないこと`)
    assert.ok(window.document.getElementById('ga-menu'), '左メニューが残ること')
  }
}

async function testQueryAndDenied() {
  const owner = await bootAdmin(dummyUser('owner'), 'http://127.0.0.1/general-admin?page=memo')
  await waitFor(() => owner.window.document.getElementById('ga-content').textContent.includes('構想メモ'), 'page=memo')
  assert.strictEqual(owner.window.document.querySelector('#ga-menu a[aria-current="page"]').dataset.page, 'memo')

  const customers = await bootAdmin(dummyUser('owner'), 'http://127.0.0.1/general-admin?page=users&tab=customers')
  await waitFor(() => customers.window.document.querySelector('#ga-content #customer-new'), 'page=users&tab=customers で顧客')
  assert.strictEqual(customers.window.document.querySelector('#ga-menu a[aria-current="page"]').dataset.page, 'users')
  assert.ok(!customers.window.document.querySelector('#ga-menu a[data-page="customerids"]'))

  const reload = await bootAdmin(dummyUser('owner'), 'http://127.0.0.1/general-admin?page=customerids')
  await waitFor(() => reload.window.document.getElementById('ga-content').textContent.includes('利用者管理'), '外した顧客ID管理は利用者管理へ')
  assert.strictEqual(new URL(reload.window.location.href).searchParams.get('page'), 'users')

  const manage = await bootAdmin(dummyUser('sales', { manage: 1 }), 'http://127.0.0.1/general-admin?page=repair')
  await waitFor(() => manage.window.document.getElementById('ga-content').textContent.includes('利用者管理'), '権限のない項目は出ない')
  assert.strictEqual(manage.window.document.querySelector('#ga-menu a[data-page="repair"]'), null)
  assert.ok(!manage.window.document.getElementById('ga-content').textContent.includes('管理・修正'))
  assert.strictEqual(new URL(manage.window.location.href).searchParams.get('page'), 'users')

  const floor = await bootAdmin(dummyUser('floor'), 'http://127.0.0.1/general-admin?page=users')
  assert.strictEqual(floor.window.document.getElementById('ga-layout').hidden, true)
  assert.ok(!floor.window.document.getElementById('ga-content').textContent.includes('利用者管理'))
}

async function testSwitcher() {
  const people = [
    dummyUser('owner'),
    dummyUser('sales', { manage: 1 }),
    dummyUser('floor'),
    dummyUser('sales'),
  ]
  for (const person of people) {
    const html = '<!doctype html><html><body><button type="button" data-workspace-switch>業務を切り替える</button></body></html>'
    const url = person.role === 'owner' ? 'http://127.0.0.1/general-admin' : 'http://127.0.0.1/cleaning-sort'
    const dom = new JSDOM(html, { url, runScripts: 'dangerously', pretendToBeVisual: true })
    const { window } = dom
    window.fetch = async () => ({ ok: true, json: async () => ({ user: person, show_top_menu: true }) })
    window.eval(SWITCHER)
    const panel = await openSwitcher(window)
    const group = adminGroup(panel)
    const canSee = person.role === 'owner' || !!person.manage
    if (!canSee) {
      assert.strictEqual(group, null, `${person.role} は総合管理なし`)
      assert.strictEqual(panel.querySelector('[data-workspace-option="general-admin"]'), null)
      continue
    }
    assert.ok(group)
    assert.strictEqual(panel.querySelector('.ws-options').lastElementChild, group)
    assert.deepStrictEqual(
      [...group.querySelectorAll('[data-workspace-option]')].map((link) => link.dataset.workspaceOption),
      ['general-admin'],
    )
    const link = group.querySelector('[data-workspace-option="general-admin"]')
    assert.strictEqual(link.querySelector('strong').textContent, '総合管理')
    assert.strictEqual(link.getAttribute('href'), '/general-admin')
    if (person.role === 'owner') {
      assert.strictEqual(link.getAttribute('aria-current'), 'page')
      assert.strictEqual(link.querySelector('span:last-child').textContent, '現在')
    }
    for (const key of ['manageusers', 'customer-data', 'customerids', 'repair', 'stockmemo', 'memo', 'procedure', 'olddata']) {
      assert.strictEqual(group.querySelector(`[data-workspace-option="${key}"]`), null, key)
    }
  }
}

function injectAdminCss(document) {
  const files = ['style.css', 'account.css', 'repair.css', 'cleaning-sort.css', 'workspace-switcher.css', 'general-admin.css']
  const style = document.createElement('style')
  style.textContent = files.map((name) => fs.readFileSync(path.join(ROOT, name), 'utf8')).join('\n')
  document.head.appendChild(style)
}

function gapValue(value) {
  return String(value || '').trim().toLowerCase()
}

function assertNoLeftGap(window, node, label) {
  assert.ok(node, label)
  const style = window.getComputedStyle(node)
  const marginLeft = gapValue(style.marginLeft)
  const margin = gapValue(style.margin)
  const maxWidth = gapValue(style.maxWidth)
  assert.ok(marginLeft === '0px' || marginLeft === '0', `${label} margin-left=${style.marginLeft}`)
  assert.ok(!/\bauto\b/.test(margin), `${label} margin=${style.margin}`)
  assert.ok(maxWidth === 'none' || maxWidth === '' || maxWidth === '100%', `${label} max-width=${style.maxWidth}`)
}

function overflowY(style) {
  return String(style.overflowY || style.overflow || '').trim().toLowerCase()
}

function maxHeightValue(style) {
  return String(style.maxHeight || '').trim().toLowerCase()
}

function assertNoInnerVerticalScroll(window, node, label) {
  assert.ok(node, label)
  const style = window.getComputedStyle(node)
  const maxHeight = maxHeightValue(style)
  const overflow = overflowY(style)
  assert.ok(maxHeight === 'none' || maxHeight === '' || maxHeight === '0px', `${label} max-height=${style.maxHeight}`)
  assert.ok(overflow !== 'auto' && overflow !== 'scroll', `${label} overflow-y=${style.overflowY || style.overflow}`)
}

async function testAccountsPageScroll() {
  const gaHtml = HTML.replace(/<script[\s\S]*?<\/script>/g, '')
  const gaDom = new JSDOM(gaHtml, {
    url: 'http://127.0.0.1/general-admin?page=users',
    pretendToBeVisual: true,
  })
  const ga = gaDom.window
  injectAdminCss(ga.document)
  ga.document.body.classList.add('authenticated')
  ga.document.getElementById('ga-layout').hidden = false
  const content = ga.document.getElementById('ga-content')
  const accounts = ga.document.createElement('section')
  accounts.id = 'accounts'
  accounts.innerHTML = '<div class="dialoghead"><h2>利用者管理</h2></div><div class="accountpad"><div id="usertabbody"><div class="tablewrap"><table class="ga-accounts-table ga-accounts-employees"><thead><tr><th>ID / 氏名</th><th>業務権限</th><th>管理者</th><th>営業管理者</th><th>マーク管理</th><th>利用状態</th><th>操作</th></tr></thead><tbody><tr><td>行</td><td>営業</td><td></td><td></td><td></td><td>有効</td><td></td></tr></tbody></table></div></div></div>'
  content.append(accounts)
  assertNoInnerVerticalScroll(ga, accounts, '総合管理 #accounts')
  assertNoInnerVerticalScroll(ga, accounts.querySelector('.accountpad'), '総合管理 .accountpad')
  assertNoInnerVerticalScroll(ga, accounts.querySelector('#usertabbody'), '総合管理 #usertabbody')
  const wrap = accounts.querySelector('.tablewrap')
  assertNoInnerVerticalScroll(ga, wrap, '総合管理 .tablewrap')
  const wrapStyle = ga.getComputedStyle(wrap)
  const overflowX = String(wrapStyle.overflowX || wrapStyle.overflow || '').trim().toLowerCase()
  assert.ok(overflowX !== 'auto' && overflowX !== 'scroll', `総合管理の表は横スクロールしない overflow-x=${wrapStyle.overflowX || wrapStyle.overflow}`)
  const table = wrap.querySelector('table')
  const tableStyle = ga.getComputedStyle(table)
  assert.strictEqual(String(tableStyle.tableLayout || '').trim().toLowerCase(), 'fixed', `総合管理の表 table-layout=${tableStyle.tableLayout}`)
  const nameInput = ga.document.createElement('input')
  nameInput.setAttribute('data-field', 'name')
  table.querySelector('td').append(nameInput)
  const nameStyle = ga.getComputedStyle(nameInput)
  assert.ok(String(nameStyle.minWidth || '').trim() === '0px' || String(nameStyle.minWidth || '').trim() === '0', `総合管理の氏名欄 min-width=${nameStyle.minWidth}`)

  const deskDom = new JSDOM('<!doctype html><html><body class="authenticated"><dialog id="accounts"><div class="dialoghead"><h2>利用者管理</h2></div><div class="accountpad"><div class="tablewrap"><table><tbody><tr><td>行</td></tr></tbody></table></div></div></dialog><div class="dialogbody">本体</div></body></html>', {
    url: 'http://127.0.0.1/',
    pretendToBeVisual: true,
  })
  const desk = deskDom.window
  const deskStyle = desk.document.createElement('style')
  deskStyle.textContent = ['style.css', 'account.css'].map((name) => fs.readFileSync(path.join(ROOT, name), 'utf8')).join('\n')
  desk.document.head.appendChild(deskStyle)
  const deskDialog = desk.document.getElementById('accounts')
  const deskWrap = deskDialog.querySelector('.tablewrap')
  const deskDialogStyle = desk.getComputedStyle(deskDialog)
  const deskWrapStyle = desk.getComputedStyle(deskWrap)
  const deskBodyStyle = desk.getComputedStyle(desk.document.querySelector('.dialogbody'))
  assert.ok(maxHeightValue(deskDialogStyle).includes('92vh') || maxHeightValue(deskDialogStyle) !== 'none', `社内ダイアログ max-height=${deskDialogStyle.maxHeight}`)
  assert.ok(maxHeightValue(deskWrapStyle) !== 'none' && maxHeightValue(deskWrapStyle) !== '', `社内 .tablewrap max-height=${deskWrapStyle.maxHeight}`)
  assert.ok(['auto', 'scroll'].includes(overflowY(deskWrapStyle)), `社内 .tablewrap overflow-y=${deskWrapStyle.overflowY || deskWrapStyle.overflow}`)
  assert.ok(['auto', 'scroll'].includes(overflowY(deskBodyStyle)), `社内 .dialogbody overflow-y=${deskBodyStyle.overflowY || deskBodyStyle.overflow}`)
  const deskTableStyle = desk.getComputedStyle(deskWrap.querySelector('table'))
  assert.ok(String(deskTableStyle.minWidth || '').includes('760'), `社内ダイアログの表 min-width=${deskTableStyle.minWidth}`)
}

async function testContentFillsRightPane() {
  const html = HTML.replace(/<script[\s\S]*?<\/script>/g, '')
  const dom = new JSDOM(html, {
    url: 'http://127.0.0.1/general-admin?page=users',
    pretendToBeVisual: true,
  })
  const { window } = dom
  injectAdminCss(window.document)
  window.document.body.classList.add('authenticated')
  const layout = window.document.getElementById('ga-layout')
  layout.hidden = false
  const content = window.document.getElementById('ga-content')
  assertNoLeftGap(window, content, 'ga-content')
  assertNoLeftGap(window, layout, 'ga-layout')

  const hosts = [
    ['users', () => {
      const box = window.document.createElement('section')
      box.id = 'accounts'
      content.append(box)
      return box
    }],
    ['customer-data', () => {
      const frame = window.document.createElement('iframe')
      frame.src = '/customer-contracts?page=customer-data&embed=1'
      content.append(frame)
      return frame
    }],
    ['repair', () => {
      const box = window.document.createElement('section')
      box.id = 'repairdesk'
      content.append(box)
      return box
    }],
    ['stockmemo', () => {
      const box = window.document.createElement('section')
      box.id = 'memodesk'
      content.append(box)
      return box
    }],
    ['memo', () => {
      const box = window.document.createElement('section')
      box.id = 'memodesk'
      content.append(box)
      return box
    }],
    ['procedure', () => {
      const box = window.document.createElement('section')
      box.id = 'memodesk'
      content.append(box)
      return box
    }],
    ['olddata', () => {
      const box = window.document.createElement('section')
      box.id = 'memodesk'
      content.append(box)
      return box
    }],
  ]
  for (const [key, mount] of hosts) {
    content.replaceChildren()
    const node = mount()
    assertNoLeftGap(window, content, `${key} の右側領域`)
    assertNoLeftGap(window, node, `${key} の中身`)
  }
}

;(async () => {
  await testMenuVisibility()
  await testOpenInline()
  await testQueryAndDenied()
  await testSwitcher()
  await testContentFillsRightPane()
  await testAccountsPageScroll()
  console.log('ok')
})().catch((error) => {
  console.error(error)
  process.exit(1)
})
