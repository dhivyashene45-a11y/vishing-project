// web-interface/live.js - real-time dashboard without reloading the page.
//
// Every 20 s (only while the tab is visible) changes.php asks the backend "what changed since seq X?".
// The backend keeps one Firestore listener per collection and answers from memory (no Firestore
// read). The answer says only which topics changed ("calls", "requests", "cases", "blocklist",
// "audit", "custody"). This page then fetches itself again (the normal PHP page, with all access
// checks) and swaps <main> and the sidebar in place. No long-lived request: php -S on Windows serves
// one request at a time, and an open stream made every other page wait. If the check fails, the page
// refreshes in place every 60 s until it works again.
//
// Other scripts can listen: window.addEventListener('vs-live', e => e.detail.topic ...).
(function () {
  if (!document.querySelector('main')) return;

  const FALLBACK_MS = 60000;   // refresh period while the stream is down
  const live = (window.VSLive = { connected: false, lastEvent: 0 });
  let fallback = null, debounce = null, waiting = false;

  // ---------------------------------------------------------------- status pill
  const pill = document.createElement('button');
  pill.type = 'button';
  pill.style.cssText = 'position:fixed;bottom:16px;right:16px;z-index:60;font:600 11px Inter,sans-serif;' +
    'padding:6px 10px;border-radius:999px;border:1px solid #334155;background:#0d111c;color:#94a3b8;cursor:default';
  document.body.appendChild(pill);
  function showStatus() {
    if (waiting) {
      pill.textContent = '● New data - click to show';
      pill.style.color = '#fbbf24'; pill.style.cursor = 'pointer';
    } else if (live.connected) {
      pill.textContent = '● Live';
      pill.style.color = '#34d399'; pill.style.cursor = 'default';
    } else {
      pill.textContent = '● Offline - refreshing every 60 s';
      pill.style.color = '#f87171'; pill.style.cursor = 'default';
    }
  }
  pill.addEventListener('click', () => { if (waiting) refresh(true); });

  // ---------------------------------------------------------------- in-place refresh
  /** The investigator is typing or has changed a form: do not replace the page under them. */
  function busy() {
    const a = document.activeElement;
    if (a && a.closest('main') && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)) return true;
    for (const el of document.querySelectorAll('main input, main textarea, main select')) {
      if (el.type === 'hidden' || el.type === 'submit' || el.type === 'button') continue;
      if (el.tagName === 'SELECT') {
        const opts = [...el.options];
        const start = Math.max(0, opts.findIndex(o => o.defaultSelected));   // none marked: the first
        if (!el.multiple && opts.length && el.selectedIndex !== start) return true;
        if (el.multiple && opts.some(o => o.selected !== o.defaultSelected)) return true;
      } else if (el.type === 'checkbox' || el.type === 'radio') {
        if (el.checked !== el.defaultChecked) return true;
      } else if (el.value !== el.defaultValue) return true;
    }
    return !!(window.getSelection && String(window.getSelection()).length);
  }

  function swap(oldEl, newEl) {
    if (!oldEl || !newEl) return;
    const keep = [...oldEl.querySelectorAll('[data-live-keep]')];   // one-time messages stay
    oldEl.innerHTML = newEl.innerHTML;
    const first = oldEl.querySelector('[data-live-content]') || oldEl;
    keep.reverse().forEach(k => first.prepend(k));
    // inline scripts (charts) run again on the new content
    oldEl.querySelectorAll('script').forEach(old => {
      const s = document.createElement('script');
      if (old.src) s.src = old.src; else s.textContent = old.textContent;
      old.replaceWith(s);
    });
  }

  async function refresh(force) {
    clearTimeout(debounce);
    if (document.visibilityState !== 'visible') { waiting = true; showStatus(); return; }
    if (!force && busy()) { waiting = true; showStatus(); return; }
    const url = new URL(location.href);
    url.searchParams.delete('refresh');            // the page's own data, not a forced Firestore read
    try {
      const r = await fetch(url, { credentials: 'same-origin', headers: { 'X-Live-Refresh': '1' } });
      if (r.redirected || !r.ok) { location.reload(); return; }   // logged out, or the page is gone
      const doc = new DOMParser().parseFromString(await r.text(), 'text/html');
      const y = window.scrollY;
      swap(document.querySelector('main'), doc.querySelector('main'));
      swap(document.querySelector('aside'), doc.querySelector('aside'));
      window.scrollTo(0, y);
      waiting = false;
    } catch (err) {
      console.warn('live refresh failed', err);
    }
    showStatus();
  }

  function scheduleRefresh() {
    clearTimeout(debounce);
    debounce = setTimeout(() => refresh(false), 800);   // several changes in a row: one refresh
  }

  // ---------------------------------------------------------------- 20 s check and fallback
  const CHECK_MS = 20000;
  let seq = -1, checking = false;

  function setConnected(on) {
    live.connected = on;
    if (on && fallback) { clearInterval(fallback); fallback = null; }
    if (!on && !fallback) {
      fallback = setInterval(() => {
        if (document.visibilityState === 'visible') refresh(false);
      }, FALLBACK_MS);
    }
    showStatus();
  }

  async function check() {
    if (checking || document.visibilityState !== 'visible') return;
    checking = true;
    const ctl = new AbortController();
    const timer = setTimeout(() => ctl.abort(), 8000);
    try {
      const r = await fetch('changes.php?since=' + seq, { credentials: 'same-origin', cache: 'no-store', signal: ctl.signal });
      if (r.status === 401) { location.reload(); return; }      // logged out
      if (!r.ok) throw new Error('HTTP ' + r.status);
      const d = await r.json();
      const first = seq < 0;
      seq = d.seq;
      setConnected(true);
      if (first) return;
      if (d.reset) { scheduleRefresh(); return; }
      if (d.topics.length) {
        live.lastEvent = Date.now();
        for (const topic of d.topics) window.dispatchEvent(new CustomEvent('vs-live', { detail: { topic } }));
        scheduleRefresh();
      }
    } catch (err) {
      setConnected(false);
    } finally {
      clearTimeout(timer);
      checking = false;
    }
  }

  setInterval(check, CHECK_MS);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState !== 'visible') return;
    check();
    if (waiting && !busy()) refresh(false);
  });
  document.addEventListener('focusout', () => setTimeout(() => {
    if (waiting && !busy()) refresh(false);
  }, 300));

  setConnected(false);
  check();
})();
