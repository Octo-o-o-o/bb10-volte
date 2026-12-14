"""Guided local prerequisites; destructive flashing requires an explicit choice."""
from i18n import tr
from firmware_policy import baseline_error
import device_support
from pathlib import Path
from feedback import FeedbackQueue
from feedback_gui import help_row
import queue
import re
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox, ttk

from connection import matching_alias
from profile_editor import FONT
from root_setup import (SetupError, catalog, local_usb_state, verify_root,
                        prepare_root_kit, flash_root, prepare_driver_kit, install_driver_kit, ensure_ssh,
                        prepared_kit_history, prepared_images, root_lock_path,
                        inspect_flash_lock, clear_flash_lock,
                        stock_firmware, import_stock_firmware, download_stock_firmware,
                        find_downloaded_firmware, stock_firmware_cached,
                        firmware_variants, selected_firmware_variant)
from workflow import WorkflowError
from fetch_materials import DownloadError, MaterialImportError, firmware_download_folder, source_urls, source_label
from mac_help import PHONE_STEPS, scrolled_page, show_guide as show_mac_guide
from storage_help import show_storage_help

MESSAGES = {
    'firmware_version_unknown': tr('未读到完整 OS 版本。请先解锁手机并重新检测，确认系统版本后才能刷写 Root。'),
    'firmware_upgrade_required': tr('手机系统低于 10.3.3.3216。请先使用“系统升级”完成升级，再确认 Root 刷写。'),
    'firmware_downgrade_blocked': tr('手机系统高于已适配版本，不能自动降级或直接刷写当前 Root 镜像。'),
    'firmware_model_required': tr('请先检测设备，或按手机“关于”中的硬件型号选择固件。'),
    'firmware_model_unsupported': tr('此硬件型号尚无已校验的固件来源，请核对型号；不会自动改用 Q10 固件。'),
    'firmware_multiple_devices': tr('检测到多台黑莓。请只连接目标手机后重新检测，或断开设备再手动选择型号离线下载。'),
    'firmware_device_unverified': tr('尚未识别连接手机的准确硬件型号，请解锁手机后重新检测。'),
    'firmware_model_mismatch': tr('所选型号与连接手机不符，请重新检测后获取对应固件。'),
    'openssh_missing': tr('本机缺少 SSH 客户端。Windows 源码用户可点击“准备连接组件”，由本项目自动获取。'),
    'root_model_unsupported': tr('此硬件型号尚无自动 Root 配方，请先核对准确型号。'),
    'root_build_failed': tr('Root 镜像构建失败，尚未刷写手机。请保留本机 root-build.log，核对失败原因后再准备。'),
    'windows_root_required': tr('本应用首次 Root 准备仅支持 Windows 和 Mac；其他平台请参考原作者方法。'),
    'root_not_ready': tr('SSH 已连通，但尚未取得有效 Root。请按已有 Root 方法完成启动，再重新检测。'),
    'root_probe_failed': tr('已建立 SSH，但 Root 诊断未完成。请保留现场核对诊断结果，不要因此重新刷写或更改手机安全设置。'),
    'root_platform_mismatch': tr('镜像包与本机平台不符。Mac 原生流程不能直接运行 Windows EXE，请在本机重新准备匹配的个人镜像包。'),
    'usb_source_address_required': tr('尚未确认黑莓 USB 接口使用 169.254.0.2。请先核对 USB 网络；现有授权可能限制这个来源地址。'),
    'native_console_unavailable': tr('未能打开可交互的 Terminal 刷写窗口，已停止。请保留当前阶段，不要重复启动刷写。'),
    'path_unsupported': tr('个人目录路径含当前工具不支持的字符。请保留现有材料，改用不含等号、换行或引号的目录重新准备。'),
    'macos_root_architecture_unsupported': tr('原生 Mac 首次 Root 工具仅提供 Apple Silicon 和 Intel Mac 版本。'),
    'macos_root_version_unsupported': tr('原生首次 Root 工具需要 macOS 14 或更新版本；这不影响已有可用 SSH 的日常连接。'),
    'macos_root_input_missing': tr('离线缓存缺少固定材料。请允许本次准备下载，或提供完整且校验通过的缓存。'),
    'macos_root_runtime_unavailable': tr('Mac 原生 Root 工具未能启动。请核对工具和私有依赖，不要为此降低系统安全设置。'),
    'macos_root_build_failed': tr('原生镜像构建失败，尚未刷写手机。请保留本机 root-build.log，核对失败原因后再准备。'),
    'already_rooted': tr('已检测到可用 Root，已阻止重复刷写。请直接返回主界面检查设备。'),
    'ssh_access_needs_repair': tr('手机已提供 SSH，但未能验证当前密钥。请导入原有个人配置，不要用重新刷写修复密钥问题。'),
    'insufficient_disk': tr('可用磁盘空间不足，请至少预留 15 GB 后重试。'),
    'preparation_busy': tr('另一个窗口或程序正在准备材料，请等待完成后重试，不会另建一份。'),
    'tool_hash_mismatch': tr('工具文件校验失败，已停止。请保留现场并重新获取正确材料。'),
    'image_not_verified': tr('镜像校验未通过，已禁止刷写。'),
    'device_model_not_verified': tr('未能核对唯一连接手机的型号。请解锁手机，只保留这一台 USB 设备后重试。'),
    'flash_state_unknown': tr('刷写状态未确认，自动流程已暂停。请点击上方“查看刷写日志并解除暂停…”核对上次刷写记录，或先在“Windows 驱动”页安装驱动。'),
    'flash_process_running': tr('检测到另一个刷写进程仍在运行，请等待其结束后再检查，不要解除暂停。'),
    'driver_install_incomplete': tr('驱动安装未完成。可能取消了管理员确认，或已有进程需要处理；请查看驱动指南后重试。'),
    'driver_uac_cancelled': tr('已取消 Windows 管理员确认，驱动尚未安装。若要继续，请重新点击“自动准备并安装驱动”并在弹窗中点“是”。'),
    'driver_process_running': tr('检测到正在运行的旧版黑莓进程（如 RimDeviceManager / PeerManager / tunmgr / nginx），驱动安装已停止。请先关闭对应程序后重试。'),
    'driver_prepare_failed': tr('驱动安装材料准备或签名校验未通过，尚未修改系统驱动。请检查网络或重新准备，并可保存反馈包以便排查。'),
    'host_key_mismatch': tr('手机主机密钥与当前配置不符。请使用这台设备原来的可信配置，不要关闭主机校验。'),
    'connection_setup_required': tr('尚未找到可用的个人配置。已有 Root 请导入原配置；首次使用请按下方手机步骤准备。'),
    'authentication_failed': tr('个人密钥未获这台手机授权，请导入原来的 SSH 配置。'),
    'connection_failed': tr('尚未连通手机。检查 USB、手机解锁、Root 启动状态后重新检测。'),
    'connection_refused': tr('手机尚未提供 SSH。已有 AutoRoot 可打开一次 BlackBerry World 等待启动；仍不恢复时，从手机电源菜单正常重启后重试。'),
}


def review_flash_lock(parent):
    """Show scrubbed flash-lock facts and require explicit confirmation to clear."""
    info = inspect_flash_lock()
    if info is None:
        messagebox.showinfo(tr('刷写暂停状态'), tr('当前没有未解除的刷写暂停记录。'), parent=parent)
        return True
    if info.get('process_running'):
        messagebox.showwarning(tr('刷写仍在进行'), MESSAGES['flash_process_running'], parent=parent)
        return False
    op_label = tr('原版系统升级') if info.get('operation') == 'stock-upgrade' else tr('首次 Root 刷写')
    lines = [tr('上次操作：{}').format(op_label)]
    if info.get('kit_name'):
        lines.append(tr('记录目录：{}').format(info['kit_name']))
    if info.get('stage') or info.get('failed_phase'):
        lines.append(tr('记录阶段：{}').format(info.get('stage') or info.get('failed_phase')))
    if info.get('exit_code') is not None:
        lines.append(tr('工具退出码：{}').format(info['exit_code']))
    radio_failed = (info.get('failed_phase') in ('radio', 'stock_radio') or
                    info.get('stage') in ('radio_started', 'radio_uncertain', 'stock_radio_started'))
    if radio_failed:
        lines.append('')
        lines.append(tr('判断结果：系统镜像（OS）已写入，但无线固件（radio）阶段中断；手机闪红灯或暂无法开机属于未写完状态，并未变砖。'))
        if info.get('stock_recovery_file'):
            lines.append(tr('恢复方法：保持 USB 连接并确认已安装 BootROM 驱动，关闭旧版 BlackBerry Link / Blend / Device Manager 进程后，在准备目录的 stock 文件夹中运行原版固件 {} 即可恢复正常开机。').format(info['stock_recovery_file']))
        else:
            lines.append(tr('恢复方法：保持 USB 连接并确认已安装 BootROM 驱动，关闭旧版 BlackBerry Link / Blend / Device Manager 进程后，运行对应机型的原版 10.3.3.3216 固件 EXE 即可恢复正常开机。'))
        lines.append(tr('提示：手机处于红灯或 BootROM 状态时，普通“检测机型”无法读取型号属于正常现象，直接运行原版固件恢复即可。'))
    elif info.get('writing_started') is False:
        lines.append('')
        lines.append(tr('判断结果：未检测到进入写入阶段。常见原因为 Windows 缺少 BlackBerry USB（Bootrom）驱动、刷写窗口连接超时或密码提示中断。'))
        lines.append(tr('建议先在“Windows 驱动”页安装驱动，然后解除暂停再重试；原有镜像与日志仍会保留。'))
    else:
        lines.append('')
        lines.append(tr('判断结果：未能排除刷写工具已开始写入。请先确认手机能够正常开机并保留日志，再决定是否解除暂停。'))
    excerpt = (info.get('excerpt') or '').strip()
    if excerpt:
        lines.append('')
        lines.append(tr('脱敏日志摘录：'))
        lines.append('\n'.join(excerpt.splitlines()[-10:]))
    lines.append('')
    lines.append(tr('确认已核对手机状态并解除暂停吗？（不会删除已有镜像、密钥或日志）'))
    if not messagebox.askyesno(tr('核对上次刷写记录并解除暂停'), '\n'.join(lines), parent=parent):
        return False
    try:
        clear_flash_lock(confirmed=True)
    except SetupError as error:
        messagebox.showwarning(tr('未能解除暂停'), MESSAGES.get(str(error), str(error)), parent=parent)
        return False
    return True


def _usb_discovery_hint(usb):
    if usb.get('usb_present') is not True or usb.get('usb_network') is not True:
        return ''
    if (usb.get('device') or {}).get('ModelName'):
        return ''
    issue = str(usb.get('usb_link_issue') or '').strip()
    if issue == 'duplicate_usb_ip':
        adapters = (usb.get('windows_usb_diagnostics') or {}).get('conflict_adapters') or []
        extra = tr('（冲突网卡：{}）').format(', '.join(adapters)) if adapters else ''
        return tr('机型识别提示：检测到多块网卡重复占用 169.254.0.2{}，Windows ARP 解析会失败并导致连接超时。请移除非 USB 网卡上的重复 IP 后重启电脑，无需重新刷机。').format(extra)
    if issue == 'usb_route_mismatch':
        return tr('机型识别提示：Windows 到 169.254.0.1 的路由未指向黑莓 USB 网卡。请排查 VPN 或多余黑莓虚拟网卡的静态路由后重启电脑重试。')
    if issue == 'usb_arp_unreachable':
        return tr('机型识别提示：Windows 到 169.254.0.1 的 ARP/邻居状态为 Unreachable，导致 TCP 握手失败。请排查重复绑定的 169.254.0.2 后重启电脑重试。')
    reason = str(usb.get('discovery_reason') or '').strip()
    if reason == 'no_link_local_30':
        return tr('机型识别提示：USB 网卡未取得黑莓 /30 地址（常见于 Windows 自动分配 /16、尚未完成开机设置或 USB 连接模式受限）。可重新插拔、在手机“设置 → 存储和访问”允许 USB 连接或排查 VPN/防火墙；若只需先下载固件，可先拔掉数据线并点击“重新检测”，再手动选择型号。')
    if reason in ('http_401', 'http_403'):
        return tr('机型识别提示：手机拒绝了设备信息查询（{}）。请确认手机已完成首次开机设置（OOBE）、解锁亮屏并开启开发模式后重新检测；若只需先下载固件，可先拔掉数据线并点击“重新检测”，再手动选择型号。').format(reason)
    if reason in ('connection_refused', 'timeout', 'unreachable'):
        return tr('机型识别提示：无法访问手机 USB 发现端口（{}）。请解锁亮屏、核对手机“设置 → 存储和访问”允许 USB 连接，并检查 Windows 防火墙、杀软或 VPN 是否拦截；若只需先下载固件，可先拔掉数据线并点击“重新检测”，再手动选择型号。').format(reason)
    if reason == 'multiple_usb_devices':
        return tr('机型识别提示：检测到多台黑莓 USB 设备，已跳过自动读取以避免混淆。请只连接一台手机后重新检测；若只需先下载固件，可拔掉全部数据线并点击“重新检测”，再手动选择型号。')
    if reason == 'multiple_usb_links':
        return tr('机型识别提示：检测到多个活跃的黑莓 USB 网卡，已避免误判。请只连接这一台手机并禁用闲置的旧黑莓虚拟网卡后重试。')
    if reason:
        return tr('机型识别提示：已连上 USB 网络但未读到有效机型信息（{}）。请解锁手机、确认开发模式与 USB 连接设置后重试；若只需先下载固件，可先拔掉数据线并点击“重新检测”，再手动选择型号。').format(reason)
    return ''


class SetupWizard(tk.Toplevel):
    def __init__(self, parent, on_ready, auto_check=True, initial_page='connection', downloads_only=False,
                 initial_usb=None):
        super().__init__(parent)
        self.downloads_only = downloads_only
        self.title(tr('下载或导入固件') if downloads_only else tr('首次使用与连接帮助'))
        self.geometry('860x730')
        self.minsize(800, 680)
        self.transient(parent)
        self.on_ready, self.events = on_ready, FeedbackQueue(self, 'root')
        self.busy, self.choice, self.kit, self.usb = False, None, None, initial_usb or {}
        self.host, self.config = 'bb10-root', ''
        detected_model = (self.usb.get('device') or {}).get('ModelName') if self.usb.get('usb_count') == 1 else None
        self._last_variant = detected_model if detected_model in firmware_variants() else ''
        self.variant = tk.StringVar(value=self._last_variant)
        self.proxy = tk.StringVar()
        self.firmware_path = tk.StringVar()
        self.imported_variant = None
        self.ack = tk.BooleanVar()
        self.mac_flash_ack = tk.BooleanVar()
        self.root_only = tk.BooleanVar(value=False)
        self.operator = tk.StringVar()
        body = ttk.Frame(self, padding=24)
        body.pack(fill='both', expand=True)
        help_row(body, self, lambda: ('connect', 'root', 'drivers')[self.tabs.index(self.tabs.select())])
        ttk.Label(body, text=tr('下载或导入固件') if downloads_only else tr('准备好设备，再继续开通'),
                  font=(FONT, 17, 'bold')).pack(anchor='w')
        self.status = ttk.Label(body, wraplength=790, text=(
            tr('选好机型并导入固件，完成后返回系统升级窗口。') if downloads_only else
            tr('已有 Root 的设备可直接检测；首次 Root 需要备份并刷写。')))
        self.status.pack(anchor='w', pady=(8, 18))
        self.support_notice = ttk.Label(body, wraplength=790, justify='left')
        self.support_notice.pack(fill='x', pady=(0, 12))
        self.support_notice.bind('<Configure>', lambda event: self.support_notice.configure(wraplength=max(1, event.width - 4)))
        self.flash_lock_bar = ttk.Frame(body)
        self.flash_lock_label = ttk.Label(self.flash_lock_bar, wraplength=580, justify='left', text='')
        self.flash_lock_label.pack(side='left', fill='x', expand=True, padx=(0, 10))
        self.unlock_flash_button = ttk.Button(self.flash_lock_bar, text=tr('查看刷写日志并解除暂停…'),
                                              command=self.review_flash_lock)
        self.unlock_flash_button.pack(side='right')
        self.tabs = ttk.Notebook(body)
        self.tabs.pack(fill='both', expand=True)
        connection_page, connection = scrolled_page(self.tabs, padding=20)
        root_page, root_tab = scrolled_page(self.tabs, padding=20)
        drivers = ttk.Frame(self.tabs, padding=20)
        for frame, title in [(connection_page, tr('连接检查')), (root_page, tr('首次 Root')), (drivers, tr('Windows 驱动'))]:
            self.tabs.add(frame, text=title)
        self.tabs.select({'connection': 0, 'root': 1, 'drivers': 2}.get(initial_page, 0))
        if downloads_only:
            self.tabs.tab(root_page, text=tr('下载或导入固件'))
            self.tabs.hide(connection_page)
            self.tabs.hide(drivers)
        self.device = ttk.Label(connection, text=tr('设备型号与系统将在检测后显示'), font=(FONT, 12, 'bold'))
        self.device.pack(anchor='w', pady=(0, 12))
        self.facts = ttk.Label(connection, text=tr('等待检测 USB、开发模式、SSH 与 Root。'), wraplength=730, justify='left')
        self.facts.pack(anchor='w', pady=(0, 20))
        ttk.Label(connection, text=tr('按手机现状准备连接') if sys.platform == 'darwin' else tr('需要在手机上配合时'),
                  font=(FONT, 12, 'bold')).pack(anchor='w')
        phone_steps = PHONE_STEPS if sys.platform == 'darwin' else (tr('1. 解锁手机，用数据线连接电脑。\n'
                  '2. 首次开发连接：设置 → 安全和隐私 → 开发模式，按手机提示开启。\n'
                  '3. 已有 AutoRoot：必要时打开一次 BlackBerry World，等待 Root / SSH 就绪。商店提示无网络不等于 Root 失败。\n'
                  '4. 已有个人 SSH 配置可直接导入。连接失败不能单独证明手机没有 Root。\n\n'
                  '已有可用 Root SSH 时，开发模式无需为了本应用一直开启。重启后 Root 与 IMS 会先后就绪，请等待注册完成。'))
        self.phone_steps = ttk.Label(connection, text=phone_steps, wraplength=730, justify='left')
        self.phone_steps.pack(anchor='w', pady=(8, 18))
        actions = ttk.Frame(connection)
        actions.pack(fill='x')
        self.detect_button = ttk.Button(actions, text=tr('重新检测'), command=self.detect)
        self.detect_button.pack(side='left')
        self.import_button = ttk.Button(actions, text=tr('导入已有连接'), command=self.import_connection)
        self.import_button.pack(side='left', padx=10)
        self.components_button = ttk.Button(actions, text=tr('准备连接组件'), command=self.components)
        if sys.platform == 'win32':
            self.components_button.pack(side='left')
        self.mac_guide_button = None
        if sys.platform == 'darwin':
            self.mac_guide_button = ttk.Button(actions, text=tr('Mac 连接说明'), command=lambda: show_mac_guide(self))
            self.mac_guide_button.pack(side='left')
        self.continue_button = ttk.Button(connection, text=tr('返回主界面并检查'), style='Accent.TButton', command=self.continue_to_app, state='disabled')
        self.continue_button.pack(anchor='e', pady=(20, 0))
        self.recovery_button = ttk.Button(connection, text=tr('已 Root 但没有连接配置？恢复连接'), command=self.recover_connection)
        self.recovery_button.pack(anchor='w', pady=(10, 0))
        self.upgrade_help_button = ttk.Button(connection, text=tr('系统升级 / 继续升级记录'), command=self.open_firmware)
        self.upgrade_help_button.pack(anchor='w', pady=(8, 0))

        if not downloads_only:
            ttk.Label(root_tab, text=tr('自动获取材料 → 生成个人密钥 → 构建校验镜像 → 确认后刷写'), wraplength=740,
                      font=(FONT, 11, 'bold')).pack(anchor='w')
        if sys.platform == 'darwin':
            ttk.Label(root_tab, text=tr('macOS 14+ 原生实验流程：按准确型号准备镜像，确认后打开 Terminal 刷写；Apple 芯片 Mac／Q20 已完成原生首刷验收，其他组合仍待验证。'),
                      wraplength=740).pack(anchor='w', pady=(12, 0))
        if sys.platform != 'win32':
            self.tabs.tab(drivers, state='disabled')
        ttk.Label(root_tab, text=tr('固件按检测到的硬件型号下载，支持 Q10、Classic（Q20）和 Passport（Q30）。\n'
                  '导入原版固件后，点击下方“自动准备 Root 镜像”，生成本机型的个人镜像，再确认刷写。\n'
                  '应用自动测速选择下载节点，中断或持续低速时自动切换并续传。无需另装 Git、7-Zip 或其他 Root 项目。首次准备需要互联网和至少 15 GB 空间。'),
                  wraplength=740, justify='left').pack(anchor='w', pady=(10, 18))
        line = ttk.Frame(root_tab)
        line.pack(fill='x')
        ttk.Label(line, text=tr('手机型号')).pack(side='left', padx=(0, 14))
        self.model_picker = ttk.Combobox(line, textvariable=self.variant, values=firmware_variants(), state='readonly', width=20)
        self.model_picker.pack(side='left')
        carrier_row = ttk.Frame(root_tab)
        carrier_row.pack(fill='x', pady=8)
        ttk.Label(carrier_row, text=tr('计划使用的运营商')).pack(side='left', padx=(0, 12))
        self.operator_options = [tr('连接后核对 SIM'), tr('中国移动'), tr('中国联通'), tr('中国电信'),
                                 tr('海外 / 其他运营商（实验试测）')]
        self.operator_picker = ttk.Combobox(carrier_row, textvariable=self.operator,
                                            values=self.operator_options, state='readonly', width=34)
        self.operator_picker.current(0)
        self.operator_picker.pack(side='left')
        self.root_only_check = ttk.Checkbutton(root_tab, variable=self.root_only,
            text=tr('仅准备或恢复系统 / Root，不开通 VoLTE'))
        self.root_only_check.pack(anchor='w', pady=(0, 8))
        self.root_scope = ttk.Label(root_tab, wraplength=730, justify='left')
        self.root_scope.pack(fill='x', pady=(0, 12))
        self.root_scope.bind('<Configure>', lambda event: self.root_scope.configure(wraplength=max(1, event.width - 4)))
        self.history = prepared_kit_history()
        self.history_row = ttk.Frame(root_tab)
        self.history_row.pack(fill='x', pady=(12, 0))
        stage_labels = {'prepared': tr('镜像已准备'), 'flashed_waiting_for_root': tr('已刷写，等待验证')}
        self.history_picker = ttk.Combobox(self.history_row, state='readonly', width=46, values=[
            '{} · {} · {}'.format(item['variant'], stage_labels.get(item['stage'], tr('刷写状态待核对')), Path(item['folder']).name)
            for item in self.history])
        self.history_picker.pack(side='left')
        self.resume_button = ttk.Button(self.history_row, text=tr('继续上次准备'), command=self.resume_preparation)
        self.resume_button.pack(side='left', padx=(8, 0))
        if not self.history:
            self.history_row.pack_forget()
        elif len(self.history) == 1:
            self.history_picker.current(0)
        self.download_firmware_button = ttk.Button(root_tab, text=tr('下载对应机型固件'), command=self.download_firmware)
        self.download_firmware_button.pack(anchor='w', pady=(0, 12))
        manual = ttk.LabelFrame(root_tab, text=tr('对应机型固件：浏览器下载或本地导入'), padding=12)
        manual.pack(fill='x', pady=(0, 16))
        self.firmware_label = ttk.Label(manual, wraplength=680, justify='left')
        self.firmware_label.pack(anchor='w')
        self.firmware_urls = []
        source_row = ttk.Frame(manual)
        source_row.pack(fill='x', pady=(8, 0))
        ttk.Label(source_row, text=tr('浏览器下载来源')).pack(side='left', padx=(0, 10))
        self.firmware_source = ttk.Combobox(source_row, state='readonly', width=38,
                                          values=[source_label(url) for url in self.firmware_urls])
        self.firmware_source.pack(side='left', fill='x', expand=True)
        links = ttk.Frame(manual)
        links.pack(fill='x', pady=(8, 12))
        self.browser_download_button = ttk.Button(links, text=tr('在浏览器下载固件'), command=self.open_firmware_download)
        self.browser_download_button.pack(side='left')
        self.copy_download_button = ttk.Button(links, text=tr('复制下载链接'), command=self.copy_firmware_link)
        self.copy_download_button.pack(side='left', padx=(8, 0))
        domestic_links = ttk.Frame(manual)
        domestic_links.pack(fill='x', pady=(0, 8))
        self.domestic_download_button = ttk.Button(domestic_links, text=tr('国内下载（极空间）'), command=self.open_domestic_download)
        self.domestic_download_button.pack(side='left')
        self.copy_domestic_download_button = ttk.Button(domestic_links, text=tr('复制极空间链接'), command=self.copy_domestic_link)
        self.copy_domestic_download_button.pack(side='left', padx=(8, 0))
        self.domestic_download_hint = ttk.Label(domestic_links, wraplength=250)
        self.domestic_download_hint.pack(side='left', padx=(8, 0))
        backup_links = ttk.Frame(manual)
        backup_links.pack(fill='x', pady=(0, 8))
        self.backup_download_button = ttk.Button(backup_links, text=tr('备用下载（百度网盘）'), command=self.open_backup_download)
        self.backup_download_button.pack(side='left')
        self.copy_backup_download_button = ttk.Button(backup_links, text=tr('复制备用链接'), command=self.copy_backup_link)
        self.copy_backup_download_button.pack(side='left', padx=(8, 0))
        self.backup_download_hint = ttk.Label(backup_links, wraplength=250)
        self.backup_download_hint.pack(side='left', padx=(8, 0))
        ttk.Label(manual, text=tr('2. 网盘下载完成后，直接选择文件（会自动校验导入）或自动查找已下载固件：'), wraplength=680).pack(anchor='w')
        file_row = ttk.Frame(manual)
        file_row.pack(fill='x', pady=(8, 8))
        self.firmware_entry = ttk.Entry(file_row, textvariable=self.firmware_path)
        self.firmware_entry.pack(side='left', fill='x', expand=True)
        self.browse_firmware_button = ttk.Button(file_row, text=tr('选择文件…'), command=self.browse_firmware)
        self.browse_firmware_button.pack(side='left', padx=(8, 0))
        self.scan_downloads_button = ttk.Button(file_row, text=tr('自动查找已下载固件'), command=self.scan_downloads)
        self.scan_downloads_button.pack(side='left', padx=(8, 0))
        self.import_firmware_button = ttk.Button(manual, text=tr('校验并导入固件'), command=self.import_firmware)
        self.import_firmware_button.pack(anchor='w')
        ttk.Label(manual, text=tr('保留下载的原文件，不要运行或解压。导入只校验原版固件；Q10、Q20、Q30 均需继续准备 Root 镜像。'),
                  wraplength=680, justify='left').pack(anchor='w', pady=(8, 0))
        root_steps = ttk.Frame(root_tab)
        if not downloads_only:
            root_steps.pack(fill='x')
        self.prepare_button = ttk.Button(root_steps, text=tr('自动准备 Root 镜像'), command=self.prepare_root)
        self.prepare_button.pack(anchor='w', pady=(0, 8))
        self.root_hint = ttk.Label(root_steps, wraplength=730, justify='left')
        self.root_hint.pack(anchor='w', pady=(0, 12))
        self.root_detect_button = ttk.Button(root_steps, text=tr('重新检测连接与机型'), command=self.detect)
        self.root_detect_button.pack(anchor='w', pady=(0, 8))
        self.root_firmware_button = ttk.Button(root_steps, text=tr('系统升级 / 继续升级记录'), command=self.open_firmware)
        self.root_firmware_button.pack(anchor='w', pady=(0, 12))
        self.ack_check = ttk.Checkbutton(root_steps, text=tr('已备份并核对机型，同意清空手机数据'), variable=self.ack)
        self.ack_check.pack(anchor='w')
        self.ack.trace_add('write', lambda *_: self.refresh())
        self.mac_flash_check = None
        if sys.platform == 'darwin':
            self.mac_flash_check = ttk.Checkbutton(root_steps, text=tr('已核对手机尚未 Root，理解实验性刷写的验证范围'),
                                                   variable=self.mac_flash_ack)
            self.mac_flash_check.pack(anchor='w', pady=(6, 0))
            self.mac_flash_ack.trace_add('write', lambda *_: self.refresh())
        self.flash_button = ttk.Button(root_steps, text=tr('开始刷写 Root（清空数据）'), command=self.flash, state='disabled')
        self.flash_button.pack(anchor='w', pady=(12, 14))
        ttk.Label(root_steps, text=tr('刷写后完成手机首次设置，打开一次 BlackBerry World，再到“连接检查”验证 Root。\n'
                  '刷写窗口可能要求输入设备密码；应用不会记录该密码。'), wraplength=740, justify='left').pack(anchor='w')
        network = ttk.Frame(root_tab)
        network.pack(side='bottom', fill='x', pady=(12, 0))
        ttk.Label(network, text=tr('下载代理（可选）')).pack(side='left', padx=(0, 12))
        self.proxy_entry = ttk.Entry(network, textvariable=self.proxy)
        self.proxy_entry.pack(side='left', fill='x', expand=True)

        ttk.Label(drivers, text=tr('若 Windows 未识别手机、没有 USB 网络，或刷写 Root／系统时连接 Bootrom 超时，请安装驱动。'),
                  wraplength=740, font=(FONT, 11, 'bold')).pack(anchor='w', pady=(0, 12))
        ttk.Label(drivers, text=tr('即使开机状态下 USB 网络已就绪，刷写阶段仍依赖 BlackBerry 原厂 USB（RimUsb）驱动。\n'
                  '应用会下载并校验官方驱动，随后通过 Windows 管理员确认完成安装；请先保存电脑上的工作。安装器不会自动重启。'),
                  wraplength=740, justify='left').pack(anchor='w')
        ttk.Label(drivers, text=tr('安装前请先关闭可能冲突的程序（例如 nginx、BlackBerry Link / Device Manager），以免官方安装器中断正在运行的进程。'),
                  wraplength=740, justify='left').pack(anchor='w', pady=(8, 0))
        self.driver_button = ttk.Button(drivers, text=tr('自动准备并安装驱动'), command=self.drivers)
        self.driver_button.pack(anchor='w', pady=20)
        self.progress = ttk.Progressbar(body, mode='indeterminate')
        self.progress.pack(fill='x', pady=(18, 10))
        ttk.Button(body, text=tr('存储位置与磁盘清理'), command=lambda: show_storage_help(self)).pack(anchor='w')
        ttk.Button(body, text=tr('返回系统升级') if downloads_only else tr('关闭'), command=self.close).pack(anchor='e')
        self._feedback_status_labels = [self.status, self.root_hint, self.facts, self.flash_lock_label]
        self.protocol('WM_DELETE_WINDOW', self.close)
        self._job = self.after(100, self.drain)
        self.grab_set()
        self.variant.trace_add('write', self.model_changed)
        self.root_only.trace_add('write', self.scope_changed)
        self.operator.trace_add('write', self.scope_changed)
        self.refresh()
        if auto_check:
            self.detect()

    def refresh(self):
        for button in (self.detect_button, self.root_detect_button, self.import_button, self.prepare_button, self.driver_button, self.components_button, self.recovery_button, self.resume_button,
                       self.upgrade_help_button, self.root_firmware_button, self.browser_download_button,
                       self.copy_download_button, self.browse_firmware_button, self.scan_downloads_button, self.import_firmware_button):
            button.configure(state='disabled' if self.busy else 'normal')
        try:
            variant = selected_firmware_variant(self.variant.get(), self.usb)
            item = stock_firmware(variant)
            size_gb = tr('（约 {:.2f} GB）').format(item['size'] / 1000 ** 3) if isinstance(item.get('size'), int) and item['size'] > 0 else ''
            cached_note = tr(' · 找到缓存，准备材料时会校验') if stock_firmware_cached(variant) else ''
            firmware_text = tr('目标固件（{}）：\n{}').format(variant, item['file']) + size_gb + cached_note
        except SetupError as error:
            variant, item = None, None
            firmware_text = MESSAGES[str(error)]
        self.firmware_label.configure(text=firmware_text)
        urls = source_urls(item) if item else []
        if urls != self.firmware_urls:
            self.firmware_urls = urls
            self.firmware_source.configure(values=[source_label(url) for url in urls])
            if urls:
                self.firmware_source.current(0)
            else:
                self.firmware_source.set('')
        blocker = self.support_blocker()
        self.support_notice.configure(text=device_support.describe(device_support.assess(self.support_variant(), self.selected_operator())))
        self.root_scope.configure(text=device_support.root_scope_note(self.support_variant(), sys.platform)
                                  if self.support_variant() else '')
        ready = item is not None and not self.busy and not blocker
        for button in (self.download_firmware_button, self.browser_download_button, self.copy_download_button,
                       self.browse_firmware_button, self.scan_downloads_button, self.import_firmware_button):
            button.configure(state='normal' if ready else 'disabled')
        domestic_url = item.get('manual_download_url') if item else None
        for button in (self.domestic_download_button, self.copy_domestic_download_button):
            button.configure(state='normal' if ready and domestic_url else 'disabled')
        domestic_code = item.get('manual_download_code') if domestic_url else None
        self.domestic_download_hint.configure(text=tr('极空间提取码：{}').format(domestic_code) if domestic_code else '')
        backup_url = item.get('backup_manual_download_url') if item else None
        for button in (self.backup_download_button, self.copy_backup_download_button):
            button.configure(state='normal' if ready and backup_url else 'disabled')
        backup_code = item.get('backup_manual_download_code') if backup_url else None
        self.backup_download_hint.configure(text=tr('百度网盘提取码：{}').format(backup_code) if backup_code else '')
        version_gate = self.root_version_gate()
        locked = root_lock_path().exists()
        if locked and not self.downloads_only:
            self.flash_lock_label.configure(
                text=tr('检测到上次刷写处于暂停状态，刷写与重新准备已锁定（仍可安装 Windows 驱动）。'))
            if not self.flash_lock_bar.winfo_manager():
                self.flash_lock_bar.pack(fill='x', before=self.tabs, pady=(0, 10))
            self.unlock_flash_button.configure(state='disabled' if self.busy else 'normal')
        else:
            self.flash_lock_label.configure(text='')
            if self.flash_lock_bar.winfo_manager():
                self.flash_lock_bar.pack_forget()
        self.prepare_button.configure(state='normal' if ready and not locked and not version_gate and variant in catalog()['auto_root_variants'] and
                                      sys.platform in ('win32', 'darwin') and not self.choice else 'disabled')
        self.driver_button.configure(state='normal' if not self.busy and sys.platform == 'win32' else 'disabled')
        blocker = self.flash_blocker(variant)
        self.flash_button.configure(state='disabled' if blocker else 'normal')
        hint_text = blocker or tr('{} 的 Root 镜像已准备，可以开始刷写；下一步仍会单独确认清空数据。').format(variant)
        if sys.platform == 'win32' and self.usb.get('bootrom_driver_ready') is False and not self.choice:
            hint_text += '\n' + tr('提示：未检测到 BlackBerry Bootrom（RimUsb）驱动，开始刷写前请先在“Windows 驱动”页安装。')
        self.root_hint.configure(text=hint_text)
        self.continue_button.configure(state='normal' if self.choice and not self.busy else 'disabled')
        detected = self.usb.get('usb_count') == 1 and (self.usb.get('device') or {}).get('ModelName') in firmware_variants()
        self.model_picker.configure(state='disabled' if self.busy or self.kit or detected else 'readonly')
        self.proxy_entry.configure(state='disabled' if self.busy else 'normal')
        self.firmware_entry.configure(state='normal' if ready else 'disabled')
        self.firmware_source.configure(state='readonly' if ready else 'disabled')
        self.history_picker.configure(state='disabled' if self.busy else 'readonly')
        self.ack_check.configure(state='disabled' if self.busy else 'normal')
        self.root_only_check.configure(state='disabled' if self.busy else 'normal')
        self.operator_picker.configure(state='disabled' if self.busy else 'readonly')
        if self.mac_flash_check is not None:
            self.mac_flash_check.configure(state='disabled' if self.busy else 'normal')

    def selected_operator(self):
        return dict(zip(self.operator_options, (None, 'mobile', 'unicom', 'telecom', None))).get(self.operator.get())

    def root_version_gate(self):
        if sys.platform == 'win32' and self.usb.get('usb_count') == 1:
            error = baseline_error(self.usb.get('device'))
            if error in ('firmware_upgrade_required', 'firmware_downgrade_blocked'):
                return MESSAGES[error]
        return None

    def support_variant(self):
        detected = (self.usb.get('device') or {}).get('ModelName')
        return detected if self.usb.get('usb_count') == 1 and detected else self.variant.get()

    def support_blocker(self):
        return device_support.preparation_blocker(self.support_variant(), self.root_only.get(), self.selected_operator())

    def scope_changed(self, *_):
        self.ack.set(False)
        self.mac_flash_ack.set(False)
        self.refresh()

    def model_changed(self, *_):
        variant = self.variant.get()
        if variant != self._last_variant:
            self._last_variant = variant
            self.kit = None
            self.imported_variant = None
            self.firmware_path.set('')
            self.ack.set(False)
            self.mac_flash_ack.set(False)
            self.root_only.set(False)
        self.refresh()

    def flash_blocker(self, variant):
        if self.busy:
            return tr('正在处理，请等待当前步骤完成。')
        prepared_hint = (tr('已保留 {} 的 Root 镜像。请先重新检测连接与机型，核对目标手机后再确认刷写。').format(self.variant.get())
                         if self.kit else None)
        if not variant:
            return prepared_hint or tr('请先确认准确机型，再获取对应固件和准备 Root 镜像。')
        if variant not in catalog()['auto_root_variants']:
            return MESSAGES['root_model_unsupported']
        if self.support_blocker():
            return self.support_blocker()
        if sys.platform not in ('win32', 'darwin'):
            return MESSAGES['windows_root_required']
        if self.choice:
            return MESSAGES['already_rooted']
        if root_lock_path().exists():
            return MESSAGES['flash_state_unknown']
        if self.usb.get('usb_count') == 1:
            version_error = baseline_error(self.usb.get('device'))
            if version_error:
                return MESSAGES[version_error]
        if not self.kit:
            return (tr('{} 的原版固件已导入。下一步：点击“自动准备 Root 镜像”；将复用固件，补齐工具并生成个人镜像。').format(variant)
                    if self.imported_variant == variant else
                    tr('下一步：点击“自动准备 Root 镜像”。可先在上方导入固件，也可由应用自动下载。'))
        if self.usb.get('usb_count') != 1 or (self.usb.get('device') or {}).get('ModelName') != variant:
            return prepared_hint
        if sys.platform == 'darwin' and self.usb.get('usb_address_ready') is not True:
            return MESSAGES['usb_source_address_required']
        if not self.ack.get():
            return tr('{} 的 Root 镜像已准备。请确认已备份并核对机型，再勾选同意清空数据。').format(variant)
        if sys.platform == 'darwin' and not self.mac_flash_ack.get():
            return tr('请再确认手机尚未 Root，并勾选理解实验性刷写的验证范围。')
        return None

    def firmware_target(self):
        try:
            variant = selected_firmware_variant(self.variant.get(), self.usb)
            blocker = self.support_blocker()
            if blocker:
                self.status.configure(text=blocker)
                return None
            return variant
        except SetupError as error:
            self.status.configure(text=MESSAGES[str(error)])
            return None
    def start(self, action, function):
        if self.busy:
            return
        self.events.step = ('connect', 'root', 'drivers')[self.tabs.index(self.tabs.select())]
        self.events.begin(action)
        self.busy = True
        self.refresh()
        self.progress.start()
        self.status.configure(text=tr('正在校验本地固件文件，请稍候…') if action == 'import_firmware' else tr('正在处理，请保持设备连接。'))
        def worker():
            try:
                self.events.put(('result', (action, function(lambda value: self.events.put(('progress', value))))))
            except (DownloadError, MaterialImportError) as error:
                self.events.failure(error)
                self.events.put(('download_error', error.user_message))
            except (SetupError, WorkflowError) as error:
                self.events.failure(error)
                blocked = getattr(error, 'blocked_process', None)
                if isinstance(blocked, str) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_~.-]{0,31}', blocked) and not re.search(r'\d{7}', blocked):
                    self.events.put(('error', (str(error), {'blocked_process': blocked})))
                else:
                    self.events.put(('error', str(error)))
            except Exception as error:
                self.events.failure(error)
                self.events.put(('error', 'preparation_failed'))
        threading.Thread(target=worker, daemon=True).start()

    def detect(self):
        def work(progress):
            usb = local_usb_state()
            try:
                choice = verify_root(self.host, self.config)
                error = None
                usb['ssh_port'] = True
            except (SetupError, WorkflowError) as exc:
                choice, error = None, str(exc)
                if error == 'connection_refused':
                    usb['ssh_port'] = False
                elif error in ('authentication_failed', 'host_key_mismatch', 'root_not_ready', 'root_probe_failed'):
                    usb['ssh_port'] = True
            return {'usb': usb, 'choice': choice, 'error': error}
        self.start('detect', work)

    def import_connection(self):
        path = filedialog.askopenfilename(parent=self, title=tr('选择这台手机原来的 SSH 配置'))
        if path:
            self.host, self.config = matching_alias(path, 'bb10-root'), path
            self.detect()

    def recover_connection(self):
        from recovery_gui import RecoveryDialog
        def ready(host, config):
            self.host, self.config = host, config
            self.grab_set()
            self.detect()
        RecoveryDialog(self, ready)

    def prepare_root(self):
        if self.busy or self.downloads_only:
            return
        version_gate = self.root_version_gate()
        if version_gate:
            self.status.configure(text=version_gate)
            return
        variant, proxy = self.firmware_target(), self.proxy.get().strip() or None
        if not variant:
            return
        if variant not in catalog()['auto_root_variants']:
            self.status.configure(text=MESSAGES['root_model_unsupported'])
            return
        self.kit = None
        self.ack.set(False)
        self.mac_flash_ack.set(False)
        def work(progress):
            selected_firmware_variant(variant, local_usb_state())
            return prepare_root_kit(variant, progress, proxy)
        self.start('prepare', work)

    def download_firmware(self):
        if self.busy:
            return
        variant = self.firmware_target()
        if variant:
            proxy = self.proxy.get().strip() or None
            def work(progress):
                selected_firmware_variant(variant, local_usb_state())
                return download_stock_firmware(variant, progress, proxy)
            self.start('download_firmware', work)

    def open_firmware_download(self, url=None):
        if self.busy or not self.firmware_target():
            return
        try:
            opened = webbrowser.open(url or self.firmware_urls[max(0, self.firmware_source.current())], new=2)
        except (OSError, webbrowser.Error):
            opened = False
        self.status.configure(text=tr('已请求浏览器打开固件下载。下载完成后，选择文件并点击“校验并导入固件”。') if opened else
                              tr('未能自动打开浏览器。请点击“复制下载链接”，粘贴到浏览器或下载工具中。'))
        return opened

    def open_domestic_download(self):
        if self.busy:
            return
        variant = self.firmware_target()
        if not variant:
            return
        item = stock_firmware(variant)
        url = item.get('manual_download_url')
        if not url:
            return
        if self.open_firmware_download(url):
            self.status.configure(text=tr('已打开极空间。进入分享文件夹，点击 {} 右侧“下载”；保存原文件后返回此处校验导入。').format(item['file']))
        else:
            self.status.configure(text=tr('未能自动打开极空间。请点击“复制极空间链接”，在浏览器中手动打开。'))

    def copy_domestic_link(self):
        if self.busy:
            return
        variant = self.firmware_target()
        if not variant:
            return
        item = stock_firmware(variant)
        url = item.get('manual_download_url')
        if not url:
            return
        code = item.get('manual_download_code')
        text = url + ('\n' + tr('极空间提取码：{}').format(code) if code else '')
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status.configure(text=tr('已复制极空间链接。进入分享文件夹下载 {}，保存后返回应用校验导入。').format(item['file']))

    def open_backup_download(self):
        if self.busy:
            return
        variant = self.firmware_target()
        if not variant:
            return
        item = stock_firmware(variant)
        url = item.get('backup_manual_download_url')
        if not url:
            return
        if self.open_firmware_download(url):
            self.status.configure(text=tr('已打开百度网盘。请下载 {}，下载完成后选择文件并校验导入。').format(item['file']))
        else:
            self.status.configure(text=tr('未能自动打开百度网盘。请点击“复制备用链接”，在浏览器中手动打开。'))

    def copy_backup_link(self):
        if self.busy:
            return
        variant = self.firmware_target()
        if not variant:
            return
        item = stock_firmware(variant)
        url = item.get('backup_manual_download_url')
        if not url:
            return
        code = item.get('backup_manual_download_code')
        text = url + ('\n' + tr('百度网盘提取码：{}').format(code) if code else '')
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status.configure(text=tr('已复制百度网盘备用链接。请下载 {}，然后校验并导入。').format(item['file']))

    def copy_firmware_link(self):
        if not self.busy and self.firmware_target():
            self.clipboard_clear()
            self.clipboard_append(self.firmware_urls[max(0, self.firmware_source.current())])
            self.status.configure(text=tr('已复制固件下载链接。可粘贴到浏览器或支持续传的下载工具中。'))

    def browse_firmware(self, initial_dir=None):
        if self.busy or not self.firmware_target():
            return
        folder = Path(initial_dir) if initial_dir else firmware_download_folder()
        kwargs = {'initialdir': str(folder)} if folder.is_dir() else {}
        path = filedialog.askopenfilename(parent=self, title=tr('选择对应机型的完整固件文件'),
                                          filetypes=[(tr('固件文件'), '*.7z *.exe'), (tr('所有文件'), '*')],
                                          **kwargs)
        if path:
            self.firmware_path.set(path)
            self.import_firmware()

    def scan_downloads(self):
        if self.busy:
            return
        variant = self.firmware_target()
        if not variant:
            return
        item = stock_firmware(variant)
        candidates = find_downloaded_firmware(variant)
        if len(candidates) == 1:
            self.firmware_path.set(str(candidates[0]))
            self.import_firmware()
        elif len(candidates) > 1:
            self.status.configure(text=tr('找到多个候选文件，请在弹窗中选择：') + item['file'])
            self.browse_firmware(initial_dir=candidates[0].parent)
        else:
            self.status.configure(text=tr('未在常用下载目录（Downloads、桌面、BaiduNetdiskDownload）找到 {}。请先从网盘下载，或点击“选择文件…”手动定位。').format(item['file']))

    def import_firmware(self):
        if self.busy:
            return
        variant = self.firmware_target()
        if not variant:
            return
        path = self.firmware_path.get().strip()
        if len(path) >= 2 and path[0] == path[-1] == '"':
            path = path[1:-1]  # Windows Explorer's "Copy as path".
        if not path:
            self.status.configure(text=tr('请先选择已下载的完整固件文件，或粘贴本地文件路径。'))
            self.firmware_entry.focus_set()
            return
        self.start('import_firmware', lambda progress: import_stock_firmware(path, progress, variant=variant))

    def resume_preparation(self):
        if self.busy:
            return
        index = self.history_picker.current()
        if index < 0:
            self.status.configure(text=tr('请选择与当前手机对应的准备记录。'))
            return
        item = self.history[index]
        try:
            selected_firmware_variant(item['variant'], self.usb)
        except SetupError as error:
            self.status.configure(text=MESSAGES[str(error)])
            return
        self.kit = None
        self.ack.set(False)
        self.mac_flash_ack.set(False)
        self.refresh()
        if root_lock_path().exists():
            self.status.configure(text=tr('上次刷写处于暂停状态。请先点击上方“查看刷写日志并解除暂停…”核对记录，不要盲目重复刷写。'))
            return
        if item['stage'] not in ('prepared', 'flashed_waiting_for_root'):
            self.status.configure(text=tr('该次刷写记录上次未能完成，已作为只读日志保留，不要重复刷写该记录。若已确认驱动与连接，请点击“自动准备 Root 镜像”生成新的校验镜像（将复用已缓存固件）。'))
            return
        if item['stage'] == 'flashed_waiting_for_root':
            self.host, self.config = 'bb10-root', str(Path(item['folder']) / 'ssh_config')
            self.tabs.select(0)
            self.detect()
            return
        if item['platform'] != sys.platform:
            self.status.configure(text=MESSAGES['root_platform_mismatch'])
            return
        def work(progress):
            progress(tr('重新校验已准备的镜像，尚不刷写手机…'))
            prepared_images(item['folder'])
            return item['folder']
        self.variant.set(item['variant'])
        self.start('prepare', work)

    def flash(self):
        variant = self.firmware_target()
        if self.flash_blocker(variant):
            return
        if messagebox.askyesno(tr('确认清空并刷写'), tr('此操作会清空 {} 的手机数据，并写入该机型的 Root 系统与无线固件。\n\n'
                              '请只连接这一台手机，确保已备份、电量充足，并保持 USB 稳定。确认开始？').format(variant), parent=self):
            self.start('flash', lambda progress: flash_root(self.kit, True, progress))

    def refresh_history(self):
        self.history = prepared_kit_history()
        stage_labels = {'prepared': tr('镜像已准备'), 'flashed_waiting_for_root': tr('已刷写，等待验证')}
        self.history_picker.configure(values=[
            '{} · {} · {}'.format(item['variant'], stage_labels.get(item['stage'], tr('刷写状态待核对')), Path(item['folder']).name)
            for item in self.history])
        if self.history:
            if not self.history_row.winfo_manager():
                self.history_row.pack(fill='x', pady=(12, 0), before=self.download_firmware_button)
            if len(self.history) == 1:
                self.history_picker.current(0)
        else:
            self.history_picker.set('')
            if self.history_row.winfo_manager():
                self.history_row.pack_forget()

    def review_flash_lock(self):
        if self.busy:
            return
        if review_flash_lock(self):
            kit_cleared = False
            if self.kit:
                try:
                    prepared_images(self.kit)
                except (SetupError, OSError, ValueError):
                    self.kit = None
                    self.ack.set(False)
                    self.mac_flash_ack.set(False)
                    kit_cleared = True
            self.refresh_history()
            self.status.configure(text=(
                tr('已解除刷写暂停，原有记录与日志仍已保留。请点击“自动准备 Root 镜像”生成新的校验镜像并重试（将复用已缓存固件），或先在“Windows 驱动”页安装驱动。')
                if kit_cleared else
                tr('已解除刷写暂停，原有记录与镜像仍已保留。请先确认驱动与连接状态后再继续。')))
            self.refresh()

    def open_firmware(self):
        if not self.busy and not self.downloads_only:
            from firmware_gui import FirmwareDialog
            FirmwareDialog(self, self.on_ready, self.usb, root_only=self.root_only.get(),
                           selected_variant=self.variant.get())

    def drivers(self):
        if not messagebox.askokcancel(tr('安装 BlackBerry 驱动'), tr('将下载并校验驱动，然后请求 Windows 管理员确认。请先保存电脑上的工作。'), parent=self):
            return
        proxy = self.proxy.get().strip() or None
        self.start('drivers', lambda progress: install_driver_kit(prepare_driver_kit(progress, proxy)))

    def components(self):
        proxy = self.proxy.get().strip() or None
        self.start('components', lambda progress: str(ensure_ssh(progress, proxy)))

    def drain(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == 'progress':
                    self.status.configure(text=value)
                    continue
                self.busy = False
                self.progress.stop()
                if kind == 'download_error':
                    self.status.configure(text=value)
                elif kind == 'error':
                    error_code = value[0] if isinstance(value, tuple) else value
                    error_meta = value[1] if isinstance(value, tuple) and len(value) > 1 and isinstance(value[1], dict) else {}
                    self.refresh_history()
                    if error_code == 'flash_state_unknown':
                        lock_info = inspect_flash_lock()
                        if lock_info and lock_info.get('writing_started') is False:
                            self.status.configure(text=tr('刷写未进入写入阶段（可能缺少 BlackBerry USB 驱动、连接超时或密码提示中断）。可先在“Windows 驱动”页安装驱动，再点击上方“查看刷写日志并解除暂停…”核对后重试。'))
                        else:
                            self.status.configure(text=MESSAGES['flash_state_unknown'])
                    elif error_code == 'driver_process_running' and error_meta.get('blocked_process'):
                        proc = error_meta['blocked_process']
                        self.status.configure(text=tr('检测到正在运行的进程：{}。黑莓官方驱动安装器会强制中断该进程，驱动安装已停止；请先关闭 {} 后重试。').format(proc, proc))
                    else:
                        self.status.configure(text=MESSAGES.get(error_code, tr('准备未完成。请检查网络或材料，保留现场后重试；下载代理可在“首次 Root”页设置。')))
                else:
                    action, result = value
                    if action == 'detect':
                        self.usb, self.choice = result['usb'], result['choice']
                        device = self.usb['device']
                        model = device.get('ModelName') or tr('型号待确认')
                        self.device.configure(text=model + ' · ' + (device.get('PlatformVersion') or tr('系统待确认')))
                        if self.usb.get('usb_count') == 1 and model in firmware_variants():
                            self.variant.set(model)
                        elif self.kit and (self.usb.get('usb_count') != 1 or not device.get('ModelName')):
                            # Missing or ambiguous metadata is not evidence of a
                            # different model. Keep the prepared selection, but
                            # require a new verified connection and confirmation.
                            self.ack.set(False)
                            self.mac_flash_ack.set(False)
                        elif self.usb.get('usb_count') or self.usb.get('usb_present') or device:
                            self.variant.set('')
                        yesno = lambda value: tr('已就绪') if value is True else tr('未就绪') if value is False else tr('待确认')
                        development = device.get('DeveloperModeEnabled')
                        ssh_state = (tr('需核对密钥') if result['error'] in ('authentication_failed', 'host_key_mismatch') else yesno(self.usb['ssh_port']))
                        facts_text = tr('USB 设备：{}    USB 网络：{}\n开发模式：{}    SSH 连接：{}\nRoot：{}').format(
                            yesno(self.usb['usb_present']), yesno(self.usb['usb_network']),
                            tr('已开启') if development == '1' else tr('未开启') if development == '0' else tr('待确认'),
                            ssh_state, tr('已验证') if self.choice else tr('未能验证（不等于未 Root）'))
                        if sys.platform == 'win32' and self.usb.get('bootrom_driver_ready') is not None:
                            facts_text += tr('\nBootrom 刷机驱动（RimUsb）：{}').format(yesno(self.usb.get('bootrom_driver_ready')))
                        discovery_hint = _usb_discovery_hint(self.usb)
                        if discovery_hint:
                            facts_text += '\n' + discovery_hint
                        self.facts.configure(text=facts_text)
                        if sys.platform == 'darwin' and self.usb.get('network_interfaces'):
                            interfaces = self.usb['network_interfaces']
                            rows = ['{} {}'.format(item['name'], ', '.join(item.get('ipv4', [])) or tr('无 IPv4'))
                                    for item in interfaces if item.get('active')]
                            network = tr('；').join(rows) if rows else tr('关联接口尚未启用')
                            self.facts.configure(text=self.facts.cget('text') + tr('\n电脑 USB 网络：') + network)
                        on_root_tab = self.tabs.index(self.tabs.select()) == 1
                        if self.choice:
                            status_msg = tr('Root 连接已验证，可以继续。开发模式无需为此保持开启。')
                        elif on_root_tab and self.kit:
                            if self.usb.get('usb_count') == 1 and device.get('ModelName') == self.variant.get():
                                status_msg = tr('已核对单台目标手机 {}，确认备份并勾选同意清空数据后可开始刷写。').format(self.variant.get())
                            else:
                                status_msg = tr('已保留 {} 的 Root 镜像，但尚未检测到唯一连接的该型号手机。请解锁并用数据线单独连接此手机后重新检测。').format(self.variant.get())
                        else:
                            status_msg = MESSAGES.get(result['error'], tr('请按手机上的准备步骤操作，再重新检测。'))
                        self.status.configure(text=status_msg)
                        if self.choice:
                            self.host, self.config = self.choice['host'], self.choice['config']
                    elif action == 'prepare':
                        self.kit = result
                        self.refresh_history()
                        usb_verified = (self.usb.get('usb_count') == 1 and
                                        (self.usb.get('device') or {}).get('ModelName') == self.variant.get())
                        self.status.configure(text=(
                            tr('{} 的 Root 镜像与个人连接配置已准备。确认备份并勾选同意清空数据后，可开始刷写。').format(self.variant.get())
                            if usb_verified else
                            tr('{} 的 Root 镜像与个人连接配置已准备。请先解锁并单机连接手机，点击下方“重新检测连接与机型”核对型号后，再勾选确认刷写。').format(self.variant.get())))
                    elif action == 'flash':
                        self.host, self.config = result['host'], result['config']
                        self.kit = None
                        self.ack.set(False)
                        self.refresh_history()
                        self.tabs.select(0)
                        self.status.configure(text=tr('刷写已结束。请完成手机首次设置，打开一次 BlackBerry World，再重新检测 Root。'))
                        try:
                            kit = Path(result['config']).parent
                            if kit.is_dir():
                                show_storage_help(self, scope_kit=kit)
                        except Exception:
                            # Opening cleanup must not discard the success text or stop this window.
                            pass
                    elif action == 'drivers':
                        self.status.configure(text=tr('驱动安装完成，请按 Windows 提示重启后重新检测。') if result['reboot_required'] else
                                              tr('驱动安装完成，请重新连接手机并检测。'))
                    elif action == 'components':
                        self.status.configure(text=tr('连接组件已就绪，请重新检测。'))
                    elif action == 'import_firmware':
                        self.imported_variant = self.variant.get()
                        needs_upgrade = (self.usb.get('usb_count') == 1 and
                                         baseline_error(self.usb.get('device')) == 'firmware_upgrade_required')
                        self.status.configure(
                            text=tr('固件已导入并通过校验。当前手机系统低于 10.3.3.3216，请先在“系统升级”窗口完成原版系统升级。')
                            if needs_upgrade and not self.downloads_only else
                            tr('固件已导入并通过 SHA-256 校验。') if self.downloads_only else
                            tr('固件已导入并通过校验。下一步：点击下方“自动准备 Root 镜像”，为 {} 生成个人镜像；准备完成后才能刷写。').format(self.variant.get()))
                    elif action == 'download_firmware':
                        self.firmware_path.set(result)
                        self.imported_variant = self.variant.get()
                        needs_upgrade = (self.usb.get('usb_count') == 1 and
                                         baseline_error(self.usb.get('device')) == 'firmware_upgrade_required')
                        self.status.configure(
                            text=tr('对应机型固件已下载并通过校验。当前手机系统低于 10.3.3.3216，请先在“系统升级”窗口完成原版系统升级。\n{}').format(result)
                            if needs_upgrade and not self.downloads_only else
                            tr('固件已导入并通过 SHA-256 校验。') if self.downloads_only else
                            tr('对应机型固件已下载并通过校验。下一步：点击“自动准备 Root 镜像”。\n{}').format(result))
                self.refresh()
        except queue.Empty:
            pass
        self._job = self.after(100, self.drain)

    def continue_to_app(self):
        if self.choice and not self.busy:
            choice = self.choice
            self.close()
            self.on_ready(choice['host'], choice['config'])

    def close(self):
        if self.busy:
            messagebox.showinfo(tr('准备进行中'), tr('请等待当前步骤结束。刷写期间不要断开 USB 或关闭刷写窗口。'), parent=self)
            return
        self.after_cancel(self._job)
        self.destroy()
        if isinstance(self.master, tk.Toplevel) and self.master.winfo_exists():
            self.master.grab_set()
