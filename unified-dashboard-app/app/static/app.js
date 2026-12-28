/**
 * Unified Dashboard — dashboard page logic (section-aware, COAP UI Kit v1.4).
 * Upload, uploaded files, category KPIs, findings advanced grid
 * (sort + filter in column headers), bulk edit, Excel export, AI analysis.
 *
 * `window.API_BASE` (e.g. "/api/audit") and `window.SECTION_BASE` (e.g. "/audit")
 * are injected by the server. Shared helpers (showToast, confirmDialog,
 * escapeHtml, formatDateTime, statusPill, severityPill) come from shell.js.
 */

const API = window.API_BASE || '';
const SECTION_BASE = window.SECTION_BASE || '';
// Optional per-page settings; the defaults are the PDF dashboards.
const KPI_FIELD = window.KPI_FIELD || 'category';
const FILE_LABEL = window.FILE_LABEL || 'PDF';
const UPLOAD_HINT = window.UPLOAD_HINT || 'Upload a PDF report';

let currentUploadId = null;  // null = all uploads

const dropZone = document.getElementById('drop-zone');
const fileInput = document.getElementById('file-input');
const uploadProgress = document.getElementById('upload-progress');
const progressFill = document.getElementById('progress-fill');
const uploadStatus = document.getElementById('upload-status');
const uploadsContainer = document.getElementById('uploads-container');
const findingsBody = document.getElementById('findings-body');
const totalCount = document.getElementById('total-count');
const tableTitle = document.getElementById('table-title');

// ─── Column config ──────────────────────────────────────────────────
// `type: 'date'` columns show a formatted date and sort by time; 'ref' sorts 4.2 before 4.10.
const COLUMNS = [
    { key: 'finding_ref',           label: 'ID',                          type: 'ref' },
    { key: 'vendor',                label: 'Vendor' },
    { key: 'domain',                label: 'Domain' },
    { key: 'category',              label: 'Category' },
    { key: 'lcs_recommendation',    label: 'Subject' },
    { key: 'severity',              label: 'Severity' },
    { key: 'task_description',      label: 'Description of the Task' },
    { key: 'vendor_recommendation', label: 'Vendor Recommendation' },
    { key: 'verification_cli',      label: 'Suggested Verification CLI' },
    { key: 'total_nodes_impacted',  label: 'Total Nodes' },
    { key: 'percentage_progress',   label: 'Progress' },
    { key: 'percent_complete',      label: '% Complete' },
    { key: 'status',                label: 'Status' },
    { key: 'delivered_on',          label: 'Delivered On' },
    { key: 'completion_date',       label: 'Completetion Date' },
    { key: 'pending_with',          label: 'Pending with' },
    { key: 'comment',               label: 'Comment' },
    { key: 'uploaded_at',           label: 'Upload Date',   type: 'date' },
    { key: 'last_modified',         label: 'Last Modified', type: 'date' },
    { key: 'owner',                 label: 'Owner' },
];

// Dropdown filters (distinct values); the rest are "contains" text filters.
const SELECT_FILTERS = new Set(['vendor', 'domain', 'category', 'severity', 'status']);
let allFindings = [];
let currentFiltered = [];
const filterState = {};
const sortState = { key: null, dir: 1 };

function cellText(f, col) {
    const v = f[col.key];
    if (col.type === 'date') return v ? formatDateTime(v) : '';
    return (v ?? '').toString();
}

// ─── Init ───────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
    loadUploads();
    loadFindings();
    if (dropZone) setupDropZone();

    document.getElementById('btn-show-all').addEventListener('click', () => {
        currentUploadId = null;
        setActiveUpload(null);
        tableTitle.textContent = 'All findings';
        loadFindings();
    });
    document.getElementById('btn-export').addEventListener('click', exportExcel);
    document.getElementById('btn-ai')?.addEventListener('click', startAiAnalysis);
    document.getElementById('btn-clear-filters').addEventListener('click', clearFilters);

    // Row click → details page (not on checkbox / actions)
    findingsBody.addEventListener('click', (e) => {
        if (e.target.closest('.col-check, .col-actions')) return;
        const tr = e.target.closest('tr[data-id]');
        if (tr) window.location.href = `${SECTION_BASE}/edit/${tr.dataset.id}`;
    });
    findingsBody.addEventListener('keydown', (e) => {
        if (e.key !== 'Enter' || e.target.closest('.col-check, .col-actions')) return;
        const tr = e.target.closest('tr[data-id]');
        if (tr) window.location.href = `${SECTION_BASE}/edit/${tr.dataset.id}`;
    });
});

// ─── Upload ─────────────────────────────────────────────────────────
function setupDropZone() {
    dropZone.addEventListener('click', () => fileInput.click());
    dropZone.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); fileInput.click(); }
    });
    fileInput.addEventListener('change', (e) => {
        if (e.target.files.length) uploadFile(e.target.files[0]);
    });
    dropZone.addEventListener('dragover', (e) => { e.preventDefault(); dropZone.classList.add('drag-over'); });
    dropZone.addEventListener('dragleave', () => dropZone.classList.remove('drag-over'));
    dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('drag-over');
        const file = e.dataTransfer.files[0];
        if (file && file.name.toLowerCase().endsWith('.pdf')) uploadFile(file);
        else showToast('Please drop a PDF file.', 'error');
    });
}

async function uploadFile(file) {
    uploadProgress.hidden = false;
    progressFill.style.width = '35%';
    uploadStatus.textContent = `Parsing ${file.name}…`;
    dropZone.setAttribute('aria-disabled', 'true');

    const formData = new FormData();
    formData.append('file', file);
    try {
        const res = await fetch(`${API}/upload`, { method: 'POST', body: formData });
        if (!res.ok) {
            const err = await res.json().catch(() => ({}));
            throw new Error(err.detail || 'Upload failed');
        }
        const data = await res.json();
        progressFill.style.width = '100%';
        uploadStatus.textContent = `✓ ${data.finding_count} findings parsed. AI analysis runs in the background.`;
        showToast(`Uploaded ${file.name}: ${data.finding_count} findings`, 'success');

        await loadUploads();
        currentUploadId = data.id;
        setActiveUpload(data.id);
        tableTitle.textContent = file.name;
        await loadFindings();
    } catch (err) {
        progressFill.style.width = '0%';
        uploadStatus.textContent = `✕ ${err.message}`;
        showToast(err.message, 'error');
    }
    fileInput.value = '';
    dropZone.removeAttribute('aria-disabled');
    setTimeout(() => { uploadProgress.hidden = true; }, 5000);
}

// ─── Uploaded files ─────────────────────────────────────────────────
async function loadUploads() {
    try {
        const res = await fetch(`${API}/uploads`);
        const uploads = await res.json();
        if (!uploads.length) {
            uploadsContainer.innerHTML = `<tr><td colspan="4"><div class="empty">No files yet. ${UPLOAD_HINT} to start.</div></td></tr>`;
            return;
        }
        uploadsContainer.innerHTML = uploads.map(u => `
            <tr data-id="${u.id}" class="${currentUploadId === u.id ? 'active' : ''}">
                <td><button class="ops-row-button file-name" type="button" title="${escapeHtml(u.filename)}"
                        onclick="selectUpload(${u.id}, this.title)">${escapeHtml(u.filename)}</button></td>
                <td>${u.finding_count}</td>
                <td class="muted">${formatDateTime(u.uploaded_at)}</td>
                <td style="text-align:right">
                    ${u.has_file ? `<a class="btn sm ghost" href="${API}/uploads/${u.id}/file" aria-label="Download ${FILE_LABEL} ${escapeHtml(u.filename)}">⤓ ${FILE_LABEL}</a>` : ''}
                    <button class="btn sm ghost error" type="button" onclick="deleteUpload(${u.id})"
                            aria-label="Delete ${escapeHtml(u.filename)}">✕ Delete</button>
                </td>
            </tr>`).join('');
    } catch (err) {
        uploadsContainer.innerHTML = '<tr><td colspan="4"><div class="alert error">✕ Could not load uploads.</div></td></tr>';
    }
}

function selectUpload(id, filename) {
    currentUploadId = id;
    setActiveUpload(id);
    tableTitle.textContent = filename;
    loadFindings();
}

function setActiveUpload(id) {
    uploadsContainer.querySelectorAll('tr[data-id]').forEach(tr => {
        tr.classList.toggle('active', parseInt(tr.dataset.id) === id);
    });
}

async function deleteUpload(id) {
    const ok = await confirmDialog({
        title: 'Delete this upload?',
        message: 'The file and all its findings, nodes and command history will be removed. This cannot be undone.',
        confirmText: 'Delete upload', danger: true,
    });
    if (!ok) return;
    try {
        const res = await fetch(`${API}/uploads/${id}`, { method: 'DELETE' });
        if (!res.ok) throw new Error();
        showToast('Upload deleted', 'success');
        if (currentUploadId === id) {
            currentUploadId = null;
            tableTitle.textContent = 'All findings';
        }
        await loadUploads();
        await loadFindings();
    } catch (err) {
        showToast('Failed to delete upload', 'error');
    }
}

// ─── Findings ───────────────────────────────────────────────────────
async function loadFindings() {
    try {
        let url = `${API}/findings`;
        if (currentUploadId !== null) url += `?upload_id=${currentUploadId}`;
        const res = await fetch(url);
        if (!res.ok) throw new Error();
        allFindings = await res.json();
        buildHeaderRow();
        applyFilters();
    } catch (err) {
        findingsBody.innerHTML = `<tr><td colspan="${COLUMNS.length + 3}"><div class="alert error">✕ Could not load findings. Refresh the page to try again.</div></td></tr>`;
    }
}

// Header: sort button + labeled filter control in each column heading.
function buildHeaderRow() {
    const tr = document.querySelector('#findings-table thead tr.head-row');
    tr.innerHTML = `
        <th class="col-check"><input type="checkbox" id="select-all" aria-label="Select all rows" onclick="toggleSelectAll(this)"></th>
        <th class="col-num">#</th>
        ${COLUMNS.map(c => `
            <th data-key="${c.key}" aria-sort="none">
                <button class="ag-sort" type="button">${escapeHtml(c.label)}<span aria-hidden="true">↕</span></button>
                ${SELECT_FILTERS.has(c.key)
                    ? `<select class="ag-filter" aria-label="Filter ${escapeHtml(c.label)}"><option value="">All</option></select>`
                    : `<input class="ag-filter" type="search" placeholder="Contains…" aria-label="Filter ${escapeHtml(c.label)}">`}
            </th>`).join('')}
        <th class="col-actions">Actions</th>`;

    tr.querySelectorAll('th[data-key]').forEach(th => {
        const key = th.dataset.key;
        const col = COLUMNS.find(c => c.key === key);
        th.querySelector('.ag-sort').addEventListener('click', () => {
            sortState.dir = sortState.key === key ? -sortState.dir : 1;
            sortState.key = key;
            applyFilters();
        });
        const ctl = th.querySelector('.ag-filter');
        if (ctl.tagName === 'SELECT') {
            [...new Set(allFindings.map(f => cellText(f, col).trim()).filter(Boolean))].sort()
                .forEach(v => ctl.add(new Option(v, v)));
            ctl.addEventListener('change', () => { filterState[key] = ctl.value; applyFilters(); });
        } else {
            ctl.addEventListener('input', () => { filterState[key] = ctl.value; applyFilters(); });
        }
        ctl.value = filterState[key] || '';
    });
}

function updateSortIndicators() {
    document.querySelectorAll('#findings-table th[data-key]').forEach(th => {
        const active = th.dataset.key === sortState.key;
        th.setAttribute('aria-sort', active ? (sortState.dir > 0 ? 'ascending' : 'descending') : 'none');
        th.querySelector('.ag-sort span').textContent = active ? (sortState.dir > 0 ? '↑' : '↓') : '↕';
    });
}

function sortRows(rows) {
    if (!sortState.key) return rows;
    const col = COLUMNS.find(c => c.key === sortState.key);
    const val = f => {
        const v = f[col.key];
        if (col.type === 'date') return v ? toDate(v).getTime() : null;
        if (col.type === 'ref') return v ? v.split('.').map(p => p.padStart(5, '0')).join('.') : '';
        const n = parseFloat((v ?? '').toString().replace('%', ''));
        return !isNaN(n) && /^[\d.\s%]+$/.test((v ?? '').toString()) ? n : (v ?? '').toString().toLowerCase();
    };
    return [...rows].sort((a, b) => {
        const x = val(a), y = val(b);
        if (x === null || x === '') return (y === null || y === '') ? 0 : 1;   // empty last
        if (y === null || y === '') return -1;
        return (x < y ? -1 : x > y ? 1 : 0) * sortState.dir;
    });
}

function applyFilters() {
    currentFiltered = sortRows(allFindings.filter(f =>
        COLUMNS.every(col => {
            const fv = (filterState[col.key] || '').trim().toLowerCase();
            if (!fv) return true;
            const cell = cellText(f, col).toLowerCase();
            return SELECT_FILTERS.has(col.key) ? cell === fv : cell.includes(fv);
        })
    ));
    updateSortIndicators();
    const total = allFindings.length, shown = currentFiltered.length;
    totalCount.textContent = shown === total
        ? `${total} finding${total !== 1 ? 's' : ''}`
        : `${shown} of ${total} findings`;
    renderSectionProgress(currentFiltered);
    renderRows(currentFiltered);
}

function clearFilters() {
    Object.keys(filterState).forEach(k => delete filterState[k]);
    document.querySelectorAll('#findings-table .ag-filter').forEach(c => { c.value = ''; });
    applyFilters();
}

// ─── Completion per category (KPI cards) ────────────────────────────
function renderSectionProgress(findings) {
    const box = document.getElementById('section-progress');
    const sections = new Map();   // category -> { sum, count, done }
    findings.forEach(f => {
        const name = (f[KPI_FIELD] || '').trim();
        if (!name) return;
        const pct = parseFloat((f.percent_complete || '').replace('%', ''));
        const s = sections.get(name) || { sum: 0, count: 0, done: 0 };
        s.sum += isNaN(pct) ? 0 : pct;
        s.count += 1;
        if (f.status === 'Completed') s.done += 1;
        sections.set(name, s);
    });
    box.innerHTML = [...sections.entries()].map(([name, s]) => {
        const pct = Math.round(s.sum / s.count);
        return `
            <section class="card span3 kpi-card">
                <div class="eyebrow" title="${escapeHtml(name)}">${escapeHtml(name)}</div>
                <div class="metric">${pct}%</div>
                <div class="progress" role="progressbar" aria-label="${escapeHtml(name)} completion"
                     aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"><span style="width:${pct}%"></span></div>
                <small>${s.done} of ${s.count} finding${s.count !== 1 ? 's' : ''} completed · average % complete</small>
            </section>`;
    }).join('');
}

function renderRows(findings) {
    if (!findings.length) {
        const msg = allFindings.length
            ? 'No findings match the current filters. Clear filters to see all.'
            : `No findings yet. ${UPLOAD_HINT} to see findings here.`;
        findingsBody.innerHTML = `<tr><td colspan="${COLUMNS.length + 3}"><div class="empty">${msg}</div></td></tr>`;
        clearSelection();
        return;
    }

    findingsBody.innerHTML = findings.map((f, i) => {
        const cells = COLUMNS.map(col => {
            const val = cellText(f, col);
            let display;
            if (col.key === 'severity') display = severityPill(val);
            else if (col.key === 'status') display = statusPill(val);
            else display = escapeHtml(val);
            return `<td data-field="${col.key}" title="${escapeHtml(val)}">${display}</td>`;
        }).join('');

        return `<tr data-id="${f.id}" tabindex="0" aria-label="Open finding ${escapeHtml(f.finding_ref || f.id)}">
            <td class="col-check"><input type="checkbox" class="row-check" value="${f.id}" aria-label="Select finding ${escapeHtml(f.finding_ref || f.id)}" onclick="updateBulkBar()"></td>
            <td class="col-num">${i + 1}</td>
            ${cells}
            <td class="col-actions">
                <a href="${SECTION_BASE}/nodes/${f.id}" class="btn sm ghost">Nodes</a>
                <button class="btn sm ghost error" type="button" onclick="deleteFinding(${f.id})"
                        aria-label="Delete finding ${escapeHtml(f.finding_ref || f.id)}">✕</button>
            </td>
        </tr>`;
    }).join('');
    clearSelection();
}

// ─── Excel export (exactly what is on screen) ───────────────────────
async function exportExcel() {
    if (!currentFiltered.length) { showToast('Nothing to export', 'warning'); return; }
    const btn = document.getElementById('btn-export');
    const original = btn.textContent;
    btn.disabled = true;
    btn.textContent = 'Exporting…';
    try {
        const body = { ids: currentFiltered.map(f => f.id) };
        if (currentUploadId !== null) body.upload_id = currentUploadId;
        const res = await fetch(`${API}/export`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        });
        if (!res.ok) throw new Error();
        const blob = await res.blob();
        const stamp = new Date().toISOString().slice(0, 10);
        const section = (SECTION_BASE.replace(/\//g, '') || 'report');
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${section}_findings_${stamp}.xlsx`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
        showToast(`Exported ${currentFiltered.length} findings`, 'success');
    } catch (err) {
        showToast('Failed to export Excel', 'error');
    } finally {
        btn.disabled = false;
        btn.textContent = original;
    }
}

// ─── Delete finding ─────────────────────────────────────────────────
async function deleteFinding(id) {
    const ok = await confirmDialog({
        title: 'Delete this finding?',
        message: 'The finding, its nodes and command history will be removed. This cannot be undone.',
        confirmText: 'Delete finding', danger: true,
    });
    if (!ok) return;
    try {
        const res = await fetch(`${API}/findings/${id}`, { method: 'DELETE' });
        if (!res.ok) throw new Error();
        showToast('Finding deleted', 'success');
        await loadFindings();
        await loadUploads();
    } catch (err) {
        showToast('Failed to delete finding', 'error');
    }
}

// ─── Bulk edit ──────────────────────────────────────────────────────
function getSelectedIds() {
    return [...document.querySelectorAll('.row-check:checked')].map(cb => parseInt(cb.value));
}

function toggleSelectAll(master) {
    document.querySelectorAll('.row-check').forEach(cb => { cb.checked = master.checked; });
    updateBulkBar();
}

function updateBulkBar() {
    const selected = getSelectedIds();
    document.getElementById('bulk-edit-bar').hidden = selected.length === 0;
    document.getElementById('bulk-selected-count').textContent = `${selected.length} selected`;
    const all = document.querySelectorAll('.row-check');
    const selectAll = document.getElementById('select-all');
    if (selectAll) selectAll.checked = all.length > 0 && selected.length === all.length;
}

async function applyBulkEdit() {
    const ids = getSelectedIds();
    const field = document.getElementById('bulk-field').value;
    const value = document.getElementById('bulk-value').value.trim();
    if (!ids.length) { showToast('No rows selected', 'warning'); return; }
    if (!field) { showToast('Choose a column first', 'warning'); return; }

    let ok = 0;
    for (const id of ids) {
        try {
            const res = await fetch(`${API}/findings/${id}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ [field]: value }),
            });
            if (res.ok) ok++;
        } catch (err) { /* counted as failed */ }
    }
    showToast(`Updated ${ok} of ${ids.length} rows`, ok === ids.length ? 'success' : 'warning');
    clearSelection();
    await loadFindings();
}

function clearSelection() {
    document.querySelectorAll('.row-check').forEach(cb => { cb.checked = false; });
    const selectAll = document.getElementById('select-all');
    if (selectAll) selectAll.checked = false;
    document.getElementById('bulk-edit-bar').hidden = true;
    document.getElementById('bulk-field').value = '';
    document.getElementById('bulk-value').value = '';
}

// ─── AI analysis (background on the server) ─────────────────────────
async function startAiAnalysis() {
    const btn = document.getElementById('btn-ai');
    btn.disabled = true;
    const qs = currentUploadId ? `?upload_id=${currentUploadId}` : '';
    try {
        const res = await fetch(`${API}/enrich${qs}`, { method: 'POST' });
        const data = await res.json();
        showToast(data.detail || 'AI analysis started. Refresh later to see results.', 'info');
    } catch (err) {
        showToast('Could not start AI analysis.', 'error');
    } finally {
        setTimeout(() => { btn.disabled = false; }, 3000);
    }
}
