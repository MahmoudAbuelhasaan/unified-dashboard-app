/**
 * Huawei TSS upload: risk details Excel + compressed engineering reports.
 * Everything else on the page (table, filters, export) comes from app.js,
 * which is loaded first and shares its top-level names with this script.
 */

const HW_TYPES = {
    risk: ['.xlsx', '.xlsm'],
    archive: ['.rar', '.zip', '.7z', '.tar', '.tgz', '.tar.gz'],
};
const hwFiles = { risk: null, archive: null };
const hwButton = document.getElementById('btn-upload');
let hwBusy = false;

function hwSetFile(kind, file) {
    if (!file || hwBusy) return;
    if (!HW_TYPES[kind].some(ext => file.name.toLowerCase().endsWith(ext))) {
        showToast(`Choose a ${HW_TYPES[kind].join(', ')} file here.`, 'error');
        return;
    }
    hwFiles[kind] = file;
    document.querySelector(`.drop-zone[data-kind="${kind}"] [data-name]`).textContent = `✓ ${file.name}`;
    hwButton.disabled = !(hwFiles.risk && hwFiles.archive);
}

document.querySelectorAll('.drop-zone[data-kind]').forEach(zone => {
    const kind = zone.dataset.kind;
    const input = document.getElementById(`${kind}-input`);
    zone.addEventListener('click', () => input.click());
    zone.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); }
    });
    input.addEventListener('change', () => { hwSetFile(kind, input.files[0]); input.value = ''; });
    zone.addEventListener('dragover', (e) => { e.preventDefault(); zone.classList.add('drag-over'); });
    zone.addEventListener('dragleave', () => zone.classList.remove('drag-over'));
    zone.addEventListener('drop', (e) => {
        e.preventDefault();
        zone.classList.remove('drag-over');
        hwSetFile(kind, e.dataTransfer.files[0]);
    });
});

hwButton.addEventListener('click', async () => {
    hwBusy = true;
    hwButton.disabled = true;
    uploadProgress.hidden = false;
    progressFill.style.width = '35%';
    uploadStatus.textContent = 'Uploading and matching risks. This can take a few minutes…';

    const formData = new FormData();
    formData.append('risk_file', hwFiles.risk);
    formData.append('archive', hwFiles.archive);
    try {
        const res = await fetch(`${API}/upload`, { method: 'POST', body: formData });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Upload failed');

        await loadUploads();
        selectUpload(data.id, data.filename);
        progressFill.style.width = '100%';
        uploadStatus.textContent = `✓ ${data.finding_count} risks loaded.`;
        showToast(`${data.finding_count} risks loaded`, 'success');
    } catch (err) {
        progressFill.style.width = '0%';
        uploadStatus.textContent = `✕ ${err.message}`;
        showToast(err.message, 'error');
    } finally {
        hwBusy = false;
        hwButton.disabled = false;
    }
});
