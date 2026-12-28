"""Kachel Manager: backups of the devices (screen_manager/app/kachel_backup.py), with the app's real page store: made, changed,
put back on the same device and on another. Every name here is made up."""
import asyncio
import json
import tempfile
import unittest
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from aiohttp.test_utils import TestClient, TestServer
import test_portal  # noqa: F401 - puts the app's folder on the path
from manager_fixtures import seed_layout, with_screen_grid
from server import Manager, create_app
import kachel_backup as kb

A, B = 'text.flur_inbox', 'text.kueche_inbox'
MACS = {A: 'aa0000000001', B: 'aa0000000002'}


def row(key, group, kind, label=None, on=False, value='', options=None, here=False):
    out = {'id': key, 'group': group, 'section': '', 'label': label or key, 'sub': '', 'kind': kind, 'value': value, 'on': on, 'here': here}
    if kind == 'choice':
        out.update(options=options, current=options.index(value))
    return out


class Device:
    """A device's own menu: `photos` is only there while `saver` is on."""

    def __init__(self, sizes=('Klein', 'Mittel', 'Groß')):
        self.away, self.sizes, self.set = False, list(sizes), []
        self.on = {'saver': True, 'photos': True, 'ssh': False, 'wifi_sleep': True}
        self.size, self.volume = 'Mittel', '40 %'

    def rows(self):
        out = [row('saver', 'saver', 'switch', on=self.on['saver']), row('textsize', 'screen', 'choice', 'Textgröße', value=self.size, options=self.sizes),
               row('volume', 'sound', 'step', value=self.volume), row('ssh', 'network', 'switch', 'SSH', on=self.on['ssh']),
               row('wifi_sleep', 'network', 'switch', on=self.on['wifi_sleep']), row('wifi', 'network', 'choice', value='Heim', options=['Heim'], here=True),
               row('air.auto', 'auto', 'switch', on=True)]
        return out + ([row('photos', 'saver', 'switch', on=self.on['photos'])] if self.on['saver'] else [])

    async def change(self, key, value):
        self.set.append((key, value))
        if key == 'textsize':
            self.size = self.sizes[int(value)]
        elif key == 'volume':
            self.volume = value
        else:
            self.on[key] = value == 'on'


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

        class HA:
            online, areas = True, []
            time_zone = timezone.utc
            registry = [{'entity_id': i, 'platform': 'esphome', 'device_id': d, 'original_name': 'Kachel inbox'} for i, d in ((A, 'da'), (B, 'db'))] + [
                {'entity_id': 'sensor.kueche_grid', 'platform': 'esphome', 'device_id': 'db', 'original_name': 'Screen layout'}]
            devices = [{'id': 'da', 'name': 'Flur', 'name_by_user': None}, {'id': 'db', 'name': 'Küche', 'name_by_user': None}]
            states = {A: {'state': 'Ready'}, B: {'state': 'Ready'}, 'sensor.kueche_grid': {'state': '800x480 4x3'},
                      'light.a': {'state': 'on', 'attributes': {}}, 'light.b': {'state': 'on', 'attributes': {}}, 'binary_sensor.da': {'state': 'on', 'attributes': {}},
                      'cover.tor': {'state': 'open', 'attributes': {}}}

            def __init__(self):
                self.changed, self.services = asyncio.Event(), {}

            async def send(self, *_):
                pass
        self.m = Manager(with_screen_grid(HA()), self.folder / 'screens.json')
        self.devices = {A: Device(), B: Device(('Groß', 'Klein'))}

        async def read(manager, inbox):
            if self.devices[inbox].away:
                raise ValueError('away')
            return {'available': True, 'groups': [], 'rows': deepcopy(self.devices[inbox].rows())}

        async def change(manager, inbox, key, value):
            await self.devices[inbox].change(key, value)
            return await read(manager, inbox)
        for where, name, what in ((kb.kachel_settings, 'read', read), (kb.kachel_settings, 'change', change), (kb.kachel_settings, '_action', lambda *_: ('kachel', 'x')),
                                  (kb.kachel_keep, 'mac_of', lambda m, screen: MACS.get((screen or {}).get('id')))):
            patch = mock.patch.object(where, name, what)
            patch.start()
            self.addCleanup(patch.stop)
        offered = [{'key': 'garage', 'domains': ['cover'], 'device_class': [], 'required': False}]
        self.m.kachel_sources.offered = {A: {'sources': offered}, B: {'sources': []}}
        self.m.save(A, {'title': 'Flur', 'tiles': [{'entity': 'light.a', 'name': 'Lampe', 'slot': 0}, {'entity': 'light.b', 'name': '', 'slot': 1}], 'pages': 2})
        self.m.kachel_functions.put(A, {'presence': {'entities': ['binary_sensor.da']}})
        self.m.kachel_sources.put(A, {'sources': {'garage': 'cover.tor'}, 'room': 'Flur'})
        self.m.kachel_notices.put('da', ['doorbell'])

    @property
    def keeper(self):
        return self.m.kachel_backup

    def screen(self, inbox):
        return kb.target_of(self.m, inbox)

    async def saved(self, kind='hand', at=0):
        return self.keeper.read(await kb.make(self.m, kind))['devices'][at]

    def tiles(self, inbox):
        return [(t['entity'], t['name']) for t in self.m.layouts[inbox]['tiles']]


class Restoring(Base):
    async def test_everything_comes_back_on_the_same_device(self):
        before, saved = self.m.store.get(A), await self.saved()
        self.assertEqual((saved['name'], saved['mac'], set(saved['parts'])), ('Flur', MACS[A], {'pages', 'functions', 'sources', 'notices', 'settings'}))
        seed_layout(self.m, A, {'title': 'Anders', 'tiles': []})
        self.m.kachel_functions.put(A, {})
        self.m.kachel_sources.put(A, {'sources': {}, 'room': None})
        self.m.kachel_notices.put('da', [])
        device = self.devices[A]
        device.on.update(saver=False, photos=False, wifi_sleep=False)
        device.size, device.volume = 'Groß', '90 %'
        out = await kb.restore(self.m, saved, self.screen(A), kb.PARTS)
        self.assertTrue(all(r['ok'] and not r['left'] for r in out.values()), out)
        self.assertEqual(self.m.store.get(A)['layout'], before['layout'])
        self.assertEqual(self.m.kachel_functions.get(A), {'presence': {'entities': ['binary_sensor.da']}})
        self.assertEqual(self.m.kachel_sources.get(A), {'sources': {'garage': 'cover.tor'}, 'room': 'Flur'})
        self.assertEqual(self.m.kachel_notices.get('da'), ['doorbell'])
        self.assertEqual((device.on, device.size, device.volume), ({'saver': True, 'photos': True, 'ssh': False, 'wifi_sleep': True}, 'Mittel', '40 %'))
        self.assertEqual(out['settings']['done'], 5, 'the photos too, whose row is only there once the saver is on')
        device.set.clear()
        self.assertEqual((await kb.restore(self.m, saved, self.screen(A), ['settings']))['settings']['done'], 0)
        self.assertEqual(device.set, [], 'what is as it was is not touched')

    async def test_a_way_in_is_never_opened(self):
        self.devices[A].on['ssh'] = True
        saved = await self.saved()
        self.devices[A].on['ssh'] = False
        out = await kb.restore(self.m, saved, self.screen(A), ['settings'])
        self.assertFalse(self.devices[A].on['ssh'])
        self.assertEqual(out['settings']['by_hand'], ['SSH'])
        self.assertNotIn('air.auto', [key for key, _ in self.devices[A].set])

    async def test_onto_another_device_with_another_grid(self):
        saved = await self.saved()
        plan = kb.plan(self.m, saved, self.screen(B))
        self.assertEqual((plan['same'], plan['pages']['way'], plan['pages']['grid']), (False, 'adapt', {'columns': 4, 'rows': 3}))
        self.assertGreaterEqual(plan['pages']['most']['pages'], 1)
        out = await kb.restore(self.m, saved, self.screen(B), kb.PARTS)
        self.assertFalse(out['pages']['ok'], 'not laid out for this grid')
        self.assertIsNone(self.m.store.get(B))
        self.devices[B].on['wifi_sleep'], self.devices[B].size = False, 'Klein'
        # Both tiles are one cell each, so the layout is good on the larger grid as it stands.
        out = await kb.restore(self.m, saved, self.screen(B), kb.PARTS, saved['parts']['pages']['layout'], plan['pages']['grid'])
        self.assertTrue(out['pages']['ok'], out)
        self.assertEqual(self.tiles(B), [('light.a', 'Lampe'), ('light.b', '')])
        self.assertEqual(self.m.store.get(B)['sourceGrid'], {'columns': 4, 'rows': 3})
        self.assertEqual(out['sources']['left'], ['garage'], 'this device has no such source')
        self.assertIsNone(self.m.kachel_sources.get(B)['room'], 'the room stays its own')
        self.assertFalse(self.devices[B].on['wifi_sleep'], 'so does its network')
        self.assertEqual((self.devices[B].size, out['settings']['left']), ('Klein', ['Textgröße']), 'it has no such size')
        self.assertEqual(self.tiles(A), [('light.a', 'Lampe'), ('light.b', '')], 'and the first is as it was')

    async def test_a_choice_goes_by_its_words(self):
        self.devices[A].size = 'Groß'
        saved = await self.saved()
        self.devices[B].size = 'Klein'
        await kb.restore(self.m, saved, self.screen(B), ['settings'])
        self.assertEqual(self.devices[B].size, 'Groß')

    async def test_an_entity_that_is_gone_stays_out_and_is_said(self):
        saved = await self.saved()
        seed_layout(self.m, A, {'title': 'Leer', 'tiles': []})
        del self.m.ha.states['light.b']
        out = await kb.restore(self.m, saved, self.screen(A), ['pages'])
        self.assertEqual(out['pages'], {'ok': True, 'left': ['light.b']})
        self.assertEqual(self.tiles(A), [('light.a', 'Lampe')])

    async def test_one_part_that_fails_stops_no_other(self):
        saved = await self.saved()
        saved['parts']['functions'] = {'presence': {'entities': ['nonsense']}}
        out = await kb.restore(self.m, saved, self.screen(A), kb.PARTS)
        self.assertEqual([part for part, r in out.items() if not r['ok']], ['functions'])
        self.assertEqual(self.m.kachel_functions.get(A), {'presence': {'entities': ['binary_sensor.da']}})

    async def test_what_was_there_is_kept_first_and_without_that_nothing_is_touched(self):
        saved = await self.saved()
        seed_layout(self.m, A, {'title': 'Neu', 'tiles': [{'entity': 'light.b', 'name': 'Neu', 'slot': 0}]})
        await kb.run(self.m, saved, self.screen(A), ['pages'], None, None)
        self.assertFalse(self.keeper.job['running'])
        kept = self.keeper.read(self.keeper.job['before'])
        self.assertEqual((kept['kind'], [d['name'] for d in kept['devices']]), ('before', ['Flur']))
        await kb.restore(self.m, kept['devices'][0], self.screen(A), ['pages'])
        self.assertEqual(self.tiles(A), [('light.b', 'Neu')], 'a restore can be taken back')
        with mock.patch.object(self.keeper, 'write', side_effect=OSError('full')):
            await kb.run(self.m, saved, self.screen(A), ['pages'], None, None)
        self.assertIn('error', self.keeper.job)
        self.assertEqual(self.tiles(A), [('light.b', 'Neu')])


class Making(Base):
    async def test_a_device_that_is_away_keeps_the_settings_it_had(self):
        first = await self.saved()
        self.devices[A].away = True
        again = await self.saved()
        self.assertEqual((again['parts']['settings'], again['settings_at']), (first['parts']['settings'], first['settings_at']))
        self.assertEqual((await kb.restore(self.m, again, self.screen(A), ['settings']))['settings']['ok'], False)

    async def test_once_a_night_and_only_when_something_changed(self):
        at = lambda day, hour: datetime(2030, 1, day, hour, tzinfo=timezone.utc).timestamp()
        self.assertIsNone(await kb.night(self.m, at(1, 2)))
        self.assertIsNotNone(await kb.night(self.m, at(1, 3)))
        self.assertIsNone(await kb.night(self.m, at(1, 4)))
        self.assertIsNone(await kb.night(self.m, at(2, 3)), 'nothing changed')
        self.m.kachel_notices.put('da', [])
        self.keeper.turn(False)
        self.assertIsNone(await kb.night(self.m, at(3, 3)))
        self.assertFalse(kb.Backups(self.folder).nightly, 'the switch outlasts a restart')
        self.keeper.turn(True)
        self.assertIsNotNone(await kb.night(self.m, at(3, 3)))

    async def test_the_oldest_go_and_only_of_their_kind(self):
        hand = await kb.make(self.m, 'hand')
        with mock.patch.dict(kb.KEEP, {'before': 2}):
            for second in range(4):
                with mock.patch.object(kb.time, 'time', return_value=2_000_000_000 + second):
                    await kb.make(self.m, 'before')
        self.assertEqual(sorted(key.split('-')[2] for key in self.keeper.ids()), ['before', 'before', 'hand'])
        self.assertIn(hand, self.keeper.ids())

    def test_only_a_backup_is_read(self):
        good = {'kachel_backup': 1, 'made': 1, 'kind': 'hand', 'devices': [{'name': 'Flur', 'parts': {'pages': {}, 'settings': 'x', 'other': 1}}]}
        self.assertEqual(kb.check(good)['devices'][0]['parts'], {'pages': {}})
        for bad in ([], {}, {**good, 'kachel_backup': 2}, {**good, 'devices': []}, {**good, 'devices': [1]}, {**good, 'made': None}):
            with self.assertRaises(ValueError):
                kb.check(bad)
        for name in ('../screens', 'x', '', None):
            with self.assertRaises(ValueError):
                self.keeper.read(name)


class OverHttp(Base):
    async def test_the_whole_way_with_a_file(self):
        client = TestClient(TestServer(create_app(self.m, True)))
        await client.start_server()
        self.addAsyncCleanup(client.close)
        head = {'X-Screen-CSRF': (await (await client.get('/api/inventory')).json())['csrf']}
        made = await (await client.post('/api/kachel/backups', headers=head)).json()
        key = made['backups'][0]['id']
        self.assertEqual((made['nightly'], made['targets']), (True, [[A, 'Flur'], [B, 'Küche']]))
        answer = await client.get(f'/api/kachel/backups/{key}')
        self.assertIn('kachel-sicherung-', answer.headers['Content-Disposition'])
        file = json.loads(await answer.text())
        await client.delete(f'/api/kachel/backups/{key}', headers=head)
        self.assertEqual(self.keeper.ids(), [])
        file['note'] = 'x' * 300_000  # larger than any other request of the app
        answer = await client.post('/api/kachel/backups/file', headers=head, json=file)
        self.assertEqual(answer.status, 200, await answer.text())
        key = (await answer.json())['backups'][0]['id']
        seed_layout(self.m, A, {'title': 'Leer', 'tiles': []})
        plan = await (await client.get(f'/api/kachel/backups/{key}/plan', params={'device': 0, 'target': A})).json()
        self.assertEqual((plan['same'], plan['pages']['way'], plan['why']), (True, 'same', {}))
        self.assertNotIn('layout', plan['pages'])
        answer = await client.post(f'/api/kachel/backups/{key}/restore', headers=head, json={'device': 0, 'target': A, 'parts': plan['parts']})
        self.assertEqual(answer.status, 200, await answer.text())
        await self.keeper.task
        job = await (await client.get('/api/kachel/backups/job')).json()
        self.assertTrue(not job['running'] and all(r['ok'] for r in job['result'].values()), job)
        self.assertEqual(self.tiles(A), [('light.a', 'Lampe'), ('light.b', '')])
        self.assertEqual((await client.post('/api/kachel/backups', headers={})).status, 403)
        for path, body in (('file', {'x': 1}), (f'{key}/restore', {'device': 9, 'target': A, 'parts': ['pages']}), (f'{key}/restore', {'device': 0, 'target': 'text.weg', 'parts': ['pages']})):
            self.assertEqual((await client.post(f'/api/kachel/backups/{path}', headers=head, json=body)).status, 400, path)


if __name__ == '__main__':
    unittest.main()
