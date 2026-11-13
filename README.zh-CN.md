<p align="center">
  <img src="assets/icon.png" width="128" alt="VRChat Prism Studio Controller 图标">
</p>

<h1 align="center">VRChat Prism Studio Controller</h1>

<p align="center">
  <a href="README.md">繁體中文</a> |
  <strong>简体中文</strong> |
  <a href="README.ja.md">日本語</a> |
  <a href="README.en.md">English</a>
</p>

<p align="center">
  <img alt="Windows" src="https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-0078D4">
  <img alt="Version" src="https://img.shields.io/badge/version-2.0.0-blue">
  <img alt="License" src="https://img.shields.io/badge/license-MPL--2.0-green">
</p>

> **独立工具声明**
>
> VRChat Prism Studio Controller 是独立的第三方工具，与 VRChat Inc.、任何相机插件作者及 VRCPrismStudio／haruna 没有官方隶属、合作、赞助或背书关系。

VRChat Prism Studio Controller（以下简称 PSC）是 Windows 桌面端的 VRChat 相机控制、Spout2 监看与照片信息工作区。它与 [VRCPrismStudio](https://github.com/github-harunadev/VRCPrismStudio)（以下简称 PrismStudio）配合使用，但不包含、不销售也不重新授权 PrismStudio。

PSC 不会修改或注入 VRChat。相机控制通过 OSC 发送，画面通过 Spout2 接收；PrismStudio 与第三方相机 assets 仍是 VRChat／Avatar 端的底层控制与来源。

## PrismStudio 做了什么？

根据 haruna 的官方文档，PrismStudio：

- 独立于 VRChat 运行，并将相机位置等数据实时发送给 VRChat。
- 通过 UniversalPatcher 让 VRCLens、VirtualLens2、Integral、FlexFishEye 等相机 gimmick 支持 PrismStudio。
- 从 PrismStudio Unity Project 控制 Avatar 相机。
- 可使用 Unity Animation、Cinemachine 或自定义 C# 创建高级相机运动。

PrismStudio 已经提供强大的底层相机框架。PSC 不重做 PrismStudio，而是改善桌面拍摄时的操作体验。

## PSC 如何改善桌面体验

桌面模式拍摄时，操作者通常需要来回切换 VRChat、相机控制、PrismStudio Unity Project 与照片文件夹。PSC 将常用工作集中在一个桌面窗口：

| 使用场景 | PSC 提供的方式 |
| --- | --- |
| 不想被 VRChat 相机 UI 遮挡 | 通过 Spout2 显示独立预览 |
| 想精细移动相机 | 按住右键启用 WASD、R/F、Q/E、方向键、右键拖曳与滚轮焦距 |
| 不想反复打开 Avatar 菜单 | 集中控制相机 profile、焦距、光圈、曝光、对焦与 VL2 分辨率 |
| 想确认构图 | 双视角、三分法、黄金比例、对角线、安全框、RGB 直方图与 OSD |
| 想快速设置焦点 | Point AF／Manual Focus 下可直接点击预览 |
| 想避免误操作 | 只有按住右键时才启用相机键鼠控制，松开即停止 |
| 想快速调整速度 | 在窗口任意位置使用 `Ctrl+滚轮` 调整灵敏度 |
| 想自定义工作区 | 可拖曳底部 Dock 高度与 AI 时间线宽度，程序会记住设置 |
| 想整理照片信息 | 从本机 VRChat log 获取世界信息并写入 EXIF/XMP |
| 想隐藏 AI 功能 | 可关闭 AI 控制栏，时间线与 AI 设置会一起隐藏 |

### 实验性 AI 候选构图

AI 候选构图是**测试中的初级辅助功能**，不是本项目的核心解决方案。启用后，程序可以：

- 读取 Spout2 预览，使用内置 CV 或外部模型评分。
- 尝试多个环绕、俯仰、焦段与光圈候选。
- 将结果写入时间线，并可移动到最高分候选后触发快门。

该功能不保证艺术质量，也可能选错主体或产生不符合摄影者意图的结果。拍摄后仍必须由人工检查原图。

## 数据流

```mermaid
flowchart LR
    A[已 patch 的 Avatar 相机] --> PS[PrismStudio Unity Project]
    PS -->|实时相机数据| V[VRChat Desktop]
    V <-->|OSC 9000 / 9001| P[PSC]
    V -->|Spout2 相机画面| P
    P -->|预览与操作| U[桌面用户]
    P -->|EXIF / XMP| W[VRChat 照片目录]
    P -.->|Optional / Experimental| AI[AI 候选构图]
```

## 前置条件

### 必要环境

- Windows 10 或 Windows 11，64-bit。
- Steam 最新正式版 VRChat，桌面模式。
- [PrismStudio 官方最新版](https://docs.haruna.dev/en/vrcprismstudio/)。
- Avatar 上已安装且被 PrismStudio 支持的第三方相机：
  - VRCLens
  - VirtualLens2
  - Integral
  - FlexFishEye
- 已使用 PrismStudio 官方 UniversalPatcher 为 Avatar 相机应用 patch。

> PrismStudio 与第三方相机是独立产品。相机 gimmick 版本必须符合 UniversalPatcher 支持范围；版本不匹配时不保证正常。

### 准备 PrismStudio 与 VRChat

1. 在 VRChat Avatar Unity Project 中安装支持的相机 gimmick。
2. 导入 PrismStudio 提供的 UniversalPatcher。
3. 在 Avatar 上使用 `PrismStudio Auto Setup → Auto Detect`，或手动选择支持的相机。
4. 确认检测到的 Avatar 与相机正确，然后按 `Start Patching`。
5. 确认 Avatar 内出现 `PrismStudio` 对象，然后上传 Avatar。
6. 打开 VRChat，进入 `Options → OSC`，确认 OSC 已启用并点击 `Reset Config`。
7. 进入 `Expressions → Quick Actions` 重置 Avatar。第一次使用、更新 Avatar 或更换电脑时都要执行。
8. 载入已 patch 的 Avatar。
9. 进入 `Expressions → PrismStudio → Toggle PrismStudio` 开启 PrismStudio。
10. 按需选择 `Fix Position to World Origin`、`Fix Position to Current` 或 `Do not fix position`。官方一般不建议使用不固定世界位置的模式。
11. 如果使用 VRCLens，请进入 `Expressions → VRCLens → Settings` 关闭 `Stabilize`。
12. 用 Unity Hub 打开 PrismStudio Unity Project 并选择当前相机；正式使用时优先选择 `Play Mode` 或 `Build & Run`。

更完整的 Avatar、Unity 与 UniversalPatcher 步骤请以官方手册为准。

### 显示 Spout2 预览

PrismStudio／第三方相机或 VRChat Native Streaming 必须发布可被 Spout2 接收的画面。PSC 启动后：

1. 在“监看设置”中选择来源，例如 `VRCSender1`、`VRCSender2`、`Auto`、`VRChat` 或 `VL2_Spout`。
2. 点击“扫描／重连”。
3. 看见相机画面后，才表示 Spout2 路径已经接通。

如果使用 VRChat Native 相机，可在 PSC 中点击“开启 VRChat Spout 串流”，向 `/usercamera/Streaming` 发送 OSC 指令，再选择可用来源。

## 安装 PSC

### 安装包：推荐给普通用户

1. 前往 [GitHub Releases](https://github.com/mcpvplock09/VRChatPrismStudioController/releases)。
2. 下载 `VRChatPrismStudioController-2.0.0-Setup.exe`。
3. 运行安装程序。
4. 按需勾选桌面快捷方式，完成安装。

安装特性：

- 安装到 `%LOCALAPPDATA%\Programs\VRChatPrismStudioController`。
- 不需要管理员权限。
- 不需要安装 Python。
- 自动创建 `model/`，但不附带模型权重。
- `config.json` 在第一次启动时创建。
- 升级时保留 `config.json` 与 `model/`。
- 卸载默认保留用户设置和模型；只有交互式卸载中明确选择 `Yes` 才会删除。

> 当前发行文件没有代码签名，Windows SmartScreen 可能显示“未知发布者”。请确认文件来自本项目的 GitHub Releases。

### Portable ZIP

1. 下载 `VRChatPrismStudioController-portable-2.0.0.zip`。
2. **完整解压**到本机文件夹。
3. 运行 `VRChatPrismStudioController.exe`。

不要在 ZIP 预览窗口中直接运行 exe。

### 从源码启动

只有开发、修改代码或使用安装包中未包含的外部 AI 后端时，才需要此流程。

1. 安装 64-bit Python `3.10.6`，保留 Tcl/Tk 与 pip。
2. 打开 PowerShell 并进入项目文件夹。
3. 创建并启用虚拟环境：

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
```

4. 安装本次人工验证使用的依赖：

```powershell
python -m pip install numpy==2.2.6 Pillow==11.3.0 SpoutGL==0.1.1
```

5. 启动：

```powershell
python start.py
```

也可以双击 `start.bat`。旧的 `python vrc_psc.py` 入口已经移除。

`requirements.txt` 提供兼容版本范围；上面的版本是本次实际验证版本。

## 版本与依赖

最后人工验证日期：**2026-11-14**。

| 项目 | 版本 | 用途 |
| --- | --- | --- |
| PSC | `2.0.0` | 本项目版本 |
| Windows | 10 Pro 24H2 build `26100.4770`、AMD64 | 实测系统 |
| VRChat | Steam 最新正式版 | 自动更新，不固定 build |
| PrismStudio | 官方最新正式版 | 不固定版本，请阅读官方 release notes |
| Python | `3.10.6` x64 | 仅源码模式 |
| Tcl/Tk | `8.6.12` | Tkinter 界面 |
| NumPy | `2.2.6` | 图像与数值计算 |
| Pillow | `11.3.0` | 图像与 metadata |
| SpoutGL | `0.1.1` | Spout2 接收 |
| PyTorch | `2.14.1+cu132` | 可选，外部 TorchScript 模型 |
| OpenCV | `5.0.0.93` | 可选 |
| ONNX Runtime | 不在基础验证环境 | 可选，外部 ONNX 模型 |
| PyInstaller | `6.22.3` | release build |
| Inno Setup | `6.7.3` | Windows installer build |

基础安装包不包含 PyTorch、OpenCV、ONNX Runtime 或模型权重。内置 CV 评估器不需要外部模型。

## 第一次使用

1. 启动 VRChat。
2. 载入已安装相机并应用 PrismStudio patch 的 Avatar。
3. 开启 `Toggle PrismStudio`。
4. 启动 PrismStudio Unity Project 并进入 Play Mode／Build & Run。
5. 启动 PSC。
6. 选择 VRCLens、VirtualLens2、Integral、FlexFishEye 或 VRChat Native。
7. 选择 Spout2 来源并点击“扫描／重连”。
8. 确认预览出现。
9. 设置 VRChat 照片目录、摄影师、版权与关键词。
10. 调整镜头、曝光、对焦、构图辅助线与工作区大小。

## 操作方式

### 相机控制

为避免在输入框或普通 UI 操作时误移动相机，**相机键鼠控制必须先按住预览画面右键**。

| 操作 | 功能 |
| --- | --- |
| 按住右键 | 启用相机键鼠控制 |
| 右键拖曳 | 旋转视角 |
| `W` / `A` / `S` / `D` | 相机前后左右移动 |
| `R` / `F` | 上升／下降 |
| `Q` / `E` | Roll 翻滚 |
| 方向键 | 调整 Pitch／Yaw |
| 按住 `Shift` | 提高移动速度 |
| 右键按住时滚轮 | 调整焦距 |
| `Ctrl+滚轮` | 在窗口任意位置调整灵敏度，不进行变焦 |
| 右键按住时按 `Home` | 重置相机位置与角度 |
| 左键点击预览 | 在 Point AF／Manual Focus 设置焦点 |

松开右键后，键盘与焦距滚轮控制会停止。

### 对焦框

- VirtualLens2 的 Point AF 对焦框会在点击后持续显示。
- Manual Focus 也可以从预览点击设置焦点。
- 切换到 Face Detection 或 Selfie AF 时，不显示可点击的 Point AF 对焦框。

### 工作区调整

- 拖曳预览与底部 Dock 之间的 sash 可调整 Dock 高度。
- AI 启用时，可拖曳 AI 时间线宽度。
- 设置会在允许范围内保存并在下次启动时恢复。
- AI 正在扫描或加载模型时不能关闭 AI 控制栏。

## 照片 Metadata

将“照片目录”设置为 VRChat 的照片输出文件夹。PSC 只处理 watcher 启动后出现的新照片，例如 VRChat 截图、PNG 或 JPEG。

写入内容：

- IFD0：Make、Model、Software、DateTime、可选 Artist／Copyright。
- Exif SubIFD：DateTimeOriginal、OffsetTimeOriginal、FNumber、FocalLength、FocalLengthIn35mmFilm、ExposureBiasValue、Lens、Colour Space 与 VRC metadata JSON。
- XMP：CreatorTool、日期、镜头、摄影师、关键词、世界 ID／名称、instance、对焦模式与 OSC 原始状态。

`FocalLengthIn35mmFilm` 当前直接使用拍摄瞬间界面显示的焦距，作为兼容字段；它不是根据实体传感器精确换算后的全画幅等效值。

PSC 不会伪造 ISO 或曝光时间。JPEG 只替换 metadata segments，PNG 只更新 metadata chunks，不会重新编码原压缩图像。

如果自动 watcher 没有识别照片，可调整照片目录后点击“补写最新照片”。

## 世界信息

- PSC 只在 VRChat 运行时读取最新的 `output_log_*.txt`。
- 支持公开 group instance 与私人 `~private(...)` instance。
- VRChat 关闭后不显示历史世界。
- 世界名称来自本机 log，不依赖登录凭证。
- 可以选择自定义 log 目录。

## 常见问题

### 预览为空白

- 确认 VRChat 正在运行。
- 确认 Avatar 已载入并开启 `Toggle PrismStudio`。
- 执行 `Options → OSC → Reset Config`，然后重置 Avatar。
- 确认 VRCLens 的 `Stabilize` 已关闭。
- 确认 PrismStudio 或 VRChat Native Streaming 正在发布 Spout2。
- 在 PSC 中重新扫描，尝试 `VRCSender1`、`VRCSender2`、`Auto` 或当前 sender 名称。

### 相机键盘或滚轮没有反应

- 必须在预览画面中按住右键。
- 确认 OSC 已启用，Avatar 没有被重置成未 patch 状态。
- 确认 PSC 相机 profile 与实际相机一致。
- 检查 OSC ports `9000/9001` 是否被其他程序占用。

### AI 模型加载失败

- 基础安装包只包含内置 CV。
- 外部 `.onnx`、`.pt`、`.pth`、`.ts` 模型需要对应 runtime。
- 加载失败时程序会回退内置评估器；请检查界面状态与模型格式。

### 世界信息为空

- VRChat 必须正在运行。
- 确认 log 目录指向 `%USERPROFILE%\AppData\LocalLow\VRChat\VRChat`。
- 刚切换世界时请等待最新 log 写入。

### 画面抖动或不稳定

请阅读 PrismStudio 官方 [Frame Stabilize Guide](https://docs.haruna.dev/en/vrcprismstudio/laggy/)。常见设置是 VRChat 60 FPS、PrismStudio 120 FPS，实际值仍需根据电脑与录像流程调整。

### Python／Tkinter 找不到 `init.tcl`

这是本机 Python 的 Tcl/Tk 安装问题，不是 PSC 缺少 Python 包。请修复官方 Python 安装并确认 Tcl/Tk 存在。安装版不需要系统 Python。

## 开发与测试

```powershell
python -m unittest discover -s tests -v
python start.py --headless-self-test
python start.py --config-migration-test
python start.py --smoke-test-seconds 5
```

当前版本使用 42 项自动测试验证相机换算、OSC、Config、世界 log、EXIF／XMP、预览与 UI 交互。

构建 release：

```powershell
python -m pip install -r requirements-dev.txt
.\scripts\build_release.ps1
```

仅构建 onedir／Portable ZIP：

```powershell
.\scripts\build_release.ps1 -SkipInstaller
```

## 项目结构

```text
start.py / start.bat       正式入口
core/camera/               OSC、镜头校准、相机 profile 与控制
core/spout2/               Spout2 receiver 与 Windows OpenGL context
core/photo/                EXIF、XMP 与照片 watcher
core/world/                本机 VRChat 进程与世界 log
core/config/               Config v2、原子写入与 v1 迁移
core/startup/              后台工作与服务状态
ai/                        美学评估与实验性 AI 取景
ui/                        Tk 界面、主题与字体
lang/                      四语言字符串
installer/                 Inno Setup 与安装语言文件
tests/                     自动测试
```

## Contributing／贡献

维护者：

- **湊しずむ**

提交 Issue 或 Pull Request 时，请提供：

- Windows 版本。
- PSC 版本。
- 最近确认的 PrismStudio 版本。
- 使用的相机 gimmick 与 Avatar patch 状态。
- Spout sender 名称与 OSC 设置。
- 完整错误信息与重现步骤。

请勿上传账号密码、Cookie、私人 log 或含敏感信息的照片。修改代码后请运行 42 项测试、headless self-test 与真实 Windows GUI smoke test。

## AI Assistance

本项目的 AI 协作方式集中披露如下：

- **初始框架与功能补全：Gemini**
- **后续 AI 功能开发与代码重构：DeepSeek**
- 所有交付功能均经人工整合与测试。

人工测试不代表程序完全没有错误。AI 辅助代码特别可能出现：

- 虚构或不存在的 API、包、参数与版本。
- 对 Windows、Unity 或 VRChat 行为的错误假设。
- threading、Tkinter callback、race condition 或关闭顺序问题。
- 错误处理、fallback、数据保留与安全疏漏。
- 重复、过度复杂或不一致的实现。
- 测试只覆盖 happy path，忽略真实第三方环境。
- 将实验性 AI 候选构图误认为可靠的摄影判断。

AI coding assistance 与程序内部的“AI 候选构图”是两个不同概念。后续贡献者应通过 code review、42 项测试、真实 VRChat／PrismStudio 环境测试与人工照片检查判断质量，不应把 AI 生成或测试通过视为完整保证。

## License

本项目源代码采用 [Mozilla Public License 2.0](LICENSE)。

Copyright (c) 2026 mcpvplock09.

该授权只适用于本项目自身代码；PrismStudio、VRChat、VRCLens、VirtualLens2、Integral、FlexFishEye、Spout2 与其他第三方组件的名称、资产及授权仍属于各自权利人。

## Special Thanks

- **[haruna](https://github.com/github-harunadev)**：创建 PrismStudio，以及本项目使用的外部实时相机控制、Unity 操作与 UniversalPatcher 底层。
- **[VRCPrismStudio 官方文档](https://docs.haruna.dev/en/vrcprismstudio/)**：提供安装、相机 patch 与 frame stabilization 指南。
- VRChat、Spout2、SpoutGL、NumPy、Pillow、PyInstaller 与 Inno Setup 的开放源码与工具生态。

特别鸣谢不代表任何官方隶属、合作、赞助或背书。

---

<p align="center">
  <a href="README.md">繁體中文</a> |
  <strong>简体中文</strong> |
  <a href="README.ja.md">日本語</a> |
  <a href="README.en.md">English</a>
</p>
