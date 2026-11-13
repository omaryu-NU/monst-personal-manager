#!/usr/bin/env python3
"""Idempotently install opt-in safe merge into catalog-update.yml; preview default."""
import argparse
import difflib
from pathlib import Path

ANCHOR = '      - name: Audit local catalog\n'
BLOCK = '''      # GameWith safe supplement runs AFTER Technophere collection, BEFORE audits/commit.
      # Disabled by default; enable Repository Variable GAMEWITH_MERGE_ENABLED=true
      # only after reviewing local preview and validating against the production snapshot.
      - name: Verify safe GameWith merge tests
        if: vars.GAMEWITH_MERGE_ENABLED == 'true'
        run: python3 -m unittest discover -s tests -p 'test_gamewith_safe_merge.py'
      - name: Apply safe GameWith merge
        if: vars.GAMEWITH_MERGE_ENABLED == 'true'
        run: |
          python3 scripts/merge_gamewith_primary.py \\
            --catalog public/catalog \\
            --gamewith config/data/gamewith-reviewed-4455.json \\
            --public public \\
            --preview local-reports/gamewith-safe-actions \\
            --apply --ci
      - name: Upload safe merge conflict report
        if: always() && vars.GAMEWITH_MERGE_ENABLED == 'true'
        uses: actions/upload-artifact@v4
        with:
          name: gamewith-safe-merge-report
          path: local-reports/gamewith-safe-actions/merge-report.json
          if-no-files-found: warn
          retention-days: 14
'''


def patch(text):
    if '      - name: Apply safe GameWith merge\n' in text:
        return text
    if text.count(ANCHOR) != 1:
        raise ValueError('Expected exactly one audit step; refusing workflow modification')
    if '      - name: Collect and verify catalog\n' not in text:
        raise ValueError('Cannot find collector step')
    return text.replace(ANCHOR, BLOCK + ANCHOR)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--workflow', default='.github/workflows/catalog-update.yml')
    p.add_argument('--apply', action='store_true')
    a=p.parse_args()
    path=Path(a.workflow)
    old=path.read_text(encoding='utf-8')
    new=patch(old)
    if new==old:
        print('ALREADY INSTALLED; no change')
        return
    print(''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                       fromfile=str(path),tofile=str(path)+' (patched)')))
    if a.apply:
        path.write_text(new,encoding='utf-8')
        print('Applied. GAMEWITH_MERGE_ENABLED defaults to OFF.')
    else:
        print('PREVIEW ONLY. To apply: add --apply')


if __name__=='__main__':
    main()
