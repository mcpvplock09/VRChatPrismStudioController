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
  <img alt="Version" src="https://img.shields.io/badge/version-2.9.0-blue">
  <img alt="License" src="https://img.shields.io/badge/license-MPL--2.0-green">
</p>

> **独立ツールに関する声明**
>
> VRChat Prism Studio Controller は独立したサードパーティ製ツールです。VRChat Inc.、各カメラアドオンの作者、VRCPrismStudio／haruna との公式な提携、協力、スポンサー関係、承認または推荐はありません。

VRChat Prism Studio Controller（以下 PSC）は、Windows 向けの VRChat カメラ操作、Spout2 プレビュー、写真メタデータ作業を行うデスクトップワークスペースです。[VRCPrismStudio](https://github.com/github-harunadev/VRCPrismStudio)（以下 PrismStudio）と組み合わせて使用しますが、PrismStudio の同梱、販売、再ライセンスは行いません。

PSC は VRChat を改変またはインジェクトしません。カメラ操作は OSC、主映像は Spout2 を使用し、Integral のリアルタイムファインダーは利用可能なら Windows Graphics Capture、必要な場合は Win32 で VRChat ウィンドウから取得します。PrismStudio とサードパーティ製カメラ assets が、VRChat／Avatar 側の低レベル制御と映像ソースを担当します。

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
| ワークスペースを調整したい | 下部 Dock の高さと右下のモニターパネル幅を調整し、設定を保存 |
| 写真情報を整理したい | ローカル VRChat log からワールド情報を取得し EXIF/XMP に書き込み |
| 表示言語を切り替えたい | ウィンドウ上部のツールバーから自動、繁体字中国語、簡体字中国語、日本語、英語を即時切り替え |

## データフロー

```mermaid
flowchart LR
    A[Patch 済み Avatar カメラ] --> PS[PrismStudio Unity Project]
    PS -->|リアルタイムのカメラ情報| V[VRChat Desktop]
    V <-->|OSC 9000 / 9001| P[PSC]
    V -->|Spout2 映像| P
    P -->|プレビューと操作| U[デスクトップユーザー]
    P -->|EXIF / XMP| W[VRChat 写真フォルダー]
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

> PrismStudio、UniversalPatcher、Avatar、Unity、OSC の完全な導入と初回設定は [PrismStudio 公式ドキュメント](https://docs.haruna.dev/en/vrcprismstudio/) を参照してください。README では公式操作チュートリアルを重複して掲載しません。

### Spout2 プレビューの確認

PrismStudio／サードパーティ製カメラ、または VRChat Native Streaming が Spout2 で受信可能な映像を発信している必要があります。

1. PSC の「プレビュー設定」で `VRCSender1`、`VRCSender2`、`Auto`、`VRChat`、`VL2_Spout` などのソースを選ぶ。
2. 「スキャン／再接続」を押す。
3. カメラ映像が表示されたら Spout2 経路は正常です。

VRChat Native カメラの場合、PSC の「VRChat Spout ストリームを有効化」を押して `/usercamera/Streaming` に OSC を送信し、表示された送信元を選択できます。

### Integral ファインダー＋撮影結果

> [!WARNING]
> `IntegralCaptureBridge-1.1.0` は Unity 2022.3、NDMF 1.14.1、Modular Avatar 1.17.1 の synthetic NDMF build と `.unitypackage` インポートを検証済みですが、VRChat 上での最終 HUD 位置と `VRCSender1` 分離は未検証です。使用前に Unity プロジェクトをバックアップしてください。

1. 展開した `IntegralCaptureBridge-1.1.0.zip` を ALCOM／VCC の User Packages に追加します。PSC VPM repository が公開済みの場合は repository から直接導入することもできます。不足している NDMF `1.14.1+` と Modular Avatar `1.17.1+` は依存関係から導入されます。手動の場合は `IntegralCaptureBridge-1.1.0.unitypackage` をインポートしますが、外部依存は VPM で導入してください。
2. PrismStudio 1.17 UniversalPatcher で Integral を patch します。
3. `PSC Integral Capture Bridge.prefab` を Avatar へドラッグし、**Install bridge** を有効にします。HUD の位置や大きさを変える場合は prefab 内の `Display Anchor` を調整します。
4. NDMF で通常どおり build して Avatar をアップロードします。bridge prefab、marker、MA Bone Proxy は build 結果に残りません。prefab を削除するか **Install bridge** を無効にすると停止できます。
5. VRChat をウィンドウまたはボーダーレスで起動し、公式カメラを Stream Camera モードで開いて `VRCSender1` を有効にします。
6. PSC で Integral を選択し「ファインダー＋撮影結果」を有効化します。リアルタイムファインダーがメイン、撮影結果が右上の小窓になります。小窓または「交換」で切り替えます。
7. FOV、アスペクト比、Avatar 配置を変更した場合は「ファインダーを調整」で PrismStudio Integral Preview HUD を囲み直します。

1.0.0 から更新する場合は、旧 standalone editor script／重複インストールを削除し、1.1.0 をインポートして packaged prefab を追加してください。1.1.0 は strict prefab-only で、有効な prefab がない場合は Avatar を自動変更しません。

ファインダーは Windows Graphics Capture を優先し、システムの取得サービスが利用できない、または初期化に失敗した場合は Win32 `PrintWindow`／`BitBlt` へ自動的に切り替えます。結果は VRChat 公式カメラの Spout 出力を使用します。PSC は結果ストリーム開始前に公式カメラの UI mask を無効化し、UI layer のファインダーが結果へ混入しないようにします。

### Ochikage OSC Unity Bridge

`OchikageOscBridge-1.0.0.unitypackage` は**任意**の NDMF／Modular Avatar bridge です。Ochikage のネイティブ操作には必要ありません。

次の場合だけ導入してください。

- Ochikage の右手方向取得だけでなく、PSC から影の方位と仰角を数値で正確に操作したい。
- XYZ フレーミング移動と正投影スケールを使いたい。
- Bridge パラメーターを含む lighting preset を保存・適用・管理したい。

次の場合は不要です。

- Ochikage ネイティブの Enable、Blur、RGBA、Local、Solid、右手方向だけを使う。
- Ochikage を使わない、または VRChat ネイティブメニューだけで操作する。
- DecoVision、UMHL、LLC を使う。これらの plugin に Ochikage bridge は不要です。

導入手順：

1. VPM で NDMF `1.14.1` 以上 `2.0` 未満、Modular Avatar `1.17.1` 以上 `2.0` 未満を導入します。
2. Ochikage `1.3.x` を導入し、`OchikageMA` prefab を Avatar 下に配置します。
3. `Assets → Import Package → Custom Package` から `OchikageOscBridge-1.0.0.unitypackage` をインポートします。
4. `PSC Ochikage OSC Bridge.prefab` を Avatar root 下に置き、**Install bridge** を有効のままにします。
5. NDMF で通常どおり build し、Avatar を upload します。
6. VRChat に新しいパラメーターが出ない場合は `Options → OSC → Reset Config` を実行し、PSC の Ochikage OSC plugin で **Redetect** を押します。

Bridge は local-only かつ network 非同期の正規化 float を六つ追加します。Azimuth `-180°..180°`、Elevation `-90°..90°`、OffsetX／Y／Z `-100..100 cm`、Scale は正投影 size `2..50` です。

Bridge 導入中は PSC の Ochikage ネイティブ右手方向 button が非表示になります。**Install bridge** を解除するか prefab を削除して再 build／upload すると元に戻ります。Bridge は元の Ochikage prefab、material、Animator Controller を書き換えず、Ochikage asset も同梱しません。

> Unity 2022.3 の synthetic NDMF と `.unitypackage` import 検証は通過しています。Ochikage bridge は VRChat 実機では未検証です。使用前に Unity プロジェクトをバックアップしてください。

## PSC のインストール

### インストーラー：一般ユーザー向け

1. [GitHub Releases](https://github.com/mcpvplock09/VRChatPrismStudioController/releases) を開く。
2. `VRChatPrismStudioController-2.9.0-Setup.exe` をダウンロードする。
3. インストーラーを実行する。
4. 必要ならデスクトップショートカットを選び、インストールを完了する。

- インストール先は `%LOCALAPPDATA%\Programs\VRChatPrismStudioController`。
- 管理者権限と Python は不要。
- AI モデル用ディレクトリの作成やインストールは行いません。
- `config.json` は初回起動時に作成されます。
- アップグレード時は `config.json` と `plugin-data/` を保持し、旧版の `model/` ディレクトリを削除します。
- アンインストールは既定で設定、プラグインのお気に入り、モデルを保持し、対話式アンインストーラーで明確に `Yes` を選んだ場合だけ削除します。

> 現在の配布 exe はコード署名されていないため、SmartScreen が「不明な発行元」と表示する場合があります。必ず本プロジェクトの GitHub Releases から取得してください。

### Portable ZIP

1. `VRChatPrismStudioController-portable-2.9.0.zip` をダウンロードする。
2. ローカルフォルダーへ**完全に展開**する。
3. 中の `VRChatPrismStudioController.exe` を実行する。

ZIP のプレビュー画面から直接 exe を起動しないでください。

### ソースから起動

開発またはコード変更を行う場合のみ必要です。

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
python -m pip install numpy==2.2.6 Pillow==11.3.0 SpoutGL==0.1.1 wgc-python==2.1.1
```

5. 起動する。

```powershell
python start.py
```

`start.bat` をダブルクリックしても起動できます。旧 `python vrc_psc.py` 入口は削除済みです。

`requirements.txt` には互換範囲を記載しています。上記は今回実際に検証した版です。

## バージョンと依存関係

最終手動検証日：**2026-12-15**。

| 項目 | バージョン | 用途 |
| --- | --- | --- |
| PSC | `2.9.0` | 本プロジェクト |
| Windows | 10 Pro 24H2 build `26100.4770`、AMD64 | 検証環境 |
| VRChat | Steam 最新正式版 | 自動更新のため build 固定なし |
| PrismStudio | 公式最新正式版 | 固定せず公式 release notes を確認 |
| Python | `3.10.6` x64 | ソース実行時のみ |
| Tcl/Tk | `8.6.12` | Tkinter UI |
| NumPy | `2.2.6` | 画像・数値計算 |
| Pillow | `11.3.0` | 画像・メタデータ |
| SpoutGL | `0.1.1` | Spout2 受信 |
| wgc-python | `2.1.1` | Windows Graphics Capture |
| PyInstaller | `6.22.3` | release build |
| Inno Setup | `6.7.3` | Windows installer build |

## バージョン履歴

### 2.9.0 — 2026-12-25

- 実験的な ToneLoom OSC v0.4.0 プラグインを追加しました。Unity bridge なしで ToneLoom 1.3.00 のネイティブな受光、調色、逆光、輪郭光、影、方向、AudioLink 強度を直接制御します。非圧縮の制御値はネイティブ parameter を使い、4-bit、5-bit、巡回同期の圧縮モードは対応する `…/Raw` 入口へ自動で送信します。ToneLoom の内部同期 bit は送りません。
- ToneLoom には、全体方向ドームと垂直／水平スライダーを備えた常設の方向プレビュー、逆光／輪郭光用の色相・彩度パレット、PCS 既定値へのリセット、作成・適用・名前変更・複製・削除・並べ替え・インポート／エクスポートに対応するお気に入りがあります。
- ToneLoom は実際にアップロードした VRChat Avatar でのローカル／リモート同期検証が未完了のため、実験機能として扱ってください。
- 自動テストを 299 件に拡張し、ローカル専用の非公開プラグインがバンドルや Portable ZIP に入らないよう、公開 Release 向けのプラグイン除外検査を追加しました。

### 2.8.0 — 2026-12-15

- VirtualLens2 高解像度撮影に露出 bracket を追加しました。Standard `-1/0/+1 EV`、High Contrast `-2/0/+2 EV`、5 枚 Fine、1/3-stop 単位で `-3..+3 EV` を選べる Custom に対応します。
- 現在の露出を基準にし、完了、timeout、cancel、終了時に元の解像度と raw OSC 露出へ復帰します。各写真には計画露出と実際の画像 dimension を metadata として固定します。
- Photo watcher は完全で decode 可能な画像を待ってから tagging し、誤ったサイズ、古いファイル、未完了ファイルを拒否します。
- LLC Shader Controller を v2.1.0 に更新し、backlight と rimlight の color group に HSV field、HDR intensity、任意の opacity を追加しました。
- 露出 bracket、raw baseline 復元、capture race、完全ファイル検査、LLC color group を含む自動テストを 276 件に拡張しました。

### 2.7.1 — 2026-12-03

- packaged EXE smoke 後に `plugin-data/`、`config.json`、`vrcpsc.log` が Portable ZIP へ残る packaging 順序を修正しました。
- 公開 archive 作成直前に runtime のユーザーデータを再度削除します。

### 2.7.0 — 2026-12-03

- VirtualLens2 に 4K／8K 高解像度撮影 menu を追加し、解像度切替後 750 ms 待って VRChat 公式カメラ撮影を実行します。
- 新しい写真を検出した場合、15 秒 timeout、キャンセル、アプリ終了のいずれでも 1080p へ自動復帰します。
- 高解像度 menu は VirtualLens2 profile のみ表示し、最後に選んだ 4K／8K 設定を保存します。
- 既存の月別 folder 内に追加された写真を root mtime cache が検出できない問題を修正しました。
- 高解像度 sequence、timer、cancel、camera restriction、nested folder photo detection を含む自動テストを 261 件に拡張しました。

### 2.6.0 — 2026-11-22

- ShadowField OSC v1.0.0 を追加し、ShadowField 1.2.2 の方向 offset、shadow、AO、exposure、bloom、volume effect、hatching、表示 mode、favorites を直接制御します。追加の Unity bridge は不要です。
- Integral Capture Bridge を v1.1.0 に更新し、削除可能な Modular Avatar prefab＋MA Bone Proxy に変更しました。NDMF build 後に bridge prefab、marker、runtime component は残りません。
- Unity 2022.3、NDMF 1.14.1、Modular Avatar 1.17.1 の synthetic build と `.unitypackage` import を検証済みです。VRChat 上での最終 HUD 位置と `VRCSender1` 分離は未検証です。
- Integral bridge の Unity compile／package import 検証 script と clean package build を追加し、自動テストを 254 件に拡張しました。

### 2.5.0 — 2026-11-19

- LLC Shader Controller を v2.0.1 に更新し、LLC 2.12.2 の静的 catalog で光源、色、方向、lilToon、Poiyomi、合計 79 個の制御可能なパラメーターを扱います。
- LLC に展開／圧縮 OSC capability 検出、Avatar ごとの capability cache と再検出、Shader 診断、Shader をまたぐ lighting preset を追加しました。
- Ochikage OSC v1.0.2 と任意の Unity bridge を追加し、ネイティブ shadow 操作、正確な方位／仰角、XYZ framing、scale、HSVA、お気に入り、Avatar ごとの local state に対応しました。
- plugin runtime の読み込みと contract probe を分離し、言語資源を plugin ごとに移動したため、壊れた plugin や locale が他へ影響しなくなりました。
- source／packaged smoke、plugin locale packaging 検査、2 種類の Unity bridge package を release build に追加し、自動テストを 226 件に拡張しました。

### 2.4.0 — 2026-11-18

- LLC Shader Controller v1.0.0 を追加し、13 個の LLC 直接制御と lighting preset に対応しました。
- UMHL LightingEnhancer を v1.3.0 に更新し、「光源／逆光／プリセット」3 タブ、左固定 direction dome、狭い画面向け layout を追加しました。
- UMHL と LLC の水平方向 control を 0–100% の循環式に変更しました。
- plugin と設定 page の responsive scroll と theme を改善し、自動テストを 143 件に拡張しました。

### 2.3.0 — 2026-11-18

- preview worker、camera input、presenter を再構成し、安定した Spout2 受信経路、OSC 一括送信、約 30 FPS のプレビューを復元しました。
- 廃止済みの AI 候補構図、モデル読み込み、スコア timeline、関連設定を削除しました。Config は schema v5 に更新され、旧 AI 設定を除去します。
- 言語とテーマの切り替えをグローバルツールバーへ移動し、幅調整可能な「モニター／VRChat」右下ワークスペース、scroll frame、scrollbar theme を改善しました。
- UMHL LightingEnhancer v1.2.2 を追加し、20 個の OSC コントロール、HSV color field、半球 dome の太陽方向 preview、角度 slider、お気に入りに対応しました。
- 自動テストを 121 件に拡張し、新 plugin の manifest、OSC、お気に入り、color、direction 変換、UI contract を検証します。

### 2.2.0 — 2026-11-16

- カメラ制御を独立して読み込める adapter に分割し、VRCLens、VirtualLens2、Integral、FlexFishEye、VRChat Native ごとに対応する専用設定を保持できるようにしました。
- Integral のリアルタイムファインダー＋撮影結果、PiP 交換、保存可能なファインダー調整、Windows Graphics Capture 失敗時の Win32 fallback を追加しました。
- 内蔵プラグインワークスペースと DecoVision v1.3.5b を追加し、65 個の OSC コントロール、検索・並べ替え・インポート・エクスポート可能なお気に入りを提供します。
- カメラ設定、プレビュー／VRChat、プラグインの 3 タブ構成を追加し、responsive layout、scroll、theme、control 操作を改善しました。
- Config を schema v4 に更新し、v1–v3 の migration、camera adapter 設定、plugin workspace 状態に対応しました。
- Release build に `wgc-python`、Tcl/Tk runtime 修正、`IntegralCaptureBridge-1.0.0` の ZIP／Unity package を追加しました。
- `IntegralCaptureBridge-1.0.0` は Unity Editor または VRChat で未実機テストです。現時点では package 構成、metadata、自動テストのみを検証しています。

### 2.0.0 — 2026-11-14

- カメラ、Spout2、写真 metadata、ワールド追跡、AI、UI、Config、多言語対応をモジュール化しました。
- 繁体字中国語、簡体字中国語、日本語、英語の README、MPL-2.0、段階的 UI 読み込み、管理者権限不要の installer、Portable ZIP、SHA256 checksum を追加しました。
- 実行時に VRChat のログイン資格情報や API を必要としない構成に変更しました。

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

### VirtualLens2 高解像度撮影

VirtualLens2 profile では 4K／8K 撮影 menu が表示されます。解像度を選ぶと PSC は次の順に処理します。

1. VirtualLens2 の解像度を一時的に切り替える。
2. 新しい解像度が反映されるまで 750 ms 待つ。
3. VRChat 公式カメラの撮影を実行する。
4. 新しい写真を待ち、成功、15 秒 timeout、cancel、アプリ終了のいずれかで 1080p に戻す。

Sequence 中は通常撮影と高解像度撮影の button が無効になります。他の camera profile ではこの menu を表示しません。

高解像度 panel では露出 bracket も利用できます。

- Standard：`-1 / 0 / +1 EV`
- High Contrast：`-2 / 0 / +2 EV`
- Fine：`-2 / -1 / 0 / +1 / +2 EV`
- Custom：1/3 EV 刻み、`-3..+3 EV` の範囲で異なる offset を 2 個以上

Bracket は現在の zero-offset 露出を最初に撮影し、その後に残りの offset を撮影します。PSC は各写真に計画露出と実際の dimension を固定し、目標解像度に一致する完全な file だけを受け入れます。

### AF 枠

- VirtualLens2 Point AF のフォーカス枠はクリック後も表示されます。
- Manual Focus もプレビュークリックで焦点を設定できます。
- Face Detection／Selfie AF では Point AF 用のクリックフォーカス枠を表示しません。

### ワークスペース

- プレビューと下部 Dock の sash をドラッグして Dock の高さを変更できます。
- 左下ワークスペースは Master-Detail 構成で、「カメラ設定」と「プラグイン」のマスターリストを左、選択内容を右に表示します。
- 「モニター／VRChat」は右下の独立パネルで、分割線をドラッグして幅を変更できます。
- 右下パネルは縦配置を優先し、高さが不足するとモニターと VRChat のカードを自動で横並びにします。
- ウィンドウ上部のツールバーから表示言語とテーマを切り替えられます。
- 「プラグイン」は 1 段のスクロール可能なプラグイン一覧です。DecoVision v1.3.5b、UMHL LightingEnhancer v1.3.0、LLC Shader Controller v2.1.0、Ochikage OSC v1.0.2、ShadowField OSC v1.0.0、実験的な ToneLoom OSC v0.4.0 を内蔵しています。
- DecoVision にはフィルター設定とお気に入りがあり、保存、名前変更、適用、検索、並べ替え、インポート、エクスポートに対応します。
- DecoVision は Avatar が生成する OSC パラメータを直接使用するため、Unity コンポーネントの追加は不要です。
- UMHL LightingEnhancer は LLC 風の「光源／逆光／プリセット」3 タブと固定 dome を採用し、Sunshine Flare は光源ページに統合されています。20 個の OSC コントロールは維持されます。
- LLC Shader Controller v2.1.0 は LLC 2.12.2 の静的 catalog を使い、生成済みの光源、Kelvin 色温度、方向、Shader 詳細機能を制御します。Backlight と rimlight には HSV field、HDR intensity、任意の opacity があり、再検出を要求するまで Avatar ごとの capability profile を再利用します。
- Ochikage OSC は Ochikage 1.3.x の有効化、ぼかし、RGBA、Local、Solid、右手方向取得を制御します。任意の `OchikageOscBridge-1.0.0.unitypackage` は方位角、仰角、XYZ フレーミング、正投影サイズを追加します。設定と使用条件は上記「Ochikage OSC Unity Bridge」を参照してください。
- ブリッジなしでも Ochikage のネイティブ OSC 操作は使用できます。導入する場合はブリッジを読み込み、`PSC Ochikage OSC Bridge.prefab` を Avatar 下へ追加し、**Install bridge** を有効にします。チェックを外すか Prefab を削除すると導入されません。Ochikage 本体は改変・同梱しません。
- ShadowField OSC は ShadowField 1.2.2 が公開する `ShF_*` parameter を使用します。内蔵 preset は sync／local-only／camera／world-fix mode を保持し、favorites は対応中の完全な状態を保存します。
- ToneLoom OSC v0.4.0（実験機能）は Unity bridge なしで ToneLoom 1.3.00 のネイティブな受光、調色、逆光、輪郭光、影、方向、AudioLink 強度を直接制御します。非圧縮の制御値はネイティブ parameter を使い、4-bit、5-bit、巡回同期の圧縮モードは対応する `…/Raw` 入口へ自動で送信します。ToneLoom の内部同期 bit は送りません。
- ToneLoom の光源方向は、全体方向ドームと垂直／水平スライダーを備えた常設プレビュー領域で操作します。他の効果を操作しても方向はリセットされません。最初の方向操作では必要な方向 gate を同じ OSC bundle で有効にします。逆光と輪郭光には色相／彩度パレットを使い、ToneLoom ネイティブ曲線で座標へ変換します。
- ToneLoom には PCS 既定値へのリセットと、作成、適用、名前変更、複製、削除、並べ替え、インポート、エクスポートに対応するお気に入りがあります。本プラグインは実験機能であり、実際にアップロードした VRChat Avatar でのローカル／リモート同期検証は未完了です。
- UMHL、LLC、Ochikage の方向 dome は左側に固定されます。UMHL と LLC の水平方向は 0–100% で循環し、狭いレイアウトでは 3 つとも詳細の上へ自動で積み重なります。
- 許可範囲内の値が保存され、次回起動時に復元されます。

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

現在のバージョンは 299 件の自動テストで、カメラ変換、OSC、Config、プラグイン、お気に入り、ワールド log、EXIF／XMP、プレビュー、UI 操作を検証しています。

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
core/camera/adapters/      独立した VRCLens、VirtualLens2、Integral、FlexFishEye、Native モジュール
core/capture/              VRChat ウィンドウキャプチャと normalized crop
core/spout2/               Spout2 receiver と Windows OpenGL context
core/photo/                EXIF、XMP、photo watcher
core/world/                ローカル VRChat process と world log
core/config/               Config v5、atomic write、旧版 migration
core/startup/              background task と service state
ui/                        Tk UI、theme、font
plugins/                   自動検出される内蔵プラグイン（DecoVision、UMHL、LLC Shader、Ochikage、ShadowField、実験的な ToneLoom）
lang/                      4言語 strings
installer/                 Inno Setup と installer translations
tests/                     automated tests
unity/IntegralCaptureBridge  Integral Preview HUD 用 MA prefab＋NDMF build package
unity/OchikageOscBridge     Ochikage 用の任意 NDMF／Modular Avatar OSC bridge
```

### Camera Adapter 設定の拡張

焦点距離、絞り、キャリブレーション範囲、感度、姿勢操作は共通エリアに固定されます。VirtualLens2、Integral などのカメラは adapter の `settings_schema()` で専用フィールドを宣言し、`read_setting()`／`write_setting()` で値と OSC を管理します。専用設定は `camera.adapters.<profile>` に保存され、カメラ切り替え時に復元されます。schema のないカメラは fallback を表示します。新しいカメラは enum、OSC adapter、schema、`ADAPTER_SPECS` loader を追加し、Camera Dock を変更する必要はありません。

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

パスワード、Cookie、個人 log、機密写真をアップロードしないでください。コード変更後は 299 件のテスト、headless self-test、実際の Windows GUI smoke test を実行してください。

## AI Assistance

本プロジェクトの AI 利用は次のとおりです。

- **初期フレームワークと機能補完：Gemini**
- **その後のコードリファクタリング：DeepSeek**
- VRChat 実機検証が未完了と明記した `IntegralCaptureBridge`、`OchikageOscBridge`、実験的な ToneLoom OSC を除き、提供機能は人が統合し、自動テストしています。
- 現在のアプリケーションには AI framing、モデル読み込み、AI コントロールパネルはありません。

手動テストは完全な無バグ保証ではありません。AI 支援コードでは特に次の問題が起こり得ます。

- 存在しない API、パッケージ、引数、バージョン。
- Windows、Unity、VRChat への誤った前提。
- threading、Tkinter callback、race condition、終了順序。
- error handling、fallback、データ保持、security／privacy の見落とし。
- 重複、過剰な複雑化、一貫性のない実装。
- happy path だけのテスト。

貢献者は code review、299 件のテスト、実際の VRChat／PrismStudio 環境、人の写真確認で品質を判断し、AI 生成やテスト成功だけを完全な保証にしないでください。

## License

本プロジェクトのソースコードは [Mozilla Public License 2.0](LICENSE) です。

Copyright (c) 2026 mcpvplock09.

このライセンスは本プロジェクトのコードだけに適用されます。PrismStudio、VRChat、VRCLens、VirtualLens2、Integral、FlexFishEye、Spout2 など第三者の名称、asset、ライセンスは各権利者に帰属します。

## Special Thanks

- **[haruna](https://github.com/github-harunadev)**：PrismStudio と、本プロジェクトが利用するリアルタイム外部カメラ制御、Unity 操作、UniversalPatcher の基盤を制作。
- **[wgc-python](https://github.com/XuanChenStar/wgc_python)**：Windows Graphics Capture によるウィンドウ取得。
- VRChat、Spout2、SpoutGL、NumPy、Pillow、PyInstaller、Inno Setup の ecosystem。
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
