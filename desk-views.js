/* 指示書デスク：指示書一覧と現場の作業一覧は一覧固定。
   保存値が kanban／calendar でも一覧を返す。見せ方の切り替えは出さない。 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.DeskViews = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  const LAYOUTS = [
    { id: 'list', label: '一覧' },
    { id: 'kanban', label: 'かんばん' },
    { id: 'calendar', label: 'カレンダー' },
  ];
  const SCREENS = ['orders', 'floor'];

  function storageKey(screen) { return 'deskLayout:' + screen; }
  function normalizeLayout(value) { return LAYOUTS.some((l) => l.id === value) ? value : 'list'; }
  /* 指示書一覧と現場の作業一覧は、保存値が kanban／calendar でも一覧。 */
  function layoutLocked(screen) { return screen === 'orders' || screen === 'floor'; }
  function supports(screen) { return SCREENS.includes(screen) && !layoutLocked(screen); }
  function loadLayout(storage, screen) {
    if (layoutLocked(screen) || !supports(screen)) return 'list';
    try { return normalizeLayout(storage && storage.getItem(storageKey(screen))); } catch (e) { return 'list'; }
  }
  function saveLayout(storage, screen, layout) {
    if (layoutLocked(screen) || !supports(screen)) return;
    try { if (storage) storage.setItem(storageKey(screen), normalizeLayout(layout)); } catch (e) { /* 保存できなくても表示は切り替える */ }
  }

  function switchHtml(current, screen) {
    if (screen && !supports(screen)) return '';
    return '<span class="dv-switch-caption">見せ方</span>' + LAYOUTS.map((l) =>
      `<button type="button" class="dv-switch-btn${l.id === current ? ' on' : ''}" data-desk-layout="${l.id}" aria-pressed="${l.id === current}">${l.label}</button>`
    ).join('');
  }

  return {
    LAYOUTS, SCREENS,
    storageKey, normalizeLayout, layoutLocked, supports, loadLayout, saveLayout,
    switchHtml,
  };
});
