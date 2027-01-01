/* 共通の左メニューを画面から切り離し、浮いた窓として動かす。状態は業務をまたいで localStorage に残す。 */
(function () {
  'use strict';

  const KEY = 'deskSidebarFloat';
  const PIP_KEY = 'deskSidebarPip';
  const PIP_OPENED_KEY = 'deskSidebarPipOpened';
  const DEFAULT_H = 520;
  const VERSION = '20270101_sidebar_pip3';

  let aside = null;
  let detachBtn = null;
  let bar = null;
  let body = null;
  let drag = null;
  let previewObs = null;
  let pipWin = null;
  let pipPlaceholder = null;
  let pipBodyObs = null;
  let pipRestoring = false;
  let lookupBridge = null;
  let pipOpening = false;

  function storageGet(key) {
    try { return localStorage.getItem(key || KEY); } catch (e) { return null; }
  }
  function storageSet(value, key) {
    try { localStorage.setItem(key || KEY, value); } catch (e) { /* 保存できなくても表示は切り替える */ }
  }

  function viewport() {
    return {
      w: Math.max(1, window.innerWidth || document.documentElement.clientWidth || 1),
      h: Math.max(1, window.innerHeight || document.documentElement.clientHeight || 1),
    };
  }

  function menuLimits() {
    if (aside && aside.classList.contains('est-sidebar')) return { minW: 250, defaultW: 270 };
    if (aside && aside.classList.contains('ga-menu')) return { minW: 220, defaultW: 260 };
    return { minW: 200, defaultW: 260 };
  }

  function finiteOr(value, fallback) {
    const n = Number(value);
    return Number.isFinite(n) ? n : fallback;
  }

  function clampBox(box) {
    const view = viewport();
    const limits = menuLimits();
    const minW = Math.min(limits.minW, view.w);
    const minH = Math.min(240, view.h);
    let width = finiteOr(box.width, limits.defaultW);
    let height = finiteOr(box.height, DEFAULT_H);
    let left = finiteOr(box.left, 16);
    let top = finiteOr(box.top, 16);
    width = Math.max(minW, Math.min(width, view.w));
    height = Math.max(minH, Math.min(height, view.h));
    left = Math.max(0, Math.min(left, view.w - width));
    top = Math.max(0, Math.min(top, view.h - height));
    return { left: Math.round(left), top: Math.round(top), width: Math.round(width), height: Math.round(height) };
  }

  function readRaw() {
    const limits = menuLimits();
    const raw = storageGet();
    let parsed = null;
    if (raw) {
      try { parsed = JSON.parse(raw); } catch (e) { parsed = null; }
    }
    const src = parsed && typeof parsed === 'object' ? parsed : {};
    return {
      detached: !!src.detached,
      left: finiteOr(src.left, 16),
      top: finiteOr(src.top, 16),
      width: finiteOr(src.width, limits.defaultW),
      height: finiteOr(src.height, DEFAULT_H),
    };
  }

  function writeState(state) {
    storageSet(JSON.stringify({
      detached: !!state.detached,
      left: Math.round(finiteOr(state.left, 16)),
      top: Math.round(finiteOr(state.top, 16)),
      width: Math.round(finiteOr(state.width, menuLimits().defaultW)),
      height: Math.round(finiteOr(state.height, DEFAULT_H)),
    }));
  }

  function currentBox() {
    if (!aside) return clampBox(readRaw());
    return clampBox({
      left: parseFloat(aside.style.left),
      top: parseFloat(aside.style.top),
      width: parseFloat(aside.style.width) || aside.offsetWidth,
      height: parseFloat(aside.style.height) || aside.offsetHeight,
    });
  }

  function applyBox(box) {
    const next = clampBox(box);
    aside.style.left = next.left + 'px';
    aside.style.top = next.top + 'px';
    aside.style.width = next.width + 'px';
    aside.style.height = next.height + 'px';
    aside.style.right = 'auto';
    aside.style.bottom = 'auto';
    return next;
  }

  function setIframesBlocked(blocked) {
    document.querySelectorAll('iframe').forEach((frame) => {
      if (blocked) {
        if (frame.dataset.sidebarFloatPe == null) frame.dataset.sidebarFloatPe = frame.style.pointerEvents || '';
        frame.style.pointerEvents = 'none';
      } else if (frame.dataset.sidebarFloatPe != null) {
        frame.style.pointerEvents = frame.dataset.sidebarFloatPe;
        delete frame.dataset.sidebarFloatPe;
      }
    });
    document.body.classList.toggle('sidebar-float-dragging', blocked);
  }

  function isChrome(node) {
    return node && node.nodeType === 1 && (
      node.classList.contains('sidebar-float-bar')
      || node.classList.contains('sidebar-float-resize')
      || node.classList.contains('sidebar-float-body')
    );
  }

  function wrapBody() {
    if (!aside) return;
    body = aside.querySelector(':scope > .sidebar-float-body');
    if (body) {
      [...aside.childNodes].forEach((node) => {
        if (isChrome(node)) return;
        body.appendChild(node);
      });
      return;
    }
    body = aside.ownerDocument.createElement('div');
    body.className = 'sidebar-float-body';
    [...aside.childNodes].forEach((node) => {
      if (isChrome(node)) return;
      body.appendChild(node);
    });
    aside.appendChild(body);
  }

  function unwrapBody() {
    if (!aside) return;
    body = aside.querySelector(':scope > .sidebar-float-body');
    if (!body) return;
    while (body.firstChild) aside.insertBefore(body.firstChild, body);
    body.remove();
    body = null;
  }

  function pipSupported() {
    return !!(window.documentPictureInPicture && typeof window.documentPictureInPicture.requestWindow === 'function');
  }

  function detachLabel() {
    return pipSupported() ? '小窓で開く' : '切り離す';
  }

  function applyDetachLabel() {
    if (!detachBtn) return;
    const label = detachLabel();
    detachBtn.title = label;
    detachBtn.setAttribute('aria-label', label);
  }

  function pipDocument() {
    try {
      return pipWin && pipWin.closed !== true && pipWin.document ? pipWin.document : null;
    } catch (e) {
      return null;
    }
  }

  function pipOpen() {
    return !!(aside && pipDocument() && aside.ownerDocument === pipDocument());
  }

  function ensurePipButton() {
    if (!bar) return;
    let btn = bar.querySelector('#sidebar-float-pip');
    if (!pipSupported()) {
      if (btn) btn.remove();
      return;
    }
    if (!btn) {
      btn = bar.ownerDocument.createElement('button');
      btn.type = 'button';
      btn.className = 'sidebar-float-pip';
      btn.id = 'sidebar-float-pip';
      btn.title = '小窓で開く';
      btn.setAttribute('aria-label', '小窓で開く');
      const icon = bar.ownerDocument.createElement('span');
      icon.className = 'sidebar-float-pip-icon';
      icon.setAttribute('aria-hidden', 'true');
      btn.appendChild(icon);
      btn.addEventListener('click', (event) => {
        event.preventDefault();
        event.stopPropagation();
        openPip();
      });
      const dock = bar.querySelector('#sidebar-float-dock');
      if (dock) bar.insertBefore(btn, dock);
      else bar.appendChild(btn);
    }
    btn.hidden = pipOpen();
  }

  function ensureChrome() {
    if (!aside) return;
    const doc = aside.ownerDocument;
    bar = aside.querySelector(':scope > .sidebar-float-bar');
    if (!bar) {
      bar = doc.createElement('div');
      bar.className = 'sidebar-float-bar';
      bar.setAttribute('data-sidebar-float-drag', '1');
      const back = doc.createElement('button');
      back.type = 'button';
      back.className = 'sidebar-float-dock';
      back.id = 'sidebar-float-dock';
      back.title = '戻す';
      back.setAttribute('aria-label', '戻す');
      back.textContent = '戻す';
      back.addEventListener('click', (event) => {
        event.preventDefault();
        event.stopPropagation();
        dock();
      });
      bar.appendChild(back);
      aside.insertBefore(bar, aside.firstChild);
    }
    ensurePipButton();
    wrapBody();
    ['nw', 'ne', 'sw', 'se'].forEach((corner) => {
      if (aside.querySelector(':scope > .sidebar-float-resize-' + corner)) return;
      const handle = doc.createElement('div');
      handle.className = 'sidebar-float-resize sidebar-float-resize-' + corner;
      handle.dataset.sidebarFloatResize = corner;
      aside.appendChild(handle);
    });
  }

  function removeChrome() {
    if (!aside) return;
    aside.querySelectorAll(':scope > .sidebar-float-bar, :scope > .sidebar-float-resize').forEach((node) => node.remove());
    unwrapBody();
    bar = null;
  }

  function clearInlineBox() {
    if (!aside) return;
    aside.style.left = '';
    aside.style.top = '';
    aside.style.width = '';
    aside.style.height = '';
    aside.style.right = '';
    aside.style.bottom = '';
  }

  function previewOpen() {
    if (document.body.classList.contains('previewing') || document.body.classList.contains('placementprinting')) return true;
    const previewBar = document.getElementById('previewbar');
    if (previewBar && !previewBar.hidden) return true;
    const placement = document.getElementById('placementprintpreview');
    if (placement && !placement.hidden) return true;
    return false;
  }

  function syncPreviewClass() {
    const floating = document.body.classList.contains('sidebar-floating');
    document.body.classList.toggle('sidebar-float-preview', floating && previewOpen() && !pipOpen());
  }

  function startPreviewWatch() {
    if (previewObs) {
      syncPreviewClass();
      return;
    }
    previewObs = new MutationObserver(() => syncPreviewClass());
    previewObs.observe(document.body, {
      attributes: true,
      attributeFilter: ['class', 'hidden', 'style'],
      childList: true,
      subtree: true,
    });
    syncPreviewClass();
  }

  function stopPreviewWatch() {
    if (previewObs) {
      previewObs.disconnect();
      previewObs = null;
    }
    document.body.classList.remove('sidebar-float-preview');
  }

  function applyDetached(state) {
    if (!aside) return;
    ensureChrome();
    document.body.classList.add('sidebar-floating');
    document.body.classList.remove('sidebar-collapsed');
    aside.classList.add('sidebar-float-window');
    if (pipOpen()) {
      aside.style.left = '';
      aside.style.top = '';
      aside.style.right = '';
      aside.style.bottom = '';
      aside.style.width = '100%';
      aside.style.height = '100%';
    } else if (!drag) {
      applyBox(state || readRaw());
    }
    if (detachBtn) detachBtn.hidden = true;
    startPreviewWatch();
  }

  function applyDocked() {
    if (!aside) return;
    stopDrag(false);
    document.body.classList.remove('sidebar-floating');
    stopPreviewWatch();
    aside.classList.remove('sidebar-float-window');
    removeChrome();
    clearInlineBox();
    if (detachBtn) detachBtn.hidden = false;
    if (typeof window.deskNavSync === 'function') window.deskNavSync();
  }

  function persistUserBox(detached) {
    const box = document.body.classList.contains('sidebar-floating') && !pipOpen() ? currentBox() : readRaw();
    writeState(Object.assign({}, box, { detached: !!detached }));
    return box;
  }

  function focusSoon(node) {
    if (!node || typeof node.focus !== 'function') return;
    node.focus();
  }

  function detachToFloat() {
    const raw = readRaw();
    applyDetached(raw);
    writeState(Object.assign({}, raw, { detached: true }));
    focusSoon(document.getElementById('sidebar-float-dock'));
  }

  function detach() {
    if (pipSupported()) {
      openPip({ fromDocked: true }).then((opened) => {
        if (!opened) detachToFloat();
      });
      return;
    }
    detachToFloat();
  }

  function dock() {
    if (pipOpen() || pipWin) {
      closePipToDock();
      return;
    }
    const raw = readRaw();
    writeState(Object.assign({}, raw, { detached: false }));
    applyDocked();
    if (document.body.classList.contains('sidebar-collapsed')) {
      focusSoon(document.getElementById('sidebar-collapse'));
    } else {
      focusSoon(detachBtn);
    }
  }

  function onPointerMove(event) {
    if (!drag) return;
    event.preventDefault();
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    let next = Object.assign({}, drag.box);
    if (drag.mode === 'move') {
      next.left = drag.box.left + dx;
      next.top = drag.box.top + dy;
    } else {
      const corner = drag.mode;
      if (corner.indexOf('e') !== -1) next.width = drag.box.width + dx;
      if (corner.indexOf('s') !== -1) next.height = drag.box.height + dy;
      if (corner.indexOf('w') !== -1) {
        next.width = drag.box.width - dx;
        next.left = drag.box.left + dx;
      }
      if (corner.indexOf('n') !== -1) {
        next.height = drag.box.height - dy;
        next.top = drag.box.top + dy;
      }
      const view = viewport();
      const limits = menuLimits();
      const minW = Math.min(limits.minW, view.w);
      const minH = Math.min(240, view.h);
      if (next.width < minW) {
        if (corner.indexOf('w') !== -1) next.left = drag.box.left + drag.box.width - minW;
        next.width = minW;
      }
      if (next.height < minH) {
        if (corner.indexOf('n') !== -1) next.top = drag.box.top + drag.box.height - minH;
        next.height = minH;
      }
    }
    applyBox(next);
  }

  function stopDrag(save) {
    if (!drag) return;
    const pointerId = drag.pointerId;
    const target = drag.target;
    drag = null;
    setIframesBlocked(false);
    window.removeEventListener('pointermove', onPointerMove, true);
    window.removeEventListener('pointerup', onPointerUp, true);
    window.removeEventListener('pointercancel', onPointerUp, true);
    if (target && target.releasePointerCapture && pointerId != null) {
      try { target.releasePointerCapture(pointerId); } catch (e) { /* capture が無くても終了する */ }
    }
    if (save !== false && document.body.classList.contains('sidebar-floating') && !pipOpen()) persistUserBox(true);
  }

  function onPointerUp() {
    stopDrag(true);
  }

  function startDrag(event, mode) {
    if (pipOpen()) return;
    if (!document.body.classList.contains('sidebar-floating')) return;
    if (event.button != null && event.button !== 0) return;
    event.preventDefault();
    drag = {
      mode: mode,
      x: event.clientX,
      y: event.clientY,
      box: currentBox(),
      pointerId: event.pointerId,
      target: event.currentTarget,
    };
    setIframesBlocked(true);
    if (event.currentTarget && event.currentTarget.setPointerCapture && event.pointerId != null) {
      try { event.currentTarget.setPointerCapture(event.pointerId); } catch (e) { /* jsdom など */ }
    }
    window.addEventListener('pointermove', onPointerMove, true);
    window.addEventListener('pointerup', onPointerUp, true);
    window.addEventListener('pointercancel', onPointerUp, true);
  }

  function bindChromeEvents() {
    if (!aside || aside.dataset.sidebarFloatBound) return;
    aside.dataset.sidebarFloatBound = '1';
    aside.addEventListener('pointerdown', (event) => {
      const handle = event.target.closest('[data-sidebar-float-resize]');
      if (handle && aside.contains(handle)) {
        startDrag(event, handle.dataset.sidebarFloatResize);
        return;
      }
      const dragBar = event.target.closest('[data-sidebar-float-drag]');
      if (!dragBar || !aside.contains(dragBar)) return;
      if (event.target.closest('button')) return;
      startDrag(event, 'move');
    });
  }

  function onResize() {
    if (drag) return;
    if (pipOpen()) return;
    if (!document.body.classList.contains('sidebar-floating') || !aside) return;
    applyBox(readRaw());
  }

  function makeDetachButton() {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'sidebar-detach';
    btn.id = 'sidebar-detach';
    btn.title = detachLabel();
    btn.setAttribute('aria-label', detachLabel());
    const icon = document.createElement('span');
    icon.className = 'sidebar-detach-icon';
    icon.setAttribute('aria-hidden', 'true');
    btn.appendChild(icon);
    return btn;
  }

  function ensureDetachButton() {
    if (!aside) return;
    detachBtn = aside.querySelector('#sidebar-detach') || document.getElementById('sidebar-detach');
    if (!detachBtn) {
      detachBtn = makeDetachButton();
      const head = aside.querySelector('.brandhead');
      const collapse = aside.querySelector('#sidebar-collapse') || document.getElementById('sidebar-collapse');
      if (head && collapse && collapse.parentNode === head) collapse.after(detachBtn);
      else if (head) head.insertBefore(detachBtn, head.firstChild);
      else aside.insertBefore(detachBtn, aside.firstChild);
    }
    applyDetachLabel();
    if (!detachBtn.dataset.bound) {
      detachBtn.dataset.bound = '1';
      detachBtn.addEventListener('click', (event) => {
        event.preventDefault();
        detach();
      });
    }
  }

  function wrapNavSync() {
    if (typeof window.deskNavSync !== 'function' || window.deskNavSync.sidebarFloatWrapped) return;
    const orig = window.deskNavSync;
    function wrapped() {
      orig();
      if (drag) return;
      if (readRaw().detached) {
        document.body.classList.remove('sidebar-collapsed');
        applyDetached(readRaw());
      }
    }
    wrapped.sidebarFloatWrapped = true;
    window.deskNavSync = wrapped;
  }

  function findMenu() {
    if (aside && aside.isConnected) return aside;
    const pipDoc = pipDocument();
    return document.querySelector('body > aside')
      || document.querySelector('aside.est-sidebar')
      || document.querySelector('nav.ga-menu')
      || (pipDoc && (pipDoc.querySelector('body > aside')
        || pipDoc.querySelector('aside.est-sidebar')
        || pipDoc.querySelector('nav.ga-menu')));
  }

  function watchMenu() {
    const menu = (aside && aside.classList.contains('ga-menu') ? aside : null)
      || document.querySelector('nav.ga-menu')
      || (pipDocument() && pipDocument().querySelector('nav.ga-menu'));
    if (!menu || menu.dataset.sidebarFloatWatch) return;
    menu.dataset.sidebarFloatWatch = '1';
    const obs = new MutationObserver(() => {
      const btn = menu.querySelector('#sidebar-detach');
      if (!btn || !menu.contains(btn)) {
        detachBtn = null;
        aside = menu;
        ensureDetachButton();
        if (readRaw().detached) applyDetached(readRaw());
      }
    });
    obs.observe(menu, { childList: true });
  }

  function readPipSize() {
    const limits = menuLimits();
    const fallback = {
      width: Math.max(limits.minW, finiteOr(readRaw().width, limits.defaultW)),
      height: Math.max(240, finiteOr(readRaw().height, DEFAULT_H)),
    };
    const raw = storageGet(PIP_KEY);
    let parsed = null;
    if (raw) {
      try { parsed = JSON.parse(raw); } catch (e) { parsed = null; }
    }
    const src = parsed && typeof parsed === 'object' ? parsed : {};
    return {
      width: Math.max(limits.minW, Math.round(finiteOr(src.width, fallback.width))),
      height: Math.max(240, Math.round(finiteOr(src.height, fallback.height))),
    };
  }

  function savePipSize() {
    if (!pipWin) return;
    const width = Math.round(finiteOr(pipWin.innerWidth, 0));
    const height = Math.round(finiteOr(pipWin.innerHeight, 0));
    if (width < 1 || height < 1) return;
    storageSet(JSON.stringify({ width: width, height: height }), PIP_KEY);
  }

  function pipHasOpened() {
    return storageGet(PIP_OPENED_KEY) === '1';
  }

  function markPipOpened() {
    storageSet('1', PIP_OPENED_KEY);
  }

  function restoreTinyPipSize(win, size) {
    const width = Math.round(finiteOr(win && win.innerWidth, 0));
    const height = Math.round(finiteOr(win && win.innerHeight, 0));
    if (width >= 200 && height >= 200) return;
    if (!win || typeof win.resizeTo !== 'function') return;
    try { win.resizeTo(size.width, size.height); } catch (e) { /* 大きさだけ合わせられなくても小窓は使う */ }
  }

  function pipHostCss() {
    return 'html,body{margin:0;height:100%;}'
      + 'body.sidebar-pip-host{overflow:hidden;}'
      + 'body.sidebar-pip-host .sidebar-float-window,body.sidebar-pip-host aside,body.sidebar-pip-host .est-sidebar,body.sidebar-pip-host .ga-menu{'
      + 'position:static!important;inset:auto!important;left:auto!important;top:auto!important;right:auto!important;bottom:auto!important;'
      + 'width:100%!important;min-width:0!important;max-width:none!important;height:100%!important;max-height:none!important;'
      + 'border:0;border-radius:0;box-shadow:none;}'
      + 'body.sidebar-pip-host .sidebar-float-resize,#sidebar-float-pip{display:none!important;}'
      + 'body.sidebar-pip-host .sidebar-float-bar{cursor:default;}';
  }

  function copyCssVars(pipDoc) {
    const names = [];
    try {
      for (const sheet of document.styleSheets) {
        let rules = null;
        try { rules = sheet.cssRules; } catch (e) { rules = null; }
        if (!rules) continue;
        for (const rule of rules) {
          if (!rule.style) continue;
          for (let i = 0; i < rule.style.length; i++) {
            const name = rule.style[i];
            if (name && name.indexOf('--') === 0 && names.indexOf(name) === -1) names.push(name);
          }
        }
      }
    } catch (e) { /* stylesheet を読めなくてもコピーは続ける */ }
    const computed = window.getComputedStyle(document.documentElement);
    const parts = [];
    names.forEach((name) => {
      const value = computed.getPropertyValue(name);
      if (value) parts.push(name + ':' + value.trim());
    });
    const htmlStyle = document.documentElement.getAttribute('style');
    if (htmlStyle) pipDoc.documentElement.setAttribute('style', htmlStyle);
    return parts.join(';');
  }

  function preparePipDocument(win) {
    const pipDoc = win.document;
    if (!pipDoc.body) {
      pipDoc.open();
      pipDoc.write('<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><title>メニュー</title></head><body></body></html>');
      pipDoc.close();
    }
    try { pipDoc.title = document.title || 'メニュー'; } catch (e) { /* タイトルは任意 */ }
    pipDoc.documentElement.lang = document.documentElement.lang || 'ja';
    if (pipDoc.documentElement.dataset.sidebarPipStyled === '1') {
      syncPipBodyClass();
      return pipDoc;
    }
    document.querySelectorAll('link[rel="stylesheet"]').forEach((node) => {
      const link = pipDoc.createElement('link');
      link.rel = 'stylesheet';
      link.href = node.href || node.getAttribute('href') || '';
      if (link.href) pipDoc.head.appendChild(link);
    });
    document.querySelectorAll('style').forEach((node) => {
      if (!node.textContent) return;
      const style = pipDoc.createElement('style');
      style.textContent = node.textContent;
      pipDoc.head.appendChild(style);
    });
    const vars = copyCssVars(pipDoc);
    const style = pipDoc.createElement('style');
    style.setAttribute('data-sidebar-pip-styles', '1');
    style.textContent = (vars ? ':root{' + vars + '}' : '') + pipHostCss();
    pipDoc.head.appendChild(style);
    pipDoc.documentElement.dataset.sidebarPipStyled = '1';
    syncPipBodyClass();
    return pipDoc;
  }

  function syncPipBodyClass() {
    const pipDoc = pipDocument();
    if (!pipDoc || !pipDoc.body) return;
    pipDoc.body.className = document.body.className;
    pipDoc.body.classList.add('sidebar-pip-host', 'sidebar-floating');
    pipDoc.body.classList.remove('sidebar-collapsed', 'sidebar-float-preview');
  }

  function startPipBodyWatch() {
    if (pipBodyObs) {
      syncPipBodyClass();
      return;
    }
    pipBodyObs = new MutationObserver(() => syncPipBodyClass());
    pipBodyObs.observe(document.body, { attributes: true, attributeFilter: ['class'] });
    syncPipBodyClass();
  }

  function stopPipBodyWatch() {
    if (pipBodyObs) {
      pipBodyObs.disconnect();
      pipBodyObs = null;
    }
  }

  function installLookupBridge() {
    if (lookupBridge) return;
    const origGet = document.getElementById.bind(document);
    const origQs = document.querySelector.bind(document);
    const origQsa = document.querySelectorAll.bind(document);
    lookupBridge = { getElementById: origGet, querySelector: origQs, querySelectorAll: origQsa };
    document.getElementById = function (id) {
      const found = origGet(id);
      if (found) return found;
      const pipDoc = pipDocument();
      return pipDoc ? pipDoc.getElementById(id) : null;
    };
    document.querySelector = function (sel) {
      const found = origQs(sel);
      if (found) return found;
      const pipDoc = pipDocument();
      try { return pipDoc ? pipDoc.querySelector(sel) : null; } catch (e) { return null; }
    };
    document.querySelectorAll = function (sel) {
      const local = origQsa(sel);
      const pipDoc = pipDocument();
      if (!pipDoc) return local;
      let extra;
      try { extra = pipDoc.querySelectorAll(sel); } catch (e) { return local; }
      if (!extra.length) return local;
      if (!local.length) return extra;
      const merged = [];
      local.forEach((node) => merged.push(node));
      extra.forEach((node) => merged.push(node));
      merged.item = function (index) { return merged[index] || null; };
      return merged;
    };
  }

  function uninstallLookupBridge() {
    if (!lookupBridge) return;
    document.getElementById = lookupBridge.getElementById;
    document.querySelector = lookupBridge.querySelector;
    document.querySelectorAll = lookupBridge.querySelectorAll;
    lookupBridge = null;
  }

  function onPipClick(event) {
    const target = event.target;
    if (!target || !target.closest) return;
    if (target.closest('[data-workspace-switch]')) return;
    if (event.defaultPrevented) return;
    const link = target.closest('a[href]');
    if (!link) return;
    const href = link.getAttribute('href');
    if (!href || href.charAt(0) === '#') return;
    event.preventDefault();
    let url = href;
    try { url = new URL(href, window.location.href).href; } catch (e) { url = href; }
    if (link.target === '_blank') window.open(url, '_blank');
    else window.location.href = url;
  }

  function bindPipDocument(win) {
    const pipDoc = win.document;
    if (!pipDoc || pipDoc.documentElement.dataset.sidebarPipBound === '1') return;
    pipDoc.documentElement.dataset.sidebarPipBound = '1';
    pipDoc.addEventListener('click', onPipClick);
  }

  function notifyPip() {
    window.deskSidebarPipWindow = pipWin;
    try { window.dispatchEvent(new window.Event('desk-sidebar-pip')); } catch (e) { /* 通知できなくても小窓は開く */ }
  }

  function restoreFromPip() {
    if (pipRestoring) return;
    pipRestoring = true;
    savePipSize();
    stopPipBodyWatch();
    const node = aside;
    if (node && pipPlaceholder && pipPlaceholder.parentNode) {
      pipPlaceholder.parentNode.insertBefore(node, pipPlaceholder);
      pipPlaceholder.remove();
    } else if (node && node.ownerDocument !== document) {
      const host = document.body;
      if (node.classList.contains('ga-menu')) {
        const layout = document.getElementById('ga-layout');
        if (layout) layout.insertBefore(node, layout.firstChild);
        else host.appendChild(node);
      } else if (node.classList.contains('est-sidebar')) {
        const shell = document.querySelector('.est-shell');
        if (shell) shell.insertBefore(node, shell.firstChild);
        else host.appendChild(node);
      } else {
        const main = document.querySelector('body > main');
        if (main) host.insertBefore(node, main);
        else host.appendChild(node);
      }
    }
    pipPlaceholder = null;
    pipWin = null;
    uninstallLookupBridge();
    notifyPip();
    aside = node || findMenu();
    const raw = readRaw();
    writeState(Object.assign({}, raw, { detached: false }));
    if (aside) {
      applyDocked();
      bindChromeEvents();
      ensureDetachButton();
    }
    document.body.classList.remove('sidebar-floating');
    pipRestoring = false;
    if (document.body.classList.contains('sidebar-collapsed')) {
      focusSoon(document.getElementById('sidebar-collapse'));
    } else {
      focusSoon(detachBtn);
    }
  }

  function closePipToDock() {
    const win = pipWin;
    restoreFromPip();
    if (win && win.closed !== true) {
      try { win.close(); } catch (e) { /* 閉じられなくてもメニューは戻す */ }
    }
  }

  function mountPip(win) {
    if (!aside || !win) return;
    pipWin = win;
    installLookupBridge();
    preparePipDocument(win);
    bindPipDocument(win);
    pipPlaceholder = document.createComment('sidebar-pip');
    aside.parentNode.insertBefore(pipPlaceholder, aside);
    win.document.body.appendChild(aside);
    startPipBodyWatch();
    applyDetached(readRaw());
    const onGone = () => {
      if (pipRestoring) return;
      if (pipWin !== win) return;
      restoreFromPip();
    };
    win.addEventListener('pagehide', onGone);
    win.addEventListener('resize', savePipSize);
    notifyPip();
    if (typeof window.deskNavSync === 'function') window.deskNavSync();
    focusSoon(aside.querySelector('#sidebar-float-dock'));
    try { win.focus(); } catch (e) { /* フォーカスできなくても表示する */ }
  }

  async function openPip(options) {
    const fromDocked = !!(options && options.fromDocked);
    if (!pipSupported() || pipOpening || pipOpen()) return false;
    if (!fromDocked && !document.body.classList.contains('sidebar-floating')) return false;
    pipOpening = true;
    try {
      const size = readPipSize();
      const firstOpen = !pipHasOpened();
      const win = await window.documentPictureInPicture.requestWindow(
        firstOpen
          ? { width: size.width, height: size.height }
          : { preferInitialWindowPlacement: false }
      );
      if (!win || win.closed === true) return false;
      markPipOpened();
      restoreTinyPipSize(win, size);
      if (fromDocked) {
        const raw = readRaw();
        writeState(Object.assign({}, raw, { detached: true }));
      }
      mountPip(win);
      return pipOpen();
    } catch (e) {
      /* 小窓を開けなければ、呼び出し側がブラウザ内の切り離しへ切り替える */
      return false;
    } finally {
      pipOpening = false;
    }
  }

  function sync() {
    if (pipOpen()) {
      wrapNavSync();
      ensureChrome();
      bindChromeEvents();
      watchMenu();
      syncPipBodyClass();
      return;
    }
    aside = findMenu();
    if (!aside) return;
    wrapNavSync();
    ensureDetachButton();
    bindChromeEvents();
    watchMenu();
    const raw = readRaw();
    if (raw.detached) applyDetached(raw);
    else if (document.body.classList.contains('sidebar-floating')) applyDocked();
    else {
      if (detachBtn) detachBtn.hidden = false;
      stopPreviewWatch();
    }
  }

  window.deskSidebarFloatSync = sync;
  window.deskSidebarFloatState = readRaw;
  window.deskSidebarFloatVersion = VERSION;
  window.deskSidebarPipWindow = null;
  window.addEventListener('resize', onResize);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', sync);
  else sync();
})();
