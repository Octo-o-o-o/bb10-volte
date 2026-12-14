"""Shared Windows/Mac guidance derived from the phone's current boot status."""
from i18n import tr
from workflow import registered


PHASES = {
    'starting_handoff': '等待系统 IMS 初始化结束',
    'waiting_for_sim': '等待 SIM 就绪', 'waiting_for_lte_and_usim': '等待 SIM 和正常 LTE 数据服务',
    'bootstrapping_ims': '正在归属 LTE 上先配置 IMS',
    'camped_on_other_operator': '当前驻留的不是这张卡的归属网',
    'registering': '正在注册 IMS', 'running': 'IMS 已连接，请验收双向通话',
    'reboot_required': '请使用手机电源菜单正常重启',
    'carrier_reboot_required': '运营商入网策略已保存，请再正常重启一次',
    'not_started_this_boot': '等待开机服务启动', 'error': '适配未完成，请保留现场并导出报告',
    'stopped': '服务已停止', 'native_exited': '原生 IMS 已退出，请正常重启',
    'unsupported_sim': '当前 SIM 不在支持范围内，未启动自动适配',
    'error_restored': '适配未完成，运行配置已恢复，请导出报告',
    'cleanup_required': '恢复尚未完成，请保留现场并导出报告',
    'not_started': '等待开机服务启动',
    'waiting_for_native_ims': '等待系统 IMS 初始化结束',
    'waiting_for_phone_idle': '等待手机和通话服务空闲',
    'waiting_for_ims_apn': '等待 IMS 专用网络',
    'configuring': '准备运营商配置',
    'monitoring_unknown': '暂时无法确认通话状态，请稍后检查',
}


def registration_ready(state):
    return (state.get('enabled') is True and state.get('status_from_current_boot') is True
            and state.get('selected_this_boot') is True
            and (state.get('management_schema') != 2 or state.get('current_sim_matches') is True)
            and registered(state))


def restart_guidance():
    return tr('用手机电源菜单正常重启，开机后解锁并等待约 3–5 分钟，再点击“已重启，重新检查”。\n'
              'Passport 改变移动／电信与联通之间的入网策略时可能还需一次正常重启，程序会根据手机状态提示。\n'
              '以后不连电脑换卡：先关机换卡再开机；Passport 在联通与移动／电信之间切换时，等待约 5 分钟后再正常重启一次。')


def retry_available(state):
    return not state.get('payload_update_required') and (
        state.get('pre_native_retry_available') is True or state.get('phase') == 'boot_start_available')


def operator_trial_note():
    return tr('当前运营商尚未实测。可以尝试自动激活，实际通话、短信和数据能力需验证。')


def status_view(state):
    """No desktop step counter: reconnecting/reopening resumes from phone facts."""
    ready = registration_ready(state)
    phase = state.get('phase')
    button = tr('刷新状态')
    code = 'unified_waiting'
    if state.get('enabled') is True and state.get('payload_update_required') and phase in ('boot_start_available', 'error_restored'):
        ready = False
        title = tr('请先更新自动适配')
        guidance = tr('请按手机状态提示停用和更新，再检查本次开机状态。')
    elif phase == 'boot_start_available':
        ready = False
        title = tr('本次开机的后台尚未启动')
        guidance = tr('保持当前 SIM，点击“重试连接”，后台会重新核验配置后继续。')
        code = 'unified_retry_available'
    elif phase == 'waiting_for_root':
        ready = False
        title = tr('等待 Root 就绪')
        guidance = tr('请解锁手机，等待 Root 成功提示，再刷新状态。')
    elif state.get('pre_native_retry_available') is True:
        ready = False
        title = tr('可以重试连接，无需为上次等网重启')
        guidance = tr('上次在启动 IMS 前停止，配置已恢复。保持当前 SIM，点击“重试连接”。')
        if state.get('error_code'):
            guidance += '\n' + tr('诊断错误码：{}').format(state['error_code'])
        code = 'unified_retry_available'
    elif phase in ('error', 'error_restored') and state.get('startup_blocker') == 'existing_apn_overlay':
        title = tr('现有 APN 覆盖阻断 VoLTE 启动')
        guidance = tr('请保留现有 APN 配置并导出诊断报告，以便确认配置来源。')
    elif phase in ('error', 'error_restored') and state.get('startup_blocker') == 'existing_ims_override':
        title = tr('遗留 IMS 覆盖阻断启动')
        present = []
        if state.get('ims_override_present') is True:
            present.append('/var/ims/carrier/imsconfig_user.xml')
        if state.get('probe_override_present') is True:
            present.append('/pps/volte_probe')
        paths = ', '.join(present) if present else tr('/var/ims/carrier/imsconfig_user.xml 或 /pps/volte_probe')
        guidance = tr('检测到尚未清理的 IMS 覆盖路径（{}）。请先核实并备份后再清理，并导出诊断报告。').format(paths)
        if state.get('error_code'):
            guidance += '\n' + tr('诊断错误码：{}').format(state['error_code'])
    elif phase in ('cleanup_required', 'error', 'error_restored', 'unsupported_sim'):
        title = tr(PHASES[phase])
        guidance = tr('适配尚未完成。请保留当前状态，在主窗口导出报告后处理。')
        if phase in ('cleanup_required', 'error', 'error_restored') and state.get('enabled') is True:
            guidance += '\n' + tr('若手机当前无信号或一直搜索网络（Searching），请先点击“停用自动适配”并按提示正常重启，以恢复系统原有 4G/3G/2G 选网模式。')
        if state.get('error_code'):
            guidance += '\n' + tr('诊断错误码：{}').format(state['error_code'])
    elif state.get('enabled') is False:
        ready = False
        if state.get('manager_alive'):
            title = tr('自动适配正在停用并恢复设置')
            guidance = tr('请保持当前状态，等待恢复完成后再正常重启或启用。')
            button = tr('检查恢复进度')
        else:
            title = tr('自动适配已停用')
            guidance = tr('若要使用自动适配，请点击“启用自动适配”，然后正常重启。升级前请先正常重启，再检查设备。')
    elif state.get('status_from_current_boot') is not True:
        ready = False
        title = tr('等待本次开机状态')
        guidance = tr('尚未取得本次开机的注册结果。刚安装或启用后请先正常重启；已重启则解锁并等待约 3–5 分钟，再刷新状态。')
    elif state.get('selected_this_boot') is True and state.get('current_sim_matches') is False:
        ready = False
        title = tr('SIM 卡已更换，请正常重启')
        guidance = tr('先用电源菜单正常重启并解锁，再回来检查状态。按新卡状态提示的步骤继续；无需重复安装或启用，只有明确提示时才再次重启。')
        button = tr('已重启，重新检查')
        code = 'unified_sim_changed'
    elif phase == 'carrier_reboot_required':
        title = tr('还需一次正常重启，适配尚未完成')
        guidance = tr('当前 SIM 的入网策略已保存。Passport 的基带需要再正常重启一次才能采用它；此时 4G 图标不代表通话已就绪。\n'
                      '保持当前 SIM，用手机电源菜单正常重启，开机后解锁并等待约 3–5 分钟，再点击“已重启，重新检查”。\n'
                      '重新检查会确认本次开机的运营商、IMS 注册和 LTE。无需重新安装，飞行模式不能代替重启。')
        button = tr('已重启，重新检查')
        code = 'unified_carrier_reboot_required'
    elif phase in ('reboot_required', 'native_exited'):
        title = tr(PHASES[phase])
        guidance = restart_guidance()
        button = tr('已重启，重新检查')
        code = 'unified_reboot_required'
    elif ready:
        title = tr('本次开机注册成功，请验收通话')
        guidance = tr('当前 SIM 已自动选择，IMS 注册与 LTE 已确认。请断开 USB，用系统拨号器检查呼出、呼入和双向声音。通话期间请勿进入或切换“设置 → 移动网络”，以免系统重配基带导致断话。')
        code = 'unified_running'
    elif phase == 'waiting_for_lte_and_usim':
        title = tr(PHASES[phase])
        guidance = tr('当前仍在等待正常 4G/LTE 数据网络就绪，尚未进入 IMS 注册阶段（并非 IMS 失败）。请确认手机移动网络已开启、关闭飞行模式、顶部出现 4G/LTE 且能正常打开网页，再点击“刷新状态”。')
    elif phase == 'bootstrapping_ims':
        title = tr(PHASES[phase])
        guidance = tr('这张卡的归属 LTE 在 IMS 注册前只提供紧急服务。工具会先写入 IMS 并启动注册，正常数据出现后才算接通。此阶段不要把注册成功当成通话已经可用。')
        code = 'unified_bootstrapping_ims'
    elif phase == 'camped_on_other_operator':
        title = tr(PHASES[phase])
        guidance = tr('手机 LTE 正驻留在另一家运营商（例如联通卡驻留在移动）。扫描模式为自动、且没有通话和 IMS 进程时，工具会尝试选回归属网一次。请到归属网信号更好的地方，不要在系统里选择“全局模式”。')
        code = 'unified_camped_on_other_operator'
    elif phase == 'registering' and state.get('sms_service_busy') is True:
        title = tr('等待短信服务空闲')
        guidance = tr('系统仍报告短信忙，可能阻塞通话注册。请勿重发已送达短信；若持续等待，请导出报告。无需重复启用或连续重启。')
        code = 'unified_waiting_sms'
    else:
        if phase == 'running':
            phase = 'registering' if state.get('manager_alive') else 'stopped'
        title = tr(PHASES.get(phase, '等待状态更新'))
        guidance = tr('正在等待本次开机的自动适配结果。请保持当前 SIM，稍后刷新状态；注册成功后再验收通话。')
    current = state.get('current') or {}
    details = tr('IMS 注册：{}\n无线网络：{}\n运营商：{}').format(
        current.get('register_status') if ready else tr('未确认'),
        current.get('ran') or '/'.join(current.get('radio') or []) or '—',
        state.get('selected_operator') if state.get('selected_this_boot') else '—')
    if state.get('sim_plmn') or state.get('serving_plmn'):
        details += '\n' + tr('SIM 归属网（PLMN）{}\n当前服务网（PLMN）{}').format(
            state.get('sim_plmn') or '—', state.get('serving_plmn') or '—')
    route_status = state.get('pcscf_route_status')
    if route_status in ('synced', 'deleted', 'existing_kept', 'gateway_unverified', 'route_error', 'unavailable'):
        route_labels = {
            'synced': tr('已同步'),
            'deleted': tr('已清理'),
            'existing_kept': tr('保留现有路由'),
            'gateway_unverified': tr('等待核实蜂窝网关'),
            'route_error': tr('执行未完成'),
            'unavailable': tr('系统路由命令不可用'),
        }
        details += '\n' + tr('P-CSCF 路由同步：{}（{}，{} 条）').format(
            route_labels.get(route_status, route_status),
            state.get('pcscf_route_family') or 'none',
            state.get('pcscf_route_count') or 0)
    if state.get('operator_trial') is True:
        details += '\n' + operator_trial_note()
    return {'ready': ready, 'title': title, 'guidance': guidance,
            'details': guidance + '\n\n' + details, 'status_button': button, 'check_code': code}
