const treeEl = document.getElementById('registryTree');
const msgEl = document.getElementById('registryMessage');
const addFamilyBtn = document.getElementById('addFamilyBtn');
const refreshBtn = document.getElementById('refreshRegistryBtn');

function escapeHtml(text) {
  return String(text ?? '').replace(/[&<>"']/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' }[m]));
}

function showMessage(text, kind = 'info') {
  msgEl.className = `fetch-status ${kind}`;
  msgEl.innerHTML = escapeHtml(text);
}

function clearMessage() {
  msgEl.className = 'fetch-status hidden';
  msgEl.innerHTML = '';
}

async function api(url, options = {}) {
  const response = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  const payload = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(payload.error || 'Request failed.');
  return payload;
}

function familyCard(family) {
  const versions = (family.versions || []).map(versionCard).join('');
  return `
    <article class="registry-card">
      <div class="registry-row">
        <div>
          <h2>${escapeHtml(family.name)}</h2>
          <p class="muted">${escapeHtml(family.description || 'No family description yet.')}</p>
        </div>
        <div class="actions">
          <button class="button ghost" data-action="add-version" data-id="${family.id}">+ Version</button>
          <button class="button ghost" data-action="edit-family" data-id="${family.id}">Edit</button>
          <button class="button ghost" data-action="delete-family" data-id="${family.id}">Delete</button>
        </div>
      </div>
      <div class="registry-sublist">${versions || '<div class="muted">No versions yet.</div>'}</div>
    </article>
  `;
}

function versionCard(version) {
  const variants = (version.variants || []).map((variant) => `
    <div class="registry-pill">
      <span>${escapeHtml(variant.name)}</span>
      <button class="inline-action" data-action="edit-variant" data-id="${variant.id}" data-version-id="${version.id}" data-name="${escapeHtml(variant.name)}">Edit</button>
      <button class="inline-action danger-text" data-action="delete-variant" data-id="${variant.id}">Delete</button>
    </div>
  `).join('');

  return `
    <section class="registry-version">
      <div class="registry-row compact">
        <strong>${escapeHtml(version.name)}</strong>
        <div class="actions">
          <button class="button ghost" data-action="add-variant" data-id="${version.id}">+ Variant</button>
          <button class="button ghost" data-action="edit-version" data-id="${version.id}" data-family-id="${version.family_id}" data-name="${escapeHtml(version.name)}">Edit</button>
          <button class="button ghost" data-action="delete-version" data-id="${version.id}">Delete</button>
        </div>
      </div>
      <div class="registry-pill-wrap">${variants || '<span class="muted">No variants yet.</span>'}</div>
    </section>
  `;
}

let registryData = [];

async function loadRegistry() {
  try {
    const data = await api('/api/model-registry');
    registryData = data.families || [];
    treeEl.innerHTML = registryData.map(familyCard).join('') || '<div class="muted">No model families yet.</div>';
    clearMessage();
  } catch (error) {
    showMessage(error.message || 'Could not load registry.', 'error');
  }
}

function findFamily(id) {
  return registryData.find((item) => item.id === Number(id));
}

function findVersion(id) {
  for (const family of registryData) {
    const version = (family.versions || []).find((item) => item.id === Number(id));
    if (version) return { family, version };
  }
  return null;
}

function findVariant(id) {
  for (const family of registryData) {
    for (const version of family.versions || []) {
      const variant = (version.variants || []).find((item) => item.id === Number(id));
      if (variant) return { family, version, variant };
    }
  }
  return null;
}

async function handleAction(event) {
  const button = event.target.closest('[data-action]');
  if (!button) return;
  const action = button.dataset.action;
  const id = Number(button.dataset.id || 0);

  try {
    if (action === 'add-version') {
      const family = findFamily(id);
      const name = window.prompt(`Add a version under ${family?.name || 'this family'}:`)?.trim();
      if (!name) return;
      await api('/api/model-registry/versions', { method: 'POST', body: JSON.stringify({ family_id: id, name }) });
      showMessage('Version added.', 'success');
    } else if (action === 'edit-family') {
      const family = findFamily(id);
      const name = window.prompt('Family name:', family?.name || '')?.trim();
      if (!name) return;
      const description = window.prompt('Family description:', family?.description || '') ?? '';
      await api(`/api/model-registry/families/${id}`, { method: 'PUT', body: JSON.stringify({ name, description }) });
      showMessage('Family updated.', 'success');
    } else if (action === 'delete-family') {
      if (!window.confirm('Delete this family and everything under it?')) return;
      await api(`/api/model-registry/families/${id}`, { method: 'DELETE' });
      showMessage('Family deleted.', 'success');
    } else if (action === 'add-variant') {
      const lookup = findVersion(id);
      const name = window.prompt(`Add a variant under ${lookup?.version?.name || 'this version'}:`)?.trim();
      if (!name) return;
      await api('/api/model-registry/variants', { method: 'POST', body: JSON.stringify({ version_id: id, name }) });
      showMessage('Variant added.', 'success');
    } else if (action === 'edit-version') {
      const lookup = findVersion(id);
      const name = window.prompt('Version name:', lookup?.version?.name || '')?.trim();
      if (!name) return;
      await api(`/api/model-registry/versions/${id}`, { method: 'PUT', body: JSON.stringify({ family_id: lookup.family.id, name }) });
      showMessage('Version updated.', 'success');
    } else if (action === 'delete-version') {
      if (!window.confirm('Delete this version and its variants?')) return;
      await api(`/api/model-registry/versions/${id}`, { method: 'DELETE' });
      showMessage('Version deleted.', 'success');
    } else if (action === 'edit-variant') {
      const lookup = findVariant(id);
      const name = window.prompt('Variant name:', lookup?.variant?.name || '')?.trim();
      if (!name) return;
      await api(`/api/model-registry/variants/${id}`, { method: 'PUT', body: JSON.stringify({ version_id: lookup.version.id, name }) });
      showMessage('Variant updated.', 'success');
    } else if (action === 'delete-variant') {
      if (!window.confirm('Delete this variant?')) return;
      await api(`/api/model-registry/variants/${id}`, { method: 'DELETE' });
      showMessage('Variant deleted.', 'success');
    }
    await loadRegistry();
  } catch (error) {
    showMessage(error.message || 'Registry change failed.', 'error');
  }
}

addFamilyBtn.addEventListener('click', async () => {
  const name = window.prompt('New family name:')?.trim();
  if (!name) return;
  const description = window.prompt('Family description:') ?? '';
  try {
    await api('/api/model-registry/families', { method: 'POST', body: JSON.stringify({ name, description }) });
    showMessage('Family added.', 'success');
    await loadRegistry();
  } catch (error) {
    showMessage(error.message || 'Family creation failed.', 'error');
  }
});

refreshBtn.addEventListener('click', loadRegistry);
treeEl.addEventListener('click', handleAction);
loadRegistry();
