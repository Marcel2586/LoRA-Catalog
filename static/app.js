const config = window.APP_CONFIG;
let currentId = null;
let triggerWords = [];

const elements = {
  list: document.getElementById('loraList'),
  form: document.getElementById('loraForm'),
  formTitle: document.getElementById('formTitle'),
  deleteBtn: document.getElementById('deleteBtn'),
  newBtn: document.getElementById('newLoraBtn'),
  searchInput: document.getElementById('searchInput'),
  filterBaseFamily: document.getElementById('filterBaseFamily'),
  filterContentRating: document.getElementById('filterContentRating'),
  filterFavorites: document.getElementById('filterFavorites'),
  showArchived: document.getElementById('showArchived'),
  baseFamily: document.getElementById('base_family'),
  checkpoint: document.getElementById('checkpoint_name'),
  triggerList: document.getElementById('triggerList'),
  newTriggerInput: document.getElementById('newTriggerInput'),
  addTriggerBtn: document.getElementById('addTriggerBtn'),
  pasteTriggerBtn: document.getElementById('pasteTriggerBtn'),
  overviewTableBody: document.getElementById('overviewTableBody'),
  statTotal: document.getElementById('statTotal'),
  statVisible: document.getElementById('statVisible'),
  statFavorites: document.getElementById('statFavorites'),
  statNsfw: document.getElementById('statNsfw'),
  exportCsvBtn: document.getElementById('exportCsvBtn'),
  exportCsvBtnTop: document.getElementById('exportCsvBtnTop'),
  refreshOverviewBtn: document.getElementById('refreshOverviewBtn'),
};

const fieldIds = [
  'loraId', 'display_name', 'actual_filename', 'type', 'content_rating', 'source_name',
  'source_url', 'download_url', 'source_status', 'base_family', 'checkpoint_name',
  'compatibility_confidence', 'local_version', 'latest_known_version', 'update_status',
  'last_checked', 'recommended_strength_min', 'recommended_strength_max', 'strength_sweet_spot',
  'strength_source', 'my_preferred_strength', 'primary_trigger', 'source_example_prompt',
  'source_negative_prompt', 'my_adapted_prompt', 'usage_notes', 'notes', 'favorite', 'archived'
];

function getField(id) {
  return document.getElementById(id);
}

function escapeHtml(value) {
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

function getFilterParams() {
  const params = new URLSearchParams();
  if (elements.searchInput.value.trim()) params.set('q', elements.searchInput.value.trim());
  if (elements.filterBaseFamily.value) params.set('base_family', elements.filterBaseFamily.value);
  if (elements.filterContentRating.value) params.set('content_rating', elements.filterContentRating.value);
  if (elements.filterFavorites.checked) params.set('favorite', 'true');
  if (elements.showArchived.checked) params.set('archived', 'true');
  return params;
}

function populateCheckpointOptions(family, selectedValue = 'Unknown') {
  const options = config.baseFamilies[family] || ['Unknown'];
  elements.checkpoint.innerHTML = options.map((item) => `<option value="${escapeHtml(item)}">${escapeHtml(item)}</option>`).join('');
  if (options.includes(selectedValue)) {
    elements.checkpoint.value = selectedValue;
  } else {
    elements.checkpoint.value = options[0] || 'Unknown';
  }
}

function parseTriggerList(rawText) {
  return rawText
    .split(/[\n,;\t|]+/)
    .map((part) => part.trim())
    .filter(Boolean);
}

function renderTriggers() {
  if (triggerWords.length === 0) {
    elements.triggerList.innerHTML = '<div class="empty-state tiny">No extra trigger words yet.</div>';
    return;
  }

  elements.triggerList.innerHTML = triggerWords.map((item, index) => `
    <span class="chip">
      ${escapeHtml(item)}
      <button type="button" data-trigger-index="${index}" aria-label="Remove trigger">×</button>
    </span>
  `).join('');

  elements.triggerList.querySelectorAll('button[data-trigger-index]').forEach((button) => {
    button.addEventListener('click', () => {
      const index = Number(button.getAttribute('data-trigger-index'));
      triggerWords.splice(index, 1);
      renderTriggers();
    });
  });
}

function addTriggerFromInput() {
  const value = elements.newTriggerInput.value.trim();
  if (!value) return;
  if (!triggerWords.some((item) => item.toLowerCase() === value.toLowerCase())) {
    triggerWords.push(value);
    renderTriggers();
  }
  elements.newTriggerInput.value = '';
  elements.newTriggerInput.focus();
}

function formDataToPayload() {
  return {
    display_name: getField('display_name').value.trim(),
    actual_filename: getField('actual_filename').value.trim(),
    type: getField('type').value,
    content_rating: getField('content_rating').value,
    source_name: getField('source_name').value,
    source_url: getField('source_url').value.trim(),
    download_url: getField('download_url').value.trim(),
    source_status: getField('source_status').value.trim(),
    base_family: getField('base_family').value,
    checkpoint_name: getField('checkpoint_name').value,
    compatibility_confidence: getField('compatibility_confidence').value,
    local_version: getField('local_version').value.trim(),
    latest_known_version: getField('latest_known_version').value.trim(),
    update_status: getField('update_status').value,
    last_checked: getField('last_checked').value,
    recommended_strength_min: getField('recommended_strength_min').value,
    recommended_strength_max: getField('recommended_strength_max').value,
    strength_sweet_spot: getField('strength_sweet_spot').value,
    strength_source: getField('strength_source').value,
    my_preferred_strength: getField('my_preferred_strength').value,
    primary_trigger: getField('primary_trigger').value.trim(),
    source_example_prompt: getField('source_example_prompt').value,
    source_negative_prompt: getField('source_negative_prompt').value,
    my_adapted_prompt: getField('my_adapted_prompt').value,
    usage_notes: getField('usage_notes').value,
    notes: getField('notes').value,
    favorite: getField('favorite').checked,
    archived: getField('archived').checked,
    triggers: [...triggerWords],
  };
}

function resetForm() {
  currentId = null;
  elements.formTitle.textContent = 'New LoRA';
  fieldIds.forEach((id) => {
    const el = getField(id);
    if (!el) return;
    if (el.type === 'checkbox') {
      el.checked = false;
    } else {
      el.value = '';
    }
  });
  getField('type').value = 'Unknown';
  getField('content_rating').value = 'Unknown';
  getField('source_name').value = 'Unknown';
  getField('base_family').value = 'Unknown';
  getField('compatibility_confidence').value = 'Unknown';
  getField('update_status').value = 'Unknown';
  getField('strength_source').value = 'Unknown';
  populateCheckpointOptions('Unknown', 'Unknown');
  triggerWords = [];
  renderTriggers();
  elements.deleteBtn.classList.add('hidden');
  elements.list.querySelectorAll('.lora-item').forEach((item) => item.classList.remove('active'));
}

function fillForm(data) {
  currentId = data.id;
  getField('loraId').value = data.id;
  elements.formTitle.textContent = `Edit LoRA #${data.id}`;
  getField('display_name').value = data.display_name || '';
  getField('actual_filename').value = data.actual_filename || '';
  getField('type').value = data.type || 'Unknown';
  getField('content_rating').value = data.content_rating || 'Unknown';
  getField('source_name').value = data.source_name || 'Unknown';
  getField('source_url').value = data.source_url || '';
  getField('download_url').value = data.download_url || '';
  getField('source_status').value = data.source_status || '';
  getField('base_family').value = data.base_family || 'Unknown';
  populateCheckpointOptions(getField('base_family').value, data.checkpoint_name || 'Unknown');
  getField('compatibility_confidence').value = data.compatibility_confidence || 'Unknown';
  getField('local_version').value = data.local_version || '';
  getField('latest_known_version').value = data.latest_known_version || '';
  getField('update_status').value = data.update_status || 'Unknown';
  getField('last_checked').value = data.last_checked || '';
  getField('recommended_strength_min').value = data.recommended_strength_min ?? '';
  getField('recommended_strength_max').value = data.recommended_strength_max ?? '';
  getField('strength_sweet_spot').value = data.strength_sweet_spot ?? '';
  getField('strength_source').value = data.strength_source || 'Unknown';
  getField('my_preferred_strength').value = data.my_preferred_strength ?? '';
  getField('primary_trigger').value = data.primary_trigger || '';
  getField('source_example_prompt').value = data.source_example_prompt || '';
  getField('source_negative_prompt').value = data.source_negative_prompt || '';
  getField('my_adapted_prompt').value = data.my_adapted_prompt || '';
  getField('usage_notes').value = data.usage_notes || '';
  getField('notes').value = data.notes || '';
  getField('favorite').checked = Boolean(data.favorite);
  getField('archived').checked = Boolean(data.archived);

  triggerWords = (data.triggers || []).map((item) => item.trigger_text);
  renderTriggers();
  elements.deleteBtn.classList.remove('hidden');
}

function renderList(loras) {
  if (!loras.length) {
    elements.list.innerHTML = '<div class="card empty-state">No LoRAs found for this filter.</div>';
    return;
  }

  elements.list.innerHTML = loras.map((item) => `
    <article class="lora-item ${item.id === currentId ? 'active' : ''}" data-id="${item.id}">
      <div class="title-row">
        <strong>${escapeHtml(item.display_name)}</strong>
        <span class="badge ${item.favorite ? 'favorite' : ''}">${item.base_family || 'Unknown'}</span>
      </div>
      <div class="file-name">${escapeHtml(item.actual_filename)}</div>
      <div class="badges">
        <span class="badge">${escapeHtml(item.type || 'Unknown')}</span>
        <span class="badge">${escapeHtml(item.content_rating || 'Unknown')}</span>
        <span class="badge">${escapeHtml(item.checkpoint_name || 'Unknown')}</span>
        <span class="badge">${escapeHtml(item.update_status || 'Unknown')}</span>
      </div>
    </article>
  `).join('');

  elements.list.querySelectorAll('.lora-item').forEach((card) => {
    card.addEventListener('click', () => loadLora(Number(card.dataset.id)));
  });
}

function renderOverviewRows(rows) {
  if (!rows.length) {
    elements.overviewTableBody.innerHTML = '<tr><td colspan="7" class="empty-state">No LoRAs in this filtered view yet.</td></tr>';
    return;
  }

  elements.overviewTableBody.innerHTML = rows.map((item) => `
    <tr data-id="${item.id}" class="${item.id === currentId ? 'active-row' : ''}">
      <td>
        <div class="table-name">${escapeHtml(item.display_name)}</div>
        <div class="table-sub">${escapeHtml(item.actual_filename)}</div>
      </td>
      <td>${escapeHtml(item.base_family || 'Unknown')}</td>
      <td>${escapeHtml(item.checkpoint_name || 'Unknown')}</td>
      <td>${escapeHtml(item.type || 'Unknown')}</td>
      <td>${escapeHtml(item.content_rating || 'Unknown')}</td>
      <td>${escapeHtml(item.local_version || item.latest_known_version || '-')}</td>
      <td>${escapeHtml(item.source_name || 'Unknown')}</td>
    </tr>
  `).join('');

  elements.overviewTableBody.querySelectorAll('tr[data-id]').forEach((row) => {
    row.addEventListener('click', () => loadLora(Number(row.dataset.id)));
  });
}

async function loadOverview() {
  const params = getFilterParams();
  const response = await fetch(`/api/overview?${params.toString()}`);
  const data = await response.json();
  elements.statTotal.textContent = data.total ?? 0;
  elements.statVisible.textContent = data.visible ?? 0;
  elements.statFavorites.textContent = data.favorites ?? 0;
  elements.statNsfw.textContent = data.nsfwLike ?? 0;
  renderOverviewRows(data.rows || []);
}

async function loadList() {
  const params = getFilterParams();
  const response = await fetch(`/api/loras?${params.toString()}`);
  const loras = await response.json();
  renderList(loras);
  await loadOverview();
}

async function loadLora(id) {
  const response = await fetch(`/api/loras/${id}`);
  const data = await response.json();
  if (!response.ok) {
    alert(data.error || 'Could not load the LoRA.');
    return;
  }
  fillForm(data);
  await loadList();
}

async function saveLora(event) {
  event.preventDefault();
  const payload = formDataToPayload();
  const method = currentId ? 'PUT' : 'POST';
  const url = currentId ? `/api/loras/${currentId}` : '/api/loras';

  const response = await fetch(url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });

  const result = await response.json();
  if (!response.ok) {
    alert(result.error || 'Saving failed.');
    return;
  }

  if (!currentId && result.id) currentId = result.id;
  await loadList();
  if (currentId) {
    await loadLora(currentId);
  }
}

async function deleteCurrent() {
  if (!currentId) return;
  const confirmed = window.confirm('Delete this LoRA record?');
  if (!confirmed) return;
  await fetch(`/api/loras/${currentId}`, { method: 'DELETE' });
  resetForm();
  await loadList();
}

function exportCsv() {
  const params = getFilterParams();
  const url = `/api/export.csv?${params.toString()}`;
  window.open(url, '_blank');
}

function addListeners() {
  elements.baseFamily.addEventListener('change', () => {
    populateCheckpointOptions(elements.baseFamily.value, 'Unknown');
  });

  elements.addTriggerBtn.addEventListener('click', addTriggerFromInput);
  elements.newTriggerInput.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      addTriggerFromInput();
    }
  });

  elements.pasteTriggerBtn.addEventListener('click', () => {
    const pasted = window.prompt('Paste trigger words separated by commas, tabs, semicolons or new lines:');
    if (!pasted) return;
    parseTriggerList(pasted).forEach((item) => {
      if (!triggerWords.some((existing) => existing.toLowerCase() === item.toLowerCase())) {
        triggerWords.push(item);
      }
    });
    renderTriggers();
  });

  [elements.searchInput, elements.filterBaseFamily, elements.filterContentRating, elements.filterFavorites, elements.showArchived]
    .forEach((el) => el.addEventListener('input', loadList));

  elements.form.addEventListener('submit', saveLora);
  elements.deleteBtn.addEventListener('click', deleteCurrent);
  elements.newBtn.addEventListener('click', resetForm);
  elements.exportCsvBtn.addEventListener('click', exportCsv);
  elements.exportCsvBtnTop.addEventListener('click', exportCsv);
  elements.refreshOverviewBtn.addEventListener('click', loadOverview);
}

populateCheckpointOptions('Unknown', 'Unknown');
addListeners();
resetForm();
loadList();
