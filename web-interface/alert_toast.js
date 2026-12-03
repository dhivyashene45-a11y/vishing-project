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
    toast.innerHTML = `
      <div class="vishing-toast-header">
        <span>⚠️ Intercepted Spam Call</span>
        <span style="font-size:11px; color:#9ca3af;">${alert.timestamp.split(' ')[1] || ''}</span>
      </div>
      <div class="vishing-toast-body">
        <strong>User:</strong> ${alert.userEmail}<br/>
        <strong>Blocked Number:</strong> <span style="color:#f87171;">${alert.phoneNumber}</span>
      </div>
      <button class="vishing-toast-btn">Investigate Forensic Logs</button>
    `;

    toast.querySelector('.vishing-toast-btn').addEventListener('click', function () {
      // Directs investigator straight to analysis page with parameters pre-filled
      window.location.href = `analysis.php?user_email=${encodeURIComponent(alert.userEmail)}&phone=${encodeURIComponent(alert.phoneNumber)}`;
    });

    container.appendChild(toast);

    // Auto-dismiss toast after 10 seconds
    setTimeout(() => {
      toast.style.opacity = '0';
      toast.style.transition = 'opacity 0.5s ease';
      setTimeout(() => toast.remove(), 500);
    }, 10000);
  }

  // Poll every 3 seconds
  setInterval(pollInterceptedCalls, 3000);
  pollInterceptedCalls();
});