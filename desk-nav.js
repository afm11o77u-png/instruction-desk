/* 営業デスクとマーク業務全般の左メニュー：小見出しの開閉とメニュー全体の折りたたみ。状態はブラウザに保存する。 */
(function () {
  'use strict';
  const SIDEBAR_KEY = 'deskSidebarCollapsed';
  const SUB_KEY = 'deskNavSubgroup:';

  function storageGet(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }
  function storageSet(key, value) {
    try { localStorage.setItem(key, value); } catch (e) { /* 保存できなくても表示は切り替える */ }
  }

  function applySidebar() {
    const collapsed = storageGet(SIDEBAR_KEY) === '1';
    document.body.classList.toggle('sidebar-collapsed', collapsed);
    const btn = document.getElementById('sidebar-collapse');
    if (!btn) return;
    btn.setAttribute('aria-expanded', collapsed ? 'false' : 'true');
    btn.setAttribute('aria-label', collapsed ? 'メニューを開く' : 'メニューを閉じる');
    btn.title = collapsed ? 'メニューを開く' : 'メニューを閉じる';
  }

  function restoreSubgroups() {
    document.querySelectorAll('#markopsnav details[data-subgroup],#desknav details[data-subgroup]').forEach((box) => {
      const saved = storageGet(SUB_KEY + box.dataset.subgroup);
      if (saved === 'open') box.open = true;
      else if (saved === 'closed') box.open = false;
    });
  }

  function openActiveSubgroup() {
    const active = document.querySelector('#desknav:not([hidden]) .nav.active:not([hidden]),#markopsnav:not([hidden]) .nav.active:not([hidden])');
    const box = active && active.closest('details[data-subgroup]');
    if (box) box.open = true;
  }

  function hideEmptySubgroups() {
    document.querySelectorAll('#markopsnav .navsubgroup,#desknav .navsubgroup').forEach((box) => {
      const items = [...box.querySelectorAll('.nav')];
      box.hidden = items.length > 0 && items.every((n) => n.hidden);
    });
  }

  function bind() {
    const btn = document.getElementById('sidebar-collapse');
    if (btn && !btn.dataset.bound) {
      btn.dataset.bound = '1';
      btn.onclick = () => {
        storageSet(SIDEBAR_KEY, storageGet(SIDEBAR_KEY) === '1' ? '0' : '1');
        applySidebar();
      };
    }
    document.querySelectorAll('#markopsnav details[data-subgroup],#desknav details[data-subgroup]').forEach((box) => {
      if (box.dataset.bound) return;
      box.dataset.bound = '1';
      box.addEventListener('toggle', () => {
        storageSet(SUB_KEY + box.dataset.subgroup, box.open ? 'open' : 'closed');
      });
    });
    document.querySelectorAll('#markopsnav .nav,#desknav .nav').forEach((nav) => {
      if (nav.dataset.subgroupBound) return;
      nav.dataset.subgroupBound = '1';
      nav.addEventListener('click', () => { setTimeout(openActiveSubgroup, 0); });
    });
  }

  function sync() {
    bind();
    restoreSubgroups();
    hideEmptySubgroups();
    openActiveSubgroup();
    applySidebar();
  }

  window.deskNavSync = sync;
  window.deskNavHideEmptySubgroups = hideEmptySubgroups;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', sync);
  else sync();
})();
