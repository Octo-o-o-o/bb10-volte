"""Bounded, deterministic desktop workflow; no AI, telemetry or license server."""
import contextlib
import datetime
import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from desktop_paths import resource_root, private_root, frozen
from community_research import evidence_for

ROOT = resource_root()
sys.path.insert(0, str(ROOT / 'device'))
import compatibility as compat
import profiles

BASE = compat.BASE
ENV = ('LD_LIBRARY_PATH=/base/usr/lib:/base/lib:/base/lib/dll:/radio/lib:/radio/lib/dll:/radio/usr/lib:/proc/boot '
       'PYTHONDONTWRITEBYTECODE=1 PYTHONHOME=/usr PYTHONPATH=/usr/lib/python32.zip:/usr/lib/python3.2/lib-dynload ')
FILES = sorted(compat.FILES)
MANIFEST = 'materials/payload-manifest.json'
DIAGNOSTICS_MANIFEST = 'materials/desktop-diagnostics.json'
CREATE_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


class WorkflowError(RuntimeError):
    def __init__(self, code, report=None):
        self.code, self.report = code, report
        super().__init__(code)


def write_manifest():
    """Explicit maintainer operation. Normal commands NEVER bless local changes."""
    if frozen():
        raise WorkflowError('package_readonly')
    project = json.loads((ROOT / 'project.json').read_text(encoding='utf-8'))
    manifest = {'owner': compat.OWNER, 'version': project['version'],
                'files': {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in FILES}}
    (ROOT / MANIFEST).write_text(json.dumps(manifest, indent=2) + '\n', encoding='ascii', newline='\n')
    return manifest


def verify_package():
    try:
        manifest = json.loads((ROOT / MANIFEST).read_text(encoding='utf-8'))
        project = json.loads((ROOT / 'project.json').read_text(encoding='utf-8'))
        if (manifest['owner'] != compat.OWNER or set(manifest['files']) != set(FILES) or
                manifest['version'] != project['version']):
            raise ValueError('manifest')
        for name, expected in manifest['files'].items():
            path = ROOT / name
            if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError('hash')
        return manifest
    except (OSError, ValueError, KeyError, TypeError):
        raise WorkflowError('package_mismatch') from None


def verify_diagnostics():
    """Keep desktop-only probes separate from the installed phone payload."""
    try:
        manifest = json.loads((ROOT / DIAGNOSTICS_MANIFEST).read_text(encoding='utf-8'))
        if (not isinstance(manifest, dict) or type(manifest.get('schema')) is not int or manifest['schema'] != 1 or
                set(manifest['files']) != {'tools/root_probe.py', 'tools/stage_cleanup.py'}):
            raise ValueError('diagnostics manifest')
        for name, expected in manifest['files'].items():
            path = ROOT / name
            if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError('diagnostic hash')
        return manifest
    except (OSError, ValueError, KeyError, TypeError):
        raise WorkflowError('package_mismatch') from None


def registered(status):
    current = status.get('current') or {}
    return (status.get('phase') == 'running' and status.get('manager_alive') is True and status.get('native_alive') is True and
            current.get('ims') == 'connected' and current.get('register_status') == '200 OK' and
            current.get('ran') in ('LTE', 'lte') and current.get('radio') == ['lte'])


def public_status(raw):
    """Whitelist fields; old status files may contain private exception text."""
    current = raw.get('current') or {}
    result = {'phase': raw.get('phase', 'unknown'), 'enabled': raw.get('enabled') is True,
            'manager_alive': raw.get('manager_alive') is True,
            'native_alive': raw.get('native_alive') is True,
            'current': {k: current.get(k) for k in ('ims', 'register_status', 'ran', 'radio', 'power')}}
    result['status_from_current_boot'] = raw.get('status_from_current_boot') is True
    for field in ('sim_plmn', 'serving_plmn'):
        plmn = raw.get(field)
        if isinstance(plmn, str) and re.fullmatch(r'[0-9]{3}-[0-9]{2,3}', plmn):
            result[field] = plmn
    if raw.get('operator_trial') is True:
        result['operator_trial'] = True
    if result['status_from_current_boot'] and raw.get('startup_blocker') in ('existing_apn_overlay', 'existing_ims_override'):
        result['startup_blocker'] = raw['startup_blocker']
    for field in ('ims_override_present', 'probe_override_present'):
        if type(raw.get(field)) is bool:
            result[field] = raw[field]
    err_code = raw.get('error_code')
    if (result['status_from_current_boot'] and isinstance(err_code, str) and
            re.fullmatch(r'[a-z][a-z0-9_]{0,63}', err_code)):
        result['error_code'] = err_code
    result['pre_native_retry_available'] = raw.get('pre_native_retry_available') is True
    if raw.get('payload_update_required') is True:
        result['payload_update_required'] = True
    result['sms_service_busy'] = raw.get('sms_service_busy') if type(raw.get('sms_service_busy')) is bool else None
    route_status = raw.get('pcscf_route_status')
    if route_status in ('idle', 'synced', 'deleted', 'existing_kept', 'gateway_unverified', 'route_error', 'unavailable'):
        result['pcscf_route_status'] = route_status
        family = raw.get('pcscf_route_family')
        result['pcscf_route_family'] = family if family in ('none', 'ipv4', 'ipv6', 'dual') else 'none'
        count = raw.get('pcscf_route_count')
        result['pcscf_route_count'] = count if type(count) is int and 0 <= count <= 8 else 0
        result['pcscf_route_verified'] = raw.get('pcscf_route_verified') is True
    if raw.get('management_schema') == 2:
        result['management_schema'] = 2
        value = raw.get('current_sim_matches')
        result['current_sim_matches'] = value if type(value) is bool else None
        schema = raw.get('installed_management_schema')
        result['installed_management_schema'] = schema if type(schema) is int and schema in (1, 2) else None
        phase = raw.get('installed_stage')
        result['installed_stage'] = phase if phase in ('absent', 'pending', 'legacy', 'managed', 'uninstalled') else 'unknown'
    if raw.get('automatic_carrier_selection') is True:
        result['automatic_carrier_selection'] = True
        result['selected_this_boot'] = raw.get('selected_this_boot') is True
        if raw.get('selected_operator') in ('mobile', 'unicom', 'telecom', 'other'):
            result['selected_operator'] = raw['selected_operator']
    scope = raw.get('ims_observation_scope')
    result['ims_observation_scope'] = scope if scope in ('owned_native', 'system_status_only') else 'unknown'
    wait = raw.get('startup_wait', {})
    result['startup_wait'] = {k: wait[k] for k in ('attempt', 'max_attempts', 'seconds_per_attempt', 'sim_ready', 'lte_ready')
                              if isinstance(wait, dict) and type(wait.get(k)) in (int, bool)}
    return result


def verified_windows_client(vendor):
    try:
        pinned = json.loads((ROOT / 'materials/windows-runtime.json').read_text(encoding='utf-8'))['openssh']['files']
        if set(pinned) != {'ssh.exe', 'scp.exe', 'ssh-keygen.exe', 'libcrypto.dll', 'LICENSE.txt', 'NOTICE.txt'}:
            raise ValueError('incomplete SSH manifest')
        for name, expected in pinned.items():
            path = vendor / name
            if path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                raise ValueError('bundled SSH changed')
        return str(vendor / 'ssh.exe'), str(vendor / 'scp.exe')
    except (OSError, ValueError, KeyError, TypeError):
        raise WorkflowError('bundled_ssh_mismatch') from None


class Client:
    def __init__(self, host='bb10-root', ssh_config=None, progress=None, profile=None, allow_experimental=False,
                 detect_managed=False):
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', host):
            raise WorkflowError('invalid_host')
        self.host = host
        self.detect_managed = detect_managed is True
        try:
            value = profiles.read_json(str(profile)) if isinstance(profile, (str, Path)) else profile
            self.request = profiles.request(value, allow_experimental)
        except (ValueError, TypeError, OSError):
            raise WorkflowError('invalid_profile') from None
        self.profile = self.request['profile']
        self.progress = progress or (lambda phase, state: None)
        self.options = ['-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=20',
                        '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=2', '-o', 'ClearAllForwardings=yes',
                        # QNX OpenSSH 6.2 advertises GCM but closes the handshake
                        # when the new client prefers it. CTR is verified on Q10.
                        # RSA/SHA1 is scoped to this legacy device connection.
                        '-o', 'Ciphers=aes128-ctr,aes192-ctr,aes256-ctr',
                        '-o', 'MACs=hmac-sha1',
                        '-o', 'HostKeyAlgorithms=+ssh-rsa', '-o', 'PubkeyAcceptedAlgorithms=+ssh-rsa']
        if ssh_config:
            path = Path(ssh_config).resolve()
            if not path.is_file():
                raise WorkflowError('config_missing')
            self.options += ['-F', str(path)]
        if frozen() and sys.platform == 'win32':
            self.ssh, self.scp = verified_windows_client(ROOT / 'vendor/openssh')
        elif frozen() and sys.platform == 'darwin':
            self.ssh, self.scp = '/usr/bin/ssh', '/usr/bin/scp'
            if not Path(self.ssh).is_file() or not Path(self.scp).is_file():
                raise WorkflowError('openssh_missing')
        else:
            self.ssh = shutil.which('ssh') or shutil.which('ssh.exe')
            self.scp = shutil.which('scp') or shutil.which('scp.exe')
            cached = private_root() / 'first-run-tools/openssh'
            if sys.platform == 'win32' and (not self.ssh or not self.scp) and (cached / 'ssh.exe').is_file():
                self.ssh, self.scp = verified_windows_client(cached)
        if not self.ssh or not self.scp:
            raise WorkflowError('openssh_missing')

    def process(self, args, timeout):
        try:
            result = subprocess.run(args, capture_output=True, text=True, encoding='utf-8', errors='replace',
                                    timeout=timeout, creationflags=CREATE_NO_WINDOW)
        except subprocess.TimeoutExpired:
            raise WorkflowError('connection_timeout_state_unknown') from None
        if result.returncode:
            message = result.stderr.lower()
            code = ('remote_operation_failed' if '-c option disabled for euid 0' in message else
                    'hostname_unresolved' if 'could not resolve hostname' in message else
                    'ssh_algorithm_mismatch' if 'no matching' in message or 'no mutual' in message else
                    'connection_refused' if 'connection refused' in message else
                    'host_key_mismatch' if 'host key' in message else
                    'authentication_failed' if 'permission denied' in message else
                    'connection_failed' if result.returncode == 255 else 'remote_operation_failed')
            raise WorkflowError(code)
        return result.stdout

    def remote(self, command, timeout=40):
        return self.process([self.ssh, '-n', '-T'] + self.options + [self.host, command], timeout)

    def execute(self, path, args='', timeout=90):
        parent = path.rsplit('/', 1)[0]
        trust = ' && '.join('(test ! -e ' + shlex.quote(parent + '/' + name) +
                            ' || /proc/boot/pathtrust ' + shlex.quote('!' + parent + '/' + name) + ')'
                            for name in ('native.py', 'profiles.py', 'device_info.py', 'compatibility.py',
                                         'telecom_attach.py', 'telecom_dca.py', 'telecom_native.py'))
        trust += (' && (test ! -e ' + shlex.quote(parent + '/autostart_evidence.py') +
                  ' || /proc/boot/pathtrust ' + shlex.quote('!' + parent + '/autostart_evidence.py') + ')')
        trust += (' && (test ! -e ' + shlex.quote(parent + '/operator_name.py') +
                  ' || /proc/boot/pathtrust ' + shlex.quote('!' + parent + '/operator_name.py') + ')')
        trust += ' && /proc/boot/pathtrust ' + shlex.quote('!' + path)
        output = self.remote(trust + ' && ' + ENV + '/usr/bin/python3.2 ' + shlex.quote(path) + ' ' + args, timeout)
        try:
            return json.loads(output)
        except ValueError:
            raise WorkflowError('invalid_device_response') from None

    @contextlib.contextmanager
    def stage(self, payload=False, diagnostic=None):
        if diagnostic not in (None, 'root') or (diagnostic and payload):
            raise WorkflowError('invalid_action')
        self.progress('package', 'working')
        verify_package()
        if diagnostic:
            verify_diagnostics()
        self.progress('package', 'done')
        # Root-v2 has no /var/rootdata. The generic privilege diagnostic must
        # work before choosing a Root-specific installation layout.
        path = ('/var/' if diagnostic else '/var/rootdata/') + 'q10_volte_stage_' + uuid.uuid4().hex[:12]
        names = (['root-probe.py'] if diagnostic == 'root' else
                 FILES + ['payload-manifest.json'] if payload else
                 ['device/native.py', 'device/profiles.py', 'device/device_info.py', 'device/compatibility.py',
                  'device/telecom_attach.py', 'device/telecom_dca.py', 'device/telecom_native.py',
                  'device/autostart_evidence.py', 'device/operator_name.py'])
        names += ['profile-request.json', 'stage-cleanup.py']
        local_request = private_root() / ('profile-stage-' + uuid.uuid4().hex + '.json')
        local_request.parent.mkdir(parents=True, exist_ok=True)
        local_request.write_bytes(profiles.canonical(self.request))
        created = False
        completed = False
        try:
            self.progress('connection', 'working')
            self.remote('test ! -e ' + shlex.quote(path) + ' && mkdir -m 700 ' + shlex.quote(path) +
                        ' && mkdir ' + shlex.quote(path + '/device') + ' ' + shlex.quote(path + '/driver'))
            created = True
            self.progress('connection', 'done')
            self.progress('transfer', 'working')
            for name in names:
                source = (local_request if name == 'profile-request.json' else
                          ROOT / 'tools/root_probe.py' if name == 'root-probe.py' else
                          ROOT / 'tools/stage_cleanup.py' if name == 'stage-cleanup.py' else
                          ROOT / (MANIFEST if name == 'payload-manifest.json' else name))
                self.process([self.scp, '-S', self.ssh, '-O', '-q'] + self.options + [str(source), self.host + ':' + path + '/' + name], 40)
            self.progress('transfer', 'done')
            yield path
            completed = True
        finally:
            local_request.unlink(missing_ok=True)
            if created and not completed:
                # A timed-out SSH child may still be reading this stage. Never
                # remove its inputs or retry a write while the outcome is unknown.
                self.progress('stage_cleanup', 'pending')
            if created and completed:
                try:
                    # BB10 lacks a shell rmdir. The helper verifies the exact
                    # generated tree first, then uses unlink / os.rmdir only.
                    result = self.execute(path + '/stage-cleanup.py', shlex.quote(json.dumps(names)))
                    if result.get('stage_removed') is not True:
                        raise WorkflowError('stage_cleanup_not_verified')
                except WorkflowError:
                    self.progress('stage_cleanup', 'pending')

    def inspect_stage(self, path):
        self.progress('preflight', 'working')
        report = self.execute(path + '/device/compatibility.py', '--request ' + shlex.quote(path + '/profile-request.json'))
        if report.get('schema') != 2 or report.get('profile_sha256') != profiles.fingerprint(self.request):
            raise WorkflowError('invalid_device_response')
        # Keep the historical request flag for an already accepted, identical
        # installed configuration. This is not consent to a new experiment.
        accepted = report.get('telecom_attach', {}).get('autostart_authorized') is True
        saved = profiles.request(self.profile, True)
        if (accepted and not self.request['allow_experimental'] and
                report.get('installation', {}).get('carrier_profile_sha256') == profiles.fingerprint(saved)):
            self.request = saved
            local = private_root() / ('accepted-request-' + uuid.uuid4().hex + '.json')
            local.parent.mkdir(parents=True, exist_ok=True)
            try:
                local.write_bytes(profiles.canonical(saved))
                self.process([self.scp, '-S', self.ssh, '-O', '-q'] + self.options +
                             [str(local), self.host + ':' + path + '/profile-request.json'], 40)
            finally:
                local.unlink(missing_ok=True)
            result = self.inspect_stage(path)
            result['use_installed_profile'] = True
            return result
        report['community_research'] = evidence_for(report)
        self.progress('preflight', 'done')
        return report

    def preflight(self):
        adapter = self.managed_adapter()
        if adapter:
            return adapter.inspect()
        with self.stage() as path:
            return self.inspect_stage(path)

    def managed_adapter(self):
        if not getattr(self, 'detect_managed', False):
            return None
        if not getattr(self, '_managed_adapter_checked', False):
            marker = self.remote('if test -d /var/bb10_volte; then echo UNIFIED_CARRIERS; '
                'elif test -d /var/q20_volte; then '
                'case "$(cat /pps/services/deviceproperties)" in *"modelnumber::SQC100-2"*) '
                'echo Q20_ACCEPTED_ADAPTER;; *) echo STANDARD;; esac; else echo STANDARD; fi', 15).strip()
            self._managed_adapter_checked = True
            self._managed_adapter_kind = marker
            self._managed_adapter = None
            if marker == 'UNIFIED_CARRIERS':
                from auto_carrier_managed import Adapter
                self._managed_adapter = Adapter(self)
            elif marker == 'Q20_ACCEPTED_ADAPTER':
                verify_package()
                from q20_managed import Adapter
                self._managed_adapter = Adapter(self)
        return self._managed_adapter

    def service(self, action):
        if action not in ('status', 'start', 'stop'):
            raise WorkflowError('invalid_action')
        adapter = self.managed_adapter()
        if adapter:
            return adapter.service(action)
        result = self.remote('/proc/boot/pathtrust ' + shlex.quote('!' + BASE + '/device/run.sh') +
                             ' && /bin/sh ' + shlex.quote(BASE + '/device/run.sh') + ' ' + action, 120)
        try:
            return json.loads(result)
        except ValueError:
            raise WorkflowError('invalid_device_response') from None

    def install(self, mode='install', start=False):
        if mode not in ('install', 'update'):
            raise WorkflowError('invalid_action')
        adapter = self.managed_adapter()
        if adapter:
            raise WorkflowError('unified_already_installed' if self._managed_adapter_kind == 'UNIFIED_CARRIERS'
                                else 'q20_managed_existing_only')
        with self.stage(payload=True) as path:
            report = self.inspect_stage(path)
            if not report.get('can_' + mode):
                raise WorkflowError('preflight_blocked', report)
            self.progress('install', 'working')
            installed = self.execute(path + '/device/install.py', mode + ' ' + shlex.quote(path), 120)
            if installed.get('installed') is not True:
                raise WorkflowError('installation_not_verified')
            if self.profile.get('lte_attach'):
                self.backup_telecom_plan(installed.get('telecom_plan'))
            self.progress('install', 'done')
            self.progress('verify', 'working')
            after = self.inspect_stage(path)
            if (after['installation'].get('payload_verified') is not True or
                    after['installation'].get('version') != verify_package()['version'] or
                    after['installation'].get('carrier_profile_sha256') != profiles.fingerprint(self.request) or
                    after['installation']['state'] != 'stopped'):
                raise WorkflowError('installation_not_verified', after)
            self.progress('verify', 'done')
        result = {'installed': True, 'mode': mode, 'preflight': after, 'call_acceptance': 'pending'}
        if start:
            result.update(self.action('start'))
        return result

    def backup_telecom_plan(self, plan):
        """Back up exact original DCA bytes before acknowledging any radio write."""
        import telecom_attach
        import telecom_dca
        try:
            folder = plan['folder']
            if not re.fullmatch(re.escape(BASE) + r'/state/telecom-attach-[a-f0-9]{16}', folder):
                raise ValueError('plan path')
            destination = private_root() / ('telecom-backup-' + uuid.uuid4().hex)
            destination.mkdir(parents=True)
            for name in ['plan.json'] + [s + '.original' for s in telecom_dca.SOURCES]:
                self.process([self.scp, '-S', self.ssh, '-O', '-q'] + self.options +
                             [self.host + ':' + folder + '/' + name, str(destination / name)], 40)
            raw = (destination / 'plan.json').read_bytes()
            value = json.loads(raw)
            digest = hashlib.sha256(raw).hexdigest()
            if (value['owner'] != telecom_attach.OWNER or digest != plan['plan_sha256'] or
                    value['profile_sha256'] != profiles.fingerprint(self.request) or
                    set(value['files']) != set(telecom_dca.SOURCES)):
                raise ValueError('plan receipt')
            for name, item in value['files'].items():
                if hashlib.sha256((destination / (name + '.original')).read_bytes()).hexdigest() != item['original_sha256']:
                    raise ValueError('original backup')
            receipt = {'owner': telecom_attach.OWNER, 'plan_sha256': digest, 'all_original_hashes_verified': True}
            local = destination / 'desktop-backup-receipt.json'
            local.write_bytes(profiles.canonical(receipt))
            self.process([self.scp, '-S', self.ssh, '-O', '-q'] + self.options +
                         [str(local), self.host + ':' + folder + '/desktop-backup-receipt.json'], 40)
        except (KeyError, ValueError, TypeError, OSError):
            raise WorkflowError('telecom_backup_not_verified') from None

    def wait_registration(self, timeout=None):
        timeout = self.profile['runtime']['registration_wait_seconds'] if timeout is None else timeout
        deadline = time.monotonic() + timeout
        self.progress('registration', 'working')
        state = {}
        while time.monotonic() < deadline:
            state = public_status(self.service('status'))
            if registered(state):
                self.progress('registration', 'done')
                return {'registration': 'verified', 'status': state, 'call_acceptance': 'pending'}
            if state['phase'] in ('error', 'error_restored', 'cleanup_required', 'native_exited'):
                raise WorkflowError('service_needs_attention', state)
            time.sleep(self.profile['runtime']['poll_seconds'])
        self.progress('registration', 'pending')
        return {'registration': 'pending', 'status': state, 'call_acceptance': 'pending'}

    def action(self, action):
        adapter = self.managed_adapter()
        if adapter:
            return adapter.action(action)
        if action == 'collect':
            return self.collect()
        if action not in ('status', 'start', 'stop', 'enable', 'disable', 'uninstall'):
            raise WorkflowError('invalid_action')
        report = self.preflight()
        installed = report['installation']['state']
        if installed not in ('stopped', 'busy', 'recovery_required'):
            raise WorkflowError('installation_needs_inspection', report)
        if action == 'status':
            result = public_status(self.service('status'))
            return {'status': result, 'registered': registered(result), 'preflight': report}
        if report.get('can_restore') is False:
            raise WorkflowError('provider_lifecycle_needs_adaptation', report)
        if action == 'enable' and not report.get('can_enable'):
            raise WorkflowError('preflight_blocked', report)
        if action == 'enable' and report.get('telecom_attach', {}).get('autostart_authorized') is True:
            self.execute(BASE + '/device/install.py', 'enable')
            return {'enabled': True, 'preflight': report, 'registration_not_restarted': True}
        if action in ('start', 'enable'):
            if report['installation'].get('carrier_profile_sha256') != profiles.fingerprint(self.request):
                raise WorkflowError('profile_update_required', report)
            if not report.get('can_start'):
                if action == 'start' and installed == 'busy':
                    state = public_status(self.service('status'))
                    return {'status': state, 'registration': 'verified' if registered(state) else 'pending',
                            'already_started': True, 'call_acceptance': 'pending'}
                raise WorkflowError('preflight_blocked', report)
            self.progress('start', 'working')
            if action == 'enable' or self.profile['runtime']['autostart']:
                self.execute(BASE + '/device/install.py', 'enable')
            if action == 'enable':
                self.progress('start', 'done')
                return {'enabled': True}
            self.service('start')
            self.progress('start', 'done')
            return self.wait_registration()
        self.progress('restore', 'working')
        if action in ('disable', 'uninstall'):
            self.execute(BASE + '/device/install.py', action, 270)
        else:
            self.service('stop')
            deadline = time.monotonic() + 130
            while time.monotonic() < deadline:
                status = public_status(self.service('status'))
                if not status['manager_alive']:
                    break
                time.sleep(2)
            else:
                raise WorkflowError('restore_pending')
        after = self.preflight()
        clean = next(c for c in after['checks'] if c['id'] == 'baseline')['status'] == 'pass'
        if not clean or (action != 'uninstall' and after['installation']['state'] != 'stopped'):
            raise WorkflowError('restore_needs_inspection', after)
        self.progress('restore', 'done')
        return {'action': action, 'restored': True, 'preflight': after}

    def collect(self):
        folder = private_root() / datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        folder.mkdir(parents=True, exist_ok=False, mode=0o700)
        if sys.platform == 'win32':
            from preparation_cache import restrict_windows_acl
            restrict_windows_acl(folder, directory=True)
        self.process([self.scp, '-S', self.ssh, '-O', '-q', '-r'] + self.options + [self.host + ':' + BASE + '/state', str(folder)], 60)
        self.process([self.scp, '-S', self.ssh, '-O', '-q'] + self.options + [self.host + ':' + BASE + '/installation.json', str(folder / 'installation.json')], 30)
        return {'private_logs_saved': str(folder), 'share_publicly': False}
