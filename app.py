from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import date
from html import unescape
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse, urljoin

import requests
from flask import Flask, Response, jsonify, render_template, request, url_for

BASE_DIR = Path(__file__).resolve().parent
PACKAGED_DB_PATH = BASE_DIR / 'lora_catalog.db'
APP_CONFIG_PATH = Path.home() / '.lora_catalog_config.json'
DEFAULT_USER_DATA_DIR = Path.home() / '.lora_catalog_data'


def load_app_config() -> dict[str, Any]:
    if APP_CONFIG_PATH.exists():
        try:
            return json.loads(APP_CONFIG_PATH.read_text(encoding='utf-8'))
        except Exception:
            return {}
    return {}


def save_app_config(config: dict[str, Any]) -> None:
    APP_CONFIG_PATH.write_text(json.dumps(config, indent=2), encoding='utf-8')


def get_configured_user_data_dir() -> Path:
    config = load_app_config()
    raw = str(config.get('data_dir') or '').strip()
    return Path(raw).expanduser() if raw else DEFAULT_USER_DATA_DIR


def apply_user_data_dir(path: Path) -> None:
    global USER_DATA_DIR, DB_PATH
    USER_DATA_DIR = path.expanduser()
    DB_PATH = USER_DATA_DIR / 'lora_catalog.db'


def update_user_data_dir(path: str | Path) -> Path:
    resolved = Path(path).expanduser()
    config = load_app_config()
    config['data_dir'] = str(resolved)
    save_app_config(config)
    apply_user_data_dir(resolved)
    return resolved


apply_user_data_dir(get_configured_user_data_dir())

app = Flask(__name__)


def safe_tk_call(kind: str, **kwargs: Any) -> str:
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception as exc:
        raise ValueError(f'Native file dialog is not available on this system: {exc}')
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    try:
        if kind == 'directory':
            return str(filedialog.askdirectory(**kwargs) or '')
        if kind == 'open_file':
            return str(filedialog.askopenfilename(**kwargs) or '')
        if kind == 'save_file':
            return str(filedialog.asksaveasfilename(**kwargs) or '')
        raise ValueError('Unknown file dialog request.')
    finally:
        root.destroy()


def create_backup_zip(zip_path: Path) -> Path:
    ensure_user_data_store()
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
        if DB_PATH.exists():
            zf.write(DB_PATH, arcname='lora_catalog.db')
        if APP_CONFIG_PATH.exists():
            zf.write(APP_CONFIG_PATH, arcname='config.json')
    return zip_path


def import_backup_zip(zip_path: Path) -> Path:
    if not zip_path.exists():
        raise ValueError('Backup zip not found.')
    USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir = Path(tempfile.mkdtemp(prefix='lora_catalog_import_'))
    try:
        with zipfile.ZipFile(zip_path, 'r') as zf:
            zf.extractall(tmp_dir)
        extracted_db = tmp_dir / 'lora_catalog.db'
        if not extracted_db.exists():
            raise ValueError('This backup zip does not contain lora_catalog.db.')
        shutil.copy2(extracted_db, DB_PATH)
        extracted_config = tmp_dir / 'config.json'
        if extracted_config.exists():
            try:
                cfg = json.loads(extracted_config.read_text(encoding='utf-8'))
                cfg['data_dir'] = str(USER_DATA_DIR)
                save_app_config(cfg)
            except Exception:
                pass
        return DB_PATH
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

BASE_FAMILIES: dict[str, list[str]] = {
    'Unknown': ['Unknown'],
    'Flux': ['Unknown', 'Flux Dev', 'Flux Schnell', 'Flux Fill', 'Flux Redux', 'Other'],
    'SDXL': ['Unknown', 'SDXL Base 1.0', 'Juggernaut XL', 'RealVisXL', 'DreamShaper XL', 'Pony Diffusion V6 XL', 'Pony Realism', 'Illustrious XL', 'Other'],
    'SD 1.5': ['Unknown', 'SD 1.5', 'Anything V4.5', 'Realistic Vision', 'Other'],
    'Pony': ['Unknown', 'Pony Diffusion V6 XL', 'Pony Realism', 'Other'],
    'Illustrious': ['Unknown', 'Illustrious XL', 'Other'],
    'Wan': ['Unknown', 'Wan', 'Wan 2.1', 'Wan 2.2', 'Other'],
    'Hunyuan': ['Unknown', 'Hunyuan', 'Hunyuan Video', 'Other'],
    'LTX': ['Unknown', 'LTX', 'LTX 2.3', 'Other'],
    'Z-Image': ['Unknown', 'Z-Image Foundation', 'Other'],
    'Z-Image-Turbo': ['Unknown', 'Z-Image-Turbo', 'Other'],
    'Z-Image-Edit': ['Unknown', 'Z-Image-Edit', 'Other'],
    'Z-Image-Omni-Base': ['Unknown', 'Z-Image-Omni-Base', 'Other'],
    'Other': ['Unknown', 'Other'],
}

DEFAULT_MODEL_REGISTRY: list[dict[str, Any]] = [
    {
        'family': 'Unknown',
        'description': 'Fallback compatibility group when the exact model is still unknown.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
        ],
    },
    {
        'family': 'Flux',
        'description': 'Black Forest Labs FLUX family and related variants.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'Flux Dev', 'variants': ['Default']},
            {'name': 'Flux Schnell', 'variants': ['Default']},
            {'name': 'Flux Fill', 'variants': ['Default']},
            {'name': 'Flux Redux', 'variants': ['Default']},
        ],
    },
    {
        'family': 'Wan',
        'description': 'Wan family. Versions matter for LoRA compatibility.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'Wan', 'variants': ['Default']},
            {'name': 'Wan 2.1', 'variants': ['Default']},
            {'name': 'Wan 2.2', 'variants': ['Default']},
        ],
    },
    {
        'family': 'Hunyuan',
        'description': 'Tencent Hunyuan family.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'Hunyuan', 'variants': ['Default']},
            {'name': 'Hunyuan Video', 'variants': ['Default']},
        ],
    },
    {
        'family': 'LTX',
        'description': 'LTX family with explicit release separation.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'LTX', 'variants': ['Default']},
            {'name': 'LTX 2.3', 'variants': ['Default']},
        ],
    },
    {
        'family': 'SDXL',
        'description': 'General SDXL family entries.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'SDXL Base 1.0', 'variants': ['Default']},
            {'name': 'Juggernaut XL', 'variants': ['Default']},
            {'name': 'RealVisXL', 'variants': ['Default']},
            {'name': 'DreamShaper XL', 'variants': ['Default']},
        ],
    },
    {
        'family': 'SD 1.5',
        'description': 'Stable Diffusion 1.x family and close descendants.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'SD 1.5', 'variants': ['Default']},
            {'name': 'Anything V4.5', 'variants': ['Default']},
            {'name': 'Realistic Vision', 'variants': ['Default']},
        ],
    },
    {
        'family': 'Pony',
        'description': 'Pony-focused family entries when tracked separately.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'Pony Diffusion V6 XL', 'variants': ['Default']},
            {'name': 'Pony Realism', 'variants': ['Default']},
        ],
    },
    {
        'family': 'Illustrious',
        'description': 'Illustrious family entries when tracked separately.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'Illustrious XL', 'variants': ['Default']},
        ],
    },
    {
        'family': 'Z-Image',
        'description': 'Z-Image foundation model family.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'Z-Image Foundation', 'variants': ['Default']},
        ],
    },
    {
        'family': 'Z-Image-Turbo',
        'description': 'Z-Image-Turbo is tracked separately from the Z-Image foundation model.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'Z-Image-Turbo', 'variants': ['Default']},
        ],
    },
    {
        'family': 'Z-Image-Edit',
        'description': 'Edit-focused Z-Image line tracked separately from image generation.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'Z-Image-Edit', 'variants': ['Default']},
        ],
    },
    {
        'family': 'Z-Image-Omni-Base',
        'description': 'Omni-base Z-Image line tracked separately.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'Z-Image-Omni-Base', 'variants': ['Default']},
        ],
    },
    {
        'family': 'Other',
        'description': 'Catch-all bucket for custom or not-yet-modeled families.',
        'versions': [
            {'name': 'Unknown', 'variants': ['Unknown']},
            {'name': 'Other', 'variants': ['Default']},
        ],
    },
]

ALIAS_RULES: list[dict[str, Any]] = [
    {'family': 'Z-Image-Turbo', 'version': 'Z-Image-Turbo', 'variant': 'Default', 'patterns': [r'z[- ]?image[- ]?turbo', r'\bzimageturbo\b']},
    {'family': 'Z-Image-Edit', 'version': 'Z-Image-Edit', 'variant': 'Default', 'patterns': [r'z[- ]?image[- ]?edit', r'\bzimageedit\b']},
    {'family': 'Z-Image-Omni-Base', 'version': 'Z-Image-Omni-Base', 'variant': 'Default', 'patterns': [r'z[- ]?image[- ]?omni[- ]?base', r'\bzimageomnibase\b']},
    {'family': 'Z-Image', 'version': 'Z-Image Foundation', 'variant': 'Default', 'patterns': [r'z[- ]?image foundation', r'z[- ]?image']},
    {'family': 'Flux', 'version': 'Flux Dev', 'variant': 'Default', 'patterns': [r'flux\.?1?\s*dev', r'flux1d', r'flux\s*1\s*d', r'\bfluxd\b']},
    {'family': 'Flux', 'version': 'Flux Schnell', 'variant': 'Default', 'patterns': [r'flux\s*schnell']},
    {'family': 'Flux', 'version': 'Flux Fill', 'variant': 'Default', 'patterns': [r'flux\s*fill']},
    {'family': 'Flux', 'version': 'Flux Redux', 'variant': 'Default', 'patterns': [r'flux\s*redux']},
    {'family': 'Wan', 'version': 'Wan 2.2', 'variant': 'Default', 'patterns': [r'wan\s*2\.?2', r'wan22']},
    {'family': 'Wan', 'version': 'Wan 2.1', 'variant': 'Default', 'patterns': [r'wan\s*2\.?1', r'wan21']},
    {'family': 'Wan', 'version': 'Wan', 'variant': 'Default', 'patterns': [r'\bwan\b']},
    {'family': 'LTX', 'version': 'LTX 2.3', 'variant': 'Default', 'patterns': [r'ltx\s*2\.?3', r'ltx23']},
    {'family': 'LTX', 'version': 'LTX', 'variant': 'Default', 'patterns': [r'\bltx\b']},
    {'family': 'Hunyuan', 'version': 'Hunyuan Video', 'variant': 'Default', 'patterns': [r'hunyuan\s*video']},
    {'family': 'Hunyuan', 'version': 'Hunyuan', 'variant': 'Default', 'patterns': [r'\bhunyuan\b']},
    {'family': 'SDXL', 'version': 'Unknown', 'variant': 'Unknown', 'patterns': [r'\bsdxl\b', r'stable diffusion xl'], 'compatible_with': ['Pony']},
    {'family': 'Pony', 'version': 'Unknown', 'variant': 'Unknown', 'patterns': [r'\bpony\b'], 'compatible_with': ['SDXL']},
]

TYPE_OPTIONS = ['Character', 'Style', 'Clothing', 'Pose', 'Concept', 'Utility', 'Environment', 'Unknown']
CONTENT_OPTIONS = ['SFW', 'Suggestive', 'NSFW', 'Extreme', 'Unknown']
SOURCE_OPTIONS = ['CivitAI', 'HuggingFace', 'Own trained', 'Manual download', 'Friend', 'Unknown']
CONFIDENCE_OPTIONS = ['Confirmed', 'Likely', 'Guess', 'Unknown']
STRENGTH_SOURCE_OPTIONS = ['CivitAI', 'Creator notes', 'My testing', 'Estimated', 'Unknown']
UPDATE_STATUS_OPTIONS = ['Up to date', 'Update available', 'Not checked', 'Unknown']
SOURCE_STATUS_OPTIONS = ['Active', 'Broken', 'Removed', 'Unknown']


def ensure_user_data_store() -> None:
    USER_DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not DB_PATH.exists() and PACKAGED_DB_PATH.exists():
        shutil.copy2(PACKAGED_DB_PATH, DB_PATH)


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def init_db() -> None:
    ensure_user_data_store()
    conn = get_connection()
    conn.executescript(
        '''
        CREATE TABLE IF NOT EXISTS loras (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            display_name TEXT NOT NULL,
            actual_filename TEXT NOT NULL,
            type TEXT DEFAULT 'Unknown',
            content_rating TEXT DEFAULT 'Unknown',
            source_name TEXT DEFAULT 'Unknown',
            source_url TEXT,
            download_url TEXT,
            source_status TEXT DEFAULT 'Unknown',
            base_family TEXT DEFAULT 'Unknown',
            checkpoint_name TEXT DEFAULT 'Unknown',
            compatibility_confidence TEXT DEFAULT 'Unknown',
            local_version TEXT,
            latest_known_version TEXT,
            update_status TEXT DEFAULT 'Unknown',
            last_checked TEXT,
            recommended_strength_min REAL,
            recommended_strength_max REAL,
            strength_sweet_spot REAL,
            strength_source TEXT DEFAULT 'Unknown',
            my_preferred_strength REAL,
            primary_trigger TEXT,
            source_example_prompt TEXT,
            source_negative_prompt TEXT,
            my_adapted_prompt TEXT,
            usage_notes TEXT,
            notes TEXT,
            favorite INTEGER DEFAULT 0,
            archived INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS trigger_words (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lora_id INTEGER NOT NULL,
            trigger_text TEXT NOT NULL,
            sort_order INTEGER DEFAULT 0,
            FOREIGN KEY (lora_id) REFERENCES loras(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS app_settings (
            setting_key TEXT PRIMARY KEY,
            setting_value TEXT,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS model_families (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            description TEXT DEFAULT '',
            sort_order INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS model_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            sort_order INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(family_id, name),
            FOREIGN KEY (family_id) REFERENCES model_families(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS model_variants (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            version_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            sort_order INTEGER DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(version_id, name),
            FOREIGN KEY (version_id) REFERENCES model_versions(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS lora_compatible_families (
            lora_id INTEGER NOT NULL,
            family_id INTEGER NOT NULL,
            sort_order INTEGER DEFAULT 0,
            PRIMARY KEY (lora_id, family_id),
            FOREIGN KEY (lora_id) REFERENCES loras(id) ON DELETE CASCADE,
            FOREIGN KEY (family_id) REFERENCES model_families(id) ON DELETE CASCADE
        );
        '''
    )
    ensure_lora_schema(conn)
    sync_model_registry(conn)
    backfill_lora_registry(conn)
    conn.commit()

    count = conn.execute('SELECT COUNT(*) FROM loras').fetchone()[0]
    if count == 0:
        seed_demo_data(conn)
    conn.close()



def ensure_column(conn: sqlite3.Connection, table_name: str, column_name: str, definition: str) -> None:
    columns = {row['name'] for row in conn.execute(f'PRAGMA table_info({table_name})').fetchall()}
    if column_name not in columns:
        conn.execute(f'ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}')


def ensure_lora_schema(conn: sqlite3.Connection) -> None:
    ensure_column(conn, 'loras', 'model_family_id', 'INTEGER REFERENCES model_families(id)')
    ensure_column(conn, 'loras', 'model_version_id', 'INTEGER REFERENCES model_versions(id)')
    ensure_column(conn, 'loras', 'model_variant_id', 'INTEGER REFERENCES model_variants(id)')


def sync_model_registry(conn: sqlite3.Connection) -> None:
    for family_index, family in enumerate(DEFAULT_MODEL_REGISTRY, start=1):
        row = conn.execute('SELECT id FROM model_families WHERE lower(name) = lower(?)', (family['family'],)).fetchone()
        if row is None:
            cur = conn.execute(
                'INSERT INTO model_families (name, description, sort_order, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)',
                (family['family'], family.get('description', ''), family_index),
            )
            family_id = cur.lastrowid
        else:
            family_id = row['id']
            conn.execute(
                'UPDATE model_families SET description = CASE WHEN COALESCE(description, "") = "" THEN ? ELSE description END, sort_order = CASE WHEN sort_order = 0 OR sort_order > ? THEN ? ELSE sort_order END, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
                (family.get('description', ''), family_index, family_index, family_id),
            )
        for version_index, version in enumerate(family.get('versions', []), start=1):
            row = conn.execute('SELECT id FROM model_versions WHERE family_id = ? AND lower(name) = lower(?)', (family_id, version['name'])).fetchone()
            if row is None:
                cur = conn.execute(
                    'INSERT INTO model_versions (family_id, name, sort_order, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)',
                    (family_id, version['name'], version_index),
                )
                version_id = cur.lastrowid
            else:
                version_id = row['id']
            for variant_index, variant in enumerate(version.get('variants', []) or ['Default'], start=1):
                row = conn.execute('SELECT id FROM model_variants WHERE version_id = ? AND lower(name) = lower(?)', (version_id, variant)).fetchone()
                if row is None:
                    conn.execute(
                        'INSERT INTO model_variants (version_id, name, sort_order, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)',
                        (version_id, variant, variant_index),
                    )


def get_registry_tree(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    families = conn.execute(
        'SELECT id, name, description FROM model_families ORDER BY sort_order ASC, lower(name) ASC'
    ).fetchall()
    family_ids = [row['id'] for row in families]
    versions_by_family: dict[int, list[dict[str, Any]]] = {fid: [] for fid in family_ids}
    variants_by_version: dict[int, list[dict[str, Any]]] = {}
    if family_ids:
        marks = ','.join('?' for _ in family_ids)
        versions = conn.execute(
            f'SELECT id, family_id, name FROM model_versions WHERE family_id IN ({marks}) ORDER BY sort_order ASC, lower(name) ASC',
            family_ids,
        ).fetchall()
        version_ids = [row['id'] for row in versions]
        if version_ids:
            marks = ','.join('?' for _ in version_ids)
            variants = conn.execute(
                f'SELECT id, version_id, name FROM model_variants WHERE version_id IN ({marks}) ORDER BY sort_order ASC, lower(name) ASC',
                version_ids,
            ).fetchall()
            for row in variants:
                variants_by_version.setdefault(row['version_id'], []).append(row_to_dict(row))
        for row in versions:
            item = row_to_dict(row)
            item['variants'] = variants_by_version.get(row['id'], [])
            versions_by_family.setdefault(row['family_id'], []).append(item)
    tree = []
    for family in families:
        item = row_to_dict(family)
        item['versions'] = versions_by_family.get(family['id'], [])
        tree.append(item)
    return tree


def family_name_from_registry(conn: sqlite3.Connection, family_id: int | None) -> str:
    if not family_id:
        return 'Unknown'
    row = conn.execute('SELECT name FROM model_families WHERE id = ?', (family_id,)).fetchone()
    return str(row['name']) if row else 'Unknown'


def version_name_from_registry(conn: sqlite3.Connection, version_id: int | None) -> str:
    if not version_id:
        return 'Unknown'
    row = conn.execute('SELECT name FROM model_versions WHERE id = ?', (version_id,)).fetchone()
    return str(row['name']) if row else 'Unknown'


def variant_name_from_registry(conn: sqlite3.Connection, variant_id: int | None) -> str:
    if not variant_id:
        return 'Unknown'
    row = conn.execute('SELECT name FROM model_variants WHERE id = ?', (variant_id,)).fetchone()
    return str(row['name']) if row else 'Unknown'


def ensure_registry_path(conn: sqlite3.Connection, family_name: str, version_name: str, variant_name: str) -> tuple[int | None, int | None, int | None]:
    family_name = (family_name or 'Unknown').strip() or 'Unknown'
    version_name = (version_name or 'Unknown').strip() or 'Unknown'
    variant_name = (variant_name or 'Unknown').strip() or 'Unknown'

    row = conn.execute('SELECT id FROM model_families WHERE lower(name) = lower(?)', (family_name,)).fetchone()
    if row is None:
        cur = conn.execute(
            'INSERT INTO model_families (name, description, sort_order, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)',
            (family_name, '', 9999),
        )
        family_id = cur.lastrowid
    else:
        family_id = row['id']

    row = conn.execute(
        'SELECT id FROM model_versions WHERE family_id = ? AND lower(name) = lower(?)',
        (family_id, version_name),
    ).fetchone()
    if row is None:
        cur = conn.execute(
            'INSERT INTO model_versions (family_id, name, sort_order, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)',
            (family_id, version_name, 9999),
        )
        version_id = cur.lastrowid
    else:
        version_id = row['id']

    row = conn.execute(
        'SELECT id FROM model_variants WHERE version_id = ? AND lower(name) = lower(?)',
        (version_id, variant_name),
    ).fetchone()
    if row is None:
        cur = conn.execute(
            'INSERT INTO model_variants (version_id, name, sort_order, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)',
            (version_id, variant_name, 9999),
        )
        variant_id = cur.lastrowid
    else:
        variant_id = row['id']
    return family_id, version_id, variant_id


def split_checkpoint_parts(base_family: str | None, checkpoint_name: str | None) -> tuple[str, str, str]:
    family = (base_family or 'Unknown').strip() or 'Unknown'
    checkpoint = (checkpoint_name or '').strip()
    if not checkpoint or checkpoint == 'Unknown':
        return family, 'Unknown', 'Unknown'
    version = checkpoint
    variant = 'Default'
    separators = [' / ', ' - ', ' | ', ': ']
    for sep in separators:
        if sep in checkpoint:
            left, right = checkpoint.split(sep, 1)
            version = left.strip() or checkpoint
            variant = right.strip() or 'Default'
            break
    return family, version or 'Unknown', variant or 'Default'


def backfill_lora_registry(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        'SELECT id, base_family, checkpoint_name, model_family_id, model_version_id, model_variant_id FROM loras'
    ).fetchall()
    for row in rows:
        if row['model_family_id'] and row['model_version_id']:
            continue
        family, version, variant = split_checkpoint_parts(row['base_family'], row['checkpoint_name'])
        family_id, version_id, variant_id = ensure_registry_path(conn, family, version, variant)
        conn.execute(
            '''
            UPDATE loras
            SET model_family_id = ?, model_version_id = ?, model_variant_id = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            ''',
            (family_id, version_id, variant_id, row['id']),
        )


def get_registry_label(conn: sqlite3.Connection, family_id: int | None, version_id: int | None, variant_id: int | None) -> dict[str, str]:
    family = family_name_from_registry(conn, family_id)
    version = version_name_from_registry(conn, version_id)
    variant = variant_name_from_registry(conn, variant_id)
    parts = [family]
    if version and version != 'Unknown' and version.lower() != family.lower():
        parts.append(version)
    if variant and variant not in ('Unknown', 'Default'):
        parts.append(variant)
    return {
        'family': family,
        'version': version,
        'variant': variant,
        'label': ' / '.join(parts) if parts else 'Unknown',
    }


def get_family_id_by_name(conn: sqlite3.Connection, family_name: str) -> int | None:
    row = conn.execute('SELECT id FROM model_families WHERE lower(name) = lower(?)', (family_name,)).fetchone()
    return None if row is None else int(row['id'])


def get_compatible_families(conn: sqlite3.Connection, lora_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        '''
        SELECT f.id, f.name
        FROM lora_compatible_families lcf
        JOIN model_families f ON f.id = lcf.family_id
        WHERE lcf.lora_id = ?
        ORDER BY lcf.sort_order ASC, lower(f.name) ASC
        ''',
        (lora_id,),
    ).fetchall()
    return [row_to_dict(r) for r in rows]


def replace_compatible_families(conn: sqlite3.Connection, lora_id: int, family_ids: list[int]) -> None:
    conn.execute('DELETE FROM lora_compatible_families WHERE lora_id = ?', (lora_id,))
    seen: set[int] = set()
    for idx, family_id in enumerate(family_ids, start=1):
        if not family_id or family_id in seen:
            continue
        seen.add(int(family_id))
        conn.execute(
            'INSERT INTO lora_compatible_families (lora_id, family_id, sort_order) VALUES (?, ?, ?)',
            (lora_id, int(family_id), idx),
        )


def canonical_text(value: str | None) -> str:
    text = str(value or '').lower().strip()
    text = text.replace('_', ' ').replace('-', ' ')
    text = re.sub(r'([a-z])([0-9])', r'\1 \2', text)
    text = re.sub(r'([0-9])([a-z])', r'\1 \2', text)
    text = re.sub(r'\s+', ' ', text)
    return text.strip()


def find_alias_match(haystacks: list[str]) -> dict[str, Any] | None:
    merged = ' | '.join(canonical_text(item) for item in haystacks if item)
    if not merged:
        return None
    for rule in ALIAS_RULES:
        for pattern in rule.get('patterns', []):
            if re.search(pattern, merged, flags=re.I):
                return rule
    return None


def detect_ordered_family_mentions(haystacks: list[str]) -> list[str]:
    merged = ' | '.join(canonical_text(item) for item in haystacks if item)
    hits: list[tuple[int, str]] = []
    family_patterns = {
        'SDXL': [r'\bsdxl\b', r'stable diffusion xl'],
        'Pony': [r'\bpony\b'],
        'Flux': [r'\bflux\b'],
        'Wan': [r'\bwan\b'],
        'LTX': [r'\bltx\b'],
        'Hunyuan': [r'\bhunyuan\b'],
        'Z-Image-Turbo': [r'z image turbo', r'zimageturbo'],
        'Z-Image-Edit': [r'z image edit', r'zimageedit'],
        'Z-Image-Omni-Base': [r'z image omni base', r'zimageomnibase'],
        'Z-Image': [r'z image foundation', r'\bz image\b', r'\bzimage\b'],
    }
    for family_name, patterns in family_patterns.items():
        for pattern in patterns:
            match = re.search(pattern, merged, flags=re.I)
            if match:
                hits.append((match.start(), family_name))
                break
    hits.sort(key=lambda item: item[0])
    ordered: list[str] = []
    for _, family_name in hits:
        if family_name not in ordered:
            ordered.append(family_name)
    return ordered


def get_registry_version_id(conn: sqlite3.Connection, family_id: int | None, version_name: str | None) -> int | None:
    if not family_id or not version_name:
        return None
    row = conn.execute('SELECT id FROM model_versions WHERE family_id = ? AND lower(name) = lower(?)', (family_id, version_name)).fetchone()
    return None if row is None else int(row['id'])


def get_registry_variant_id(conn: sqlite3.Connection, version_id: int | None, variant_name: str | None) -> int | None:
    if not version_id or not variant_name:
        return None
    row = conn.execute('SELECT id FROM model_variants WHERE version_id = ? AND lower(name) = lower(?)', (version_id, variant_name)).fetchone()
    return None if row is None else int(row['id'])


def is_generic_unknown_version(version_name: str, family_name: str, display_name: str, local_version: str) -> bool:
    value = (version_name or '').strip()
    if value in ('', 'Unknown'):
        return True
    compact = canonical_text(value)
    family_compact = canonical_text(family_name)
    if compact == family_compact:
        return True
    if family_compact and compact in {family_compact + ' default', family_compact + ' unknown'}:
        return True
    if local_version and compact == canonical_text(local_version):
        return True
    if compact and compact in canonical_text(display_name) and len(compact) > 12:
        return True
    return False


def detect_additional_family_names(conn: sqlite3.Connection, haystacks: list[str], primary_family_name: str) -> list[str]:
    ordered = detect_ordered_family_mentions(haystacks)
    primary = str(primary_family_name or '')
    names = [name for name in ordered if name not in ('Unknown', 'Other') and name.lower() != primary.lower()]
    if primary.lower() == 'sdxl' and 'Pony' in names:
        return ['Pony']
    if primary.lower() == 'pony' and 'SDXL' in names:
        return ['SDXL']
    if primary.startswith('Z-Image'):
        return []
    return names


def detect_primary_and_additional_families(conn: sqlite3.Connection, prefill: dict[str, Any], metadata: dict[str, Any]) -> tuple[str, list[str]]:
    haystacks = [
        str(prefill.get('display_name') or ''),
        str(prefill.get('actual_filename') or ''),
        str(metadata.get('base_model') or ''),
        str(prefill.get('checkpoint_name') or ''),
    ]
    alias = find_alias_match(haystacks)
    primary_family = str(alias.get('family') if alias else (prefill.get('base_family') or 'Unknown')).strip() or 'Unknown'
    additional = list(alias.get('compatible_with') or []) if alias else []
    for family_name in detect_additional_family_names(conn, haystacks, primary_family):
        if family_name not in additional:
            additional.append(family_name)
    return primary_family, additional


def seed_demo_data(conn: sqlite3.Connection) -> None:
    cur = conn.execute(
        '''
        INSERT INTO loras (
            display_name, actual_filename, type, content_rating, source_name, source_url,
            base_family, checkpoint_name, compatibility_confidence, local_version,
            latest_known_version, update_status, recommended_strength_min,
            recommended_strength_max, strength_sweet_spot, strength_source,
            my_preferred_strength, primary_trigger, source_example_prompt,
            usage_notes, notes, favorite
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        (
            'Total Awareness Relaxation',
            'lora-000008.TA_trained.safetensors',
            'Style',
            'SFW',
            'CivitAI',
            'https://civitai.com/',
            'Flux',
            'Unknown',
            'Likely',
            'Unknown',
            'Unknown',
            'Not checked',
            0.7,
            1.0,
            0.85,
            'Estimated',
            0.8,
            'total awareness relaxation',
            'soft portrait, calm expression, subtle lighting, total awareness relaxation',
            'Probably Flux. Needs verification. Keep the weight under 1.0.',
            'Recovered from older list. Good placeholder example entry.',
            1,
        ),
    )
    lora_id = cur.lastrowid
    for idx, text in enumerate(['soft expression', 'calm mood', 'subtle lighting'], start=1):
        conn.execute(
            'INSERT INTO trigger_words (lora_id, trigger_text, sort_order) VALUES (?, ?, ?)',
            (lora_id, text, idx),
        )

    cur = conn.execute(
        '''
        INSERT INTO loras (
            display_name, actual_filename, type, content_rating, source_name, source_url,
            base_family, checkpoint_name, compatibility_confidence, recommended_strength_min,
            recommended_strength_max, strength_sweet_spot, strength_source, primary_trigger,
            source_example_prompt, usage_notes, notes
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        (
            'Detailed Imperfect Skin, Faces and Torso for FLUX',
            'detailed_imperfect_skin_flux.safetensors',
            'Style',
            'SFW',
            'CivitAI',
            'https://civitai.com/',
            'Flux',
            'Flux Dev',
            'Confirmed',
            0.6,
            0.9,
            0.75,
            'CivitAI',
            'Detailed imperfect skin, faces and torso for FLUX',
            'portrait photography, natural skin texture, pores, freckles, subtle imperfections, realistic lighting',
            'Strong skin detail LoRA. Great for realism. Watch for overbaking above 1.0.',
            'Demo entry based on your example trigger style.',
        ),
    )
    lora_id = cur.lastrowid
    triggers = [
        'Skin imperfections',
        'Freckles',
        'moles',
        'natural blemishes',
        'Rough skin texture',
        'Acne',
        'stretch marks',
    ]
    for idx, text in enumerate(triggers, start=1):
        conn.execute(
            'INSERT INTO trigger_words (lora_id, trigger_text, sort_order) VALUES (?, ?, ?)',
            (lora_id, text, idx),
        )
    conn.commit()


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


def get_common_template_data() -> dict[str, Any]:
    return {
        'base_families': BASE_FAMILIES,
        'type_options': TYPE_OPTIONS,
        'content_options': CONTENT_OPTIONS,
        'source_options': SOURCE_OPTIONS,
        'confidence_options': CONFIDENCE_OPTIONS,
        'strength_source_options': STRENGTH_SOURCE_OPTIONS,
        'update_status_options': UPDATE_STATUS_OPTIONS,
        'source_status_options': SOURCE_STATUS_OPTIONS,
        'user_data_dir': str(USER_DATA_DIR),
        'release_version': 'v1 alpha 3',
    }


def build_lora_query(filters: dict[str, Any]) -> tuple[str, list[Any]]:
    q = str(filters.get('q', '')).strip().lower()
    favorite_only = str(filters.get('favorite', '')).lower() == 'true'
    archived = str(filters.get('archived', 'false')).lower() == 'true'
    base_family = str(filters.get('base_family', '')).strip()
    content_rating = str(filters.get('content_rating', '')).strip()

    sql = '''
        SELECT DISTINCT l.*
        FROM loras l
        LEFT JOIN trigger_words t ON t.lora_id = l.id
        WHERE 1=1
    '''
    params: list[Any] = []

    if q:
        sql += '''
            AND (
                lower(l.display_name) LIKE ? OR
                lower(l.actual_filename) LIKE ? OR
                lower(COALESCE(l.notes, '')) LIKE ? OR
                lower(COALESCE(l.primary_trigger, '')) LIKE ? OR
                lower(COALESCE(l.source_example_prompt, '')) LIKE ? OR
                lower(COALESCE(t.trigger_text, '')) LIKE ?
            )
        '''
        like = f'%{q}%'
        params.extend([like, like, like, like, like, like])

    if favorite_only:
        sql += ' AND l.favorite = 1'
    if not archived:
        sql += ' AND l.archived = 0'
    if base_family:
        sql += ' AND l.base_family = ?'
        params.append(base_family)
    if content_rating:
        sql += ' AND l.content_rating = ?'
        params.append(content_rating)

    sql += ' ORDER BY lower(l.display_name) ASC'
    return sql, params


def get_lora_with_triggers(conn: sqlite3.Connection, lora_id: int) -> dict[str, Any] | None:
    row = conn.execute('SELECT * FROM loras WHERE id = ?', (lora_id,)).fetchone()
    if row is None:
        return None
    triggers = conn.execute(
        'SELECT id, trigger_text, sort_order FROM trigger_words WHERE lora_id = ? ORDER BY sort_order ASC, id ASC',
        (lora_id,),
    ).fetchall()
    data = row_to_dict(row)
    data['triggers'] = [row_to_dict(t) for t in triggers]
    data['registry'] = get_registry_label(conn, data.get('model_family_id'), data.get('model_version_id'), data.get('model_variant_id'))
    data['compatible_families'] = get_compatible_families(conn, lora_id)
    return data


def get_setting(conn: sqlite3.Connection, key: str, default: str = '') -> str:
    row = conn.execute('SELECT setting_value FROM app_settings WHERE setting_key = ?', (key,)).fetchone()
    return default if row is None else str(row['setting_value'] or '')


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        '''
        INSERT INTO app_settings (setting_key, setting_value, updated_at)
        VALUES (?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(setting_key) DO UPDATE SET
            setting_value = excluded.setting_value,
            updated_at = CURRENT_TIMESTAMP
        ''',
        (key, value),
    )


def masked_api_key(value: str) -> str:
    if not value:
        return ''
    if len(value) <= 8:
        return '*' * len(value)
    return f"{value[:4]}{'*' * (len(value) - 8)}{value[-4:]}"


def find_duplicate(conn: sqlite3.Connection, payload: dict[str, Any], exclude_id: int | None = None) -> dict[str, Any] | None:
    display_name = (payload.get('display_name') or '').strip().lower()
    actual_filename = (payload.get('actual_filename') or '').strip().lower()
    if not display_name or not actual_filename:
        return None

    sql = '''
        SELECT id, display_name, actual_filename
        FROM loras
        WHERE lower(trim(display_name)) = ? AND lower(trim(actual_filename)) = ?
    '''
    params: list[Any] = [display_name, actual_filename]
    if exclude_id is not None:
        sql += ' AND id != ?'
        params.append(exclude_id)

    row = conn.execute(sql, params).fetchone()
    if row is None:
        return None
    return row_to_dict(row)


def strip_html(value: str | None) -> str:
    if not value:
        return ''
    text = re.sub(r'<\s*br\s*/?>', '\n', value, flags=re.I)
    text = re.sub(r'</p\s*>', '\n\n', text, flags=re.I)
    text = re.sub(r'<[^>]+>', '', text)
    text = unescape(text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def normalize_base_model(base_model: str | None) -> tuple[str, str, str]:
    raw = (base_model or '').strip()
    text = canonical_text(raw)
    if not raw:
        return 'Unknown', 'Unknown', 'Unknown'
    alias = find_alias_match([raw])
    if alias:
        return alias['family'], alias.get('version', 'Unknown'), raw
    if 'flux' in text:
        family = 'Flux'
    elif 'pony' in text:
        family = 'Pony'
    elif 'illustrious' in text:
        family = 'Illustrious'
    elif 'z image turbo' in text:
        family = 'Z-Image-Turbo'
    elif 'z image edit' in text:
        family = 'Z-Image-Edit'
    elif 'z image omni base' in text:
        family = 'Z-Image-Omni-Base'
    elif 'z image' in text:
        family = 'Z-Image'
    elif 'wan' in text:
        family = 'Wan'
    elif 'ltx' in text:
        family = 'LTX'
    elif 'hunyuan' in text:
        family = 'Hunyuan'
    elif 'xl' in text or 'sdxl' in text:
        family = 'SDXL'
    elif '1.5' in text or 'sd 1.5' in text or 'stable diffusion 1.5' in text or '1.4' in text or '2.1' in text:
        family = 'SD 1.5'
    else:
        family = 'Other'

    checkpoint = 'Unknown'
    candidates = BASE_FAMILIES.get(family, ['Unknown'])
    for candidate in candidates:
        if candidate != 'Unknown' and candidate != 'Other' and canonical_text(candidate) == text:
            checkpoint = candidate
            break
    if checkpoint == 'Unknown' and raw in candidates:
        checkpoint = raw
    elif checkpoint == 'Unknown' and raw and family == 'Other':
        checkpoint = raw
    return family, checkpoint, raw


def guess_type_from_tags(tags: list[str] | None) -> str:
    lowered = [str(tag).strip().lower() for tag in (tags or [])]
    if any('character' in tag for tag in lowered):
        return 'Character'
    if any('clothing' in tag or 'fashion' in tag or 'outfit' in tag for tag in lowered):
        return 'Clothing'
    if any('pose' in tag for tag in lowered):
        return 'Pose'
    if any('style' in tag for tag in lowered):
        return 'Style'
    if any('background' in tag or 'environment' in tag for tag in lowered):
        return 'Environment'
    return 'Unknown'


def first_image_meta(images: list[dict[str, Any]] | None) -> dict[str, Any]:
    for image in images or []:
        meta = image.get('meta') or {}
        if meta:
            return meta
    return {}


def parse_strength(prompt: str) -> float | None:
    if not prompt:
        return None
    match = re.search(r'<lora:[^:>]+:([0-9]+(?:\.[0-9]+)?)>', prompt, flags=re.I)
    if not match:
        return None
    try:
        return float(match.group(1))
    except ValueError:
        return None


def civitai_headers(api_key: str) -> dict[str, str]:
    headers = {'Content-Type': 'application/json'}
    if api_key:
        headers['Authorization'] = f'Bearer {api_key}'
    return headers


def extract_civitai_ids(source_url: str) -> tuple[int | None, int | None]:
    parsed = urlparse(source_url)
    if 'civitai.com' not in parsed.netloc.lower():
        raise ValueError('This fetch helper currently supports CivitAI links only.')

    path = parsed.path or ''
    query = parse_qs(parsed.query)
    version_id = None
    model_id = None

    version_from_query = query.get('modelVersionId') or query.get('versionId')
    if version_from_query and version_from_query[0].isdigit():
        version_id = int(version_from_query[0])

    model_match = re.search(r'/models/(\d+)', path)
    if model_match:
        model_id = int(model_match.group(1))

    download_match = re.search(r'/api/download/models/(\d+)', path)
    if download_match:
        version_id = int(download_match.group(1))

    version_path_match = re.search(r'/model-versions/(\d+)', path)
    if version_path_match:
        version_id = int(version_path_match.group(1))

    if model_id is None and version_id is None:
        raise ValueError('Could not detect a CivitAI model or version id from this URL.')
    return model_id, version_id


def fetch_json(url: str, api_key: str) -> dict[str, Any]:
    response = requests.get(url, headers=civitai_headers(api_key), timeout=20)
    if response.status_code == 401:
        raise ValueError('CivitAI rejected the request. Check your API key or try a public model page.')
    if response.status_code == 404:
        raise ValueError('CivitAI could not find that model or version.')
    response.raise_for_status()
    return response.json()




def fetch_html(url: str, api_key: str) -> str:
    response = requests.get(url, headers=civitai_headers(api_key), timeout=20)
    if response.status_code == 401:
        raise ValueError('CivitAI rejected the page request. Check your API key or try a public model page.')
    if response.status_code == 404:
        raise ValueError('CivitAI could not find that page.')
    response.raise_for_status()
    return response.text


def clean_prompt_text(value: Any) -> str:
    text = str(value or '').strip()
    if not text:
        return ''
    text = unescape(text)
    text = text.replace('\r', ' ').replace('\n', ' ')
    text = re.sub(r'\s+', ' ', text)
    return text.strip(' "')


def extract_json_string_value(html_text: str, key: str) -> str:
    patterns = [
        rf'"{re.escape(key)}"\s*:\s*"((?:\\.|[^"\\])*)"',
        rf'{re.escape(key)}\":\"((?:\\.|[^"\\])*)\"',
    ]
    for pattern in patterns:
        match = re.search(pattern, html_text, flags=re.IGNORECASE | re.DOTALL)
        if match:
            raw = bytes(match.group(1), 'utf-8').decode('unicode_escape')
            return clean_prompt_text(raw)
    return ''


def extract_numeric_meta(html_text: str, key: str) -> str:
    patterns = [
        rf'"{re.escape(key)}"\s*:\s*([0-9.]+)',
        rf'{re.escape(key)}\":([0-9.]+)',
    ]
    for pattern in patterns:
        match = re.search(pattern, html_text, flags=re.IGNORECASE | re.DOTALL)
        if match:
            return str(match.group(1)).strip()
    return ''


def guess_image_page_url(version_payload: dict[str, Any], model_info: dict[str, Any], source_url: str) -> str:
    images = version_payload.get('images') or []
    for image in images:
        url = str(image.get('url') or '')
        if not url:
            continue
        image_id = image.get('id')
        post_id = image.get('postId') or image.get('post_id')
        if image_id and post_id:
            return f'https://civitai.com/images/{image_id}?postId={post_id}'
        if image_id:
            return f'https://civitai.com/images/{image_id}'
    model_id = model_info.get('id')
    version_id = version_payload.get('id')
    if model_id and version_id:
        return f'https://civitai.com/models/{model_id}?modelVersionId={version_id}'
    return source_url


def fetch_prompt_from_image_page(version_payload: dict[str, Any], model_info: dict[str, Any], source_url: str, api_key: str) -> dict[str, Any]:
    image_page_url = guess_image_page_url(version_payload, model_info, source_url)
    html_text = fetch_html(image_page_url, api_key)

    prompt = extract_json_string_value(html_text, 'prompt')
    negative_prompt = extract_json_string_value(html_text, 'negativePrompt')
    cfg = extract_numeric_meta(html_text, 'cfgScale')
    steps = extract_numeric_meta(html_text, 'steps')
    seed = extract_numeric_meta(html_text, 'seed')

    return {
        'image_page_url': image_page_url,
        'prompt': prompt,
        'negativePrompt': negative_prompt,
        'cfgScale': cfg,
        'steps': steps,
        'seed': seed,
    }




def normalize_lookup_text(value: str | None) -> str:
    return re.sub(r'[^a-z0-9]+', '', str(value or '').lower())


def build_registry_detection(conn: sqlite3.Connection, prefill: dict[str, Any], metadata: dict[str, Any]) -> dict[str, Any]:
    tree = get_registry_tree(conn)
    family_name = str(prefill.get('base_family') or 'Unknown').strip() or 'Unknown'
    version_name = str(prefill.get('checkpoint_name') or 'Unknown').strip() or 'Unknown'
    raw_base_model = str(metadata.get('base_model') or '').strip()
    display_name = str(prefill.get('display_name') or '')
    filename = str(prefill.get('actual_filename') or '')
    local_version = str(prefill.get('local_version') or '')
    haystacks = [display_name, filename, raw_base_model, version_name]

    alias = find_alias_match(haystacks)
    if alias:
        family_name = str(alias.get('family') or family_name)
        version_name = str(alias.get('version') or version_name)

    selected_family = next((item for item in tree if item['name'].lower() == family_name.lower()), None)
    family_detected = {'id': selected_family['id'], 'name': selected_family['name'], 'source': 'canonical'} if selected_family else None
    version_detected = None
    variant_detected = None

    if selected_family:
        selected_version_name = str(alias.get('version') or version_name) if alias else version_name
        version_id = get_registry_version_id(conn, selected_family['id'], selected_version_name)
        if version_id:
            version_detected = {'id': version_id, 'name': selected_version_name, 'source': 'canonical' if alias else 'registry'}
            variant_name = str(alias.get('variant') or 'Default') if alias else 'Default'
            variant_id = get_registry_variant_id(conn, version_id, variant_name)
            if variant_id:
                variant_detected = {'id': variant_id, 'name': variant_name, 'source': 'canonical' if alias else 'registry'}
        else:
            compact_haystacks = [normalize_lookup_text(item) for item in haystacks if item]
            for version in selected_family.get('versions', []):
                vname = version['name']
                if vname == 'Unknown':
                    continue
                keys = {normalize_lookup_text(vname), normalize_lookup_text(vname.replace('.', ' ')), normalize_lookup_text(vname.replace(selected_family['name'], ''))}
                keys = {k for k in keys if k}
                if any(any(k and k in hay for k in keys) for hay in compact_haystacks):
                    version_detected = {'id': version['id'], 'name': version['name'], 'source': 'registry'}
                    default_variant = next((v for v in version.get('variants', []) if v['name'] in ('Default', 'Unknown')), None) or (version.get('variants') or [None])[0]
                    if default_variant:
                        variant_detected = {'id': default_variant['id'], 'name': default_variant['name'], 'source': 'registry'}
                    break

    exact_match = bool(family_detected and version_detected)
    proposed_family = family_detected['name'] if family_detected else family_name
    proposed_version = str(alias.get('version') if alias else version_name).strip() or 'Unknown'
    if proposed_version in ('Unknown', '') and raw_base_model:
        proposed_version = raw_base_model
    proposed_variant = str(alias.get('variant') if alias else 'Default')

    unknown = None
    if family_detected and not version_detected and proposed_version not in ('', 'Unknown') and not is_generic_unknown_version(proposed_version, proposed_family, display_name, local_version):
        unknown = {
            'kind': 'version',
            'title': 'Unknown model version detected',
            'message': 'The imported item appears to reference a model family or version not currently in the Model Registry. Would you like to add it now?',
            'proposed_family': proposed_family,
            'proposed_version': proposed_version,
            'proposed_variant': proposed_variant,
        }
    elif not family_detected and family_name not in ('', 'Unknown', 'Other'):
        unknown = {
            'kind': 'family',
            'title': 'Unknown model family detected',
            'message': 'The imported item appears to reference a model family or version not currently in the Model Registry. Would you like to add it now?',
            'proposed_family': family_name,
            'proposed_version': proposed_version if proposed_version not in ('',) else 'Unknown',
            'proposed_variant': proposed_variant,
        }

    additional_family_names = list(alias.get('compatible_with') or []) if alias else []
    for name in detect_additional_family_names(conn, haystacks, proposed_family):
        if name not in additional_family_names:
            additional_family_names.append(name)

    additional_compatible = []
    for name in additional_family_names:
        fid = get_family_id_by_name(conn, name)
        if fid:
            additional_compatible.append({'id': fid, 'name': name})

    return {
        'family': family_detected,
        'version': version_detected,
        'variant': variant_detected,
        'exact_match': exact_match,
        'unknown_registry': unknown,
        'additional_compatible': additional_compatible,
        'canonical_family': proposed_family,
        'canonical_version': proposed_version,
        'canonical_variant': proposed_variant,
    }


def build_missing_found_summary(prefill: dict[str, Any]) -> dict[str, list[str]]:
    labels = {
        'display_name': 'Display name',
        'actual_filename': 'Actual filename',
        'type': 'Type',
        'content_rating': 'Content rating',
        'source_url': 'Source URL',
        'download_url': 'Download URL',
        'base_family': 'Base family',
        'checkpoint_name': 'Checkpoint',
        'local_version': 'Local version',
        'latest_known_version': 'Latest known version',
        'primary_trigger': 'Primary trigger',
        'source_example_prompt': 'Source example prompt',
        'source_negative_prompt': 'Source negative prompt',
        'strength_sweet_spot': 'Sweet spot',
        'usage_notes': 'Usage notes',
    }
    found, missing = [], []
    for key, label in labels.items():
        value = prefill.get(key)
        if value in (None, '', 'Unknown'):
            missing.append(label)
        else:
            found.append(label)
    if prefill.get('triggers'):
        found.append('Extra trigger words')
    else:
        missing.append('Extra trigger words')
    return {'found': found, 'missing': missing}

def choose_version(model_payload: dict[str, Any], wanted_version_id: int | None) -> dict[str, Any]:
    versions = model_payload.get('modelVersions') or []
    if not versions:
        raise ValueError('CivitAI returned the model, but no model versions were available.')
    if wanted_version_id is not None:
        for version in versions:
            if int(version.get('id', 0)) == wanted_version_id:
                return version
    return versions[0]


def build_civitai_prefill(source_url: str, api_key: str) -> dict[str, Any]:
    model_id, version_id = extract_civitai_ids(source_url)
    warnings: list[str] = []

    if model_id is not None:
        model_payload = fetch_json(f'https://civitai.com/api/v1/models/{model_id}', api_key)
        version_payload = choose_version(model_payload, version_id)
        model_info = model_payload
    else:
        version_payload = fetch_json(f'https://civitai.com/api/v1/model-versions/{version_id}', api_key)
        model_info = version_payload.get('model') or {}
        if not model_info:
            warnings.append('Model-level details were limited on the version endpoint, so a few fields may stay blank.')

    files = version_payload.get('files') or []
    primary_file = next((file for file in files if file.get('primary')), None) or (files[0] if files else {})
    trained_words = [str(word).strip() for word in (version_payload.get('trainedWords') or []) if str(word).strip()]
    prompt_meta = first_image_meta(version_payload.get('images'))
    prompt = clean_prompt_text(prompt_meta.get('prompt') or '')
    negative_prompt = clean_prompt_text(prompt_meta.get('negativePrompt') or '')
    prompt_source = 'api-image-metadata' if prompt else 'none'

    if not prompt:
        try:
            page_meta = fetch_prompt_from_image_page(version_payload, model_info, source_url, api_key)
            prompt = clean_prompt_text(page_meta.get('prompt') or '')
            negative_prompt = clean_prompt_text(page_meta.get('negativePrompt') or '') or negative_prompt
            if prompt:
                prompt_source = 'sample-image-page'
                warnings.append('Prompt was recovered from the first sample image page, not directly from the API.')
        except Exception as exc:
            warnings.append(f'Prompt page fallback did not produce usable data: {exc}')
            page_meta = {}
    else:
        page_meta = {}

    strength_value = parse_strength(prompt)
    if strength_value is None:
        raw_strength = prompt_meta.get('Denoising strength') or page_meta.get('cfgScale')
        try:
            strength_value = float(raw_strength) if raw_strength not in (None, '') else None
        except (TypeError, ValueError):
            strength_value = None

    family, checkpoint, raw_base_model = normalize_base_model(version_payload.get('baseModel'))
    model_tags = model_info.get('tags') or []
    guessed_type = guess_type_from_tags(model_tags)
    local_version = str(version_payload.get('name') or '')
    latest_known_version = ''
    all_versions = model_info.get('modelVersions') or []
    if all_versions:
        latest_known_version = str(all_versions[0].get('name') or '')

    description_text = strip_html(version_payload.get('description') or model_info.get('description'))
    if not raw_base_model:
        warnings.append('CivitAI did not expose a base model for this item, so family/checkpoint stayed conservative.')
    if guessed_type == 'Unknown':
        warnings.append('Type could not be confidently inferred from the model tags, so it stayed Unknown.')
    if not prompt:
        warnings.append('No example prompt was found in the API or in the first sample image page.')

    page_notes_bits = []
    if page_meta.get('cfgScale'):
        page_notes_bits.append(f"CFG {page_meta['cfgScale']}")
    if page_meta.get('steps'):
        page_notes_bits.append(f"Steps {page_meta['steps']}")
    if page_meta.get('seed'):
        page_notes_bits.append(f"Seed {page_meta['seed']}")
    page_note = ''
    if page_notes_bits:
        page_note = ' | Generation data: ' + ', '.join(page_notes_bits)

    primary_trigger = ''
    extra_triggers = trained_words[:]
    if trained_words:
        short_words = [word for word in trained_words if len(word) <= 80 and ',' not in word]
        if short_words:
            primary_trigger = short_words[0]
            extra_triggers = [word for word in trained_words if word.lower() != primary_trigger.lower()]
        elif prompt and len(prompt) > 80:
            warnings.append('Trained words looked more like a full prompt than a clean trigger, so they were moved out of the primary trigger field.')
            extra_triggers = []
    prefill = {
        'display_name': str(model_info.get('name') or version_payload.get('name') or ''),
        'actual_filename': str(primary_file.get('name') or ''),
        'type': guessed_type,
        'content_rating': 'NSFW' if bool(model_info.get('nsfw')) else 'SFW',
        'source_name': 'CivitAI',
        'source_url': source_url,
        'download_url': str(primary_file.get('downloadUrl') or version_payload.get('downloadUrl') or ''),
        'source_status': 'Active',
        'base_family': family,
        'checkpoint_name': checkpoint if checkpoint != 'Unknown' else raw_base_model or 'Unknown',
        'compatibility_confidence': 'Confirmed' if raw_base_model else 'Unknown',
        'local_version': local_version,
        'latest_known_version': latest_known_version,
        'update_status': 'Up to date' if local_version and latest_known_version and local_version == latest_known_version else 'Not checked',
        'last_checked': date.today().isoformat(),
        'recommended_strength_min': '',
        'recommended_strength_max': '',
        'strength_sweet_spot': strength_value if strength_value is not None else '',
        'strength_source': 'CivitAI' if strength_value is not None else 'Unknown',
        'my_preferred_strength': '',
        'primary_trigger': primary_trigger,
        'triggers': extra_triggers,
        'source_example_prompt': prompt,
        'source_negative_prompt': negative_prompt,
        'my_adapted_prompt': '',
        'usage_notes': (description_text[:2200] + page_note).strip(),
        'notes': f"Imported from CivitAI on {date.today().isoformat()}. Prompt source: {prompt_source}.",
    }

    metadata = {
        'model_id': model_info.get('id') or model_id,
        'version_id': version_payload.get('id') or version_id,
        'base_model': raw_base_model,
        'model_type': model_info.get('type') or '',
        'fetched_with_api_key': bool(api_key),
        'prompt_source': prompt_source,
        'image_page_url': page_meta.get('image_page_url') or '',
    }
    summary = build_missing_found_summary(prefill)
    conn = get_connection()
    detection = build_registry_detection(conn, prefill, metadata)
    conn.close()
    return {'prefill': prefill, 'warnings': warnings, 'metadata': metadata, 'found_fields': summary['found'], 'missing_fields': summary['missing'], 'registry_detection': detection}


@app.route('/')
def overview_page() -> str:
    return render_template('overview.html', **get_common_template_data())


@app.route('/loras/new')
def new_lora_page() -> str:
    return render_template('form.html', page_mode='create', lora_id=None, **get_common_template_data())


@app.route('/settings')
def settings_page() -> str:
    conn = get_connection()
    civitai_api_key = get_setting(conn, 'civitai_api_key', '')
    conn.close()
    return render_template(
        'settings.html',
        civitai_api_key_masked=masked_api_key(civitai_api_key),
        civitai_api_key_exists=bool(civitai_api_key),
        **get_common_template_data(),
    )


@app.route('/registry')
def registry_page() -> str:
    return render_template('registry.html', **get_common_template_data())


@app.route('/loras/<int:lora_id>')
def detail_page(lora_id: int) -> str:
    conn = get_connection()
    lora = get_lora_with_triggers(conn, lora_id)
    conn.close()
    if lora is None:
        return render_template('not_found.html'), 404
    return render_template('detail.html', lora=lora, **get_common_template_data())


@app.route('/loras/<int:lora_id>/edit')
def edit_page(lora_id: int) -> str:
    conn = get_connection()
    lora = get_lora_with_triggers(conn, lora_id)
    conn.close()
    if lora is None:
        return render_template('not_found.html'), 404
    return render_template('form.html', page_mode='edit', lora_id=lora_id, lora=lora, **get_common_template_data())


@app.get('/api/config')
def get_config() -> Any:
    conn = get_connection()
    registry = get_registry_tree(conn)
    conn.close()
    return jsonify(
        {
            'baseFamilies': BASE_FAMILIES,
            'typeOptions': TYPE_OPTIONS,
            'contentOptions': CONTENT_OPTIONS,
            'sourceOptions': SOURCE_OPTIONS,
            'confidenceOptions': CONFIDENCE_OPTIONS,
            'strengthSourceOptions': STRENGTH_SOURCE_OPTIONS,
            'updateStatusOptions': UPDATE_STATUS_OPTIONS,
            'sourceStatusOptions': SOURCE_STATUS_OPTIONS,
            'modelRegistry': registry,
        }
    )


@app.get('/api/settings')
def get_settings() -> Any:
    conn = get_connection()
    civitai_api_key = get_setting(conn, 'civitai_api_key', '')
    conn.close()
    return jsonify(
        {
            'civitai_api_key_exists': bool(civitai_api_key),
            'civitai_api_key_masked': masked_api_key(civitai_api_key),
            'data_dir': str(USER_DATA_DIR),
            'config_path': str(APP_CONFIG_PATH),
        }
    )


@app.post('/api/settings')
def save_settings() -> Any:
    payload = request.get_json(force=True)
    civitai_api_key = str(payload.get('civitai_api_key') or '').strip()
    conn = get_connection()
    set_setting(conn, 'civitai_api_key', civitai_api_key)
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'civitai_api_key_exists': bool(civitai_api_key), 'civitai_api_key_masked': masked_api_key(civitai_api_key), 'data_dir': str(USER_DATA_DIR)})


@app.post('/api/settings/select-data-dir')
def select_data_dir() -> Any:
    selected = safe_tk_call('directory', title='Choose LoRA Catalog user data folder', initialdir=str(USER_DATA_DIR))
    if not selected:
        return jsonify({'cancelled': True})
    return jsonify({'selected_path': selected})


@app.post('/api/settings/change-data-dir')
def change_data_dir() -> Any:
    payload = request.get_json(force=True)
    new_dir_raw = str(payload.get('data_dir') or '').strip()
    if not new_dir_raw:
        raise ValueError('Please choose a target user data folder first.')
    old_dir = USER_DATA_DIR
    old_db = DB_PATH
    old_config = load_app_config()
    new_dir = Path(new_dir_raw).expanduser()
    new_dir.mkdir(parents=True, exist_ok=True)
    target_db = new_dir / 'lora_catalog.db'
    if old_db.exists() and old_db.resolve() != target_db.resolve():
        shutil.copy2(old_db, target_db)
    elif not target_db.exists() and PACKAGED_DB_PATH.exists():
        shutil.copy2(PACKAGED_DB_PATH, target_db)
    update_user_data_dir(new_dir)
    return jsonify({
        'success': True,
        'old_data_dir': str(old_dir),
        'data_dir': str(USER_DATA_DIR),
        'message': 'User data folder updated. The app will use the new location immediately.'
    })


@app.post('/api/settings/backup/select-save-path')
def select_backup_save_path() -> Any:
    suggested = USER_DATA_DIR / 'lora_catalog_backup.zip'
    selected = safe_tk_call('save_file', title='Save LoRA Catalog backup zip', initialdir=str(USER_DATA_DIR), initialfile=suggested.name, defaultextension='.zip', filetypes=[('Zip archive', '*.zip')])
    if not selected:
        return jsonify({'cancelled': True})
    return jsonify({'selected_path': selected})


@app.post('/api/settings/backup/create')
def create_backup() -> Any:
    payload = request.get_json(force=True)
    zip_path = str(payload.get('zip_path') or '').strip()
    if not zip_path:
        raise ValueError('Please choose where the backup zip should be saved.')
    created = create_backup_zip(Path(zip_path).expanduser())
    return jsonify({'success': True, 'zip_path': str(created)})


@app.post('/api/settings/backup/select-import-file')
def select_import_backup_file() -> Any:
    selected = safe_tk_call('open_file', title='Choose LoRA Catalog backup zip to import', initialdir=str(USER_DATA_DIR), filetypes=[('Zip archive', '*.zip')])
    if not selected:
        return jsonify({'cancelled': True})
    return jsonify({'selected_path': selected})


@app.post('/api/settings/backup/import')
def import_backup() -> Any:
    payload = request.get_json(force=True)
    zip_path = str(payload.get('zip_path') or '').strip()
    if not zip_path:
        raise ValueError('Please choose a backup zip first.')
    restored = import_backup_zip(Path(zip_path).expanduser())
    return jsonify({'success': True, 'db_path': str(restored), 'message': 'Backup imported into the current user data folder.'})


@app.post('/api/civitai/fetch')
def fetch_civitai_metadata() -> Any:
    payload = request.get_json(force=True)
    source_url = str(payload.get('source_url') or '').strip()
    if not source_url:
        return jsonify({'error': 'Please fill in a CivitAI source URL first.'}), 400

    conn = get_connection()
    api_key = get_setting(conn, 'civitai_api_key', '')
    conn.close()

    try:
        result = build_civitai_prefill(source_url, api_key)
    except requests.HTTPError as exc:
        return jsonify({'error': f'CivitAI request failed: {exc.response.status_code} {exc.response.reason}'}), 502
    except requests.RequestException as exc:
        return jsonify({'error': f'CivitAI request failed: {exc}'}), 502
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400

    return jsonify(result)



@app.get('/api/model-registry')
def get_model_registry() -> Any:
    conn = get_connection()
    tree = get_registry_tree(conn)
    conn.close()
    return jsonify({'families': tree})


@app.post('/api/model-registry/families')
def create_model_family() -> Any:
    payload = request.get_json(force=True)
    name = str(payload.get('name') or '').strip()
    description = str(payload.get('description') or '').strip()
    if not name:
        raise ValueError('Family name is required.')
    conn = get_connection()
    cur = conn.execute(
        'INSERT INTO model_families (name, description, sort_order, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)',
        (name, description, 9999),
    )
    conn.commit()
    row = conn.execute('SELECT id, name, description FROM model_families WHERE id = ?', (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify({'item': row_to_dict(row)}), 201


@app.put('/api/model-registry/families/<int:family_id>')
def update_model_family(family_id: int) -> Any:
    payload = request.get_json(force=True)
    name = str(payload.get('name') or '').strip()
    description = str(payload.get('description') or '').strip()
    if not name:
        raise ValueError('Family name is required.')
    conn = get_connection()
    conn.execute(
        'UPDATE model_families SET name = ?, description = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
        (name, description, family_id),
    )
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.delete('/api/model-registry/families/<int:family_id>')
def delete_model_family(family_id: int) -> Any:
    conn = get_connection()
    in_use = conn.execute('SELECT COUNT(*) FROM loras WHERE model_family_id = ?', (family_id,)).fetchone()[0]
    if in_use:
        conn.close()
        return jsonify({'error': 'This family is still used by one or more LoRAs.'}), 409
    conn.execute('DELETE FROM model_families WHERE id = ?', (family_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.post('/api/model-registry/versions')
def create_model_version() -> Any:
    payload = request.get_json(force=True)
    family_id = payload.get('family_id')
    name = str(payload.get('name') or '').strip()
    if not family_id:
        raise ValueError('Family is required.')
    if not name:
        raise ValueError('Version name is required.')
    conn = get_connection()
    cur = conn.execute(
        'INSERT INTO model_versions (family_id, name, sort_order, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)',
        (family_id, name, 9999),
    )
    conn.commit()
    row = conn.execute('SELECT id, family_id, name FROM model_versions WHERE id = ?', (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify({'item': row_to_dict(row)}), 201


@app.put('/api/model-registry/versions/<int:version_id>')
def update_model_version(version_id: int) -> Any:
    payload = request.get_json(force=True)
    family_id = payload.get('family_id')
    name = str(payload.get('name') or '').strip()
    if not family_id:
        raise ValueError('Family is required.')
    if not name:
        raise ValueError('Version name is required.')
    conn = get_connection()
    conn.execute(
        'UPDATE model_versions SET family_id = ?, name = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
        (family_id, name, version_id),
    )
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.delete('/api/model-registry/versions/<int:version_id>')
def delete_model_version(version_id: int) -> Any:
    conn = get_connection()
    in_use = conn.execute('SELECT COUNT(*) FROM loras WHERE model_version_id = ?', (version_id,)).fetchone()[0]
    if in_use:
        conn.close()
        return jsonify({'error': 'This version is still used by one or more LoRAs.'}), 409
    conn.execute('DELETE FROM model_versions WHERE id = ?', (version_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.post('/api/model-registry/variants')
def create_model_variant() -> Any:
    payload = request.get_json(force=True)
    version_id = payload.get('version_id')
    name = str(payload.get('name') or '').strip()
    if not version_id:
        raise ValueError('Version is required.')
    if not name:
        raise ValueError('Variant name is required.')
    conn = get_connection()
    cur = conn.execute(
        'INSERT INTO model_variants (version_id, name, sort_order, updated_at) VALUES (?, ?, ?, CURRENT_TIMESTAMP)',
        (version_id, name, 9999),
    )
    conn.commit()
    row = conn.execute('SELECT id, version_id, name FROM model_variants WHERE id = ?', (cur.lastrowid,)).fetchone()
    conn.close()
    return jsonify({'item': row_to_dict(row)}), 201


@app.put('/api/model-registry/variants/<int:variant_id>')
def update_model_variant(variant_id: int) -> Any:
    payload = request.get_json(force=True)
    version_id = payload.get('version_id')
    name = str(payload.get('name') or '').strip()
    if not version_id:
        raise ValueError('Version is required.')
    if not name:
        raise ValueError('Variant name is required.')
    conn = get_connection()
    conn.execute(
        'UPDATE model_variants SET version_id = ?, name = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?',
        (version_id, name, variant_id),
    )
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.delete('/api/model-registry/variants/<int:variant_id>')
def delete_model_variant(variant_id: int) -> Any:
    conn = get_connection()
    in_use = conn.execute('SELECT COUNT(*) FROM loras WHERE model_variant_id = ?', (variant_id,)).fetchone()[0]
    if in_use:
        conn.close()
        return jsonify({'error': 'This variant is still used by one or more LoRAs.'}), 409
    conn.execute('DELETE FROM model_variants WHERE id = ?', (variant_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})




@app.post('/api/model-registry/discover')
def discover_model_registry_item() -> Any:
    payload = request.get_json(force=True)
    family_name = str(payload.get('family_name') or '').strip() or 'Unknown'
    version_name = str(payload.get('version_name') or '').strip() or 'Unknown'
    variant_name = str(payload.get('variant_name') or '').strip() or 'Default'
    conn = get_connection()
    family_id, version_id, variant_id = ensure_registry_path(conn, family_name, version_name, variant_name)
    conn.commit()
    label = get_registry_label(conn, family_id, version_id, variant_id)
    conn.close()
    return jsonify({'success': True, 'selection': {'familyId': family_id, 'versionId': version_id, 'variantId': variant_id}, 'label': label})


@app.get('/api/overview')
def get_overview() -> Any:
    conn = get_connection()
    visible_sql, visible_params = build_lora_query(request.args)
    visible_rows = conn.execute(visible_sql, visible_params).fetchall()
    all_count = conn.execute('SELECT COUNT(*) FROM loras').fetchone()[0]
    favorite_count = conn.execute('SELECT COUNT(*) FROM loras WHERE favorite = 1').fetchone()[0]
    nsfw_count = conn.execute("SELECT COUNT(*) FROM loras WHERE content_rating IN ('NSFW', 'Extreme')").fetchone()[0]
    rows = [row_to_dict(r) for r in visible_rows]
    for item in rows:
        item['registry'] = get_registry_label(conn, item.get('model_family_id'), item.get('model_version_id'), item.get('model_variant_id'))
    conn.close()
    return jsonify(
        {
            'total': all_count,
            'visible': len(rows),
            'favorites': favorite_count,
            'nsfwLike': nsfw_count,
            'rows': rows,
        }
    )


@app.get('/api/export.csv')
def export_csv() -> Response:
    conn = get_connection()
    sql, params = build_lora_query(request.args)
    rows = conn.execute(sql, params).fetchall()
    loras = [row_to_dict(row) for row in rows]
    for item in loras:
        triggers = conn.execute(
            'SELECT trigger_text FROM trigger_words WHERE lora_id = ? ORDER BY sort_order ASC, id ASC',
            (item['id'],),
        ).fetchall()
        item['trigger_words'] = ' | '.join(t['trigger_text'] for t in triggers)
        item['compatible_families'] = ', '.join(f['name'] for f in get_compatible_families(conn, item['id']))
    conn.close()

    output = io.StringIO()
    fieldnames = [
        'id', 'display_name', 'actual_filename', 'type', 'content_rating', 'source_name',
        'source_url', 'download_url', 'source_status', 'model_family_id', 'model_version_id', 'model_variant_id', 'base_family', 'checkpoint_name', 'compatible_families',
        'compatibility_confidence', 'local_version', 'latest_known_version', 'update_status',
        'last_checked', 'recommended_strength_min', 'recommended_strength_max',
        'strength_sweet_spot', 'strength_source', 'my_preferred_strength', 'primary_trigger',
        'trigger_words', 'source_example_prompt', 'source_negative_prompt', 'my_adapted_prompt',
        'usage_notes', 'notes', 'favorite', 'archived', 'created_at', 'updated_at',
    ]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for row in loras:
        writer.writerow({key: row.get(key, '') for key in fieldnames})

    csv_data = output.getvalue()
    return Response(
        csv_data,
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=lora_catalog_export.csv'},
    )


@app.get('/api/loras/<int:lora_id>')
def get_lora(lora_id: int) -> Any:
    conn = get_connection()
    data = get_lora_with_triggers(conn, lora_id)
    conn.close()
    if data is None:
        return jsonify({'error': 'LoRA not found'}), 404
    return jsonify(data)


@app.post('/api/loras/check-duplicate')
def check_duplicate() -> Any:
    payload = request.get_json(force=True)
    conn = get_connection()
    duplicate = find_duplicate(conn, payload, exclude_id=payload.get('id'))
    conn.close()
    return jsonify({'duplicate': bool(duplicate), 'existing': duplicate})


@app.post('/api/loras')
def create_lora() -> Any:
    payload = request.get_json(force=True)
    data = normalize_payload(payload)

    conn = get_connection()
    duplicate = find_duplicate(conn, payload)
    if duplicate:
        conn.close()
        return jsonify({'error': 'This LoRA already exists. Is this an update?', 'existing_id': duplicate['id']}), 409

    cur = conn.execute(
        '''
        INSERT INTO loras (
            display_name, actual_filename, type, content_rating, source_name, source_url,
            download_url, source_status, model_family_id, model_version_id, model_variant_id, base_family, checkpoint_name, compatibility_confidence,
            local_version, latest_known_version, update_status, last_checked,
            recommended_strength_min, recommended_strength_max, strength_sweet_spot,
            strength_source, my_preferred_strength, primary_trigger, source_example_prompt,
            source_negative_prompt, my_adapted_prompt, usage_notes, notes, favorite, archived,
            updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ''',
        data['fields'],
    )
    lora_id = cur.lastrowid
    insert_triggers(conn, lora_id, data['triggers'])
    replace_compatible_families(conn, lora_id, data['compatible_family_ids'])
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'id': lora_id}), 201


@app.put('/api/loras/<int:lora_id>')
def update_lora(lora_id: int) -> Any:
    payload = request.get_json(force=True)
    data = normalize_payload(payload)
    conn = get_connection()
    exists = conn.execute('SELECT id FROM loras WHERE id = ?', (lora_id,)).fetchone()
    if exists is None:
        conn.close()
        return jsonify({'error': 'LoRA not found'}), 404

    duplicate = find_duplicate(conn, payload, exclude_id=lora_id)
    if duplicate:
        conn.close()
        return jsonify({'error': 'Another LoRA already uses this exact name and filename.', 'existing_id': duplicate['id']}), 409

    conn.execute(
        '''
        UPDATE loras SET
            display_name = ?,
            actual_filename = ?,
            type = ?,
            content_rating = ?,
            source_name = ?,
            source_url = ?,
            download_url = ?,
            source_status = ?,
            model_family_id = ?,
            model_version_id = ?,
            model_variant_id = ?,
            base_family = ?,
            checkpoint_name = ?,
            compatibility_confidence = ?,
            local_version = ?,
            latest_known_version = ?,
            update_status = ?,
            last_checked = ?,
            recommended_strength_min = ?,
            recommended_strength_max = ?,
            strength_sweet_spot = ?,
            strength_source = ?,
            my_preferred_strength = ?,
            primary_trigger = ?,
            source_example_prompt = ?,
            source_negative_prompt = ?,
            my_adapted_prompt = ?,
            usage_notes = ?,
            notes = ?,
            favorite = ?,
            archived = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        ''',
        (*data['fields'], lora_id),
    )
    conn.execute('DELETE FROM trigger_words WHERE lora_id = ?', (lora_id,))
    insert_triggers(conn, lora_id, data['triggers'])
    replace_compatible_families(conn, lora_id, data['compatible_family_ids'])
    conn.commit()
    conn.close()
    return jsonify({'success': True, 'id': lora_id})


@app.delete('/api/loras/<int:lora_id>')
def delete_lora(lora_id: int) -> Any:
    conn = get_connection()
    conn.execute('DELETE FROM loras WHERE id = ?', (lora_id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


def normalize_number(value: Any) -> Any:
    if value in (None, ''):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def normalize_payload(payload: dict[str, Any]) -> dict[str, Any]:
    display_name = (payload.get('display_name') or '').strip()
    actual_filename = (payload.get('actual_filename') or '').strip()
    if not display_name or not actual_filename:
        raise ValueError('Display name and actual filename are required')

    triggers: list[str] = []
    seen: set[str] = set()
    for item in payload.get('triggers', []):
        text = str(item).strip()
        if text and text.lower() not in seen:
            triggers.append(text)
            seen.add(text.lower())

    family_id = payload.get('model_family_id') or None
    version_id = payload.get('model_version_id') or None
    variant_id = payload.get('model_variant_id') or None
    compatible_family_ids = [int(item) for item in (payload.get('compatible_family_ids') or []) if str(item).strip()]
    if family_id:
        compatible_family_ids = [fid for fid in compatible_family_ids if int(fid) != int(family_id)]

    conn = get_connection()
    registry = get_registry_label(conn, family_id, version_id, variant_id)
    conn.close()
    base_family = registry['family']
    checkpoint_name = registry['version']
    if registry['variant'] not in ('Unknown', 'Default'):
        checkpoint_name = f"{checkpoint_name} / {registry['variant']}"

    fields = (
        display_name,
        actual_filename,
        (payload.get('type') or 'Unknown').strip(),
        (payload.get('content_rating') or 'Unknown').strip(),
        (payload.get('source_name') or 'Unknown').strip(),
        (payload.get('source_url') or '').strip(),
        (payload.get('download_url') or '').strip(),
        (payload.get('source_status') or 'Unknown').strip(),
        family_id,
        version_id,
        variant_id,
        base_family,
        checkpoint_name,
        (payload.get('compatibility_confidence') or 'Unknown').strip(),
        (payload.get('local_version') or '').strip(),
        (payload.get('latest_known_version') or '').strip(),
        (payload.get('update_status') or 'Unknown').strip(),
        (payload.get('last_checked') or '').strip(),
        normalize_number(payload.get('recommended_strength_min')),
        normalize_number(payload.get('recommended_strength_max')),
        normalize_number(payload.get('strength_sweet_spot')),
        (payload.get('strength_source') or 'Unknown').strip(),
        normalize_number(payload.get('my_preferred_strength')),
        (payload.get('primary_trigger') or '').strip(),
        (payload.get('source_example_prompt') or '').strip(),
        (payload.get('source_negative_prompt') or '').strip(),
        (payload.get('my_adapted_prompt') or '').strip(),
        (payload.get('usage_notes') or '').strip(),
        (payload.get('notes') or '').strip(),
        1 if payload.get('favorite') else 0,
        1 if payload.get('archived') else 0,
    )
    return {'fields': fields, 'triggers': triggers, 'compatible_family_ids': compatible_family_ids}


def insert_triggers(conn: sqlite3.Connection, lora_id: int, triggers: list[str]) -> None:
    for idx, trigger in enumerate(triggers, start=1):
        conn.execute(
            'INSERT INTO trigger_words (lora_id, trigger_text, sort_order) VALUES (?, ?, ?)',
            (lora_id, trigger, idx),
        )


@app.context_processor
def utility_processor() -> dict[str, Any]:
    return {'edit_url_for': lambda lora_id: url_for('edit_page', lora_id=lora_id)}


@app.errorhandler(ValueError)
def handle_value_error(exc: ValueError) -> Any:
    return jsonify({'error': str(exc)}), 400


if __name__ == '__main__':
    init_db()
    app.run(host='127.0.0.1', port=5001, debug=False)
else:
    init_db()
