<p align="center">
  <img src="assets/icon.png" width="128" alt="VRChat Prism Studio Controller アイコン">
</p>

<h1 align="center">VRChat Prism Studio Controller</h1>

<p align="center">
  <a href="README.md">繁體中文</a> |
  <a href="README.zh-CN.md">简体中文</a> |
  <strong>日本語</strong> |
  <a href="README.en.md">English</a>
</p>

<p align="center">
  <img alt="Windows" src="https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-0078D4">
  <img alt="Version" src="https://img.shields.io/badge/version-2.0.0-blue">
  <img alt="License" src="https://img.shields.io/badge/license-MPL--2.0-green">
</p>

> **独立ツールに関する声明**
>
> VRChat Prism Studio Controller は独立したサードパーティ製ツールです。VRChat Inc.、各カメラアドオンの作者、VRCPrismStudio／haruna との公式な提携、協力、スポンサー関係、承認または推荐はありません。

VRChat Prism Studio Controller（以下 PSC）は、Windows 向けの VRChat カメラ操作、Spout2 プレビュー、写真メタデータ作業を行うデスクトップワークスペースです。[VRCPrismStudio](https://github.com/github-harunadev/VRCPrismStudio)（以下 PrismStudio）と組み合わせて使用しますが、PrismStudio の同梱、販売、再ライセンスは行いません。

PSC は VRChat を改変またはインジェクトしません。カメラ操作は OSC、映像は Spout2 を使用します。PrismStudio とサードパーティ製カメラ assets が、VRChat／Avatar 側の低レベル制御と映像ソースを担当します。

## PrismStudio の役割

haruna の公式ドキュメントによると、PrismStudio は次の機能を提供します。

- VRChat とは別に動作し、カメラ位置などをリアルタイムで VRChat に送信する。
- UniversalPatcher により VRCLens、VirtualLens2、Integral、FlexFishEye などのカメラギミックを PrismStudio 対応にする。
- PrismStudio Unity Project から Avatar のカメラを操作する。
- Unity Animation、Cinemachine、独自 C# で高度なカメラモーションを構築できる。

PSC は PrismStudio を置き換えるものではありません。PrismStudio が提供する強力な基盤の上で、デスクトップ撮影時の操作体験を改善します。

## PSC が改善するデスクトップ操作

デスクトップモードでは、VRChat、カメラ操作、PrismStudio Unity Project、写真フォルダーの間を何度も移動する必要があります。PSC は一般的な作業を一つのウィンドウに統合します。

| 利用場面 | PSC の方法 |
| --- | --- |
| VRChat のカメラ UI を隠したい | Spout2 で独立したプレビューを表示 |
| カメラを細かく動かしたい | RMB を押している間、WASD、R/F、Q/E、矢印キー、RMB ドラッグ、ホイール焦点距離を使用 |
| Avatar メニューを何度も開きたくない | カメラ profile、焦点距離、絞り、露出、AF、VL2 解像度を集約 |
| 構図を確認したい | デュアルビュー、三分割、黄金比、対角線、セーフエリア、RGB ヒストグラム、OSD |
| フォーカスポイントを素早く指定したい | Point AF／Manual Focus 中にプレビューを左クリック |
| 誤操作を避けたい | RMB を押している間だけカメラ用キーボード・ホイールを有効化 |
| 操作速度を素早く変えたい | ウィンドウの任意位置で `Ctrl+ホイール` |
| ワークスペースを調整したい | 下部 Dock の高さと AI タイムライン幅をドラッグし、設定を保存 |
| 写真情報を整理したい | ローカル VRChat log からワールド情報を取得し EXIF/XMP に書き込み |
| AI 機能を隠したい | AI コントロールを無効化すると、タイムラインと設定も非表示 |

### 実験的な AI 候補構図

AI 候補構図は**テスト中の初歩的な補助機能**であり、本プロジェクトの中心的な解決策ではありません。有効にすると次の処理を行えます。

- Spout2 プレビューを読み取り、内蔵 CV または外部モデルで評価する。
- 周回角度、俯仰、焦点距離、絞りの複数候補を試す。
- 結果をタイムラインに記録し、最高スコア候補へ移動してシャッターを切れる。

芸術的な品質は保証されず、被写体選択や撮影意図が不適切になる場合があります。撮影後は必ず人が元画像を確認してください。

## データフロー

```mermaid
flowchart LR
    A[Patch 済み Avatar カメラ] --> PS[PrismStudio Unity Project]
    PS -->|リアルタイムのカメラ情報| V[VRChat Desktop]
    V <-->|OSC 9000 / 9001| P[PSC]
    V -->|Spout2 映像| P
    P -->|プレビューと操作| U[デスクトップユーザー]
    P -->|EXIF / XMP| W[VRChat 写真フォルダー]
    P -.->|Optional / Experimental| AI[AI 候補構図]
```

## 必要な環境

### 必須

- Windows 10 または Windows 11、64-bit。
- Steam の最新正式版 VRChat、デスクトップモード。
- [PrismStudio 公式最新版](https://docs.haruna.dev/en/vrcprismstudio/)。
- Avatar に導入済みで PrismStudio が対応しているカメラギミック：
  - VRCLens
  - VirtualLens2
  - Integral
  - FlexFishEye
- PrismStudio 公式 UniversalPatcher を Avatar カメラに適用済み。

> PrismStudio とサードパーティ製カメラは別製品です。カメラギミックのバージョンは UniversalPatcher の対応範囲と一致する必要があります。

### PrismStudio と VRChat の準備

1. VRChat Avatar Unity Project に対応カメラギミックを導入する。
2. PrismStudio の UniversalPatcher をインポートする。
3. Avatar で `PrismStudio Auto Setup → Auto Detect` を実行するか、対応カメラを手動選択する。
4. Avatar とカメラが正しく検出されたことを確認し、`Start Patching` を押す。
5. Avatar 内に `PrismStudio` オブジェクトが作成されたことを確認し、Avatar をアップロードする。
6. VRChat の `Options → OSC` で OSC が有効であることを確認し、`Reset Config` を押す。
7. `Expressions → Quick Actions` で Avatar をリセットする。初回利用、Avatar 更新、PC 変更時に必要。
8. Patch 済み Avatar を読み込む。
9. `Expressions → PrismStudio → Toggle PrismStudio` を有効にする。
10. 必要に応じて `Fix Position to World Origin`、`Fix Position to Current`、`Do not fix position` を選ぶ。公式は位置を固定しないモードを一般不推奨としています。
11. VRCLens の場合は `Expressions → VRCLens → Settings` で `Stabilize` をオフにする。
12. Unity Hub で PrismStudio Unity Project を開き、現在のカメラを選択する。本番では `Play Mode` または `Build & Run` を推奨。

Avatar、Unity、UniversalPatcher の詳細は公式マニュアルに従ってください。

### Spout2 プレビューの確認

PrismStudio／サードパーティ製カメラ、または VRChat Native Streaming が Spout2 で受信可能な映像を発信している必要があります。

1. PSC の「プレビュー設定」で `VRCSender1`、`VRCSender2`、`Auto`、`VRChat`、`VL2_Spout` などのソースを選ぶ。
2. 「スキャン／再接続」を押す。
3. カメラ映像が表示されたら Spout2 経路は正常です。

VRChat Native カメラの場合、PSC の「VRChat Spout ストリームを有効化」を押して `/usercamera/Streaming` に OSC を送信し、表示された送信元を選択できます。

## PSC のインストール

### インストーラー：一般ユーザー向け

1. [GitHub Releases](https://github.com/mcpvplock09/VRChatPrismStudioController/releases) を開く。
2. `VRChatPrismStudioController-2.0.0-Setup.exe` をダウンロードする。
3. インストーラーを実行する。
4. 必要ならデスクトップショートカットを選び、インストールを完了する。

- インストール先は `%LOCALAPPDATA%\Programs\VRChatPrismStudioController`。
- 管理者権限と Python は不要。
- 空の `model/` を作成しますが、モデル重みは含みません。
- `config.json` は初回起動時に作成されます。
- アップグレード時は `config.json` と `model/` を保持します。
- アンインストールは既定で設定とモデルを保持し、対話式アンインストーラーで明確に `Yes` を選んだ場合だけ削除します。

> 現在の配布 exe はコード署名されていないため、SmartScreen が「不明な発行元」と表示する場合があります。必ず本プロジェクトの GitHub Releases から取得してください。

### Portable ZIP

1. `VRChatPrismStudioController-portable-2.0.0.zip` をダウンロードする。
2. ローカルフォルダーへ**完全に展開**する。
3. 中の `VRChatPrismStudioController.exe` を実行する。

ZIP のプレビュー画面から直接 exe を起動しないでください。

### ソースから起動

開発、コード変更、または基本インストーラーに含まれない外部 AI バックエンドを使う場合のみ必要です。

1. 64-bit Python `3.10.6` を導入し、Tcl/Tk と pip を残す。
2. PowerShell でプロジェクトフォルダーへ移動する。
3. 仮想環境を作成して有効化する。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

4. 今回の検証済み依存関係を導入する。

```powershell
python -m pip install numpy==2.2.6 Pillow==11.3.0 SpoutGL==0.1.1
```

5. 起動する。

```powershell
python start.py
```

`start.bat` をダブルクリックしても起動できます。旧 `python vrc_psc.py` 入口は削除済みです。

`requirements.txt` には互換範囲を記載しています。上記は今回実際に検証した版です。

## バージョンと依存関係

最終手動検証日：**2026-11-14**。

| 項目 | バージョン | 用途 |
| --- | --- | --- |
| PSC | `2.0.0` | 本プロジェクト |
| Windows | 10 Pro 24H2 build `26100.4770`、AMD64 | 検証環境 |
| VRChat | Steam 最新正式版 | 自動更新のため build 固定なし |
| PrismStudio | 公式最新正式版 | 固定せず公式 release notes を確認 |
| Python | `3.10.6` x64 | ソース実行時のみ |
| Tcl/Tk | `8.6.12` | Tkinter UI |
| NumPy | `2.2.6` | 画像・数値計算 |
| Pillow | `11.3.0` | 画像・メタデータ |
| SpoutGL | `0.1.1` | Spout2 受信 |
| PyTorch | `2.14.1+cu132` | 任意、外部 TorchScript モデル |
| OpenCV | `5.0.0.93` | 任意 |
| ONNX Runtime | 基本検証環境外 | 任意、外部 ONNX モデル |
| PyInstaller | `6.22.3` | release build |
| Inno Setup | `6.7.3` | Windows installer build |

基本インストーラーには PyTorch、OpenCV、ONNX Runtime、モデル重みは含まれません。内蔵 CV 評価器は外部モデルなしで利用できます。

## 初回利用

1. VRChat を起動する。
2. カメラ導入済みかつ PrismStudio patch 済みの Avatar を読み込む。
3. `Toggle PrismStudio` を有効にする。
4. PrismStudio Unity Project を起動し、Play Mode／Build & Run にする。
5. PSC を起動する。
6. VRCLens、VirtualLens2、Integral、FlexFishEye、VRChat Native のいずれかを選ぶ。
7. Spout2 ソースを選び、「スキャン／再接続」を押す。
8. プレビュー表示を確認する。
9. VRChat 写真フォルダー、撮影者、著作権、キーワードを設定する。
10. レンズ、露出、フォーカス、ガイド、ワークスペースを調整する。

## 操作方法

### カメラ操作

入力欄や通常 UI の操作中にカメラが動かないよう、**カメラ用キーボード・ホイール操作はプレビュー上で RMB を押している間だけ有効**です。

| 操作 | 機能 |
| --- | --- |
| RMB を押す | カメラ操作を有効化 |
| RMB ドラッグ | 視点回転 |
| `W` / `A` / `S` / `D` | 前後左右移動 |
| `R` / `F` | 上昇／下降 |
| `Q` / `E` | Roll |
| 矢印キー | Pitch／Yaw |
| `Shift` を押す | 移動速度を上げる |
| RMB 押下中のホイール | 焦点距離 |
| `Ctrl+ホイール` | ウィンドウ任意位置で感度を変更。ズームは行わない |
| RMB 押下中の `Home` | カメラ位置と角度をリセット |
| プレビューを左クリック | Point AF／Manual Focus で焦点を設定 |

RMB を離すと、キーボードと焦点距離ホイール操作は停止します。

### AF 枠

- VirtualLens2 Point AF のフォーカス枠はクリック後も表示されます。
- Manual Focus もプレビュークリックで焦点を設定できます。
- Face Detection／Selfie AF では Point AF 用のクリックフォーカス枠を表示しません。

### ワークスペース

- プレビューと下部 Dock の sash をドラッグして Dock の高さを変更できます。
- AI 有効時は AI タイムラインの幅を変更できます。
- 許可範囲内の値が保存され、次回起動時に復元されます。
- AI スキャン中またはモデル読み込み中は AI コントロールを閉じられません。

## 写真メタデータ

「写真フォルダー」を VRChat の出力先に設定します。PSC は watcher 起動後に現れた新しい PNG／JPEG を処理します。

- IFD0：Make、Model、Software、DateTime、任意の Artist／Copyright。
- Exif SubIFD：DateTimeOriginal、OffsetTimeOriginal、FNumber、FocalLength、FocalLengthIn35mmFilm、ExposureBiasValue、Lens、Colour Space、VRC metadata JSON。
- XMP：CreatorTool、日付、レンズ、撮影者、キーワード、ワールド ID／名前、instance、フォーカスモード、OSC 生値。

`FocalLengthIn35mmFilm` は現在、撮影時の UI 焦点距離を互換用フィールドとして直接使用します。物理センサーによる正確な 35mm 判換算ではありません。

ISO や露出時間は捏造しません。JPEG は metadata segment、PNG は metadata chunk だけを更新し、元の圧縮画像を再エンコードしません。

自動 watcher が写真を認識しない場合は、写真フォルダーを設定して「最新写真に情報を付与」を押してください。

## ワールド情報

- PSC は VRChat 実行中のみ最新の `output_log_*.txt` を読み取ります。
- 公開 group instance と `~private(...)` instance に対応。
- VRChat 終了後は履歴ワールドを表示しません。
- ワールド名はローカル log から取得し、ログイン情報に依存しません。
- log フォルダーは手動指定できます。

## トラブルシューティング

### プレビューが空

- VRChat が実行中か確認。
- Avatar が読み込まれ、`Toggle PrismStudio` が有効か確認。
- `Options → OSC → Reset Config` を実行し、Avatar をリセット。
- VRCLens の `Stabilize` をオフ。
- PrismStudio または VRChat Native Streaming が Spout2 を発信しているか確認。
- PSC で再スキャンし、`VRCSender1`、`VRCSender2`、`Auto` などを試す。

### カメラキーやホイールが反応しない

- プレビュー上で RMB を押している必要があります。
- OSC が有効で、Avatar が未 patch 状態へ戻っていないか確認。
- PSC の camera profile と実際のカメラが一致するか確認。
- OSC ports `9000/9001` が他アプリと競合していないか確認。

### AI モデルが読み込めない

- 基本インストーラーは内蔵 CV のみを含みます。
- 外部 `.onnx`、`.pt`、`.pth`、`.ts` には対応 runtime が必要です。
- 失敗時は内蔵評価器へ fallback します。状態表示とモデル形式を確認してください。

### ワールド情報が空

- VRChat が実行中である必要があります。
- log フォルダーが `%USERPROFILE%\AppData\LocalLow\VRChat\VRChat` を指しているか確認。
- ワールド切替直後は最新 log の書き込みを待ちます。

### 映像が不安定

PrismStudio 公式 [Frame Stabilize Guide](https://docs.haruna.dev/en/vrcprismstudio/laggy/) を参照してください。一般的には VRChat 60 FPS、PrismStudio 120 FPS ですが、PC と録画環境に合わせて調整してください。

### Python／Tkinter の `init.tcl` が見つからない

ローカル Python の Tcl/Tk インストール問題であり、PSC の Python パッケージ不足ではありません。公式 Python を修復し、Tcl/Tk の存在を確認してください。インストール版にはシステム Python は不要です。

## 開発とテスト

```powershell
python -m unittest discover -s tests -v
python start.py --headless-self-test
python start.py --config-migration-test
python start.py --smoke-test-seconds 5
```

現在のバージョンは 42 件の自動テストで、カメラ換算、OSC、Config、ワールド log、EXIF／XMP、プレビュー、UI 操作を検証しています。

```powershell
python -m pip install -r requirements-dev.txt
.\scripts\build_release.ps1
```

onedir／Portable ZIP のみ：

```powershell
.\scripts\build_release.ps1 -SkipInstaller
```

## プロジェクト構成

```text
start.py / start.bat       正式入口
core/camera/               OSC、キャリブレーション、camera profile、制御
core/spout2/               Spout2 receiver と Windows OpenGL context
core/photo/                EXIF、XMP、photo watcher
core/world/                ローカル VRChat process と world log
core/config/               Config v2、atomic write、v1 migration
core/startup/              background task と service state
ai/                        美学評価と実験的 AI framing
ui/                        Tk UI、theme、font
lang/                      4言語 strings
installer/                 Inno Setup と installer translations
tests/                     automated tests
```

## Contributing／コントリビューション

メンテナー：

- **湊しずむ**

Issue／Pull Request には次を含めてください。

- Windows バージョン。
- PSC バージョン。
- 最後に確認した PrismStudio バージョン。
- 使用 camera gimmick と Avatar patch 状態。
- Spout sender 名、OSC 設定。
- 完全なエラーと再現手順。

パスワード、Cookie、個人 log、機密写真をアップロードしないでください。コード変更後は 42 件のテスト、headless self-test、実際の Windows GUI smoke test を実行してください。

## AI Assistance

本プロジェクトの AI 利用は次のとおりです。

- **初期フレームワークと機能補完：Gemini**
- **その後の AI 機能開発とコードリファクタリング：DeepSeek**
- すべての提供機能は人が統合し、テストしています。

手動テストは完全な無バグ保証ではありません。AI 支援コードでは特に次の問題が起こり得ます。

- 存在しない API、パッケージ、引数、バージョン。
- Windows、Unity、VRChat への誤った前提。
- threading、Tkinter callback、race condition、終了順序。
- error handling、fallback、データ保持、security／privacy の見落とし。
- 重複、過剰な複雑化、一貫性のない実装。
- happy path だけのテスト。
- 実験的 AI 候補構図を信頼できる撮影判断と誤認すること。

AI coding assistance とアプリ内の AI 候補構図は別の概念です。貢献者は code review、42 件のテスト、実際の VRChat／PrismStudio 環境、人の写真確認で品質を判断し、AI 生成やテスト成功だけを完全な保証にしないでください。

## License

本プロジェクトのソースコードは [Mozilla Public License 2.0](LICENSE) です。

Copyright (c) 2026 mcpvplock09.

このライセンスは本プロジェクトのコードだけに適用されます。PrismStudio、VRChat、VRCLens、VirtualLens2、Integral、FlexFishEye、Spout2 など第三者の名称、asset、ライセンスは各権利者に帰属します。

## Special Thanks

- **[haruna](https://github.com/github-harunadev)**：PrismStudio と、本プロジェクトが利用するリアルタイム外部カメラ制御、Unity 操作、UniversalPatcher の基盤を制作。
- **[VRCPrismStudio 公式ドキュメント](https://docs.haruna.dev/en/vrcprismstudio/)**：インストール、camera patch、frame stabilization の詳細。
- VRChat、Spout2、SpoutGL、NumPy、Pillow、PyInstaller、Inno Setup のオープンソース／ツール生態系。

Special Thanks は公式な提携、協力、スポンサー関係、推薦を意味しません。

---

<p align="center">
  <a href="README.md">繁體中文</a> |
  <a href="README.zh-CN.md">简体中文</a> |
  <strong>日本語</strong> |
  <a href="README.en.md">English</a>
</p>
