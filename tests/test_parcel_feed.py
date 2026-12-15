"""Kachel Manager: x.parcels for a Kachel tablet's parcel page (W6 P2, parcel_feed)."""
import os
import sys
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'screen_manager', 'app'))
import parcel_feed as pf  # noqa: E402

NOW = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
STATES = {
    'sensor.parcel_aggregator_incoming_parcels': {'state': '2', 'attributes': {'parcels': [
        {'carrier': 'DHL', 'barcode': 'A1', 'status': 'in_transit', 'raw_status': 'Unterwegs', 'sender': 'Shop',
         'planned_from': '2026-12-15T10:00:00+01:00', 'planned_to': '2026-12-15T14:00:00+01:00', 'pickup': False},
        {'carrier': 'DPD', 'barcode': 'B2', 'status': 'pickup', 'raw_status': 'Im Paketshop', 'pickup': True}]}},
    'sensor.parcel_aggregator_delivered_parcels': {'state': '2', 'attributes': {'parcels': [
        {'carrier': 'UPS', 'barcode': 'C3', 'raw_status': 'Zugestellt', 'delivered_at': '2026-12-15T08:00:00+00:00'},
        {'carrier': 'UPS', 'barcode': 'D4', 'raw_status': 'Zugestellt', 'delivered_at': '2026-12-13T08:00:00+00:00'}]}},
    'sensor.dhl_a1': {'state': 'x', 'attributes': {'barcode': 'A1', 'raw': {'order_status': 'Heute zugestellt', 'items': ['Buch', 'Stift']}}},
    'sensor.ups_c3': {'state': 'x', 'attributes': {'barcode': 'C3', 'raw': {'contents': [{'name': 'Schuhe'}]}}},
}


class Parcels(unittest.TestCase):
    def test_wanted_only_for_a_sensor_with_parcels(self):
        self.assertTrue(pf.wanted('sensor.parcel_aggregator_incoming_parcels', STATES['sensor.parcel_aggregator_incoming_parcels']['attributes']))
        self.assertFalse(pf.wanted('sensor.dhl_a1', STATES['sensor.dhl_a1']['attributes']))
        self.assertFalse(pf.wanted('binary_sensor.x', {'parcels': []}))

    def test_on_the_way_then_delivered_within_a_day(self):
        out = pf.parcels('sensor.parcel_aggregator_incoming_parcels', STATES, NOW)
        self.assertEqual([p['barcode'] for p in out], ['A1', 'B2', 'C3'])
        self.assertEqual(out[0], {'carrier': 'DHL', 'barcode': 'A1', 'status': 'in_transit', 'text': 'Heute zugestellt',
                                  'item': 'Buch', 'sender': 'Shop', 'from': '2026-12-15T10:00:00+01:00',
                                  'to': '2026-12-15T14:00:00+01:00', 'pickup': False})
        self.assertEqual(out[1]['text'], 'Im Paketshop')
        self.assertTrue(out[1]['pickup'])
        self.assertEqual(out[2]['status'], 'delivered')
        self.assertEqual(out[2]['item'], 'Schuhe')
        self.assertEqual(out[2]['done'], '2026-12-15T08:00:00+00:00')

    def test_at_most_twenty(self):
        many = {'sensor.p_incoming_parcels': {'attributes': {'parcels': [{'barcode': str(i)} for i in range(30)]}}}
        self.assertEqual(len(pf.parcels('sensor.p_incoming_parcels', many, NOW)), 20)

    def test_odd_values_do_not_break_it(self):
        odd = {'sensor.p_incoming_parcels': {'attributes': {'parcels': ['x', None, {'barcode': 5, 'sender': 3, 'pickup': 'yes'}]}}}
        self.assertEqual(pf.parcels('sensor.p_incoming_parcels', odd, NOW),
                         [{'carrier': '', 'barcode': '5', 'status': '', 'text': '', 'item': '', 'sender': '', 'from': '', 'to': '', 'pickup': False}])


    def test_the_list_fits_its_state_message(self):
        long = {'sensor.p_incoming_parcels': {'attributes': {'parcels': [
            {'carrier': 'DHL', 'barcode': f'JJD0000000000{i:04d}', 'status': 'in_transit', 'raw_status': 'Die Sendung wurde im Start-Paketzentrum bearbeitet. ' * 3,
             'sender': 'Ein sehr langer Absendername GmbH & Co. KG', 'planned_from': '2026-12-15T10:00:00+01:00', 'planned_to': '2026-12-15T14:00:00+01:00'}
            for i in range(20)]}}}
        out = pf.parcels('sensor.p_incoming_parcels', long, NOW)
        self.assertLessEqual(pf.size(out), pf.BUDGET)
        self.assertGreater(len(out), 5)
        self.assertEqual(out[0]['barcode'], 'JJD00000000000000', 'the first stay')
        small = pf.parcels('sensor.parcel_aggregator_incoming_parcels', STATES, NOW)
        self.assertEqual(small[0]['text'], 'Heute zugestellt', 'a list that fits is not cut')


if __name__ == '__main__':
    unittest.main()
