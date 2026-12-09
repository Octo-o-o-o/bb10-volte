# r66

中国大陆号码在归属 LTE 上仍只有紧急服务时，桌面修订 66 会先配置 IMS 并启动注册，不再停在“等待正常 LTE 数据”。安装前的兼容性检查仍然把紧急位视为未就绪。

- 只有 SIM 是 460，无线在 LTE，并且服务小区已经确认属于同一运营商时才走这条路径。驻留在另一家运营商时会提示，并在扫描模式为自动、手机空闲时尝试选回归属网一次。
- 大陆配置写入 IMS / VoLTE 开关。联通 ims 承载使用 `ProtectRouting=false`。联通运营商 XML 里若有一行 `AllowVoLteProvisioning` disabled，会改成 enabled，并在恢复时写回。
- 紧急服务还在时，即使 IMS 返回 `200 OK`，界面也不显示为已接通。
- 不修改 `ims_rrm` 的 `isRouteable` 判断，也不冻结 `wireless_manager`。

手机版是 0.2.9.0，和桌面 r66 使用同一套设备侧修复。可以用新的桌面程序、手机应用或工具箱安装；安装后用电源菜单正常重启。不要再用 r65 或手机版 0.2.8.0 覆盖。

## macOS 通用版（2026-12-09 补充）

`r66` 提供 macOS 通用 DMG（Apple 芯片与 Intel），由同一份源码在 MacBook Pro（macOS 27.3、Xcode 27.2）构建。macOS 此后不定期更新，项目默认维护手机版与 Windows 版：

- 文件为 `bb10-volte-0.5.0-r66-macos-universal.dmg` 及同名 `.dmg.sha256`，Developer ID `Yixiao Wang (5CS6HUB4P2)` 签名、Apple 公证并附票。
- 构建时从挂载后的 DMG 内应用执行离线沙盒自检并通过；构建机 Gatekeeper 原本关闭且未改动，因此 `spctl` 结果不作为强制拦截验收。
- 为适配 macOS／Tk 9 字体与较长的英文文案，“三网自动适配”窗口会按内容需要增高，避免详情框被压缩；这是打包自检在 Mac 上暴露并修复的问题。
- 本轮没有连接或修改手机，没有新增 Mac 实机通话、短信或数据验收；既有 Mac 实机记录仍按其原版本范围。
- 源码对照：`85047a7`（r66 标签之后的 macOS 追版提交）。
