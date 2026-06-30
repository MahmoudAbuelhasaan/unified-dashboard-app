/**
 * Unified Dashboard — Frontend Logic (section-aware)
 * Upload handling, table rendering, inline editing, CRUD operations.
 *
 * `window.API_BASE` (e.g. "/api/audit") and `window.SECTION_BASE` (e.g. "/audit")
 * are injected by the server template so this file is shared across dashboards.
 */

const API = window.API_BASE || '';
const SECTION_BASE = window.SECTION_BASE || '';

// ─── State ──────────────────────────────────────────────────────────
let currentUploadId = null;  // null = show all

// ─── DOM Elements ───────────────────────────────────────────────────
const dropZone = document.getElementById('drop-zone');
const fileInput = document.getElementById('file-input');
const uploadProgress = document.getElementById('upload-progress');
const progressFill = document.getElementById('progress-fill');
const uploadStatus = document.getElementById('upload-status');
const uploadsContainer = document.getElementById('uploads-container');
const findingsBody = document.getElementById('findings-body');
const totalCount = document.getElementById('total-count');
const tableTitle = document.getElementById('table-title');
const btnShowAll = document.getElementById('btn-show-all');

// ─── Column Config ──────────────────────────────────────────────────
const COLUMNS = [
    { key: 'vendor',                label: 'Vendor',               editable: true },
    { key: 'domain',                label: 'Domain',               editable: true },
    { key: 'category',              label: 'Category',             editable: true },
    { key: 'lcs_recommendation',    label: 'LCS Recommendation',   editable: true },
    { key: 'severity',              label: 'Severity',             editable: false },
    { key: 'action_required',       label: 'Action Required',      editable: true },
    { key: 'total_nodes_impacted',  label: 'Total Nodes',          editable: true },
    { key: 'percentage_progress',   label: 'Progress',             editable: true },
    { key: 'percent_complete',      label: '% Complete',           editable: true },
    { key: 'delivered_on',          label: 'Delivered On',         editable: true },
    { key: 'completion_date',       label: 'Completetion Date',    editable: true },
    { key: 'pending_with',          label: 'Pending with',         editable: true },
    { key: 'comment',               label: 'Comment',              editable: true },
];

// Columns that filter via a dropdown of distinct values; the rest use a text
// "contains" filter.
const SELECT_FILTERS = new Set(['vendor', 'domain', 'category', 'severity', 'action_required']);
let allFindings = [];      // everything loaded for the current view
let currentFiltered = [];  // after applying column filters (what's shown / exported)
const filterState = {};    // column key -> filter value

// ─── Init ───────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
    loadUploads();
    loadFindings();
    setupDropZone();
    btnShowAll.addEventListener('click', () => {
        currentUploadId = null;
        setActiveUpload(null);
        tableTitle.textContent = 'All Findings';
        loadFindings();
    });

    document.getElementById('btn-export').addEventListener('click', exportExcel);
    window.addEventListener('resize', positionFilterRow);

    // Double-click inline editing
    findingsBody.addEventListener('dblclick', (e) => {
        const td = e.target.closest('td.editable');
        if (!td) return;
        const tr = td.closest('tr');
        if (!tr) return;
        const id = parseInt(tr.dataset.id);
        const field = td.dataset.field;
        startEdit(td, field, id);
    });
});

// ─── Upload Handling ────────────────────────────────────────────────
function setupDropZone() {
    dropZone.addEventListener('click', () => fileInput.click());
    fileInput.addEventListener('change', (e) => {
        if (e.target.files.length) uploadFile(e.target.files[0]);
    });

    dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.classList.add('drag-over');
    });
    dropZone.addEventListener('dragleave', () => {
        dropZone.classList.remove('drag-over');
    });
    dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('drag-over');
        const file = e.dataTransfer.files[0];
        if (file && file.name.toLowerCase().endsWith('.pdf')) {
            uploadFile(file);
        } else {
            showToast('Please drop a PDF file.', 'error');
        }
    });
}

async function uploadFile(file) {
    uploadProgress.classList.remove('hidden');
    progressFill.style.width = '0%';
    progressFill.classList.add('indeterminate');
    uploadStatus.textContent = `Parsing ${file.name}...`;

    const formData = new FormData();
    formData.append('file', file);

    try {
        const res = await fetch(`${API}/upload`, {
            method: 'POST',
            body: formData,
        });

        progressFill.classList.remove('indeterminate');

        if (!res.ok) {
            const err = await res.json();
            throw new Error(err.detail || 'Upload failed');
        }

        const data = await res.json();
        progressFill.style.width = '100%';
        uploadStatus.textContent = `✓ ${data.finding_count} findings parsed`;
        showToast(`Uploaded ${file.name} — ${data.finding_count} findings found`, 'success');

        // Refresh
        await loadUploads();
        currentUploadId = data.id;
        setActiveUpload(data.id);
        tableTitle.textContent = file.name;
        await loadFindings();
    } catch (err) {
        progressFill.classList.remove('indeterminate');
        progressFill.style.width = '0%';
        uploadStatus.textContent = `✗ ${err.message}`;
        showToast(err.message, 'error');
    }

    // Reset file input
    fileInput.value = '';

    // Hide progress after delay
    setTimeout(() => {
        uploadProgress.classList.add('hidden');
    }, 3000);
}

// ─── Uploads List ───────────────────────────────────────────────────
async function loadUploads() {
    try {
        const res = await fetch(`${API}/uploads`);
        const uploads = await res.json();

        if (!uploads.length) {
            uploadsContainer.innerHTML = '<p class="empty-state">No files uploaded yet</p>';
            return;
        }

        uploadsContainer.innerHTML = uploads.map(u => `
            <div class="upload-item ${currentUploadId === u.id ? 'active' : ''}"
                 data-id="${u.id}" onclick="selectUpload(${u.id}, '${escapeHtml(u.filename)}')">
                <div class="upload-item-info">
                    <div class="upload-item-name" title="${escapeHtml(u.filename)}">${escapeHtml(u.filename)}</div>
                    <div class="upload-item-meta">${u.finding_count} findings · ${formatDate(u.uploaded_at)}</div>
                </div>
                <button class="upload-item-delete" onclick="event.stopPropagation(); deleteUpload(${u.id})" title="Delete">
                    <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
                        <path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>
                    </svg>
                </button>
            </div>
        `).join('');
    } catch (err) {
        uploadsContainer.innerHTML = '<p class="empty-state">Error loading uploads</p>';
    }
}

function selectUpload(id, filename) {
    currentUploadId = id;
    setActiveUpload(id);
    tableTitle.textContent = filename;
    loadFindings();
}

function setActiveUpload(id) {
    document.querySelectorAll('.upload-item').forEach(el => {
        el.classList.toggle('active', parseInt(el.dataset.id) === id);
    });
}

async function deleteUpload(id) {
    if (!confirm('Delete this upload and all its findings?')) return;

    try {
        await fetch(`${API}/uploads/${id}`, { method: 'DELETE' });
        showToast('Upload deleted', 'info');
        if (currentUploadId === id) {
            currentUploadId = null;
            tableTitle.textContent = 'All Findings';
        }
        await loadUploads();
        await loadFindings();
    } catch (err) {
        showToast('Failed to delete upload', 'error');
    }
}

// ─── Findings Table ─────────────────────────────────────────────────
async function loadFindings() {
    try {
        let url = `${API}/findings`;
        if (currentUploadId !== null) url += `?upload_id=${currentUploadId}`;

        const res = await fetch(url);
        allFindings = await res.json();
        buildFilterRow();
        applyFilters();
    } catch (err) {
        showToast('Failed to load findings', 'error');
    }
}

// ─── Column Filtering ───────────────────────────────────────────────
function buildFilterRow() {
    const thead = document.querySelector('#findings-table thead');
    const existing = thead.querySelector('.filter-row');
    if (existing) existing.remove();

    const tr = document.createElement('tr');
    tr.className = 'filter-row';
    // Leading checkbox + row-number columns: no filter
    tr.innerHTML = '<th class="col-check"></th><th class="col-num"></th>';

    COLUMNS.forEach(col => {
        const th = document.createElement('th');
        if (SELECT_FILTERS.has(col.key)) {
            const sel = document.createElement('select');
            sel.innerHTML = '<option value="">All</option>';
            const vals = [...new Set(allFindings.map(f => (f[col.key] || '').trim()).filter(Boolean))].sort();
            vals.forEach(v => {
                const o = document.createElement('option');
                o.value = v;
                o.textContent = v;
                sel.appendChild(o);
            });
            sel.value = filterState[col.key] || '';
            sel.addEventListener('change', () => { filterState[col.key] = sel.value; applyFilters(); });
            th.appendChild(sel);
        } else {
            const inp = document.createElement('input');
            inp.type = 'text';
            inp.placeholder = 'Filter…';
            inp.value = filterState[col.key] || '';
            inp.addEventListener('input', () => { filterState[col.key] = inp.value; applyFilters(); });
            th.appendChild(inp);
        }
        tr.appendChild(th);
    });

    // Actions column: a clear-filters button
    const act = document.createElement('th');
    act.className = 'col-actions';
    const clearBtn = document.createElement('button');
    clearBtn.className = 'btn btn-ghost btn-sm';
    clearBtn.textContent = 'Clear';
    clearBtn.title = 'Clear all filters';
    clearBtn.addEventListener('click', clearFilters);
    act.appendChild(clearBtn);
    tr.appendChild(act);

    thead.appendChild(tr);
    positionFilterRow();
}

function positionFilterRow() {
    const headRow = document.querySelector('#findings-table thead tr:first-child');
    const filterRow = document.querySelector('#findings-table thead tr.filter-row');
    if (!headRow || !filterRow) return;
    const top = headRow.offsetHeight;
    filterRow.querySelectorAll('th').forEach(th => { th.style.top = `${top}px`; });
}

function applyFilters() {
    currentFiltered = allFindings.filter(f =>
        COLUMNS.every(col => {
            const fv = (filterState[col.key] || '').trim().toLowerCase();
            if (!fv) return true;
            const cell = (f[col.key] || '').toString().toLowerCase();
            return SELECT_FILTERS.has(col.key) ? cell === fv : cell.includes(fv);
        })
    );
    const total = allFindings.length;
    const shown = currentFiltered.length;
    totalCount.textContent = shown === total
        ? `${total} finding${total !== 1 ? 's' : ''}`
        : `${shown} of ${total} findings`;
    renderRows(currentFiltered);
}

function clearFilters() {
    Object.keys(filterState).forEach(k => delete filterState[k]);
    buildFilterRow();
    applyFilters();
}

function renderRows(findings) {
    if (!findings.length) {
        const msg = allFindings.length ? 'No findings match the current filters' : 'Upload a PDF to see findings here';
        findingsBody.innerHTML = `
            <tr class="empty-row">
                <td colspan="16">
                    <div class="empty-table-state">
                        <svg width="64" height="64" viewBox="0 0 64 64" fill="none">
                            <rect x="8" y="12" width="48" height="40" rx="4" stroke="currentColor" stroke-width="2"/>
                            <path d="M8 24h48M24 24v28M40 24v28" stroke="currentColor" stroke-width="2" stroke-dasharray="4 2"/>
                        </svg>
                        <p>${msg}</p>
                    </div>
                </td>
            </tr>`;
        clearSelection();
        return;
    }

    findingsBody.innerHTML = findings.map((f, i) => {
            const cells = COLUMNS.map(col => {
                const val = f[col.key] || '';
                let display;
                if (col.key === 'severity') {
                    display = renderSeverity(val);
                } else if (col.key === 'action_required') {
                    display = renderActionRequired(val);
                } else {
                    display = escapeHtml(val);
                }
                return `<td data-field="${col.key}" class="${col.editable ? 'editable' : ''}">${display}</td>`;
            }).join('');

            return `<tr data-id="${f.id}">
                <td class="col-check" style="text-align:center;"><input type="checkbox" class="row-check" value="${f.id}" onclick="updateBulkBar()"></td>
                <td class="col-num" style="text-align:center; color: var(--text-muted);">${i + 1}</td>
                ${cells}
                <td class="col-actions" style="text-align:center;">
                    <div class="row-actions">
                        <a href="${SECTION_BASE}/edit/${f.id}" class="row-edit-btn" title="Edit">
                            <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
                                <path d="M10.5 1.5l2 2-7.5 7.5H3v-2L10.5 1.5z" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/>
                            </svg>
                        </a>
                        <button class="row-delete-btn" onclick="deleteFinding(${f.id})" title="Delete">
                            <svg width="14" height="14" viewBox="0 0 14 14" fill="none">
                                <path d="M2 4h10M5 4V3a1 1 0 011-1h2a1 1 0 011 1v1M9 7v4M5 7v4M3 4l.7 7.3a1 1 0 001 .7h4.6a1 1 0 001-.7L11 4" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/>
                            </svg>
                        </button>
                    </div>
                </td>
            </tr>`;
    }).join('');

    // Reset bulk bar
    clearSelection();
}

// ─── Excel Export ───────────────────────────────────────────────────
async function exportExcel() {
    if (!currentFiltered.length) {
        showToast('Nothing to export', 'error');
        return;
    }
    const btn = document.getElementById('btn-export');
    const original = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '<span class="spinner"></span> Exporting...';
    try {
        const body = { ids: currentFiltered.map(f => f.id) };
        if (currentUploadId !== null) body.upload_id = currentUploadId;
        const res = await fetch(`${API}/export`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        });
        if (!res.ok) throw new Error('Export failed');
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
        btn.innerHTML = original;
    }
}

// ─── Inline Editing ─────────────────────────────────────────────────
function renderCellDisplay(field, value) {
    if (field === 'severity') return renderSeverity(value);
    if (field === 'action_required') return renderActionRequired(value);
    return escapeHtml(value);
}

function startEdit(td, field, id) {
    if (td.classList.contains('editing')) return;

    const currentValue = td.textContent.trim();
    td.classList.add('editing');

    let inputEl;

    if (field === 'action_required') {
        // Dropdown for Action Required
        inputEl = document.createElement('select');
        ['', 'Yes', 'No'].forEach(opt => {
            const option = document.createElement('option');
            option.value = opt;
            option.textContent = opt || '-- Select --';
            if (opt.toLowerCase() === currentValue.toLowerCase()) option.selected = true;
            inputEl.appendChild(option);
        });
    } else {
        // Text input for all other fields
        inputEl = document.createElement('input');
        inputEl.type = 'text';
        inputEl.value = currentValue;
    }

    td.innerHTML = '';
    td.appendChild(inputEl);
    inputEl.focus();
    if (inputEl.select) inputEl.select();

    const save = async () => {
        const newValue = (inputEl.value || '').trim();
        td.classList.remove('editing');

        if (newValue === currentValue) {
            td.innerHTML = renderCellDisplay(field, newValue);
            return;
        }

        // Optimistic update
        td.innerHTML = renderCellDisplay(field, newValue);

        try {
            const body = {};
            body[field] = newValue;
            const res = await fetch(`${API}/findings/${id}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            if (!res.ok) throw new Error('Save failed');
            showToast('Saved', 'success');
        } catch (err) {
            // Rollback
            td.innerHTML = renderCellDisplay(field, currentValue);
            showToast('Failed to save', 'error');
        }
    };

    inputEl.addEventListener('blur', save);
    inputEl.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); inputEl.blur(); }
        if (e.key === 'Escape') {
            td.classList.remove('editing');
            td.innerHTML = renderCellDisplay(field, currentValue);
        }
    });
    if (field === 'action_required') {
        inputEl.addEventListener('change', () => inputEl.blur());
    }
}

// ─── Delete Finding ─────────────────────────────────────────────────
async function deleteFinding(id) {
    if (!confirm('Delete this finding?')) return;

    try {
        await fetch(`${API}/findings/${id}`, { method: 'DELETE' });
        showToast('Finding deleted', 'info');
        await loadFindings();
        // Update upload counts
        await loadUploads();
    } catch (err) {
        showToast('Failed to delete', 'error');
    }
}

// ─── Helpers ────────────────────────────────────────────────────────
function renderSeverity(val) {
    if (!val) return '';
    const lower = val.toLowerCase();
    if (lower.includes('critical')) {
        return `<span class="severity-badge severity-critical">${escapeHtml(val)}</span>`;
    }
    if (lower.includes('major')) {
        return `<span class="severity-badge severity-major">${escapeHtml(val)}</span>`;
    }
    return escapeHtml(val);
}

function renderActionRequired(val) {
    if (!val) return '';
    const lower = val.toLowerCase();
    if (lower === 'yes') {
        return `<span class="action-badge action-yes">Yes</span>`;
    }
    if (lower === 'no') {
        return `<span class="action-badge action-no">No</span>`;
    }
    return escapeHtml(val);
}

function escapeHtml(str) {
    if (!str) return '';
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

function formatDate(dateStr) {
    const d = new Date(dateStr);
    return d.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' });
}

// ─── Bulk Edit ─────────────────────────────────────────────────────
function getSelectedIds() {
    return [...document.querySelectorAll('.row-check:checked')].map(cb => parseInt(cb.value));
}

function toggleSelectAll(masterCheckbox) {
    document.querySelectorAll('.row-check').forEach(cb => {
        cb.checked = masterCheckbox.checked;
    });
    updateBulkBar();
}

function updateBulkBar() {
    const selected = getSelectedIds();
    const bar = document.getElementById('bulk-edit-bar');
    const count = document.getElementById('bulk-selected-count');
    const selectAll = document.getElementById('select-all');

    if (selected.length > 0) {
        bar.classList.remove('hidden');
        count.textContent = `${selected.length} selected`;
    } else {
        bar.classList.add('hidden');
    }

    const allChecks = document.querySelectorAll('.row-check');
    selectAll.checked = allChecks.length > 0 && selected.length === allChecks.length;
}

async function applyBulkEdit() {
    const ids = getSelectedIds();
    const field = document.getElementById('bulk-field').value;
    const value = document.getElementById('bulk-value').value.trim();

    if (!ids.length) { showToast('No rows selected', 'error'); return; }
    if (!field) { showToast('Choose a column first', 'error'); return; }

    let successCount = 0;
    for (const id of ids) {
        try {
            const body = {};
            body[field] = value;
            const res = await fetch(`${API}/findings/${id}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(body),
            });
            if (res.ok) successCount++;
        } catch (err) {}
    }

    showToast(`Updated ${successCount} of ${ids.length} rows`, 'success');
    clearSelection();
    await loadFindings();
}

function clearSelection() {
    document.querySelectorAll('.row-check').forEach(cb => cb.checked = false);
    const selectAll = document.getElementById('select-all');
    if (selectAll) selectAll.checked = false;
    const bar = document.getElementById('bulk-edit-bar');
    if (bar) bar.classList.add('hidden');
    const fieldSelect = document.getElementById('bulk-field');
    if (fieldSelect) fieldSelect.value = '';
    const valueInput = document.getElementById('bulk-value');
    if (valueInput) valueInput.value = '';
}

// ─── Toast Notifications ────────────────────────────────────────────
function showToast(message, type = 'info') {
    const container = document.getElementById('toast-container');
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.textContent = message;
    container.appendChild(toast);

    setTimeout(() => {
        toast.classList.add('fade-out');
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}
