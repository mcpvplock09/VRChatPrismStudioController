# VRChat Prism Studio Controller 插件製作規範

版本:1.0

本文件是 `plugins/` 內建插件的強制規範。`必須` 表示不可省略;`建議` 表示
除非有明確理由,否則應遵循。快速入門請看 [README.md](README.md)。

## 1. 適用範圍與核心原則

- 插件是 `plugins/` 下的獨立 Python 套件,套件必須匯出 `PLUGIN`
  (`core.plugins.api.PluginManifest`)。
- 主視窗只認識泛用的 `PluginWorkspace`,不得 import 任何具體插件或硬編碼
  插件 ID。
- 插件由 Registry 自動探索;單一插件載入、manifest 驗證或 Runtime 契約
  失敗時,只記錄錯誤並略過該插件。
- 插件不得直接讀寫程式目錄、不得直接讀語言 JSON、不得自行建立第二套
  主題或全域事件迴圈。

## 2. 插件 ID 與註冊

`plugin_id` 必須符合以下規則(程式內由
`core.plugin_ids.PLUGIN_ID_RULE_TEXT` 提供可讀說明):

- 以小寫 ASCII 字母開頭;
- 只能包含小寫字母、數字與底線(`_`);
- 在整個應用中唯一,且不可為空;
- 一經發行不可隨意更改,因為它是資料目錄與翻譯命名空間的一部分。

`PluginManifest` 欄位:

| 欄位 | 規則 |
| --- | --- |
| `plugin_id` | 上述 ID 規則 |
| `label_key` | 相對 key,例如 `title`;不得以 `plugins.` 開頭 |
| `version` | 非空字串 |
| `order` | 整數;越小越前面/越早載入,同值時以 `plugin_id` 排序 |
| `factory` | 接收 `PluginHost`、回傳 `PluginRuntime` 的可呼叫物件 |
| `self_test` | 可選;回傳靜態檢查錯誤字串清單 |

`manifest.py` 建議集中定義參數/控制項、地址映射、kind、預設值、範圍與
`label_key`,並提供 `self_test()` 檢查:

- key 與 address 唯一;
- address 以 `/avatar/parameters/` 開頭;
- kind 只能是 `bool` 或 `float`;
- 浮點範圍合法且預設值落在範圍內;
- label key 為非空相對 key;
- 互斥群組的成員完整且可一致更新。

## 3. 套件結構

```
plugins/
├── README.md
├── PLUGIN_SPEC.md
└── example/
    ├── __init__.py          # from ...plugin import PLUGIN
    ├── manifest.py          # 參數定義 + self_test()
    ├── plugin.py            # PluginRuntime
    ├── store.py             # 版本化 JSON 儲存(可選)
    ├── view.py              # Tk 介面(可選)
    └── locales/
        ├── en.json          # 必須
        ├── ja.json
        ├── zh-TW.json
        └── zh-CN.json
```

模組 import 一律使用完整套件路徑(`plugins.example.view`),包含函式內的
延遲 import。

## 4. Runtime 生命週期契約

Runtime 必須完整實作以下方法:

- `build_view(parent)`:建立並回傳插件專屬 Tk widget;重複呼叫必須回傳
  同一個 widget。
- `on_osc(address, args)`:在 OSC 接收執行緒處理輸入,回傳是否處理成功。
- `on_ui_event(address, value)`:在 Tk 主執行緒套用已驗證的更新。
- `restore_state()`:OSC 啟動或 Avatar 切換後重新送出已保存狀態。
- `on_avatar_change(avatar_id)`:處理 Avatar 切換。
- `refresh_texts()`:語言切換後更新所有可見文字。
- `apply_theme(palette)`:套用目前主題到自訂元件。
- `shutdown()`:取消所有計時器、保存資料並釋放資源;必須冪等,可重複
  呼叫。

Runtime 在應用啟動時建立(只載入狀態);UI 在第一次選取插件時才建立。
插件不得長期持有 Tk callback 或執行緒參照;所有 after id 必須保存並在
shutdown 時取消。

## 5. 執行緒模型

- `on_osc()` 不得操作任何 Tk 控件,只能更新鎖保護的狀態、驗證參數並回傳
  是否處理。
- UI 更新只能經由 `on_ui_event()` 或 `PluginHost.schedule_ui()`。
- `schedule_ui()` 只允許從 Tk 主執行緒呼叫;非 UI 執行緒呼叫會被拒絕。
- 共享狀態必須以 `threading.RLock()` 保護;對外 snapshot 一律回傳副本。
- 插件事件與例外互相隔離;一個插件的錯誤不得中斷主迴圈或其他插件。

## 6. OSC 參數與輸出

- 位址必須以 `/avatar/parameters/` 開頭,同一插件內 address 唯一。
- 輸出值只能是有限 `bool`、`int` 或 `float`;其他型別或 NaN/Inf 會被拒絕。
- 輸入驗證必須使用 `core.plugins.validation.validate_osc_value`:
  - `bool`:只接受真正 bool 或數值 `0/1`;
  - `float`:只接受有限 int/float(排除 bool),且必須落在 manifest
    宣告的 `minimum..maximum`;
  - 字串、物件、NaN/Inf、超範圍值一律拒絕,不得靜默 clamp。
- 多個互斥參數(例如 Vision Mode)必須在同一把鎖內一次更新為一致狀態。
- 插件不得發送到非 `/avatar/parameters/` 的地址。

## 7. 資料儲存

- 唯一合法的資料位置:
  `data_dir = host.plugin_data_dir(manifest.plugin_id)`。
- 建議檔案:`state.json`、`favorites.json`、`presets.json`、
  `profiles.json`;依插件需要增減。
- 每個檔案必須有 `schema_version` 與 `plugin_id`,讀取時驗證版本與歸屬。
- 寫入必須使用專案提供的原子替換 helper(`atomic_write_json`),不得直接
  覆寫。
- 讀取失敗時備份壞檔並降級為空狀態,不得讓應用崩潰。
- 匯入資料必須檢查大小上限、未知 key、重複 ID/名稱、型別與數值範圍。

## 8. 語言資源

- 語言檔位於 `plugins/<plugin_id>/locales/<language>.json`,UTF-8、巢狀
  JSON、相對 key;不得包含 `plugins` 外層。
- `en.json` 必須存在;內建插件發行時必須提供 `en`、`ja`、`zh-TW`、
  `zh-CN`。
- 其他語言缺失時 fallback 到該插件的 `en`;缺 en/損毀時插件仍載入並顯示
  完整 key,錯誤記錄於日誌與發行報告。
- 所有實際存在的語言檔都必須與 en 具有相同 key 集合與 placeholder。
- 插件只透過 `host.translate("relative.key", **values)` 取得文字;不得
  自行讀 JSON、選擇語言或處理 fallback。
- 所有可見文字都必須使用 i18n key;禁止硬編碼中文或英文介面字串。

## 9. UI 與主題

- 使用專案既有元件(`VerticalScrolledFrame`、
  `AdaptivePreviewWorkspace`、`PositionScale` 等)與 ttk 樣式。
- `apply_theme(palette)` 必須更新所有自訂 Canvas/繪圖元件的配色。
- 不得建立沒有主題支援的獨立 UI 框架或長時間執行的 UI 迴圈。
- 大量資料使用 Treeview 或既有虛擬化元件,避免每次更新重建整個頁面。

## 10. 測試與驗收

每個插件至少需要:

- manifest `self_test()` 無錯誤;
- Runtime 八個方法存在、factory 可建立、manifest ID 一致;
- `shutdown()` 連續呼叫兩次不拋出例外,所有 after id 已取消;
- `on_osc()` 對未知地址、錯誤型別、超範圍值回傳 False 且不改狀態;
- 互斥參數一致性、state 儲存 round-trip、壞檔備份、匯入限制測試;
- 語言檔 key/placeholder 對齊與缺檔 fallback 測試;
- `python -m unittest discover -s tests`、`python start.py
  --headless-self-test` 通過;
- `python start.py --release-smoke-test` 能切換四種語言並載入每個插件
  頁面與主題;
- PyInstaller 發行版包含 `plugins/<id>/locales/*.json`,Portable ZIP 與
  安裝版可載入。

## 11. 最小骨架

```python
# plugins/example/plugin.py
from core.plugins.api import PluginHost, PluginManifest, PluginRuntime
from plugins.example.manifest import self_test


class ExamplePlugin(PluginRuntime):
    def __init__(self, host: PluginHost, manifest: PluginManifest) -> None:
        self.host = host
        self.manifest = manifest
        self._view = None
        self._shutdown_done = False

    def build_view(self, parent):
        if self._view is None:
            from plugins.example.view import ExampleView

            self._view = ExampleView(parent, self, self.host)
        return self._view.widget

    def on_osc(self, address, args) -> bool:
        return False

    def on_ui_event(self, address, value) -> None:
        pass

    def restore_state(self) -> None:
        pass

    def on_avatar_change(self, avatar_id: str) -> None:
        pass

    def refresh_texts(self) -> None:
        if self._view is not None:
            self._view.refresh_texts()

    def apply_theme(self, palette) -> None:
        if self._view is not None:
            self._view.apply_theme(palette)

    def shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        if self._view is not None:
            self._view.shutdown()


PLUGIN = PluginManifest(
    plugin_id="example",
    label_key="title",
    version="1.0.0",
    order=100,
    factory=lambda host: ExamplePlugin(host, PLUGIN),
    self_test=self_test,
)
```
