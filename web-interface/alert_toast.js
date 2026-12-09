// web-interface/alert_toast.js

document.addEventListener("DOMContentLoaded", function () {
  // Inject Toast Container CSS
  const style = document.createElement('style');
  style.innerHTML = `
    #toast-container {
      position: fixed;
      top: 20px;
      right: 20px;
      z-index: 9999;
      display: flex;
      flex-direction: column;
      gap: 10px;
      max-width: 380px;
    }
    .vishing-toast {
      background: #1e1e2d;
      color: #ffffff;
      border-left: 5px solid #ff4d4d;
      padding: 16px;
      border-radius: 8px;
      box-shadow: 0 4px 12px rgba(0,0,0,0.3);
      font-family: Arial, sans-serif;
      animation: slideIn 0.3s forwards;
    }
    .vishing-toast-header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-weight: bold;
      color: #ff4d4d;
      font-size: 14px;
      margin-bottom: 6px;
    }
    .vishing-toast-body {
      font-size: 13px;
      color: #d1d5db;
      line-height: 1.4;
    }
    .vishing-toast-btn {
      margin-top: 10px;
      background: #ff4d4d;
      color: white;
      border: none;
      padding: 6px 12px;
      border-radius: 4px;
      cursor: pointer;
      font-weight: bold;
      font-size: 12px;
      width: 100%;
    }
    .vishing-toast-btn:hover {
      background: #e63939;
    }
    @keyframes slideIn {
      from { transform: translateX(100%); opacity: 0; }
      to { transform: translateX(0); opacity: 1; }
    }
  `;
  document.head.appendChild(style);

  // Create container element
  const container = document.createElement('div');
  container.id = 'toast-container';
  document.body.appendChild(container);

  let seenAlertIds = new Set(JSON.parse(localStorage.getItem('seenAlertIds') || '[]'));

  // Real time: live.js tells us when call_logs changed (Firestore listener on the backend, pushed
  // over Server-Sent Events); only then are the flagged calls read. Polling (at most once a minute,
  // only while visible, shared by all tabs through localStorage) runs only while that stream is down.
  const POLL_MS = 60000;
  const lastPoll = () => Number(localStorage.getItem('alertLastPoll') || 0);
  const streamUp = () => !!(window.VSLive && window.VSLive.connected);

  window.addEventListener('vs-live', e => {
    if (e.detail && e.detail.topic === 'calls') pollIfDue(true);
  });

  function pollIfDue(force) {
    if (document.visibilityState !== 'visible') return;
    if (!force && streamUp()) return;
    if (!force && Date.now() - lastPoll() < POLL_MS) return;
    localStorage.setItem('alertLastPoll', String(Date.now()));
    pollInterceptedCalls();
  }

  function pollInterceptedCalls() {
    fetch('alert-poller.php')
      .then(response => response.json())
      .then(data => {
        if (data.new_alerts && data.new_alerts.length > 0) {
          data.new_alerts.forEach(alert => {
            if (!seenAlertIds.has(alert.id)) {
              seenAlertIds.add(alert.id);
              localStorage.setItem('seenAlertIds', JSON.stringify(Array.from(seenAlertIds)));
              showToast(alert);
            }
          });
        }
      })
      .catch(err => console.error("Alert polling error:", err));
  }

  function showToast(alert) {
    const toast = document.createElement('div');
    toast.className = 'vishing-toast';
    // textContent, not innerHTML: the values come from call data.
    const add = (tag, cls, text) => {
      const el = document.createElement(tag);
      el.className = cls;
      el.textContent = text;
      toast.appendChild(el);
      return el;
    };
    add('div', 'vishing-toast-header', 'Flagged call  ' + alert.timestamp.split(' ').slice(1).join(' '));
    add('div', 'vishing-toast-body', 'User: ' + alert.userEmail);
    add('div', 'vishing-toast-body', 'Caller: ' + alert.phoneNumber);
    add('button', 'vishing-toast-btn', 'Open call').addEventListener('click', function () {
      window.location.href = 'forensics.php?id=' + encodeURIComponent(alert.id);
    });

    container.appendChild(toast);

    // Auto-dismiss toast after 10 seconds
    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transition = 'opacity 0.5s ease';
      setTimeout(() => toast.remove(), 500);
    }, 10000);
  }

  // Check every 5 s whether a poll is due (no request while live, or unless 60 s have passed).
  setInterval(() => pollIfDue(false), 5000);
  document.addEventListener('visibilitychange', () => pollIfDue(false));
  // After the Refresh button the page has just read fresh data; the poll then uses that.
  pollIfDue(new URLSearchParams(location.search).has('refresh'));
});