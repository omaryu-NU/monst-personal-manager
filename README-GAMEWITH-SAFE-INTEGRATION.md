# GameWith 優先・Technophere 補完: 競合保護 + 定期収集統合

## 目的と現在の安全性

前回の `merge-report.json`（ユーザーのMacで生成したプレビュー）は、既存4043件、GameWith候補4455件、結果4569件、新規追加526件、競合219件（名前217、進化2）でした。前のマージは衝突時にGameWithを無条件優先したため、No.7858「Two for all」→「モンストジェネレーション2017」やNo.9300「骸」→「火限定」という誤表示の恐れがありました。

本パッチでは **既存の異なる名前・進化形態・アビリティを絶対に上書きしません**。未登録IDを追加し、空欄項目だけを補完し、取得済みのローカル画像は優先します。表記揺れ（獣神化・改 / 獣神化改、＆ / &、全角/半角）をレポートの `cosmeticDifferences` に分離し、危険な衝突は `conflicts` に記録します。収集ソースの`source`も維持します。

**注意**：これは既存IDを守る仕組みです。GameWithの新規IDの名前が正しいことまでは保証できません。古いレビュー用スナップショット（2026-11-09）には誤抽出疑いがあるため、ユーザーがレビューしてから本番適用を有効化する必要があります。現在の本番図鑑の統合後件数は、手元の実データで再プレビューして確認してください。

## ファイル

- `scripts/merge_gamewith_primary.py` : 既存マージスクリプトの**置換版**。preview既定、`--apply`ならバックアップと適用、`--ci`はCIワークスペース用。
- `scripts/install_gamewith_safe_merge.py` : 既存の `.github/workflows/catalog-update.yml` に3つのステップを**差分挿入**。安全のためデフォルトは表示のみ。
- `tests/test_gamewith_safe_merge.py` : 10件の安全・ワークフロー検証。
- `tests/test_gamewith_primary_merge.py` : 以前のマージテストを保護方針に合わせて更新（9件）。
- `config/data/gamewith-reviewed-4455.json` : 過去にレビューされた観測レコードのスナップショット。同じ名前の既存ファイルは内容が異なる可能性があるので、ZIPから上書き前に確認すること。

## 適用（Mac / VSCodeでプロジェクト直下）

1. 現在の編集内容を確認。ZIPが `scripts/merge_gamewith_primary.py` やレビューJSONを上書きするため、必要な場合はバックアップ。

```bash
git status --short
mkdir -p ~/monst-git-backups
cp scripts/merge_gamewith_primary.py ~/monst-git-backups/merge_gamewith_primary-before-safe.py
cp config/data/gamewith-reviewed-4455.json ~/monst-git-backups/gamewith-reviewed-before-safe.json
unzip -o ~/Downloads/monst-gamewith-safe-integration.zip
```

2. テストと**本番ファイル無変更のプレビュー**。

```bash
python3 -m unittest discover -s tests -p 'test_gamewith_safe_merge.py'
python3 -m unittest discover -s tests -p 'test_gamewith_primary_merge.py'
python3 scripts/merge_gamewith_primary.py \
  --catalog public/catalog \
  --gamewith config/data/gamewith-reviewed-4455.json \
  --public public \
  --preview local-reports/gamewith-safe-preview
```

3. 要約と競合を確認。出力中 `conflicts` は**上書きしなかった差異**。`cosmeticDifferences` も保存。

```bash
python3 - <<'PY'
import json, collections
p='local-reports/gamewith-safe-preview/merge-report.json'
r=json.load(open(p,encoding='utf-8'))
for key in ('existingCount','gamewithRecords','resultCount','added','fieldUpdates'):
    print(key, r[key])
print('conflicts', len(r['conflicts']))
print('cosmeticDifferences', len(r['cosmeticDifferences']))
print('conflicts by field', dict(collections.Counter(x['field'] for x in r['conflicts'])))
print('first 20 conflicts', r['conflicts'][:20])
PY
```

4. 定期収集ワークフローへの変更を**プレビューし、差分を確認した後**に適用。

```bash
python3 scripts/install_gamewith_safe_merge.py
python3 scripts/install_gamewith_safe_merge.py --apply
npm run build
```

ワークフローには、Technophere収集後・構造検査前に `Apply safe GameWith merge` が追加されます。`GAMEWITH_MERGE_ENABLED`が設定されていない/falseなら完全スキップされ、現在の本番サイトに影響はありません。`true`でもPython単体テスト→マージ→監査→コミット→Hostingデプロイの順番なので、途中で失敗すればGitHubコミット/デプロイに進みません（既存ワークフローの設計による）。生成されたレポートはArtifactsにアップロードします。

5. `git diff`と`git status`を確認し、**生成された`public/catalog`や`catalog-update-state.json`は意図せずステージしないこと**。

```bash
git diff -- .github/workflows/catalog-update.yml scripts/merge_gamewith_primary.py
python3 -m unittest discover -s scripts -p 'test_catalog_*.py'
git add .github/workflows/catalog-update.yml scripts/merge_gamewith_primary.py scripts/install_gamewith_safe_merge.py tests/test_gamewith_safe_merge.py tests/test_gamewith_primary_merge.py config/data/gamewith-reviewed-4455.json README-GAMEWITH-SAFE-INTEGRATION.md
git commit -m 'fix: preserve conflicting catalog fields and stage safe GameWith merge'
git status --short
```

`git pull --rebase origin main`が未コミット生成物・未追跡同名ファイルに阻まれる場合は既存のバックアップ手順を使用し、強制pushや自動生成データの無条件削除をしないでください。

## 本番切り替えを有効にする条件

**まず`GAMEWITH_MERGE_ENABLED=false`のままpushして、既存ワークフローが成功することを確認してください。** ユーザーの新プレビューを確認し、追加レコードの名前（特に簡略名・カテゴリ名）をレビューしてから、GitHub Repository Variable `GAMEWITH_MERGE_ENABLED=true` に変更して手動実行します。その実行の `gamewith-safe-merge-report` artifact を確認します。

`AUTO_DEPLOY_HOSTING=true`は従来どおり。Firebase/Firestoreの所持キャラ・編成データは本パッチで操作しません。GameWith側の現行詳細がない項目についてはTechnophereの既存値を保持します。

## 注意すべき限界

- 現在のGameWith情報は固定スナップショットです。**GameWith全詳細を最新の状態へ自動更新する収集機能は追加していません**。
- 新規レコード526件という数字は前回プレビューの結果です。本パッチで同じ件数になるかは現在の `public/catalog` 次第です。
- 衝突数は表記揺れを除くため前回の219件と一致しない可能性があります。
- 画像の登録自体は既存のGameWith画像ワークフローが担い、今あるローカル画像だけマージします。
- **既存の所持キャラ・編成データを保持するため、IDは変更しません**。
