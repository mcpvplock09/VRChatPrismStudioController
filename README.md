# VRChatPrismStudioController (VRC PSC)

獨立運行的桌面端 VRChat 相機控制與 Spout2 監看工具，透過 OSC 協議替代 [VRCPrismStudio](https://github.com/github-harunadev/VRCPrismStudio) Unity 專案，支援鏡頭運鏡、光學參數控制、雙視角預覽及照片 EXIF / XMP 寫入。

> 目前上傳目標分支：`AIVirtualPhotographer_Beta`

## 快速開始（Windows）

以下流程會把模型下載到專案內的 `models/`，建立獨立 AI 執行環境，並用該環境啟動完整程式：

```powershell
git clone --branch AIVirtualPhotographer_Beta --single-branch https://github.com/mcpvplock09/VRChatPrismStudioController.git
cd .\VRChatPrismStudioController

# 1. 安裝只負責下載模型的輕量依賴
python -m pip install -r .\scripts\requirements-models.txt

# 2. 先檢查下載清單，再下載全部模型
python .\scripts\download_models.py --dry-run
python .\scripts\download_models.py

# 3. 安裝主程式與 AI sidecar 執行期
powershell -ExecutionPolicy Bypass -File .\scripts\setup_ai_runtime.ps1

# 4. 啟動
.\.venv-ai\Scripts\python.exe .\vrc_psc.py
```

模型約需 `13 GiB`，加上 PyTorch、Transformers、CUDA/ONNX Runtime 與暫存檔，建議至少預留 `30 GiB`。下載中斷後重新執行同一條下載命令即可續傳。

若只想先使用核心即時建議：

```powershell
python .\scripts\download_models.py --only siglip2,insightface,pickscore,hpsv2
powershell -ExecutionPolicy Bypass -File .\scripts\setup_ai_runtime.ps1
```

HPS v3 NF4 與獨立動漫臉 detector 是進階選用功能，不是啟動 Manual / Assist / Auto 的必要條件。需要時再執行：

```powershell
python .\scripts\download_models.py --only hpsv3,anime-face-detection
powershell -ExecutionPolicy Bypass -File .\scripts\setup_advanced_ai_runtime.ps1
```

## 功能列表

* **雙向 OSC 相機控制**：
  * 相容 `VRCLens`、[VirtualLens2](https://vlens2.logilabo.dev/ja/docs/development/)、`Integral`、`FlexFishEye` 與 `VRChatNative` 原生相機。
  * 自訂最大與最小焦距（`mm`）及光圈（`f/`），採用線性插值換算；光圈滑條越靠前數值越小（對應遊戲內大光圈）。
  * 曝光補償（Exposure EV）控制：`50%` 為 `0.0 EV`、`0%` 為 `-6.0 EV`、`100%` 為 `+6.0 EV`。
  * 對焦模式（Focus Modes）：支援 `Point AF`、`Face Detection`、`Selfie AF`、`Manual Focus`。選擇 `Manual Focus` 時啟用下方對焦距離滑條；在 `Point AF` 或 `Manual Focus` 模式下，左鍵點擊監看畫面即可設定對焦點（`ps_fx`、`ps_fy`）並顯示對焦方框。
  * VirtualLens2 解析度控制：透過 `/avatar/parameters/VirtualLens2_Resolution` 切換 `1080p`、`1440p`、`4K`、`8K`。
* **Spout2 0° / 90° 雙視角監看**：
  * 透過 [SpoutGL](https://github.com/jlai/Python-SpoutGL) 接收 VRChat 串流畫面（`VRCSender1` ~ `VRCSender4`），可切換雙視角並排或單一畫面預覽。
  * 內建 RGB + Luma 直方圖、構圖參考線（三分法、黃金分割、對角線、十字準星、90% 安全框）與 UTF-8 狀態列。
* **鍵鼠運鏡操作**：
  * 支援在監看畫面按住滑鼠右鍵拖曳旋轉視角、鍵盤移動與滾輪變焦，並提供一鍵重置相機位置按鈕。
* **可調式 AI 取景與評分時間線**：
  * 可選擇 `1 ~ 60` 秒掃描時間；舊版 `model/` 獨立評分檔已停用，AI Virtual Photographer 統一使用 `models/`。
  * 掃描期間每 1 秒評估一個環繞候選點，完成後自動移動至最高分角度、焦距與光圈並觸發快門。
  * 右側時間線可記錄每個達標樣本的相對時間、分數、相機座標、Pitch / Yaw / Roll、焦距與光圈。
  * 可隨時開關逐秒記錄，並以 `1.0 ~ 10.0` 的可調分數門檻篩選；低於門檻的樣本不會寫入時間線。
  * 拍攝秒數、模型、記錄開關與分數門檻會自動保存至 `config.json`。
* **照片 Metadata 自動寫入與世界資訊同步**：
  * 監聽 VRChat 照片輸出資料夾，拍照時自動將相機模組名稱（`IFD0 Model`）、焦距、光圈、曝光補償（`ExposureBiasValue`）與世界資訊寫入 PNG / JPEG 的 IFD0、Exif SubIFD 與 XMP 標籤。
  * 結合本地 VRChat 日誌解析與 [VRChat API](https://www.google.com/search?q=https://vrchat.community/reference/get-current-user)（`GET /api/1/auth/user` 與 `GET /api/1/worlds/{id}`）取得當前世界 ID 與世界名稱。
* **本地設定保存與外觀自適應**：
  * 啟動時自動偵測系統深色模式 / 淺色模式。
  * 自動於程式（或打包後 `.exe`）同級目錄下建立並讀寫 `config.json`。
* **AI Virtual Photographer 本地 Sidecar（選用）**：
  * 原有 AI 取景、手動相機與照片流程保持獨立；AI 服務未啟動時不影響既有功能。
  * 主程式以 Spout2 原始幀建立帶時間戳的 frame broker，並透過共享記憶體傳送低頻 RGB 影格。
  * WebSocket 僅傳送相機狀態、觀測、事件與小型控制訊息，不傳送原始影像。
  * `Manual`、`Assist`、`Auto` 三種模式共用同一個 Camera Command Arbiter；手動輸入會立即收回 AI 控制權。
  * Assist 模式只產生待確認建議；Auto 模式受 translation、rotation、鏡頭變化與 baseline travel 上限保護。
  * 第一版預設使用 OpenCV 臉部 fallback 與 deterministic visual-servo planner；SigLIP2、InsightFace、PickScore、HPS v2 與 SAC Actor 為可選本地後端。

## 操作說明

| 按鍵 / 操作 | 功能 |
| :--- | :--- |
| **滑鼠左鍵點擊畫面** | 設定對焦點並顯示對焦方框（僅限 `Point AF` / `Manual Focus`） |
| **按住滑鼠右鍵拖曳** | 控制相機 Pitch / Yaw 旋轉角度 |
| **滑鼠滾輪上下** | 調整鏡頭焦距（`mm`） |
| **`W` / `A` / `S` / `D`** | 相機水平前後左右移動 |
| **`R` / `F`** | 相機垂直高度上升 / 下降 |
| **`Q` / `E`** | 相機畫面翻滾（Roll） |
| **`Shift`（按住）** | 加速移動 |
| **`Home`** | 重置相機位置與角度至 `(0, 0, 0)` |

## 環境需求與安裝

### 系統需求

* Windows 10 / 11 64-bit。
* Python 3.10 64-bit。
* VRChat，以及支援 OSC 與 Spout2 輸出的相機系統，例如 VRCLens 或 VirtualLens2。
* NVIDIA GPU 建議至少 8 GB VRAM；RTX 3090 24 GB 可執行完整模型組合。沒有 CUDA 時可退回 CPU，但即時能力與 Deep Score 速度會明顯下降。
* OpenGL 可用的桌面環境；主程式透過 SpoutGL 接收 VRChat 畫面。

若尚未安裝 PyTorch，`scripts/setup_ai_runtime.ps1` 會安裝預設版本。需要 CUDA 加速時，建議先依顯示卡驅動版本從 [PyTorch 官方安裝頁](https://pytorch.org/get-started/locally/) 安裝對應的 `torch` 與 `torchvision`，再執行 setup；腳本會透過 `--system-site-packages` 重用已安裝版本。

### VRChat 端設定

1. 在 VRChat Action Menu 啟用 OSC。
2. 使用本工具支援的相機系統，並確認其 OSC avatar parameters 正常運作。
3. 開啟相機的 Spout 輸出，常見 sender 名稱為 `VRCSender1`。
4. 在主程式選擇相同 Spout sender 與鏡頭類型，再按「OSC 開啟 VRChat Spout 串流」。

### 設定檔

`config.json` 屬於使用者本機設定，包含相機位置、照片目錄與可能的 VRChat 登入 Cookie，因此已列入 `.gitignore`。第一次啟動時程式會自動建立安全預設值；請勿把自己的 `config.json` 提交到 Git。

只需一般相機控制、預覽與照片 Metadata 時，可直接啟動主程式；若要使用本地 AI 模型，請依照最上方「快速開始」安裝 `.venv-ai`。

## AI Virtual Photographer Sidecar

AI 功能預設關閉。完成模型下載與 `.venv-ai` setup 後：

```powershell
.\.venv-ai\Scripts\python.exe .\vrc_psc.py
```

進入程式後按「啟動/連線 AI 服務」。主程式會優先使用 `.venv-ai/Scripts/python.exe` 啟動隱藏 sidecar；若要用其他 Python，設定 `VRC_PSC_AI_PYTHON`。若主程式已用 PyInstaller 打包，sidecar 自動啟動會停用；請以 `.venv-ai` 手動執行：

```powershell
.\.venv-ai\Scripts\python.exe -m ai_service.service --host 127.0.0.1 --port 8765
```

預設位址是 `ws://127.0.0.1:8765`。Sidecar 只接受 loopback 連線；若需要簡單的本機認證，請在啟動主程式與 sidecar 前設定相同的 `VRC_PSC_AI_TOKEN`。

成功連線時，右側 AI 狀態區會顯示 protocol、ready backend 數量與 blocker。常見 blocker：

* `missing_package`：`.venv-ai` 尚未完成 setup。
* `missing_model_files`：`models/` 缺少對應檔案，重新執行下載器。
* `spout_not_live`：sender 名稱不符、VRChat 未開 Streaming，或相機未輸出 Spout。
* `no_face`：此幀沒有找到可信人物；Manual 仍可能顯示低信心 saliency 建議，但 Auto 不會直接控制。
* `sac:missing_model_files`：正常狀態；本專案沒有可公開下載的預訓練 SAC Actor，會使用 deterministic visual servo。

### 控制模式

| 模式 | 行為 |
| :--- | :--- |
| `Manual` | 顯示 AI 建議與原因，但不套用相機動作 |
| `Assist` | 顯示建議；按下「套用 AI 建議」後才發送動作 |
| `Auto` | 在安全限制與有效 lease 內自動套用動作；任何手動輸入立即 preempt |

「停止並交還手動控制」、AI WebSocket 斷線、sidecar crash 或 frame 超時都會回到 Manual。現有「AI取景拍攝」按鈕保留，仍使用主程式內建的候選掃描流程。AI 取景與 AI server 的達標結果都會進入同一條時間線；點擊卡片會取消進行中的 AI 控制，並還原完整位置、旋轉、焦距、光圈、曝光與對焦設定。

### 模型後端與自動發現

重型模型不會提交到 Git。專案的 `ModelRegistry` 會從 `<project>/models/` 自動解析路徑與啟用需要的 backend；一般使用不需要手動設定各個模型環境變數。若模型放在其他磁碟，可設定 `VRC_PSC_MODEL_ROOT=<模型根目錄>`。

| 元件 | 用途 | 預期位置 |
| :--- | :--- | :--- |
| SigLIP2 Base | 場景與構圖 embedding | `models/siglip2-base-patch16-224/` |
| InsightFace | 真人臉、landmarks、頭部姿態 | `models/insightface/models/buffalo_s/` |
| PickScore v1 | 人類偏好特徵 | `models/pickscore-v1/` |
| CLIP-H processor | PickScore tokenizer | `models/pickscore-clip-processor/` |
| HPS v2.1 | Deep Score 穩定 fallback | `models/hpsv2/HPS_v2.1_compressed.pt` |
| HPS v3 NF4 | 選用高階 Deep Score | `models/hpsv3-nf4/` |
| DeepGHS anime face | 動漫頭像 detector | `models/hf_home/` |
| SAC Actor | 選用 TorchScript 控制策略 | `models/sac/actor.pt` |

這份 Beta 不再發現或載入舊 `model/` 資料夾中的 Aesthetic Predictor V2.5 scoring head；舊檔案不需要下載，也不應加入版本控制。

### 下載模型

下載器使用 Hugging Face Hub API，支援整體／單檔進度、已存在檔案跳過、revision 固定與中斷續傳：

```powershell
python -m pip install -r .\scripts\requirements-models.txt
python .\scripts\download_models.py --dry-run
python .\scripts\download_models.py
```

預設會下載 SigLIP2、InsightFace `buffalo_s/l`、PickScore、HPS v2.1、HPS v3 NF4 與 DeepGHS anime detector。HPS v3 NF4 權重約 `5.5 GiB`；完整模型約 `13 GiB`，實際大小以 Hugging Face metadata 為準。

下載器特性：

* 顯示 repository、檔案數、總大小、bytes 進度與目前檔案。
* 中斷後重跑同一條命令即可續傳 `.incomplete` 檔案。
* revision 保存於 `models/model_manifest.json`，避免重跑時意外換版。
* 優先使用 `.safetensors`，避免下載重複的 `.bin` 權重。
* 產生 `models/model_paths.env` 與 `models/activate_models.ps1`，但 runtime 會自動發現模型，不需要手動 `source`。

常用選項：

```powershell
# 僅核心即時模型
python .\scripts\download_models.py --only siglip2,insightface,pickscore,hpsv2

# 僅 HPS v3 與動漫 detector
python .\scripts\download_models.py --only hpsv3,anime-face-detection

# 重新查詢上游最新 revision；一般重跑不要加這個參數
python .\scripts\download_models.py --refresh

# 匯入自行訓練的 TorchScript SAC Actor
python .\scripts\download_models.py --sac-policy .\checkpoints\sac_actor.pt
```

SAC 沒有隨專案提供的預訓練 Actor，下載器不會填入虛假 checkpoint。缺少 SAC 時系統仍會使用 deterministic visual servo；累積足夠軌跡並完成離線訓練後，再以 `--sac-policy` 匯入。

### 安裝 AI runtime

`setup_ai_runtime.ps1` 會：

1. 建立 `.venv-ai` 並重用目前 Python 可見的 CUDA PyTorch；找不到 PyTorch 時安裝預設版本。
2. 安裝 Transformers、SentencePiece、Accelerate、InsightFace、ONNX Runtime、HPS v2、SpoutGL 與 GUI/sidecar 所需依賴。
3. 下載 HPS v2 tokenizer 資產。
4. 實際建立 ONNX session、載入模型並執行 HPS v2 smoke test。

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup_ai_runtime.ps1
```

日後只檢查環境時：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup_ai_runtime.ps1 -CheckOnly
```

進階 HPS v3 NF4 與 hysts anime detector：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup_advanced_ai_runtime.ps1
```

進階腳本會建立 Python 3.12 的 `.venv-hpsv3` 與 `.venv-anime`，並固定 hpsv3 runtime revision。HPS v3 只在按下「Deep Score」時 lazy load；失敗或逾時會 fallback 到 HPS v2。首次 NF4 載入與單張推論可能約 30–60 秒，不適合即時每幀執行。

ONNX 預設會先建立實際 session，成功才標記 CUDA 可用；CUDA 12/13 DLL 不相容時會退回 CPU。可明確指定：

```text
VRC_PSC_ONNX_PROVIDER=auto
VRC_PSC_ANIME_FACE_BACKEND=auto
VRC_PSC_HPSV2_DEVICE=cpu
VRC_PSC_HPSV3_UNLOAD_AFTER_SCORE=0
```

目前 `hpsv3_4bit` public runtime 只回傳 reward mean (`mu`)；`uncertainty` 保留 `null`，不可用未經驗證方式反推 `sigma`。

### 模型診斷與 benchmark

```powershell
.\.venv-ai\Scripts\python.exe -m ai_service.model_registry --pretty
python .\scripts\benchmark_face_detectors.py .\samples\vrchat --labels .\samples\face-labels.json
```

### 其他執行期設定

```text
VRC_PSC_AI_WS_URL=ws://127.0.0.1:8765
VRC_PSC_AI_PYTHON=<自訂 Python 路徑>
VRC_PSC_AI_FRAME_HZ=5
VRC_PSC_AI_PROMPT=a well-composed VRChat portrait photograph
VRC_PSC_AI_DATA_DIR=<自訂軌跡資料夾>
VRC_PSC_AI_LOG_TRAJECTORIES=1
```

AI 服務啟用後，觀測、相機動作、錯誤與「喜歡／不喜歡此幀」標註會寫入 `~/.vrc_psc/ai_trajectories/` 的每日 JSONL。設定 `VRC_PSC_AI_LOG_TRAJECTORIES=0` 可停用。資料只保存在本機，不會自動上傳。

### 模型授權

本專案只提供下載腳本，不重新散布模型權重。各模型仍受原始授權限制，使用或發布前請逐一確認。InsightFace model zoo 目前標示為非商業研究用途；HPS、PickScore、SigLIP2 與第三方量化 runtime 也可能有各自的授權、引用與商業使用條件。

### 驗證

```bash
.\.venv-ai\Scripts\python.exe -m unittest discover -s tests -v
.\.venv-ai\Scripts\python.exe vrc_psc.py --headless-self-test
```

## 打包為獨立執行檔

使用 [PyInstaller](https://pyinstaller.org/en/stable/runtime-information.html) 打包為單一無主控台視窗執行檔：

```bash
pip install pyinstaller
pyinstaller --noconsole --onefile --name VRChatPrismStudioController vrc_psc.py
```

打包完成後，執行 `dist/VRChatPrismStudioController.exe` 會在同目錄下自動產生 `config.json`。

## OSC 位址對應

| 控制項目 | OSC 位址 | 型別與範圍 |
| :--- | :--- | :--- |
| **位置座標** | `/avatar/parameters/ps_x`, `ps_y`, `ps_z` | `float` |
| **前向與上向向量** | `/avatar/parameters/ps_rx`, `ps_ry`, `ps_rz`, `ps_ux`, `ps_uy`, `ps_uz` | `float` |
| **對焦點座標** | `/avatar/parameters/ps_fx`, `ps_fy` | `float` (`-1.0` ~ `1.0`) |
| **焦距 / 光圈 / 曝光 / 對焦** | 依所選相機模組對應 `VRCL*`、`VirtualLens2_*`、`Integral_*` 或 `/usercamera/*` | `float` (`0.0` ~ `1.0`) |
| **VL2 對焦模式** | `/avatar/parameters/VirtualLens2_AFMode` | `float` (`0`=Point, `1`=Face, `2`=Selfie) |
| **VL2 內部解析度** | `/avatar/parameters/VirtualLens2_Resolution` | `int` (`0`=1080p, `1`=1440p, `2`=4K, `3`=8K) |
| **開啟 Spout 串流** | `/usercamera/Streaming` | `bool` |
| **觸發拍照** | `/usercamera/Capture` | `bool` |

## 致謝與參考

* [VRCPrismStudio](https://github.com/github-harunadev/VRCPrismStudio)
* [VirtualLens2 Developer Guide](https://vlens2.logilabo.dev/ja/docs/development/)
* [VRChat Community API Documentation](https://vrchat.community/reference/get-current-user)
