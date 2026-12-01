"""Regression tests for v0.5.0-r64 / mobile 0.2.6.0 overseas multi-RAT preservation."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'device'))
sys.path.insert(0, str(ROOT / 'tools'))

import carrier_policy as policy
import compatibility
import overseas_carrier
import profiles
import unified_dca
import unified_install
import unified_service


def _sqc100_5_facts():
    return {
        'variant': 'SQC100-5',
        'os_version': '10.3.3.3216',
        'board_type': 'CLASSICVZW',
    }


def _kt_45008_trial(lte_only=None):
    cfg = {
        'schema': 2,
        'enabled': True,
        'mcc': '450',
        'mncs': ['08'],
        'allow_isim': True,
        'allow_stock_default_xml': True,
        'data_apns': ['lte.ktfwing.com'],
        'ims': {
            'apn': 'ims',
            'ip_family': 'IPv4v6',
            'home_domain': 'auto',
            'sms': True,
        },
    }
    if lte_only is not None:
        cfg['lte_only'] = lte_only
    return profiles.validate_exp_trial(cfg)


class OverseasMultiRatPreservationTests(unittest.TestCase):
    def test_schema2_lte_only_validation_and_default_omission(self):
        # Default overseas build omits lte_only (preserves stock multi-RAT)
        cfg = overseas_carrier.build_trial_config('450', ['08'], ['lte.ktfwing.com'], allow_isim=True)
        self.assertNotIn('lte_only', cfg)
        prof = profiles.exp_trial_profile('450', '08', trial=cfg)
        self.assertNotIn('lte_only', prof['experimental'])

        # Explicit lte_only=True is validated and propagated to experimental profile
        cfg_opt = overseas_carrier.build_trial_config('450', ['08'], ['lte.ktfwing.com'],
                                                      allow_isim=True, lte_only=True)
        self.assertIs(cfg_opt['lte_only'], True)
        prof_opt = profiles.exp_trial_profile('450', '08', trial=cfg_opt)
        self.assertIs(prof_opt['experimental']['lte_only'], True)

        # Explicit lte_only=False is accepted by validator and does not enable locking
        cfg_false = _kt_45008_trial(lte_only=False)
        prof_false = profiles.exp_trial_profile('450', '08', trial=cfg_false)
        self.assertNotIn('lte_only', prof_false['experimental'])

        # Non-boolean lte_only must be rejected
        bad = _kt_45008_trial()
        bad['lte_only'] = 'yes'
        with self.assertRaises(ValueError):
            profiles.validate_exp_trial(bad)

        # Schema 1 rejects lte_only (Schema 2 only)
        s1 = {
            'schema': 1, 'enabled': True, 'mcc': '450', 'mncs': ['08'],
            'allow_isim': True, 'allow_stock_default_xml': True,
            'data_apns': ['lte.ktfwing.com'],
            'ims': {'apn': 'ims', 'ip_family': 'IPv4v6', 'home_domain': 'auto', 'sms': True},
            'lte_only': True,
        }
        with self.assertRaises(ValueError):
            profiles.validate_exp_trial(s1)

    def test_preserves_stock_rat_policy_matrix(self):
        imsi_kt = '450' + '08' + '00000' + '12345'
        imsi_cm = '460' + '00' + '00000' + '12345'
        # 1. Overseas default (KT 450-08, lte_only omitted) -> preserves stock multi-RAT
        with patch.object(profiles, 'load_exp_trial', return_value=_kt_45008_trial()):
            sel_kt = policy.select(_sqc100_5_facts(), {'state': 'READY', 'kind': 18, 'mcc': '450', 'mnc': '08', 'imsi': imsi_kt})
        self.assertEqual(sel_kt['operator'], 'other')
        self.assertTrue(unified_dca.preserves_stock_rat(sel_kt))

        # 2. Overseas explicit lte_only=True -> opts into LTE-only locking
        with patch.object(profiles, 'load_exp_trial', return_value=_kt_45008_trial(lte_only=True)):
            sel_kt_lock = policy.select(_sqc100_5_facts(), {'state': 'READY', 'kind': 18, 'mcc': '450', 'mnc': '08', 'imsi': imsi_kt})
        self.assertEqual(sel_kt_lock['operator'], 'other')
        self.assertFalse(unified_dca.preserves_stock_rat(sel_kt_lock))

        # 3. Overseas auto-stock (operator='other' without experimental dict) -> preserves stock multi-RAT
        sel_auto_stock = {'operator': 'other', 'request': {'profile': profiles.default()}}
        self.assertTrue(unified_dca.preserves_stock_rat(sel_auto_stock))

        # 4. Mainland China 460-* -> NEVER skips ensure_lte_mode (zero China regression)
        with patch.object(profiles, 'load_exp_trial', return_value=None):
            sel_cm = policy.select(_sqc100_5_facts(), {'state': 'READY', 'kind': 2, 'mcc': '460', 'mnc': '00', 'imsi': imsi_cm})
        self.assertEqual(sel_cm['operator'], 'mobile')
        self.assertFalse(unified_dca.preserves_stock_rat(sel_cm))

    def test_prepare_overseas_default_skips_lte_lock_and_releases_stale_override(self):
        imsi_kt = '450' + '08' + '00000' + '12345'
        with patch.object(profiles, 'load_exp_trial', return_value=_kt_45008_trial()):
            sel_kt = policy.select(_sqc100_5_facts(), {'state': 'READY', 'kind': 18, 'mcc': '450', 'mnc': '08', 'imsi': imsi_kt})

        unified_dca.deferred_lte_lock = True
        with patch.object(unified_dca, 'wait_policy_idle'), \
                patch.object(unified_dca, 'restore_network_selection'), \
                patch.object(unified_dca, 'configured_network_lock', return_value=None), \
                patch.object(unified_dca, 'restore_lte_mode', side_effect=lambda: setattr(unified_dca, 'deferred_lte_lock', False)) as rest_lte, \
                patch.object(unified_dca, 'ensure_lte_mode') as ens_lte, \
                patch.object(unified_dca, 'set_usage', return_value={'policy_changed_boot': None, 'boot': None}) as set_use:
            ok = unified_dca.prepare(sel_kt, allow_rplmn_attach=True)
        self.assertTrue(ok)
        rest_lte.assert_called_once()
        ens_lte.assert_not_called()
        self.assertFalse(unified_dca.deferred_lte_lock)
        set_use.assert_called_once_with(0, sel_kt)

    def test_prepare_overseas_opt_in_lte_only_and_china_still_lock_lte(self):
        imsi_kt = '450' + '08' + '00000' + '12345'
        imsi_cu = '460' + '01' + '00000' + '12345'
        with patch.object(profiles, 'load_exp_trial', return_value=_kt_45008_trial(lte_only=True)):
            sel_kt_lock = policy.select(_sqc100_5_facts(), {'state': 'READY', 'kind': 18, 'mcc': '450', 'mnc': '08', 'imsi': imsi_kt})
        with patch.object(profiles, 'load_exp_trial', return_value=None):
            sel_cu = policy.select(_sqc100_5_facts(), {'state': 'READY', 'kind': 2, 'mcc': '460', 'mnc': '01', 'imsi': imsi_cu})

        for sel in (sel_kt_lock, sel_cu):
            with patch.object(unified_dca, 'wait_policy_idle'), \
                    patch.object(unified_dca, 'restore_network_selection'), \
                    patch.object(unified_dca, 'configured_network_lock', return_value=None), \
                    patch.object(unified_dca, 'restore_lte_mode') as rest_lte, \
                    patch.object(unified_dca, 'ensure_lte_mode') as ens_lte, \
                    patch.object(unified_dca, 'set_usage', return_value={'policy_changed_boot': None, 'boot': None}):
                ok = unified_dca.prepare(sel, allow_rplmn_attach=True)
            self.assertTrue(ok)
            rest_lte.assert_not_called()
            ens_lte.assert_called_once_with(sel, allow_rplmn_attach=True)

    def test_wait_for_managed_network_never_calls_ensure_lte_mode_for_overseas_default(self):
        imsi_kt = '450' + '08' + '00000' + '12345'
        with patch.object(profiles, 'load_exp_trial', return_value=_kt_45008_trial()):
            sel_kt = policy.select(_sqc100_5_facts(), {'state': 'READY', 'kind': 18, 'mcc': '450', 'mnc': '08', 'imsi': imsi_kt})

        unified_dca.deferred_lte_lock = True  # Even if artificially set, guard blocks it
        old_profile = unified_service.s.ACTIVE_PROFILE
        unified_service.s.ACTIVE_PROFILE = sel_kt['request']['profile']
        try:
            with patch.object(unified_service.s, 'wait_for_network',
                              side_effect=[RuntimeError('Readiness timed out'), True]), \
                    patch.object(unified_service, '_phase_lock') as lock_cm, \
                    patch.object(unified_service, 'core_stopping', return_value=False), \
                    patch.object(unified_service, 'card', return_value={'state': 'READY', 'kind': 18, 'mcc': '450', 'mnc': '08', 'imsi': imsi_kt}), \
                    patch.object(policy, 'select', return_value=sel_kt), \
                    patch.object(unified_service.s, 'phone_idle', return_value=True), \
                    patch.object(unified_service.n, 'ims_pids', return_value=[]), \
                    patch.object(unified_service.n, 'active_vpn_sessions', return_value=[]), \
                    patch.object(unified_dca, 'ensure_lte_mode') as ens_lte:
                lock_cm.return_value.__enter__.return_value = None
                lock_cm.return_value.__exit__.return_value = False
                ready = unified_service.wait_for_managed_network(_sqc100_5_facts(), sel_kt)
            self.assertTrue(ready)
            ens_lte.assert_not_called()
        finally:
            unified_service.s.ACTIVE_PROFILE = old_profile
            unified_dca.deferred_lte_lock = False

    def test_sqc100_5_kt_45008_baseline_snapshot_passes_network_checks(self):
        # Exact working baseline values observed on Issue #10 SQC100-5 (LTE Band 3, lte.ktfwing.com, USIM+ISIM)
        cfg = _kt_45008_trial()
        prof = profiles.exp_trial_profile('450', '08', trial=cfg)
        snap = {
            'sim_state': 'READY',
            'sim_read_error': False,
            'mcc': '450',
            'mnc': '08',
            'sim_type': 18,
            'identity_matches': True,
            'radio_on': True,
            'lte': True,
            'network_service': 52429834,
            'lte_active_band_mask': 4,
            'lte_band_capability_mask': 4108,
            'data_services_status': 'ON',
            'data_service_mode': 'ON',
            'internet_present': True,
            'internet_enabled': True,
            'internet_connectable': True,
            'internet_active': True,
            'apn_matches': True,
            'data_connected': True,
            'network_read_error': False,
            'data_settings_read_error': False,
            'stock_apn_bootstrap_eligible': False,
        }
        self.assertEqual(compatibility.network_state(snap, prof), 'ready')

    def test_previous_payloads_includes_0_2_5_0_for_in_place_upgrade(self):
        self.assertIn('bfdb6412081c67ab23f7dca8ee425c2a45092f1f4797fef779c38be975559f02',
                      unified_install.PREVIOUS_PAYLOADS)

    def test_ai_skill_overseas_set_forwards_lte_only_flag(self):
        import ai_skill
        saved_cfgs = []

        class _StubAuto:
            def __init__(self, _client):
                pass

            def set_exp_trial(self, cfg):
                saved_cfgs.append(cfg)
                return {'saved': True, 'active': True, 'summary': {}, 'probe': {}}

        with patch.object(ai_skill.connection, 'resolve_connection', return_value=(MagicMock(), {})), \
                patch.object(ai_skill, 'AutoClient', _StubAuto):
            rc1, out1 = ai_skill.run(['overseas', 'set', '--plmn', '450-08', '--allow-isim'])
            rc2, out2 = ai_skill.run(['overseas', 'set', '--plmn', '450-08', '--allow-isim', '--lte-only'])
        self.assertEqual(rc1, 0)
        self.assertEqual(rc2, 0)
        self.assertTrue(out1['saved'] and out2['saved'])
        self.assertNotIn('lte_only', saved_cfgs[0])
        self.assertIs(saved_cfgs[1]['lte_only'], True)


if __name__ == '__main__':
    unittest.main()
