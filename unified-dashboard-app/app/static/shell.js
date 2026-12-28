/**
 * COAP shell behavior shared by every page: theme toggle, mobile menu,
 * toasts, confirm dialog and small formatting helpers.
 * The theme is applied in each page's <head> (before paint) from localStorage.
 */

// ─── Theme + menu ───────────────────────────────────────────────────
function themeLabel() {
    return document.documentElement.dataset.theme === 'dark' ? '☀ Light' : '☾ Dark';
}

document.addEventListener('DOMContentLoaded', () => {
    const themeBtn = document.getElementById('theme-toggle');
    if (themeBtn) {
        themeBtn.textContent = themeLabel();
        themeBtn.addEventListener('click', () => {
            const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
            document.documentElement.dataset.theme = next;
            localStorage.setItem('coap-theme', next);
            themeBtn.textContent = themeLabel();
        });
    }
    // Menu: on desktop collapse/expand (remembered); on mobile open/close over the page.
    const menuBtn = document.getElementById('menu-toggle');
    if (menuBtn) {
        const html = document.documentElement;
        const sidebar = document.getElementById('sidebar');
        const isMobile = () => window.matchMedia('(max-width:760px)').matches;
        const sync = () => {
            const open = isMobile() ? sidebar.classList.contains('open') : !html.classList.contains('nav-collapsed');
            menuBtn.setAttribute('aria-expanded', open);
            menuBtn.setAttribute('aria-label', open ? 'Hide menu' : 'Show menu');
            menuBtn.title = open ? 'Hide menu' : 'Show menu';
            menuBtn.textContent = open ? '‹' : '›';
        };
        menuBtn.addEventListener('click', () => {
            if (isMobile()) {
                sidebar.classList.toggle('open');
            } else {
                const collapsed = html.classList.toggle('nav-collapsed');
                localStorage.setItem('coap-nav', collapsed ? 'collapsed' : 'open');
            }
            sync();
        });
        window.addEventListener('resize', sync);
        sync();
    }
});

// ─── Toasts (text + icon, not color alone) ──────────────────────────
const TOAST_ICONS = { success: '✓', error: '✕', warning: '!', info: 'i' };

function showToast(message, type = 'info') {
    let stack = document.getElementById('toast-stack');
    if (!stack) {
        stack = document.createElement('div');
        stack.id = 'toast-stack';
        stack.setAttribute('role', 'status');
        stack.setAttribute('aria-live', 'polite');
        document.body.appendChild(stack);
    }
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    const icon = document.createElement('span');
    icon.className = `toast-icon ${type === 'error' ? 'error' : type}`;
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = TOAST_ICONS[type] || 'i';
    const text = document.createElement('span');
    text.textContent = message;
    toast.append(icon, text);
    stack.appendChild(toast);
    setTimeout(() => toast.remove(), type === 'error' ? 6000 : 3500);
}

// ─── Confirm dialog: title, consequence, cancel + confirm ───────────
function confirmDialog({ title, message, confirmText = 'Confirm', danger = false }) {
    return new Promise(resolve => {
        const trigger = document.activeElement;
        const dlg = document.createElement('dialog');
        dlg.setAttribute('aria-labelledby', 'dlg-title');
        dlg.innerHTML = `
            <h2 id="dlg-title"></h2>
            <p class="muted" style="white-space:pre-wrap;overflow-wrap:anywhere"></p>
            <div class="row" style="justify-content:flex-end">
                <button class="btn" value="cancel" type="button">Cancel</button>
                <button class="btn ${danger ? 'danger' : 'primary'}" value="ok" type="button"></button>
            </div>`;
        dlg.querySelector('h2').textContent = title;
        dlg.querySelector('p').textContent = message;
        const [cancelBtn, okBtn] = dlg.querySelectorAll('button');
        okBtn.textContent = confirmText;
        const close = (ok) => { dlg.close(); dlg.remove(); if (trigger) trigger.focus(); resolve(ok); };
        cancelBtn.addEventListener('click', () => close(false));
        okBtn.addEventListener('click', () => close(true));
        dlg.addEventListener('cancel', (e) => { e.preventDefault(); close(false); });  // Escape
        document.body.appendChild(dlg);
        dlg.showModal();
        cancelBtn.focus();
    });
}

// ─── Helpers ────────────────────────────────────────────────────────
function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    const div = document.createElement('div');
    div.textContent = String(str);
    return div.innerHTML;
}

// Server times are UTC without a zone marker; show them in local time.
function toDate(v) {
    return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(v) ? v : `${v}Z`);
}

function formatDateTime(v) {
    if (!v) return '';
    const d = toDate(v);
    if (isNaN(d)) return '';
    const pad = n => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

// Semantic pills: label text always shown, color only supports it.
function statusPill(s) {
    s = s || 'Pending';
    const map = { 'Completed': ['success', '✓'], 'In Progress': ['info', '◐'], 'Pending': ['neutral', '○'] };
    const [cls, icon] = map[s] || ['neutral', '○'];
    return `<span class="ops-pill ${cls}"><span aria-hidden="true">${icon}</span>${escapeHtml(s)}</span>`;
}

function severityPill(s) {
    if (!s) return '<span class="muted">—</span>';
    const k = s.toLowerCase();
    const cls = k.includes('critical') ? 'error' : k.includes('major') ? 'warning' : k.includes('medium') ? 'info' : 'neutral';
    return `<span class="ops-pill ${cls}">${escapeHtml(s)}</span>`;
}
