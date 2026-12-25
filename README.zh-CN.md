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
  <img alt="Version" src="https://img.shields.io/badge/version-2.9.0-blue">
  <img alt="License" src="https://img.shields.io/badge/license-MPL--2.0-green">
</p>

> **独立工具声明**
>
> VRChat Prism Studio Controller 是独立的第三方工具，与 VRChat Inc.、任何相机插件作者及 VRCPrismStudio／haruna 没有官方隶属、合作、赞助或背书关系。

VRChat Prism Studio Controller（以下简称 PSC）是 Windows 桌面端的 VRChat 相机控制、Spout2 监看与照片信息工作区。它与 [VRCPrismStudio](https://github.com/github-harunadev/VRCPrismStudio)（以下简称 PrismStudio）配合使用，但不包含、不销售也不重新授权 PrismStudio。

PSC 不会修改或注入 VRChat。相机控制通过 OSC 发送，主画面通过 Spout2 接收；Integral 实时取景器优先通过 Windows Graphics Capture 捕捉 VRChat 窗口，必要时自动回退到 Win32。PrismStudio 与第三方相机 assets 仍是 VRChat／Avatar 端的底层控制与来源。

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
| 想自定义工作区 | 可调整底部 Dock 高度与右下角监看区宽度，程序会记住设置 |
| 想整理照片信息 | 从本机 VRChat log 获取世界信息并写入 EXIF/XMP |
| 想切换界面语言 | 从窗口顶部工具栏即时切换自动、繁体中文、简体中文、日文或英文 |

## 数据流

```mermaid
flowchart LR
    A[已 patch 的 Avatar 相机] --> PS[PrismStudio Unity Project]
    PS -->|实时相机数据| V[VRChat Desktop]
    V <-->|OSC 9000 / 9001| P[PSC]
    V -->|Spout2 相机画面| P
    P -->|预览与操作| U[桌面用户]
    P -->|EXIF / XMP| W[VRChat 照片目录]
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

> PrismStudio、UniversalPatcher、Avatar、Unity 与 OSC 的完整安装及首次设置，请直接参阅 [PrismStudio 官方文档](https://docs.haruna.dev/en/vrcprismstudio/)。README 不重复官方操作教程。

### 显示 Spout2 预览

PrismStudio／第三方相机或 VRChat Native Streaming 必须发布可被 Spout2 接收的画面。PSC 启动后：

1. 在“监看设置”中选择来源，例如 `VRCSender1`、`VRCSender2`、`Auto`、`VRChat` 或 `VL2_Spout`。
2. 点击“扫描／重连”。
3. 看见相机画面后，才表示 Spout2 路径已经接通。

如果使用 VRChat Native 相机，可在 PSC 中点击“开启 VRChat Spout 串流”，向 `/usercamera/Streaming` 发送 OSC 指令，再选择可用来源。

### Integral 取景器＋拍摄结果

> [!WARNING]
> `IntegralCaptureBridge-1.1.0` 已在 Unity 2022.3、NDMF 1.14.1、Modular Avatar 1.17.1 的 synthetic NDMF build 与 `.unitypackage` 导入流程验证通过，尚未在 VRChat 中实机验证 HUD 位置与 `VRCSender1` 结果。使用前请先备份 Unity 项目。

1. 在 ALCOM／VCC 的 User Packages 加入解压后的 `IntegralCaptureBridge-1.1.0.zip`；如果 PSC VPM repository 已发布，也可以直接从 repository 安装。缺少时依赖解析会安装 NDMF `1.14.1+` 与 Modular Avatar `1.17.1+`。手动安装可导入 `IntegralCaptureBridge-1.1.0.unitypackage`，但外部依赖仍需通过 VPM 安装。
2. 使用 PrismStudio 1.17 UniversalPatcher patch Integral。
3. 将 `PSC Integral Capture Bridge.prefab` 拖到 Avatar，保持 **Install bridge** 开启；需要不同 HUD 大小或位置时调整 prefab 内的 `Display Anchor`。
4. 使用 NDMF 正常构建并上传 Avatar。Bridge prefab、marker 与 MA Bone Proxy 不会保留在构建结果中；移除 prefab 或取消 **Install bridge** 即可停用。
5. VRChat 使用窗口化或无边框模式。先在游戏内打开官方相机 Stream Camera，并确认 `VRCSender1` 可用。
6. PSC 选择 Integral，启用“取景器＋拍摄结果”。实时取景器作为主画面，拍摄结果显示在右上小窗；点击小窗或按“交换”可切换。
7. 如果 FOV、窗口比例或 Avatar 配置改变，使用“校准取景器”重新框选 PrismStudio Integral Preview HUD，裁切值会保存。

从 1.0.0 升级时，请移除旧的独立 editor script／重复安装，导入 1.1.0 后再加入 packaged prefab。1.1.0 采用严格 prefab-only：没有 enabled prefab 时不会自动修改 Avatar。

取景器优先使用 Windows Graphics Capture；如果系统捕获服务不可用或初始化失败，会自动回退到 Win32 `PrintWindow`／`BitBlt`。拍摄结果来自 VRChat 官方相机 Spout。PSC 启动结果串流时会关闭官方相机 UI mask，避免 UI layer 的取景器污染结果。

### Ochikage OSC Unity Bridge

`OchikageOscBridge-1.0.0.unitypackage` 是**可选**的 NDMF／Modular Avatar bridge，不是 Ochikage 原生控制的前置条件。

仅在以下情况需要安装：

- 想从 PSC 以数值精确控制阴影方位和仰角，而不只依赖 Ochikage 的右手方向捕获。
- 想使用 XYZ 取景偏移与正交尺度。
- 需要保存、套用和管理包含 bridge 参数的灯光预设。

以下情况不需要安装：

- 只使用 Ochikage 原生的 Enable、Blur、RGBA、Local、Solid 与右手方向。
- 不使用 Ochikage，或只在 VRChat 原生菜单中操作。
- 使用 DecoVision、UMHL 或 LLC；这些插件不需要 Ochikage bridge。

安装与使用：

1. 通过 VPM 安装 NDMF `1.14.1` 以上、低于 `2.0`，以及 Modular Avatar `1.17.1` 以上、低于 `2.0`。
2. 安装 Ochikage `1.3.x`，并把 `OchikageMA` prefab 放到 Avatar 下。
3. 通过 `Assets → Import Package → Custom Package` 导入 `OchikageOscBridge-1.0.0.unitypackage`。
4. 把 `PSC Ochikage OSC Bridge.prefab` 放到 Avatar 根对象下，保留 `Install bridge`。
5. 使用 NDMF 正常构建并上传 Avatar。
6. 如果 VRChat 没有出现新参数，先执行 `Options → OSC → Reset Config`，再在 PSC 的 Ochikage OSC 插件点击 `Redetect`。

Bridge 会新增六个仅本机、不同步网络的标准化 float：Azimuth `-180°..180°`、Elevation `-90°..90°`、OffsetX／Y／Z `-100..100 cm`、Scale 正交尺寸 `2..50`。

安装 bridge 后，PSC 会隐藏 Ochikage 原生右手方向按钮。要退出，取消 `Install bridge` 或移除 prefab，然后重新构建／上传 Avatar。Bridge 不会改写来源 Ochikage prefab、材质或 Animator Controller，也不会打包 Ochikage 资产。

> Unity 2022.3 的 synthetic NDMF 与 `.unitypackage` import 验证已通过；Ochikage bridge 尚未在 VRChat 实机验证。使用前请备份 Unity 项目。

## 安装 PSC

### 安装包：推荐给普通用户

1. 前往 [GitHub Releases](https://github.com/mcpvplock09/VRChatPrismStudioController/releases)。
2. 下载 `VRChatPrismStudioController-2.9.0-Setup.exe`。
3. 运行安装程序。
4. 按需勾选桌面快捷方式，完成安装。

安装特性：

- 安装到 `%LOCALAPPDATA%\Programs\VRChatPrismStudioController`。
- 不需要管理员权限。
- 不需要安装 Python。
- 不创建或安装 AI 模型目录。
- `config.json` 在第一次启动时创建。
- 升级时保留 `config.json` 与 `plugin-data/`，并移除旧版 `model/` 目录。
- 卸载默认保留用户设置、插件收藏和模型；只有交互式卸载中明确选择 `Yes` 才会删除。

> 当前发行文件没有代码签名，Windows SmartScreen 可能显示“未知发布者”。请确认文件来自本项目的 GitHub Releases。

### Portable ZIP

1. 下载 `VRChatPrismStudioController-portable-2.9.0.zip`。
2. **完整解压**到本机文件夹。
3. 运行 `VRChatPrismStudioController.exe`。

不要在 ZIP 预览窗口中直接运行 exe。

### 从源码启动

只有开发或修改代码时，才需要此流程。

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
python -m pip install numpy==2.2.6 Pillow==11.3.0 SpoutGL==0.1.1 wgc-python==2.1.1
```

5. 启动：

```powershell
python start.py
```

也可以双击 `start.bat`。旧的 `python vrc_psc.py` 入口已经移除。

`requirements.txt` 提供兼容版本范围；上面的版本是本次实际验证版本。

## 版本与依赖

最后人工验证日期：**2026-12-15**。

| 项目 | 版本 | 用途 |
| --- | --- | --- |
| PSC | `2.9.0` | 本项目版本 |
| Windows | 10 Pro 24H2 build `26100.4770`、AMD64 | 实测系统 |
| VRChat | Steam 最新正式版 | 自动更新，不固定 build |
| PrismStudio | 官方最新正式版 | 不固定版本，请阅读官方 release notes |
| Python | `3.10.6` x64 | 仅源码模式 |
| Tcl/Tk | `8.6.12` | Tkinter 界面 |
| NumPy | `2.2.6` | 图像与数值计算 |
| Pillow | `11.3.0` | 图像与 metadata |
| SpoutGL | `0.1.1` | Spout2 接收 |
| wgc-python | `2.1.1` | Windows Graphics Capture |
| PyInstaller | `6.22.3` | release build |
| Inno Setup | `6.7.3` | Windows installer build |

## 版本更新记录

### 2.9.0 — 2026-12-25

- 新增实验性 ToneLoom OSC v0.4.0 插件，直接控制 ToneLoom 1.3.00 的受光、调色、逆光、轮廓光、阴影、方向与 AudioLink 强度，不需要 Unity bridge。未压缩控制值使用原生参数；4-bit、5-bit 或循环同步的压缩模式会自动发送到对应的 `…/Raw` 入口，且不发送 ToneLoom 内部同步位。
- ToneLoom 提供常驻方向预览区（整体方向球与垂直／水平控制条）、逆光／轮廓光色相彩度色板、PCS 默认值重置，以及支持新建、应用、改名、复制、删除、排序、导入与导出的收藏库。
- ToneLoom 尚未在真实上传的 VRChat Avatar 上完成本机与远端同步验证，使用时应视为实验功能。
- 自动测试扩展至 299 项，并新增公开 Release 的插件排除检查，确保仅限本机的私人插件不会进入程序包或 Portable ZIP。

### 2.8.0 — 2026-12-15

- VirtualLens2 高分辨率拍摄加入曝光包围：标准 `-1/0/+1 EV`、高反差 `-2/0/+2 EV`、五张细致包围，以及每次 1/3 EV、范围 `-3..+3 EV` 的自定义组合。
- 包围以当前曝光为基准，完成、超时、取消或关闭程序时恢复原始分辨率与原始 OSC 曝光值；每张照片的计划曝光与实际图像尺寸会冻结到 metadata。
- Photo watcher 会等待文件完整且可解码后再写入 metadata，并忽略错误尺寸、过期文件与尚未完成的照片。
- LLC Shader Controller 更新至 v2.1.0，背光与边缘光色彩组新增 HSV 色板、HDR 强度与透明度控制。
- 自动测试扩展至 276 项，覆盖曝光包围、baseline 还原、拍摄竞态、完整文件检查与 LLC 色彩组。

### 2.7.1 — 2026-12-03

- 修正 packaged EXE smoke 后 `plugin-data/`、`config.json` 或 `vrcpsc.log` 可能被包含进 Portable ZIP 的打包顺序问题。
- 公开压缩包创建前会再次移除 runtime 用户数据，避免插件状态或 Avatar ID 进入下载文件。

### 2.7.0 — 2026-12-03

- VirtualLens2 新增 4K／8K 高分辨率拍摄菜单；切换分辨率后等待 750 ms，再触发 VRChat 官方相机拍摄。
- 高分辨率拍摄在成功收到照片、15 秒超时、取消或关闭程序时自动恢复 1080p。
- 高分辨率菜单仅对 VirtualLens2 profile 显示，并记住上次选择的 4K／8K 偏好。
- 修正照片 watcher 只依赖根目录 mtime 缓存，导致已有月份子文件夹内新照片无法被发现的问题。
- 自动测试扩展至 261 项，覆盖高分辨率流程、计时器、取消、相机限制与子文件夹照片检测。

### 2.6.0 — 2026-11-22

- 新增 ShadowField OSC v1.0.0，直接控制 ShadowField 1.2.2 的方向偏移、阴影、AO、曝光、泛光、体积效果、网点、显示模式与完整收藏，不需要额外 Unity bridge。
- Integral Capture Bridge 升级至 v1.1.0，改为可移除的 Modular Avatar prefab＋MA Bone Proxy；NDMF build 后不保留 bridge prefab、marker 或 runtime component。
- Integral bridge 已在 Unity 2022.3、NDMF 1.14.1、Modular Avatar 1.17.1 完成 synthetic build 与 `.unitypackage` import 验证；VRChat 实机的 HUD 位置与 `VRCSender1` 隔离仍待验证。
- 加入 Integral bridge 的 Unity compile／package import 验证脚本与干净 package 构建；自动测试扩展至 254 项。

### 2.5.0 — 2026-11-19

- LLC Shader Controller 更新至 v2.0.1，使用 LLC 2.12.2 静态目录，涵盖照明、色彩、方向、lilToon、Poiyomi 与 79 项可控参数。
- LLC 新增展开／压缩 OSC 能力检测、每 Avatar 能力缓存与重新检测、Shader 能力诊断及可跨 Shader 套用的灯光预设。
- 新增 Ochikage OSC v1.0.2 与可选 Unity bridge，提供原生阴影控制、精确方位／仰角、XYZ 取景、尺度、HSVA、收藏与每个 Avatar 的本机状态。
- 插件 runtime 改为隔离加载与契约探测，四语言资源由各插件独立提供，损坏的插件或 locale 不再影响其他插件。
- Release 构建加入 source／packaged smoke、插件 locale 打包检查和两个 Unity bridge 包；自动测试扩展至 226 项。

### 2.4.0 — 2026-11-18

- 新增 LLC Shader Controller v1.0.0，提供 13 项 LLC 直接控制与灯光预设。
- UMHL LightingEnhancer 更新至 v1.3.0，新增光源／轮廓光／预设三页、固定方向天穹与窄版排列。
- UMHL 与 LLC 的水平方向控制改为 0–100% 循环。
- 改善插件与设置页的响应式滚动和主题，并将自动测试扩展至 143 项。

### 2.3.0 — 2026-11-18

- 重构预览 worker、相机输入与 presenter，恢复稳定的 Spout2 接收路径、批量 OSC 发送，并将预览稳定在约 30 FPS。
- 移除已退役的 AI 候选构图、模型加载、评分时间线与相关设置；Config 升级至 schema v5，并清理旧版 AI 设置。
- 将语言与主题切换移至全局工具栏，新增可调宽的“监看／VRChat”右下工作区，并改善滚动框架与滚动条主题。
- 新增 UMHL LightingEnhancer v1.2.2，提供 20 项 OSC 控制、HSV 色板、半球天穹太阳方向预览、角度滑杆与收藏库。
- 自动测试扩展至 121 项，覆盖新插件 manifest、OSC、收藏、色彩、方向换算与 UI 契约。

### 2.2.0 — 2026-11-16

- 相机控制改为可独立加载的 adapter，VRCLens、VirtualLens2、Integral、FlexFishEye 与 VRChat Native 可分别保存兼容的专属设置。
- 新增 Integral 实时取景器＋拍摄结果双画面、PiP 交换、可保存的取景器校准，以及 Windows Graphics Capture 失败时自动回退到 Win32。
- 新增内置插件工作区与 DecoVision v1.3.5b，提供 65 项 OSC 控制及可搜索、排序、导入与导出的收藏库。
- 新增相机参数、监看／VRChat、插件三个标签页，并改善响应式布局、滚动、主题与控件交互。
- Config 升级至 schema v4，支持 v1–v3 迁移、相机 adapter 设置与插件工作区状态。
- Release 构建加入 `wgc-python`、Tcl/Tk runtime 修正，以及 `IntegralCaptureBridge-1.0.0` 的 ZIP／Unity 包产物。
- `IntegralCaptureBridge-1.0.0` 尚未在 Unity Editor 或 VRChat 实机测试，目前仅进行包结构、metadata 与自动测试验证。

### 2.0.0 — 2026-11-14

- 完成相机、Spout2、照片 metadata、世界追踪、AI、UI、Config 与多语言的模块化重构。
- 新增繁中、简中、日文与英文文档，以及 MPL-2.0、渐进式 UI 加载、免管理员安装程序、Portable ZIP 与 SHA256 校验值。
- 移除运行流程对 VRChat 登录凭据与 API 的依赖。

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

### VirtualLens2 高分辨率拍摄

VirtualLens2 profile 会显示 4K／8K 拍摄菜单。选择后，PSC 会：

1. 临时切换 VirtualLens2 分辨率。
2. 等待 750 ms，让新分辨率完成应用。
3. 触发 VRChat 官方相机拍摄。
4. 等待新照片，并在成功、15 秒超时、取消或关闭程序时恢复 1080p。

拍摄期间普通与高分辨率拍摄按钮会暂时禁用。其他相机 profile 不显示此菜单。

高分辨率面板也提供曝光包围：

- 标准：`-1 / 0 / +1 EV`
- 高反差：`-2 / 0 / +2 EV`
- 细致：`-2 / -1 / 0 / +1 / +2 EV`
- 自定义：至少两个不重复偏移，使用 1/3 EV 步进，范围 `-3..+3 EV`

包围会先拍摄当前零偏移曝光，再拍摄其余偏移。PSC 会冻结每张照片的计划曝光与实际尺寸，只接受符合目标分辨率且已完整写入的文件。

### 对焦框

- VirtualLens2 的 Point AF 对焦框会在点击后持续显示。
- Manual Focus 也可以从预览点击设置焦点。
- 切换到 Face Detection 或 Selfie AF 时，不显示可点击的 Point AF 对焦框。

### 工作区调整

- 拖曳预览与底部 Dock 之间的 sash 可调整 Dock 高度。
- 左下工作区采用 Master-Detail：主列表提供“相机参数”与“插件”，右侧显示当前选中内容。
- “监看／VRChat”是右下角的独立工作区，可拖曳分隔线调整宽度。
- 右侧控制区优先上下排列；垂直空间不足时，监看与 VRChat 控制卡会自动并排。
- 窗口顶部工具栏可直接切换界面语言与主题。
- “插件类”使用单排可滚动插件列表；目前内置 DecoVision v1.3.5b、UMHL LightingEnhancer v1.3.0、LLC Shader Controller v2.1.0、Ochikage OSC v1.0.2、ShadowField OSC v1.0.0 与实验性 ToneLoom OSC v0.4.0。
- DecoVision 提供滤镜控制与收藏库；收藏可保存、命名、应用、搜索、排序、导入与导出。
- DecoVision 直接使用 Avatar 已生成的 OSC 参数，不需要安装任何 Unity 组件。
- UMHL LightingEnhancer v1.3.0 改用光源／轮廓光／预设三页与 LLC 式固定天穹，太阳光束整合到光源页，20 项 OSC 控制保持不变。
- LLC Shader Controller v2.1.0 依据 LLC 2.12.2 静态目录控制已生成的光源、Kelvin 色温、方向与 Shader 进阶功能；背光与边缘光提供 HSV 色板、HDR 强度与透明度，并在 Avatar 变更时复用能力缓存。
- Ochikage OSC 控制 Ochikage 1.3.x 的启用、模糊、RGBA、Local、Solid 与右手定方向；可选 `OchikageOscBridge-1.0.0.unitypackage` 增加方位角、仰角、XYZ 取景与尺寸。安装与使用条件见上方“Ochikage OSC Unity Bridge”。
- 未安装 Ochikage 桥接时仍可使用原生 OSC 控制；导入桥接后把 `PSC Ochikage OSC Bridge.prefab` 放到 Avatar 下并保留 `Install bridge`，取消勾选或移除则不安装。不会改写或打包 Ochikage 原始资产。
- ShadowField OSC 使用 ShadowField 1.2.2 已公开的 `ShF_*` 参数；内置风格预设保留同步／本机／相机模式，收藏则保存完整支持状态。
- ToneLoom OSC v0.4.0（实验功能）无需 Unity bridge，直接控制 ToneLoom 1.3.00 的原生受光、调色、逆光、轮廓光、阴影、方向与 AudioLink 强度。未压缩控制值使用原生参数；4-bit、5-bit 或循环同步的压缩模式会自动发送到对应的 `…/Raw` 入口，且不发送 ToneLoom 的内部同步位。
- ToneLoom 的光源方向使用常驻预览区，包含整体方向球与垂直／水平控制条；操作其他效果不会重置它。首次操作方向时会在同一个 OSC bundle 内开启 ToneLoom 所需的方向闸门。逆光与轮廓光使用色相／彩度色板，并依 ToneLoom 原生曲线换算坐标。
- ToneLoom 提供 PCS 默认值重置，以及支持新建、应用、改名、复制、删除、排序、导入与导出的收藏库。此插件属于实验功能，尚未在真实上传的 VRChat Avatar 上完成本机与远端同步验证。
- UMHL、LLC 与 Ochikage 的方向天穹使用固定左侧预览；UMHL 与 LLC 的水平控制以 0–100% 循环，窄版则自动改为上下排列。
- 设置会在允许范围内保存并在下次启动时恢复。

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

当前版本使用 299 项自动测试验证相机换算、OSC、Config、插件、收藏、世界 log、EXIF／XMP、预览与 UI 交互。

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
core/camera/adapters/      VRCLens、VirtualLens2、Integral、FlexFishEye、Native 独立模块
core/capture/              VRChat 窗口捕捉与 normalized crop
core/spout2/               Spout2 receiver 与 Windows OpenGL context
core/photo/                EXIF、XMP 与照片 watcher
core/world/                本机 VRChat 进程与世界 log
core/config/               Config v5、原子写入与旧版迁移
core/startup/              后台工作与服务状态
ui/                        Tk 界面、主题与字体
plugins/                   可自动发现的内置插件（DecoVision、UMHL、LLC Shader、Ochikage、ShadowField 与实验性 ToneLoom）
lang/                      四语言字符串
installer/                 Inno Setup 与安装语言文件
tests/                     自动测试
unity/IntegralCaptureBridge  Integral Preview HUD 的 MA prefab＋NDMF build 包
unity/OchikageOscBridge     Ochikage 的可选 NDMF／Modular Avatar OSC bridge
```

### 相机 Adapter 设置扩展

焦距、光圈、校准范围、灵敏度与姿态控制固定在共用区。VirtualLens2、Integral 等相机通过 adapter 的 `settings_schema()` 声明专属字段，并用 `read_setting()`／`write_setting()` 管理值和 OSC。专属设置保存在 `camera.adapters.<profile>`，切换相机后会各自恢复。未提供 schema 的相机会显示 fallback；新增相机需加入 enum、OSC adapter、schema 与 `ADAPTER_SPECS` loader，不必修改 Camera Dock。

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

请勿上传账号密码、Cookie、私人 log 或含敏感信息的照片。修改代码后请运行 299 项测试、headless self-test 与真实 Windows GUI smoke test。

## AI Assistance

本项目的 AI 协作方式集中披露如下：

- **初始框架与功能补全：Gemini**
- **后续代码重构：DeepSeek**
- 除明确标示未完成 VRChat 实机验证的 `IntegralCaptureBridge`、`OchikageOscBridge` 与实验性 ToneLoom OSC 外，交付功能均经人工整合与自动测试。
- 当前应用程序不包含 AI 取景、模型加载或 AI 控制栏。

人工测试不代表程序完全没有错误。AI 辅助代码特别可能出现：

- 虚构或不存在的 API、包、参数与版本。
- 对 Windows、Unity 或 VRChat 行为的错误假设。
- threading、Tkinter callback、race condition 或关闭顺序问题。
- 错误处理、fallback、数据保留与安全疏漏。
- 重复、过度复杂或不一致的实现。
- 测试只覆盖 happy path，忽略真实第三方环境。

后续贡献者应通过 code review、299 项测试、真实 VRChat／PrismStudio 环境测试与人工照片检查判断质量，不应把 AI 生成或测试通过视为完整保证。

## License

本项目源代码采用 [Mozilla Public License 2.0](LICENSE)。

Copyright (c) 2026 mcpvplock09.

该授权只适用于本项目自身代码；PrismStudio、VRChat、VRCLens、VirtualLens2、Integral、FlexFishEye、Spout2 与其他第三方组件的名称、资产及授权仍属于各自权利人。

## Special Thanks

- **[haruna](https://github.com/github-harunadev)**：创建 PrismStudio，以及本项目使用的外部实时相机控制、Unity 操作与 UniversalPatcher 底层。
- **[wgc-python](https://github.com/XuanChenStar/wgc_python)**：Windows Graphics Capture 窗口捕捉。
- VRChat、Spout2、SpoutGL、NumPy、Pillow、PyInstaller 与 Inno Setup 的开源和工具生态。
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
