/* 画面切替・iframe・ダイアログをブラウザ履歴へ載せる共通ヘルパー。
   戻る／進むは popstate で復元し、復元中は pushState しない。 */
(function (root) {
  'use strict';

  const STATE_KEY = 'deskHistory';
  let installed = false;
  let restoring = false;
  let ignorePop = false;
  let uiClosingDialog = false;
  let leaveGuard = null;
  let restoreHandler = null;
  let dialogDirtyCheck = null;
  let dialogSeq = 0;
  const dialogStack = [];
  let iframeDialogToken = '';
  let dialogHistoryWaiters = [];
  let histSeq = 0;
  let lastSeq = 0;
  let lastDir = 1;
  let skipDepth = 0;
  let closingFromPop = false;
  let skipTimer = 0;

  function historyObj() {
    return root.history;
  }

  function currentUrl() {
    return root.location.pathname + root.location.search + root.location.hash;
  }

  function embedded() {
    try {
      if (root.parent && root.parent !== root) return true;
    } catch (e) { return true; }
    try {
      return new URLSearchParams(root.location.search).get('embed') === '1';
    } catch (e) { return false; }
  }

  function parentWindow() {
    try {
      if (root.parent && root.parent !== root) return root.parent;
    } catch (e) { /* 親へ触れないときは自分で扱う */ }
    return null;
  }

  function postParent(payload) {
    const parent = parentWindow();
    if (!parent) return false;
    try {
      parent.postMessage(Object.assign({ type: 'desk-history' }, payload), root.location.origin);
      return true;
    } catch (e) { return false; }
  }

  function stateOf(extra, keepSeq) {
    const base = root.history.state && typeof root.history.state === 'object' ? Object.assign({}, root.history.state) : {};
    const prev = base[STATE_KEY] && typeof base[STATE_KEY] === 'object' ? base[STATE_KEY] : null;
    const next = Object.assign({ v: 1 }, extra || {});
    if (keepSeq && prev && prev.seq) next.seq = prev.seq;
    else next.seq = ++histSeq;
    base[STATE_KEY] = next;
    return base;
  }

  function mark() {
    const st = root.history.state;
    return st && st[STATE_KEY] ? st[STATE_KEY] : null;
  }

  function sameUrl(url) {
    if (!url) return true;
    try {
      const next = new URL(url, root.location.origin);
      return next.pathname + next.search + next.hash === currentUrl();
    } catch (e) {
      return String(url) === currentUrl();
    }
  }

  let lastHref = '';

  function restoreHistoryPosition(extra) {
    const href = lastHref || currentUrl();
    try {
      const state = stateOf(extra, false);
      historyObj().pushState(state, '', href);
      if (state[STATE_KEY] && state[STATE_KEY].seq) lastSeq = state[STATE_KEY].seq;
    } catch (e) { /* 位置を戻せなくても画面は残す */ }
  }

  function parentHistory() {
    const parent = parentWindow();
    if (!parent) return null;
    try {
      if (parent.DeskHistory && parent.DeskHistory !== api) return parent.DeskHistory;
    } catch (e) { /* 親の履歴ヘルパーが無ければ自分で待つ */ }
    return null;
  }

  function dialogIsOpen() {
    if (topDialog()) return true;
    const frame = visibleFrame();
    return !!(frame && frameDialog(frame));
  }

  function write(mode, url, extra) {
    const href = url || currentUrl();
    const state = stateOf(extra, mode !== 'push');
    try {
      if (mode === 'push') historyObj().pushState(state, '', href);
      else historyObj().replaceState(state, '', href);
      lastHref = href;
      if (state[STATE_KEY] && state[STATE_KEY].seq) lastSeq = state[STATE_KEY].seq;
    } catch (e) { /* 履歴が使えなくても画面はそのまま */ }
  }

  function replace(url, extra) {
    write('replace', url, extra);
  }

  function push(url, extra) {
    if (restoring) {
      replace(url, extra);
      return false;
    }
    const href = url || currentUrl();
    if (sameUrl(href) && !(extra && extra.dialog)) return false;
    write('push', href, extra);
    return true;
  }

  function isRestoring() {
    return restoring;
  }

  function setRestoring(on) {
    restoring = !!on;
  }

  function setLeaveGuard(fn) {
    leaveGuard = typeof fn === 'function' ? fn : null;
  }

  function setRestoreHandler(fn) {
    restoreHandler = typeof fn === 'function' ? fn : null;
  }

  function setDialogDirtyCheck(fn) {
    dialogDirtyCheck = typeof fn === 'function' ? fn : null;
  }

  function topDialog() {
    const open = [...(root.document.querySelectorAll('dialog[open]') || [])];
    return open.length ? open[open.length - 1] : null;
  }

  function dialogIsDirty(dlg) {
    if (!dlg) return false;
    if (dlg.dataset && (dlg.dataset.dirty === '1' || dlg.dataset.deskDirty === '1')) return true;
    if (dialogDirtyCheck) {
      try { if (dialogDirtyCheck(dlg)) return true; } catch (e) { /* 判定できなければ閉じる側の確認に任せる */ }
    }
    try {
      if (typeof root.deskDialogIsDirty === 'function' && root.deskDialogIsDirty(dlg)) return true;
    } catch (e) { /* 画面側の判定が無くても閉じる確認は続ける */ }
    return false;
  }

  function confirmDiscard(dlg) {
    if (!dialogIsDirty(dlg)) return true;
    const msg = (dlg && dlg.dataset && dlg.dataset.deskDiscard) || '入力中の内容を破棄しますか？';
    return root.confirm(msg);
  }

  async function closeDialogElement(dlg) {
    if (!dlg || !dlg.open) return true;
    const cancel = new root.Event('cancel', { cancelable: true });
    dlg.dispatchEvent(cancel);
    if (!dlg.open) return true;
    if (cancel.defaultPrevented) return !dlg.open;
    if (!confirmDiscard(dlg)) return false;
    uiClosingDialog = true;
    try { dlg.close(); } catch (e) { /* 既に閉じていても進める */ }
    uiClosingDialog = false;
    return !dlg.open;
  }

  function onDialogOpen(dlg) {
    if (!dlg || dlg.dataset.deskHistory === 'off') return;
    if (dialogStack.some((item) => item.el === dlg)) return;
    const token = 'd' + (++dialogSeq);
    dlg.dataset.deskHistoryToken = token;
    dialogStack.push({ el: dlg, token });
    if (embedded() && postParent({ action: 'dialog-open', token })) {
      iframeDialogToken = token;
      return;
    }
    if (restoring) return;
    push(currentUrl(), { dialog: token });
  }

  function onDialogClose(dlg) {
    if (!dlg) return;
    const token = dlg.dataset.deskHistoryToken;
    const idx = dialogStack.findIndex((item) => item.el === dlg);
    if (idx >= 0) dialogStack.splice(idx, 1);
    delete dlg.dataset.deskHistoryToken;
    if (embedded() && token && postParent({ action: 'dialog-close', token, ui: uiClosingDialog || !ignorePop })) {
      if (iframeDialogToken === token) iframeDialogToken = '';
      return;
    }
    if (closingFromPop || ignorePop || restoring) {
      notifyDialogHistoryIdle();
      return;
    }
    const cur = mark();
    if (cur && cur.dialog && (!token || cur.dialog === token)) {
      ignorePop = true;
      try { historyObj().back(); } catch (e) { ignorePop = false; notifyDialogHistoryIdle(); }
    } else {
      notifyDialogHistoryIdle();
    }
  }

  function notifyDialogHistoryIdle() {
    const waiters = dialogHistoryWaiters;
    dialogHistoryWaiters = [];
    waiters.forEach((fn) => { try { fn(); } catch (e) { /* 待機側の失敗は無視 */ } });
  }

  function waitDialogHistoryIdle() {
    const owner = parentHistory();
    if (owner && typeof owner.waitDialogHistoryIdle === 'function') return owner.waitDialogHistoryIdle();
    if (!(mark() && mark().dialog)) return Promise.resolve();
    return new Promise((resolve) => {
      const timer = root.setTimeout(() => { resolve(); }, 250);
      dialogHistoryWaiters.push(() => {
        root.clearTimeout(timer);
        resolve();
      });
    });
  }

  function passClosedDialog(dir) {
    if (skipDepth > 24) return;
    skipDepth += 1;
    const started = mark() && mark().seq;
    const goForward = dir >= 0;
    try {
      if (goForward) historyObj().forward();
      else historyObj().back();
    } catch (e) { /* 端では動けない */ }
    root.clearTimeout(skipTimer);
    skipTimer = root.setTimeout(() => {
      const stillHere = mark() && mark().dialog && mark().seq === started && !dialogIsOpen();
      if (stillHere && goForward) {
        try { historyObj().back(); } catch (e) { /* 進めないときは元の画面へ戻す */ }
      }
      skipDepth = Math.max(0, skipDepth - 1);
    }, 160);
  }

  function bindDialog(dlg) {
    if (!dlg || dlg.dataset.deskHistoryBound === '1') return;
    dlg.dataset.deskHistoryBound = '1';
    dlg.addEventListener('close', () => onDialogClose(dlg));
  }

  function patchDialogs() {
    const proto = root.HTMLDialogElement && root.HTMLDialogElement.prototype;
    if (!proto || proto.showModal && proto.showModal._deskHistory) return;
    const origShow = proto.showModal;
    const origShowPlain = proto.show;
    function wrap(orig) {
      if (typeof orig !== 'function') return orig;
      const wrapped = function () {
        bindDialog(this);
        const wasOpen = this.open;
        const result = orig.apply(this, arguments);
        if (!wasOpen) onDialogOpen(this);
        return result;
      };
      wrapped._deskHistory = true;
      return wrapped;
    }
    if (typeof origShow === 'function') proto.showModal = wrap(origShow);
    if (typeof origShowPlain === 'function') proto.show = wrap(origShowPlain);
    root.document.querySelectorAll('dialog').forEach(bindDialog);
  }

  function observeDialogs() {
    if (!root.MutationObserver) return;
    const obs = new root.MutationObserver((records) => {
      records.forEach((rec) => {
        if (rec.type === 'childList') {
          rec.addedNodes.forEach((node) => {
            if (node && node.tagName === 'DIALOG') bindDialog(node);
            if (node && node.querySelectorAll) node.querySelectorAll('dialog').forEach(bindDialog);
          });
        }
        if (rec.type === 'attributes' && rec.target && rec.target.tagName === 'DIALOG') {
          bindDialog(rec.target);
          if (rec.target.open) onDialogOpen(rec.target);
        }
      });
    });
    obs.observe(root.document.documentElement, { subtree: true, childList: true, attributes: true, attributeFilter: ['open'] });
  }

  function visibleFrame() {
    const frames = [...root.document.querySelectorAll('iframe')];
    return frames.find((frame) => {
      if (frame.hidden) return false;
      const box = frame.closest('section, main, div');
      if (box && box.hidden) return false;
      const src = frame.getAttribute('src') || '';
      return src && src !== 'about:blank';
    }) || null;
  }

  function frameDialog(frame) {
    try {
      const doc = frame && frame.contentDocument;
      if (!doc) return null;
      const open = [...doc.querySelectorAll('dialog[open]')];
      return open.length ? open[open.length - 1] : null;
    } catch (e) { return null; }
  }

  async function closeFrameDialog(frame) {
    const dlg = frameDialog(frame);
    if (!dlg) return true;
    try {
      const cancel = new frame.contentWindow.Event('cancel', { cancelable: true });
      dlg.dispatchEvent(cancel);
      if (!dlg.open) return true;
      if (cancel.defaultPrevented) return !dlg.open;
      let dirty = !!(dlg.dataset && (dlg.dataset.dirty === '1' || dlg.dataset.deskDirty === '1'));
      try {
        if (!dirty && typeof frame.contentWindow.deskDialogIsDirty === 'function') dirty = !!frame.contentWindow.deskDialogIsDirty(dlg);
      } catch (e) { /* iframe 側の判定が無くても閉じる */ }
      if (dirty && !root.confirm('入力中の内容を破棄しますか？')) return false;
      dlg.close();
      return !dlg.open;
    } catch (e) { return true; }
  }

  async function runLeaveGuard() {
    if (!leaveGuard) return true;
    try { return !!(await leaveGuard()); } catch (e) { return false; }
  }

  async function handlePopState() {
    const seq = mark() && mark().seq ? mark().seq : 0;
    const dir = seq && lastSeq ? (seq < lastSeq ? -1 : seq > lastSeq ? 1 : lastDir) : lastDir;
    if (seq) lastSeq = seq;
    if (dir) lastDir = dir;
    if (ignorePop) {
      ignorePop = false;
      notifyDialogHistoryIdle();
      if (!(mark() && mark().dialog && !dialogIsOpen())) return;
    }
    const localDlg = topDialog();
    if (localDlg) {
      closingFromPop = true;
      const closed = await closeDialogElement(localDlg);
      closingFromPop = false;
      if (!closed) restoreHistoryPosition({ dialog: localDlg.dataset.deskHistoryToken || 'dialog' });
      return;
    }
    const frame = visibleFrame();
    if (frame && frameDialog(frame)) {
      closingFromPop = true;
      const closed = await closeFrameDialog(frame);
      closingFromPop = false;
      if (!closed) restoreHistoryPosition({ dialog: iframeDialogToken || 'iframe', iframe: 1 });
      return;
    }
    const current = mark();
    if (current && current.dialog) {
      passClosedDialog(dir);
      return;
    }
    skipDepth = 0;
    if (!(await runLeaveGuard())) {
      restoreHistoryPosition({});
      return;
    }
    if (!restoreHandler) return;
    restoring = true;
    try { await restoreHandler(root.location, root.history.state); }
    finally { restoring = false; }
  }

  function onParentMessage(event) {
    if (event.origin !== root.location.origin || !event.data || event.data.type !== 'desk-history') return;
    const data = event.data;
    if (data.action === 'dialog-open') {
      iframeDialogToken = data.token || 'iframe';
      if (!restoring) push(currentUrl(), { dialog: iframeDialogToken, iframe: 1 });
      return;
    }
    if (data.action === 'dialog-close') {
      if (ignorePop || restoring) {
        iframeDialogToken = '';
        return;
      }
      const cur = mark();
      if (cur && cur.dialog) {
        ignorePop = true;
        iframeDialogToken = '';
        try { historyObj().back(); } catch (e) { ignorePop = false; notifyDialogHistoryIdle(); }
      } else {
        iframeDialogToken = '';
        notifyDialogHistoryIdle();
      }
    }
  }

  function install(options) {
    const opts = options || {};
    if (opts.leaveGuard) setLeaveGuard(opts.leaveGuard);
    if (opts.restore) setRestoreHandler(opts.restore);
    if (opts.dialogDirty) setDialogDirtyCheck(opts.dialogDirty);
    if (installed) return api;
    installed = true;
    patchDialogs();
    observeDialogs();
    root.addEventListener('popstate', () => { handlePopState(); });
    if (!embedded()) root.addEventListener('message', onParentMessage);
    lastHref = currentUrl();
    if (!mark()) replace(currentUrl(), {});
    if (mark() && mark().seq) lastSeq = mark().seq;
    return api;
  }

  function setFrameUrl(frame, want, onload) {
    if (!frame || !want) return;
    const prev = frame.dataset.frameUrl || frame.getAttribute('src') || '';
    if (typeof onload === 'function') frame.onload = onload;
    if (prev === want) {
      if (typeof onload === 'function') {
        try { if (frame.contentDocument && frame.contentDocument.readyState === 'complete') onload(); } catch (e) { /* 読み込み待ち */ }
      }
      return;
    }
    frame.dataset.frameUrl = want;
    try {
      if (prev && prev !== 'about:blank' && frame.contentWindow) {
        frame.contentWindow.location.replace(want);
        return;
      }
    } catch (e) { /* 初回やクロスオリジンは src で開く */ }
    frame.src = want;
  }

  const api = {
    STATE_KEY,
    install,
    push,
    replace,
    sameUrl,
    currentUrl,
    isRestoring,
    setRestoring,
    setLeaveGuard,
    setRestoreHandler,
    setDialogDirtyCheck,
    embedded,
    setFrameUrl,
    closeDialogElement,
    topDialog,
    mark,
    waitDialogHistoryIdle,
  };

  root.DeskHistory = api;
  if (root.document) {
    if (root.document.readyState === 'loading') root.document.addEventListener('DOMContentLoaded', () => install());
    else install();
  }
})(typeof globalThis !== 'undefined' ? globalThis : this);
