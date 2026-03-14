const form = document.getElementById('settingsForm');
const keyInput = document.getElementById('civitai_api_key');
const dataDirInput = document.getElementById('data_dir');
const currentDataDir = document.getElementById('currentDataDir');
const browseDataDirBtn = document.getElementById('browseDataDirBtn');
const applyDataDirBtn = document.getElementById('applyDataDirBtn');
const createBackupBtn = document.getElementById('createBackupBtn');
const importBackupBtn = document.getElementById('importBackupBtn');

async function postJson(url, payload = {}) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || 'Request failed.');
  return result;
}

form?.addEventListener('submit', async (event) => {
  event.preventDefault();
  try {
    const result = await postJson('/api/settings', { civitai_api_key: keyInput.value.trim() });
    alert(result.civitai_api_key_exists
      ? `CivitAI API key saved locally: ${result.civitai_api_key_masked}`
      : 'CivitAI API key removed.');
    window.location.reload();
  } catch (error) {
    alert(error.message || 'Saving settings failed.');
  }
});

browseDataDirBtn?.addEventListener('click', async () => {
  try {
    const result = await postJson('/api/settings/select-data-dir');
    if (result.cancelled) return;
    dataDirInput.value = result.selected_path || dataDirInput.value;
  } catch (error) {
    alert(error.message || 'Could not open the folder picker.');
  }
});

applyDataDirBtn?.addEventListener('click', async () => {
  if (!dataDirInput.value.trim()) {
    alert('Choose a folder first.');
    return;
  }
  const ok = window.confirm('Copy the current catalog database to this folder and start using it as the user data location?');
  if (!ok) return;
  try {
    const result = await postJson('/api/settings/change-data-dir', { data_dir: dataDirInput.value.trim() });
    currentDataDir.textContent = result.data_dir || dataDirInput.value.trim();
    dataDirInput.value = result.data_dir || dataDirInput.value.trim();
    alert(result.message || 'User data folder updated.');
  } catch (error) {
    alert(error.message || 'Could not change the user data folder.');
  }
});

createBackupBtn?.addEventListener('click', async () => {
  try {
    const selectResult = await postJson('/api/settings/backup/select-save-path');
    if (selectResult.cancelled || !selectResult.selected_path) return;
    const result = await postJson('/api/settings/backup/create', { zip_path: selectResult.selected_path });
    alert(`Backup zip created:\n${result.zip_path}`);
  } catch (error) {
    alert(error.message || 'Could not create a backup zip.');
  }
});

importBackupBtn?.addEventListener('click', async () => {
  const ok = window.confirm('Importing a backup will overwrite the current database in the selected user data folder. Continue?');
  if (!ok) return;
  try {
    const selectResult = await postJson('/api/settings/backup/select-import-file');
    if (selectResult.cancelled || !selectResult.selected_path) return;
    const result = await postJson('/api/settings/backup/import', { zip_path: selectResult.selected_path });
    alert(`${result.message}\n\nLoaded from:\n${selectResult.selected_path}`);
    window.location.reload();
  } catch (error) {
    alert(error.message || 'Could not import the backup zip.');
  }
});
