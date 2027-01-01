/* 共通の左メニューを画面から切り離し、浮いた窓として動かす。状態は業務をまたいで localStorage に残す。 */
(function () {
  'use strict';

  const KEY = 'deskSidebarFloat';
  const DEFAULT_H = 520;
  const VERSION = '20270101_sidebar_float3';

  let aside = null;
  let detachBtn = null;
  let bar = null;
  let body = null;
  let drag = null;
  let previewObs = null;

  function storageGet() {
    try { return localStorage.getItem(KEY); } catch (e) { return null; }
  }
  function storageSet(value) {
    try { localStorage.setItem(KEY, value); } catch (e) { /* 保存できなくても表示は切り替える */ }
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
    body = document.createElement('div');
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

  function ensureChrome() {
    if (!aside) return;
    bar = aside.querySelector(':scope > .sidebar-float-bar');
    if (!bar) {
      bar = document.createElement('div');
      bar.className = 'sidebar-float-bar';
      bar.setAttribute('data-sidebar-float-drag', '1');
      const back = document.createElement('button');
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
    wrapBody();
    ['nw', 'ne', 'sw', 'se'].forEach((corner) => {
      if (aside.querySelector(':scope > .sidebar-float-resize-' + corner)) return;
      const handle = document.createElement('div');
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
    document.body.classList.toggle('sidebar-float-preview', floating && previewOpen());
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
    if (!drag) applyBox(state || readRaw());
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
    const box = document.body.classList.contains('sidebar-floating') ? currentBox() : readRaw();
    writeState(Object.assign({}, box, { detached: !!detached }));
    return box;
  }

  function focusSoon(node) {
    if (!node || typeof node.focus !== 'function') return;
    node.focus();
  }

  function detach() {
    const raw = readRaw();
    applyDetached(raw);
    writeState(Object.assign({}, raw, { detached: true }));
    focusSoon(document.getElementById('sidebar-float-dock'));
  }

  function dock() {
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
    if (save !== false && document.body.classList.contains('sidebar-floating')) persistUserBox(true);
  }

  function onPointerUp() {
    stopDrag(true);
  }

  function startDrag(event, mode) {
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
    if (!document.body.classList.contains('sidebar-floating') || !aside) return;
    applyBox(readRaw());
  }

  function makeDetachButton() {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'sidebar-detach';
    btn.id = 'sidebar-detach';
    btn.title = '切り離す';
    btn.setAttribute('aria-label', '切り離す');
    const icon = document.createElement('span');
    icon.className = 'sidebar-detach-icon';
    icon.setAttribute('aria-hidden', 'true');
    btn.appendChild(icon);
    return btn;
  }

  function ensureDetachButton() {
    if (!aside) return;
    detachBtn = document.getElementById('sidebar-detach');
    if (!detachBtn) {
      detachBtn = makeDetachButton();
      const head = aside.querySelector('.brandhead');
      const collapse = document.getElementById('sidebar-collapse');
      if (head && collapse && collapse.parentNode === head) collapse.after(detachBtn);
      else if (head) head.insertBefore(detachBtn, head.firstChild);
      else aside.insertBefore(detachBtn, aside.firstChild);
    }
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
    return document.querySelector('body > aside')
      || document.querySelector('aside.est-sidebar')
      || document.querySelector('nav.ga-menu');
  }

  function watchMenu() {
    const menu = document.querySelector('nav.ga-menu');
    if (!menu || menu.dataset.sidebarFloatWatch) return;
    menu.dataset.sidebarFloatWatch = '1';
    const obs = new MutationObserver(() => {
      const btn = document.getElementById('sidebar-detach');
      if (!btn || !menu.contains(btn)) {
        detachBtn = null;
        aside = menu;
        ensureDetachButton();
        if (readRaw().detached) applyDetached(readRaw());
      }
    });
    obs.observe(menu, { childList: true });
  }

  function sync() {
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
  window.addEventListener('resize', onResize);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', sync);
  else sync();
})();
