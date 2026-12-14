# bb10-volte — 让 Q10、Q20、Passport、P’9983 用上 VoLTE

**中文** · [English](README.en.md) · [多语言贡献 / Translating](TRANSLATING.md)

**macOS 版已封版更新到 v0.5.0-r66（2026-12-09），后续不定期更新：**与 Windows r66 使用同一套桌面功能，通用 DMG 已完成 Developer ID 签名、公证并附票。封板期间的 r43 包继续保留下载。项目默认维护手机版与 Windows 版。

**桌面 r67 · 手机版 0.2.10.0。** Q10、Q20、Passport、P’9983 可一键尝试大陆三网，并支持海外非 `460` 运营商离线参考库（Apache-2.0 Schema 2，297 项）与自定义试验参数。海外试验默认保留原厂多模网络设置（可选勾选强制纯 LTE），大陆 `460` 行为不变。界面会标明尚未实测的运营商。

机主说三网通过：SQC100-1、P’9983 SQK100-1。SQK100-2 还没测。SQW100-2 身份没核实。仍要 Root、系统 10.3.3.3216、对得上的原生文件，以及能恢复的备份。

[适配表](docs/COMPATIBILITY.md) · [本版说明](docs/RELEASE-r67.md)

本版包含[开机持续等网、同卡安全重试与可选手动选网辅助](docs/NETWORK-RESILIENCE.md)。新行为尚待对应版本的真机验收。

## 这版改了什么

- 修复跨重启清理与诊断（Issue #10）：`reconcile()` 与空闲 `disable` 在无活跃日志且相关状态空闲时自动回收孤立空壳 `/pps/volte_probe`；`public_status()`、`probe()`、桌面状态栏、手机端与反馈包导出 `ims_override_present` / `probe_override_present` 并明确指出 `existing_ims_override` 阻断路径；纳入 `r66` / `0.2.9.0` 升级指纹。
- 新增 Windows USB 连接重复 IP / 路由 / ARP 预检（Issue #12）：识别多个网卡重复绑定 `169.254.0.2`、路由指向异常或 `Unreachable` ARP 状态，并在连接诊断与设置向导中给出清理重复 IP 并重启电脑的提示（无需重刷手机）。

- 统一 OctoLab（`octoooo.com`）官方「Brand01 · 墨赭」应用图标、Windows 桌面端界面配色与官网全站配色，同步更新手机原生 BAR 至 `0.2.7.0` 及配套通话录音至 `v0.1.0-r2`（`device/` 设备引擎与 `r64` 完全一致）。
- 海外非 `460` 运营商试验默认保留原厂多模制式（不再无条件调用 `ensure_lte_mode()` 强制锁定纯 LTE），并自动释放先前遗留的 `LTE-only` 锁定状态，避免海外/Verizon 系基带在多模切换或 CSFB 场景下失网；同时支持在桌面端高级页、手机端海外配置页与命令行中按需勾选 `lte_only`（默认关闭）。
- 中国大陆 `460-*` 运营商的现有网络管理与纯 LTE 保护逻辑保持完全不变。
- 将 `r60`–`r63` / 手机版 `0.2.5.0` 载荷指纹纳入 `PREVIOUS_PAYLOADS`，支持直接原地升级至 `r64` / `0.2.6.0` 并保留原始 4 份原厂备份。
- 中国大陆号码在归属 LTE 上仍只有紧急服务时，桌面修订 66 会先配置 IMS 并启动注册，不再停在“等待正常 LTE 数据”；只有 SIM 为 `460`、无线在 LTE 且服务小区属于同一运营商时才走这条路径，紧急位仍不计为已接通。
- macOS 封版更新到 r66（与 Windows 同源，签名、公证并附票，后续不定期更新）。本版没有新的通话、短信或数据验收。

## 怎么用

- 没 Root：用 Windows 或 Mac。刷机会清空手机，先备份。
- 有 Root：装手机版，在手机里检查、备份、开启。之后不用连电脑。
- 应用让你重启再重启。换卡先关机。Passport 进出电信时，按提示再重启一次。
- 连电脑要开开发模式。只用手机要有 Root。认不到手机，先换能传数据的线。

## 重启后应用消失、开机亮蓝灯

少数 BB10 手机正常重启后会丢失应用或数据，并出现蓝色通知灯；这是手机系统/数据分区的历史问题，不是 VoLTE 激活造成的。历史修复工具、校验值和两台 Q10 的实测记录整理在 [bb10-blue-led-recovery](https://github.com/Octo-o-o-o/bb10-blue-led-recovery)。修复后请自己新建测试文件并正常重启确认，不能只凭工具提示“Fixed”就认为已经通过。

## 已刷 Android 11 的黑莓 Passport（及高通 32 位 Android 11 平台）

本仓库（`bb10-volte`）仅针对原装 **BlackBerry 10（OS 10.3.3.3216 / QNX）** 系统（SSH/BAR 安装器 + `/radio/bin/ims_rrm` 运行时）。如果你的黑莓 Passport 已刷入 **Android 11（LineageOS 18.1）**，架构、传输通道和用户态 IMS 栈均完全不同，请使用独立发布的高通 32 位 Android 11 原生 VoLTE/IMS 通话栈姊妹项目（首个已验证设备 Profile 即为 Passport `wolverine`）：

- 项目官网与直接下载：[qcom32-volte.octoooo.com](https://qcom32-volte.octoooo.com/)
- GitHub 开源仓库：[Octo-o-o-o/qcom32-volte](https://github.com/Octo-o-o-o/qcom32-volte)

## 配套工具：BB10 纯离线通话录音（`bb10-call-recorder`）

需要为已 Root 的 BlackBerry 10 手机开启自动通话录音时，可安装独立开源的配套应用 **[BB10 通话录音（bb10-call-recorder）](https://github.com/Octo-o-o-o/bb10-call-recorder)**（零联网权限、保存为 BB10 原生可直接播放的 `16 kHz` WAV，提供手机端 `.bar` 与自动复用本机配对的 Windows 一键助手）：

- 官网下载区直达：[bb10-volte.octoooo.com/#recorder](https://bb10-volte.octoooo.com/#recorder)
- GitHub 开源仓库：[Octo-o-o-o/bb10-call-recorder](https://github.com/Octo-o-o-o/bb10-call-recorder)

## 下载

| 电脑 | 系统要求 |
| --- | --- |
| Windows | **Windows 10 / Windows 11，64 位（x64）** |
| Mac · Apple 芯片 | **macOS 11 Big Sur 或更新版本** |
| Mac · Intel | **macOS 10.15 Catalina 或更新版本** |

**不支持 Windows 7、Windows 8 / 8.1 或 32 位 Windows。** Mac 通用 DMG 包含 Apple 芯片与 Intel 两种架构；**首次 Root 准备另需 macOS 14 或更新版本**。

Windows 11 和 Apple 芯片试过启动。Windows 10 和 Intel 还没试。详见 [Windows 版说明](docs/WINDOWS-EXE.md)和 [Mac 版说明](docs/MACOS.md)。

反复准备或失败后磁盘占用较大时，见[保存位置与手动清理说明](docs/DISK-CLEANUP.md)。r43 已包含缓存复用与构建残留清理修复。

Windows 打开、切页和拖动窗口卡顿的[绘制修复与对照结果](docs/WINDOWS-UI-PERFORMANCE.md)已包含在下方当前 Windows 下载中。

打不开 GitHub 时，用官网的 Cloudflare R2。两边是同一份文件，运行前对一下 SHA-256。

| 文件 | R2 直接下载 | GitHub 备用 |
| --- | --- | --- |
| Windows x64 EXE | [下载](https://bb10-downloads.octoooo.com/v0.5.0-r67/bb10-volte-0.5.0-r67-windows-x64.exe) | [下载](https://github.com/Octo-o-o-o/bb10-volte/releases/download/v0.5.0-r67/bb10-volte-0.5.0-r67-windows-x64.exe) |
| macOS universal DMG | [下载](https://bb10-downloads.octoooo.com/v0.5.0-r66/bb10-volte-0.5.0-r66-macos-universal.dmg) | [下载](https://github.com/Octo-o-o-o/bb10-volte/releases/download/v0.5.0-r66/bb10-volte-0.5.0-r66-macos-universal.dmg) |
| 完整源码 ZIP（含官网源码） | [下载](https://bb10-downloads.octoooo.com/v0.5.0-r67/bb10-volte-0.5.0-r67-experimental.zip) | [下载](https://github.com/Octo-o-o-o/bb10-volte/releases/download/v0.5.0-r67/bb10-volte-0.5.0-r67-experimental.zip) |
| SHA-256 校验码 | [查看](https://bb10-downloads.octoooo.com/v0.5.0-r67/SHA256SUMS.txt) | [查看](https://github.com/Octo-o-o-o/bb10-volte/releases/download/v0.5.0-r67/SHA256SUMS.txt) |

EXE / DMG 均内置 Python 和 Tk；Windows 同时内置 SSH/SCP，Mac 使用系统 SSH/SCP。Windows EXE 尚无 Authenticode 发布者签名。Mac 应用及 DMG 使用 Developer ID 签名、公证并附票；Intel 只核对包内架构，未在 Intel 实机运行。r14 已增加 Mac／Q20 首次 Root，以及 Q20／联通与 Passport／移动短信和短时双向通话实测。

## Windows 界面

`0.5.0-r14` 已增加[低版本 OS 升级与型号匹配](docs/FIRMWARE-UPGRADE.md)、手机授权命令前置检查及配套操作说明。升级会清空手机数据，须单独确认；旧系统真机升级闭环尚待验收。上述下载已包含这些新增流程。

![Windows 版三网自动适配界面](website/src/assets/windows-setup.jpg)

真实程序界面，使用脱敏演示状态截图；它展示安装、重启后重新检查和完成入口，不作为实机测试证据。Windows 和 Mac 使用同一套自动适配流程。

## 快速开始

下面是电脑上的安装步骤。手机已经 Root 时，直接装手机版。

### 在电脑上安装

1. 先确认手机准确型号、系统、已开通 VoLTE 的有效 USIM（无 ISIM）、Root SSH 与可信连接材料。**自动适配安装不等于首次 Root。**
2. 打开 Windows EXE 或将 Mac 应用拖入“应用程序”后启动。USB 连接并解锁一台手机，进入“三网自动适配”。
3. 核对当前设备，点击“备份并安装自动适配”。程序保存、下载校验原始配置，再安装、回读和启用。
4. 按手机电源菜单正常重启，解锁后等待约 3–5 分钟，点击“已重启，重新检查”。Passport 如提示还需一次正常重启，按原因说明完成。只有本次开机的 SIM、原生 IMS 注册和 LTE 均确认后才显示成功。
5. 拔掉 USB，用系统拨号器呼出、呼入，各等**接通后的屏幕计时达到 00:35**，核对双向声音、全程 LTE、运营商与自己的号码。
6. 以后正常关机换卡，再开机自动适配。Passport 切入或离开电信时，先等约 5 分钟，再正常重启一次。热插卡不在已验收流程内。

升级已识别旧载荷时，先停止并恢复旧设置、正常重启清除旧组件，再安装启用新版并正常重启。保留原始备份和升级回执。未知文件、备份缺失、通话中或独立设置冲突会阻止写入。完整说明见[三网自动适配](docs/AUTO-CARRIERS.md)。

### 首次 Root 与连接

已 Root 且有可信 SSH 的手机无需重新刷机。`0.5.0-r14` 已接入 Q10、Classic（Q20）、Passport（Q30）的自动 Root 准备和分阶段刷写。请按准确硬件型号选择对应固件；首次刷写会清空数据。Windows 三款固件的离线构建与校验已通过。r14 已完成 Windows／Passport SQW100-4 与 Apple 芯片 Mac／Q20 SQC100-2 的首次 Root、新密钥 UID 0、首次安装及正常菜单重启自动启动；原生阶段使用验收入口执行，完整 GUI 首次使用、Q10 首刷及 Intel USB 刷写尚未验收。准备至少 15 GB 空间。导入后点击“自动准备 Root 镜像”，完成后再确认刷写，见[首次使用](docs/FIRST-RUN.md)。

固件浏览器下载支持[极空间](https://t3.znas.cn/9jkbxczhAK4)及应用内百度网盘备用入口；下载后按机型校验导入，分享有效期以网页为准。它们与本页的 EXE/DMG 下载不同。见[首次使用](docs/FIRST-RUN.md)、[Mac 指南](docs/MACOS.md)和[连接说明](docs/GUI.md)。

### 源码运行与构建

```powershell
git clone https://github.com/Octo-o-o-o/bb10-volte.git
cd bb10-volte
python tools/check_release.py --check-git
python tools/gui.py
```

源码运行需要 Python 3.14（含 Tk）；完整 Root 准备使用该版本的 Zstandard 支持。原厂 `/radio/bin/ims_rrm` 不被覆盖，安装使用经过校验的独立副本；原生文件不匹配会停止。固定材料、上游来源与许可证见 [sources.json](materials/sources.json)及 [NOTICE](NOTICE.md)。

### 内置 AI 助手 Skill（支持各家 AI 直接识别机型并操作）

仓库内置标准 Agent Skill [`.agents/skills/bb10-volte/SKILL.md`](.agents/skills/bb10-volte/SKILL.md) 与无界面结构化 JSON 入口 [`tools/ai_skill.py`](tools/ai_skill.py)。使用 Antigravity、Codex、Claude Code、Cursor 等 AI 编程助手打开本仓库（或通过 `npx skills add Octo-o-o-o/bb10-volte` 安装 Skill）即可让 AI 自动完成 **16 个 BB10 硬件后缀**（`SQN100-1..5`、`SQC100-1..5`、`SQW100-1..4`、`SQK100-1..2`）的只读机型/OS/Root/SIM 识别、电脑配对、手机版 BAR 安装、三网 VoLTE 备份激活/状态检查/回滚，以及经人工确认后的 3216 升级与首次 Root 准备：

```powershell
python tools/ai_skill.py detect
python tools/ai_skill.py models --variant SQC100-1
```

软件测试、冻结包自检、签名公证与真实手机通话分开验收。源码发布使用显式文件清单和敏感信息扫描；私钥、原始通信日志、号码与设备标识不在公开资料中。官网源码与测试见 [website/README](website/README.md)。

[Windows 打包](docs/WINDOWS-EXE.md) · [macOS 打包](docs/MACOS.md) · [源码构建](docs/BUILD.md) · [统一流程](docs/AUTO-CARRIERS.md) · [贡献说明](CONTRIBUTING.md) · [非商业许可 / 商用需授权](LICENSE)

历史单运营商适配、社区证据和旧版限制保留在各文档与更新日志，不能用来替代上面的当前统一流程范围。欢迎在 [Issues](https://github.com/Octo-o-o-o/bb10-volte/issues) 提交准确机型和脱敏结果；不要上传私钥、private 目录或原始号码日志。

## 许可协议与支持

本项目采用 **[PolyForm Noncommercial License 1.0.0](LICENSE)（个人非商业免费 + 商业付费双轨授权）**：个人自用、折腾研究、爱好者之间免费交流修改及教育/公益非商业用途**完全免费**；任何商业用途（包括但不限于**付费代刷/代安装/代激活服务、预装或捆绑本软件出售手机设备、打包或变相售卖**）均被禁止，须事先联系 `octoooo@octoooo.com` 获取付费商业授权。

安装并确认注册后，完成页提供中英文“分享给好友”、GitHub Star 和可选咖啡打赏。分享只复制文案与官网链接，由你自行发送；支付宝、微信均支持 ¥9.90 / ¥19.90 / ¥29.90 / 自定义金额。个人非商业使用无需付费或打赏；自愿咖啡打赏仅代表个人心意支持，**不构成商业授权**。详情见[完成与支持](docs/SUPPORT.md)。

源码公开包只包含程序、脱敏材料及明确的公共资源；不包含 SSH 私钥、原始设备日志、个人号码、原始收款截图或原厂固件。公开收款码使用 OctoLab 图标，保留原付款去向；扫码后请在支付应用中核对收款人和金额。

<sub>[项目官网](https://bb10-volte.octoooo.com/) · [OctoLab 出品](https://octoooo.com/) · [联系开发者](mailto:octoooo@octoooo.com)</sub>
