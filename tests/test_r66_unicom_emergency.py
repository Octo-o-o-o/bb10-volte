"""Unicom emergency-LTE bootstrap. Install probes stay fail-closed."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'device'))
import compatibility as c
import profiles
import service


def unicom_emergency(**extra):
    facts = dict(mcc='460', mnc='01', radio_on=True, lte=True, network_service=33555457,
                 serving_home_operator=True, identity_matches=True)
    facts.update(extra)
    return facts


class UnicomEmergencyTests(unittest.TestCase):
    def test_probe_still_rejects_emergency_bitmap(self):
        facts = unicom_emergency(sim_state='READY', sim_type=2, apn_matches=True, data_connected=True,
                                 data_services_status='ON', data_service_mode='ON',
                                 internet_present=True, internet_enabled=True,
                                 internet_connectable=True, internet_active=True,
                                 observed_data_apn='3gnet')
        checks = {row['id']: row for row in c.network_checks(facts)}
        self.assertEqual(checks['lte']['code'], 'lte_emergency_only')
        self.assertEqual(checks['apn']['code'], 'data_network_emergency_only')
        self.assertEqual(c.network_state(facts), 'not_ready')

    def test_bootstrap_requires_positive_home_cell(self):
        self.assertTrue(service.emergency_ims_bootstrap(unicom_emergency()))
        self.assertFalse(service.emergency_ims_bootstrap(unicom_emergency(serving_home_operator=False)))
        self.assertFalse(service.emergency_ims_bootstrap(unicom_emergency(serving_home_operator=None)))
        hidden = unicom_emergency()
        del hidden['serving_home_operator']
        self.assertFalse(service.emergency_ims_bootstrap(hidden))
        self.assertFalse(service.emergency_ims_bootstrap(unicom_emergency(mcc='302', mnc='490')))
        self.assertFalse(service.emergency_ims_bootstrap(unicom_emergency(lte=False)))
        self.assertFalse(service.emergency_ims_bootstrap(unicom_emergency(network_service=0x200000)))
        self.assertFalse(service.emergency_ims_bootstrap(unicom_emergency(mnc='11')))

    def test_cell_info_supplies_serving_plmn_when_serving_network_is_empty(self):
        attrs = {'cell_info': 'json:' + json.dumps([
            {'tech': 'lte', 'serving': True, 'info': {'mcc': '460', 'mnc': '00', 'cell_id': 268}}])}
        self.assertEqual(c.serving_pair_from_attrs(attrs), ('460', '00'))
        neighbors = {'cell_info': 'json:' + json.dumps([
            {'tech': 'lte', 'serving': False, 'info': {'mcc': '460', 'mnc': '01'}},
            {'tech': 'lte', 'serving': False, 'info': {'mcc': '460', 'mnc': '00'}}])}
        self.assertIsNone(c.serving_pair_from_attrs(neighbors))
        self.assertFalse(c.home_operator('460', '01', '460', '00'))
        self.assertFalse(c.home_operator('460', '01', '310', '260'))
        self.assertTrue(c.home_operator('460', '01', '460', '06'))
        self.assertIsNone(c.home_operator('460', '01', None, None))

    def test_unicom_ims_bearer_is_routable_and_other_carriers_stay_protected(self):
        unicom = profiles.ims_section(profiles.default())
        self.assertIn(b'<ProtectRouting>false</ProtectRouting>', unicom)
        mobile = profiles.read_json(str(ROOT / 'profiles/china-mobile.json'))
        self.assertIn(b'<ProtectRouting>true</ProtectRouting>', profiles.ims_section(mobile))
        explicit = profiles.default()
        explicit['id'] = 'exp-trial-sqc100-3-unicom'
        explicit['runtime']['autostart'] = False
        explicit['experimental'] = {'allow_isim': False, 'allow_stock_default_xml': False}
        explicit['ims']['protect_routing'] = True
        self.assertIn(b'<ProtectRouting>true</ProtectRouting>', profiles.ims_section(explicit))

    def test_mainland_profiles_gain_ims_switches_and_overseas_do_not(self):
        mainland = service.profile_updates(profiles.default(), '460', '01')
        self.assertEqual(mainland[service.IMS]['enableImsSwitch'], 'b:true')
        self.assertEqual(mainland[service.IMS]['enableVolteSwitch'], 'b:true')
        overseas = service.profile_updates(profiles.default(), '302', '490')
        self.assertNotIn('enableImsSwitch', overseas[service.IMS])
        self.assertNotIn('enableVolteSwitch', overseas[service.IMS])
        for value in (None, 'b:true', 'b:false'):
            self.assertTrue(service._valid_initial_pps_value(
                service.IMS, 'enableImsSwitch', value, unified=True))
        self.assertFalse(service._valid_initial_pps_value(
            service.IMS, 'enableImsSwitch', 'n:1', unified=True))


if __name__ == '__main__':
    unittest.main()
