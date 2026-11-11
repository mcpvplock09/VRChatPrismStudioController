# VRChatPrismStudioController (VRC PSC)

獨立運行的桌面端 VRChat 相機控制與 Spout2 監看工具，透過 OSC 協議替代 [VRCPrismStudio](https://github.com/github-harunadev/VRCPrismStudio) Unity 專案，支援鏡頭運鏡、光學參數控制、雙視角預覽及照片 EXIF / XMP 寫入。

## 功能列表

* **雙向 OSC 相機控制**：
  * 相容 `VRCLens`、[VirtualLens2](https://vlens2.logilabo.dev/ja/docs/development/)、`Integral`、`FlexFishEye` 與 `VRChatNative` 原生相機。
  * 自訂最大與最小焦距（`mm`）及光圈（`f/`），採用線性插值換算；光圈滑條越靠前數值越小（對應遊戲內大光圈）。
  * 曝光補償（Exposure EV）控制：`50%` 為 `0.0 EV`、`0%` 為 `-6.0 EV`、`100%` 為 `+6.0 EV`。
  * 對焦模式（Focus Modes）：支援 `Point AF`、`Face Detection`、`Selfie AF`、`Manual Focus`。選擇 `Manual Focus` 時啟用下方對焦距離滑條；在 `Point AF` 或 `Manual Focus` 模式下，左鍵點擊監看畫面即可設定對焦點（`ps_fx`、`ps_fy`）並顯示對焦方框。
  * VirtualLens2 解析度控制：透過 `/avatar/parameters/VirtualLens2_Resolution` 切換 `1080p`、`1440p`、`4K`、`8K`。
* **Spout2 0° / 90° 雙視角監看**：
  * 透過 [SpoutGL](https://www.google.com/search?q=https://github.com/jlai/Python-SpoutGL) 接收 VRChat 串流畫面（`VRCSender1` ~ `VRCSender4`），同屏並排顯示 `0° 橫向` 與 `90° 直向` 預覽。
  * 內建 RGB + Luma 直方圖、構圖參考線（三分法、黃金分割、對角線、十字準星、90% 安全框）與 UTF-8 狀態列。
* **鍵鼠運鏡操作**：
  * 支援在監看畫面按住滑鼠右鍵拖曳旋轉視角、鍵盤移動與滾輪變焦，並提供一鍵重置相機位置按鈕。
* **可調式 AI 取景與評分時間線**：
  * 可選擇 `1 ~ 60` 秒掃描時間，以及 `model/` 資料夾中的外部美學模型或內建評估器。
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

需要 Python 3.10 或以上版本（Windows 環境需支援 OpenGL 以啟用 Spout2 接收）：

```bash
pip install numpy opencv-python Pillow SpoutGL
```

若要載入 `.pt` / `.pth` / `.ts` TorchScript 美學模型，還需要安裝 PyTorch：

```bash
pip install torch
```

將支援的模型放到程式同目錄的 `model/` 資料夾，重新啟動程式或按 AI 模型旁的「重掃」即可在下拉選單切換。ONNX 模型可使用 `onnxruntime` 或 OpenCV DNN；若外部模型缺少必要後端或載入失敗，程式會顯示原因並回退至內建多維美學評估器。

直接執行：

```bash
python vrc_psc.py
```

## AI Virtual Photographer Sidecar

AI 功能預設關閉。可直接在程式中按「啟動/連線 AI 服務」，開發環境會以隱藏子程序啟動本地 sidecar；也可以先手動啟動：

```bash
pip install -r ai_service/requirements.txt
python -m ai_service.service
python vrc_psc.py
```

若主程式已用 PyInstaller 打包，sidecar 自動啟動會停用；請以同一 Python 環境另啟 `ai_service.service`，或在後續打包流程把 sidecar 作為獨立程式發佈。

預設位址是 `ws://127.0.0.1:8765`。Sidecar 只接受 loopback 連線；若需要簡單的本機認證，請在啟動主程式與 sidecar 前設定相同的 `VRC_PSC_AI_TOKEN`。

### 控制模式

| 模式 | 行為 |
| :--- | :--- |
| `Manual` | 只進行被動觀測；不套用 AI 相機動作 |
| `Assist` | 顯示建議；按下「套用 AI 建議」後才發送動作 |
| `Auto` | 在安全限制與有效 lease 內自動套用動作；任何手動輸入立即 preempt |

「停止並交還手動控制」、AI WebSocket 斷線、sidecar crash 或 frame 超時都會回到 Manual。現有「AI取景拍攝」按鈕保留，仍使用主程式內建的候選掃描流程。

### 可選模型後端

重模型不會自動下載。服務預設只使用已安裝的 OpenCV；其他後端需提供本地模型並明確啟用：

| 後端 | 環境設定 |
| :--- | :--- |
| InsightFace | `VRC_PSC_ENABLE_INSIGHTFACE=1`、`VRC_PSC_INSIGHTFACE_MODEL=buffalo_s`、可選 `VRC_PSC_INSIGHTFACE_ROOT` |
| SigLIP2 | `VRC_PSC_ENABLE_SIGLIP2=1`、`VRC_PSC_SIGLIP2_MODEL=<本地模型目錄>` |
| PickScore | `VRC_PSC_ENABLE_PICKSCORE=1`、`VRC_PSC_PICKSCORE_MODEL=<本地模型目錄>` |
| HPS v2 | `VRC_PSC_ENABLE_HPSV2=1`、`VRC_PSC_HPSV2_MODEL=<checkpoint 或目錄>`、需安裝 `hpsv2` |
| SAC Actor | `VRC_PSC_ENABLE_SAC=1`、`VRC_PSC_SAC_POLICY=<TorchScript 路徑>` |

### 一次性下載模型

使用 Hugging Face Hub API 下載 SigLIP2、InsightFace `buffalo_s/l`、PickScore、PickScore processor、HPS v2.1 與 Aesthetic Predictor V2.5 所需的 SigLIP encoder：

```powershell
python -m pip install -r scripts/requirements-models.txt
python .\scripts\download_models.py --dry-run
python .\scripts\download_models.py
. .\models\activate_models.ps1
```

目前完整清單約 `10.7 GiB`，實際大小會依上游 revision 變動。下載器特性：

* 顯示 repository、檔案數、總大小、整體 bytes 進度與目前檔案。
* 使用 `hf_hub_download()` 的續傳機制；中斷後重跑原命令即可接續 `.incomplete` 檔案。
* 已完成的檔案會直接跳過；revision 會保存到 `models/model_manifest.json`，避免重跑時意外換版。
* 預設避免下載重複的 `.bin` 權重，只保留可用的 `.safetensors` 與必要設定。
* 下載後產生 `models/model_paths.env` 與 `models/activate_models.ps1`。

常用選項：

```powershell
# 只下載部分模型
python .\scripts\download_models.py --only siglip2,insightface

# 排除大型 legacy aesthetic encoder
python .\scripts\download_models.py --exclude aesthetic-v25

# 重新解析最新 revision
python .\scripts\download_models.py --refresh

# 將自行訓練的 TorchScript SAC actor 帶入模型目錄
python .\scripts\download_models.py --sac-policy .\checkpoints\sac_actor.pt
```

SAC 沒有官方可直接下載的預訓練 Actor，因此下載器不會自行填入虛假 checkpoint；需使用 `--sac-policy` 指定自行訓練的 TorchScript 檔。InsightFace 僅使用 Hugging Face mirror 下載其既有 model pack，原始模型的非商業研究授權限制仍然適用。

常見附加設定：

```text
VRC_PSC_AI_WS_URL=ws://127.0.0.1:8765
VRC_PSC_AI_FRAME_HZ=5
VRC_PSC_AI_PROMPT=a well-composed VRChat portrait photograph
VRC_PSC_AI_DATA_DIR=<自訂軌跡資料夾>
VRC_PSC_AI_LOG_TRAJECTORIES=1
```

AI 服務啟用後會預設把觀測、相機動作、錯誤與「喜歡／不喜歡此幀」標註寫成每日 JSONL，位置為 `~/.vrc_psc/ai_trajectories/`。設定 `VRC_PSC_AI_LOG_TRAJECTORIES=0` 可停用；這些資料可供後續離線人工偏好校準與 SAC 訓練，不會上傳。

InsightFace model zoo 僅供非商業研究；既有 `model/aesthetic_predictor_v2_5.pth` 是 SigLIP v1 encoder 的 scoring head，且其上游專案採 AGPL-3.0。正式散布前必須完成模型授權審查。

### 驗證

```bash
python -m unittest discover -s tests -v
python vrc_psc.py --headless-self-test
```

## 打包為獨立執行檔

使用 [PyInstaller](https://www.google.com/search?q=https://pyinstaller.org/en/stable/runtime-information.html) 打包為單一無主控台視窗執行檔：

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
* [VRChat Community API Documentation](https://www.google.com/search?q=https://vrchat.community/reference/get-current-user)
