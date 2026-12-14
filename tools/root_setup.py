"""First-use preparation and explicitly confirmed, model-bound Root workflow."""
from i18n import tr
import http.client
import ipaddress
import json
import hashlib
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import uuid
import xml.etree.ElementTree as ET
import zipfile

from desktop_paths import resource_root, private_root, download_root, frozen
from fetch_materials import (fetch_entries, import_material, sha,
                             find_local_firmware_candidates, firmware_cached)
from connection import resolve_connection, save_connection
from workflow import WorkflowError

ROOT = resource_root()
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class SetupError(RuntimeError):
    pass


def catalog():
    return json.loads((ROOT / 'materials/first-run-tools.json').read_text(encoding='utf-8'))


def firmware_entries():
    source = json.loads((ROOT / 'materials/sources.json').read_text(encoding='utf-8'))
    return [item for item in source['verified_inputs'] + source.get('additional_firmware', [])
            if item['id'].startswith('stock-')]


def firmware_variants():
    return [variant for item in firmware_entries() for variant in item['variants']]


def stock_firmware(variant=None):
    if not variant:
        raise SetupError('firmware_model_required')
    matches = [item for item in firmware_entries() if variant in item['variants']]
    if len(matches) != 1:
        raise SetupError('firmware_model_unsupported')
    return matches[0]


def selected_firmware_variant(selected, usb):
    """An attached device takes precedence; offline selection must be explicit."""
    count = usb.get('usb_count')
    detected = (usb.get('device') or {}).get('ModelName')
    if isinstance(count, int) and count > 1:
        raise SetupError('firmware_multiple_devices')
    if detected or count == 1 or usb.get('usb_present'):
        if count != 1 or not detected:
            raise SetupError('firmware_device_unverified')
        stock_firmware(detected)
        if selected and selected != detected:
            raise SetupError('firmware_model_mismatch')
        return detected
    stock_firmware(selected)
    return selected


def download_stock_firmware(variant, progress, proxy=None, cache_dir=None, offline=False):
    item = stock_firmware(variant)
    cache = fetch_entries([item], folder=cache_dir, progress=progress, proxy=proxy, verify_only=offline)
    return str(cache / item['file'])


def import_stock_firmware(path, progress, cache_dir=None, *, variant=None):
    return str(import_material(stock_firmware(variant), path, folder=cache_dir, progress=progress))


def find_downloaded_firmware(variant, search_dirs=None):
    return find_local_firmware_candidates(stock_firmware(variant), search_dirs=search_dirs)


def stock_firmware_cached(variant, cache_dir=None):
    return firmware_cached(stock_firmware(variant), folder=cache_dir)


def powershell():
    return str(Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe')


_DISCOVERY_TLS = threading.local()


def discovery(peer='169.254.0.1', source=None, interface_index=None):
    # Anonymous metadata on the directly attached USB link only. Never send
    # credentials, follow a redirect or use an Internet proxy for this request.
    _DISCOVERY_TLS.reason = 'unreachable'
    connection = None
    try:
        if sys.platform == 'darwin' and source:
            # The system client can reach the USB link in Mac execution
            # contexts where a relocated Python runtime returns EHOSTUNREACH.
            from macos_discovery import read
            body = read(peer, source)
        else:
            connection = http.client.HTTPConnection(peer, timeout=4)
            if source:
                connection.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                connection.sock.settimeout(4)
                if sys.platform == 'win32' and interface_index is not None:
                    connection.sock.setsockopt(socket.IPPROTO_IP, 31, struct.pack('!I', interface_index))
                connection.sock.bind((source, 0))
                connection.sock.connect((peer, 80))
            connection.request('GET', '/cgi-bin/discovery.cgi', headers={
                'User-Agent': 'QNXWebClient/1.0', 'Connection': 'close'})
            response = connection.getresponse()
            if response.status != 200:
                code_num = response.status if isinstance(response.status, int) and 100 <= response.status <= 599 else 0
                _DISCOVERY_TLS.reason = ('http_' + str(code_num)) if code_num else 'http_error'
                return {}
            body = response.read(131073)
        if len(body) > 131072:
            _DISCOVERY_TLS.reason = 'response_too_large'
            return {}
        document = ET.fromstring(body)
        allowed = {'OsType', 'ModelName', 'PlatformVersion', 'DeveloperModeEnabled', 'OobeCompleted'}
        data = {node.tag.rsplit('}', 1)[-1]: node.text for node in document.iter()
                if node.tag.rsplit('}', 1)[-1] in allowed}
        _DISCOVERY_TLS.reason = 'ok' if data.get('ModelName') else 'empty_metadata'
        return data
    except (socket.timeout, TimeoutError, subprocess.TimeoutExpired):
        _DISCOVERY_TLS.reason = 'timeout'
        return {}
    except ConnectionRefusedError:
        _DISCOVERY_TLS.reason = 'connection_refused'
        return {}
    except ET.ParseError:
        _DISCOVERY_TLS.reason = 'invalid_response'
        return {}
    except (OSError, ValueError, http.client.HTTPException):
        _DISCOVERY_TLS.reason = 'unreachable'
        return {}
    finally:
        if connection is not None:
            connection.close()


def usb_discovery_targets(state):
    """Use only the attached BlackBerry link, including stock DHCP /30 leases."""
    if state.get('usb_count') != 1:
        return []
    targets = []
    for interface in state.get('network_interfaces', []):
        if interface.get('active') is not True:
            continue
        for address in interface.get('ipv4', []):
            try:
                ip = ipaddress.IPv4Address(address)
                # Stock firmware assigns host .2 and phone .1 in a link-local
                # /30. Do not infer peers from Wi-Fi, /16 APIPA or arbitrary LANs.
                prefix = interface.get('prefixes', {}).get(address)
                if prefix != 30 or not ip.is_link_local or int(ip) % 4 != 2:
                    continue
                index = interface.get('index')
                if sys.platform == 'win32' and (type(index) is not int or index < 1):
                    continue
                target = (str(ip - 1), str(ip), index)
                if target not in targets:
                    targets.append(target)
            except (ValueError, TypeError):
                continue
    return targets


def windows_bootrom_driver_status():
    """Read-only check for BlackBerry Bootrom (RimUsb) driver and Device Manager service."""
    if sys.platform != 'win32':
        return {'rimusb_installed': None, 'bdm_service_installed': None, 'bootrom_driver_ready': None}
    try:
        import winreg
    except ImportError:
        return {'rimusb_installed': None, 'bdm_service_installed': None, 'bootrom_driver_ready': None}
    def key_exists(subkey):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, subkey):
                return True
        except OSError:
            return False
    rimusb = (key_exists(r'SYSTEM\CurrentControlSet\Services\RimUsb') or
              key_exists(r'SYSTEM\CurrentControlSet\Services\RimUsb_AMD64') or
              key_exists(r'SYSTEM\CurrentControlSet\Services\RimUsbNT'))
    bdm = (key_exists(r'SYSTEM\CurrentControlSet\Services\BlackBerry Device Manager') or
           key_exists(r'SYSTEM\CurrentControlSet\Services\BbDevMgr'))
    return {'rimusb_installed': rimusb, 'bdm_service_installed': bdm,
            'bootrom_driver_ready': bool(rimusb and bdm)}


def assess_windows_usb_link(link_diag, *, usb_present=None, usb_network=None, target_index=None):
    """Classify duplicate source IP, route mismatch and Unreachable ARP on Windows USB links."""
    diag = link_diag if isinstance(link_diag, dict) else {}
    raw_holders = diag.get('holders')
    if isinstance(raw_holders, dict):
        raw_holders = [raw_holders]
    elif not isinstance(raw_holders, list):
        raw_holders = []
    raw_neighbors = diag.get('neighbors')
    if isinstance(raw_neighbors, dict):
        raw_neighbors = [raw_neighbors]
    elif not isinstance(raw_neighbors, list):
        raw_neighbors = []

    by_index = {}
    for item in raw_holders:
        if not isinstance(item, dict):
            continue
        idx = item.get('index')
        if type(idx) is not int:
            continue
        if item.get('up') is True or item.get('state') in ('Preferred', 'Duplicate'):
            existing = by_index.get(idx)
            if existing is None or (not existing.get('is_usb') and item.get('is_usb')):
                by_index[idx] = item

    duplicate_ip_non_usb = any(not item.get('is_usb') for item in by_index.values())
    duplicate_ip = (len(by_index) > 1) or (duplicate_ip_non_usb and usb_present is True)

    conflict_adapters = []
    if duplicate_ip:
        source_rows = [item for item in by_index.values() if not item.get('is_usb')] or list(by_index.values())
        for item in source_rows:
            alias = str(item.get('alias') or '').strip()
            if alias and alias[:64] not in conflict_adapters:
                conflict_adapters.append(alias[:64])
                if len(conflict_adapters) >= 4:
                    break

    diag_target = diag.get('target_index')
    usb_idx = target_index if type(target_index) is int else (diag_target if type(diag_target) is int else None)
    route_idx = diag.get('route_index') if type(diag.get('route_index')) is int else None
    route_mismatch = bool(type(usb_idx) is int and type(route_idx) is int and route_idx != usb_idx)

    valid_neighbors = [item for item in raw_neighbors if isinstance(item, dict)]
    if type(usb_idx) is int and any(item.get('index') == usb_idx for item in valid_neighbors):
        scoped_neighbors = [item for item in valid_neighbors if item.get('index') == usb_idx]
    else:
        scoped_neighbors = valid_neighbors

    allowed_states = ('reachable', 'stale', 'delay', 'probe', 'permanent', 'unreachable', 'incomplete')
    normalized_states = []
    for item in scoped_neighbors:
        state_name = str(item.get('state') or '').strip().lower()
        if state_name in allowed_states:
            normalized_states.append(state_name)

    if 'unreachable' in normalized_states:
        arp_state = 'unreachable'
    elif 'incomplete' in normalized_states:
        arp_state = 'incomplete'
    elif normalized_states:
        arp_state = normalized_states[0]
    elif not valid_neighbors:
        arp_state = 'absent'
    else:
        arp_state = 'unknown'
    arp_stuck = arp_state in ('unreachable', 'incomplete')

    if usb_present is True or usb_network is True:
        issue = ('duplicate_usb_ip' if duplicate_ip else
                 'usb_route_mismatch' if route_mismatch else
                 'usb_arp_unreachable' if arp_stuck else 'ok')
    else:
        issue = 'ok'

    return {
        'issue': issue,
        'duplicate_ip': duplicate_ip,
        'duplicate_ip_count': len(by_index),
        'duplicate_ip_non_usb': duplicate_ip_non_usb,
        'route_mismatch': route_mismatch,
        'arp_state': arp_state,
        'arp_stuck': arp_stuck,
        'conflict_adapters': conflict_adapters,
    }


def local_usb_state():
    result = {'usb_present': None, 'usb_count': None, 'usb_network': None, 'driver_ready': None}
    link_diag = None
    if sys.platform == 'win32':
        result.update(windows_bootrom_driver_status())
        script = r"""
$ErrorActionPreference='Stop'
$devices=@(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match '^USB\\VID_0FCA&PID_[0-9A-F]{4}\\' })
$adapters=@(Get-NetAdapter -IncludeHidden | Where-Object { $_.InterfaceDescription -match 'BlackBerry' })
$links=@($adapters | Where-Object { $_.PnPDeviceID -match '^USB\\VID_0FCA&' } | ForEach-Object {
    $adapter=$_
    $addresses=@(Get-NetIPAddress -InterfaceIndex $adapter.ifIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object AddressState -eq 'Preferred')
    $prefixes=@{}; foreach ($address in $addresses) { $prefixes[$address.IPAddress]=$address.PrefixLength }
    @{index=[int]$adapter.ifIndex;active=($adapter.Status -eq 'Up');ipv4=@($addresses | Select-Object -ExpandProperty IPAddress);prefixes=$prefixes}
})
$usbIndices=@($links | ForEach-Object { [int]$_.index })
$src='169.254.0.2'; $peer='169.254.0.1'; $usbIdx=$null
$t=@()
foreach ($l in $links) {
    if (-not $l.active) { continue }
    foreach ($ip in $l.ipv4) {
        if ($l.prefixes[$ip] -eq 30 -and $ip -match '^169\.254\.(\d+)\.(\d+)$') {
            $o3=[int]$Matches[1]; $o4=[int]$Matches[2]
            if (($o4 % 4) -eq 2) { $t += ,@(('169.254.{0}.{1}' -f $o3, ($o4 - 1)), $ip, [int]$l.index) }
        }
    }
}
if ($t.Count -eq 1) { $peer=$t[0][0]; $src=$t[0][1]; $usbIdx=$t[0][2] }
$allAdapters=@{}; try { Get-NetAdapter -IncludeHidden -ErrorAction SilentlyContinue | ForEach-Object { $allAdapters[[int]$_.ifIndex]=$_ } } catch {}
$holders=@()
try {
    $holders=@(Get-NetIPAddress -AddressFamily IPv4 -IPAddress $src -ErrorAction SilentlyContinue | ForEach-Object {
        $ad=$allAdapters[[int]$_.InterfaceIndex]
        @{index=[int]$_.InterfaceIndex;alias=[string]$_.InterfaceAlias;prefix=[int]$_.PrefixLength;state=[string]$_.AddressState;up=([bool]($ad -and $ad.Status -eq 'Up'));is_usb=($usbIndices -contains [int]$_.InterfaceIndex)}
    })
} catch {}
$routeIf=$null; $routeSrc=$null
try {
    $nr=@(Find-NetRoute -RemoteIPAddress $peer -ErrorAction SilentlyContinue)
    if ($nr.Count -ge 2) { $routeSrc=[string]$nr[0].IPAddress; $routeIf=[int]$nr[1].InterfaceIndex }
    elseif ($nr.Count -eq 1 -and $nr[0].InterfaceIndex) { $routeIf=[int]$nr[0].InterfaceIndex }
} catch {}
$neighbors=@()
try {
    $neighbors=@(Get-NetNeighbor -AddressFamily IPv4 -IPAddress $peer -ErrorAction SilentlyContinue | ForEach-Object {
        @{index=[int]$_.InterfaceIndex;state=[string]$_.State}
    })
} catch {}
@{usb_present=($devices.Count -gt 0);usb_count=$devices.Count;driver_ready=(@($devices | Where-Object Status -eq 'OK').Count -eq $devices.Count -and $devices.Count -gt 0);usb_network=(@($links | Where-Object active).Count -gt 0);network_interfaces=$links;link_diag=@{target_index=$usbIdx;holders=$holders;route_index=$routeIf;route_source=$routeSrc;neighbors=$neighbors}} | ConvertTo-Json -Depth 5 -Compress
"""
        try:
            raw = subprocess.run([powershell(), '-NoProfile', '-Command', script], capture_output=True,
                                 text=True, encoding='utf-8', errors='replace',
                                 timeout=18, creationflags=NO_WINDOW)
            if raw.returncode == 0:
                parsed = json.loads(raw.stdout)
                if isinstance(parsed, dict):
                    link_diag = parsed.pop('link_diag', None)
                    result.update(parsed)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
    elif sys.platform == 'darwin':
        from macos_usb import read_state
        result.update(read_state())
    result['device'] = {}
    targets = usb_discovery_targets(result)
    if isinstance(link_diag, dict):
        diag = assess_windows_usb_link(
            link_diag,
            usb_present=result.get('usb_present'),
            usb_network=result.get('usb_network'),
            target_index=(targets[0][2] if len(targets) == 1 else None),
        )
        result['windows_usb_diagnostics'] = diag
        result['usb_link_issue'] = diag['issue']
        result['usb_duplicate_ip'] = diag['duplicate_ip']
        result['usb_route_mismatch'] = diag['route_mismatch']
        result['usb_arp_state'] = diag['arp_state']
    # A second active USB network is ambiguous; never choose by response order.
    if len(targets) == 1:
        peer, source, index = targets[0]
        _DISCOVERY_TLS.reason = None
        result['device'] = discovery(peer, source, index)
        result['usb_peer'] = peer
        result['usb_source_address'] = source
        reason = getattr(_DISCOVERY_TLS, 'reason', None)
        if not reason:
            reason = 'ok' if (result['device'] or {}).get('ModelName') else 'empty_metadata'
        result['discovery_reason'] = reason
    elif result.get('usb_present') is False:
        result['discovery_reason'] = 'no_usb_device'
    elif isinstance(result.get('usb_count'), int) and result['usb_count'] > 1:
        result['discovery_reason'] = 'multiple_usb_devices'
    elif result.get('usb_network') is False:
        result['discovery_reason'] = 'usb_network_down'
    elif len(targets) > 1:
        result['discovery_reason'] = 'multiple_usb_links'
    elif result.get('usb_present') is True and result.get('usb_network') is True:
        result['discovery_reason'] = 'no_link_local_30'
    else:
        result['discovery_reason'] = 'usb_probe_unavailable'
    # Do not open and abandon QNX development sessions or raw SSH sockets.
    # SSH availability is established by the ordinary, authenticated client.
    result['ssh_port'] = None
    return result


def verify_root(host='bb10-root', config=''):
    client, choice = resolve_connection(host, config)
    try:
        # BB10 deliberately disables Python -c for EUID 0. A hash-checked,
        # individually trusted script respects that restriction.
        with client.stage(diagnostic='root') as path:
            result = client.execute(path + '/root-probe.py', timeout=15)
    except WorkflowError as error:
        if error.code in ('remote_operation_failed', 'invalid_device_response'):
            raise SetupError('root_probe_failed') from None
        raise
    if (not isinstance(result, dict) or type(result.get('schema')) is not int or result['schema'] != 1 or
            type(result.get('euid')) is not int or result['euid'] < 0):
        raise SetupError('root_probe_failed')
    # Outside the context: a completed non-root diagnostic is cleaned too.
    if result['euid'] != 0:
        raise SetupError('root_not_ready')
    save_connection(choice['host'], choice['config'])
    return choice


def verify_files(folder, files):
    for name, expected in files.items():
        path = Path(folder) / name
        if not path.is_file() or path.is_symlink() or sha(path) != expected:
            raise SetupError('tool_hash_mismatch')


def ensure_ssh(progress, proxy=None, cache_dir=None, offline=False):
    if sys.platform != 'win32':
        raise SetupError('windows_root_required')
    cache = Path(cache_dir) if cache_dir else download_root()
    ssh_spec = json.loads((ROOT / 'materials/windows-runtime.json').read_text(encoding='utf-8'))['openssh']
    bundled = ROOT / 'vendor/openssh'
    if frozen() and bundled.is_dir():
        verify_files(bundled, ssh_spec['files'])
        return bundled
    fetch_entries([ssh_spec], folder=cache, progress=progress, proxy=proxy, verify_only=offline)
    ssh = private_root() / 'first-run-tools/openssh'
    ssh.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(cache / ssh_spec['file']) as archive:
        for name, expected in ssh_spec['files'].items():
            data = archive.read(ssh_spec['prefix'] + name)
            if hashlib.sha256(data).hexdigest() != expected:
                raise SetupError('tool_hash_mismatch')
            (ssh / name).write_bytes(data)
    verify_files(ssh, ssh_spec['files'])
    return ssh


def ensure_tools(progress, proxy=None, cache_dir=None, offline=False):
    if sys.platform != 'win32':
        raise SetupError('windows_root_required')
    spec = catalog()
    cache = Path(cache_dir) if cache_dir else download_root()
    fetch_entries([spec['seven_zip_bootstrap'], spec['seven_zip_package'], spec['openssl_package']],
                  folder=cache, progress=progress, proxy=proxy, verify_only=offline)
    tools = private_root() / 'first-run-tools'
    tools.mkdir(parents=True, exist_ok=True)
    seven = tools / '7zip-26.05'
    seven.mkdir(exist_ok=True)
    if not all((seven / name).is_file() for name in spec['seven_zip_files']):
        subprocess.run([str(cache / spec['seven_zip_bootstrap']['file']), 'e',
                        str(cache / spec['seven_zip_package']['file'])] + list(spec['seven_zip_files']) +
                       ['-o' + str(seven), '-y'], check=True, capture_output=True, creationflags=NO_WINDOW)
    verify_files(seven, spec['seven_zip_files'])
    openssl = tools / 'openssl'
    openssl.mkdir(exist_ok=True)
    source = json.loads((ROOT / 'materials/sources.json').read_text(encoding='utf-8'))
    with zipfile.ZipFile(cache / spec['openssl_package']['file']) as archive:
        for name, expected in source['openssl']['files'].items():
            data = archive.read('mingw64/bin/' + name)
            if hashlib.sha256(data).hexdigest() != expected:
                raise SetupError('tool_hash_mismatch')
            (openssl / name).write_bytes(data)
        license_data = archive.read('mingw64/share/licenses/openssl/LICENSE')
        if hashlib.sha256(license_data).hexdigest() != spec['openssl_license_sha256']:
            raise SetupError('tool_hash_mismatch')
        (openssl / 'OPENSSL-LICENSE.txt').write_bytes(license_data)
    ssh = ensure_ssh(progress, proxy, cache, offline)
    return {'seven_zip': seven / '7z.exe', 'openssl': openssl, 'keygen': ssh / 'ssh-keygen.exe', 'cache': cache}


def prepare_root_kit(variant, progress, proxy=None, cache_dir=None, offline=False):
    if variant not in catalog()['auto_root_variants']:
        raise SetupError('root_model_unsupported')
    if sys.platform == 'darwin':
        from macos_root import prepare_root_kit_macos
        return prepare_root_kit_macos(variant, progress, proxy, cache_dir, offline)
    if sys.platform != 'win32':
        raise SetupError('windows_root_required')
    from preparation_cache import (preparation_lock, clean_abandoned_roots, reusable_root_kit,
                                   mark_ready, clean_failed_root, trim_intermediates)
    from storage_location import current_placement, search_roots
    stable = private_root()
    with preparation_lock(stable):
        # Read the destination once. A later change in the storage window applies
        # to the next run, not to files this preparation is about to write.
        target, cache = current_placement(stable)
        if cache_dir:
            cache = Path(cache_dir)
        for root in search_roots(stable):
            if root.exists() and not root.is_symlink() and not root.is_junction():
                clean_abandoned_roots(root, progress)
        existing = None
        for root in search_roots(stable):
            if not root.exists() or root.is_symlink() or root.is_junction():
                continue
            existing = reusable_root_kit(root, variant, 'win32', progress)
            if existing:
                break
        if existing:
            return existing
        usage = target if target.exists() else target.parent
        if shutil.disk_usage(usage).free < 15 * 1024 ** 3:
            raise SetupError('insufficient_disk')
        target.mkdir(parents=True, exist_ok=True)
        folder = target / ('root-kit-' + uuid.uuid4().hex[:12])
        try:
            _prepare_root_kit_windows(folder, variant, progress, proxy, cache, offline)
            mark_ready(folder)
        except BaseException:
            clean_failed_root(target, folder, progress)
            raise
        trim_intermediates(folder, variant, progress)
        return str(folder)


def _prepare_root_kit_windows(folder, variant, progress, proxy, cache_dir, offline):
    tools = ensure_tools(progress, proxy, cache_dir, offline)
    source = json.loads((ROOT / 'materials/sources.json').read_text(encoding='utf-8'))
    inputs = [item for item in source['verified_inputs'] if not item['id'].startswith('stock-')]
    fetch_entries(inputs + [stock_firmware(variant)], tools['cache'], progress, proxy, verify_only=offline)
    progress(tr('生成本设备使用的个人密钥与 Root 镜像'))
    import prepare_root
    prepare_root.main(['--variant', variant, '--seven-zip', str(tools['seven_zip']), '--output', str(folder),
                       '--cache', str(tools['cache']), '--openssl-dir', str(tools['openssl']),
                       '--ssh-keygen', str(tools['keygen'])])
    progress(tr('构建并校验系统与无线镜像；此步骤尚不刷写手机'))
    import build_root
    try:
        build_root.main(['--kit', str(folder)])
    except Exception as error:
        from feedback import build_failure_excerpt
        error.feedback_log = build_failure_excerpt(folder)
        raise
    (folder / 'setup-state.json').write_text(json.dumps({'variant': variant, 'stage': 'prepared'}, indent=2), encoding='utf-8')
    return str(folder)


def prepared_images(folder, allowed_stages=('prepared',)):
    from preparation_cache import linked
    folder = Path(folder)
    if linked(folder) or linked(folder / 'images'):
        raise SetupError('image_not_verified')
    folder = folder.resolve()
    state = json.loads((folder / 'setup-state.json').read_text(encoding='utf-8'))
    if state['variant'] not in catalog()['auto_root_variants'] or state['stage'] not in allowed_stages:
        raise SetupError('flash_state_unknown')
    build = json.loads((folder / 'build-verification.json').read_text(encoding='utf-8'))
    if build.get('offline_build_verified') is not True or len(build.get('images', [])) != 2:
        raise SetupError('image_not_verified')
    stock = stock_firmware(state['variant'])
    # Existing Q10 journals predate model-bound receipts. They are Q10-only.
    legacy = 'variant' not in build and stock['family'] == 'q10'
    if not legacy and (build.get('variant') != state['variant'] or build.get('firmware_id') != stock['id'] or
                       build.get('stock_sha256') != stock['extracted_sha256'] or
                       build.get('platform') != state.get('platform', 'win32')):
        raise SetupError('image_not_verified')
    images = []
    suffixes = ('_os.unsigned', '_radio.signed') if state.get('platform') == 'darwin' else ('_os.exe', '_radio.exe')
    for suffix in suffixes:
        items = [item for item in build['images'] if item['file'].endswith(suffix)]
        if len(items) != 1 or Path(items[0]['file']).name != items[0]['file']:
            raise SetupError('image_not_verified')
        item = items[0]
        expected_name = Path(stock['extracted_file']).stem + suffix
        if item['file'] != expected_name and not (legacy and item['file'] == 'Q10' + suffix):
            raise SetupError('image_not_verified')
        path = folder / 'images' / item['file']
        if path.is_symlink() or path.stat().st_size != item['bytes'] or sha(path) != item['sha256']:
            raise SetupError('image_not_verified')
        images.append(path)
    return state, images


def prepared_kit_history():
    """Read bounded preparation journals; listing is never flash authorization."""
    from storage_location import search_roots
    result = []
    folders = []
    for root in search_roots(private_root()):
        folders.append(root / 'root-kit')
        try:
            folders.extend(sorted(root.glob('root-kit-*')))
        except OSError:
            continue
        if len(folders) >= 200:
            folders = folders[:200]
            break
    for folder in folders:
        if folder.is_symlink() or folder.is_junction():
            continue
        try:
            journal = folder / 'setup-state.json'
            if journal.is_symlink() or journal.stat().st_size > 65536:
                continue
            state = json.loads(journal.read_text(encoding='utf-8'))
            if state.get('variant') not in catalog()['auto_root_variants'] or not isinstance(state.get('stage'), str):
                continue
            result.append({'folder': str(folder), 'variant': state['variant'], 'stage': state['stage'],
                           'platform': state.get('platform', 'win32')})
        except (OSError, ValueError, TypeError, AttributeError):
            continue
    return result


def _unknown_root_flash(folder, stage):
    from feedback import flash_failure_excerpt
    error = SetupError('flash_state_unknown')
    error.feedback_log = flash_failure_excerpt(folder, prefix='flash', phase=stage)
    return error


def run_flash_stage(folder, stage, token):
    if sys.platform == 'darwin':
        from macos_root_flash import launch_stage
        return launch_stage(folder, stage, token)
    args = ['--stage', stage, '--kit', str(folder), '--token', token]
    command = ([sys.executable, '--flash-stage', stage, '--root-kit', str(folder), '--flash-token', token]
               if frozen() else [sys.executable, str(ROOT / 'tools/root_flash.py')] + args)
    result = subprocess.run(command, creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0))
    report = Path(folder) / ('flash-' + stage + '.json')
    if result.returncode != 0 or not report.is_file():
        raise _unknown_root_flash(folder, stage)
    value = json.loads(report.read_text(encoding='utf-8'))
    if value.get('stage') != stage or value.get('completed') is not True:
        raise _unknown_root_flash(folder, stage)
    return value


def root_lock_path():
    if sys.platform == 'darwin':
        return Path.home() / 'Library/Application Support/bb10-volte/private/root-flash.lock'
    local = os.environ.get('LOCALAPPDATA')
    return (Path(local) / 'bb10-volte/private' if local else private_root()) / 'root-flash.lock'


def _lock_kit_dir(lock_data):
    raw_kit = lock_data.get('kit') if isinstance(lock_data, dict) else None
    if not isinstance(raw_kit, str) or not raw_kit:
        return None
    try:
        from storage_location import KIT_NAME, search_roots
        candidate = Path(raw_kit)
        if candidate.is_symlink() or candidate.is_junction():
            return None
        resolved = candidate.resolve()
        allowed = []
        for root in search_roots(private_root()):
            if root.is_symlink() or root.is_junction():
                continue
            allowed.append(root.resolve())
        if resolved.parent in allowed and KIT_NAME.fullmatch(resolved.name) and resolved.is_dir():
            return resolved
    except OSError:
        return None
    return None


def _bounded_log_text(path, limit=32768):
    with path.open('rb') as stream:
        head = stream.read(limit)
        stream.seek(0, 2)
        size = stream.tell()
        if size > limit:
            stream.seek(max(0, size - limit))
            tail = stream.read(limit)
        else:
            tail = b''
    return (head + b'\n' + tail).decode('utf-8', errors='replace')


def _locked_unknown_flash():
    error = SetupError('flash_state_unknown')
    try:
        info = inspect_flash_lock()
        if info:
            summary = {k: info[k] for k in ('operation', 'stage', 'exit_code', 'writing_started', 'launch_error')
                       if info.get(k) is not None}
            parts = []
            if summary:
                parts.append('root-flash.lock: ' + json.dumps(summary, ensure_ascii=True, sort_keys=True))
            if info.get('excerpt'):
                parts.append(info['excerpt'])
            error.feedback_log = '\n'.join(parts)
    except Exception:
        pass
    return error


def inspect_flash_lock():
    """Read bounded, scrubbed facts about an existing root-flash.lock without mutating it."""
    from feedback import flash_failure_excerpt
    from preparation_cache import process_matches
    from root_flash import writing_started_line
    lock = root_lock_path()
    try:
        if lock.is_symlink() or lock.is_junction() or not lock.exists():
            return None
    except OSError:
        return None
    if not lock.is_file():
        return {'locked': True, 'operation': 'unknown', 'process_running': False, 'kit_name': '',
                'stage': None, 'exit_code': None, 'writing_started': None, 'writing_complete': None,
                'done': None, 'error_seen': None, 'launch_error': None, 'excerpt': ''}
    lock_data = {}
    try:
        if lock.stat().st_size <= 65536:
            parsed = json.loads(lock.read_text(encoding='utf-8'))
            if isinstance(parsed, dict):
                lock_data = parsed
    except (OSError, ValueError):
        lock_data = {}
    pid = lock_data.get('pid')
    pid_created = lock_data.get('pid_created_at')
    if type(pid_created) is not int:
        pid_created = None
    running = bool(type(pid) is int and pid > 0 and pid != os.getpid() and process_matches(pid, pid_created))
    operation = lock_data.get('operation') if isinstance(lock_data.get('operation'), str) else 'root-flash'
    prefix = 'upgrade' if operation == 'stock-upgrade' else 'flash'
    kit_dir = _lock_kit_dir(lock_data)
    if kit_dir and not running:
        active_path = kit_dir / 'flash-active.json'
        try:
            if active_path.is_file() and not active_path.is_symlink() and active_path.stat().st_size <= 4096:
                active = json.loads(active_path.read_text(encoding='utf-8'))
                if isinstance(active, dict):
                    apid = active.get('pid')
                    acreated = active.get('created_at') if type(active.get('created_at')) is int else None
                    if type(apid) is int and apid > 0 and process_matches(apid, acreated):
                        running = True
        except (OSError, ValueError):
            pass
    info = {
        'locked': True,
        'operation': operation,
        'process_running': running,
        'kit_name': kit_dir.name if kit_dir else '',
        'variant': None,
        'stock_recovery_file': None,
        'stage': None,
        'failed_phase': None,
        'exit_code': None,
        'writing_started': None,
        'writing_complete': None,
        'done': None,
        'error_seen': None,
        'launch_error': None,
        'excerpt': '',
    }
    if not kit_dir:
        return info
    journal_name = 'firmware-upgrade.json' if prefix == 'upgrade' else 'setup-state.json'
    try:
        jpath = kit_dir / journal_name
        if jpath.is_file() and not jpath.is_symlink() and jpath.stat().st_size <= 65536:
            jdata = json.loads(jpath.read_text(encoding='utf-8'))
            if isinstance(jdata, dict):
                if isinstance(jdata.get('stage'), str):
                    info['stage'] = jdata['stage']
                variant = jdata.get('variant')
                if isinstance(variant, str) and variant in firmware_variants():
                    info['variant'] = variant
                    try:
                        stock = stock_firmware(variant)
                        stock_path = kit_dir / 'stock' / stock['extracted_file']
                        if stock_path.is_file() and not stock_path.is_symlink():
                            info['stock_recovery_file'] = stock['extracted_file']
                    except SetupError:
                        pass
    except (OSError, ValueError):
        pass
    # Inspect ALL stages so a pre-write failure in stage 2 (e.g. radio) NEVER hides
    # an earlier stage 1 (e.g. os) that already wiped/wrote the phone.
    phases = ('stock_radio', 'stock_os', 'stock') if prefix == 'upgrade' else ('radio', 'os')
    any_started = False
    any_complete = False
    any_receipt = False
    any_missing_receipt = False
    latest_recorded = False
    for phase in phases:
        rpath = kit_dir / (prefix + '-' + phase + '.json')
        lpath = kit_dir / (prefix + '-' + phase + '.log')
        has_receipt = False
        has_log = lpath.is_file() and not lpath.is_symlink()
        phase_started = None
        if rpath.is_file() and not rpath.is_symlink() and rpath.stat().st_size <= 65536:
            try:
                rdata = json.loads(rpath.read_text(encoding='utf-8'))
                if isinstance(rdata, dict):
                    has_receipt = True
                    any_receipt = True
                    p_complete = rdata.get('writing_complete') is True
                    p_started = rdata.get('writing_started')
                    if type(p_started) is not bool:
                        p_started = True if p_complete else None
                    if p_started is True or p_complete:
                        any_started = True
                        phase_started = True
                    elif p_started is False:
                        phase_started = False
                    if p_complete:
                        any_complete = True
                    if not latest_recorded:
                        latest_recorded = True
                        info['failed_phase'] = phase
                        if type(rdata.get('exit_code')) is int:
                            info['exit_code'] = rdata['exit_code']
                        if isinstance(rdata.get('launch_error'), str):
                            info['launch_error'] = rdata['launch_error']
                        for key in ('done', 'error_seen'):
                            if type(rdata.get(key)) is bool:
                                info[key] = rdata[key]
            except (OSError, ValueError):
                pass
        if has_log and phase_started is not True:
            try:
                text = _bounded_log_text(lpath)
                if any(writing_started_line(line) for line in text.splitlines()):
                    any_started = True
                    phase_started = True
            except OSError:
                pass
        if has_log and not has_receipt:
            any_missing_receipt = True
            if not latest_recorded:
                latest_recorded = True
                info['failed_phase'] = phase
    if any_started:
        info['writing_started'] = True
    elif any_receipt and not any_missing_receipt:
        info['writing_started'] = False
    else:
        info['writing_started'] = None
    if any_complete:
        info['writing_complete'] = True
    elif any_receipt and not any_missing_receipt:
        info['writing_complete'] = False
    info['excerpt'] = flash_failure_excerpt(kit_dir, prefix=prefix)
    return info


def clear_flash_lock(confirmed=False):
    """Explicitly release a non-running root-flash.lock while preserving kit evidence."""
    if confirmed is not True:
        raise SetupError('flash_confirmation_required')
    lock = root_lock_path()
    if lock.is_symlink() or lock.is_junction() or (lock.exists() and not lock.is_file()):
        raise SetupError('flash_state_unknown')
    if not lock.exists():
        return {'cleared': False, 'previous': None}
    info = inspect_flash_lock()
    if info and info.get('process_running'):
        raise SetupError('flash_process_running')
    lock_data = {}
    try:
        if lock.stat().st_size <= 65536:
            parsed = json.loads(lock.read_text(encoding='utf-8'))
            if isinstance(parsed, dict):
                lock_data = parsed
    except (OSError, ValueError):
        pass
    kit_dir = _lock_kit_dir(lock_data)
    if kit_dir:
        audit = kit_dir / 'flash-lock-cleared.json'
        if not audit.is_symlink():
            try:
                audit.write_text(json.dumps({
                    'cleared_by_owner': True,
                    'operation': info['operation'] if info else 'unknown',
                    'stage': info['stage'] if info else None,
                    'exit_code': info['exit_code'] if info else None,
                    'writing_started': info['writing_started'] if info else None,
                    'writing_complete': info['writing_complete'] if info else None,
                }, indent=2) + '\n', encoding='utf-8')
            except OSError:
                pass
    try:
        lock.unlink()
    except FileNotFoundError:
        return {'cleared': False, 'previous': info}
    return {'cleared': True, 'previous': info}


def flash_root(folder, confirmed, progress):
    if sys.platform not in ('win32', 'darwin') or confirmed is not True:
        raise SetupError('flash_confirmation_required')
    state, images = prepared_images(folder)
    if state.get('platform', 'win32') != sys.platform:
        raise SetupError('root_platform_mismatch')
    usb = local_usb_state()
    if usb.get('usb_count') != 1 or (usb.get('device') or {}).get('ModelName') != state['variant']:
        raise SetupError('device_model_not_verified')
    from firmware_policy import baseline_error
    version_error = baseline_error(usb['device'])
    if version_error:
        raise SetupError(version_error)
    if sys.platform == 'darwin' and usb.get('usb_address_ready') is not True:
        raise SetupError('usb_source_address_required')
    try:
        if usb.get('usb_peer') and usb.get('usb_source_address'):
            # A stock first boot uses DHCP, while AutoRoot uses 169.254.0.1.
            # Probe the actual phone with an ordinary strict SSH client; an
            # inaccessible old address (or absent saved profile) is not evidence
            # that this phone is unrooted. This also applies to the default link.
            from workflow import Client
            client = Client('bb10-root', str(Path(folder) / 'ssh_config'))
            client.options[:0] = ['-o', 'HostName=' + usb['usb_peer'],
                                 '-o', 'BindAddress=' + usb['usb_source_address'],
                                 '-o', 'ProxyCommand=none', '-o', 'ProxyJump=none',
                                 '-o', 'User=root', '-o', 'Port=22',
                                 '-o', 'HostKeyAlias=169.254.0.1']
            client.remote('echo BB10_CONNECTION_READY', timeout=12)
            raise SetupError('ssh_access_needs_repair')
        verify_root()
    except WorkflowError as error:
        if error.code not in ('connection_setup_required', 'connection_refused'):
            raise SetupError('ssh_access_needs_repair') from None
    except SetupError:
        raise SetupError('ssh_access_needs_repair') from None
    else:
        raise SetupError('already_rooted')
    folder = Path(folder)
    journal = folder / 'setup-state.json'
    state['confirmation_token'] = uuid.uuid4().hex
    from preparation_cache import process_creation_time
    lock = root_lock_path()
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        with lock.open('x', encoding='utf-8') as file:
            json.dump({'pid': os.getpid(), 'pid_created_at': process_creation_time(os.getpid()),
                       'kit': str(folder), 'token': state['confirmation_token']}, file)
    except FileExistsError:
        raise _locked_unknown_flash() from None
    for name, image in zip(('os', 'radio'), images):
        state['stage'] = name + '_started'
        journal.write_text(json.dumps(state, indent=2), encoding='utf-8')
        progress(tr('正在刷写') + (tr('系统') if name == 'os' else tr('无线固件')) + tr('。请保持 USB 连接，并按刷写窗口的密码提示操作。'))
        try:
            result = run_flash_stage(folder, name, state['confirmation_token'])
        except (SetupError, OSError, ValueError) as exc:
            state['stage'] = name + '_uncertain'
            journal.write_text(json.dumps(state, indent=2), encoding='utf-8')
            err = SetupError('flash_state_unknown')
            err.feedback_log = getattr(exc, 'feedback_log', '')
            raise err from None
        if result.get('expected_v4_os_security_result'):
            progress(tr('系统写入已完成，出现此 AutoRoot 配方的已知安全提示；继续无线固件步骤。'))
    state['stage'] = 'flashed_waiting_for_root'
    state.pop('confirmation_token', None)
    journal.write_text(json.dumps(state, indent=2), encoding='utf-8')
    lock.unlink()
    return {'host': 'bb10-root', 'config': str(folder / 'ssh_config')}


def prepare_driver_kit(progress, proxy=None):
    from preparation_cache import preparation_lock, linked, read_json, remove_owned_file, remove_owned_tree
    private = private_root()
    spec = json.loads((ROOT / 'materials/usb-drivers.json').read_text(encoding='utf-8'))
    files = {'package/BlackBerry-USBDrivers-5.0.0.2.exe': spec['bundle_sha256'],
             'USBInstallerMSIx64.msi': spec['msi_sha256'],
             **{'rim-usb/' + name: digest for name, digest in spec['driver_files'].items()}}
    with preparation_lock(private, check_flash_lock=False):
        for folder in [private / 'windows-usb'] + sorted(private.glob('windows-usb-*')):
            if linked(folder) or any(linked(folder / name) for name in ('package', 'rim-usb')):
                continue
            try:
                if read_json(folder / 'verification.json').get('prepared') is not True:
                    continue
                verify_files(folder, files)
            except (OSError, ValueError, SetupError):
                continue
            progress(tr('本地驱动文件校验通过，复用已有准备：') + str(folder))
            return str(folder)
        tools = ensure_tools(progress, proxy)
        fetch_entries(spec['parts'], tools['cache'], progress, proxy)
        folder = private / ('windows-usb-' + uuid.uuid4().hex[:12])
        import prepare_usb_drivers
        try:
            prepare_usb_drivers.main(['--seven-zip', str(tools['seven_zip']), '--output', str(folder), '--cache', str(tools['cache'])])
        except subprocess.CalledProcessError as exc:
            for name in ('package', 'bootstrapper', 'payload', 'extracted', 'rim-usb'):
                try:
                    remove_owned_tree(private, folder, name)
                except OSError:
                    pass
            for name in ('payload.cab', 'USBInstallerMSIx64.msi'):
                try:
                    remove_owned_file(private, folder, name)
                except OSError:
                    pass
            err = SetupError('driver_prepare_failed')
            detail = (exc.stderr or exc.output or '')
            err.feedback_log = 'prepare_usb_drivers exit=' + str(exc.returncode) + ('\n' + str(detail)[:1200] if detail else '')
            raise err from None
        except BaseException:
            # This directory belongs to this call and has never been installed.
            for name in ('package', 'bootstrapper', 'payload', 'extracted', 'rim-usb'):
                try:
                    remove_owned_tree(private, folder, name)
                except OSError:
                    pass
            for name in ('payload.cab', 'USBInstallerMSIx64.msi'):
                try:
                    remove_owned_file(private, folder, name)
                except OSError:
                    pass
            raise
        cleanup_locked = False
        for name in ('bootstrapper', 'payload', 'extracted'):
            try:
                remove_owned_tree(private, folder, name)
            except OSError:
                cleanup_locked = True
        try:
            remove_owned_file(private, folder, 'payload.cab')
        except OSError:
            cleanup_locked = True
        if cleanup_locked:
            progress(tr('部分驱动解压临时文件正被系统占用，已跳过清理，不影响继续安装：') + str(folder))
        return str(folder)


def _driver_install_excerpt(folder, exit_code):
    from feedback import scrub
    folder = Path(folder)
    parts = ['driver_install exit=' + str(exit_code)]
    result_path = folder / 'driver-install-result.json'
    parsed = None
    try:
        if result_path.is_file() and not result_path.is_symlink() and result_path.stat().st_size <= 16384:
            raw = json.loads(result_path.read_text(encoding='utf-8'))
            if isinstance(raw, dict):
                parsed = raw
                safe = {k: raw[k] for k in ('step', 'exit_code', 'pnputil_add_exit', 'pnputil_install_exit',
                                            'msi_exit', 'blocked_process', 'service_present')
                        if k in raw and raw[k] is not None}
                if raw.get('error_message'):
                    safe['error_message'] = scrub(raw['error_message'])[:300]
                parts.append('driver-install-result.json: ' + json.dumps(safe, ensure_ascii=True, sort_keys=True))
    except (OSError, ValueError):
        pass
    return '\n'.join(parts), parsed


def install_driver_kit(folder):
    # Use standard Windows UAC on the recipient's machine, with explicit paths.
    # The assistant's personal administrator bridge is not a product dependency.
    # Driver installation only touches the Windows host, never phone flash state.
    script = ROOT / 'tools/install_usb_drivers.ps1'
    spec = ROOT / 'materials/usb-drivers.json'
    def quote(value):
        return "'" + str(value).replace("'", "''") + "'"
    args = '-NoProfile -ExecutionPolicy Bypass -File "' + str(script) + '" -PreparedKit "' + str(folder) + '" -SpecPath "' + str(spec) + '"'
    command = (
        "$ErrorActionPreference='Stop'; try { $p=Start-Process -FilePath " + quote(powershell()) +
        ' -ArgumentList ' + quote(args) +
        ' -Verb RunAs -WindowStyle Hidden -Wait -PassThru; exit $p.ExitCode } '
        'catch { if ($_.Exception.InnerException -and $_.Exception.InnerException.NativeErrorCode -eq 1223) { exit 1223 }; exit 1 }'
    )
    result = subprocess.run([powershell(), '-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', command],
                            capture_output=True, text=True, encoding='utf-8', errors='replace',
                            creationflags=NO_WINDOW)
    if result.returncode == 1223:
        err = SetupError('driver_uac_cancelled')
        err.feedback_log = 'driver_install uac_cancelled exit=1223'
        raise err
    if result.returncode not in (0, 3010):
        excerpt, parsed = _driver_install_excerpt(folder, result.returncode)
        code = 'driver_process_running' if (parsed and parsed.get('blocked_process')) else 'driver_install_incomplete'
        err = SetupError(code)
        err.feedback_log = excerpt
        if parsed and parsed.get('blocked_process'):
            err.blocked_process = parsed['blocked_process']
        raise err
    return {'installed': True, 'reboot_required': result.returncode == 3010}
