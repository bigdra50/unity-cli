#!/bin/bash
# Unity Skills Meta-Cognition Hook
# Unity 関連キーワードを検出した際に、適切なスキルへのルーティングを指示

# Unity プロジェクトでなければ何もしない
if [ ! -f "ProjectSettings/ProjectVersion.txt" ]; then
  exit 0  # 何も出力せず終了
fi

# UserPromptSubmit の hook には matcher がないため、stdin の JSON からプロンプトを取り出して絞り込む
KEYWORDS='unity|monobehaviour|scriptableobject|gameobject|\.(unity|prefab|asset|meta|asmdef|shader|uxml|uss|cs)([^a-z]|$)'
KEYWORDS+='|(nullreference|missingreference|missingcomponent)exception|cs[0-9]{4}|uitree|visualelement|ui toolkit|ugui|canvas'
KEYWORDS+='|rigidbody|collider|animator|navmesh|shader|coroutine'
KEYWORDS+='|assetbundle|addressables|playmode|editmode|play mode|edit mode|profiler|hierarchy|inspector|compile|build|(^|[^a-z])tests?([^a-z]|$)|scene|prefab|asset|debug|error|bug|verify|apk|aab'
KEYWORDS+='|コンパイル|ビルド|テスト|検証|エラー|バグ|例外|デバッグ|調査|シーン|アセット|プレハブ|スクリプト|パフォーマンス|最適化|プロファイラ|ゲームオブジェクト|コンポーネント|インスペクタ|パッケージ|依存関係|(^|[^a-z])ui([^a-z]|$)'
if ! grep -oE '"prompt" *: *"([^"\\]|\\.)*"' | cut -d: -f2- | sed -E 's/\\\\/\//g; s/\\[nrt]/ /g' | grep -qiE "$KEYWORDS"; then
  exit 0
fi

cat << 'EOF'

=== UNITY-CLI SKILL ROUTING ===

このプロジェクトでは unity-cli が利用可能です。
質問タイプに応じて適切なスキルを使用してください。

## STEP 1: 質問タイプを識別

### Layer 2 シグナル（ワークフロー）

| キーワード | スキル | 用途 |
|-----------|--------|------|
| コンパイル, テスト, 検証, verify | /unity-verify | Refresh→Compile→EditModeTest |
| エラー, バグ, 調査, debug, 例外 | /unity-debug | ErrorCapture→Classification→Analysis |
| ビルド, build, apk, aab | /unity-build | Build実行 |
| シーン, scene, GameObject配置 | /unity-scene | シーン構築（YAML フォールバック対応） |
| アセット, asset, 依存関係, prefab | /unity-asset | アセット管理（YAML フォールバック対応） |
| パフォーマンス, 最適化, profiler | /unity-perf | Profiler実行→分析 |
| UI, VisualElement, Canvas, uGUI | /unity-ui | UI 検査（UI Toolkit + uGUI 対応） |

### Layer 1 シグナル（API 操作 - エラーコード）

| パターン | 対応 |
|---------|------|
| CS0029, CS0030, CS0266 | 型変換エラー → /unity-debug |
| CS0103, CS0246, CS0234 | 名前解決エラー → /unity-debug |
| NullReferenceException | Null参照 → /unity-debug |
| MissingReferenceException | 破棄オブジェクト参照 → /unity-debug |

## STEP 2: スキル読み込み

識別されたキーワードに基づき、Skill() ツールで適切なスキルを読み込む:

1. ワークフロー質問 → 対応する /uXXX スキル
2. API 詳細が必要 → unity-guide エージェント（Task ツール）
3. バージョン情報が必要 → version-checker エージェント（Task ツール）

## STEP 3: 出力形式

### 分析結果
- 質問タイプ: [ワークフロー / API 詳細 / エラー調査 / ...]
- 推奨スキル: [/uXXX]
- 理由: [なぜこのスキルが適切か]

### 補足情報が必要な場合
- API ドキュメント参照: unity-guide エージェント使用
- Unity バージョン確認: u project info または unity-guide エージェント

## unity-cli コマンド一覧

基本操作:
- u state / u play / u stop / u pause / u refresh
- u instances / u project info

シーン・オブジェクト:
- u scene active / u scene hierarchy / u scene load <path>
- u gameobject find/create/modify/delete

アセット:
- u asset info <path> / u asset deps <path> / u asset refs <path>
- u asset prefab <gameobject> <path>

テスト・ビルド:
- u tests run edit/play / u tests list edit/play
- u build settings / u build run

コンソール・プロファイラ:
- u console get -l E / u console clear
- u profiler status/start/stop/snapshot

UI:
- u uitree dump -p "GameView" / u uitree query -p "Panel" -t Button
- u uitree inspect ref_N

===================================

EOF
