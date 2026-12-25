<p align="center">
  <img src="assets/icon.png" width="128" alt="VRChat Prism Studio Controller icon">
</p>

<h1 align="center">VRChat Prism Studio Controller</h1>

<p align="center">
  <strong>繁體中文</strong> |
  <a href="README.zh-CN.md">简体中文</a> |
  <a href="README.ja.md">日本語</a> |
  <a href="README.en.md">English</a>
</p>

<p align="center">
  <img alt="Windows" src="https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-0078D4">
  <img alt="Version" src="https://img.shields.io/badge/version-2.9.0-blue">
  <img alt="License" src="https://img.shields.io/badge/license-MPL--2.0-green">
</p>

> **獨立工具聲明**
>
> VRChat Prism Studio Controller 是獨立的第三方工具，與 VRChat Inc.、任何相機外掛作者及 VRCPrismStudio／haruna 沒有官方隸屬、合作、贊助或背書關係。

VRChat Prism Studio Controller（以下簡稱 PSC）是 Windows 桌面端的 VRChat 相機控制、Spout2 監看與照片資訊工作區。它與 [VRCPrismStudio](https://github.com/github-harunadev/VRCPrismStudio)（以下簡稱 PrismStudio）搭配使用，但不包含、不銷售也不重新授權 PrismStudio。

PSC 不會修改或注入 VRChat。相機控制透過 OSC 傳送，主要畫面透過 Spout2 接收；Integral 即時取景器優先以 Windows Graphics Capture 擷取 VRChat 視窗，必要時自動退回 Win32。PrismStudio 與第三方相機 assets 仍是 VRChat／Avatar 端的底層控制與來源。

## PrismStudio 處理什麼？

根據 haruna 的官方文件，PrismStudio：

- 獨立於 VRChat 執行，並將相機位置等資料即時傳送至 VRChat。
- 透過 UniversalPatcher 讓 VRCLens、VirtualLens2、Integral、FlexFishEye 等相機 gimmick 支援 PrismStudio。
- 從 PrismStudio Unity Project 操作 Avatar 的相機。
- 可使用 Unity Animation、Cinemachine 或自訂 C# 建立進階相機運動。

PrismStudio 已經提供強大的底層相機框架。PSC 的工作不是重做 PrismStudio，而是改善桌面拍攝時的操作體驗。

## PSC 如何改善桌面使用體驗

桌面模式拍攝時，操作者通常需要來回切換 VRChat、相機控制、PrismStudio Unity Project 與照片資料夾。PSC 將常用工作集中在同一個桌面視窗：

| 使用情境 | PSC 提供的方式 |
| --- | --- |
| 不想被 VRChat 相機 UI 遮住畫面 | 透過 Spout2 顯示獨立預覽 |
| 想精細移動相機 | 按住右鍵啟用 WASD、R/F、Q/E、方向鍵、右鍵拖曳與滾輪焦距 |
| 不想反覆進 Avatar 選單 | 集中控制相機 profile、焦距、光圈、曝光、對焦與 VL2 解析度 |
| 想確認構圖 | 雙視角、三分法、黃金比例、對角線、安全框、RGB 直方圖與 OSD |
| 想快速調整對焦點 | Point AF／Manual Focus 下可直接點擊預覽 |
| 想避免誤操作 | 只有按住右鍵時才啟用相機鍵鼠控制；放開即停止 |
| 想快速調整操作速度 | 在視窗任何位置使用 `Ctrl+滾輪` 調整靈敏度 |
| 想自訂工作區 | 可調整底部 Dock 高度與右下角監看區寬度，程式會記住設定 |
| 想整理照片資訊 | 從本機 VRChat log 取得世界資訊，寫入 EXIF/XMP |
| 想切換介面語言 | 從視窗頂部工具列即時切換自動、繁體中文、簡體中文、日文或英文 |

## 資料流

```mermaid
flowchart LR
    A[已 patch 的 Avatar 相機] --> PS[PrismStudio Unity Project]
    PS -->|即時相機資料| V[VRChat Desktop]
    V <-->|OSC 9000 / 9001| P[PSC]
    V -->|Spout2 相機畫面| P
    P -->|預覽與操作| U[桌面使用者]
    P -->|EXIF / XMP| W[VRChat 照片資料夾]
```

## 前置條件

### 必要環境

- Windows 10 或 Windows 11，64-bit。
- Steam 最新正式版 VRChat，桌面模式。
- [PrismStudio 官方最新版](https://docs.haruna.dev/en/vrcprismstudio/)。
- 一個已安裝在 Avatar 上、且被 PrismStudio 支援的第三方相機：
  - VRCLens
  - VirtualLens2
  - Integral
  - FlexFishEye
- 已使用 PrismStudio 官方 UniversalPatcher 對 Avatar 相機套用 patch。

> PrismStudio 與第三方相機是獨立產品。相機 gimmick 的版本必須符合 UniversalPatcher 支援範圍；版本不符時不保證正常運作。

> PrismStudio、UniversalPatcher、Avatar、Unity 與 OSC 的完整安裝及首次設定，請直接參閱 [PrismStudio 官方文件](https://docs.haruna.dev/en/vrcprismstudio/)。README 不重複官方操作教學。

### 讓 Spout2 預覽出現

PrismStudio／第三方相機或 VRChat Native Streaming 必須發布一個可被 Spout2 接收的畫面。PSC 啟動後：

1. 在「監看設定」選擇來源，例如 `VRCSender1`、`VRCSender2`、`Auto`、`VRChat` 或 `VL2_Spout`。
2. 按「掃描／重連」。
3. 看到相機畫面才表示 Spout2 路徑已接通。

如果是 VRChat Native 相機，可在 PSC 使用「開啟 VRChat Spout 串流」對 `/usercamera/Streaming` 發送 OSC 指令，再選擇可用來源。

### Integral 取景器＋拍攝結果

> [!WARNING]
> `IntegralCaptureBridge-1.1.0` 已在 Unity 2022.3、NDMF 1.14.1、Modular Avatar 1.17.1 的 synthetic NDMF build 與 `.unitypackage` 匯入流程驗證通過，尚未在 VRChat 中實機驗證 HUD 位置與 `VRCSender1` 結果。使用前請先備份 Unity 專案。

1. 在 ALCOM／VCC 的 User Packages 加入解壓後的 `IntegralCaptureBridge-1.1.0.zip`；若 PSC VPM repository 已發布，也可直接從 repository 安裝。缺少時會依 dependency 安裝 NDMF `1.14.1+` 與 Modular Avatar `1.17.1+`。手動安裝可匯入 `IntegralCaptureBridge-1.1.0.unitypackage`，但外部依賴仍需透過 VPM 安裝。
2. 使用 PrismStudio 1.17 UniversalPatcher patch Integral。
3. 將 `PSC Integral Capture Bridge.prefab` 拖到 Avatar，保持 **Install bridge** 開啟；需要不同 HUD 大小或位置時調整 prefab 內的 `Display Anchor`。
4. 使用 NDMF 正常 build 並上傳 Avatar。Bridge prefab、marker 與 MA Bone Proxy 不會留在建置結果中；移除 prefab 或取消 **Install bridge** 即可停用。
5. VRChat 使用視窗化或無邊框模式。先在遊戲內開啟官方相機的 Stream Camera，並確認 `VRCSender1` 有輸出。
6. PSC 選擇 Integral，啟用「取景器＋拍攝結果」。主畫面預設是即時取景器，拍攝結果顯示在右上小窗；點小窗或按「交換」可切換。
7. 若 FOV、視窗比例或 Avatar 配置改變，按「校準取景器」重新框選 PrismStudio Integral Preview HUD。校準值會保存到 config。

從 1.0.0 升級時，請移除舊的獨立 editor script／重複安裝，匯入 1.1.0 後再加入 packaged prefab。1.1.0 採嚴格 prefab-only：沒有 enabled prefab 時不會自動修改 Avatar。

取景器優先使用 Windows Graphics Capture；若系統擷取服務不可用或初始化失敗，會自動退回 Win32 `PrintWindow`／`BitBlt`。拍攝結果使用 VRChat 官方相機的 Spout。PSC 啟動結果串流時會關閉官方相機 UI mask，避免 UI layer 的取景器污染結果。

### Ochikage OSC Unity Bridge

`OchikageOscBridge-1.0.0.unitypackage` 是**可選**的 NDMF／Modular Avatar bridge，不是 Ochikage 原生控制的前置條件。

只有以下情況需要使用：

- 想在 PSC 以數值精確控制陰影方位與仰角，而不是只用 Ochikage 的右手即時方向。
- 想使用 XYZ 取景偏移與正交尺度控制。
- 需要在 PSC 中保存、套用並管理包含上述 bridge 參數的燈光預設。

以下情況不需要安裝：

- 只使用 Ochikage 原生的 Enable、Blur、RGBA、Local、Solid 與右手方向。
- 沒有使用 Ochikage，或只在 VRChat 原生選單操作。
- 正在使用 DecoVision、UMHL 或 LLC；這些插件不需要 Ochikage bridge。

安裝與使用：

1. 透過 VPM 安裝 NDMF `1.14.1` 以上、低於 `2.0`，以及 Modular Avatar `1.17.1` 以上、低於 `2.0`。
2. 安裝 Ochikage `1.3.x`，並把其 `OchikageMA` prefab 放到 Avatar 下。
3. 透過 `Assets → Import Package → Custom Package` 匯入 `OchikageOscBridge-1.0.0.unitypackage`。
4. 把 `PSC Ochikage OSC Bridge.prefab` 放到 Avatar 根物件下，保留 `Install bridge`。
5. 使用 NDMF 正常建置並上傳 Avatar。
6. 若 VRChat 沒有出現新參數，先執行 `Options → OSC → Reset Config`；再在 PSC 的 Ochikage OSC 插件按 `Redetect`。

Bridge 會新增六個本機專用、非網路同步的 normalized float：

- Azimuth：`-180°..180°`
- Elevation：`-90°..90°`
- OffsetX／OffsetY／OffsetZ：`-100..100 cm`
- Scale：正交尺度 `2..50`

安裝 bridge 後，Ochikage 原生的右手方向按鈕會在 PSC 中隱藏。要退出 bridge，取消 `Install bridge` 或移除 prefab，再重新建置／上傳 Avatar，即可恢復原生右手方向。Bridge 不會改寫來源 Ochikage prefab、材質或 Animator Controller，也不會打包 Ochikage 資產。

> Unity 2022.3 的 synthetic NDMF 與 `.unitypackage` import 驗證已通過；Ochikage bridge 尚未在 VRChat 實機驗證。使用前請備份 Unity 專案。

## 安裝 PSC

### 安裝檔：推薦給一般使用者

1. 前往 [GitHub Releases](https://github.com/mcpvplock09/VRChatPrismStudioController/releases)。
2. 下載 `VRChatPrismStudioController-2.9.0-Setup.exe`。
3. 執行安裝程式。
4. 依需要勾選桌面捷徑，按完成。

安裝特性：

- 安裝到 `%LOCALAPPDATA%\Programs\VRChatPrismStudioController`。
- 不需要管理員權限。
- 不需要安裝 Python。
- 不建立或安裝 AI 模型目錄。
- `config.json` 會在第一次啟動時建立。
- 升級時保留 `config.json` 與 `plugin-data/`，並移除舊版 `model/` 目錄。
- 解除安裝預設保留使用者設定與插件收藏；只有在互動式卸載中明確選擇 `Yes` 才會刪除。

> 目前發行檔未進行程式碼簽章，Windows SmartScreen 可能顯示「未知發行者」。請確認檔案來自本專案的 GitHub Releases。

### Portable ZIP

1. 下載 `VRChatPrismStudioController-portable-2.9.0.zip`。
2. **完整解壓縮**到本機資料夾。
3. 執行資料夾內的 `VRChatPrismStudioController.exe`。

請不要在 ZIP 預覽視窗中直接啟動 exe。

### 從原始碼啟動

只有在開發或修改程式時，才需要這條路徑。

1. 安裝 64-bit Python `3.10.6`。安裝時保留 Tcl/Tk 與 pip。
2. 開啟 PowerShell，進入專案資料夾。
3. 建立並啟用虛擬環境：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

4. 安裝本次人工驗證使用的執行依賴：

```powershell
python -m pip install numpy==2.2.6 Pillow==11.3.0 SpoutGL==0.1.1 wgc-python==2.1.1
```

5. 啟動：

```powershell
python start.py
```

也可以雙擊 `start.bat`。舊版的 `python vrc_psc.py` 入口已移除。

`requirements.txt` 提供相容版本範圍；上面列出的是本次實際驗證版本。

## 版本與依賴

最後人工驗證日期：**2026-12-15**。

| 項目 | 版本 | 用途 |
| --- | --- | --- |
| PSC | `2.9.0` | 本專案版本 |
| Windows | 10 Pro 24H2 build `26100.4770`、AMD64 | 實測作業系統 |
| VRChat | Steam 最新正式版 | VRChat 會自動更新，不固定 build |
| PrismStudio | 官方最新正式版 | 不固定版本，請閱讀官方 release notes |
| Python | `3.10.6` x64 | 僅原始碼模式 |
| Tcl/Tk | `8.6.12` | Tkinter 介面 |
| NumPy | `2.2.6` | 影像與數值運算 |
| Pillow | `11.3.0` | 影像與 metadata |
| SpoutGL | `0.1.1` | Spout2 接收 |
| wgc-python | `2.1.1` | Windows Graphics Capture |
| PyInstaller | `6.22.3` | release build |
| Inno Setup | `6.7.3` | Windows installer build |

## 版本更新紀錄

### 2.9.0 — 2026-12-25

- 新增實驗性 ToneLoom OSC v0.4.0 插件，直接控制 ToneLoom 1.3.00 的受光、調色、逆光、輪廓光、陰影、方向與 AudioLink 強度，不需要 Unity bridge。未壓縮控制值使用原生參數；4-bit、5-bit 或巡迴同步的壓縮模式會自動送到對應的 `…/Raw` 入口，且不送出 ToneLoom 內部同步位元。
- ToneLoom 使用常駐方向預覽區（整體方向球與垂直／水平控制條）、逆光／輪廓光色相彩度色板、PCS 預設值重設，以及可新增、套用、改名、複製、刪除、排序、匯入與匯出的收藏庫。
- ToneLoom 尚未在實際上傳的 VRChat Avatar 完成本機與遠端同步驗證，使用時請視為實驗功能。
- 自動測試擴充至 299 項，並新增公開 Release 的插件排除檢查，確保僅限本機的私人插件不會進入封裝或 Portable ZIP。

### 2.8.0 — 2026-12-15

- VirtualLens2 高解析度拍攝加入曝光包圍：標準 `-1/0/+1 EV`、高反差 `-2/0/+2 EV`、五張細緻包圍，以及每次 1/3 EV、範圍 `-3..+3 EV` 的自訂組合。
- 包圍以目前曝光為基準，完成、逾時、取消或關閉程式時恢復原始分辨率與原始 OSC 曝光值；每個計畫中的曝光與實際影像尺寸會凍結到該張照片 metadata。
- Photo watcher 會等待檔案完整且可解碼後才寫入 metadata，並忽略錯誤尺寸、過期檔案與尚未完成的照片。
- LLC Shader Controller 更新至 v2.1.0，背光與邊緣光色彩群組新增 HSV 色板、HDR 強度與透明度控制。
- 自動測試擴充至 276 項，涵蓋曝光包圍、baseline 還原、拍攝競態、完整檔案檢查與 LLC 色彩群組。

### 2.7.1 — 2026-12-03

- 修正 Portable ZIP 在 packaged EXE smoke 後可能包含 `plugin-data/`、`config.json` 或 `vrcpsc.log` 的封裝順序問題。
- Release 封裝現在會再次移除 runtime 使用者資料，避免插件狀態或 Avatar ID 進入公開下載檔。

### 2.7.0 — 2026-12-03

- VirtualLens2 新增 4K／8K 高解析度拍攝選單；切換解析度後等待 750 ms，再觸發 VRChat 官方相機拍攝。
- 高解析度拍攝在成功收到照片、15 秒逾時、取消或關閉程式時自動恢復 1080p，避免持續停留在高負載解析度。
- 高解析度選單僅在 VirtualLens2 profile 顯示，並記住上次選擇的 4K／8K 偏好。
- 修正照片 watcher 只依根目錄 mtime 快取而漏掉既有月份子資料夾中新照片的問題。
- 自動測試擴充至 261 項，涵蓋高解析度流程、計時器、取消、相機限制與子資料夾照片偵測。

### 2.6.0 — 2026-11-22

- 新增 ShadowField OSC v1.0.0，直接控制 ShadowField 1.2.2 的方向偏移、落影、AO、曝光、Bloom、體積效果、網點、顯示模式與完整收藏；不需要額外 Unity bridge。
- Integral Capture Bridge 升級至 v1.1.0，改為可移除的 Modular Avatar prefab＋MA Bone Proxy；NDMF build 後不保留 bridge prefab、marker 或 runtime component。
- Integral bridge 已在 Unity 2022.3、NDMF 1.14.1、Modular Avatar 1.17.1 完成 synthetic build 與 `.unitypackage` import 驗證；VRChat 實機的 HUD 位置與 `VRCSender1` 隔離仍待驗證。
- 加入 Integral bridge 的 Unity compile／package import 驗證腳本與乾淨 package 建置；自動測試擴充至 254 項。

### 2.5.0 — 2026-11-19

- LLC Shader Controller 更新至 v2.0.1，內建 LLC 2.12.2 靜態能力目錄，涵蓋照明、色彩、方向、lilToon、Poiyomi 與 79 項可控制參數。
- LLC 支援展開／壓縮 OSC 能力偵測、每 Avatar 能力快取與重新偵測、Shader 能力診斷，以及可跨 Shader 套用的光源預設。
- 新增 Ochikage OSC v1.0.2 與可選的 Unity bridge，提供原生落影控制、精確方位／仰角、XYZ 取景、尺度、HSVA、收藏與每 Avatar 本機狀態。
- 插件 runtime 改為隔離載入與契約探測，四語系資源改由各插件獨立提供，破損插件或 locale 不再影響其他插件。
- Release 建置加入 source／packaged smoke、插件 locale 封裝檢查與兩個 Unity bridge 套件；自動測試擴充至 226 項。

### 2.4.0 — 2026-11-18

- 新增 LLC Shader Controller v1.0.0，提供 13 項 LLC 直接控制與光源預設。
- UMHL LightingEnhancer 更新至 v1.3.0，新增光源／輪廓光／預設三頁、固定方向天穹與窄版排列。
- UMHL 與 LLC 的水平方向控制改為 0–100% 循環。
- 改善插件與設定頁的響應式捲動和主題，並將自動測試擴充至 143 項。

### 2.3.0 — 2026-11-18

- 重構預覽 worker、相機輸入與 presenter，恢復穩定的 Spout2 接收路徑、批次 OSC 傳送，並將預覽穩定在約 30 FPS。
- 移除已退役的 AI 候選構圖、模型載入、評分時間線與相關設定；Config 升級至 schema v5，並清理舊版 AI 設定。
- 語言與主題切換移至全域工具列，新增可調寬的「監看／VRChat」右下工作區，並改善捲動框架與捲軸主題。
- 新增 UMHL LightingEnhancer v1.2.2，提供 20 項 OSC 控制、HSV 色板、半球天穹太陽方向預覽、角度滑桿與收藏庫。
- 自動測試擴充至 121 項，涵蓋新插件 manifest、OSC、收藏、色彩、方向換算與 UI 契約。

### 2.2.0 — 2026-11-16

- 相機控制改為可獨立載入的 adapter，VRCLens、VirtualLens2、Integral、FlexFishEye 與 VRChat Native 可分別保存相容的專屬設定。
- 新增 Integral 即時取景器＋拍攝結果雙畫面、PiP 交換、可保存的取景器校準，以及 Windows Graphics Capture 失敗時自動退回 Win32。
- 新增內建插件工作區與 DecoVision v1.3.5b，提供 65 項 OSC 控制及可搜尋、排序、匯入與匯出的收藏庫。
- 新增相機參數、監看／VRChat、插件三分頁工作區，改善響應式排版、捲動、主題與控制項互動。
- Config 升級至 schema v4，支援 v1–v3 遷移、相機 adapter 設定與插件工作區狀態。
- Release 建置加入 `wgc-python`、Tcl/Tk runtime 修正，以及 `IntegralCaptureBridge-1.0.0` 的 ZIP／Unity 套件產物。
- `IntegralCaptureBridge-1.0.0` 尚未在 Unity Editor 或 VRChat 實機測試，目前僅進行套件結構、metadata 與自動測試驗證。

### 2.0.0 — 2026-11-14

- 完成相機、Spout2、照片 metadata、世界追蹤、AI、UI、Config 與多語系的模組化重構。
- 新增繁中、簡中、日文與英文文件，以及 MPL-2.0、漸進式 UI 載入、免管理員安裝程式、Portable ZIP 與 SHA256 檢查碼。
- 移除執行流程對 VRChat 登入憑證與 API 的依賴。

## 第一次使用

1. 啟動 VRChat。
2. 載入已安裝相機並套用 PrismStudio patch 的 Avatar。
3. 開啟 `Toggle PrismStudio`。
4. 啟動 PrismStudio Unity Project 並進入 Play Mode／Build & Run。
5. 啟動 PSC。
6. 在相機模組選單選擇 VRCLens、VirtualLens2、Integral、FlexFishEye 或 VRChat Native。
7. 在 Spout2 選擇來源並按「掃描／重連」。
8. 確認預覽出現。
9. 選擇 VRChat 照片目錄，填入攝影者、版權與關鍵字。
10. 調整鏡頭、曝光、對焦、構圖輔助線與工作區大小。

## 操作方式

### 相機控制

PSC 為避免在輸入欄位或普通 UI 操作時誤移動相機，**相機鍵鼠控制必須先按住預覽畫面右鍵**。

| 操作 | 功能 |
| --- | --- |
| 按住右鍵 | 啟用相機鍵鼠控制 |
| 右鍵拖曳 | 旋轉視角 |
| `W` / `A` / `S` / `D` | 相機前後左右移動 |
| `R` / `F` | 上升／下降 |
| `Q` / `E` | Roll 翻滾 |
| 方向鍵 | 調整 Pitch／Yaw |
| 按住 `Shift` | 提高移動速度 |
| 右鍵按住時滾輪 | 調整焦距 |
| `Ctrl+滾輪` | 在視窗任何位置調整操作靈敏度，不進行變焦 |
| 右鍵按住時按 `Home` | 重置相機位置與角度 |
| 左鍵點擊預覽 | 在 Point AF／Manual Focus 設定焦點 |

放開右鍵後，鍵盤與焦距滾輪控制會停止。

### VirtualLens2 高解析度拍攝

VirtualLens2 profile 會顯示 4K／8K 拍攝選單。選擇後，PSC 會：

1. 暫時切換 VirtualLens2 解析度。
2. 等待 750 ms 讓畫面套用新解析度。
3. 觸發 VRChat 官方相機拍攝。
4. 偵測新照片；成功、超過 15 秒、取消或關閉程式時恢復 1080p。

拍攝進行中一般拍攝與高解析度按鈕會暫時停用。其他相機 profile 不顯示此選單。

高解析度面板也提供曝光包圍：

- 標準：`-1 / 0 / +1 EV`
- 高反差：`-2 / 0 / +2 EV`
- 細緻：`-2 / -1 / 0 / +1 / +2 EV`
- 自訂：至少兩個不重複偏移，使用 1/3 EV 步進，範圍 `-3..+3 EV`

包圍會先拍攝目前的零偏移曝光，再拍攝其餘偏移。PSC 會保留每張照片計畫中的曝光與實際尺寸，僅接受符合目標解析度且已完整寫入的檔案。

### 對焦框

- VirtualLens2 的 Point AF 對焦框會在點擊後保持顯示。
- Manual Focus 也可從預覽點擊設定焦點。
- 切換到 Face Detection 或 Selfie AF 時，不顯示可點擊的 Point AF 對焦框。

### 工作區調整

- 拖曳預覽與底部 Dock 之間的 sash 可調整 Dock 高度。
- 左下工作區採用 Master-Detail：主列表提供「相機參數」與「插件」，右側顯示目前選取內容。
- 「監看／VRChat」是右下角的獨立工作區，可拖曳分隔線調整寬度。
- 右下控制區優先上下排列；垂直空間不足時，監看與 VRChat 控制卡會自動並排。
- 視窗頂部工具列可直接切換介面語言與主題。
- 「插件類」以單排可捲動插件列導覽；目前內建 DecoVision、UMHL LightingEnhancer、LLC Shader Controller、Ochikage OSC、ShadowField OSC 與實驗中的 ToneLoom OSC。
- DecoVision 提供濾鏡控制與收藏庫；收藏可保存、命名、套用、搜尋、排序、匯入與匯出。
- DecoVision 直接使用 Avatar 已產生的 OSC 參數，不需要安裝任何 Unity 組件。
- UMHL LightingEnhancer 提供 Sunshine Flare、BackLight、太陽覆寫等 20 項 OSC 控制；v1.3.0 改採光源／輪廓光／預設三頁與 LLC 式固定天穹，太陽光束整合於光源頁。
- LLC Shader Controller v2.1.0 依 LLC 2.12.2 靜態目錄控制已生成的光源、Kelvin 色溫、方向與 Shader 進階功能；背光與邊緣光提供 HSV 色板、HDR 強度與透明度，並在 Avatar 變更時重用能力快取。
- Ochikage OSC 控制 Ochikage 1.3.x 的啟用、模糊、RGBA、Local、Solid 與右手定方向；可選的 `OchikageOscBridge-1.0.0.unitypackage` 增加方位角、仰角、XYZ 取景與尺度。完整安裝與使用時機見上方「Ochikage OSC Unity Bridge」。
- 未安裝 Ochikage 橋接時，原生 OSC 控制仍可直接使用；匯入橋接後把 `PSC Ochikage OSC Bridge.prefab` 放到 Avatar 下並保留 `Install bridge`，取消勾選或移除則不安裝。來源 Ochikage 資產不會被改寫或打包。
- ShadowField OSC 使用 ShadowField 1.2.2 已暴露的 `ShF_*` 參數，提供三頁式方向與效果工作台；內建風格預設保留同步／本機／相機模式，收藏則保存完整支援狀態。
- ToneLoom OSC v0.4.0（實驗功能）直接控制 ToneLoom 1.3.00 的原生受光、調色、逆光、輪廓光、陰影、方向與 AudioLink 強度，不需要 Unity bridge。未壓縮控制值使用原生參數；4-bit、5-bit 或巡迴同步的壓縮模式會自動送往對應的 `…/Raw` 入口，且不送出 ToneLoom 的內部同步位元。
- ToneLoom 的光源方向是常駐預覽區，包含整體方向球與垂直／水平控制條；操作其他效果不會重設它。第一次操作方向時會先開啟 ToneLoom 必要的方向閘門，再於同一個 OSC bundle 送出方向值。逆光與輪廓光使用色相／彩度色板，並依 ToneLoom 原生曲線換算座標。
- ToneLoom 提供 PCS 預設值重設，以及可新增、套用、改名、複製、刪除、排序、匯入與匯出的收藏庫。此插件目前屬實驗功能，尚未在實際上傳的 VRChat Avatar 完成本機與遠端同步驗證。
- UMHL、LLC 與 Ochikage 的方向天穹使用固定左側預覽；UMHL 與 LLC 的水平控制以 0–100% 循環，窄版則自動改為上下排列。
- 設定會在允許範圍內保存並於下次啟動還原。

## 照片 Metadata

將「照片目錄」指向 VRChat 的照片輸出資料夾。PSC 只處理 watcher 啟動之後出現的新照片；例如 VRChat 影片截圖、PNG 或 JPEG。

寫入內容包括：

- IFD0：Make、Model、Software、DateTime、選用 Artist／Copyright。
- Exif SubIFD：DateTimeOriginal、OffsetTimeOriginal、FNumber、FocalLength、FocalLengthIn35mmFilm、ExposureBiasValue、Lens、Colour Space 與 VRC metadata JSON。
- XMP：CreatorTool、日期、鏡頭、攝影者、關鍵字、世界 ID／名稱、instance、焦點模式與 OSC 原始狀態。

`FocalLengthIn35mmFilm` 目前直接採用拍攝當下介面顯示的焦距，作為相容欄位；它不是根據實體感光元件精確換算的全片幅等校值。

PSC 不會捏造 ISO 或曝光時間。JPEG 只替換 metadata segments，PNG 只更新 metadata chunks，不會重新編碼原始壓縮影像。

如果自動 watcher 沒抓到照片，可調整照片目錄後按「補寫最新照片」。

## 世界資訊

- PSC 只在 VRChat 執行時讀取最新 `output_log_*.txt`。
- 支援公開 group instance 與私人 `~private(...)` instance。
- VRChat 關閉後不顯示歷史世界。
- 世界名稱來自本機 log，不依賴登入憑證。
- 可指定自訂 log 目錄。

## 常見問題

### 預覽是空白

- 確認 VRChat 正在執行。
- 確認 Avatar 已載入且 `Toggle PrismStudio` 已開啟。
- 執行 `Options → OSC → Reset Config`，再重置 Avatar。
- 確認 VRCLens 的 `Stabilize` 已關閉。
- 確認 PrismStudio 或 VRChat Native Streaming 正在發布 Spout2。
- 在 PSC 重新掃描來源，嘗試 `VRCSender1`、`VRCSender2`、`Auto` 或目前看到的 sender 名稱。

### 相機按鍵或滾輪無反應

- 必須在預覽畫面按住右鍵。
- 確認 OSC 已啟用且 Avatar 沒有被重置到未 patch 狀態。
- 確認 PSC 的相機 profile 與實際使用的相機一致。
- 檢查 OSC ports `9000/9001` 沒有被其他程式佔用。

### 世界資訊空白

- VRChat 必須正在執行。
- 確認 log 目錄指向 `%USERPROFILE%\AppData\LocalLow\VRChat\VRChat`。
- 如果剛切換世界，等待最新 log 寫入。

### 畫面抖動或不穩

請閱讀 PrismStudio 官方 [Frame Stabilize Guide](https://docs.haruna.dev/en/vrcprismstudio/laggy/)。常見設法是 VRChat 60 FPS、PrismStudio 120 FPS，但實際值仍需依你的電腦與錄影流程調整。

### Python／Tkinter 找不到 `init.tcl`

這是本機 Python 的 Tcl/Tk 安裝問題，不是 PSC 缺少 Python 套件。請修復官方 Python 安裝並確認 Tcl/Tk 存在。安裝版不需要系統 Python。

## 開發與測試

```powershell
python -m unittest discover -s tests -v
python start.py --headless-self-test
python start.py --config-migration-test
python start.py --smoke-test-seconds 5
```

目前版本以 299 項自動測試驗證相機換算、OSC、Config、插件、收藏、世界 log、EXIF／XMP、預覽與 UI 互動。

建置 release：

```powershell
python -m pip install -r requirements-dev.txt
.\scripts\build_release.ps1
```

若只建置 onedir／Portable ZIP：

```powershell
.\scripts\build_release.ps1 -SkipInstaller
```

## 專案結構

```text
start.py / start.bat       正式入口
core/camera/               OSC、鏡頭校準、相機 profile 與控制
core/camera/adapters/      VRCLens、VirtualLens2、Integral、FlexFishEye、Native 獨立模組
core/capture/              VRChat 視窗擷取與 normalized crop
core/spout2/               Spout2 receiver 與 Windows OpenGL context
core/photo/                EXIF、XMP 與照片 watcher
core/world/                本機 VRChat 行程與世界 log
core/config/               Config v5、原子寫入與舊版遷移
core/startup/              背景工作與服務狀態
ui/                        Tk 介面、主題與字型
plugins/                   可自動探索的內建插件（DecoVision、UMHL、LLC Shader、Ochikage、ShadowField 與實驗性 ToneLoom）
lang/                      四語系字串
installer/                 Inno Setup 與安裝語言檔
tests/                     自動測試
unity/IntegralCaptureBridge  Integral Preview HUD 的 MA prefab＋NDMF build 套件
unity/OchikageOscBridge     Ochikage 的可選 NDMF／Modular Avatar OSC bridge
```

### 相機 Adapter 設定擴充

焦距、光圈、校準範圍、靈敏度與姿態控制固定在共用區。VirtualLens2、Integral 等相機透過 adapter 的 `settings_schema()` 宣告專屬欄位，並以 `read_setting()`／`write_setting()` 管理值與 OSC。相機專屬設定保存在 `camera.adapters.<profile>`，切換後會各自恢復。未提供 schema 的相機顯示 fallback；新增相機需加入 enum、OSC adapter、schema 與 `ADAPTER_SPECS` loader，不必修改 Camera Dock。

## Contributing／貢獻

維護者：

- **湊しずむ**

提交 Issue 或 Pull Request 時，請提供：

- Windows 版本。
- PSC 版本。
- 最新確認過的 PrismStudio 版本。
- 使用的相機 gimmick 與 Avatar patch 狀態。
- Spout sender 名稱與 OSC 設定。
- 完整錯誤訊息與可重現步驟。

請勿上傳帳號密碼、Cookie、私人 log 或含敏感資訊的照片。修改程式後請執行 299 項測試、headless self-test 與實際 Windows GUI smoke test。

## AI Assistance

本專案的 AI 協作方式集中揭露如下：

- **初始框架與功能補全：Gemini**
- **後續程式重構：DeepSeek**
- 除明確標示未完成 VRChat 實機驗證的 `IntegralCaptureBridge`、`OchikageOscBridge` 與實驗性 ToneLoom OSC 外，交付功能均經人工整合與自動測試。
- 目前應用程式不包含 AI 取景、模型載入或 AI 控制列。

人工測試不代表程式完全無錯。AI 輔助程式特別可能出現：

- 虛構或不存在的 API、套件、參數與版本。
- 對 Windows、Unity 或 VRChat 行為做出錯誤假設。
- threading、Tkinter callback、race condition 或關閉順序問題。
- 錯誤處理、fallback、資料保留與安全疏漏。
- 重複、過度複雜或不一致的實作。
- 測試只覆蓋 happy path，忽略真實第三方環境。

後續貢獻者應以 code review、299 項測試、真實 VRChat／PrismStudio 環境測試與人工照片檢查判斷品質，不應把 AI 生成或測試通過視為完整保證。

## License

本專案原始碼採用 [Mozilla Public License 2.0](LICENSE)。

Copyright (c) 2026 mcpvplock09.

本授權只適用於本專案自身程式碼；PrismStudio、VRChat、VRCLens、VirtualLens2、Integral、FlexFishEye、Spout2 與其他第三方元件的名稱、資產及授權仍屬各自權利人。

## Special Thanks

- **[haruna](https://github.com/github-harunadev)**：建立 PrismStudio，以及本專案所搭配的外部即時相機控制、Unity 操作與 UniversalPatcher 底層。
- **[VRCPrismStudio 官方文件](https://docs.haruna.dev/en/vrcprismstudio/)**：提供完整安裝、相機 patch 與 frame stabilization 指南。
- **[wgc-python](https://github.com/XuanChenStar/wgc_python)**：Windows Graphics Capture 視窗擷取。
- VRChat、Spout2、SpoutGL、NumPy、Pillow、PyInstaller 與 Inno Setup 的開源與工具生態。

特別鳴謝不代表任何官方隸屬、合作、贊助或背書。

---

<p align="center">
  <strong>繁體中文</strong> |
  <a href="README.zh-CN.md">简体中文</a> |
  <a href="README.ja.md">日本語</a> |
  <a href="README.en.md">English</a>
</p>
