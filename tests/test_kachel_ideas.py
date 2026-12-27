"""Kachel Manager 0.3.30, the ideas' build (Philip 2026-12-15 20:14; formats agreed with wohnzimmer-app for 4.0.1-b13):
the extras' values, the new keys' actions, and what the tablet asks for its ideas (kachel_ideas)."""
import asyncio
import io
import json
import logging
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import core  # noqa: E402
import kachel_ask as ka  # noqa: E402
import kachel_extras as ke  # noqa: E402
import kachel_functions as kf  # noqa: E402
import kachel_ideas as ki  # noqa: E402
import kachel_sources as ks  # noqa: E402
import picture_links  # noqa: E402

TZ = timezone(timedelta(hours=1))


class Sender:
    def __init__(self):
        self.session, self.confirmed, self.name, self.sent = 's' * 16, 'rev1', 'Wohnzimmer', []
        self.features = {'functions', 'extras', 'sources'}

    async def auxiliary(self, message, session=None, revision=None):
        self.sent.append(message)
        return True


class HA:
    def __init__(self):
        self.time_zone = TZ
        self.states = {}
        self.calls, self.asked = [], []
        self.platforms = {}
        self.answers = {}

    def platform_of(self, entity):
        return self.platforms.get(entity)

    async def call_service(self, domain, service, data):
        self.calls.append((domain, service, data))

    async def request(self, kind, **data):
        self.asked.append((kind, data))
        answer = self.answers.get(kind)
        if isinstance(answer, Exception):
            raise answer
        return answer(**data) if callable(answer) else answer

    async def events(self, entities, start, end):
        self.asked.append(('events', {'entities': entities, 'start': start, 'end': end}))
        return self.answers['events']


OFFERED = [{'key': k, 'name': {}, 'domains': d, 'device_class': [], 'required': False} for k, d in (
    ('shopping', ['todo']), ('birthdays', ['calendar']), ('door_cam', ['camera']), ('charge_plan', ['select', 'sensor']),
    ('car_energy', ['sensor']), ('garage', ['cover']), ('parcel_cal', ['calendar']), ('parcel_cal_2', ['calendar']), ('parcel_cal_3', ['calendar']))]


class Manager:
    def __init__(self, folder):
        self.path = Path(folder) / 'screens.json'
        self.ha = HA()
        self.kachel_sources = ks.Sources(folder)
        self.kachel_sources.offered['text.wz'] = {'kind': 'tiles', 'sources': OFFERED}
        self.kachel_sources.chosen['text.wz'] = {'sources': {
            'shopping': 'todo.einkauf', 'birthdays': 'calendar.geburtstage', 'door_cam': 'camera.haustuer',
            'charge_plan': 'select.evcc_wallbox_vehicle_name', 'car_energy': 'sensor.evcc_stat_total_charged_kwh',
            'garage': 'cover.garage', 'parcel_cal': 'calendar.dhl', 'parcel_cal_2': 'calendar.dpd'}, 'room': None}
        self.kachel_functions = kf.Functions(folder)
        self.kachel_guest_wifi = ki.GuestWifi(folder)
        self.page_senders = {'text.wz': Sender()}
        self.links = picture_links.Links()
        self.layouts = {}
        self.alert_cameras = {}
        self.live = SimpleNamespace(link=lambda entity, box, **kw: f'live-{entity}')

    def screen(self, inbox):
        return {'id': inbox, 'ip': '192.168.1.20'}

    async def link_base(self, screen):
        return 'http://192.168.1.2:8098'

    def energy_prefs(self):
        return {}


def ask(manager, what, args):
    with mock.patch.object(ks, 'screen_of_device', lambda m, d: 'text.wz'):
        asyncio.run(ka.answer(manager, {'device_id': 'dev', 'id': 'q1', 'what': what, 'args': args}))
    return manager.page_senders['text.wz'].sent[-1]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.m = Manager(self.tmp.name)
        ki._months.clear()
        ki._decks.clear()


class ExtrasOfTheBuild(unittest.TestCase):
    KEYS = ['shopping', 'bins_eve', 'birthdays', 'guest_wifi', 'window_open', 'door_cam', 'welcome_back', 'rain_soon',
            'pv_light', 'charge_plan', 'month_review', 'photo_frame', 'parcel_brief', 'football', 'news',
            'card_bins', 'card_warning', 'card_house', 'card_trip', 'good_night', 'bath_busy']

    def test_twelve_new_ideas_each_on_or_off(self):
        self.assertEqual([idea for idea, _ in ke.IDEAS], ['morning', 'leave', *self.KEYS])
        self.assertEqual(ke.clean({'door_cam': {'on': False}, 'shopping': {'on': True}}), {'door_cam': {'on': False}})
        self.assertEqual(ke.full(None, ['pv_light'])['pv_light'], {'on': True})

    def test_values_kept_only_when_set_and_not_the_default_and_in_range(self):
        self.assertIsNone(ke.clean_values({'bins_eve': {'at': '19:00'}, 'window_open': {'minutes': 30, 'below': ''}}))
        self.assertEqual(ke.clean_values({'bins_eve': {'at': '20:30'}, 'window_open': {'minutes': 45.0, 'below': 8.5},
                                          'pv_light': {'cheap': 0.25, 'green_w': 2000}}),
                         {'bins_eve': {'at': '20:30'}, 'window_open': {'minutes': 45, 'below': 8.5}, 'pv_light': {'cheap': 0.25, 'green_w': 2000}})
        for bad in ({'bins_eve': {'at': '23:00'}}, {'bins_eve': {'at': '7:00'}}, {'window_open': {'minutes': 4}},
                    {'window_open': {'minutes': 30.5}}, {'window_open': {'below': True}}, {'pv_light': {'cheap': 2}},
                    {'pv_light': {'red_w': 1}}, {'morning': {'at': '06:00'}}, {'window_open': 30}, ['x']):
            with self.assertRaises(ValueError, msg=bad):
                ke.clean_values(bad)

    def test_values_go_with_the_extras_and_the_folder_stays_here(self):
        stored = kf.clean({'extra_values': {'window_open': {'minutes': 45}, 'bins_eve': {'at': '20:00'}},
                           'photo_folder': 'media-source://media_source/local/fotos'})
        self.assertEqual(stored, {'extra_values': {'window_open': {'minutes': 45}, 'bins_eve': {'at': '20:00'}},
                                  'photo_folder': 'media-source://media_source/local/fotos'})
        for bad in ({'photo_folder': '/media/fotos'}, {'extra_values': {'window_open': {'minutes': 1}}}):
            with self.assertRaises(ValueError, msg=bad):
                kf.clean(bad)
        manager = SimpleNamespace(ha=SimpleNamespace(states={}))
        b13 = SimpleNamespace(features={'functions', 'extras'}, kachel={'extras': ['window_open', 'photo_frame']})
        going = kf.going(manager, stored, b13)
        self.assertEqual(going['extra_values'], {'window_open': {'minutes': 45}})
        self.assertNotIn('photo_folder', going)
        self.assertEqual(going['extras'], {'window_open': {'on': True}, 'photo_frame': {'on': True}})
        older = SimpleNamespace(features={'functions'}, kachel={})
        self.assertEqual(kf.going(manager, stored, older), {})


class Keys(Base):
    def press(self, **body):
        with mock.patch.object(ks, 'screen_of_device', lambda m, d: 'text.wz'):
            return asyncio.run(ks.press(self.m, {'device_id': 'dev', **body}))

    def test_shopping_list_adds_and_completes(self):
        self.assertTrue(self.press(key='shopping', action='add_item', value='  Milch '))
        self.assertTrue(self.press(key='shopping', action='complete', value='uid-7'))
        self.assertEqual(self.m.ha.calls, [('todo', 'add_item', {'entity_id': 'todo.einkauf', 'item': 'Milch'}),
                                           ('todo', 'update_item', {'entity_id': 'todo.einkauf', 'item': 'uid-7', 'status': 'completed'})])
        self.assertFalse(self.press(key='shopping', action='add_item', value=' '))
        self.assertFalse(self.press(key='shopping', action='add_item', value='x' * 256))
        self.assertFalse(self.press(key='garage', action='add_item', value='Milch'), 'only a to-do list')

    def test_the_charge_plan_on_an_evcc_vehicle(self):
        self.m.ha.states['select.evcc_wallbox_vehicle_name'] = {'state': 'db:14', 'attributes': {}}
        self.assertFalse(self.press(key='charge_plan', action='plan_clear'), 'not evcc yet')
        self.m.ha.platforms['select.evcc_wallbox_vehicle_name'] = 'evcc_intg'
        tomorrow = (datetime.now(TZ) + timedelta(days=1)).strftime('%Y-%m-%dT07:00')
        self.assertTrue(self.press(key='charge_plan', action='plan', value=f'{tomorrow}|80'))
        self.assertTrue(self.press(key='charge_plan', action='plan_clear'))
        self.assertEqual(self.m.ha.calls, [
            ('evcc_intg', 'set_vehicle_plan', {'vehicle': 'db:14', 'startdate': tomorrow.replace('T', ' ') + ':00', 'soc': 80}),
            ('evcc_intg', 'del_vehicle_plan', {'vehicle': 'db:14'})])
        past = (datetime.now(TZ) - timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
        far = (datetime.now(TZ) + timedelta(days=9)).strftime('%Y-%m-%dT%H:%M')
        for value in (f'{past}|80', f'{far}|80', f'{tomorrow}|3', f'{tomorrow}|101', tomorrow, None):
            self.assertFalse(self.press(key='charge_plan', action='plan', value=value), value)

    def test_the_plan_is_read_from_its_loadpoints_sensors(self):
        states = self.m.ha.states
        entity = 'select.evcc_wallbox_vehicle_name'
        states[entity] = {'state': 'db:14', 'attributes': {}}
        self.m.ha.platforms[entity] = 'evcc_intg'
        self.assertIsNone(ks.plan_of(self.m, entity, states), 'time sensor off: not known')
        states['sensor.evcc_wallbox_effective_plan_time'] = {'state': 'unknown'}
        states['sensor.evcc_wallbox_effective_plan_soc'] = {'state': '0'}
        self.assertEqual(ks.plan_of(self.m, entity, states), '')
        states['sensor.evcc_wallbox_effective_plan_time'] = {'state': '2026-12-16T06:00:00+00:00'}
        states['sensor.evcc_wallbox_effective_plan_soc'] = {'state': '80'}
        self.assertEqual(ks.extras_of(self.m, entity, states), {'x': {'plan': '2026-12-16T07:00|80'}})
        self.assertIsNone(ks.plan_of(self.m, 'select.auto_modus', states))

    def test_up_to_32_sources_and_the_message_stays_small(self):
        many = [{'key': f'k{i}', 'domains': ['sensor']} for i in range(40)]
        self.assertEqual(len(ks.hello({'sources': many})['sources']), 32)
        self.m.kachel_sources.offered['text.wz'] = ks.hello({'sources': many})
        self.m.kachel_sources.chosen['text.wz'] = {'sources': {f'k{i}': f'sensor.lang_{i:02d}' for i in range(32)}, 'room': 'Wohnzimmer'}
        for i in range(32):
            self.m.ha.states[f'sensor.lang_{i:02d}'] = {'state': '1', 'attributes': {'friendly_name': f'Ein sehr, sehr langer Name für den Sensor im Wohnzimmer an der Wand neben dem Fenster, Nummer {i}'}}
        message = ks.message(self.m, 'text.wz', {})
        self.assertLessEqual(len(json.dumps(message, ensure_ascii=False).encode()), ks.SOURCES_BYTES)
        self.assertEqual(len(message['sources']), 32)
        self.assertIn('names', message, 'cut first')
        self.assertTrue(all(len(n) <= ks.NAME_SHORT for n in message['names'].values()))


class Events(Base):
    def test_the_days_events_of_the_chosen_calendar(self):
        self.m.ha.answers['events'] = {'calendar.geburtstage': [
            {'summary': 'Oma 80', 'start': '2026-12-16', 'end': '2026-12-17'},
            {'summary': 'Anna', 'start': '2026-12-15', 'end': '2026-12-16'},
            {'summary': 'Feier', 'start': '2026-12-16T18:00:00+01:00', 'end': '2026-12-16T22:00:00+01:00'}]}
        msg = ask(self.m, 'events', {'source': 'birthdays', 'from': '2026-12-15', 'days': 2})
        self.assertTrue(msg['ok'], msg)
        self.assertEqual(msg['data'], {'events': [
            {'summary': 'Anna', 'start': '2026-12-15', 'end': '2026-12-16', 'all_day': True, 'source': 'birthdays', 'status': ''},
            {'summary': 'Oma 80', 'start': '2026-12-16', 'end': '2026-12-17', 'all_day': True, 'source': 'birthdays', 'status': ''},
            {'summary': 'Feier', 'start': '2026-12-16T18:00+01:00', 'end': '2026-12-16T22:00+01:00', 'all_day': False, 'source': 'birthdays', 'status': ''}]})
        start = self.m.ha.asked[-1][1]['start']
        self.assertEqual((start.isoformat(), self.m.ha.asked[-1][1]['end'] - start), ('2026-12-15T00:00:00+01:00', timedelta(days=2)))

    def test_too_many_are_cut_and_only_a_chosen_calendar(self):
        self.m.ha.answers['events'] = {'calendar.geburtstage': [{'summary': 'x' * 120, 'start': f'2026-12-{d:02d}', 'end': '2026-12-31'} for d in range(1, 31)] * 2}
        msg = ask(self.m, 'events', {'source': 'birthdays', 'days': 7})
        self.assertTrue(msg['data']['more'])
        self.assertLessEqual(len(json.dumps(msg, ensure_ascii=False).encode()), 4096)
        self.assertTrue(all(len(e['summary']) == 80 for e in msg['data']['events']))
        for args, word in (({'source': 'garage'}, 'source'), ({'source': 'birthdays', 'days': 8}, 'days'), ({'source': 'birthdays', 'from': '15.12.'}, 'from')):
            self.assertEqual(ask(self.m, 'events', args)['error'], word, args)


class ParcelCalendars(Base):
    def test_several_calendars_at_once_each_row_with_its_source(self):
        self.m.ha.answers['events'] = {'calendar.dhl': [{'summary': 'DHL Zustellung', 'start': '2026-12-16T14:00:00+01:00', 'end': '2026-12-16T16:00:00+01:00',
                                                         'description': 'Sendung 00340434\nStatus: Out_For_Delivery\nAbsender: Shop'}],
                                       'calendar.dpd': [{'summary': 'DPD', 'start': '2026-12-16T10:00:00+01:00', 'end': '2026-12-16T11:00:00+01:00'}]}
        msg = ask(self.m, 'events', {'source': ['parcel_cal', 'parcel_cal_2', 'parcel_cal_3'], 'from': '2026-12-16'})
        self.assertTrue(msg['ok'], msg)
        self.assertEqual([(e['summary'], e['source'], e['status']) for e in msg['data']['events']],
                         [('DPD', 'parcel_cal_2', ''), ('DHL Zustellung', 'parcel_cal', 'out_for_delivery')])
        self.assertNotIn('description', msg['data']['events'][1])
        self.assertEqual(sorted(self.m.ha.asked[-1][1]['entities']), ['calendar.dhl', 'calendar.dpd'])
        self.assertEqual(ask(self.m, 'events', {'source': ['parcel_cal_3']})['error'], 'source')
        self.assertEqual(ask(self.m, 'events', {'source': []})['error'], 'source')

    def test_the_briefing_is_an_idea_with_its_time(self):
        self.assertEqual(ke.full(None, ['parcel_brief']), {'parcel_brief': {'on': True, 'doorbell': True, 'evening': True}})
        self.assertEqual(ke.clean_values({'parcel_brief': {'at': '18:00'}}), None)
        self.assertEqual(ke.clean_values({'parcel_brief': {'at': '19:30'}}), {'parcel_brief': {'at': '19:30'}})
        with self.assertRaises(ValueError):
            ke.clean_values({'parcel_brief': {'at': '23:00'}})


class DoorCamera(Base):
    def test_live_by_source_only_for_a_chosen_camera(self):
        msg = ask(self.m, 'live', {'source': 'door_cam'})
        self.assertTrue(msg['ok'], msg)
        self.assertIn('live-camera.haustuer', msg['data']['url'])
        self.assertTrue(ask(self.m, 'live', {'source': 'door_cam', 'entity': 'camera.haustuer', 'room': '1280x800'})['ok'])
        self.assertEqual(ask(self.m, 'live', {'source': 'door_cam', 'entity': 'camera.garten'})['error'], 'entity')
        self.assertEqual(ask(self.m, 'live', {'source': 'garage'})['error'], 'source')
        # 0.3.34 (T510 16.12.): a camera chosen as a source shows also when the device names it by entity.
        self.assertTrue(ask(self.m, 'live', {'entity': 'camera.haustuer'})['ok'], 'a chosen source camera by entity')
        self.assertEqual(ask(self.m, 'live', {'entity': 'camera.nachbar'})['error'], 'entity', 'by entity only its own cameras')


class GuestWifiAsk(Base):
    def test_kept_without_the_password_in_the_view_or_the_log(self):
        with self.assertLogs('screen_manager', logging.INFO) as logs:
            view = self.m.kachel_guest_wifi.put({'ssid': 'Gäste', 'password': 'geheim-12345', 'security': 'WPA'})
        self.assertEqual(view, {'ssid': 'Gäste', 'security': 'WPA', 'hidden': False, 'password_set': True})
        self.assertNotIn('geheim', ' '.join(logs.output))
        self.assertEqual(self.m.kachel_guest_wifi.put({'ssid': 'Gäste', 'password': None, 'security': 'WPA', 'hidden': True})['password_set'], True)
        again = ki.GuestWifi(self.tmp.name)
        self.assertEqual(again.data['password'], 'geheim-12345')
        for bad in ({'ssid': 'x' * 33}, {'ssid': 'a', 'security': 'WPA2'}, {'ssid': 'a', 'password': 'kurz', 'security': 'WPA'}, []):
            with self.assertRaises(ValueError, msg=bad):
                self.m.kachel_guest_wifi.put(bad)
        self.assertEqual(self.m.kachel_guest_wifi.put({'ssid': 'Offen', 'security': 'nopass', 'password': 'egal-egal'})['password_set'], False)

    def test_the_tablet_asks_and_gets_it_unless_off_or_not_set(self):
        self.assertEqual(ask(self.m, 'guest_wifi', {})['error'], 'not_set')
        self.m.kachel_guest_wifi.put({'ssid': 'Gäste', 'password': 'geheim-12345', 'security': 'WPA'})
        with self.assertLogs('screen_manager', logging.INFO) as logs:
            logging.getLogger('screen_manager').info('start')
            msg = ask(self.m, 'guest_wifi', {})
        self.assertEqual(msg['data'], {'ssid': 'Gäste', 'password': 'geheim-12345', 'security': 'WPA', 'hidden': False})
        self.assertNotIn('geheim', ' '.join(logs.output))
        self.m.kachel_functions.put('text.wz', {'extras': {'guest_wifi': {'on': False}}})
        self.assertEqual(ask(self.m, 'guest_wifi', {})['error'], 'off')


class MonthReview(Base):
    PREFS = {'energy_sources': [{'type': 'solar', 'stat_energy_from': 'sensor.pv'},
                                {'type': 'grid', 'stat_energy_from': 'sensor.bezug', 'stat_energy_to': 'sensor.einspeisung', 'number_energy_price': 0.30},
                                {'type': 'battery', 'stat_energy_from': 'sensor.akku_aus', 'stat_energy_to': 'sensor.akku_ein'}]}

    def test_the_review_from_the_energy_settings_and_the_cars_source(self):
        self.m.energy_prefs = lambda: self.PREFS
        stats = {'sensor.pv': [{'change': 300.0}], 'sensor.bezug': [{'change': 200.0}], 'sensor.einspeisung': [{'change': 100.0}],
                 'sensor.akku_aus': [{'change': 40.0}], 'sensor.akku_ein': [{'change': 40.0}], 'sensor.evcc_stat_total_charged_kwh': [{'change': 123.44}]}
        self.m.ha.answers['recorder/statistics_during_period'] = stats
        msg = ask(self.m, 'month_review', {'month': '2026-11'})
        self.assertTrue(msg['ok'], msg)
        self.assertEqual(msg['data'], {'month': '2026-11', 'consumption_kwh': 400.0, 'self_share_pct': 50.0, 'car_kwh': 123.4, 'saved_eur': 60.0})
        kind, data = self.m.ha.asked[-1]
        self.assertEqual((kind, data['period'], data['start_time'], data['end_time']),
                         ('recorder/statistics_during_period', 'month', '2026-11-01T00:00:00+01:00', '2026-12-01T00:00:00+01:00'))
        self.assertIn('sensor.evcc_stat_total_charged_kwh', data['statistic_ids'])

    def test_unknown_parts_are_null_and_a_month_not_over_is_not_ready(self):
        self.assertEqual(ki.review(None, None, None), {'consumption_kwh': None, 'self_share_pct': None, 'car_kwh': None, 'saved_eur': None})
        this = datetime.now(TZ).strftime('%Y-%m')
        self.assertEqual(ask(self.m, 'month_review', {'month': this})['error'], 'not_ready')
        self.assertEqual(ask(self.m, 'month_review', {'month': '2026-13'})['error'], 'month')
        self.m.ha.answers['energy/get_prefs'] = {}
        msg = ask(self.m, 'month_review', {})
        last = (datetime.now(TZ).replace(day=1) - timedelta(days=1)).strftime('%Y-%m')
        self.assertEqual(msg['data']['month'], last)
        self.assertIsNone(msg['data']['consumption_kwh'])


class FakePhotos:
    def __init__(self, photos, read=True):
        self.list, self.read = photos, read
        self.fetched = []

    def folder(self, source):
        return SimpleNamespace(photos=self.list, read_at=1.0 if self.read else 0.0, failed_at=0.0, task=None if self.read else object())

    async def request(self, kind, **data):
        return {'url': f"/media/local/{data['media_content_id'][-5:]}?authSig=x"}

    async def fetch(self, address):
        self.fetched.append(address)
        from PIL import Image
        out = io.BytesIO()
        Image.new('RGB', (4000, 3000), (200, 50, 50)).save(out, 'JPEG')
        return out.getvalue()


class PhotoFrame(Base):
    def test_no_folder_is_no_source_and_a_folder_being_read_is_wait(self):
        self.m.photos = FakePhotos([])
        self.assertEqual(ask(self.m, 'photos', {'count': 2, 'room': '1920x1200'})['error'], 'no_source')
        self.m.kachel_functions.put('text.wz', {'photo_folder': 'media-source://media_source/local/fotos'})
        self.m.photos = FakePhotos([], read=False)
        self.assertEqual(ask(self.m, 'photos', {'count': 2, 'room': '1920x1200'})['error'], 'wait')
        self.m.kachel_functions.put('text.wz', {'photo_folder': 'media-source://media_source/local/fotos', 'extras': {'photo_frame': {'on': False}}})
        self.m.photos = FakePhotos(['media-source://a/1.jpg'])
        self.assertEqual(ask(self.m, 'photos', {})['error'], 'no_source')

    def test_links_that_load_each_photo_once_as_a_jpeg_in_its_room(self):
        self.m.kachel_functions.put('text.wz', {'photo_folder': 'media-source://media_source/local/fotos'})
        self.m.photos = FakePhotos([f'media-source://a/{i}.jpg' for i in range(5)])
        msg = ask(self.m, 'photos', {'count': 3, 'room': '1920x1200'})
        self.assertTrue(msg['ok'], msg)
        self.assertEqual(msg['data']['seconds'], 1800)
        urls = [p['url'] for p in msg['data']['photos']]
        self.assertEqual(len(set(urls)), 3)
        self.assertEqual(self.m.photos.fetched, [], 'nothing fetched before a load')
        token = urls[0].rsplit('/', 1)[1].split('.')[0]
        status, body, tag, kind = asyncio.run(self.m.links.serve(token))
        self.assertEqual((status, kind), (200, 'image/jpeg'))
        from PIL import Image
        with Image.open(io.BytesIO(body)) as image:
            self.assertLessEqual(max(image.size), 1024)
        self.assertEqual(asyncio.run(self.m.links.serve(token, tag))[0], 304)
        self.assertEqual(len(self.m.photos.fetched), 1, 'fetched once')
        self.assertEqual(ask(self.m, 'photos', {'count': 11})['error'], 'count')


class Tiles(unittest.TestCase):
    def test_the_traffic_light_and_the_guests_wifi_are_built_in_tiles(self):
        for entity in ('screen.pv_light', 'screen.guest_wifi'):
            self.assertIn(entity, core.BUILTIN)
            self.assertTrue(core.builtin_name(entity))


if __name__ == '__main__':
    unittest.main()
