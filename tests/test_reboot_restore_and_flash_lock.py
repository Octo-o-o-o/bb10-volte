"""Regression tests for cross-boot non-persistent PPS restore and radio-stage flash recovery."""
import hashlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'device'), str(ROOT / 'tools')]

import carrier_policy as policy
import native as n
import root_flash
import root_setup
import service as s
import setup_wizard
import unified_service as u


class RebootRestoreTests(unittest.TestCase):
    def test_restore_fields_allows_absent_only_on_reboot_when_opted_in(self):
        before = {
            'IMS_services': 'json:[{"service":"sms","feature_tag":"","network":["LTE","EHRPD"]}]',
            'Home_network_domain_name': ':vzims.com',
            'supported_networks': 'json:["LTE","EHRPD"]',
            'IMS_profilesV2': 'json:["IR92"]',
            'SMS_Over_IP_Network_Indication': None,
        }
        applied = {
            'IMS_services': 'json:[{"service":"voice","feature_tag":"","network":["LTE"]}]',
            'Home_network_domain_name': ':ims.mnc008.mcc450.3gppnetwork.org',
            'supported_networks': 'json:["LTE"]',
            'IMS_profilesV2': 'json:["IR92"]',
            'SMS_Over_IP_Network_Indication': 'b:true',
        }
        # Same-boot strict mode still rejects absent non-None original fields.
        with self.assertRaisesRegex(ValueError, 'carrier_configuration_changed'):
            policy.restore_fields({}, before, applied, allow_absent_on_reboot=False)

        # Cross-boot non-persistent PPS may disappear on reboot -> skip without re-injecting stale values.
        changes = policy.restore_fields({}, before, applied, allow_absent_on_reboot=True)
        self.assertEqual(changes, {})

        # If our applied value survived reboot, restore it; if an unrelated non-None edit exists, fail closed.
        survived = {'Home_network_domain_name': applied['Home_network_domain_name']}
        self.assertEqual(
            policy.restore_fields(survived, before, applied, allow_absent_on_reboot=True),
            {'Home_network_domain_name': ':vzims.com'},
        )
        with self.assertRaisesRegex(ValueError, 'carrier_configuration_changed'):
            policy.restore_fields(
                {'Home_network_domain_name': ':other.example.com'},
                before, applied, allow_absent_on_reboot=True,
            )

    def test_reconcile_recovers_issue10_verizon_absent_ims_fields_and_cleans_runtime_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / 'bb10_volte'
            runtime = base / 'runtime'
            carrier = runtime / 'carrier'
            state = base / 'state'
            archive = base / 'archive'
            for d in (carrier, state, archive):
                d.mkdir(parents=True)
            f_ims = runtime / 'ims_rrm'
            f_xml = carrier / '36-ims.xml'
            f_em = carrier / 'emergency.xml'
            managed = {}
            for path, payload in ((f_ims, b'ims-bin'), (f_xml, b'<xml/>'), (f_em, b'<em/>')):
                path.write_bytes(payload)
                managed[path.as_posix()] = hashlib.sha256(payload).hexdigest()

            journal_path = state / 'journal.json'
            journal_data = {
                'owner': 'q10-unicom-volte-v1',
                'original_voice_policy': 0,
                'boot': ['bb10-unified-carriers-v1', 'boot-1'],
                'native_pid': 99999,
                'managed_files': managed,
                'pps_before': {
                    s.IMS: {
                        'IMS_services': 'json:[{"service":"sms","feature_tag":"","network":["LTE","EHRPD"]}]',
                        'Home_network_domain_name': ':vzims.com',
                        'supported_networks': 'json:["LTE","EHRPD"]',
                        'IMS_profilesV2': 'json:["SMS-only"]',
                        'SMS_Over_IP_Network_Indication': None,
                    },
                    s.CDSC: {'cdsc_xml': ':'},
                    s.VOICE: {'voice_domain_preference_EUTRAN': None},
                },
                'pps_applied': {
                    s.IMS: {
                        'IMS_services': 'json:[{"service":"voice","feature_tag":"","network":["LTE"]}]',
                        'Home_network_domain_name': ':ims.mnc008.mcc450.3gppnetwork.org',
                        'supported_networks': 'json:["LTE"]',
                        'IMS_profilesV2': 'json:["IR92"]',
                        'SMS_Over_IP_Network_Indication': 'b:true',
                    },
                    s.CDSC: {'cdsc_xml': ':' + f_xml.as_posix()},
                    s.VOICE: {'voice_domain_preference_EUTRAN': 'n:3'},
                },
            }
            journal_path.write_text(json.dumps(journal_data), encoding='utf-8')

            pps_state = {
                s.IMS: b'@ims\nIMS_platform::common\n',
                s.CDSC: b'@status_persistent\ncdsc_xml::\n',
                s.VOICE: b'@voice\n',
            }

            def fake_read(path):
                if path in pps_state:
                    return pps_state[path]
                return Path(path).read_bytes()

            import unified_dca
            with patch.object(u, 'BASE', base.as_posix()), \
                 patch.object(s, 'BASE', base.as_posix()), \
                 patch.object(s, 'RUNTIME', runtime.as_posix()), \
                 patch.object(s, 'JOURNAL', journal_path.as_posix()), \
                 patch.object(s, 'XML', f_xml.as_posix()), \
                 patch.object(u, 'boot_token', return_value=['bb10-unified-carriers-v1', 'boot-2']), \
                 patch.object(s, 'phone_idle', return_value=True), \
                 patch.object(s, 'stop_native'), \
                 patch.object(s, 'restore_unicom_provisioning'), \
                 patch.object(s, 'remove_platform'), \
                 patch.object(s, 'save_journal'), \
                 patch.object(s, 'status'), \
                 patch.object(unified_dca, 'restore_original'), \
                 patch.object(n, 'crypto_policy', return_value={'swcr_id': -1, 'crypto_support': 0}), \
                 patch.object(n, 'ims_pids', return_value=[]), \
                 patch.object(n, 'voice_policy', return_value=0), \
                 patch.object(n, 'read', side_effect=fake_read), \
                 patch.object(n, 'update_pps') as update_pps:
                u.reconcile()

            self.assertFalse(journal_path.exists())
            archived = list(archive.glob('journal-*.json'))
            self.assertEqual(len(archived), 1)
            self.assertFalse(f_ims.exists())
            self.assertFalse(f_xml.exists())
            self.assertFalse(f_em.exists())
            update_pps.assert_not_called()

            # Persistent CDSC must still remain strict if changed independently.
            journal_path.write_text(json.dumps(journal_data), encoding='utf-8')
            pps_state[s.CDSC] = b'@status_persistent\ncdsc_xml::/etc/carrier/config/other.xml\n'
            with patch.object(u, 'BASE', base.as_posix()), \
                 patch.object(s, 'BASE', base.as_posix()), \
                 patch.object(s, 'RUNTIME', runtime.as_posix()), \
                 patch.object(s, 'JOURNAL', journal_path.as_posix()), \
                 patch.object(s, 'XML', f_xml.as_posix()), \
                 patch.object(u, 'boot_token', return_value=['bb10-unified-carriers-v1', 'boot-2']), \
                 patch.object(s, 'phone_idle', return_value=True), \
                 patch.object(s, 'stop_native'), \
                 patch.object(s, 'restore_unicom_provisioning'), \
                 patch.object(n, 'crypto_policy', return_value={'swcr_id': -1, 'crypto_support': 0}), \
                 patch.object(n, 'ims_pids', return_value=[]), \
                 patch.object(n, 'read', side_effect=fake_read):
                with self.assertRaisesRegex(ValueError, 'carrier_configuration_changed'):
                    u.reconcile()

    def test_disable_reconciles_previous_boot_journal_when_idle_and_skips_when_stock_ims_running(self):
        import unified_dca
        with patch.object(u, 'setup'), patch.object(u, 'verify'), \
             patch.object(s, 'phone_idle', return_value=True), \
             patch.object(u, 'boot_token', return_value=['boot-2']), \
             patch.object(u.os.path, 'isfile', side_effect=lambda p: p == s.JOURNAL), \
             patch.object(s, 'load', return_value={'boot': ['boot-1']}), \
             patch.object(n, 'atomic'), \
             patch.object(n, 'ims_pids', return_value=[]), \
             patch.object(n, 'crypto_policy', return_value={'swcr_id': -1, 'crypto_support': 0}), \
             patch.object(u, 'reconcile') as reconcile_mock, \
             patch.object(unified_dca, 'restore_radio_overrides', return_value=None):
            res = u.service_action('disable')
        self.assertTrue(res['disabled'])
        reconcile_mock.assert_called_once()

        with patch.object(u, 'setup'), patch.object(u, 'verify'), \
             patch.object(s, 'phone_idle', return_value=True), \
             patch.object(u, 'boot_token', return_value=['boot-2']), \
             patch.object(u.os.path, 'isfile', side_effect=lambda p: p == s.JOURNAL), \
             patch.object(s, 'load', return_value={'boot': ['boot-1']}), \
             patch.object(n, 'atomic'), \
             patch.object(n, 'ims_pids', return_value=[1234]), \
             patch.object(n, 'crypto_policy', return_value={'swcr_id': -1, 'crypto_support': 0}), \
             patch.object(u, 'reconcile') as reconcile_mock, \
             patch.object(unified_dca, 'restore_radio_overrides', return_value=None):
            res2 = u.service_action('disable')
        self.assertTrue(res2['disabled'])
        reconcile_mock.assert_not_called()


class RadioFlashRecoveryGuidanceTests(unittest.TestCase):
    def test_inspect_flash_lock_and_review_dialog_report_radio_stock_recovery(self):
        import preparation_cache
        with tempfile.TemporaryDirectory() as tmp:
            private = Path(tmp) / 'private'
            kit = private / 'root-kit'
            stock_dir = kit / 'stock'
            stock_dir.mkdir(parents=True)
            stock_exe_name = root_setup.stock_firmware('SQC100-3')['extracted_file']
            (stock_dir / stock_exe_name).write_bytes(b'MZ')
            (kit / 'setup-state.json').write_text(json.dumps({
                'variant': 'SQC100-3', 'stage': 'radio_uncertain',
            }), encoding='utf-8')
            (kit / 'flash-os.json').write_text(json.dumps({
                'stage': 'os', 'exit_code': 73, 'writing_started': True, 'writing_complete': True,
            }), encoding='utf-8')
            (kit / 'flash-radio.json').write_text(json.dumps({
                'stage': 'radio', 'exit_code': 36, 'writing_started': False, 'writing_complete': False,
            }), encoding='utf-8')
            lock = private / 'root-flash.lock'
            lock.write_text(json.dumps({
                'pid': 999999, 'pid_created_at': 12345, 'kit': str(kit), 'operation': 'root-flash',
            }), encoding='utf-8')

            with patch.object(root_setup, 'root_lock_path', return_value=lock), \
                 patch.object(root_setup, 'private_root', return_value=private), \
                 patch.object(preparation_cache, 'process_matches', return_value=False):
                info = root_setup.inspect_flash_lock()

            self.assertEqual(info['failed_phase'], 'radio')
            self.assertEqual(info['exit_code'], 36)
            self.assertEqual(info['variant'], 'SQC100-3')
            self.assertEqual(info['stock_recovery_file'], stock_exe_name)

            captured = {}

            def fake_askyesno(title, message, parent=None):
                captured['title'] = title
                captured['message'] = message
                return False

            with patch.object(setup_wizard, 'inspect_flash_lock', return_value=info), \
                 patch.object(setup_wizard.messagebox, 'askyesno', side_effect=fake_askyesno):
                self.assertFalse(setup_wizard.review_flash_lock(None))

            msg = captured['message']
            self.assertIn(stock_exe_name, msg)
            self.assertIn('radio', msg)
            self.assertNotIn('未检测到进入写入阶段', msg)

    def test_root_flash_radio_failure_prints_stock_recovery_guidance(self):
        with tempfile.TemporaryDirectory() as tmp:
            kit = Path(tmp) / 'kit'
            kit.mkdir()
            (kit / 'os.exe').write_bytes(b'MZ')
            (kit / 'radio.exe').write_bytes(b'MZ')
            stdout = io.StringIO()
            state = {'variant': 'SQC100-3', 'platform': 'win32', 'confirmation_token': 'tok'}
            with patch.object(root_flash.sys, 'platform', 'win32'), \
                 patch.object(root_setup, 'prepared_images', return_value=(state, (kit / 'os.exe', kit / 'radio.exe'))), \
                 patch.object(root_flash, 'configure_windows_console'), \
                 patch.object(root_flash, 'run_windows_autoloader', return_value={
                     'stage': 'radio', 'exit_code': 36, 'writing_started': False,
                     'writing_complete': False, 'done': False, 'error_seen': True, 'completed': False,
                 }), \
                 patch.object(root_flash, 'pause_windows_console_on_failure'), \
                 patch.object(sys, 'stdout', stdout):
                code = root_flash.run_stage(kit, 'radio', 'tok')
            self.assertEqual(code, 1)
            out = stdout.getvalue()
            self.assertIn('radio', out)
            self.assertIn('10.3.3.3216', out)
            self.assertNotIn('未检测到进入写入阶段', out)


if __name__ == '__main__':
    unittest.main()
