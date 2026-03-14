const boot = window.LORA_FORM_BOOT || { mode: 'create', loraId: null, registry: {} };
let triggerWords = [];
let registryFamilies = [];
let pendingRegistryWarning = null;

function byId(id) { return document.getElementById(id); }
function escapeHtml(text) {
  return String(text ?? '').replace(/[&<>"']/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' }[m]));
}
function parseTriggerList(text) {
  return text.split(/[\n,;\t|]+/).map((v) => v.trim()).filter(Boolean);
}

function showFetchStatus(message, kind = 'info') {
  const el = byId('fetchStatus');
  if (!el) return;
  el.className = `fetch-status ${kind}`;
  el.innerHTML = message;
}

function hideFetchStatus() {
  const el = byId('fetchStatus');
  if (!el) return;
  el.className = 'fetch-status hidden';
  el.innerHTML = '';
}

function clearMissingMarks() {
  document.querySelectorAll('.missing-field').forEach((el) => el.classList.remove('missing-field'));
}

function markMissingFields(missingLabels = []) {
  clearMissingMarks();
  const labelToId = {
    'Display name': 'display_name',
    'Actual filename': 'actual_filename',
    'Type': 'type',
    'Content rating': 'content_rating',
    'Source URL': 'source_url',
    'Download URL': 'download_url',
    'Local version': 'local_version',
    'Latest known version': 'latest_known_version',
    'Primary trigger': 'primary_trigger',
    'Source example prompt': 'source_example_prompt',
    'Source negative prompt': 'source_negative_prompt',
    'Sweet spot': 'strength_sweet_spot',
    'Usage notes': 'usage_notes',
  };
  missingLabels.forEach((label) => {
    const id = labelToId[label];
    if (!id) return;
    const el = byId(id);
    if (el) el.classList.add('missing-field');
  });
}

function renderTriggers() {
  const list = byId('triggerList');
  list.innerHTML = triggerWords.length
    ? triggerWords.map((word, idx) => `<span class="chip">${escapeHtml(word)} <button type="button" data-idx="${idx}">×</button></span>`).join('')
    : '<div class="muted">No extra trigger words yet.</div>';
  list.querySelectorAll('button[data-idx]').forEach((btn) => {
    btn.addEventListener('click', () => {
      triggerWords.splice(Number(btn.dataset.idx), 1);
      renderTriggers();
    });
  });
}

async function loadConfig() {
  const response = await fetch('/api/config');
  return response.json();
}

function selectedFamily() {
  const id = Number(byId('model_family_id').value || 0);
  return registryFamilies.find((item) => item.id === id) || null;
}

function selectedVersion() {
  const family = selectedFamily();
  if (!family) return null;
  const id = Number(byId('model_version_id').value || 0);
  return (family.versions || []).find((item) => item.id === id) || null;
}

function getCompatibleFamilyIds() {
  return Array.from(document.querySelectorAll('#compatibleFamiliesList input[type="checkbox"]:checked')).map((el) => Number(el.value));
}

function renderCompatibleFamilies(selectedIds = []) {
  const list = byId('compatibleFamiliesList');
  if (!list) return;
  const currentFamilyId = Number(byId('model_family_id').value || 0);
  const selected = new Set((selectedIds || []).map((id) => Number(id)).filter(Boolean));
  const items = registryFamilies.filter((item) => !['Unknown', 'Other'].includes(item.name));
  list.innerHTML = items.map((item) => {
    const checked = selected.has(item.id) ? 'checked' : '';
    const disabled = item.id === currentFamilyId ? 'disabled' : '';
    const hint = item.id === currentFamilyId ? '<span class="mini-chip ok">Primary</span>' : '';
    return `<label class="checkbox-wrap chip-check"><input type="checkbox" value="${item.id}" ${checked} ${disabled}> ${escapeHtml(item.name)} ${hint}</label>`;
  }).join('');
}

function populateFamilyOptions(selectedId = null) {
  const select = byId('model_family_id');
  select.innerHTML = registryFamilies.map((item) => `<option value="${item.id}">${escapeHtml(item.name)}</option>`).join('');
  const resolved = selectedId && registryFamilies.some((item) => item.id === Number(selectedId))
    ? String(selectedId)
    : String(registryFamilies[0]?.id || '');
  select.value = resolved;
}

function populateVersionOptions(selectedId = null) {
  const family = selectedFamily();
  const versions = family?.versions || [];
  const select = byId('model_version_id');
  select.innerHTML = versions.map((item) => `<option value="${item.id}">${escapeHtml(item.name)}</option>`).join('');
  const resolved = selectedId && versions.some((item) => item.id === Number(selectedId))
    ? String(selectedId)
    : String(versions[0]?.id || '');
  select.value = resolved;
}

function populateVariantOptions(selectedId = null) {
  const version = selectedVersion();
  const variants = version?.variants || [];
  const select = byId('model_variant_id');
  select.innerHTML = variants.map((item) => `<option value="${item.id}">${escapeHtml(item.name)}</option>`).join('');
  const resolved = selectedId && variants.some((item) => item.id === Number(selectedId))
    ? String(selectedId)
    : String(variants[0]?.id || '');
  select.value = resolved;
}

function updateResolvedTarget() {
  const family = selectedFamily()?.name || 'Unknown';
  const version = selectedVersion()?.name || 'Unknown';
  const variant = (() => {
    const version = selectedVersion();
    const id = Number(byId('model_variant_id').value || 0);
    return (version?.variants || []).find((item) => item.id === id)?.name || 'Unknown';
  })();
  const parts = [family];
  if (version !== 'Unknown' && version.toLowerCase() !== family.toLowerCase()) parts.push(version);
  if (!['Unknown', 'Default'].includes(variant)) parts.push(variant);
  byId('resolved_target').value = parts.join(' / ');
}

function findRegistryMatch(familyName, versionName, variantName) {
  const family = registryFamilies.find((item) => item.name.toLowerCase() === String(familyName || '').toLowerCase());
  if (!family) return null;
  const version = (family.versions || []).find((item) => item.name.toLowerCase() === String(versionName || '').toLowerCase()) || family.versions?.[0];
  const variant = (version?.variants || []).find((item) => item.name.toLowerCase() === String(variantName || '').toLowerCase()) || version?.variants?.[0];
  return {
    familyId: family?.id,
    versionId: version?.id,
    variantId: variant?.id,
  };
}

function populateRegistrySelection(selection = {}) {
  const compatibleSelection = selection.compatibleFamilyIds || getCompatibleFamilyIds();
  populateFamilyOptions(selection.familyId);
  populateVersionOptions(selection.versionId);
  populateVariantOptions(selection.variantId);
  renderCompatibleFamilies(compatibleSelection);
  updateResolvedTarget();
}

function formPayload() {
  return {
    display_name: byId('display_name').value.trim(),
    actual_filename: byId('actual_filename').value.trim(),
    type: byId('type').value,
    content_rating: byId('content_rating').value,
    source_name: byId('source_name').value,
    source_url: byId('source_url').value.trim(),
    download_url: byId('download_url').value.trim(),
    source_status: byId('source_status').value,
    model_family_id: Number(byId('model_family_id').value || 0) || null,
    model_version_id: Number(byId('model_version_id').value || 0) || null,
    model_variant_id: Number(byId('model_variant_id').value || 0) || null,
    compatible_family_ids: getCompatibleFamilyIds(),
    compatibility_confidence: byId('compatibility_confidence').value,
    local_version: byId('local_version').value.trim(),
    latest_known_version: byId('latest_known_version').value.trim(),
    update_status: byId('update_status').value,
    last_checked: byId('last_checked').value,
    recommended_strength_min: byId('recommended_strength_min').value,
    recommended_strength_max: byId('recommended_strength_max').value,
    strength_sweet_spot: byId('strength_sweet_spot').value,
    strength_source: byId('strength_source').value,
    my_preferred_strength: byId('my_preferred_strength').value,
    primary_trigger: byId('primary_trigger').value.trim(),
    triggers: triggerWords,
    source_example_prompt: byId('source_example_prompt').value,
    source_negative_prompt: byId('source_negative_prompt').value,
    my_adapted_prompt: byId('my_adapted_prompt').value,
    usage_notes: byId('usage_notes').value,
    notes: byId('notes').value,
    favorite: byId('favorite').checked,
    archived: byId('archived').checked,
  };
}

async function duplicateCheck(payload) {
  const response = await fetch('/api/loras/check-duplicate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ ...payload, id: boot.loraId }),
  });
  return response.json();
}

function hasMeaningfulData() {
  const ids = [
    'display_name', 'actual_filename', 'download_url', 'local_version', 'latest_known_version',
    'primary_trigger', 'source_example_prompt', 'source_negative_prompt', 'my_adapted_prompt',
    'usage_notes', 'notes'
  ];
  return ids.some((id) => String(byId(id)?.value || '').trim()) || triggerWords.length > 0;
}

function setFieldIfPresent(id, value) {
  const el = byId(id);
  if (!el || value === undefined || value === null || value === '') return;
  el.value = value;
}

function mergeTriggers(newTriggers) {
  (newTriggers || []).forEach((word) => {
    const clean = String(word || '').trim();
    if (!clean) return;
    if (!triggerWords.some((item) => item.toLowerCase() === clean.toLowerCase())) {
      triggerWords.push(clean);
    }
  });
  renderTriggers();
}

function applyPrefill(prefill) {
  setFieldIfPresent('display_name', prefill.display_name);
  setFieldIfPresent('actual_filename', prefill.actual_filename);
  setFieldIfPresent('type', prefill.type);
  setFieldIfPresent('content_rating', prefill.content_rating);
  setFieldIfPresent('source_name', prefill.source_name);
  setFieldIfPresent('source_url', prefill.source_url);
  setFieldIfPresent('download_url', prefill.download_url);
  setFieldIfPresent('source_status', prefill.source_status);
  const match = findRegistryMatch(prefill.base_family || 'Unknown', prefill.checkpoint_name || 'Unknown', 'Default');
  if (match) populateRegistrySelection({ ...match, compatibleFamilyIds: prefill.compatible_family_ids || [] });
  setFieldIfPresent('compatibility_confidence', prefill.compatibility_confidence);
  setFieldIfPresent('local_version', prefill.local_version);
  setFieldIfPresent('latest_known_version', prefill.latest_known_version);
  setFieldIfPresent('update_status', prefill.update_status);
  setFieldIfPresent('last_checked', prefill.last_checked);
  setFieldIfPresent('recommended_strength_min', prefill.recommended_strength_min);
  setFieldIfPresent('recommended_strength_max', prefill.recommended_strength_max);
  setFieldIfPresent('strength_sweet_spot', prefill.strength_sweet_spot);
  setFieldIfPresent('strength_source', prefill.strength_source);
  setFieldIfPresent('my_preferred_strength', prefill.my_preferred_strength);
  setFieldIfPresent('primary_trigger', prefill.primary_trigger);
  setFieldIfPresent('source_example_prompt', prefill.source_example_prompt);
  setFieldIfPresent('source_negative_prompt', prefill.source_negative_prompt);
  setFieldIfPresent('my_adapted_prompt', prefill.my_adapted_prompt);
  setFieldIfPresent('usage_notes', prefill.usage_notes);
  setFieldIfPresent('notes', prefill.notes);
  updateResolvedTarget();
  mergeTriggers(prefill.triggers || []);
}

function openFetchModal() {
  const modal = byId('fetchModal');
  modal.classList.remove('hidden');
  modal.setAttribute('aria-hidden', 'false');
  byId('fetchUrlInput').value = byId('source_url').value.trim();
  setTimeout(() => byId('fetchUrlInput').focus(), 20);
}

function closeFetchModal() {
  const modal = byId('fetchModal');
  modal.classList.add('hidden');
  modal.setAttribute('aria-hidden', 'true');
}

function openRegistryWarning(detection) {
  pendingRegistryWarning = detection || null;
  if (!detection?.unknown_registry) return;
  byId('registryWarningTitle').textContent = detection.unknown_registry.title || 'Unknown model version detected';
  byId('registryWarningMessage').textContent = detection.unknown_registry.message || '';
  byId('registryProposedFamily').value = detection.unknown_registry.proposed_family || 'Unknown';
  byId('registryProposedVersion').value = detection.unknown_registry.proposed_version || 'Unknown';
  byId('registryProposedVariant').value = detection.unknown_registry.proposed_variant || 'Default';
  const modal = byId('registryWarningModal');
  modal.classList.remove('hidden');
  modal.setAttribute('aria-hidden', 'false');
}

function closeRegistryWarning() {
  const modal = byId('registryWarningModal');
  if (!modal) return;
  modal.classList.add('hidden');
  modal.setAttribute('aria-hidden', 'true');
}

async function addDetectedRegistryEntry() {
  const family_name = byId('registryProposedFamily').value.trim() || 'Unknown';
  const version_name = byId('registryProposedVersion').value.trim() || 'Unknown';
  const variant_name = byId('registryProposedVariant').value.trim() || 'Default';
  const response = await fetch('/api/model-registry/discover', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ family_name, version_name, variant_name }),
  });
  const result = await response.json();
  if (!response.ok) {
    alert(result.error || 'Could not add this model to the registry.');
    return;
  }
  const config = await loadConfig();
  registryFamilies = config.modelRegistry || [];
  populateRegistrySelection({ ...(result.selection || {}), compatibleFamilyIds: getCompatibleFamilyIds() });
  closeRegistryWarning();
  showFetchStatus(`Added <strong>${escapeHtml(result.label?.label || `${family_name} / ${version_name}`)}</strong> to the Model Registry and selected it for this LoRA.`, 'success');
}

function buildFetchSummary(result) {
  const warnings = (result.warnings || []).map((item) => `<li>${escapeHtml(item)}</li>`).join('');
  const meta = result.metadata || {};
  const found = (result.found_fields || []).map((item) => `<span class="mini-chip ok">${escapeHtml(item)}</span>`).join('');
  const missing = (result.missing_fields || []).map((item) => `<span class="mini-chip warn">${escapeHtml(item)}</span>`).join('');
  const metaHtml = [
    meta.model_id ? `Model ID: <strong>${escapeHtml(meta.model_id)}</strong>` : '',
    meta.version_id ? `Version ID: <strong>${escapeHtml(meta.version_id)}</strong>` : '',
    meta.base_model ? `Base model: <strong>${escapeHtml(meta.base_model)}</strong>` : '',
    meta.prompt_source ? `Prompt source: <strong>${escapeHtml(meta.prompt_source)}</strong>` : '',
    meta.image_page_url ? `<a class="linkish" href="${escapeHtml(meta.image_page_url)}" target="_blank" rel="noopener">Open sample image page</a>` : '',
  ].filter(Boolean).join(' · ');
  return `
    <div><strong>Fetched from CivitAI.</strong>${metaHtml ? ` ${metaHtml}` : ''}</div>
    <div class="fetch-summary-grid top-gap">
      <div>
        <strong>Found</strong>
        <div class="mini-chip-wrap top-gap">${found || '<span class="muted">Nothing useful was found yet.</span>'}</div>
      </div>
      <div>
        <strong>Missing</strong>
        <div class="mini-chip-wrap top-gap">${missing || '<span class="muted">No obvious gaps this time.</span>'}</div>
      </div>
    </div>
    ${warnings ? `<ul>${warnings}</ul>` : '<div class="fetch-ok top-gap">Anything missing stays editable. You can fill those fields in manually or continue without them.</div>'}
  `;
}

async function fetchFromCivitai() {
  const sourceUrl = byId('fetchUrlInput').value.trim() || byId('source_url').value.trim();
  if (!sourceUrl) {
    showFetchStatus('Please give a CivitAI URL first.', 'error');
    return;
  }

  if (hasMeaningfulData()) {
    const overwrite = window.confirm('This form already has data in it. Merge/overwrite with the fetched CivitAI info?');
    if (!overwrite) return;
  }

  byId('source_url').value = sourceUrl;
  const button = byId('fetchCivitaiBtn');
  const modalBtn = byId('submitFetchModalBtn');
  button.disabled = true;
  modalBtn.disabled = true;
  button.textContent = 'Fetching...';
  modalBtn.textContent = 'Fetching...';
  showFetchStatus('Talking to CivitAI, checking the API, and trying the first sample image page if needed...', 'info');

  try {
    const response = await fetch('/api/civitai/fetch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ source_url: sourceUrl }),
    });
    const result = await response.json();
    if (!response.ok) {
      showFetchStatus(escapeHtml(result.error || 'Fetch failed.'), 'error');
      return;
    }

    applyPrefill(result.prefill || {});
    const detection = result.registry_detection || {};
    const detectedCompat = (detection.additional_compatible || []).map((item) => item.id);
    if (detection.family?.id) {
      populateRegistrySelection({
        familyId: detection.family?.id,
        versionId: detection.version?.id || null,
        variantId: detection.variant?.id || null,
        compatibleFamilyIds: detectedCompat,
      });
    } else if (detectedCompat.length) {
      renderCompatibleFamilies(detectedCompat);
    }
    markMissingFields(result.missing_fields || []);
    showFetchStatus(buildFetchSummary(result), 'success');
    closeFetchModal();
    if (detection.unknown_registry) openRegistryWarning(detection);
  } catch (error) {
    showFetchStatus(escapeHtml(error.message || 'Fetch failed.'), 'error');
  } finally {
    button.disabled = false;
    modalBtn.disabled = false;
    button.textContent = 'Fetch from CivitAI';
    modalBtn.textContent = 'OK, fetch it';
  }
}

async function saveLora(event) {
  event.preventDefault();
  const payload = formPayload();
  const method = boot.mode === 'edit' ? 'PUT' : 'POST';
  const url = boot.mode === 'edit' ? `/api/loras/${boot.loraId}` : '/api/loras';

  if (boot.mode === 'create') {
    const dup = await duplicateCheck(payload);
    if (dup.duplicate && dup.existing?.id) {
      const goToUpdate = window.confirm('This LoRA already exists. Open the existing record to update it instead?');
      if (goToUpdate) {
        window.location.href = `/loras/${dup.existing.id}/edit`;
      }
      return;
    }
  }

  const response = await fetch(url, {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const result = await response.json();

  if (!response.ok) {
    if (response.status === 409 && result.existing_id) {
      const goToUpdate = window.confirm(`${result.error}\n\nOpen the existing LoRA to update it?`);
      if (goToUpdate) {
        window.location.href = `/loras/${result.existing_id}/edit`;
      }
      return;
    }
    alert(result.error || 'Saving failed.');
    return;
  }

  window.location.href = `/loras/${result.id}`;
}

async function deleteLora() {
  if (!boot.loraId) return;
  if (!window.confirm('Delete this LoRA record?')) return;
  const response = await fetch(`/api/loras/${boot.loraId}`, { method: 'DELETE' });
  if (response.ok) {
    window.location.href = '/';
  }
}

async function init() {
  const config = await loadConfig();
  registryFamilies = config.modelRegistry || [];
  const seed = boot.registry || {};
  const fallback = findRegistryMatch(seed.familyName, seed.versionName, seed.variantName) || {};
  populateRegistrySelection({
    familyId: seed.familyId || fallback.familyId,
    versionId: seed.versionId || fallback.versionId,
    variantId: seed.variantId || fallback.variantId,
    compatibleFamilyIds: seed.compatibleFamilyIds || [],
  });

  const triggerSeed = JSON.parse(byId('triggerList').dataset.triggers || '[]');
  triggerWords = triggerSeed;
  renderTriggers();

  byId('model_family_id').addEventListener('change', () => {
    populateVersionOptions();
    populateVariantOptions();
    renderCompatibleFamilies(getCompatibleFamilyIds());
    updateResolvedTarget();
  });
  byId('model_version_id').addEventListener('change', () => {
    populateVariantOptions();
    updateResolvedTarget();
  });
  byId('model_variant_id').addEventListener('change', updateResolvedTarget);

  byId('addTriggerBtn').addEventListener('click', () => {
    const input = byId('newTriggerInput');
    const value = input.value.trim();
    if (!value) return;
    if (!triggerWords.some((item) => item.toLowerCase() === value.toLowerCase())) {
      triggerWords.push(value);
      renderTriggers();
    }
    input.value = '';
    input.focus();
  });

  byId('newTriggerInput').addEventListener('keydown', (event) => {
    if (event.key === 'Enter') {
      event.preventDefault();
      byId('addTriggerBtn').click();
    }
  });

  byId('pasteTriggerBtn').addEventListener('click', () => {
    const pasted = window.prompt('Paste trigger words separated by commas, tabs, semicolons or new lines:');
    if (!pasted) return;
    parseTriggerList(pasted).forEach((word) => {
      if (!triggerWords.some((item) => item.toLowerCase() === word.toLowerCase())) {
        triggerWords.push(word);
      }
    });
    renderTriggers();
  });

  byId('fetchCivitaiBtn').addEventListener('click', openFetchModal);
  byId('submitFetchModalBtn').addEventListener('click', fetchFromCivitai);
  byId('cancelFetchModalBtn').addEventListener('click', closeFetchModal);
  byId('closeFetchModalBtn').addEventListener('click', closeFetchModal);
  byId('closeRegistryWarningBtn').addEventListener('click', closeRegistryWarning);
  byId('skipRegistryDetectedBtn').addEventListener('click', closeRegistryWarning);
  byId('addRegistryDetectedBtn').addEventListener('click', addDetectedRegistryEntry);

  document.querySelectorAll('[data-close-modal="true"]').forEach((el) => el.addEventListener('click', closeFetchModal));
  document.querySelectorAll('[data-close-registry-warning="true"]').forEach((el) => el.addEventListener('click', closeRegistryWarning));
  byId('loraForm').addEventListener('submit', saveLora);
  hideFetchStatus();

  if (boot.mode === 'edit') {
    byId('deleteBtn')?.addEventListener('click', deleteLora);
  }
}

init();
