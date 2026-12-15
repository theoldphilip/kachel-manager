"""Kachel Manager: the sources of a Spezialanzeige (screen_manager/app/kachel_sources.py), as agreed with fire-app and
laufband-app on 2026-11-24: read from the hello, checked, kept per inbox and by MAC, sent with the values in the
device's session, and a button of the device performs the action of its source."""
import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel  # noqa: E402
import kachel_functions as kf  # noqa: E402
import kachel_sources as ks  # noqa: E402

LAUFBAND = {'features': ['functions', 'sources'], 'kind': 'special', 'sources': [
    {'key': 'temperature', 'name': {'de': 'Raumtemperatur', 'en': 'Room temperature'}, 'domains': ['sensor'], 'device_class': ['temperature']},
    {'key': 'light', 'name': {'de': 'Licht', 'en': 'Light'}, 'domains': ['switch', 'light']},
    {'key': 'emergency', 'name': {'de': 'Notfall', 'en': 'Emergency'}, 'domains': ['switch', 'script', 'button']},
    {'key': 'power', 'name': {'de': 'Leistungsmesser', 'en': 'Power meter'}, 'domains': ['sensor'], 'device_class': ['power']}]}

STATES = {
    'sensor.hobby_temp': {'state': '21.5', 'attributes': {'device_class': 'temperature', 'unit_of_measurement': '°C', 'friendly_name': 'Hobby Temperatur'}},
    'sensor.steckdose_power': {'state': '120', 'attributes': {'device_class': 'power', 'unit_of_measurement': 'W', 'friendly_name': 'Laufband Leistung'}},
    'sensor.feuchte': {'state': '40', 'attributes': {'device_class': 'humidity'}},
    'switch.hobby_deckenlicht': {'state': 'off', 'attributes': {'friendly_name': 'Hobby Deckenlicht'}},
}


class Hello(unittest.TestCase):
    def test_a_spezialanzeige_and_its_sources(self):
        said = ks.hello(LAUFBAND)
        self.assertEqual(said['kind'], 'special')
        self.assertEqual([s['key'] for s in said['sources']], ['temperature', 'light', 'emergency', 'power'])
        self.assertEqual(said['sources'][0], {'key': 'temperature', 'name': {'de': 'Raumtemperatur', 'en': 'Room temperature'},
                                              'domains': ['sensor'], 'device_class': ['temperature'], 'required': False})

    def test_a_tablet_and_what_is_left_out(self):
        self.assertEqual(ks.hello({'features': ['functions']}), {'kind': 'tiles', 'sources': []})
        said = ks.hello({'kind': 'special', 'sources': [{'key': 'Bad Key', 'domains': ['sensor']}, {'key': 'x', 'domains': []},
                                                        {'key': 'ok', 'domains': ['sensor']}, {'key': 'ok', 'domains': ['light']}, 'junk']})
        self.assertEqual([s['key'] for s in said['sources']], ['ok'])
        many = ks.hello({'sources': [{'key': f's{i}', 'domains': ['sensor']} for i in range(30)]})
        self.assertEqual(len(many['sources']), ks.MAX_SOURCES)


class Clean(unittest.TestCase):
    def test_what_fits(self):
        offered = ks.hello(LAUFBAND)['sources']
        self.assertEqual(ks.clean({'sources': {'temperature': 'sensor.hobby_temp', 'light': 'switch.hobby_deckenlicht', 'power': ''},
                                   'room': ' Hobbyraum '}, offered, STATES),
                         {'sources': {'temperature': 'sensor.hobby_temp', 'light': 'switch.hobby_deckenlicht'}, 'room': 'Hobbyraum'})
        self.assertEqual(ks.clean({}, offered, STATES), {'sources': {}, 'room': None})

    def test_what_is_refused(self):
        offered = ks.hello(LAUFBAND)['sources']
        for bad in ({'sources': {'temperature': 'sensor.feuchte'}}, {'sources': {'light': 'sensor.hobby_temp'}},
                    {'sources': {'treadmill': 'switch.hobby_deckenlicht'}}, {'room': 5}, []):
            with self.assertRaises(ValueError, msg=bad):
                ks.clean(bad, offered, STATES)

    def test_a_pulse_sensor_first(self):
        offered = ks.hello({'sources': [{'key': 'heart_rate', 'name': {'de': 'Pulssensor'}, 'domains': ['sensor']}]})['sources']
        states = {'sensor.aaa_temp': {'state': '21', 'attributes': {'friendly_name': 'Aaa Temperatur', 'unit_of_measurement': '°C'}},
                  'sensor.watch_hr': {'state': '72', 'attributes': {'friendly_name': 'Uhr Herzfrequenz', 'unit_of_measurement': 'bpm'}},
                  'sensor.zz_puls': {'state': '70', 'attributes': {'friendly_name': 'Zz Puls'}}}
        self.assertEqual([entity for entity, _ in ks.choices(offered, states)['heart_rate']],
                         ['sensor.watch_hr', 'sensor.zz_puls', 'sensor.aaa_temp'], 'the likely ones first, then the rest')

    def test_the_trainings_app_sensors_among_many(self):
        # Philip, 2026-11-26: in a large Home Assistant the "Gym …" sensors were cut off by the 300 by name.
        offered = ks.hello({'sources': [
            {'key': 'plan_set', 'name': {'de': 'Trainings-App: Dauer je Satz'}, 'domains': ['sensor']},
            {'key': 'remaining', 'name': {'de': 'Trainings-App: Restzeit'}, 'domains': ['sensor']},
            {'key': 'plan_speed', 'name': {'de': 'Trainings-App: Soll-Tempo'}, 'domains': ['sensor']}]})['sources']
        states = {f'sensor.a{i:04d}': {'state': '1', 'attributes': {'friendly_name': f'A {i:04d}'}} for i in range(1500)}
        states.update({'sensor.gym_training_soll_satz': {'state': 'unknown', 'attributes': {'friendly_name': 'Gym Training Soll Satz'}},
                       'sensor.gym_training_restzeit': {'state': 'unknown', 'attributes': {'friendly_name': 'Gym Training Restzeit'}},
                       'sensor.gym_training_tempo': {'state': 'unknown', 'attributes': {'friendly_name': 'Gym Training Tempo'}},
                       'sensor.gym_training_satz': {'state': 'unknown', 'attributes': {'friendly_name': 'Gym Training Satz'}},
                       'sensor.gym_training_soll_gesamt': {'state': 'unknown', 'attributes': {'friendly_name': 'Gym Training Soll Gesamt'}}})
        found = ks.choices(offered, states)
        top = {key: [entity for entity, _ in found[key][:3]] for key in found}
        # Among the first few, never behind the 1500 others: what a person sees without scrolling.
        self.assertIn('sensor.gym_training_soll_satz', top['plan_set'])
        self.assertEqual(top['remaining'][0], 'sensor.gym_training_restzeit')
        self.assertIn('sensor.gym_training_tempo', top['plan_speed'])
        chosen = ks.choices(offered, states, limit=5, chosen={'remaining': 'sensor.a1499'})
        self.assertIn(['sensor.a1499', 'A 1499'], chosen['remaining'], 'what is chosen is always offered')

    def test_passing_errors(self):
        for error in ('', None, 'Resend needed', 'No matching screen acknowledgment'):
            self.assertTrue(ks.passing(error), error)
        self.assertFalse(ks.passing('The screen did not grant a session'))

    def test_choices_by_device_class(self):
        offered = ks.hello(LAUFBAND)['sources']
        found = ks.choices(offered, STATES)
        self.assertEqual(found['temperature'], [['sensor.hobby_temp', 'Hobby Temperatur']])
        self.assertEqual(found['power'], [['sensor.steckdose_power', 'Laufband Leistung']])
        self.assertEqual(found['emergency'], [['switch.hobby_deckenlicht', 'Hobby Deckenlicht']])


class Sender:
    def __init__(self, hello=LAUFBAND):
        self.session, self.confirmed, self.name = 'a' * 16, 'rev1', 'Laufband'
        self.features = set(hello.get('features', ()))
        self.kachel = ks.hello(hello)
        self.sent = []

    async def auxiliary(self, message, *, session, revision):
        self.sent.append(message)
        return True


class HA:
    def __init__(self):
        self.states = json.loads(json.dumps(STATES))
        self.devices = [{'id': 'tablet', 'area_id': 'hobby', 'connections': [['mac', '3c:19:5e:fa:cd:25']]},
                        {'id': 'inbox-dev', 'via_device_id': 'tablet', 'area_id': None}]
        self.areas = [{'area_id': 'hobby', 'name': 'Hobbyraum'}]
        self.registry = []
        self.calls = []

    async def call_service(self, domain, service, data):
        self.calls.append((domain, service, data))


class Manager:
    def __init__(self, folder, sender):
        self.path = Path(folder) / 'screens.json'
        self.kachel_sources = ks.Sources(folder)
        self.page_senders = {'text.laufband': sender}
        self.ha = HA()

    def screens(self):
        return [{'id': 'text.laufband', 'device_id': 'inbox-dev', 'name': 'Laufband'}]

    def screen(self, inbox):
        return next((s for s in self.screens() if s['id'] == inbox), None)


class Sync(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sender = Sender()
        self.manager = Manager(self.tmp.name, self.sender)

    def tearDown(self):
        self.tmp.cleanup()

    def test_sources_and_values_once_then_on_change(self):
        m = self.manager
        m.kachel_sources.heard('text.laufband', self.sender.kachel)
        m.kachel_sources.put('text.laufband', ks.clean({'sources': {'temperature': 'sensor.hobby_temp', 'light': 'switch.hobby_deckenlicht'}},
                                                       self.sender.kachel['sources'], STATES))
        self.assertTrue(asyncio.run(ks.sync(m, 'text.laufband')))
        self.assertEqual(self.sender.sent[0], {'op': 'sources', 'sources': {'light': 'switch.hobby_deckenlicht', 'temperature': 'sensor.hobby_temp'},
                                               'names': {'light': 'Hobby Deckenlicht', 'temperature': 'Hobby Temperatur'}, 'room': 'Hobbyraum'})
        self.assertIn({'op': 'source_state', 'key': 'temperature', 'state': '21.5', 'unit': '°C'}, self.sender.sent)
        self.assertIn({'op': 'source_state', 'key': 'light', 'state': 'off', 'unit': ''}, self.sender.sent)
        self.assertEqual(len(self.sender.sent), 3)
        self.assertFalse(asyncio.run(ks.sync(m, 'text.laufband')), 'nothing new')
        m.ha.states['sensor.hobby_temp']['state'] = '22.0'
        asyncio.run(ks.sync(m, 'text.laufband'))
        self.assertEqual(self.sender.sent[-1], {'op': 'source_state', 'key': 'temperature', 'state': '22.0', 'unit': '°C'})
        self.assertEqual(len(self.sender.sent), 4)

    def test_room_is_always_there_and_typed_wins(self):
        m = self.manager
        m.kachel_sources.heard('text.laufband', self.sender.kachel)
        m.ha.areas = []
        asyncio.run(ks.sync(m, 'text.laufband'))
        self.assertEqual(self.sender.sent[-1], {'op': 'sources', 'sources': {}, 'names': {}, 'room': ''})
        m.kachel_sources.put('text.laufband', {'sources': {}, 'room': 'Keller'})
        asyncio.run(ks.sync(m, 'text.laufband'))
        self.assertEqual(self.sender.sent[-1]['room'], 'Keller')

    def test_a_tablet_without_the_word_gets_nothing(self):
        sender = Sender({'features': ['functions']})
        manager = Manager(self.tmp.name, sender)
        self.assertFalse(asyncio.run(ks.sync(manager, 'text.laufband')))
        self.assertEqual(sender.sent, [])
        self.assertEqual(manager.kachel_sources.kind('text.laufband'), 'tiles')

    def test_offered_and_chosen_outlast_a_restart_and_a_new_inbox(self):
        m = self.manager
        asyncio.run(ks.sync(m, 'text.laufband'))
        m.kachel_sources.put('text.laufband', {'sources': {'light': 'switch.hobby_deckenlicht'}, 'room': None}, 'aabbccddeeff')
        again = ks.Sources(self.tmp.name)
        self.assertEqual(again.kind('text.laufband'), 'special')
        self.assertEqual(again.get('text.laufband')['sources'], {'light': 'switch.hobby_deckenlicht'})
        self.assertTrue(again.restore('text.neu', 'aabbccddeeff'))
        self.assertEqual(again.get('text.neu')['sources'], {'light': 'switch.hobby_deckenlicht'})
        self.assertFalse(again.restore('text.neu', 'aabbccddeeff'), 'once')

    def test_a_button_performs_its_source(self):
        m = self.manager
        m.kachel_sources.put('text.laufband', {'sources': {'light': 'switch.hobby_deckenlicht', 'emergency': 'script.notaus'}, 'room': None})
        self.assertTrue(asyncio.run(ks.press(m, {'device_id': 'tablet', 'key': 'light', 'action': 'toggle'})))
        self.assertTrue(asyncio.run(ks.press(m, {'device_id': 'inbox-dev', 'key': 'emergency', 'action': 'press'})))
        self.assertEqual(m.ha.calls, [('switch', 'toggle', {'entity_id': 'switch.hobby_deckenlicht'}),
                                      ('script', 'turn_on', {'entity_id': 'script.notaus'})])
        for body in ({'device_id': 'tablet', 'key': 'power', 'action': 'toggle'}, {'device_id': 'other', 'key': 'light', 'action': 'toggle'},
                     {'device_id': 'tablet', 'key': 'light', 'action': 'explode'}, None):
            self.assertFalse(asyncio.run(ks.press(m, body)), body)
        self.assertEqual(len(m.ha.calls), 2)


    def test_the_living_rooms_sources_say_what_to_do(self):
        """W6 P4: garage, door lock, car mode, climate, each with its own action; select only one of its options."""
        m = self.manager
        m.ha.states.update({
            'cover.garage': {'state': 'closed', 'attributes': {'current_position': 0, 'friendly_name': 'Garage'}},
            'lock.haustuer': {'state': 'locked', 'attributes': {}},
            'select.auto_modus': {'state': 'Eco', 'attributes': {'options': ['Eco', 'Sport']}},
            'switch.auto_klima': {'state': 'off', 'attributes': {}}})
        m.kachel_sources.put('text.laufband', {'sources': {'garage': 'cover.garage', 'door_lock': 'lock.haustuer',
                                                           'car_mode': 'select.auto_modus', 'car_climate': 'switch.auto_klima'}, 'room': None})
        press = lambda **body: asyncio.run(ks.press(m, {'device_id': 'tablet', **body}))
        self.assertTrue(press(key='garage', action='open'))
        self.assertTrue(press(key='garage', action='stop'))
        self.assertTrue(press(key='door_lock', action='unlock'))
        self.assertTrue(press(key='car_mode', action='select', value='Sport'))
        self.assertTrue(press(key='car_climate', action='turn_on'))
        self.assertEqual(m.ha.calls, [('cover', 'open_cover', {'entity_id': 'cover.garage'}), ('cover', 'stop_cover', {'entity_id': 'cover.garage'}),
                                      ('lock', 'unlock', {'entity_id': 'lock.haustuer'}),
                                      ('select', 'select_option', {'entity_id': 'select.auto_modus', 'option': 'Sport'}),
                                      ('switch', 'turn_on', {'entity_id': 'switch.auto_klima'})])
        for body in ({'key': 'car_mode', 'action': 'select', 'value': 'Turbo'}, {'key': 'car_mode', 'action': 'select'},
                     {'key': 'door_lock', 'action': 'toggle'}, {'key': 'garage', 'action': 'lock'}, {'key': 'car_climate', 'action': 'open'}):
            self.assertFalse(press(**body), body)
        self.assertEqual(len(m.ha.calls), 5)

    def test_a_climate_takes_its_temperature_then_turns_on(self):
        """The car's pre-conditioning (wohnzimmer-app 2026-12-15): temperature first, then turn_on, one after another."""
        m = self.manager
        m.ha.states['climate.niro_climate_control'] = {'state': 'off', 'attributes': {'min_temp': 14, 'max_temp': 30, 'hvac_modes': ['off', 'auto']}}
        m.kachel_sources.put('text.laufband', {'sources': {'car_climate': 'climate.niro_climate_control'}, 'room': None})
        press = lambda **body: asyncio.run(ks.press(m, {'device_id': 'tablet', 'key': 'car_climate', **body}))
        self.assertTrue(press(action='temperature', value='21.5'))
        self.assertTrue(press(action='turn_on'))
        self.assertTrue(press(action='turn_off'))
        self.assertEqual(m.ha.calls, [('climate', 'set_temperature', {'entity_id': 'climate.niro_climate_control', 'temperature': 21.5}),
                                      ('climate', 'turn_on', {'entity_id': 'climate.niro_climate_control'}),
                                      ('climate', 'turn_off', {'entity_id': 'climate.niro_climate_control'})])
        for value in ('13.5', '31', 'warm', 'nan', 'inf', None):
            self.assertFalse(press(action='temperature', value=value), value)
        self.assertEqual(len(m.ha.calls), 3)

    def test_source_state_carries_what_its_domain_needs(self):
        states = {'cover.garage': {'state': 'open', 'attributes': {'current_position': 40, 'friendly_name': 'Garage'}},
                  'select.auto_modus': {'state': 'Eco', 'attributes': {'options': ['Eco', 'Sport'], 'icon': 'x'}},
                  'sensor.t': {'state': '3', 'attributes': {'unit_of_measurement': '°C'}}}
        self.assertEqual(ks.extras_of(self.manager, 'cover.garage', states), {'a': {'current_position': 40}})
        self.assertEqual(ks.extras_of(self.manager, 'select.auto_modus', states), {'a': {'options': ['Eco', 'Sport']}})
        self.assertEqual(ks.extras_of(self.manager, 'sensor.t', states), {})

    def test_a_cover_source_goes_with_its_position_and_again_when_it_moves(self):
        m = self.manager
        self.sender.kachel = {**self.sender.kachel, 'sources': self.sender.kachel['sources'] + [
            {'key': 'garage', 'name': {'de': 'Garage'}, 'domains': ['cover']}]}
        m.ha.states['cover.garage'] = {'state': 'open', 'attributes': {'current_position': 40}}
        m.kachel_sources.put('text.laufband', {'sources': {'garage': 'cover.garage'}, 'room': None})
        asyncio.run(ks.sync(m, 'text.laufband'))
        self.assertIn({'op': 'source_state', 'key': 'garage', 'state': 'open', 'unit': '', 'a': {'current_position': 40}}, self.sender.sent)
        m.ha.states['cover.garage']['attributes']['current_position'] = 60
        asyncio.run(ks.sync(m, 'text.laufband'))
        self.assertEqual(self.sender.sent[-1], {'op': 'source_state', 'key': 'garage', 'state': 'open', 'unit': '', 'a': {'current_position': 60}})


    def test_a_todo_source_brings_its_items(self):
        class Todos:
            numbers = None
            def of(self, entity):
                return [{'uid': 'u1', 'summary': 'Dienst Mo', 'status': 'needs_action'}]
        self.manager.todos = Todos()
        out = ks.extras_of(self.manager, 'todo.vkk', {'todo.vkk': {'state': '1', 'attributes': {'supported_features': 0}}})
        self.assertIn('todo', out['x'])
        self.assertIsInstance(out['x']['todo'], dict)


class Events(unittest.TestCase):
    def test_the_button_event_under_both_platforms(self):
        self.assertIn('kachel.screen_source', kachel.KACHEL_SCREEN_EVENTS)
        self.assertEqual(kachel.as_esphome_event({'event_type': 'kachel.screen_source'})['event_type'], ks.EVENT)


class BatteryLow(unittest.TestCase):
    def test_the_presence_sensors_battery(self):
        functions = {'presence': {'entities': ['binary_sensor.hobby_presence']}}
        registry = [{'entity_id': 'binary_sensor.hobby_presence', 'device_id': 'melder'},
                    {'entity_id': 'sensor.hobby_battery', 'device_id': 'melder'},
                    {'entity_id': 'binary_sensor.hobby_battery_low', 'device_id': 'melder'},
                    {'entity_id': 'sensor.other_battery', 'device_id': 'other'}]
        states = {'sensor.hobby_battery': {'state': '80', 'attributes': {'device_class': 'battery'}},
                  'binary_sensor.hobby_battery_low': {'state': 'off', 'attributes': {'device_class': 'battery'}},
                  'sensor.other_battery': {'state': '3', 'attributes': {'device_class': 'battery'}}}
        self.assertIs(kf.battery_low(functions, registry, states), False)
        states['sensor.hobby_battery']['state'] = '10'
        self.assertIs(kf.battery_low(functions, registry, states), True)
        self.assertIsNone(kf.battery_low(functions, registry[:1], states), 'no battery: nothing said')


class PagesForASpezialanzeige(unittest.TestCase):
    """Laufband test 0.3.20-k2 (2026-11-25): with no pages the session was never confirmed, and no functions or sources
    went out. A Spezialanzeige without pages gets an empty page document once, through the real Manager."""

    def manager(self, folder):
        import importlib
        sys.path.insert(0, str(ROOT / 'tests'))
        test_tile_events = importlib.import_module('test_tile_events')
        from manager_fixtures import with_screen_grid
        from server import Manager
        return Manager(with_screen_grid(test_tile_events.fake_ha()), Path(folder) / 'screens.json')

    def test_empty_pages_once_and_only_for_a_spezialanzeige(self):
        with tempfile.TemporaryDirectory() as folder:
            m = self.manager(folder)
            inbox = 'text.d1_tiles'
            self.assertIsNone(m.store.get(inbox))
            self.assertFalse(ks.give_pages(m, inbox), 'a tablet with tiles that does not ask for functions gets none')
            m.kachel_sources.offered[inbox] = {'kind': 'special', 'sources': []}
            self.assertTrue(ks.give_pages(m, inbox))
            self.assertIsNotNone(m.store.get(inbox))
            self.assertEqual(m.layouts[inbox]['tiles'], [])
            self.assertFalse(ks.give_pages(m, inbox), 'once')

    def test_empty_pages_for_a_tablet_waiting_for_its_functions(self):
        # W6 P0 (Philip 2026-12-14): the living room's T510 (kind tiles) got no functions without pages.
        with tempfile.TemporaryDirectory() as folder:
            m = self.manager(folder)
            inbox = 'text.d1_tiles'

            class Sender:
                features = {'functions', 'sources'}
            m.page_senders[inbox] = Sender()
            self.assertTrue(ks.give_pages(m, inbox))
            self.assertEqual(m.layouts[inbox]['tiles'], [])
            self.assertFalse(ks.give_pages(m, inbox), 'once')
            Sender.features = {'pictures'}
            other = 'text.other_tiles'
            m.page_senders[other] = Sender()
            self.assertFalse(ks.give_pages(m, other), 'a screen without the word gets none')

    def test_the_empty_pages_still_say_empty_in_the_hello(self):
        # The tablet's start screen asks for its first tiles while it has none (hello `empty`), the given empty pages too.
        import asyncio
        with tempfile.TemporaryDirectory() as folder:
            m = self.manager(folder)
            inbox = 'text.d1_tiles'
            said = []

            class Sender:
                features, protocol, device_marker = {'functions'}, None, None

                async def probe(self, empty=False):
                    said.append(empty)
            m.page_senders[inbox] = Sender()
            ks.give_pages(m, inbox)
            m.answers = lambda *_: True
            m.page_capabilities.remember = lambda *_: None
            asyncio.run(m.probe_pages(inbox, m.screen(inbox)))
            self.assertEqual(said, [True], 'its empty pages are no tiles')
            self.assertIn(inbox, m.layouts)

    def test_pages_it_has_stay(self):
        with tempfile.TemporaryDirectory() as folder:
            m = self.manager(folder)
            inbox = 'text.d1_tiles'
            m.save(inbox, {'title': 'Laufband', 'tiles': [{'entity': 'light.reading', 'slot': 0}]})
            revision = m.store.get(inbox)['revision']
            m.kachel_sources.offered[inbox] = {'kind': 'special', 'sources': []}
            self.assertFalse(ks.give_pages(m, inbox))
            self.assertEqual(m.store.get(inbox)['revision'], revision)


if __name__ == '__main__':
    unittest.main()
