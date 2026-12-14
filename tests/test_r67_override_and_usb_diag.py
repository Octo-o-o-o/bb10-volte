"""Regression tests for v0.5.0-r67 Issue #10 override cleanup/diagnostics and Issue #12 Windows USB diagnostics."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [
    str(ROOT / 'device'),
    str(ROOT / 'tools'),
    str(ROOT / 'mobile/runtime'),
]

import ai_skill
import auto_carrier_view
import connection_flow
import feedback
import i18n
import native as n
import root_setup
import service as s
import setup_wizard
import unified_install as ui
import unified_service as u
import workflow
import worker


class OverrideCleanupAndDiagnosticsTests(unittest.TestCase):
    def test_remove_platform_handles_empty_dir_ims_and_rejects_extras(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg_dir = Path(tmp) / 'volte_probe'
            cfg = cfg_dir / 'ims'
            with patch.object(s, 'CFG_DIR', str(cfg_dir)), \
                    patch.object(s, 'CFG', str(cfg)), \
                    patch.object(n, 'read', side_effect=lambda p: Path(p).read_bytes()):
                # Missing directory -> no-op
                s.remove_platform()

                # Empty directory -> removes directory
                cfg_dir.mkdir()
                s.remove_platform()
                self.assertFalse(cfg_dir.exists())

                # Empty PPS shell @ims -> removes file and directory
                cfg_dir.mkdir()
                cfg.write_bytes(b'@ims\n')
                s.remove_platform()
                self.assertFalse(cfg_dir.exists())

                # Owned IMS_platform::common -> removes file and directory
                cfg_dir.mkdir()
                cfg.write_bytes(b'@ims\nIMS_platform::common\n')
                s.remove_platform()
                self.assertFalse(cfg_dir.exists())

                # Unexpected attribute -> raises AssertionError and preserves files
                cfg_dir.mkdir()
                cfg.write_bytes(b'@ims\nOtherAttr::val\n')
                with self.assertRaises(AssertionError):
                    s.remove_platform()
                self.assertTrue(cfg.is_file())
                cfg.unlink()

                # Extra file -> raises AssertionError and preserves directory
                (cfg_dir / 'extra').write_text('x', encoding='utf-8')
                with self.assertRaises(AssertionError):
                    s.remove_platform()
                (cfg_dir / 'extra').unlink()
                cfg_dir.rmdir()

    def test_reclaim_orphaned_platform_is_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / 'volte'
            base.mkdir()
            journal = base / 'journal.json'
            legacy_journal = base / 'legacy_journal.json'
            xml = base / 'imsconfig_user.xml'
            cfg_dir = base / 'volte_probe'
            cfg = cfg_dir / 'ims'
            with patch.object(s, 'JOURNAL', str(journal)), \
                    patch.object(s, 'XML', str(xml)), \
                    patch.object(s, 'CFG_DIR', str(cfg_dir)), \
                    patch.object(s, 'CFG', str(cfg)), \
                    patch.object(s, 'phone_idle', return_value=True), \
                    patch.object(n, 'read', side_effect=lambda p: Path(p).read_bytes()), \
                    patch.object(n, 'ims_pids', return_value=[]), \
                    patch.object(n, 'crypto_policy', return_value={'swcr_id': -1, 'crypto_support': 0}):
                # 1. Empty post-reboot shell @ims\n with no journal -> reclaimed
                cfg_dir.mkdir()
                cfg.write_bytes(b'@ims\n')
                self.assertTrue(s.reclaim_orphaned_platform())
                self.assertFalse(cfg_dir.exists())

                # 2. Empty directory -> reclaimed
                cfg_dir.mkdir()
                self.assertTrue(s.reclaim_orphaned_platform())
                self.assertFalse(cfg_dir.exists())

                # 3. Live IMS_platform::common or arbitrary non-PPS text without journal -> NOT reclaimed
                cfg_dir.mkdir()
                cfg.write_bytes(b'@ims\nIMS_platform::common\n')
                self.assertFalse(s.reclaim_orphaned_platform())
                self.assertTrue(cfg.is_file())
                cfg.write_bytes(b'arbitrary note\n')
                self.assertFalse(s.reclaim_orphaned_platform())
                self.assertTrue(cfg.is_file())

                # 4. XML present -> NOT reclaimed
                cfg.write_bytes(b'@ims\n')
                xml.write_text('<ims/>', encoding='utf-8')
                self.assertFalse(s.reclaim_orphaned_platform())
                self.assertTrue(cfg.is_file())
                xml.unlink()

                # 5. Active unified journal present -> NOT reclaimed
                journal.write_text('{}', encoding='utf-8')
                self.assertFalse(s.reclaim_orphaned_platform())
                self.assertTrue(cfg.is_file())
                journal.unlink()

                # 6. Extra file in CFG_DIR -> NOT reclaimed
                (cfg_dir / 'other').write_text('x', encoding='utf-8')
                self.assertFalse(s.reclaim_orphaned_platform())
                (cfg_dir / 'other').unlink()

                # 7. Active IMS process or crypto provider -> NOT reclaimed
                with patch.object(n, 'ims_pids', return_value=[1234]):
                    self.assertFalse(s.reclaim_orphaned_platform())
                with patch.object(n, 'crypto_policy', return_value={'swcr_id': 1, 'crypto_support': 1}):
                    self.assertFalse(s.reclaim_orphaned_platform())
                self.assertTrue(cfg.is_file())

                # 8. Legacy journal present -> NOT reclaimed (when path exists)
                legacy_journal.write_text('{}', encoding='utf-8')
                orig_isfile = os.path.isfile
                with patch.object(
                    s.os.path, 'isfile',
                    side_effect=lambda p: True if p == '/var/rootdata/q10_volte/state/journal.json' else orig_isfile(p),
                ):
                    self.assertFalse(s.reclaim_orphaned_platform())
                self.assertTrue(cfg.is_file())

    def _restore_service_globals(self):
        s_snap = dict(s.__dict__)
        n_snap = dict(n.__dict__)
        def _restore():
            for k in list(s.__dict__):
                if k not in s_snap:
                    delattr(s, k)
            s.__dict__.update(s_snap)
            for k in list(n.__dict__):
                if k not in n_snap:
                    delattr(n, k)
            n.__dict__.update(n_snap)
        self.addCleanup(_restore)

    def test_unified_reconcile_and_idle_disable_reclaim_orphaned_platform(self):
        self._restore_service_globals()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / 'bb10_volte'
            state = base / 'state'
            state.mkdir(parents=True)
            cfg_dir = Path(tmp) / 'volte_probe'
            cfg = cfg_dir / 'ims'
            xml = Path(tmp) / 'imsconfig_user.xml'
            journal = state / 'journal.json'
            with patch.object(u, 'BASE', str(base)), \
                    patch.object(s, 'BASE', str(base)), \
                    patch.object(s, 'STATE', str(state)), \
                    patch.object(s, 'JOURNAL', str(journal)), \
                    patch.object(s, 'LOCK', str(state / 'lock.json')), \
                    patch.object(s, 'STOP', str(state / 'stop-request')), \
                    patch.object(s, 'XML', str(xml)), \
                    patch.object(s, 'CFG_DIR', str(cfg_dir)), \
                    patch.object(s, 'CFG', str(cfg)), \
                    patch.object(s, 'phone_idle', return_value=True), \
                    patch.object(n, 'read', side_effect=lambda p: Path(p).read_bytes()), \
                    patch.object(n, 'ims_pids', return_value=[]), \
                    patch.object(n, 'crypto_policy', return_value={'swcr_id': -1, 'crypto_support': 0}):
                cfg_dir.mkdir()
                cfg.write_bytes(b'@ims\n')
                u.reconcile()
                self.assertFalse(cfg_dir.exists())

                cfg_dir.mkdir()
                cfg.write_bytes(b'@ims\n')
                (base / 'enabled').write_text('enabled\n', encoding='utf-8')
                import unified_dca
                with patch.object(u, 'verify'), \
                        patch.object(u, 'boot_token', return_value=['bb10-unified-carriers-v1', 'boot-a']), \
                        patch.object(unified_dca, 'restore_radio_overrides', return_value=None):
                    res = u.service_action('disable')
                self.assertTrue(res['disabled'])
                self.assertFalse(cfg_dir.exists())

    def test_override_presence_and_blocker_across_device_desktop_and_mobile(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / 'bb10_volte'
            base.mkdir()
            (base / 'enabled').write_text('enabled\n', encoding='utf-8')
            xml = Path(tmp) / 'imsconfig_user.xml'
            cfg_dir = Path(tmp) / 'volte_probe'
            xml.write_text('<ims/>', encoding='utf-8')
            cfg_dir.mkdir()
            raw_status = {
                'phase': 'error_restored',
                'error': 'Existing IMS override',
                'enabled': True,
                'manager_alive': False,
                'native_alive': False,
                'status_from_current_boot': True,
                'current': {'ims': 'disconnected', 'register_status': None, 'ran': 'LTE', 'radio': ['lte'], 'power': 'ON'},
            }
            import unified_dca
            with patch.object(u, 'BASE', str(base)), \
                    patch.object(u, 'verify'), \
                    patch.object(u, 'boot_token', return_value=['bb10-unified-carriers-v1', 'boot-1']), \
                    patch.object(s, 'read_status', return_value=raw_status), \
                    patch.object(s, 'XML', str(xml)), \
                    patch.object(s, 'CFG_DIR', str(cfg_dir)), \
                    patch.object(s, 'attrs', s.n.attrs, create=True), \
                    patch.object(n, 'read', side_effect=OSError), \
                    patch.object(unified_dca, 'serving_network_snapshot', return_value={'mcc': '450', 'mnc': '08'}), \
                    patch.object(u.device_info, 'read_identity', return_value={'variant': 'SQC100-5'}), \
                    patch.object(u, 'card', return_value={'state': 'READY', 'kind': 18, 'mcc': '450', 'mnc': '08', 'imsi': '45008' + '0' * 10}), \
                    patch('unified_install.installed_management_schema', return_value=2):
                pub = u.public_status()
            self.assertEqual(pub['startup_blocker'], 'existing_ims_override')
            self.assertEqual(pub['error_code'], 'existing_ims_override')
            self.assertTrue(pub['ims_override_present'])
            self.assertTrue(pub['probe_override_present'])

            wf = workflow.public_status(pub)
            self.assertEqual(wf['startup_blocker'], 'existing_ims_override')
            self.assertTrue(wf['ims_override_present'])
            self.assertTrue(wf['probe_override_present'])

            proj = feedback.project({'status': wf, 'startup_blocker': 'existing_ims_override',
                                     'ims_override_present': True, 'probe_override_present': True})
            self.assertEqual(proj['startup_blocker'], 'existing_ims_override')
            self.assertTrue(proj['ims_override_present'])
            self.assertTrue(proj['probe_override_present'])

            with patch.object(i18n, 'LANGUAGE', 'zh'):
                view_zh = auto_carrier_view.status_view(wf)
            self.assertIn('/var/ims/carrier/imsconfig_user.xml', view_zh['guidance'])
            self.assertIn('/pps/volte_probe', view_zh['guidance'])
            self.assertIn('existing_ims_override', view_zh['guidance'])

            fake_probe = {
                'installed': True,
                'installed_management_schema': 2,
                'can_update': False,
                'sim_supported': True,
                'status': wf,
            }
            resp = worker.inspection_response({'language': 'en'}, fake_probe, {})
            self.assertEqual(resp['details']['startup_blocker'], 'existing_ims_override')
            self.assertTrue(resp['details']['ims_override_present'])
            self.assertTrue(resp['details']['probe_override_present'])
            self.assertIn('/pps/volte_probe', resp['display_i18n']['en']['message'])
            self.assertIn('/var/ims/carrier/imsconfig_user.xml', resp['display_i18n']['zh']['message'])

    def test_r66_canonical_payload_is_in_previous_payloads(self):
        self.assertIn(
            '7262a816c488d8a74cb9ccebafe1f798df5e3968ab029152607afc52e9fb11f2',
            ui.PREVIOUS_PAYLOADS,
        )


class WindowsUsbLinkDiagnosticsTests(unittest.TestCase):
    def test_assess_windows_usb_link_variants(self):
        # 1. Duplicate 169.254.0.2 on USB NIC + BlackBerry Virtual Private Network + ARP Unreachable
        diag_dup = root_setup.assess_windows_usb_link(
            {
                'target_index': 19,
                'holders': [
                    {'index': 19, 'alias': 'BlackBerry Device', 'prefix': 30, 'state': 'Preferred', 'up': True, 'is_usb': True},
                    {'index': 24, 'alias': 'BlackBerry Virtual Private Network', 'prefix': 24, 'state': 'Preferred', 'up': True, 'is_usb': False},
                ],
                'route_index': 24,
                'neighbors': [{'index': 19, 'state': 'Unreachable'}],
            },
            usb_present=True,
            usb_network=True,
            target_index=19,
        )
        self.assertEqual(diag_dup['issue'], 'duplicate_usb_ip')
        self.assertTrue(diag_dup['duplicate_ip'])
        self.assertTrue(diag_dup['duplicate_ip_non_usb'])
        self.assertTrue(diag_dup['route_mismatch'])
        self.assertEqual(diag_dup['arp_state'], 'unreachable')
        self.assertEqual(diag_dup['conflict_adapters'], ['BlackBerry Virtual Private Network'])

        # 2. Single-dict holders & neighbors (PowerShell ConvertTo-Json edge case) -> clean link
        diag_single = root_setup.assess_windows_usb_link(
            {
                'target_index': 19,
                'holders': {'index': 19, 'alias': 'Ethernet 2', 'prefix': 30, 'state': 'Preferred', 'up': True, 'is_usb': True},
                'route_index': 19,
                'neighbors': {'index': 19, 'state': 'Reachable'},
            },
            usb_present=True,
            usb_network=True,
            target_index=19,
        )
        self.assertEqual(diag_single['issue'], 'ok')
        self.assertFalse(diag_single['duplicate_ip'])
        self.assertFalse(diag_single['route_mismatch'])
        self.assertEqual(diag_single['arp_state'], 'reachable')
        self.assertEqual(diag_single['conflict_adapters'], [])

        # 3. Route mismatch without duplicate IP
        diag_route = root_setup.assess_windows_usb_link(
            {
                'target_index': 19,
                'holders': [{'index': 19, 'alias': 'Ethernet 2', 'prefix': 30, 'state': 'Preferred', 'up': True, 'is_usb': True}],
                'route_index': 99,
                'neighbors': [{'index': 19, 'state': 'Stale'}],
            },
            usb_present=True,
            usb_network=True,
            target_index=19,
        )
        self.assertEqual(diag_route['issue'], 'usb_route_mismatch')
        self.assertTrue(diag_route['route_mismatch'])

        # 4. ARP Incomplete without duplicate IP or route mismatch
        diag_arp = root_setup.assess_windows_usb_link(
            {
                'target_index': 19,
                'holders': [{'index': 19, 'alias': 'Ethernet 2', 'prefix': 30, 'state': 'Preferred', 'up': True, 'is_usb': True}],
                'route_index': 19,
                'neighbors': [{'index': 19, 'state': 'Incomplete'}],
            },
            usb_present=True,
            usb_network=True,
            target_index=19,
        )
        self.assertEqual(diag_arp['issue'], 'usb_arp_unreachable')
        self.assertTrue(diag_arp['arp_stuck'])

        # 5. Device unplugged (usb_present=False, usb_network=False) -> issue stays ok
        diag_unplugged = root_setup.assess_windows_usb_link(
            {
                'target_index': None,
                'holders': [{'index': 24, 'alias': 'BlackBerry Virtual Private Network', 'prefix': 24, 'state': 'Preferred', 'up': True, 'is_usb': False}],
                'route_index': 24,
                'neighbors': [{'index': 24, 'state': 'Unreachable'}],
            },
            usb_present=False,
            usb_network=False,
        )
        self.assertEqual(diag_unplugged['issue'], 'ok')

    def test_local_usb_state_connection_flow_setup_wizard_feedback_and_ai_skill(self):
        ps_payload = {
            'usb_present': True,
            'usb_count': 1,
            'driver_ready': True,
            'usb_network': True,
            'network_interfaces': [{'index': 19, 'active': True, 'ipv4': ['169.254.0.2'], 'prefixes': {'169.254.0.2': 30}}],
            'link_diag': {
                'target_index': 19,
                'holders': [
                    {'index': 19, 'alias': 'BlackBerry Device', 'prefix': 30, 'state': 'Preferred', 'up': True, 'is_usb': True},
                    {'index': 24, 'alias': 'Custom VPN Adapter XYZ', 'prefix': 24, 'state': 'Preferred', 'up': True, 'is_usb': False},
                ],
                'route_index': 24,
                'neighbors': [{'index': 19, 'state': 'Unreachable'}],
            },
        }
        with patch.object(root_setup.sys, 'platform', 'win32'), \
                patch.object(root_setup, 'windows_bootrom_driver_status', return_value={'rimusb_installed': True, 'bdm_service_installed': True, 'bootrom_driver_ready': True}), \
                patch.object(root_setup, 'powershell', return_value='powershell.exe'), \
                patch.object(root_setup.subprocess, 'run', return_value=MagicMock(returncode=0, stdout=json.dumps(ps_payload))), \
                patch.object(root_setup, 'discovery', return_value={}):
            usb = root_setup.local_usb_state()
        self.assertEqual(usb['usb_link_issue'], 'duplicate_usb_ip')
        self.assertTrue(usb['usb_duplicate_ip'])
        self.assertTrue(usb['usb_route_mismatch'])
        self.assertEqual(usb['usb_arp_state'], 'unreachable')
        self.assertEqual(usb['windows_usb_diagnostics']['conflict_adapters'], ['Custom VPN Adapter XYZ'])

        # connection_flow guidance for duplicate_usb_ip / usb_route_mismatch / usb_arp_unreachable
        self.assertEqual(connection_flow.guidance(usb, 'connection_timeout_state_unknown').state, 'usb_ip_conflict')
        self.assertEqual(connection_flow.guidance(usb, 'connection_setup_required').state, 'usb_ip_conflict')
        self.assertEqual(connection_flow.guidance({'usb_present': True, 'usb_network': True, 'usb_link_issue': 'usb_route_mismatch'}, 'connection_failed').state, 'usb_route_mismatch')
        self.assertEqual(connection_flow.guidance({'usb_present': True, 'usb_network': True, 'usb_link_issue': 'usb_arp_unreachable'}, 'connection_failed').state, 'usb_arp_stuck')
        # Auth/key/refused errors must NOT be masked by usb_link_issue
        self.assertEqual(connection_flow.guidance(usb, 'authentication_failed').state, 'authorization')
        self.assertEqual(connection_flow.guidance(usb, 'connection_refused').state, 'service')

        # setup_wizard._usb_discovery_hint surfaces duplicate IP hint before discovery_reason
        hint = setup_wizard._usb_discovery_hint(usb)
        self.assertIn('Custom VPN Adapter XYZ', hint)

        # feedback.project keeps sanitized USB link fields and drops conflict_adapters / raw IPs
        projected = feedback.project({'usb': usb})
        self.assertEqual(projected['usb']['usb_link_issue'], 'duplicate_usb_ip')
        self.assertTrue(projected['usb']['usb_duplicate_ip'])
        self.assertTrue(projected['usb']['usb_route_mismatch'])
        self.assertEqual(projected['usb']['usb_arp_state'], 'unreachable')
        self.assertNotIn('windows_usb_diagnostics', projected['usb'])
        self.assertNotIn('Custom VPN Adapter XYZ', json.dumps(projected))
        self.assertNotIn('169.254', json.dumps(projected))

        # ai_skill cmd_detect and macos_release pin check
        args = MagicMock(ssh_config=None, host='bb10-root', force_ssh=False, skip_ssh=True)
        with patch.object(ai_skill.root_setup, 'local_usb_state', return_value=usb):
            rc, out = ai_skill.cmd_detect(args)
        self.assertEqual(rc, 0)
        self.assertEqual(out['usb']['usb_link_issue'], 'duplicate_usb_ip')
        self.assertTrue(out['usb']['usb_duplicate_ip'])
        self.assertEqual(out['usb']['usb_arp_state'], 'unreachable')
        self.assertNotIn('Custom VPN Adapter XYZ', json.dumps(out))

        rc_models, out_models = ai_skill.cmd_models(MagicMock(variant=None))
        self.assertEqual(rc_models, 0)
        self.assertEqual(out_models['project']['macos_release'], 'v0.5.0-r66')


if __name__ == '__main__':
    unittest.main()
