# r67 / 手机版 0.2.10.0

本版包含两项来自社区 Issue 排查的诊断与恢复修复，以及配套的手机端 `0.2.10.0`：

- **清理孤立 `/pps/volte_probe` 残留并导出覆盖诊断（Issue #10）**：
  - 当旧版跨重启恢复失败并已归档或清除活跃 `journal.json` 时，手机可能遗留空壳状的 `/pps/volte_probe/ims`（无活属性）。在 `reconcile()` 与空闲 `disable` 路径中新增严格只读前置核对后的 `reclaim_orphaned_platform()`：仅在无统一/旧版活跃 `journal.json`、无 `/var/ims/carrier/imsconfig_user.xml`、无活跃通话/IMS 进程/软件加密提供器、`root` 拥有目录且 `/pps/volte_probe` 仅含空壳 `@ims`（无活属性）或空目录时才安全清理。若存在任何真实属性、XML 覆盖或外部文件，仍保持 fail-closed 拦截。
  - `public_status()`、`unified_install.probe()`、桌面状态视图、脱敏反馈包（`feedback.py`）与手机端导出只读状态 `ims_override_present` / `probe_override_present`，并在因 `Existing IMS override` 阻断时明确指出具体路径；同时将 `r66`（手机版 `0.2.9.0`）载荷指纹加入 `PREVIOUS_PAYLOADS`，支持停用恢复后原地升级。
- **Windows USB 连接重复 IP、路由与 ARP 预检诊断（Issue #12）**：
  - 单次 Windows PowerShell 只读检测同时收集 `169.254.0.2` 持有网卡、到 `169.254.0.1` 的路由出接口及邻居/ARP 状态（`assess_windows_usb_link()`），在 `connection_flow`、`ConnectionDialog`、`SetupWizard` 与 `ai_skill detect` 中精确识别 `duplicate_usb_ip`（如真实 USB 网卡与旧版 `BlackBerry Virtual Private Network` 重复绑定 `169.254.0.2`）、`usb_route_mismatch` 与 `usb_arp_unreachable`（即使 Ping 成功也会丢弃 TCP/SSH 握手），并提示清理重复 IP 后重启电脑（无需重刷系统）。
  - 脱敏反馈包和 `ai_skill detect` 仅导出有限枚举与布尔诊断（`usb_link_issue`、`usb_duplicate_ip`、`usb_route_mismatch`、`usb_arp_state`），不写入本地网卡名称或原始 IP 地址。

- **范围说明**：本版未连接或修改物理测试手机，未新增实机通话、短信或数据验收；macOS 仍停留在封板更新 `v0.5.0-r66`（本次未生成新的 Mac 安装包）。
