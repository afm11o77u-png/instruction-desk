/* 共通の左メニューを画面から切り離し、浮いた窓として動かす。状態は業務をまたいで localStorage に残す。 */
(function () {
  'use strict';

  const KEY = 'deskSidebarFloat';
  const MIN_W = 200;
  const MIN_H = 240;
  const DEFAULT_W = 260;
  const DEFAULT_H = 520;

  let aside = null;
  let detachBtn = null;
  let bar = null;
  let drag = null;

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

  function clampBox(box) {
    const view = viewport();
    const minW = Math.min(MIN_W, view.w);
    const minH = Math.min(MIN_H, view.h);
    let width = Number(box.width);
    let height = Number(box.height);
    let left = Number(box.left);
    let top = Number(box.top);
    if (!Number.isFinite(width)) width = DEFAULT_W;
    if (!Number.isFinite(height)) height = DEFAULT_H;
    if (!Number.isFinite(left)) left = 16;
    if (!Number.isFinite(top)) top = 16;
    width = Math.max(minW, Math.min(width, view.w));
    height = Math.max(minH, Math.min(height, view.h));
    left = Math.max(0, Math.min(left, view.w - width));
    top = Math.max(0, Math.min(top, view.h - height));
    return { left: Math.round(left), top: Math.round(top), width: Math.round(width), height: Math.round(height) };
  }

  function readState() {
    const raw = storageGet();
    let parsed = null;
    if (raw) {
      try { parsed = JSON.parse(raw); } catch (e) { parsed = null; }
    }
    const box = clampBox(parsed && typeof parsed === 'object' ? parsed : {});
    return {
      detached: !!(parsed && parsed.detached),
      left: box.left,
      top: box.top,
      width: box.width,
      height: box.height,
    };
  }

  function writeState(state) {
    const box = clampBox(state);
    storageSet(JSON.stringify({
      detached: !!state.detached,
      left: box.left,
      top: box.top,
      width: box.width,
      height: box.height,
    }));
    return box;
  }

  function currentBox() {
    if (!aside) return clampBox({});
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

  function ensureChrome() {
    if (!aside) return;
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
    ['nw', 'ne', 'sw', 'se'].forEach((corner) => {
      if (aside.querySelector('.sidebar-float-resize-' + corner)) return;
      const handle = document.createElement('div');
      handle.className = 'sidebar-float-resize sidebar-float-resize-' + corner;
      handle.dataset.sidebarFloatResize = corner;
      aside.appendChild(handle);
    });
  }

  function removeChrome() {
    if (!aside) return;
    aside.querySelectorAll('.sidebar-float-bar, .sidebar-float-resize').forEach((node) => node.remove());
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

  function applyDetached(state) {
    if (!aside) return;
    ensureChrome();
    document.body.classList.add('sidebar-floating');
    document.body.classList.remove('sidebar-collapsed');
    aside.classList.add('sidebar-float-window');
    applyBox(state);
    if (detachBtn) detachBtn.hidden = true;
  }

  function applyDocked() {
    if (!aside) return;
    stopDrag();
    document.body.classList.remove('sidebar-floating');
    aside.classList.remove('sidebar-float-window');
    removeChrome();
    clearInlineBox();
    if (detachBtn) detachBtn.hidden = false;
    if (typeof window.deskNavSync === 'function') window.deskNavSync();
  }

  function persistFromDom(detached) {
    const box = document.body.classList.contains('sidebar-floating') ? currentBox() : readState();
    return writeState(Object.assign({}, box, { detached: !!detached }));
  }

  function detach() {
    const state = readState();
    const box = clampBox(state);
    applyDetached(box);
    writeState(Object.assign({}, box, { detached: true }));
  }

  function dock() {
    persistFromDom(false);
    applyDocked();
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
      const minW = Math.min(MIN_W, view.w);
      const minH = Math.min(MIN_H, view.h);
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

  function stopDrag() {
    if (!drag) return;
    const pointerId = drag.pointerId;
    const target = drag.target;
    drag = null;
    setIframesBlocked(false);
    window.removeEventListener('pointermove', onPointerMove, true);
    window.removeEventListener('pointerup', stopDrag, true);
    window.removeEventListener('pointercancel', stopDrag, true);
    if (target && target.releasePointerCapture && pointerId != null) {
      try { target.releasePointerCapture(pointerId); } catch (e) { /* capture が無くても終了する */ }
    }
    if (document.body.classList.contains('sidebar-floating')) persistFromDom(true);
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
    window.addEventListener('pointerup', stopDrag, true);
    window.addEventListener('pointercancel', stopDrag, true);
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
    if (!document.body.classList.contains('sidebar-floating') || !aside) return;
    const box = applyBox(currentBox());
    writeState(Object.assign({}, box, { detached: true }));
  }

  function ensureDetachButton() {
    const head = aside && aside.querySelector('.brandhead');
    if (!head) return;
    detachBtn = document.getElementById('sidebar-detach');
    if (!detachBtn) {
      detachBtn = document.createElement('button');
      detachBtn.type = 'button';
      detachBtn.className = 'sidebar-detach';
      detachBtn.id = 'sidebar-detach';
      detachBtn.title = '切り離す';
      detachBtn.setAttribute('aria-label', '切り離す');
      const icon = document.createElement('span');
      icon.className = 'sidebar-detach-icon';
      icon.setAttribute('aria-hidden', 'true');
      detachBtn.appendChild(icon);
      const collapse = document.getElementById('sidebar-collapse');
      if (collapse && collapse.parentNode === head) collapse.after(detachBtn);
      else head.insertBefore(detachBtn, head.firstChild);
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
      if (readState().detached) applyDetached(readState());
    }
    wrapped.sidebarFloatWrapped = true;
    window.deskNavSync = wrapped;
  }

  function sync() {
    aside = document.querySelector('body > aside');
    if (!aside || !aside.querySelector('.brandhead')) return;
    wrapNavSync();
    ensureDetachButton();
    bindChromeEvents();
    const state = readState();
    if (state.detached) {
      applyDetached(state);
      writeState(Object.assign({}, currentBox(), { detached: true }));
    } else if (document.body.classList.contains('sidebar-floating')) applyDocked();
    else if (detachBtn) detachBtn.hidden = false;
  }

  window.deskSidebarFloatSync = sync;
  window.deskSidebarFloatState = readState;
  window.addEventListener('resize', onResize);
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', sync);
  else sync();
})();
