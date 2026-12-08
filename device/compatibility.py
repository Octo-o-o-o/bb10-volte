"""Versioned, fail-closed Q10 preflight. Python 3.2; no changes on import/probe.

Only allowlisted facts leave the phone. SIM identities are evaluated locally and
are never included in a report, exception, fingerprint or installation receipt.
"""
import ctypes
import json
import os
import re
import sys
import time

import native as n
import profiles
import device_info

PROFILE = profiles.DEFAULT['id']
OWNER = 'q10-unicom-volte-v1'
BASE = '/var/rootdata/q10_volte'
ADDON = '/var/addons/q10-unicom-volte'
LEGACY_FILES = {'device/install.py', 'device/service.py', 'device/native.py',
                'device/ims_image.py', 'device/radio_api.py', 'device/run.sh',
                'device/addon-start.sh', 'driver/devnp-volte_swcrypto_probe.so'}
V02_FILES = LEGACY_FILES | {'device/compatibility.py'}
V03_FILES = V02_FILES | {'device/profiles.py', 'device/device_info.py'}
V04_FILES = V03_FILES | {'device/telecom_attach.py', 'device/telecom_dca.py', 'device/telecom_native.py'}
V04_AUTH_FILES = V04_FILES | {'device/autostart_evidence.py'}
FILES = V04_AUTH_FILES | {'device/operator_name.py', 'device/operator-name-start.sh'}
RADIO = '/pps/services/cellular/radioctrl/status_public'
CELL_RADIO = '/pps/services/cellular/radioctrl/status_cell_public'
DATA = '/pps/services/cds/cnice/status'
DATA_SETTINGS = '/pps/services/cds/cnice/status_persistent'
NETWORK_FLAGS = ('radio_on', 'lte', 'apn_matches', 'data_connected',
                 'radio_read_error', 'data_read_error', 'network_read_error',
                 'internet_present', 'internet_enabled', 'internet_connectable', 'internet_active',
                 'data_settings_read_error', 'emergency_service', 'lte_data_service',
                 'stock_apn_bootstrap_eligible', 'roaming', 'serving_home_operator',
                 'lte_bands_disabled')
NETWORK_NUMBERS = {'network_service': 0xffffffff, 'lte_active_band_mask': 0xffffffffffffffff,
                   'lte_band_capability_mask': 0xffffffffffffffff}
NETWORK_ENUMS = ('data_services_status', 'data_service_mode', 'data_roaming_mode')
PUBLIC_APNS = ('ctnet', 'ctlte', 'cmnet', 'cmwap', '3gnet', 'wonet', 'uninet',
               'lte.ktfwing.com', 'alwayson.ktfwing.com')
CONFIGURATION_FLAGS = ('ims_override_absent', 'probe_override_absent', 'cdsc_directory_empty',
                       'voice_override_absent', 'ims_profiles_absent', 'ims_networks_absent',
                       'ims_services_absent', 'ims_domain_default', 'cdsc_selection_default')
NATIVE_BASELINE_FIELDS = ('voice_policy', 'crypto', 'ims_count', 'vpn_count')
DIAGNOSTIC_VALUES = {
    'ims_state': (str, ('connected', 'disconnected', 'idle')),
    'ims_ran': (str, ('LTE', 'WLAN')),
    'allow_volte_provisioning': (int, (0, 1)),
    'engineering_voice_override': (str, ('2', '3', '4', '5', '6')),
    'dca_voice_preference': (int, (0, 1, 2, 3)),
    'use_preconditions': (int, (0, 1)),
}


def public_incoming_diagnostics(values):
    values = values if isinstance(values, dict) else {}
    result = {'scope': 'configuration_observation_only', 'call_acceptance': 'not_assessed'}
    for key, (kind, allowed) in DIAGNOSTIC_VALUES.items():
        value = values.get(key)
        result[key] = value if type(value) is kind and value in allowed else None
    return result


def public_flags(values, keys):
    values = values if isinstance(values, dict) else {}
    return {key: values.get(key) if type(values.get(key)) is bool else None for key in keys}


def network_service_flags(value):
    """Decode the native bitmap, never compare it to one isolated flag value."""
    valid = type(value) is int and 0 <= value <= 0xffffffff
    return {'emergency_service': bool(value & 0x1) if valid else None,
            'lte_data_service': bool(value & 0x200000) if valid else None}


def plmn_pair(value):
    if not isinstance(value, dict):
        return None
    mcc, mnc = str(value.get('mcc') or ''), str(value.get('mnc') or '')
    if profiles.match(r'[0-9]{3}', mcc) and profiles.match(r'[0-9]{2,3}', mnc):
        return mcc, mnc
    return None


def home_operator(sim_mcc, sim_mnc, srv_mcc, srv_mnc):
    """True/False when both PLMNs are known. None when the SIM is not a 460 operator group."""
    if sim_mcc != '460' or not sim_mnc or not srv_mcc or not srv_mnc:
        return None
    home_group = next((mncs for mncs in profiles.OPERATOR_MNCS.values() if sim_mnc in mncs), ())
    if not home_group:
        return None
    return srv_mcc == '460' and srv_mnc in home_group


def serving_pair_from_attrs(attrs):
    """Serving PLMN from serving_network, else a serving cell_info entry. No cell IDs."""
    pair = plmn_pair(n.value(attrs, 'serving_network', {}))
    if pair:
        return pair
    cells = n.value(attrs, 'cell_info', [])
    if isinstance(cells, dict):
        cells = [cells]
    if not isinstance(cells, list):
        return None
    for item in cells:
        if not isinstance(item, dict) or item.get('serving') is not True:
            continue
        info = item.get('info') if isinstance(item.get('info'), dict) else item
        found = plmn_pair(info)
        if found:
            return found
    return None


def decode_lte_bands(mask):
    """Decode a validated 64-bit 3GPP LTE band bitmap into 1-indexed band numbers."""
    if type(mask) is not int or not 0 < mask <= 0xffffffffffffffff:
        return []
    return [bit + 1 for bit in range(64) if mask & (1 << bit)]


def lte_bands_disabled(values):
    """True only when radio is ON, not on LTE, and modem reports zero LTE band capability.

    Note: on BB10 10.3.3.3216, radioctrl active_bands['lte'] reflects the
    currently camped serving band (0 whenever camped on 3G/2G or searching),
    so active_bands['lte'] == 0 with cap > 0 is normal and must NOT alert.
    """
    if values.get('radio_read_error') is True:
        return None
    if values.get('radio_on') is None or values.get('lte') is None:
        return None
    cap = values.get('lte_band_capability_mask')
    if type(cap) is not int or not (0 <= cap <= 0xffffffffffffffff):
        return None
    return bool(values.get('radio_on') is True and values.get('lte') is False and cap == 0)


def public_network_diagnostics(values):
    values = values if isinstance(values, dict) else {}
    result = public_flags(values, NETWORK_FLAGS)
    for key, maximum in NETWORK_NUMBERS.items():
        value = values.get(key)
        result[key] = value if type(value) is int and 0 <= value <= maximum else None
    for key in NETWORK_ENUMS:
        value = values.get(key)
        result[key] = value if isinstance(value, str) and value in ('ON', 'OFF') else None
    scan_mode = values.get('scan_mode')
    result['scan_mode'] = scan_mode if isinstance(scan_mode, str) and scan_mode in ('AUTO', 'MANUAL') else None
    result.update(network_service_flags(result['network_service']))
    result['lte_active_bands'] = decode_lte_bands(result['lte_active_band_mask'])
    result['lte_capability_bands'] = decode_lte_bands(result['lte_band_capability_mask'])
    result['lte_bands_disabled'] = lte_bands_disabled(result)
    apn = values.get('observed_data_apn')
    result['observed_data_apn'] = apn if apn in PUBLIC_APNS + ('other',) else 'unknown'
    result['scope'] = 'snapshot_only_not_registration_or_band_proof'
    return result


def public_baseline(values):
    """Bound numeric observations and exclude exception text and arbitrary data."""
    def number(value, low, high):
        return value if type(value) is int and low <= value <= high else None
    crypto = values.get('crypto')
    crypto = crypto if isinstance(crypto, dict) else {}
    result = {'voice_policy': number(values.get('voice_policy'), 0, 255),
              'crypto': {key: number(crypto.get(key), -2147483648, 2147483647)
                         for key in ('swcr_id', 'crypto_support')},
              'ims_count': number(values.get('ims_count'), 0, 65535),
              'vpn_count': number(values.get('vpn_count'), 0, 65535)}
    result.update(public_flags(values, ('clean_configuration', 'native_read_error')))
    return result


def public_native_read_status(values):
    values = values if isinstance(values, dict) else {}
    return {key: values.get(key) if values.get(key) in ('read', 'failed', 'not_checked') else 'unknown'
            for key in NATIVE_BASELINE_FIELDS}


def baseline_diagnostics(values):
    """Explain every existing gate without changing installation eligibility.

    This also accepts older report observations: missing details remain unknown.
    Read failures are per probe, so one failure cannot erase the other readings.
    """
    baseline = public_baseline(values)
    read_status = values.get('native_read_status', {})
    read_status = read_status if isinstance(read_status, dict) else {}
    rows = []
    def add(key, actual, expected, source=None):
        read = read_status.get(source) if source else None
        reason = ('read_failed' if read == 'failed' else 'not_checked' if read == 'not_checked'
                  else 'unavailable' if actual is None else 'observed')
        if reason != 'observed':
            actual = None
        status = 'unknown' if actual is None else 'pass' if actual == expected else 'wait'
        rows.append({'id': key, 'status': status, 'actual': actual,
                     'expected': expected, 'reason': reason})
    add('voice_policy', baseline['voice_policy'], 0, 'voice_policy')
    add('crypto_swcr_id', baseline['crypto']['swcr_id'], -1, 'crypto')
    add('crypto_support', baseline['crypto']['crypto_support'], 0, 'crypto')
    add('ims_count', baseline['ims_count'], 0, 'ims_count')
    add('vpn_count', baseline['vpn_count'], 0, 'vpn_count')
    # Old reports omit the flag on success. Only infer success from complete reads.
    error = baseline['native_read_error']
    if error is None and all(row['actual'] is not None for row in rows):
        error = False
    add('native_read_error', error, False)
    add('clean_configuration', baseline['clean_configuration'], True)
    configuration = public_flags(values.get('configuration_diagnostics'), CONFIGURATION_FLAGS)
    for key in CONFIGURATION_FLAGS:
        add(key, configuration[key], True)
    return rows


def autostart_supported(device, profile):
    # Issue #1 reports a boot-animation hang on community variants. Only the
    # existing Q10/carrier baseline has this project's normal-reboot acceptance.
    return device.get('hardware_tested') is True and profiles.baseline_parameters(profile)


def incoming_diagnostics():
    """Read configuration hints only; never infer incoming-call readiness.

    Fixed enums keep identities, arbitrary PPS text and exception details out
    of exported reports. An absent/malformed field is unknown, not disabled.
    """
    def object_at(path):
        try:
            return n.attrs(n.read(path))
        except (IOError, OSError, ValueError, TypeError):
            return {}

    def field(attrs, key, allowed, kind):
        try:
            value = n.value(attrs, key)
            return value if type(value) is kind and value in allowed else None
        except (ValueError, TypeError, AttributeError):
            return None

    ims = object_at('/pps/services/ims/status_public')
    engineering = object_at('/pps/services/escreens/config')
    dca = object_at('/pps/services/carrier_config/radio_common/cellular_protocol_configuration')
    ir92 = object_at('/pps/services/carrier_config/ims/ir92')
    ran = field(ims, 'default_ran', ('LTE', 'lte', 'WLAN', 'wlan'), str)
    raw_precond = None
    try:
        v = n.value(ir92, 'UsePreconditions')
        if type(v) is bool:
            raw_precond = 1 if v else 0
        elif type(v) is int and v in (0, 1):
            raw_precond = v
    except (ValueError, TypeError, AttributeError):
        raw_precond = None
    return {'scope': 'configuration_observation_only', 'call_acceptance': 'not_assessed',
            'ims_state': field(ims, 'status', ('connected', 'disconnected', 'idle'), str),
            'ims_ran': ran.upper() if ran else None,
            'allow_volte_provisioning': field(ims, 'allowVoLteProvisioning', (0, 1), int),
            'engineering_voice_override': field(engineering, 'voice_domain_preference_EUTRAN_override',
                                                ('2', '3', '4', '5', '6'), str),
            'dca_voice_preference': field(dca, 'voice_domain_preference_EUTRAN', (0, 1, 2, 3), int),
            'use_preconditions': raw_precond}


def read_network(profile=None):
    """Return derived facts, never IMSI/ICCID/IMEI or the raw PPS objects."""
    p = profiles.validate(profiles.default() if profile is None else profile)
    result = {}
    try:
        card = n.attrs(n.read('/pps/services/cellular/uicc/card0/status_private'))
        result['sim_state'] = n.value(card, 'uicc_state', {}).get('state')
        result['sim_type'] = n.value(card, 'uicc_type')
        home = n.value(card, 'hplmn', {})
        result['mcc'], result['mnc'] = home.get('mcc'), home.get('mnc')
        restricted = n.attrs(n.read('/pps/services/cellular/uicc/card0/status_restricted'))
        result['identity_matches'] = profiles.identity_matches(str(n.value(restricted, 'imsi')), result['mcc'], result['mnc'])
    except (IOError, OSError, ValueError, TypeError, AttributeError, KeyError):
        result['sim_read_error'] = True
    try:
        radio = n.attrs(n.read(RADIO))
        result.update(radio_on=n.value(radio, 'power_status') == 'ON',
                      lte=n.value(radio, 'network_technology') == ['lte'])
        result['network_service'] = n.value(radio, 'network_service')
        roaming = n.value(radio, 'roaming')
        if type(roaming) is bool:
            result['roaming'] = roaming
        scan_mode = n.value(radio, 'scan_mode')
        if isinstance(scan_mode, str) and scan_mode in ('AUTO', 'MANUAL'):
            result['scan_mode'] = scan_mode
        pair = serving_pair_from_attrs(radio)
        if pair is None:
            try:
                pair = serving_pair_from_attrs(n.attrs(n.read(CELL_RADIO)))
            except (IOError, OSError, ValueError, TypeError, AttributeError, KeyError):
                pair = None
        if pair and result.get('mcc') == '460' and result.get('mnc'):
            home = home_operator(result['mcc'], result['mnc'], pair[0], pair[1])
            if home is not None:
                result['serving_mcc'], result['serving_mnc'] = pair
                result['serving_home_operator'] = home
        for key, source in (('lte_active_band_mask', 'active_bands'),
                            ('lte_band_capability_mask', 'band_capability')):
            bands = n.value(radio, source, {})
            result[key] = bands.get('lte') if isinstance(bands, dict) else None
    except (IOError, OSError, ValueError, TypeError, AttributeError, KeyError):
        result['radio_read_error'] = result['network_read_error'] = True
    try:
        data = n.attrs(n.read(DATA))
        result['data_services_status'] = n.value(data, 'data_services_status')
        result['internet_present'] = 'internet' in data
        internet = n.value(data, 'internet', {})
        # Inactive services can omit APN/connected. Enabled/active are NOT
        # substitutes for the live connected field and must never grant access.
        for key in ('enabled', 'connectable', 'active'):
            value = internet.get(key)
            result['internet_' + key] = value if type(value) is bool else None
        apn = internet.get('apn')
        norm_apn = profiles.normalize_apn(apn)
        present = bool(norm_apn)
        connected = internet.get('connected')
        profile_apns = set(item.lower() for item in p['carrier']['data_apns'])
        auto_apn = 'auto' in profile_apns and 'experimental' in p
        matched = (profiles.match(profiles.APN_RE, norm_apn) if auto_apn else norm_apn in profile_apns) if present else None
        result.update(apn_matches=matched,
                      data_connected=connected if type(connected) is bool else None,
                      observed_data_apn=norm_apn if norm_apn in PUBLIC_APNS else 'other' if present else 'unknown')
    except (IOError, OSError, ValueError, TypeError, AttributeError, KeyError):
        result['data_read_error'] = result['network_read_error'] = True
    cdsc_xml = None
    try:
        settings = n.attrs(n.read(DATA_SETTINGS))
        result['data_service_mode'] = n.value(settings, 'data_service_mode')
        roaming_mode = n.value(settings, 'data_roaming_mode')
        if isinstance(roaming_mode, str) and roaming_mode in ('ON', 'OFF'):
            result['data_roaming_mode'] = roaming_mode
        cdsc_xml = settings.get('cdsc_xml')
    except (IOError, OSError, ValueError, TypeError, AttributeError, KeyError):
        # An optional setting read cannot erase a successful live observation.
        result['data_settings_read_error'] = True
    result['stock_apn_bootstrap_eligible'] = False
    mcc, mnc = result.get('mcc'), result.get('mnc')
    exp_default_bootstrap = (
        p.get('experimental', {}).get('allow_stock_default_xml') is True and
        p['carrier']['stock_config'] in ('auto', '0') and
        any(item != 'auto' for item in p['carrier']['data_apns'])
    )
    if (not result.get('network_read_error') and not result.get('data_settings_read_error') and
            not result.get('apn_matches') and
            result.get('data_service_mode') == 'ON' and cdsc_xml in (None, ':', '') and
            ((mcc, mnc) in profiles.STOCK_FALLBACK_TEMPLATES or exp_default_bootstrap) and
            mcc == p['carrier']['mcc'] and mnc in p['carrier']['mncs']):
        try:
            cm = n.attrs(n.read('/pps/services/carriermanager/status_private'))
            home = n.value(cm, 'true_home_carrier', {})
            preloaded = home.get('preloadedConfigFile')
            if (home.get('mcc') == int(mcc) and home.get('mnc') == int(mnc) and
                    not home.get('downloadedConfigFile')):
                if preloaded in (None, '', profiles.STOCK_DEFAULT_CONFIG_PATH):
                    if preloaded != profiles.STOCK_DEFAULT_CONFIG_PATH or (
                            not os.path.islink(preloaded) and
                            n.digest(n.read(preloaded)) == profiles.STOCK_DEFAULT_CONFIG_SHA256):
                        result['stock_apn_bootstrap_eligible'] = True
                elif (exp_default_bootstrap and result.get('data_connected') is True and
                        not os.path.islink(profiles.STOCK_DEFAULT_CONFIG_PATH) and
                        n.digest(n.read(profiles.STOCK_DEFAULT_CONFIG_PATH)) == profiles.STOCK_DEFAULT_CONFIG_SHA256):
                    result['stock_apn_bootstrap_eligible'] = True
        except (IOError, OSError, ValueError, TypeError, AttributeError, KeyError):
            pass
    result.update(public_network_diagnostics(result))
    return result


def network_checks(s, profile=None):
    p = profiles.validate(profiles.default() if profile is None else profile)
    checks = []
    def add(key, status, code):
        checks.append({'id': key, 'status': status, 'code': code})
    ready = s.get('sim_state') == 'READY' and not s.get('sim_read_error')
    add('sim', 'pass' if ready else 'wait', 'sim_ready' if ready else 'sim_unavailable')
    if ready:
        carrier = s.get('mcc') == p['carrier']['mcc'] and s.get('mnc') in p['carrier']['mncs']
        add('carrier', 'pass' if carrier else 'adapt', 'carrier_matches_profile' if carrier else 'carrier_not_profiled')
        kind = s.get('sim_type')
        allow_isim = bool(p.get('experimental', {}).get('allow_isim'))
        supported = isinstance(kind, int) and bool(kind & 2) and (allow_isim or not bool(kind & 16))
        route_code = ('usim_with_isim_experimental' if supported and bool(kind & 16) else
                      'usim_without_isim' if supported else 'sim_route_not_profiled')
        add('sim_route', 'pass' if supported else 'adapt', route_code)
        if carrier and supported:
            add('identity', 'pass' if s.get('identity_matches') else 'adapt',
                'identity_layout_matches' if s.get('identity_matches') else 'identity_layout_unknown')
    # Native service values are a bitmap. VoPS/concurrency capabilities may
    # coexist with EMERGENCY and must never substitute for normal LTE data.
    flags = network_service_flags(s.get('network_service'))
    emergency = flags['emergency_service'] is True
    radio_data = flags['emergency_service'] is False and flags['lte_data_service'] is True
    online = s.get('radio_on') and s.get('lte') and radio_data
    bands_off = lte_bands_disabled(s) is True
    add('lte', 'pass' if online else 'wait',
        'lte_emergency_only' if emergency else
        'lte_bands_disabled' if bands_off else
        'lte_not_ready' if not s.get('radio_on') or not s.get('lte') else
        'lte_service_unknown' if flags['lte_data_service'] is None else
        'lte_data_unavailable' if not radio_data else 'lte_ready')
    services_off = s.get('data_services_status') == 'OFF' or s.get('data_service_mode') == 'OFF'
    inactive = any(s.get(key) is False for key in
                   ('internet_present', 'internet_enabled', 'internet_connectable', 'internet_active'))
    bootstrap = (s.get('stock_apn_bootstrap_eligible') is True and
                 s.get('data_service_mode') == 'ON' and
                 not s.get('network_read_error') and
                 not s.get('data_settings_read_error') and
                 online)
    data = (s.get('apn_matches') is True and s.get('data_connected') is True and
            not s.get('network_read_error') and not services_off and not inactive and radio_data)
    code = ('data_apn_ready' if data else
            'data_apn_bootstrap_pending' if bootstrap else
            'data_apn_state_unknown' if s.get('network_read_error') else
            'data_services_off' if services_off else
            'data_internet_inactive' if inactive else
            'data_network_emergency_only' if emergency else
            'data_network_service_unknown' if flags['lte_data_service'] is None else
            'data_network_unavailable' if not radio_data else
            'data_apn_profile_mismatch' if s.get('apn_matches') is False else
            'data_apn_disconnected' if s.get('apn_matches') is True and s.get('data_connected') is False else
            'data_apn_state_unknown')
    add('apn', 'pass' if (data or bootstrap) else 'wait', code)
    return checks


def network_state(s, profile=None):
    checks = network_checks(s, profile)
    return ('needs_adaptation' if any(c['status'] == 'adapt' for c in checks) else
            'not_ready' if any(c['status'] != 'pass' for c in checks) else 'ready')


def installed_state():
    """Validate ownership and every installed byte before permitting an update."""
    if not os.path.lexists(BASE):
        return {'state': 'absent' if not os.path.lexists(ADDON) else 'conflict'}
    result = {'state': 'conflict'}
    try:
        for path in (BASE, BASE + '/device', BASE + '/driver', BASE + '/state',
                     BASE + '/runtime', BASE + '/runtime/carrier', ADDON,
                     ADDON + '/init', ADDON + '/data'):
            if not os.path.isdir(path) or os.path.islink(path):
                return result
        if os.path.lexists(BASE + '/install-transaction.json'):
            return {'state': 'interrupted'}
        if any(os.path.islink(BASE + '/' + name) for name in
               ('installation.json', 'enabled', 'state/journal.json', 'state/lock.json')):
            return result
        manifest = json.loads(n.read(BASE + '/installation.json').decode('ascii'))
        names = set(manifest['files'])
        if manifest['owner'] != OWNER or names not in (LEGACY_FILES, V02_FILES, V03_FILES, V04_FILES, V04_AUTH_FILES, FILES):
            return result
        for name, expected in manifest['files'].items():
            path = BASE + '/' + name
            if os.path.islink(path) or n.digest(n.read(path)) != expected:
                return result
        if (os.path.islink(ADDON + '/init/start.sh') or
                n.digest(n.read(ADDON + '/init/start.sh')) != manifest['files']['device/addon-start.sh']):
            return result
        result = {'state': 'stopped', 'version': manifest.get('version'),
                  'enabled': os.path.isfile(BASE + '/enabled'), 'payload_verified': True,
                  'current_profile': names == FILES}
        if names in (V03_FILES, V04_FILES, V04_AUTH_FILES, FILES):
            if os.path.islink(BASE + '/carrier-profile.json'):
                return {'state': 'conflict'}
            request = profiles.installed_request(BASE)
            result['carrier_profile_sha256'] = profiles.fingerprint(request)
            result['carrier_profile_id'] = request['profile']['id']
        if os.path.exists(BASE + '/state/lock.json'):
            # Never delete a stale/unknown lock from a preflight.
            result['state'] = 'busy'
        elif os.path.isfile(BASE + '/state/journal.json'):
            journal = json.loads(n.read(BASE + '/state/journal.json').decode('ascii'))
            if journal.get('owner') != OWNER or journal.get('original_voice_policy') != 0:
                return {'state': 'conflict'}
            if not journal.get('restore_completed'):
                result['state'] = 'recovery_required'
        return result
    except (IOError, OSError, ValueError, TypeError, KeyError):
        return {'state': 'conflict'}


def configuration_diagnostics():
    """Observe the existing baseline gates; export only fixed boolean fields.

    A non-default field does not establish who changed it or whether it is
    harmful. Never delete an override or reset a user's APN from a probe.
    """
    result = dict((key, None) for key in CONFIGURATION_FLAGS)
    for key, path in (('ims_override_absent', '/var/ims/carrier/imsconfig_user.xml'),
                      ('probe_override_absent', '/pps/volte_probe')):
        try:
            result[key] = not os.path.lexists(path)
        except (IOError, OSError):
            pass
    try:
        result['cdsc_directory_empty'] = not bool(os.listdir('/var/radio/cdsc'))
    except (IOError, OSError):
        pass
    fields = {
        '/pps/services/carrier_config/radio_common/cellular_protocol_configuration':
            [('voice_domain_preference_EUTRAN', 'voice_override_absent', (None,))],
        '/pps/services/carrier_config/ims/ims':
            [('IMS_profilesV2', 'ims_profiles_absent', (None,)),
             ('supported_networks', 'ims_networks_absent', (None,)),
             ('IMS_services', 'ims_services_absent', (None,)),
             ('Home_network_domain_name', 'ims_domain_default', (None, ':'))],
        '/pps/services/cds/cnice/status_persistent':
            [('cdsc_xml', 'cdsc_selection_default', (':',))],
    }
    for path, entries in fields.items():
        try:
            attrs = n.attrs(n.read(path))
            for key, label, allowed in entries:
                result[label] = attrs.get(key) in allowed
        except (IOError, OSError, ValueError, TypeError, AttributeError):
            pass
    return result


def pristine_configuration():
    return all(value is True for value in configuration_diagnostics().values())


def observe(profile=None):
    p = profiles.validate(profiles.default() if profile is None else profile)
    s = read_network(p)
    s['root_ready'] = os.geteuid() == 0 and os.path.isfile('/tmp/root.done')
    s['arm32_qnx'] = ctypes.sizeof(ctypes.c_void_p) == 4 and os.uname()[0] == 'QNX'
    try:
        s.update(device_info.read_identity())
    except (IOError, OSError, ValueError, TypeError):
        pass
    s['incoming_diagnostics'] = incoming_diagnostics()
    s['native_hashes'] = {}
    s['native_sha256'] = {}
    for path, expected in n.STOCK_HASHES.items():
        try:
            digest = n.digest(n.read(path))
            s['native_hashes'][path] = digest == expected
            s['native_sha256'][path] = digest
        except (IOError, OSError):
            s['native_hashes'][path] = False
    if profiles.trial_target(p):
        import telecom_native
        s['trial_native_hashes'] = dict(s['native_hashes'])
        s['trial_native_sha256'] = dict(s['native_sha256'])
        for path, expected in (('/radio/bin/qct_rrm', telecom_native.QCT_HASH),
                               ('/usr/sbin/dca', telecom_native.DCA_HASH)):
            try:
                digest = n.digest(n.read(path))
                s['trial_native_hashes'][path] = digest == expected
                s['trial_native_sha256'][path] = digest
            except (IOError, OSError, ValueError):
                s['trial_native_hashes'][path] = False
        try:
            board = n.value(n.attrs(n.read('/pps/services/hw_info/inventory')), 'Board_Type')
            if isinstance(board, str) and re.match(r'\A[A-Z0-9_]{3,32}\Z', board):
                s['trial_observed_board'] = board
        except (IOError, OSError, ValueError, TypeError, AttributeError):
            pass
    s['installation'] = installed_state()
    try:
        s['carrier_template'], _ = profiles.carrier_template(p, s.get('mcc'), s.get('mnc'))
        s['carrier_template_ready'] = True
    except Exception as error:
        s['carrier_template_ready'] = False
        if str(error) == 'downloaded_carrier_config_present':
            s['carrier_template_error'] = 'downloaded_carrier_config_present'
    # Never call native ARM functions on a different build, host or privilege level.
    s['native_read_status'] = dict((key, 'not_checked') for key in NATIVE_BASELINE_FIELDS)
    trial_images_ready = (not profiles.trial_target(p) or
                          all(value is True for value in s.get('trial_native_hashes', {}).values()) and
                          set(s.get('trial_native_hashes', {})) == set(n.STOCK_HASHES) | {'/radio/bin/qct_rrm', '/usr/sbin/dca'})
    if s['root_ready'] and device_info.engine_matches(s) and trial_images_ready:
        s['configuration_diagnostics'] = configuration_diagnostics()
        s['clean_configuration'] = all(value is True for value in s['configuration_diagnostics'].values())
        s['native_read_error'] = False
        for key, read in (('voice_policy', n.voice_policy), ('crypto', n.crypto_policy),
                          ('ims_count', lambda: len(n.ims_pids())),
                          ('vpn_count', lambda: len(n.active_vpn_sessions()))):
            try:
                s[key] = read()
                s['native_read_status'][key] = 'read'
            except Exception:
                s['native_read_status'][key] = 'failed'
                s['native_read_error'] = True
        if p.get('lte_attach'):
            import telecom_attach
            s['telecom_attach'] = telecom_attach.observe(BASE)
            try:
                import autostart_evidence
                s['telecom_attach'].update(autostart_evidence.observe(BASE, p))
            except ImportError:
                pass
            try:
                import operator_name
                s['operator_display'] = operator_name.observe()
            except ImportError:
                pass
    return s


def evaluate(s, profile=None, allow_experimental=False):
    req = profiles.request(profile, allow_experimental)
    p = req['profile']
    device = device_info.identify(s)
    checks = []
    def check(key, passed, code, failure='block'):
        checks.append({'id': key, 'status': 'pass' if passed else failure, 'code': code})
    check('model', device['recognized'], 'device_identified' if device['recognized'] else 'device_identity_unknown')
    # Also reject imported/old trial profiles and generic profiles for a closed
    # actual SIM route. Keep restoration available for historical installations.
    if (profiles.carrier_adaptation_blocked(device['variant'], s.get('mcc'), (s.get('mnc'),)) or
            profiles.carrier_adaptation_blocked(device['variant'], p['carrier']['mcc'], p['carrier']['mncs'])):
        check('operator_support', False, 'operator_not_supported')
    if device['family'] == 'passport':
        check('provider_lifecycle', device_info.provider_lifecycle_supported(device),
              'passport_provider_lifecycle_unvalidated', 'adapt')
    check('os', s.get('os_version') == device_info.OS_VERSION, 'os_3216_required')
    check('root', s.get('root_ready') and s.get('arm32_qnx'), 'root_qnx_arm32_required', 'wait')
    hashes = s.get('native_hashes', {})
    check('native', set(hashes) == set(n.STOCK_HASHES) and all(hashes.values()), 'native_hashes_required')
    trial = profiles.trial_target(p)
    if trial is not None:
        check('trial_target', s.get('variant') == trial['variant'], 'trial_exact_variant_required')
        trial_hashes = s.get('trial_native_hashes', {})
        expected_files = set(n.STOCK_HASHES) | {'/radio/bin/qct_rrm', '/usr/sbin/dca'}
        check('trial_native', set(trial_hashes) == expected_files and all(value is True for value in trial_hashes.values()),
              'trial_six_native_hashes_required')
    checks.extend(network_checks(s, p))
    attach = p.get('lte_attach') == 'telecom_data_centric_v1'
    attach_facts = s.get('telecom_attach', {})
    attach_candidate = False
    if attach:
        import telecom_attach
        attach_candidate = (telecom_attach.supported(s) and
            attach_facts.get('native_supported') is True and attach_facts.get('source_baseline') is True and
            attach_facts.get('original_usage') is True and s.get('radio_on') is True and
            not s.get('network_read_error') and not s.get('data_settings_read_error') and
            s.get('data_service_mode') == 'ON')
        # Actual cnice OFF is expected before the attach being repaired. Require
        # the user's data setting ON; IMS still requires live LTE/data readiness.
        owned_attach = attach_facts.get('owned_configuration') is True and s.get('voice_policy') == 3
        check('telecom_attach', attach_candidate or owned_attach,
              'telecom_attach_owned' if owned_attach else 'telecom_attach_manual_port' if attach_candidate
              else 'telecom_attach_needs_adaptation', 'adapt')
    carrier_config_code = ('downloaded_carrier_config_present'
                           if s.get('carrier_template_error') == 'downloaded_carrier_config_present'
                           else 'carrier_template_required')
    check('carrier_config', s.get('carrier_template_ready') is True, carrier_config_code, 'adapt')
    telecom_authorized = attach and attach_facts.get('autostart_authorized') is True and device['variant'] == 'SQN100-3'
    experimental = trial is not None or not (autostart_supported(device, p) or telecom_authorized)
    recorded_code = 'telecom_recorded_acceptance' if telecom_authorized else 'recorded_baseline'
    check('experiment', not experimental or allow_experimental, 'experimental_opt_in' if experimental else recorded_code, 'wait')
    if experimental:
        check('autostart_policy', not p['runtime']['autostart'],
              'experimental_manual_start_required', 'wait')
    statuses = [c['status'] for c in checks]
    # Installation only prepares a manual attach plan. Network wait rows remain
    # truthful; the service still requires LTE/data before any IMS configuration.
    attach_pending = (attach_candidate and all(c['status'] == 'pass' or c['id'] in ('lte', 'apn')
                                              for c in checks))
    outcome = ('unsupported' if 'block' in statuses else 'needs_adaptation' if 'adapt' in statuses
               else ('experimental' if experimental else 'compatible') if attach_pending else
               'not_ready' if 'wait' in statuses else 'experimental' if experimental else 'compatible')
    installation = s.get('installation', {'state': 'conflict'})
    pristine = (not s.get('native_read_error') and s.get('voice_policy') == 0 and
                s.get('crypto') == {'swcr_id': -1, 'crypto_support': 0} and
                s.get('ims_count') == 0 and s.get('vpn_count') == 0 and
                s.get('clean_configuration') is True)
    state = installation['state']
    allowed = outcome in ('compatible', 'experimental') and pristine
    checks.append({'id': 'installation', 'status': 'pass' if state in ('absent', 'stopped', 'busy') else 'wait',
                   'code': 'installation_' + state})
    checks.append({'id': 'baseline', 'status': 'pass' if pristine else 'wait',
                   'code': 'baseline_clean' if pristine else 'baseline_not_clean'})
    request_sha = profiles.fingerprint(req)
    matching_profile = installation.get('carrier_profile_sha256') == request_sha
    check('saved_profile', state == 'absent' or not installation.get('current_profile') or matching_profile,
          'saved_profile_matches' if matching_profile else 'profile_update_required', 'wait')
    trial_public = None
    if trial is not None:
        expected_files = set(n.STOCK_HASHES) | {'/radio/bin/qct_rrm', '/usr/sbin/dca'}
        trial_public = dict(trial, automatic_start=False, hardware_acceptance='not_established',
            observed_board=s.get('trial_observed_board') if profiles.match(r'[A-Z0-9_]{3,32}', s.get('trial_observed_board')) else None,
            native_sha256={path: digest for path, digest in s.get('trial_native_sha256', {}).items()
                           if path in expected_files and profiles.match(r'[a-f0-9]{64}', digest)})
    return {'schema': 2, 'profile': p['id'], 'profile_sha256': request_sha,
            'variant_trial': trial_public,
            'profile_parameters': p, 'experimental': experimental, 'experimental_allowed': allow_experimental,
            'device': device, 'native_sha256': s.get('native_sha256', {}),
            'incoming_diagnostics': public_incoming_diagnostics(s.get('incoming_diagnostics')),
            'network_diagnostics': public_network_diagnostics(s),
            'operator_display': {key: s.get('operator_display', {}).get(key) for key in
                                 ('name', 'table_overlay_owned', 'worker_alive')},
            'configuration_diagnostics': public_flags(s.get('configuration_diagnostics'), CONFIGURATION_FLAGS),
            'telecom_attach': {key: attach_facts.get(key) is True for key in
                               ('native_supported', 'source_baseline', 'original_usage', 'backup_verified',
                                'owned_configuration', 'autostart_authorized')},
            'lte_bootstrap_pending': attach_pending,
            'carrier_template': s.get('carrier_template'), 'checked_at': int(time.time()),
            'outcome': outcome, 'checks': checks,
            'facts': {key: s.get(key) for key in ('model', 'variant', 'os_version', 'mcc', 'mnc')},
            'installation': installation,
            'baseline': public_baseline(s),
            'native_read_status': public_native_read_status(s.get('native_read_status')),
            'baseline_diagnostics': baseline_diagnostics(s),
            'can_install': allowed and state == 'absent',
            'can_update': allowed and state == 'stopped',
            'can_start': allowed and state == 'stopped' and installation.get('current_profile') is True and matching_profile
                         and (not attach or attach_facts.get('backup_verified') is True),
            'can_enable': (allowed and not experimental and state == 'stopped' or
                           telecom_authorized and outcome == 'compatible' and state in ('stopped', 'busy')
                           and installation.get('payload_verified') is True)
                          and installation.get('current_profile') is True and matching_profile,
            'can_restore': device_info.provider_lifecycle_supported(device),
            'hardware_validation': 'q10_telecom_per_sim_accepted' if telecom_authorized else
                                   'not_hardware_validated' if experimental else 'single_q10_beijing_unicom_only',
            'carrier_provisioning': 'requires_user_confirmation_and_real_calls'}


def probe(profile=None, allow_experimental=False):
    return evaluate(observe(profile), profile, allow_experimental)


def require(action, profile=None, allow_experimental=False):
    report = probe(profile, allow_experimental)
    if not report.get('can_' + action):
        failures = ','.join(c['code'] for c in report['checks'] if c['status'] != 'pass')
        raise RuntimeError('Preflight blocked ' + action + ': ' + report['outcome'] + ' ' + failures)
    return report


if __name__ == '__main__':
    req = profiles.load_request(sys.argv[2]) if len(sys.argv) == 3 and sys.argv[1] == '--request' else profiles.request()
    print(json.dumps(probe(req['profile'], req['allow_experimental']), sort_keys=True))
