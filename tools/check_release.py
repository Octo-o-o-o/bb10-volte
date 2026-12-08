"""Check the explicit public-file allowlist before making a source release."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote

from support_config import SUPPORT_ICON, bundled_receipt_images

ROOT = Path(__file__).resolve().parents[1]
TOP = {SUPPORT_ICON, '.gitignore', '.gitattributes', 'README.md', 'README.en.md', 'TRANSLATING.md', 'CONTRIBUTING.md',
       'KT-ISIM-TRIAL-README.md', 'kt-45008-trial.json',
       'LICENSE', 'NOTICE.md', 'licenses/APACHE-2.0.txt', 'project.json', '.github/workflows/check.yml', 'Start-GUI.cmd',
       'tools/windows-freeze-requirements.txt', 'tools/macos-freeze-requirements.txt',
       'assets/icon.png', 'assets/icon-96.png', 'assets/app.ico', 'assets/app.icns',
       'website/.gitignore', 'website/README.md', 'website/package.json',
       'website/package-lock.json', 'website/playwright.config.mjs',
       'website/src/_headers', 'website/src/robots.txt', 'website/src/llms.txt',
       'website/src/3011d70558c9f484d894e23c255d5a6f.txt',
       'website/src/mobile/latest.json',
       'website/src/assets/app-icon.png', 'website/src/assets/app-status.png',
       'website/src/assets/app-status-en.jpg', 'website/src/assets/icon.png',
       'website/src/assets/carrier-acceptance.png', 'website/src/assets/windows-setup.jpg',
       'website/src/assets/carrier-acceptance.prompt.txt',
       'mobile/native/CMakeLists.txt', 'mobile/native/bar-descriptor.xml', 'mobile/native/.gitignore',
       'mobile/native/src/bundle_identity.h.in', 'mobile/native/assets/icon.png',
       'mobile/bootstrap/INSTALL.txt'}
TUTORIAL_IMAGES = ('home', 'connect', 'root', 'root-import', 'root-prepared',
                   'root-verified', 'install', 'restart', 'ready', 'feedback', 'first-use-cover')
TOP.update('website/src/assets/tutorial/' + name + '.png' for name in TUTORIAL_IMAGES)
TOP.add('website/src/assets/tutorial/first-use.mp4')
PATTERNS = ('device/*.py', 'device/*.sh', 'driver/*.c', 'driver/*.exports',
            'experiments/passport_operator_name/*.py', 'experiments/passport_operator_name/*.sh',
            'experiments/passport_operator_name/*.md', 'experiments/passport_telecom_recovery/*.py',
            'experiments/passport_telecom_recovery/*.sh', 'experiments/passport_telecom_recovery/*.md',
            'experiments/q20_autoroot_v2/*.py', 'experiments/q20_autoroot_v2/*.sh',
            'experiments/q20_autoroot_v2/*.md', 'experiments/q20_autoroot_v2/configurations/*.json',
            'experiments/q10_telecom/*.py', 'experiments/q10_telecom/*.md',
            'tools/*.py', 'tools/*.ps1', 'tests/*.py', 'docs/**/*.md', 'materials/*.md', 'materials/*.json', 'profiles/*.json',
            'tests/native_controller/*.cpp', 'tests/native_controller/*.py', 'tests/native_controller/*.sh', 'tests/native_controller/*.md',
            'tests/native_controller/Dockerfile', 'tests/native_controller/bb/data/JsonDataAccess',
            'tests/native_controller/bb/cascades/Application', 'tests/native_controller/bb/cascades/ScreenIdleMode',
            'tests/native_controller/bb/cascades/Window',
            'website/scripts/*.mjs', 'website/tests/*.mjs', 'website/src/*.html',
            'website/src/en/*.html', 'website/src/*.css', 'website/src/*.js',
            'website/src/*.xml', 'website/src/*.json', 'mobile/runtime/*.py', 'i18n/desktop/*.json',
            'mobile/native/src/*.c', 'mobile/native/src/*.cpp', 'mobile/native/src/*.h', 'mobile/native/assets/*.qml', 'mobile/native/assets/i18n/*.json',
            '.agents/skills/bb10-volte/SKILL.md', '.agents/skills/bb10-volte/references/*.md',
            '.agents/skills/bb10-volte/scripts/*.py')
HELPER = 'driver/devnp-volte_swcrypto_probe.so'
RECORDING_MANIFEST = 'materials/recording-files.json'
SENSITIVE = {
    'access token': re.compile(r'(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,}|AKIA[0-9A-Z]{16})'),
    'private key': re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    'SSH public key': re.compile(r'(?:ssh-rsa|ssh-ed25519)\s+[A-Za-z0-9+/]{40,}'),
    'IMSI': re.compile(r'(?<![A-Za-z0-9])460[0-9]{12}(?![A-Za-z0-9])'),
    '15-digit device or SIM identifier': re.compile(r'(?<![A-Za-z0-9])[0-9]{15}(?![A-Za-z0-9])'),
    'device PIN field': re.compile(r'(?i)["\']pin["\']\s*:\s*["\'][0-9a-f]{8}["\']'),
    'ICCID': re.compile(r'(?<![A-Za-z0-9])8986[0-9]{14,18}(?![A-Za-z0-9])'),
    'phone number': re.compile(r'(?<![A-Za-z0-9])(?:\+86[- ]?)?1[3-9][0-9]{9}(?![A-Za-z0-9])'),
    'local user path': re.compile(r'(?i)(?:[A-Z]:[/\\]Users[/\\](?!Public(?:[/\\]|$))[^\s/\\]+|[A-Z]:[/\\]LifeSpace[/\\])'),
}


def recording_files():
    manifest = json.loads((ROOT / RECORDING_MANIFEST).read_text(encoding='utf-8'))
    assert manifest['schema'] == 1
    for name, digest in manifest['files'].items():
        assert name.startswith(('docs/recordings/', 'scripts/recordings/'))
        assert '\\' not in name and '..' not in Path(name).parts
        assert re.fullmatch('[0-9a-f]{64}', digest)
    return manifest['files']


def selected_files():
    files = {ROOT / name for name in TOP | {HELPER}}
    from mobile_app_install import BUNDLED_BAR, bundled_bar
    bundled_bar()
    files.add(ROOT / BUNDLED_BAR)
    files.update(ROOT / name for name in bundled_receipt_images(ROOT))
    files.update(ROOT / name for name in recording_files())
    for pattern in PATTERNS:
        files.update(ROOT.glob(pattern))
    for path in files:
        assert path.is_file() and not path.is_symlink(), 'Missing or linked release input: ' + str(path.relative_to(ROOT))
        assert path.resolve().is_relative_to(ROOT)
        assert not any(p in ('private', 'downloads', 'build', 'dist', '.git', '__pycache__') for p in path.relative_to(ROOT).parts)
    return sorted(files, key=lambda x: x.relative_to(ROOT).as_posix())


def check(check_git=False):
    files = selected_files()
    names = {p.relative_to(ROOT).as_posix() for p in files}
    if check_git:
        tracked = set(subprocess.check_output(
            ['git', 'ls-files', '-z'], cwd=ROOT).decode('utf-8').split('\0')) - {''}
        assert tracked == names, ('Git/public allowlist mismatch: extra=' +
                                  repr(sorted(tracked - names)) + ', missing=' +
                                  repr(sorted(names - tracked)))
    sources = json.loads((ROOT/'materials/sources.json').read_text(encoding='utf-8'))
    assert hashlib.sha256((ROOT/HELPER).read_bytes()).hexdigest() == sources['helper_sha256']
    manifest = json.loads((ROOT/'materials/payload-manifest.json').read_text(encoding='utf-8'))
    for name, digest in manifest['files'].items():
        assert name in names and hashlib.sha256((ROOT/name).read_bytes()).hexdigest() == digest, 'Stale payload manifest: ' + name
    from auto_carrier import verify_package as verify_unified
    verify_unified()
    from build_sms_ack import check_generated
    check_generated(ROOT)
    from build_audio_tap import check_generated as check_audio_tap
    check_audio_tap(ROOT)
    from mobile_i18n import check_generated as check_mobile_translations
    check_mobile_translations()
    diagnostics = json.loads((ROOT/'materials/desktop-diagnostics.json').read_text(encoding='utf-8'))
    assert diagnostics.get('schema') == 1
    assert set(diagnostics['files']) == {'tools/root_probe.py', 'tools/stage_cleanup.py'}
    for name, digest in diagnostics['files'].items():
        assert name in names and hashlib.sha256((ROOT/name).read_bytes()).hexdigest() == digest, 'Stale diagnostic manifest: ' + name
    apache_license = ROOT / 'licenses/APACHE-2.0.txt'
    assert hashlib.sha256(apache_license.read_bytes()).hexdigest() == (
        'cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30'), 'Unexpected Apache-2.0 license text'
    overseas_path = ROOT / 'materials/overseas-carriers.json'
    assert overseas_path.stat().st_size <= 131072, 'Overseas carrier catalog exceeds size bound'
    overseas = json.loads(overseas_path.read_text(encoding='utf-8'))
    assert overseas.get('schema') == 2 and overseas.get('license') == 'Apache-2.0'
    assert overseas.get('default_bb10_status') == 'untested', 'Overseas catalog default_bb10_status must be untested'
    assert isinstance(overseas.get('mcc_regions'), dict) and isinstance(overseas.get('carriers'), dict)
    assert overseas.get('entry_count') == len(overseas['carriers'])
    carrier_sources = json.loads((ROOT / 'materials/carrier-data-sources.json').read_text(encoding='utf-8'))
    pinned_overseas = carrier_sources.get('overseas_catalog', {})
    import build_overseas_catalog
    expected_sources = {
        'aosp_apns_url': pinned_overseas.get('aosp_apns_url'),
        'aosp_apns_commit': pinned_overseas.get('aosp_apns_commit'),
        'aosp_apns_sha256': pinned_overseas.get('aosp_apns_sha256'),
        'aosp_carrier_list_url': pinned_overseas.get('aosp_carrier_list_url'),
        'aosp_carrier_list_commit': pinned_overseas.get('aosp_carrier_list_commit'),
        'aosp_carrier_list_sha256': pinned_overseas.get('aosp_carrier_list_sha256'),
    }
    assert overseas.get('sources') == expected_sources, 'Overseas catalog sources do not match carrier-data-sources.json'
    assert expected_sources['aosp_apns_sha256'] == build_overseas_catalog.AOSP_APNS_SHA256
    assert expected_sources['aosp_carrier_list_sha256'] == build_overseas_catalog.AOSP_CID_SHA256
    apn_pat = re.compile(r'^[a-z0-9](?:[a-z0-9.-]{0,98}[a-z0-9])?$')
    ip_pat = re.compile(r'(?:\b(?:\d{1,3}\.){3}\d{1,3}\b|::)')
    for plmn, item in overseas['carriers'].items():
        assert re.fullmatch(r'[0-9]{3}-[0-9]{2,3}', plmn), 'Invalid overseas PLMN: ' + plmn
        mcc = plmn.split('-', 1)[0]
        assert mcc != '460', 'MCC 460 forbidden in overseas catalog'
        assert plmn not in build_overseas_catalog.JUNK_PLMNS, 'Junk PLMN in overseas catalog: ' + plmn
        assert not build_overseas_catalog.JUNK_CARRIER_RE.search(str(item.get('name') or '')), 'Junk carrier name: ' + plmn
        assert mcc in overseas['mcc_regions'], 'Missing mcc_regions entry for: ' + mcc
        assert item.get('ims_ip_family') in ('IPv4', 'IPv6', 'IPv4v6'), 'Invalid overseas IP family: ' + plmn
        assert apn_pat.match(str(item.get('ims_apn') or '')), 'Invalid overseas IMS APN: ' + plmn
        assert all(apn_pat.match(str(a)) for a in item.get('data_apns', ())), 'Invalid overseas data APN: ' + plmn
        assert item.get('bb10_status', overseas['default_bb10_status']) == 'untested', 'Overseas catalog must stay untested: ' + plmn
        assert not ip_pat.search(json.dumps(item, ensure_ascii=False)), 'Raw IP in overseas catalog: ' + plmn
    project_meta = json.loads((ROOT / 'project.json').read_text(encoding='utf-8'))
    site_latest = json.loads((ROOT / 'website/src/mobile/latest.json').read_text(encoding='utf-8'))
    assert site_latest.get('version') == project_meta.get('mobile_version'), 'website/src/mobile/latest.json version mismatch'
    issues = []
    hashes = {}
    recordings = recording_files()
    for path in files:
        name = path.relative_to(ROOT).as_posix()
        data = path.read_bytes()
        hashes[name] = hashlib.sha256(data).hexdigest()
        if name == 'assets/mobile/bb10-volte.bar':
            continue  # Full size and SHA-256 verified by bundled_bar above.
        if name in recordings:
            assert hashes[name] == recordings[name], 'Changed recording input: ' + name
            if path.suffix in ('.png', '.mp4', '.mp3'):
                valid = (data.startswith(b'\x89PNG\r\n\x1a\n') if path.suffix == '.png' else
                         data[4:8] == b'ftyp' if path.suffix == '.mp4' else
                         data.startswith(b'ID3') or len(data) > 1 and data[0] == 255 and data[1] & 224 == 224)
                assert valid, 'Invalid recording media: ' + name
                continue
        if name == SUPPORT_ICON or name in bundled_receipt_images(ROOT) or name in {'assets/icon.png', 'assets/icon-96.png', 'assets/app.ico', 'assets/app.icns', 'mobile/native/assets/icon.png'}:
            magic = {'.png': b'\x89PNG\r\n\x1a\n', '.ico': b'\x00\x00\x01\x00', '.icns': b'icns'}
            assert data.startswith(magic[path.suffix]), 'Invalid icon format: ' + name
            continue
        if name == HELPER:
            continue
        if name == 'website/src/assets/tutorial/first-use.mp4':
            assert data[4:8] == b'ftyp', 'Invalid tutorial video'
            assert hashlib.sha256(data).hexdigest() == recordings['docs/recordings/first-use-narrated.mp4'], 'Tutorial video differs from reviewed recording'
            continue
        if name.startswith('website/src/assets/') and path.suffix in ('.png', '.jpg'):
            assert ((path.suffix == '.png' and data.startswith(b'\x89PNG\r\n\x1a\n')) or
                    (path.suffix == '.jpg' and data.startswith(b'\xff\xd8\xff'))), 'Invalid website image: ' + name
            continue
        text = data.decode('utf-8')
        scan_text = text.replace('\\\\', '\\') if name in recordings else text
        for label, pattern in SENSITIVE.items():
            if pattern.search(scan_text):
                issues.append(name + ': possible ' + label + ' (value withheld)')
        if path.suffix == '.py':
            compile(data, name, 'exec')
        if path.suffix == '.json':
            json.loads(text)
        if path.suffix == '.sh':
            assert b'\r' not in data, 'Shell script must use LF: ' + name
        if path.suffix == '.md':
            for target in re.findall(r'\[[^\]]*\]\(([^\s)]+)\)', text):
                if target.startswith(('https://', 'http://', '#', 'mailto:')):
                    continue
                dest = (path.parent/unquote(target.split('#')[0])).resolve()
                if not dest.is_relative_to(ROOT) or dest.relative_to(ROOT).as_posix() not in names:
                    issues.append(name + ': missing public link ' + target)
    assert not issues, '\n'.join(issues)
    return {'checked_public_files': len(files), 'private_materials_excluded': True,
            'git_allowlist_verified': check_git,
            'payload_hashes_verified': True, 'files': hashes}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-git', action='store_true',
                        help='Require Git to track exactly the selected public files')
    report = check(check_git=parser.parse_args().check_git)
    print(json.dumps({k: v for k, v in report.items() if k != 'files'}, indent=2))
