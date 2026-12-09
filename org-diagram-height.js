/**
 * Shared "図の高さ" slider for organization / rental structure frames.
 * Keeps the control above the frame so raising height does not push the slider down.
 */
(function (root) {
  'use strict';

  function $(sel, base) {
    return (base || document).querySelector(sel);
  }

  function placeBeforeFrame(sizeEl, frameEl) {
    if (!sizeEl || !frameEl || !frameEl.parentNode) return;
    if (sizeEl.nextElementSibling === frameEl) return;
    frameEl.parentNode.insertBefore(sizeEl, frameEl);
  }

  function bind(options) {
    const opts = options || {};
    const frame = typeof opts.frame === 'string' ? $(opts.frame) : opts.frame;
    const input = typeof opts.input === 'string' ? $(opts.input) : opts.input;
    const output = typeof opts.output === 'string' ? $(opts.output) : opts.output;
    const reset = typeof opts.reset === 'string' ? $(opts.reset) : opts.reset;
    const sizeEl = typeof opts.size === 'string' ? $(opts.size) : (opts.size || (input && input.closest('.org-diagram-size')));
    if (!frame || !input) return null;

    const min = Number(opts.min != null ? opts.min : input.min || 400);
    const max = Number(opts.max != null ? opts.max : input.max || 1600);
    const step = Number(opts.step != null ? opts.step : input.step || 50);
    const defaultHeight = Number(opts.defaultHeight != null ? opts.defaultHeight : 800);
    const storageKey = opts.storageKey || '';

    placeBeforeFrame(sizeEl, frame);

    function setHeight(value) {
      const height = Math.max(min, Math.min(max, Number(value) || defaultHeight));
      frame.style.height = height + 'px';
      frame.style.maxHeight = 'none';
      input.value = String(height);
      if (output) output.textContent = height + 'px';
      if (storageKey) {
        try { localStorage.setItem(storageKey, String(height)); } catch (_) {}
      }
      return height;
    }

    let saved = null;
    if (storageKey) {
      try { saved = localStorage.getItem(storageKey); } catch (_) {}
    }
    setHeight(saved != null && saved !== '' ? saved : defaultHeight);

    input.oninput = function (e) { setHeight(e.target.value); };
    input.addEventListener('wheel', function (e) {
      if (e.ctrlKey || !e.deltaY) return;
      e.preventDefault();
      setHeight(Number(input.value) + (e.deltaY < 0 ? step : -step));
    }, { passive: false });
    if (reset) reset.onclick = function () { setHeight(defaultHeight); };

    return { setHeight: setHeight, placeBeforeFrame: function () { placeBeforeFrame(sizeEl, frame); } };
  }

  root.InstructionDeskDiagramHeight = { bind: bind, placeBeforeFrame: placeBeforeFrame };
})(typeof window !== 'undefined' ? window : globalThis);
