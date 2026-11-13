#!/usr/bin/env python3
"""Safe GameWith/Technophere catalog integration. No network requests.

GameWith records add previously missing IDs and nonempty missing fields.
Existing values (especially names) are never overwritten on disagreement.
"""
import argparse
import copy
import datetime as dt
import json
import os
import re
import shutil
import unicodedata
from pathlib import Path

KNOWN_EXT = ('.webp', '.png', '.jpg', '.jpeg')
ALLOWED_FIELDS = ('rarity', 'type', 'style', 'race', 'hitType', 'battleStyle',
                  'evolution', 'friendship', 'abilities')


def load_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def dump_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def clean(value):
    return value.strip() if isinstance(value, str) else value


def meaningful(value):
    return value is not None and value != '' and value != [] and value != {}


def normalized(value):
    if isinstance(value, str):
        value = unicodedata.normalize('NFKC', value)
        return value.replace('＆', '&').replace('・', '').replace(' ', '').replace('　', '').strip()
    return value


def verified_name(record):
    name = clean(record.get('name'))
    return bool(record.get('nameVerified') is True and isinstance(name, str)
                and name and not name.lower().startswith(('unknown', 'no.', '未確認')))


def icon_path(root, number):
    folder = Path(root) / 'character-icons'
    for ext in KNOWN_EXT:
        p = folder / (str(number) + ext)
        if p.is_file() and p.stat().st_size > 0:
            return '/character-icons/' + p.name
    return None


def safe_field(value, field):
    if field == 'abilities':
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            return None
        entries = list(dict.fromkeys(x.strip() for x in value if x.strip()))
        return entries or None
    if isinstance(value, str):
        return clean(value) or None
    return None


def merge(existing, observed, icon_root):
    """Pure merge; never updates existing conflicting values or user-owned data."""
    output = {str(row['id']): copy.deepcopy(row) for row in existing}
    if len(output) != len(existing):
        raise ValueError('Duplicate IDs in existing catalog; refusing to merge')
    changes, conflicts, unmatched, unverified, cosmetic = [], [], [], [], []
    seen = set()
    for src in observed:
        key = str(src.get('id', '')).strip()
        if not re.fullmatch(r'\d{1,8}', key):
            raise ValueError(f'Invalid GameWith ID: {key!r}')
        if key in seen:
            raise ValueError(f'Duplicate GameWith ID: {key}')
        seen.add(key)
        if not verified_name(src):
            unverified.append(key)
            continue
        is_new = key not in output
        name = clean(src['name'])
        dest = output.setdefault(key, {'id': key, 'name': name, 'attribute': '',
                                      'abilities': [], 'source': clean(src.get('source')) or ''})
        if is_new:
            changes.append({'id': key, 'field': 'record', 'action': 'added_verified'})
        else:
            old_name = dest.get('name')
            if meaningful(old_name) and old_name != name:
                if normalized(old_name) == normalized(name):
                    cosmetic.append({'id': key, 'field': 'name', 'kept': old_name, 'alternate': name})
                else:
                    conflicts.append({'id': key, 'field': 'name', 'technophere': old_name,
                                      'gamewith': name, 'resolution': 'existing_preserved_manual_review'})
            elif not meaningful(old_name):
                dest['name'] = name
                changes.append({'id': key, 'field': 'name', 'action': 'missing_filled'})
        if meaningful(src.get('source')) and dest.get('gamewithSource') != src['source']:
            dest['gamewithSource'] = src['source']
            changes.append({'id': key, 'field': 'gamewithSource', 'action': 'provenance'})
        for field in ALLOWED_FIELDS:
            raw = safe_field(src.get(field), field)
            if not meaningful(raw):
                continue
            old = dest.get(field)
            if meaningful(old):
                if old != raw:
                    if normalized(old) == normalized(raw):
                        cosmetic.append({'id': key, 'field': field, 'kept': old, 'alternate': raw})
                    else:
                        conflicts.append({'id': key, 'field': field, 'technophere': old,
                                          'gamewith': raw, 'resolution': 'existing_preserved_manual_review'})
                continue
            dest[field] = raw
            changes.append({'id': key, 'field': field, 'action': 'missing_filled'})
        local = icon_path(icon_root, key)
        if local and dest.get('image') != local:
            dest['image'] = local
            changes.append({'id': key, 'field': 'image', 'action': 'verified_self_hosted'})
        elif is_new and not local:
            unmatched.append(key)
    rows = sorted(output.values(), key=lambda r: (int(r['id']) if str(r['id']).isdigit() else 10**12, str(r['id'])))
    report = {'existingCount': len(existing), 'gamewithRecords': len(observed),
              'resultCount': len(rows), 'added': sum(c['field'] == 'record' for c in changes),
              'fieldUpdates': len(changes), 'conflicts': conflicts, 'cosmeticDifferences': cosmetic,
              'changes': changes, 'unverifiedGamewithIDs': unverified,
              'newWithoutLocalIconIDs': unmatched,
              'note': 'Existing conflicting names, abilities and evolution labels are preserved; only missing fields filled.'}
    return rows, report


def read_catalog(catalog):
    catalog = Path(catalog)
    manifest = load_json(catalog / 'manifest.json')
    chunks = manifest.get('chunks')
    if not isinstance(chunks, list) or not chunks:
        raise ValueError('Invalid catalog manifest: no chunks')
    records = []
    for item in chunks:
        filename = item.get('path')
        if not isinstance(filename, str) or not re.fullmatch(r'characters-\d+\.json', filename):
            raise ValueError('Unsafe catalog chunk path')
        obj = load_json(catalog / filename)
        if not isinstance(obj, dict) or not isinstance(obj.get('characters'), list):
            raise ValueError('Invalid chunk schema')
        if item.get('count') != len(obj['characters']):
            raise ValueError('Chunk count mismatch')
        records.extend(obj['characters'])
    if len(records) != manifest.get('count'):
        raise ValueError('Manifest total mismatch')
    return manifest, records


def write_snapshot(directory, manifest, rows):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    chunks = []
    for idx, start in enumerate(range(0, len(rows), 200), 1):
        name = f'characters-{idx:04d}.json'
        part = rows[start:start + 200]
        dump_json(directory / name, {'version': 1, 'characters': part})
        chunks.append({'path': name, 'count': len(part)})
    updated = copy.deepcopy(manifest)
    updated['count'] = len(rows)
    updated['chunks'] = chunks
    updated['gamewithMerge'] = {'priority': 'add_missing_preserve_conflicts',
                                'supplement': 'Technophere', 'source': 'GameWith reviewed offline input'}
    dump_json(directory / 'manifest.json', updated)
    return updated


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', default='public/catalog')
    parser.add_argument('--gamewith', default='config/data/gamewith-reviewed-4455.json')
    parser.add_argument('--public', default='public')
    parser.add_argument('--preview', default='local-reports/gamewith-safe-preview')
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--ci', action='store_true', help='Use no local backup; Actions workspace is disposable')
    args = parser.parse_args(argv)
    catalog, public, preview = Path(args.catalog), Path(args.public), Path(args.preview)
    if catalog.resolve() == preview.resolve():
        parser.error('Preview directory cannot be the live catalog')
    if args.ci and not args.apply:
        parser.error('--ci requires --apply')
    manifest, existing = read_catalog(catalog)
    src = load_json(args.gamewith)
    observed = src.get('records', []) if isinstance(src, dict) else src
    if not isinstance(observed, list):
        raise ValueError('GameWith input must contain records list')
    rows, report = merge(existing, observed, public)
    report['mode'] = 'apply' if args.apply else 'preview'
    write_snapshot(preview, manifest, rows)
    dump_json(preview / 'merge-report.json', report)
    if args.apply:
        if not args.ci:
            stamp = dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
            backup = Path('local-reports/gamewith-merge-backups') / stamp
            shutil.copytree(catalog, backup)
            report['backup'] = str(backup)
        staged_files = [preview / 'manifest.json'] + sorted(preview.glob('characters-*.json'))
        for file in staged_files:
            temp = catalog / ('.' + file.name + '.tmp')
            shutil.copy2(file, temp)
            os.replace(temp, catalog / file.name)
        valid = {f.name for f in staged_files if f.name.startswith('characters-')}
        for old in catalog.glob('characters-*.json'):
            if old.name not in valid:
                old.unlink()
        dump_json(preview / 'merge-report.json', report)
    print(json.dumps({k: report[k] for k in ('mode', 'existingCount', 'gamewithRecords',
                                            'resultCount', 'added', 'fieldUpdates')}, ensure_ascii=False))
    print('Report:', preview / 'merge-report.json')
    if not args.apply:
        print('PREVIEW ONLY: original catalog unchanged.')


if __name__ == '__main__':
    main()
