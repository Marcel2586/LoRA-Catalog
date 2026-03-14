# LoRA Catalog v1 alpha 4 clean share

This build is prepared as a clean tester/share package.

## Important
- No personal database is included
- No API keys are included
- No user configuration is included
- No logs, caches, or backups are included
- On first launch, the app creates a new empty catalog in the user data folder

## Basic use
1. Run `install.bat`
2. Run `start.bat`
3. Open `http://127.0.0.1:5001/` if the browser does not open automatically

## Default user data location
- `%USERPROFILE%\.lora_catalog_data`
- config file: `%USERPROFILE%\.lora_catalog_config.json`

---

# LoRA Catalog v1 alpha 3

Windows-friendly Flask app for tracking LoRAs, prompts, compatibility, and model registry data.

## What's new in alpha 3
- smarter registry detection with alias/canonical parsing
- `flux1d` style names now resolve more cleanly to canonical FLUX targets
- `SDXL + Pony` imports now prefer one primary family and mark the other as **also compatible with**
- `Z-Image`, `Z-Image-Turbo`, `Z-Image-Edit`, and `Z-Image-Omni-Base` are treated as separate registry families
- user data folder, backup zip, and backup import from Settings remain included

## Quick start
1. Run `install.bat` once.
2. Run `start.bat`.
3. Open the local address shown in the console.

## Notes
- User data can live outside the version folder.
- Settings lets you move the active data folder, create backup zips, and import them again later.
- CivitAI fetch can prefill fields, detect unknown model entries, and let you add them to the Model Registry.
