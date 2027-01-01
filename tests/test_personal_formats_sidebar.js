'use strict'
/**
 * 自分の書式: 左メニューを残したまま表示し、メニュー移動・履歴・浮いた窓／小窓と矛盾しないこと。
 * ダミー利用者のみ。
 */
const assert = require('assert')
const fs = require('fs')
const path = require('path')
const { JSDOM, VirtualConsole } = require('jsdom')

const ROOT = path.join(__dirname, '..')
const INDEX = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8')
const STYLE = fs.readFileSync(path.join(ROOT, 'style.css'), 'utf8')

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

function jsonResponse(window, body, status = 200) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
    blob: async () => new window.Blob(['x']),
  }
}

async function waitFor(fn, label) {
  for (let i = 0; i < 80; i++) {
    if (fn()) return
    await new Promise((resolve) => setTimeout(resolve, 30))
  }
  assert.fail(label)
}

function memoryStorage(store) {
  return {
    getItem: (k) => (store.has(k) ? store.get(k) : null),
    setItem: (k, v) => { store.set(k, String(v)) },
    removeItem: (k) => { store.delete(k) },
  }
}

function makePipWindow(parentWindow) {
  const pipDoc = parentWindow.document.implementation.createHTMLDocument('pip')
  const listeners = {}
  return {
    document: pipDoc,
    closed: false,
    innerWidth: 260,
    innerHeight: 520,
    addEventListener(type, fn) {
      (listeners[type] || (listeners[type] = [])).push(fn)
    },
    removeEventListener(type, fn) {
      listeners[type] = (listeners[type] || []).filter((item) => item !== fn)
    },
    dispatchEvent(event) {
      ;(listeners[event.type] || []).forEach((fn) => fn(event))
      return true
    },
    close() {
      if (this.closed) return
      this.closed = true
      this.dispatchEvent(new parentWindow.Event('pagehide'))
    },
    focus() {},
  }
}

async function boot(user, url, extras = {}) {
  const html = INDEX.replace(/<script[\s\S]*?<\/script>/g, '')
  const errors = []
  const virtualConsole = new VirtualConsole()
  virtualConsole.on('jsdomError', (err) => errors.push(String(err && err.message ? err.message : err)))
  const store = new Map()
  const confirms = []
  const dom = new JSDOM(html, {
    url,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.SHOW_TOP_MENU = true
      window.confirm = (msg) => {
        confirms.push(String(msg || ''))
        return extras.confirm !== false
      }
      Object.defineProperty(window, 'localStorage', { value: memoryStorage(store) })
      Object.defineProperty(window, 'innerWidth', { configurable: true, value: 1200 })
      Object.defineProperty(window, 'innerHeight', { configurable: true, value: 800 })
      window.ResizeObserver = class {
        observe() {}
        disconnect() {}
      }
      if (extras.pip) {
        window.documentPictureInPicture = {
          requestWindow() {
            const pip = makePipWindow(window)
            window.__pipWindow = pip
            return Promise.resolve(pip)
          },
        }
      }
      if (window.HTMLDialogElement) {
        window.HTMLDialogElement.prototype.showModal = function () { this.setAttribute('open', ''); this.open = true }
        window.HTMLDialogElement.prototype.close = function () {
          if (!this.open && !this.hasAttribute('open')) return
          this.removeAttribute('open')
          this.open = false
          const dlg = this
          setTimeout(() => dlg.dispatchEvent(new window.Event('close')), 0)
        }
      }
      window.fetch = async (req) => {
        const pathName = String(req)
        if (pathName === '/api/me') return jsonResponse(window, { user, show_top_menu: true })
        if (pathName === '/api/orders') return jsonResponse(window, [])
        if (pathName === '/api/assignees') return jsonResponse(window, [])
        if (pathName === '/api/personal-formats') {
          return jsonResponse(window, {
            version: 1,
            layout: 'auto',
            iconSize: 'medium',
            entries: [
              { id: 'folder-a', kind: 'folder', name: '見本フォルダ', parent: '' },
              { id: 'fmt-a', kind: 'format', name: '見本書式', parent: '', data: { customer: 'ダミー', items: [] } },
            ],
          })
        }
        if (pathName.startsWith('/api/placements')) return jsonResponse(window, [])
        if (pathName.startsWith('/api/shipments')) return jsonResponse(window, [])
        if (pathName.startsWith('/api/name-labels')) return jsonResponse(window, { rows: [] })
        return jsonResponse(window, { error: 'unmocked ' + pathName }, 404)
      }
    },
  })
  const { window } = dom
  for (const file of ['desk-history.js', 'app.js', 'personal-formats.js', 'placement.js', 'desk-nav.js', 'desk-sidebar-float.js', 'workspace-switcher.js', 'account.js']) {
    const script = window.document.createElement('script')
    script.textContent = fs.readFileSync(path.join(ROOT, file), 'utf8')
    window.document.body.appendChild(script)
  }
  await waitFor(() => window.document.body.classList.contains('authenticated'), `${user.role} でログインできること: ${errors.join(' / ')}`)
  return { window, confirms, errors }
}

function formatsOpen(window) {
  return window.document.body.classList.contains('personal-formats-page')
    && window.document.getElementById('personalformats')
    && !window.document.getElementById('personalformats').hidden
}

async function flushDialogClose() {
  await new Promise((resolve) => setTimeout(resolve, 20))
  await new Promise((resolve) => setTimeout(resolve, 20))
}

function historyDialogMark(window) {
  const mark = window.DeskHistory && window.DeskHistory.mark && window.DeskHistory.mark()
  return mark && mark.dialog
}

;(async () => {
  assert.ok(INDEX.includes('/style.css?v=20270101_formats_sidebar'))
  assert.ok(INDEX.includes('/personal-formats.js?v=20270101_formats_dialog'))
  assert.ok(!STYLE.includes('body.personal-formats-page > aside'))
  assert.ok(STYLE.includes('body.personal-formats-page > main > :not(#personalformats)'))
  assert.ok(!/body\.personal-formats-page > main \{[^}]*margin:\s*0/.test(STYLE))

  const desk = await boot(dummyUser('sales'), 'http://127.0.0.1/?module=desk&view=all')
  const aside = desk.window.document.querySelector('body > aside')
  assert.ok(aside, '左メニューがあること')
  const formatsBtn = desk.window.document.getElementById('personalformatsopen')
  assert.ok(formatsBtn)
  assert.strictEqual(formatsBtn.hidden, false)
  formatsBtn.click()
  await waitFor(() => formatsOpen(desk.window), '自分の書式が開くこと')
  assert.strictEqual(desk.window.document.querySelector('body > aside').hidden, false)
  assert.ok(desk.window.document.querySelector('body > aside'))
  assert.ok(formatsBtn.classList.contains('active'), '自分の書式が選択状態であること')
  assert.ok(!desk.window.document.querySelector('#desknav .nav[data-view="all"]').classList.contains('active'))
  assert.ok(desk.window.location.search.includes('formats=1'))
  await waitFor(() => desk.window.document.getElementById('formatgrid').textContent.includes('見本書式'), '書式一覧が読めること')
  desk.window.document.getElementById('formatsplit').click()
  assert.strictEqual(desk.window.document.getElementById('formatsplit').getAttribute('aria-pressed'), 'true')

  desk.window.document.querySelector('#desknav .nav[data-view="web-requests"]').click()
  await waitFor(() => !formatsOpen(desk.window) && desk.window.location.search.includes('view=web-requests'), '別メニューで自分の書式を閉じて移動すること')
  assert.ok(!desk.window.document.getElementById('editor').open, '作成画面へ戻らないこと')
  assert.ok(desk.window.document.querySelector('#desknav .nav[data-view="web-requests"]').classList.contains('active'))

  desk.window.history.back()
  await waitFor(() => formatsOpen(desk.window), '戻るで自分の書式へ戻ること')
  assert.ok(desk.window.document.getElementById('personalformatsopen').classList.contains('active'))
  desk.window.history.forward()
  await waitFor(() => !formatsOpen(desk.window) && desk.window.location.search.includes('view=web-requests'), '進むでWEB依頼受付へ戻ること')

  const listDesk = await boot(dummyUser('sales'), 'http://127.0.0.1/?module=desk&view=all')
  listDesk.window.document.getElementById('personalformatsopen').click()
  await waitFor(() => formatsOpen(listDesk.window), '一覧から自分の書式')
  listDesk.window.document.querySelector('#desknav .nav[data-view="all"]').click()
  await waitFor(() => !formatsOpen(listDesk.window), '同じ指示書一覧でも自分の書式を閉じること')
  assert.ok(listDesk.window.document.querySelector('#desknav .nav[data-view="all"]').classList.contains('active'))
  assert.strictEqual(listDesk.window.document.getElementById('title').textContent, '指示書一覧')

  const editorDesk = await boot(dummyUser('sales'), 'http://127.0.0.1/?module=desk&view=all', { confirm: false })
  editorDesk.window.document.getElementById('new').click()
  await waitFor(() => editorDesk.window.document.getElementById('editor').open, '作成画面が開くこと')
  editorDesk.window.document.getElementById('form').dispatchEvent(new editorDesk.window.Event('input', { bubbles: true }))
  editorDesk.window.document.getElementById('personalformatspick').click()
  await waitFor(() => formatsOpen(editorDesk.window), '作成画面から自分の書式')
  await flushDialogClose()
  assert.ok(formatsOpen(editorDesk.window), '作成画面の close 発火後も書式画面が開いたままであること')
  assert.ok(!editorDesk.window.document.getElementById('editor').open)
  assert.ok(!historyDialogMark(editorDesk.window), '書式画面の履歴に閉じた作成画面の dialog を残さないこと')
  editorDesk.window.document.querySelector('#desknav .nav[data-view="web-requests"]').click()
  await waitFor(() => editorDesk.confirms.length >= 1, 'dirty なら破棄確認が出ること')
  assert.ok(formatsOpen(editorDesk.window), 'キャンセルなら移動しないこと')
  assert.ok(!editorDesk.window.location.search.includes('view=web-requests'))

  const editorLeave = await boot(dummyUser('sales'), 'http://127.0.0.1/?module=desk&view=all')
  editorLeave.window.document.getElementById('new').click()
  await waitFor(() => editorLeave.window.document.getElementById('editor').open, '作成画面')
  editorLeave.window.document.getElementById('form').dispatchEvent(new editorLeave.window.Event('input', { bubbles: true }))
  editorLeave.window.document.getElementById('personalformatspick').click()
  await waitFor(() => formatsOpen(editorLeave.window), '作成画面から自分の書式を開く')
  await flushDialogClose()
  assert.ok(formatsOpen(editorLeave.window), 'close 発火後も書式画面が開いたままであること')
  editorLeave.window.document.querySelector('#desknav .nav[data-view="rental-home"]').click()
  await waitFor(() => !formatsOpen(editorLeave.window) && editorLeave.window.location.search.includes('view=rental-home'), '破棄してユニフォーム管理へ')
  assert.ok(!editorLeave.window.document.getElementById('editor').open, '作成画面には戻らないこと')

  const editorReturn = await boot(dummyUser('sales'), 'http://127.0.0.1/?module=desk&view=all')
  editorReturn.window.document.getElementById('new').click()
  await waitFor(() => editorReturn.window.document.getElementById('editor').open, '戻る確認用の作成画面')
  editorReturn.window.document.getElementById('personalformatspick').click()
  await waitFor(() => formatsOpen(editorReturn.window), '作成画面から書式を開く')
  await flushDialogClose()
  assert.ok(formatsOpen(editorReturn.window), '非同期 close のあと書式画面が残ること')
  assert.ok(!historyDialogMark(editorReturn.window))
  editorReturn.window.history.back()
  await waitFor(() => !formatsOpen(editorReturn.window), '戻るボタンで自分の書式を閉じること')
  await flushDialogClose()
  assert.ok(!editorReturn.window.location.search.includes('view=web-requests'), '戻るで別メニューへ飛ばないこと')

  const editorClose = await boot(dummyUser('sales'), 'http://127.0.0.1/?module=desk&view=all')
  editorClose.window.document.getElementById('new').click()
  await waitFor(() => editorClose.window.document.getElementById('editor').open, '閉じる確認用の作成画面')
  editorClose.window.document.getElementById('personalformatspick').click()
  await waitFor(() => formatsOpen(editorClose.window), '作成画面から書式を開く')
  await flushDialogClose()
  editorClose.window.document.getElementById('personalformatsclose').click()
  await waitFor(() => !formatsOpen(editorClose.window) && editorClose.window.document.getElementById('editor').open, '書式画面を閉じると作成画面に戻ること')

  const editorPick = await boot(dummyUser('sales'), 'http://127.0.0.1/?module=desk&view=all')
  editorPick.window.document.getElementById('new').click()
  await waitFor(() => editorPick.window.document.getElementById('editor').open, '書式選択用の作成画面')
  editorPick.window.document.getElementById('personalformatspick').click()
  await waitFor(() => formatsOpen(editorPick.window), '作成画面から書式を開く')
  await flushDialogClose()
  await waitFor(() => editorPick.window.document.querySelector('#formatgrid .formaticon[data-id="fmt-a"]'), '見本書式が出ること')
  editorPick.window.document.querySelector('#formatgrid .formaticon[data-id="fmt-a"]').click()
  editorPick.window.document.getElementById('formatopen').click()
  await waitFor(() => editorPick.window.document.getElementById('formatcreate'), '書式プレビューが出ること')
  editorPick.window.document.getElementById('formatcreate').click()
  await waitFor(() => !formatsOpen(editorPick.window) && editorPick.window.document.getElementById('editor').open, '書式を選ぶと作成画面に戻ること')

  const switchDesk = await boot(dummyUser('sales'), 'http://127.0.0.1/?module=desk&view=all')
  switchDesk.window.document.getElementById('personalformatsopen').click()
  await waitFor(() => formatsOpen(switchDesk.window), '切替前に自分の書式')
  switchDesk.window.document.querySelector('[data-workspace-switch]').click()
  await waitFor(() => !formatsOpen(switchDesk.window), '業務を切り替えるで自分の書式を閉じること')
  await waitFor(() => switchDesk.window.document.getElementById('workspace-switcher') && !switchDesk.window.document.getElementById('workspace-switcher').hidden, '業務切替欄が開くこと')

  const floatDesk = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk&view=all')
  floatDesk.window.document.getElementById('sidebar-detach').click()
  assert.strictEqual(floatDesk.window.document.body.classList.contains('sidebar-floating'), true)
  floatDesk.window.document.getElementById('personalformatsopen').click()
  await waitFor(() => formatsOpen(floatDesk.window), '浮いた窓のまま自分の書式')
  const floated = floatDesk.window.document.querySelector('aside.sidebar-float-window, body > aside')
  assert.ok(floated, '浮いた窓のメニューが残ること')
  assert.ok(floatDesk.window.document.getElementById('desknav'))
  assert.ok(floatDesk.window.document.getElementById('personalformatsopen').classList.contains('active'))

  const pipDesk = await boot(dummyUser('owner'), 'http://127.0.0.1/?module=desk&view=all', { pip: true })
  pipDesk.window.document.getElementById('sidebar-detach').click()
  pipDesk.window.document.getElementById('sidebar-float-pip').click()
  await waitFor(() => pipDesk.window.__pipWindow && pipDesk.window.__pipWindow.document.querySelector('body > aside'), 'メニューが小窓へ移ること')
  const pip = pipDesk.window.__pipWindow
  pip.document.getElementById('personalformatsopen').click()
  await waitFor(() => formatsOpen(pipDesk.window), '小窓から自分の書式を開くこと')
  assert.ok(pip.document.querySelector('body > aside'), '小窓のメニューが消えないこと')
  assert.ok(pip.document.getElementById('personalformatsopen').classList.contains('active'))
  pip.document.querySelector('#desknav .nav[data-view="web-requests"]').click()
  await waitFor(() => !formatsOpen(pipDesk.window) && pipDesk.window.location.search.includes('view=web-requests'), '小窓の別項目で自分の書式を閉じて移動すること')
  assert.ok(pip.document.querySelector('body > aside'), '移動後も小窓メニューが残ること')

  console.log('ok')
})().catch((err) => {
  console.error(err)
  process.exit(1)
})
