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
 *   data-rx-link-grid / data-rx-link-filter   link_grid filter; "/" focuses it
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

  // ── link grid filter (R-9) ─────────────────────────────────────────────

  function isTypingTarget(el) {
    if (!(el instanceof Element)) return false;
    if (el.isContentEditable) return true;
    var tag = el.tagName;
    return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';
  }

  function linkGridApply(root, input) {
    var q = (input.value || '').trim().toLowerCase();
    var shown = 0;
    root.querySelectorAll('[data-rx-link-group]').forEach(function (group) {
      var any = false;
      group.querySelectorAll('[data-rx-link-item]').forEach(function (item) {
        var hit = q === '' || (item.getAttribute('data-rx-search') || '').indexOf(q) !== -1;
        item.hidden = !hit;
        if (hit) { any = true; shown++; }
      });
      group.hidden = !any;
    });
    var none = root.querySelector('[data-rx-link-none]');
    if (none) none.hidden = shown !== 0;
  }

  RX.component('[data-rx-link-grid]', function (root) {
    var input = root.querySelector('[data-rx-link-filter]');
    if (!input) return;
    input.addEventListener('input', function () { linkGridApply(root, input); });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') {
        var first = root.querySelector('[data-rx-link-item]:not([hidden]) a[href]');
        if (first) { e.preventDefault(); first.click(); }
      } else if (e.key === 'Escape') {
        if (input.value !== '') { e.preventDefault(); input.value = ''; linkGridApply(root, input); }
        else { input.blur(); }
      }
    });
  });

  document.addEventListener('keydown', function (e) {
    if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented) return;
    if (isTypingTarget(e.target)) return;
    var inputs = document.querySelectorAll('[data-rx-link-filter]');
    for (var i = 0; i < inputs.length; i++) {
      if (inputs[i].offsetParent !== null) {
        e.preventDefault();
        inputs[i].focus();
        inputs[i].select();
        return;
      }
    }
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

  // ── time formatting (ISO 8601 with offset → browser time zone) ─────────
  //
  // <time datetime="ISO" data-rx-time="age|ago|clock|date|day|datetime"
  //       [data-rx-clock="12h|24h"] [data-rx-tz="Area/City"]>fallback</time>

  var MIN = 60000, HOUR = 3600000, DAY = 86400000;

  RX.time = {
    parse: function (iso) {
      if (!iso) return null;
      var d = new Date(iso);
      return isNaN(d.getTime()) ? null : d;
    },
    /** Compact age: "now", "5 min", "3 h", "2 d". */
    age: function (iso, now) {
      var d = RX.time.parse(iso);
      if (!d) return '';
      var ms = Math.max(0, (now || Date.now()) - d.getTime());
      if (ms < MIN) return 'now';
      if (ms < HOUR) return Math.floor(ms / MIN) + ' min';
      if (ms < DAY) return Math.floor(ms / HOUR) + ' h';
      return Math.floor(ms / DAY) + ' d';
    },
    /** "just now", "5 min ago", "3 h ago", "2 d ago". */
    ago: function (iso, now) {
      var a = RX.time.age(iso, now);
      if (!a) return '';
      return a === 'now' ? 'just now' : a + ' ago';
    },
    clock: function (d, mode, tz) {
      var opts = { hour: 'numeric', minute: '2-digit', hour12: mode !== '24h' };
      if (mode === '24h') opts.hour = '2-digit';
      if (tz) opts.timeZone = tz;
      try { return d.toLocaleTimeString(undefined, opts); } catch (e) { delete opts.timeZone; return d.toLocaleTimeString(undefined, opts); }
    },
    date: function (d, tz, style) {
      var opts = style === 'long'
        ? { weekday: 'long', month: 'long', day: 'numeric' }
        : { weekday: 'short', month: 'short', day: 'numeric' };
      if (tz) opts.timeZone = tz;
      try { return d.toLocaleDateString(undefined, opts); } catch (e) { delete opts.timeZone; return d.toLocaleDateString(undefined, opts); }
    },
    render: function (el, now) {
      var kind = el.getAttribute('data-rx-time');
      var iso = el.getAttribute('datetime');
      var tz = el.getAttribute('data-rx-tz') || undefined;
      var d = RX.time.parse(iso);
      if (!d && kind !== 'now') return;
      var text = '';
      if (kind === 'age') text = RX.time.age(iso, now);
      else if (kind === 'ago') text = RX.time.ago(iso, now);
      else if (kind === 'clock') text = RX.time.clock(d, el.getAttribute('data-rx-clock') || '12h', tz);
      else if (kind === 'date') text = RX.time.date(d, tz, el.getAttribute('data-rx-date-style'));
      else if (kind === 'datetime') text = RX.time.date(d, tz) + ', ' + RX.time.clock(d, el.getAttribute('data-rx-clock') || '12h', tz);
      if (!text) return;
      var prefix = el.getAttribute('data-rx-prefix') || '';
      el.textContent = prefix + text;
      if (kind === 'age' || kind === 'ago') {
        el.title = RX.time.date(d, tz) + ', ' + RX.time.clock(d, '12h', tz);
      }
    }
  };

  RX.component('time[data-rx-time]', function (el) { RX.time.render(el); });
  setInterval(function () {
    var now = Date.now();
    document.querySelectorAll('time[data-rx-time]').forEach(function (el) { RX.time.render(el, now); });
  }, 30000);

  // ── live clock and date (R-10): tick in the browser, no server request ─

  function renderLive(el) {
    var now = new Date();
    var kind = el.getAttribute('data-rx-live');
    var tz = el.getAttribute('data-rx-tz') || undefined;
    el.setAttribute('datetime', now.toISOString());
    if (kind === 'clock') el.textContent = RX.time.clock(now, el.getAttribute('data-rx-clock') || '12h', tz);
    else if (kind === 'date') el.textContent = RX.time.date(now, tz, 'long');
  }
  RX.component('[data-rx-live]', renderLive);
  (function scheduleMinute() {
    var wait = 60000 - (Date.now() % 60000) + 50;
    setTimeout(function () {
      document.querySelectorAll('[data-rx-live]').forEach(renderLive);
      scheduleMinute();
    }, wait);
  })();
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'visible') document.querySelectorAll('[data-rx-live]').forEach(renderLive);
  });

  // ── async panels (R-1) ─────────────────────────────────────────────────
  //
  // <div data-rx-panel data-rx-load="/route" data-rx-every="30000"
  //      data-rx-pause-hidden="true" data-rx-stale-after="3">
  //   <div data-rx-panel-status></div><div data-rx-panel-body>…</div>
  // </div>
  //
  // The host answers HTML (state ok) or an envelope that RendUX rendered on
  // the server and labelled with X-RendUX-State / X-RendUX-Updated-At.

  var PANEL_TIMEOUT_MS = 20000;

  function panelSource(panel) {
    var h = panel.querySelector('.section-label');
    return panel.getAttribute('data-rx-source') || (h ? h.textContent.trim() : '') || panel.id || 'this panel';
  }

  function errorAlert(source, message) {
    var wrap = document.createElement('div');
    wrap.className = 'rx-panel-error-alert';
    var a = document.createElement('div');
    a.className = 'alert alert-error';
    a.setAttribute('role', 'alert');
    var icon = document.createElement('span');
    icon.className = 'alert-icon';
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = '✕';
    var body = document.createElement('div');
    body.className = 'alert-body';
    var t = document.createElement('p');
    t.className = 'alert-title';
    t.textContent = "Can't reach " + source;
    var m = document.createElement('p');
    m.className = 'alert-message';
    m.textContent = message;
    body.appendChild(t); body.appendChild(m);
    a.appendChild(icon); a.appendChild(body);
    wrap.appendChild(a);
    return wrap;
  }

  function summaryPill(headline, status) {
    var pill = document.createElement('span');
    pill.className = 'rx-summary rx-summary-' + status;
    pill.title = headline;
    var dot = document.createElement('span');
    dot.className = 'rx-summary-dot';
    dot.setAttribute('aria-hidden', 'true');
    var text = document.createElement('span');
    text.className = 'rx-summary-headline';
    text.textContent = headline;
    pill.appendChild(dot); pill.appendChild(text);
    return pill;
  }
  RX.summaryPill = summaryPill;

  function ageLabel(iso) {
    var p = document.createElement('p');
    p.className = 'rx-panel-age';
    var t = document.createElement('time');
    t.setAttribute('datetime', iso);
    t.setAttribute('data-rx-time', 'ago');
    t.setAttribute('data-rx-prefix', 'Updated ');
    t.textContent = 'Updated earlier';
    p.appendChild(t);
    RX.time.render(t);
    return p;
  }

  function panelHidden(panel) {
    return !!panel.closest('[hidden], [inert]');
  }

  function Panel(el) {
    this.el = el;
    this.url = el.getAttribute('data-rx-load');
    this.every = parseInt(el.getAttribute('data-rx-every'), 10) || 0;
    this.pauseHidden = el.getAttribute('data-rx-pause-hidden') !== 'false';
    this.staleAfter = parseInt(el.getAttribute('data-rx-stale-after'), 10) || 0;
    this.status = el.querySelector('[data-rx-panel-status]');
    this.body = el.querySelector('[data-rx-panel-body]');
    this.failures = 0;
    this.lastGood = null;
    this.hasGood = !el.hasAttribute('aria-busy');
    this.pending = false;
    this.inflight = false;
    this.timer = null;
    this.requests = 0;
  }

  Panel.prototype.active = function () {
    if (panelHidden(this.el)) return false;
    if (this.pauseHidden && document.visibilityState === 'hidden') return false;
    return true;
  };

  Panel.prototype.schedule = function () {
    var self = this;
    clearTimeout(this.timer);
    if (!this.every) return;
    this.timer = setTimeout(function () { self.tick(); }, this.every);
  };

  Panel.prototype.tick = function () {
    if (!document.documentElement.contains(this.el)) { this.stop(); return; }
    if (!this.active()) { this.pending = true; return; }
    this.load();
  };

  Panel.prototype.stop = function () {
    clearTimeout(this.timer);
    this.timer = null;
    if (this.controller) this.controller.abort();
    var i = panels.indexOf(this);
    if (i !== -1) panels.splice(i, 1);
  };

  Panel.prototype.wake = function () {
    if (this.pending && this.active()) { this.pending = false; this.load(); }
  };

  Panel.prototype.load = function () {
    var self = this;
    if (this.inflight || !this.url) return;
    this.inflight = true;
    this.pending = false;
    this.requests += 1;
    this.el.setAttribute('data-rx-requests', String(this.requests));
    var controller = window.AbortController ? new AbortController() : null;
    this.controller = controller;
    var timeout = setTimeout(function () { if (controller) controller.abort(); }, PANEL_TIMEOUT_MS);
    var headers = { 'X-RendUX-Panel': this.el.id || '', 'Accept': 'text/html, application/json' };
    var slot = this.el.getAttribute('data-rx-slot');
    if (slot) headers['X-RendUX-Slot'] = slot;
    fetch(this.url, { headers: headers, credentials: 'same-origin', signal: controller ? controller.signal : undefined })
      .then(function (resp) {
        return resp.text().then(function (text) {
          var state = resp.headers.get('X-RendUX-State');
          if (!state) state = resp.ok ? 'ok' : 'http-error';
          self.apply(state, text, resp.headers.get('X-RendUX-Updated-At'), resp.status);
        });
      })
      .catch(function () { self.apply('network-error', '', null, 0); })
      .then(function () {
        clearTimeout(timeout);
        self.inflight = false;
        self.controller = null;
        self.schedule();
      });
  };

  Panel.prototype.setBody = function (html) {
    this.body.innerHTML = html;
    if (window.htmx && window.htmx.process) window.htmx.process(this.body);
    initIn(this.body);
  };

  Panel.prototype.apply = function (state, html, updatedAt, httpStatus) {
    var el = this.el;
    el.removeAttribute('aria-busy');
    this.status.textContent = '';
    if (el.hasAttribute('data-rx-slot')) {
      // Header status slot (R-10): the server renders a compact summary for
      // every state; only transport failures are drawn here.
      if (state === 'network-error' || state === 'http-error') {
        this.body.textContent = '';
        this.body.appendChild(summaryPill('Status unavailable', 'error'));
        el.setAttribute('data-rx-state', 'error');
      } else {
        this.setBody(html);
        el.setAttribute('data-rx-state', state);
      }
      return;
    }
    if (state === 'ok' || state === 'empty') {
      this.setBody(html);
      this.body.classList.remove('rx-panel-dim');
      this.failures = 0;
      this.hasGood = true;
      this.lastGood = updatedAt || new Date().toISOString();
      el.setAttribute('data-rx-state', state);
      return;
    }
    if (state === 'stale') {
      if (html && html.trim()) { this.setBody(html); this.hasGood = true; }
      this.body.classList.remove('rx-panel-dim');
      this.lastGood = updatedAt || this.lastGood;
      if (this.lastGood) this.status.appendChild(ageLabel(this.lastGood));
      el.setAttribute('data-rx-state', 'stale');
      return;
    }
    // error: rendered envelope (state=error), HTTP error or network failure
    this.failures += 1;
    if (state === 'error' && html && html.trim()) {
      this.status.innerHTML = html;
      var fb = this.status.querySelector('[data-rx-source-fallback] .alert-title');
      if (fb) fb.textContent = "Can't reach " + panelSource(el);
    } else {
      var msg = state === 'network-error' ? 'No answer from the server.' : 'The server answered ' + httpStatus + '.';
      this.status.appendChild(errorAlert(panelSource(el), msg));
    }
    if (this.hasGood) {
      this.body.classList.add('rx-panel-dim');
    } else {
      this.body.textContent = '';
    }
    if (this.staleAfter && this.failures >= this.staleAfter && this.lastGood) {
      this.status.appendChild(ageLabel(this.lastGood));
      el.setAttribute('data-rx-state', 'stale');
    } else {
      el.setAttribute('data-rx-state', 'error');
    }
  };

  var panels = [];
  RX.panels = {
    all: function () { return panels; },
    /** Refresh panels inside root that missed a tick while hidden. */
    wake: function (root) {
      panels.forEach(function (p) {
        if (!root || root.contains(p.el)) p.wake();
      });
    },
    refresh: function (id) {
      panels.forEach(function (p) { if (p.el.id === id) p.load(); });
    }
  };

  RX.component('[data-rx-panel]', function (el) {
    if (!el.querySelector('[data-rx-panel-body]')) return;
    var p = new Panel(el);
    panels.push(p);
    el.rxPanel = p;
    if (p.active()) p.load(); else p.pending = true;
  });

  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'visible') RX.panels.wake();
  });

  // ── refreshing image (R-2) ─────────────────────────────────────────────
  //
  // <figure data-rx-media data-rx-src="/img" data-rx-every="10000">
  // Loads the next frame off-screen and swaps the <img> only once it has
  // loaded (no flicker). A failed load keeps the last frame and shows the
  // stale mark. Nothing is requested while the image or the page is hidden;
  // a missed refresh runs when it becomes visible again.

  var mediaItems = [];

  function Media(el) {
    var self = this;
    this.el = el;
    this.src = el.getAttribute('data-rx-src');
    this.every = parseInt(el.getAttribute('data-rx-every'), 10) || 0;
    this.stale = el.querySelector('[data-rx-media-stale]');
    this.due = false;
    this.requests = 0;
    var img = this.img();
    if (img) img.addEventListener('error', function () { self.markStale(true); }, { once: true });
    this.schedule();
  }

  Media.prototype.img = function () { return this.el.querySelector('[data-rx-media-img]'); };
  Media.prototype.active = function () {
    return document.visibilityState !== 'hidden' && !panelHidden(this.el) && this.el.isConnected;
  };
  Media.prototype.markStale = function (on) {
    if (this.stale) this.stale.hidden = !on;
    this.el.classList.toggle('is-stale', !!on);
  };
  Media.prototype.schedule = function () {
    var self = this;
    clearTimeout(this.timer);
    if (!this.every) return;
    this.timer = setTimeout(function () { self.tick(); }, this.every);
  };
  Media.prototype.tick = function () {
    if (!this.el.isConnected) return;
    if (!this.active()) { this.due = true; return; }
    this.due = false;
    this.load();
    this.schedule();
  };
  Media.prototype.wake = function () {
    if (this.due && this.active()) { this.due = false; this.load(); this.schedule(); }
  };
  Media.prototype.load = function () {
    var self = this;
    var current = this.img();
    if (!current) return;
    var sep = this.src.indexOf('?') === -1 ? '?' : '&';
    var next = new Image();
    for (var i = 0; i < current.attributes.length; i++) {
      var a = current.attributes[i];
      if (a.name !== 'src') next.setAttribute(a.name, a.value);
    }
    this.requests++;
    this.el.setAttribute('data-rx-requests', String(this.requests));
    next.onload = function () {
      if (!current.isConnected) return;
      current.replaceWith(next);
      self.markStale(false);
    };
    next.onerror = function () { self.markStale(true); };
    next.src = this.src + sep + '_rx=' + Date.now();
  };

  RX.component('[data-rx-media]', function (el) {
    if (!el.getAttribute('data-rx-src')) return;
    mediaItems.push(new Media(el));
  });

  RX.media = {
    all: function () {
      mediaItems = mediaItems.filter(function (m) { return m.el.isConnected; });
      return mediaItems.slice();
    },
    wake: function () { RX.media.all().forEach(function (m) { m.wake(); }); },
  };

  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'visible') RX.media.wake();
  });

  // ── tabs as page sections (R-7) ────────────────────────────────────────
  //
  // Server renders every section and marks the inactive ones hidden, chosen
  // from ?<param>=<id> (deep link), else the overview section. Here: clicks
  // push history, Back/Forward re-apply the URL, the last tab is remembered
  // when data-rx-remember="true", and panels in a newly shown tab wake.

  RX.component('[data-rx-page-tabs]', function (root) {
    var param = root.getAttribute('data-rx-param') || 'tab';
    var fallback = root.getAttribute('data-rx-default');
    var remember = root.getAttribute('data-rx-remember') === 'true';
    var key = 'rx-tab:' + location.pathname + ':' + param;
    var tabs = Array.prototype.slice.call(root.querySelectorAll('[data-rx-tab]'));
    var ids = tabs.map(function (t) { return t.getAttribute('data-rx-tab'); });

    function fromUrl() {
      try { return new URL(location.href).searchParams.get(param); } catch (e) { return null; }
    }

    function urlFor(id) {
      var u = new URL(location.href);
      u.searchParams.set(param, id);
      return u.pathname + u.search + u.hash;
    }

    function show(id, how, focus) {
      if (ids.indexOf(id) === -1) id = fallback;
      tabs.forEach(function (t) {
        var on = t.getAttribute('data-rx-tab') === id;
        t.classList.toggle('active', on);
        t.setAttribute('aria-selected', on ? 'true' : 'false');
        t.setAttribute('tabindex', on ? '0' : '-1');
        if (on && focus) t.focus();
      });
      var shown = null;
      root.querySelectorAll('[data-rx-tabpanel]').forEach(function (p) {
        var on = p.getAttribute('data-rx-tabpanel') === id;
        p.hidden = !on;
        if (on) shown = p;
      });
      root.setAttribute('data-rx-active', id);
      if (remember) RX.storage.set(key, id);
      if (how === 'push' && fromUrl() !== id) history.pushState({ rxTab: id }, '', urlFor(id));
      if (shown && RX.panels) RX.panels.wake(shown);
      if (shown && RX.media) RX.media.wake();
    }

    root.addEventListener('click', function (e) {
      var t = e.target instanceof Element ? e.target.closest('[data-rx-tab]') : null;
      if (!t || e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
      e.preventDefault();
      show(t.getAttribute('data-rx-tab'), 'push');
    });

    root.addEventListener('keydown', function (e) {
      var t = e.target instanceof Element ? e.target.closest('[data-rx-tab]') : null;
      if (!t) return;
      var i = tabs.indexOf(t), n = -1;
      if (e.key === 'ArrowRight') n = (i + 1) % tabs.length;
      else if (e.key === 'ArrowLeft') n = (i - 1 + tabs.length) % tabs.length;
      else if (e.key === 'Home') n = 0;
      else if (e.key === 'End') n = tabs.length - 1;
      if (n === -1) return;
      e.preventDefault();
      show(ids[n], 'push', true);
    });

    window.addEventListener('popstate', function () {
      if (!document.documentElement.contains(root)) return;
      show(fromUrl() || fallback, 'none');
    });

    // Initial: a deep link wins; otherwise the remembered tab.
    var initial = fromUrl();
    if (!initial && remember) initial = RX.storage.get(key, null);
    if (initial && ids.indexOf(initial) !== -1 && initial !== root.querySelector('[data-rx-tab].active').getAttribute('data-rx-tab')) {
      show(initial, 'none');
    } else {
      root.setAttribute('data-rx-active', (root.querySelector('[data-rx-tab].active') || tabs[0]).getAttribute('data-rx-tab'));
    }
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
