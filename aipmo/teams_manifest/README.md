# Teams アプリマニフェスト — AI スクラムマスター

## 設定手順

### 1. 環境変数を設定（AI PMO サーバー側）

```bash
export PERXONA_CONNECT_KEY="pk_..."    # console.perxona.ai → Management → Connect API Keys
export PERXONA_AVATAR_ID="avt_..."    # Perxona コンソールのアバター ID
export PERXONA_SCENE_ID="scn_..."     # シーン ID
export PERXONA_VOICE_ID="vce_..."     # ボイス ID
```

### 2. manifest.json を編集

`YOUR_AIPMO_HOST` を実際のサーバーホスト名に置き換える（例: `aipmo.example.com`）。

```bash
sed -i 's/YOUR_AIPMO_HOST/aipmo.example.com/g' manifest.json
```

### 3. アイコンを用意

- `color.png`: 192×192 px（フルカラー）
- `outline.png`: 32×32 px（白または透明背景の輪郭アイコン）

Perxona アバター画像または AI PMO ロゴを使用してください。

### 4. アプリパッケージを ZIP 化して Teams にアップロード

```bash
zip aipmo-scrum.zip manifest.json color.png outline.png
```

Teams 管理センター（または Teams クライアントの「アプリを管理」）から ZIP をアップロード。

### 5. HTTPS が必要

Perxona `<sv-presenter>` は HTTPS のオリジンでのみ動作します。
開発時は ngrok 等でトンネルして HTTPS URL を取得してください。

```bash
ngrok http 8080
# → https://xxxx.ngrok.io/scrum を manifest.json の contentUrl に設定
```

## スクラムの流れ

1. チームメンバーが Teams の「デイリースクラム」タブを開く
2. 「スクラムを開始」ボタンを押す（ブラウザ音声制限のため必須）
3. Perxona アバターが喋り出す：
   - **開会**: 日付・全体進捗 % を読み上げ
   - **メンバー別**: WBS の owner フィールドを見て、進行中・ブロック・完了を読み上げ
   - **締め**: 予測完了日（あれば）を読み上げ
4. 完了時に DECISIONS ログに `daily_scrum_completed` を記録

## WBS との連携

`wbs.yaml` の各ノードに `owner` フィールドがあれば自動でメンバーを認識します。

```yaml
- id: "1.1"
  name: 要件定義
  status: in_progress
  owner: 田中         # ← これが読み上げられる
  effort: 3
```
