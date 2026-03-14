function escapeHtml(text) {
  return String(text ?? '').replace(/[&<>"']/g, (m) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#039;' }[m]));
}

const elements = {
  searchInput: document.getElementById('searchInput'),
  filterBaseFamily: document.getElementById('filterBaseFamily'),
  filterContentRating: document.getElementById('filterContentRating'),
  filterFavorites: document.getElementById('filterFavorites'),
  showArchived: document.getElementById('showArchived'),
  overviewTableBody: document.getElementById('overviewTableBody'),
  statTotal: document.getElementById('statTotal'),
  statVisible: document.getElementById('statVisible'),
  statFavorites: document.getElementById('statFavorites'),
  statNsfw: document.getElementById('statNsfw'),
  exportCsvBtn: document.getElementById('exportCsvBtn'),
};

function getParams() {
  const params = new URLSearchParams();
  if (elements.searchInput.value.trim()) params.set('q', elements.searchInput.value.trim());
  if (elements.filterBaseFamily.value) params.set('base_family', elements.filterBaseFamily.value);
  if (elements.filterContentRating.value) params.set('content_rating', elements.filterContentRating.value);
  if (elements.filterFavorites.checked) params.set('favorite', 'true');
  if (elements.showArchived.checked) params.set('archived', 'true');
  return params;
}

function renderRows(rows) {
  if (!rows.length) {
    elements.overviewTableBody.innerHTML = '<tr><td colspan="7" class="empty-state">No LoRAs found for this filter.</td></tr>';
    return;
  }
  elements.overviewTableBody.innerHTML = rows.map((item) => {
    const registry = item.registry || {};
    const family = registry.family || item.base_family || 'Unknown';
    const version = registry.version || item.checkpoint_name || 'Unknown';
    const variant = registry.variant && !['Unknown', 'Default'].includes(registry.variant) ? registry.variant : '-';
    return `
      <tr data-id="${item.id}">
        <td><div class="table-name">${escapeHtml(item.display_name)}</div><div class="table-sub">${escapeHtml(item.actual_filename)}</div></td>
        <td>${escapeHtml(family)}</td>
        <td><div>${escapeHtml(version)}</div><div class="table-sub">${escapeHtml(variant)}</div></td>
        <td>${escapeHtml(item.type || 'Unknown')}</td>
        <td>${escapeHtml(item.content_rating || 'Unknown')}</td>
        <td>${escapeHtml(item.local_version || item.latest_known_version || '-')}</td>
        <td>${escapeHtml(item.source_name || 'Unknown')}</td>
      </tr>
    `;
  }).join('');
  elements.overviewTableBody.querySelectorAll('tr[data-id]').forEach((row) => {
    row.addEventListener('click', () => {
      window.location.href = `/loras/${row.dataset.id}`;
    });
  });
}

async function loadOverview() {
  const response = await fetch(`/api/overview?${getParams().toString()}`);
  const data = await response.json();
  elements.statTotal.textContent = data.total ?? 0;
  elements.statVisible.textContent = data.visible ?? 0;
  elements.statFavorites.textContent = data.favorites ?? 0;
  elements.statNsfw.textContent = data.nsfwLike ?? 0;
  renderRows(data.rows || []);
}

function exportCsv() {
  window.open(`/api/export.csv?${getParams().toString()}`, '_blank');
}

[elements.searchInput, elements.filterBaseFamily, elements.filterContentRating, elements.filterFavorites, elements.showArchived]
  .forEach((el) => el.addEventListener('input', loadOverview));
elements.exportCsvBtn.addEventListener('click', exportCsv);
loadOverview();
