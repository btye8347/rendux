/* RendUX behaviour layer.
 *
 * Every interactive behaviour of RendUX widgets lives here, in a vendored
 * static file, so a host can run a strict Content-Security-Policy:
 *
 *   default-src 'self'; img-src 'self' data:; style-src 'self';
 *   script-src 'self'; frame-ancestors 'none'
 *
 * Templates never carry inline <script>, on* handlers, hx-on or style="".
 * Instead they declare data-rx-* attributes that this file wires up:
 *
 *   data-rx-action="theme|dialog-open|dialog-close|dismiss|copy"  (click)
 *   data-rx-target="<id>"            element an action acts on
 *   data-rx-backdrop-close           <dialog> closes when its backdrop is clicked
 *   data-rx-style="prop: value; …"   applied through the CSSOM (CSP-safe)
 *   data-rx-filter="<container id>" data-rx-filter-item="<selector>"
 *   data-rx-autodismiss="<ms>"       element removes itself after a delay
 *
 * Components register an init function with RendUX.component(selector, fn);
 * it runs once per matching element on page load and after every HTMX swap.
 */
(function () {
  'use strict';

  var RX = (window.RendUX = window.RendUX || {});
  var components = [];

  // ── helpers ────────────────────────────────────────────────────────────

  function byId(id) { return id ? document.getElementById(id) : null; }

  RX.storage = {
    get: function (key, fallback) {
      try {
        var v = window.localStorage.getItem(key);
        return v === null ? fallback : v;
      } catch (e) { return fallback; }
    },
    set: function (key, value) {
      try { window.localStorage.setItem(key, value); } catch (e) { /* blocked */ }
    },
    remove: function (key) {
      try { window.localStorage.removeItem(key); } catch (e) { /* blocked */ }
    }
  };

  RX.reducedMotion = function () {
    try { return window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) { return false; }
  };

  /** Token from <meta name="rx-csrf-token">, or "" when the host set none. */
  RX.csrfToken = function () {
    var m = document.querySelector('meta[name="rx-csrf-token"]');
    return m ? m.getAttribute('content') || '' : '';
  };
  RX.csrfHeader = 'X-CSRF-Token';

  RX.isTyping = function (el) {
    if (!el) return false;
    var tag = (el.tagName || '').toLowerCase();
    return tag === 'input' || tag === 'textarea' || tag === 'select' || el.isContentEditable;
  };

  /** Register a component initialiser. */
  RX.component = function (selector, init) {
    components.push({ selector: selector, init: init });
    if (document.readyState !== 'loading') initIn(document);
  };

  function initIn(root) {
    if (!root || !root.querySelectorAll) return;
    components.forEach(function (c) {
      var nodes = [];
      if (root.matches && root.matches(c.selector)) nodes.push(root);
      root.querySelectorAll(c.selector).forEach(function (n) { nodes.push(n); });
      nodes.forEach(function (el) {
        var key = 'rxInit' + components.indexOf(c);
        if (el.dataset[key]) return;
        el.dataset[key] = '1';
        try { c.init(el); } catch (err) { if (window.console) console.error('RendUX init', c.selector, err); }
      });
    });
  }
  RX.init = initIn;

  // ── CSP-safe inline styles ─────────────────────────────────────────────

  RX.component('[data-rx-style]', function (el) {
    var decls = (el.getAttribute('data-rx-style') || '').split(';');
    decls.forEach(function (d) {
      var i = d.indexOf(':');
      if (i < 1) return;
      var prop = d.slice(0, i).trim();
      var val = d.slice(i + 1).trim();
      if (prop && val) el.style.setProperty(prop, val);
    });
  });

  // ── click actions (delegated) ──────────────────────────────────────────

  document.addEventListener('click', function (e) {
    var t = e.target;
    if (!(t instanceof Element)) return;

    var dlg = t.closest('dialog[data-rx-backdrop-close]');
    if (dlg && t === dlg) { dlg.close(); return; }

    var el = t.closest('[data-rx-action]');
    if (!el) return;
    var action = el.getAttribute('data-rx-action');
    var target = byId(el.getAttribute('data-rx-target'));

    switch (action) {
      case 'theme':
        if (RX.setTheme) RX.setTheme(el.getAttribute('data-rx-theme') || 'system');
        break;
      case 'dialog-open':
        if (target && target.showModal) {
          target.showModal();
          var focus = target.querySelector('[data-rx-autofocus]');
          if (focus) focus.focus();
        }
        break;
      case 'dialog-close':
        (target || el.closest('dialog')).close();
        break;
      case 'dismiss':
        (target || el.closest('[data-rx-dismissible]') || el.parentElement).remove();
        break;
      case 'copy':
        var box = el.closest('[data-rx-copy-root]');
        var src = box ? box.querySelector('code, pre, [data-rx-copy-source]') : null;
        if (src && navigator.clipboard) {
          navigator.clipboard.writeText(src.innerText).then(function () {
            var was = el.textContent;
            el.textContent = 'Copied';
            setTimeout(function () { el.textContent = was; }, 1500);
          });
        }
        break;
    }
  });

  // ── text filters (data_table, multi_select) ────────────────────────────

  document.addEventListener('input', function (e) {
    var el = e.target;
    if (!(el instanceof Element) || !el.hasAttribute('data-rx-filter')) return;
    var root = byId(el.getAttribute('data-rx-filter'));
    if (!root) return;
    var sel = el.getAttribute('data-rx-filter-item') || 'tr';
    var q = (el.value || '').toLowerCase();
    root.querySelectorAll(sel).forEach(function (row) {
      row.hidden = q !== '' && row.textContent.toLowerCase().indexOf(q) === -1;
    });
  });

  // ── auto-dismiss (toast) ───────────────────────────────────────────────

  RX.component('[data-rx-autodismiss]', function (el) {
    var ms = parseInt(el.getAttribute('data-rx-autodismiss'), 10) || 4000;
    setTimeout(function () {
      el.classList.add('rx-fading');
      setTimeout(function () { el.remove(); }, RX.reducedMotion() ? 0 : 300);
    }, ms);
  });

  // ── tabs widget: active state ──────────────────────────────────────────

  document.addEventListener('click', function (e) {
    var btn = e.target instanceof Element ? e.target.closest('[data-rx-tab-btn]') : null;
    if (!btn) return;
    var bar = btn.closest('[role="tablist"]');
    if (!bar) return;
    bar.querySelectorAll('[data-rx-tab-btn]').forEach(function (b) {
      b.classList.toggle('active', b === btn);
      b.setAttribute('aria-selected', b === btn ? 'true' : 'false');
    });
  });

  // ── split pane ─────────────────────────────────────────────────────────

  RX.component('[data-rx-split]', function (pane) {
    var primary = pane.querySelector('.split-primary');
    var handle = pane.querySelector('.split-handle');
    if (!primary || !handle) return;
    var dragging = false, startX = 0, startW = 0;

    function clamp(w) {
      var minW = parseInt(pane.dataset.minPrimary, 10) || 80;
      var maxW = parseInt(pane.dataset.maxPrimary, 10) || 0;
      if (maxW <= 0) maxW = pane.offsetWidth - 80;
      return Math.max(minW, Math.min(maxW, w));
    }

    handle.addEventListener('mousedown', function (e) {
      dragging = true;
      startX = e.clientX;
      startW = primary.offsetWidth;
      document.body.classList.add('rx-resizing');
      e.preventDefault();
    });
    document.addEventListener('mousemove', function (e) {
      if (!dragging) return;
      primary.style.flexBasis = clamp(startW + e.clientX - startX) + 'px';
    });
    document.addEventListener('mouseup', function () {
      if (!dragging) return;
      dragging = false;
      document.body.classList.remove('rx-resizing');
    });
    handle.addEventListener('keydown', function (e) {
      if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
      e.preventDefault();
      var step = e.key === 'ArrowLeft' ? -24 : 24;
      primary.style.flexBasis = clamp(primary.offsetWidth + step) + 'px';
    });
  });

  // ── context menu ───────────────────────────────────────────────────────

  RX.component('[data-rx-context-menu]', function (wrap) {
    var target = wrap.querySelector('.ctx-target');
    var menu = wrap.querySelector('.ctx-menu');
    if (!target || !menu) return;
    function hide() { menu.classList.remove('ctx-visible'); }
    target.addEventListener('contextmenu', function (e) {
      e.preventDefault();
      var x = e.clientX, y = e.clientY;
      menu.style.left = x + 'px';
      menu.style.top = y + 'px';
      menu.classList.add('ctx-visible');
      var rect = menu.getBoundingClientRect();
      if (rect.right > window.innerWidth) menu.style.left = (x - rect.width) + 'px';
      if (rect.bottom > window.innerHeight) menu.style.top = (y - rect.height) + 'px';
    });
    menu.addEventListener('click', function (e) {
      if (e.target instanceof Element && e.target.closest('.ctx-item')) hide();
    });
    document.addEventListener('click', function (e) { if (!menu.contains(e.target)) hide(); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') hide(); });
  });

  // ── command palette ────────────────────────────────────────────────────

  RX.component('[data-rx-command-palette]', function (dlg) {
    var input = dlg.querySelector('.cmd-palette-input');
    if (!input) return;
    function visible() {
      return Array.prototype.slice.call(dlg.querySelectorAll('.cmd-item')).filter(function (el) { return !el.hidden; });
    }
    function focusAt(i) {
      var vis = visible();
      vis.forEach(function (el) { el.classList.remove('cmd-item-focus'); });
      if (vis.length) vis[(i + vis.length) % vis.length].classList.add('cmd-item-focus');
    }
    function open() { dlg.showModal(); input.focus(); }
    input.addEventListener('input', function () {
      var q = input.value.toLowerCase();
      dlg.querySelectorAll('.cmd-item').forEach(function (el) {
        el.hidden = q !== '' && (el.dataset.label || '').toLowerCase().indexOf(q) === -1;
      });
      focusAt(0);
    });
    input.addEventListener('keydown', function (e) {
      var vis = visible();
      var cur = vis.findIndex(function (el) { return el.classList.contains('cmd-item-focus'); });
      if (e.key === 'ArrowDown') { e.preventDefault(); focusAt(cur + 1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); focusAt(cur - 1); }
      else if (e.key === 'Enter') {
        e.preventDefault();
        var f = dlg.querySelector('.cmd-item-focus a');
        if (f) f.click();
      }
    });
    dlg.addEventListener('click', function (e) {
      if (e.target instanceof Element && e.target.closest('.cmd-item-link')) dlg.close();
    });
    if (dlg.hasAttribute('data-rx-hotkey')) {
      document.addEventListener('keydown', function (e) {
        if ((e.metaKey || e.ctrlKey) && e.key === 'k') { e.preventDefault(); open(); }
      });
    }
  });

  // ── file drop ──────────────────────────────────────────────────────────

  RX.component('[data-rx-file-drop]', function (wrap) {
    var input = wrap.querySelector('input[type=file]');
    var zone = wrap.querySelector('.file-drop-zone');
    var out = wrap.querySelector('.file-drop-selected');
    if (!input || !zone) return;
    function show(files) {
      if (out) out.textContent = Array.prototype.map.call(files, function (f) { return f.name; }).join(', ');
    }
    input.addEventListener('change', function () { show(input.files); });
    zone.addEventListener('dragover', function (e) { e.preventDefault(); zone.classList.add('drag-over'); });
    zone.addEventListener('dragleave', function () { zone.classList.remove('drag-over'); });
    zone.addEventListener('drop', function (e) {
      e.preventDefault();
      zone.classList.remove('drag-over');
      input.files = e.dataTransfer.files;
      show(e.dataTransfer.files);
    });
  });

  // ── chat (form-post mode) ──────────────────────────────────────────────

  RX.component('[data-rx-chat-form]', function (form) {
    var textarea = form.querySelector('textarea');
    if (textarea) {
      textarea.addEventListener('keydown', function (e) {
        if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
          e.preventDefault();
          if (form.requestSubmit) form.requestSubmit(); else form.submit();
        }
      });
    }
    form.addEventListener('htmx:afterRequest', function (e) {
      if (!e.detail || !e.detail.successful) return;
      form.reset();
      if (textarea) textarea.focus();
      var chat = form.closest('.widget-chat');
      var thread = chat ? chat.querySelector('.chat-thread') : null;
      if (thread) thread.scrollTo({ top: 1e9, behavior: RX.reducedMotion() ? 'auto' : 'smooth' });
    });
  });

  // ── HTMX: CSRF header + init after swap ────────────────────────────────

  document.addEventListener('htmx:configRequest', function (e) {
    var verb = ((e.detail && e.detail.verb) || 'get').toLowerCase();
    if (verb === 'get') return;
    var token = RX.csrfToken();
    if (token) e.detail.headers[RX.csrfHeader] = token;
  });

  document.addEventListener('htmx:load', function (e) { initIn(e.target || document); });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { initIn(document); });
  } else {
    initIn(document);
  }
})();
