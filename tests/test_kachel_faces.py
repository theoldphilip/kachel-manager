"""Kachel Manager: "Wer klingelt?" (kachel_faces): the asks faces, face_name and face_drop against a stand-in for the
service with the same answers and errors (400, 401, 404, no answer in time), and what the editor and the log hear.

Every face, name, address and key here is made up; the pictures are drawn.
"""
import asyncio
import io
import json
import logging
import stat
import sys
import tempfile
import time
import unittest
import urllib.parse
from email.utils import formatdate
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from aiohttp import web

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'screen_manager/app'))
import kachel_ask as ka  # noqa: E402
import kachel_faces as kf  # noqa: E402
import kachel_sources  # noqa: E402
import picture_links  # noqa: E402

KEY = 'made-up-key-0123456789'
OLD, ONE, TWO = '20260101-080000-aaaaaa', '20260101-120000-bbbbbb', '20260101-120000-cccccc'


def drawn():
    from PIL import Image, ImageDraw
    image = Image.new('RGB', (900, 900), (210, 220, 230))
    ImageDraw.Draw(image).ellipse((250, 200, 650, 700), fill=(240, 200, 160))
    out = io.BytesIO()
    image.save(out, 'JPEG')
    return out.getvalue()


class Service:
    """The service as its own code answers (gesichter/dienst.py), with made-up people."""

    def __init__(self):
        now = int(time.time())
        self.open = {TWO: {'zeit': now, 'vorschlag': 'Anna', 'wert': 0.36, 'x': 300},
                     ONE: {'zeit': now, 'vorschlag': None, 'wert': 0.1, 'x': 20},
                     OLD: {'zeit': now - 4000, 'vorschlag': None, 'wert': 0.1, 'x': 5}}
        self.people = {'Anna': 2, 'Ben': 1}
        self.slow, self.break_with, self.calls = 0, None, []
        self.rings = None  # a service from before the list

    async def handle(self, request):
        self.calls.append((request.method, request.raw_path))
        if self.slow:
            await asyncio.sleep(self.slow)
        if self.break_with is not None:
            return self.break_with()
        if request.headers.get('Authorization') != 'Bearer ' + KEY:
            return self.no(401, 'Schluessel fehlt oder falsch')
        parts = [urllib.parse.unquote(p) for p in request.raw_path.split('/')[1:]]
        if (request.method, parts) == ('GET', ['offen']):
            return web.json_response([{'id': i, **o} for i, o in self.open.items()])
        if (request.method, parts) == ('GET', ['personen']):
            return web.json_response([{'name': n, 'bilder': c} for n, c in self.people.items()])
        if parts == ['klingeln'] and self.rings is not None:
            if request.method == 'PUT':
                self.rings['an'] = (await request.json())['an']
                self.rings['klingeln'] = self.rings['klingeln'] if self.rings['an'] else []
            return web.json_response(self.rings)
        if parts[0] == 'offen' and len(parts) == 2:
            ident = parts[1].removesuffix('.jpg')
            if ident not in self.open:
                return self.no(404, 'gibt es nicht')
            if request.method == 'GET':
                return web.Response(body=drawn(), content_type='image/jpeg')
            if request.method == 'POST':
                name = (await request.json())['name']
                if name == 'Verboten':
                    return self.no(400, 'Name: 1 bis 40 Zeichen')
                name = next((n for n in self.people if n.casefold() == name.casefold()), name)
                self.people[name] = self.people.get(name, 0) + 1
                del self.open[ident]
                return web.json_response({'name': name})
            if request.method == 'DELETE':
                del self.open[ident]
                return web.json_response({})
        return self.no(404, 'gibt es nicht')

    @staticmethod
    def no(status, words):
        return web.json_response({'error': {'message': words}}, status=status)


class Sender:
    def __init__(self):
        self.session, self.confirmed, self.name, self.sent = 's' * 16, 'rev1', 'Flur', []

    async def auxiliary(self, message, session=None, revision=None):
        self.sent.append(message)
        return True


class Manager:
    def __init__(self, folder):
        self.page_senders = {'text.a': Sender(), 'text.b': Sender()}
        self.links = picture_links.Links()
        self.kachel_faces = kf.Faces(folder)
        self.ha = SimpleNamespace(services={})

    def screen(self, inbox):
        return {'id': inbox}

    async def link_base(self, screen):
        return 'http://192.0.2.2:8098'


class Base(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.service = Service()
        app = web.Application()
        app.router.add_route('*', '/{tail:.*}', self.service.handle)
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        self.addAsyncCleanup(self.runner.cleanup)
        site = web.TCPSite(self.runner, '127.0.0.1', 0)
        await site.start()
        self.address = f'http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}'
        self.m = Manager(self.folder)
        self.m.kachel_faces.put({'address': self.address, 'key': KEY})

    async def ask(self, what, args, inbox='text.a'):
        with mock.patch.object(kachel_sources, 'screen_of_device', lambda m, d: d):
            self.assertTrue(await ka.answer(self.m, {'device_id': inbox, 'id': 'a1', 'what': what, 'args': json.dumps(args)}))
        return self.m.page_senders[inbox].sent[-1]

    async def load(self, url):
        return await self.m.links.serve(url.rsplit('/', 1)[1].split('.')[0])


class TheFaces(Base):
    async def test_the_last_rings_faces_from_the_left_with_the_people_known(self):
        data = (await self.ask('faces', {'age': 4}))['data']
        self.assertEqual([f['id'] for f in data['faces']], [ONE, TWO], 'not the older ring, and from the left')
        self.assertEqual([f.get('guess') for f in data['faces']], [None, 'Anna'])
        self.assertEqual(data['names'], ['Anna', 'Ben'])
        self.assertNotIn(('GET', f'/offen/{ONE}.jpg'), self.service.calls, 'a cut-out only when the device loads it')
        status, body, _, kind = await self.load(data['faces'][0]['url'])
        self.assertEqual((status, kind), (200, 'image/jpeg'))
        from PIL import Image
        with Image.open(io.BytesIO(body)) as image:
            self.assertLessEqual(max(image.size), kf.SIDE)
        again = (await self.ask('faces', {'age': 8}))['data']
        self.assertEqual(again['faces'], data['faces'], 'asked again: the same links')
        text = json.dumps(self.m.page_senders['text.a'].sent)
        self.assertNotIn(KEY, text)
        self.assertNotIn(self.address, text)

    async def test_nothing_open_asks_for_no_names(self):
        self.service.open = {OLD: self.service.open[OLD]}
        self.assertEqual((await self.ask('faces', {'age': 4}))['data'], {'faces': [], 'names': [], 'seconds': kf.FACE_SECONDS})
        self.assertEqual(self.service.calls, [('GET', '/offen')])

    async def test_the_services_clock_dates_the_faces(self):
        # Its clock is an hour slow: by this app's own, every face would be an old ring's.
        slow = 3600
        for row in self.service.open.values():
            row['zeit'] -= slow
        rows = [{'id': i, **o} for i, o in self.service.open.items()]
        dated = {'Date': formatdate(time.time() - slow, usegmt=True)}
        plain = web.json_response
        self.service.break_with = lambda: plain(rows, headers=dated)
        self.assertEqual([i for i, _ in await self.m.kachel_faces.open(4)], [ONE, TWO])

    async def test_what_the_service_says_is_checked(self):
        row = self.service.open[ONE]
        self.service.open = {'../personen': dict(row), ONE: dict(row, vorschlag='<b>x</b>'), TWO: {'zeit': 'heute'}}
        self.service.people = {'Anna': 1, 'a/b': 1, '': 1, 'x' * 41: 1}
        data = (await self.ask('faces', {'age': 1}))['data']
        self.assertEqual([(f['id'], f.get('guess')) for f in data['faces']], [(ONE, None)])
        self.assertEqual(data['names'], ['Anna'])

    async def test_an_answer_fits_one_message(self):
        self.service.people = {f'Person mit langem Namen {i:03d}': 1 for i in range(300)}
        data = (await self.ask('faces', {'age': 1}))['data']
        self.assertTrue(data['more'])
        self.assertLessEqual(len(json.dumps(data, ensure_ascii=False).encode()), kf.ANSWER_BYTES)

    async def test_no_answer_a_wrong_key_and_rubbish_are_an_empty_answer(self):
        empty = {'faces': [], 'names': [], 'seconds': kf.FACE_SECONDS}
        breaks = {'500': lambda: web.Response(status=500), 'no json': lambda: web.Response(text='<html>'),
                  'no list': lambda: web.json_response({'a': 1}), 'elsewhere': lambda: web.Response(status=302, headers={'Location': self.address + '/personen'}),
                  'endless': lambda: web.Response(body=b'[' + b' ' * (kf.MAX_JSON + 10))}
        for name, answer in breaks.items():
            with self.subTest(name):
                self.service.break_with = answer
                self.assertEqual((await self.ask('faces', {'age': 1}))['data'], empty)
        self.assertNotIn(('GET', '/personen'), self.service.calls, 'a redirect is not followed')
        self.service.break_with = None
        with mock.patch.object(kf, 'TIMEOUT', 0.2):
            self.service.slow = 1
            began = time.monotonic()
            self.assertEqual((await self.ask('faces', {'age': 1}))['data'], empty)
            self.assertLess(time.monotonic() - began, 0.9)
        self.service.slow = 0
        self.m.kachel_faces.put({'address': self.address, 'key': 'another-key-entirely'})
        self.assertEqual((await self.ask('faces', {'age': 1}))['data'], empty)
        await self.runner.cleanup()
        self.assertEqual((await self.ask('faces', {'age': 1}))['data'], empty)

    async def test_off_and_a_bad_age(self):
        for age in (None, True, '4', -1, kf.MAX_AGE + 1):
            self.assertEqual((await self.ask('faces', {'age': age}))['error'], 'age')
        self.m.kachel_faces.put({'address': ''})
        for what in ('faces', 'face_name', 'face_drop'):
            self.assertEqual((await self.ask(what, {'age': 1, 'id': ONE, 'name': 'Ben'}))['error'], 'off')
        self.assertEqual(self.service.calls, [])


class NamingOne(Base):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.urls = {f['id']: f['url'] for f in (await self.ask('faces', {'age': 1}))['data']['faces']}

    async def test_a_name_goes_to_the_service_and_the_face_is_over(self):
        self.assertEqual((await self.ask('face_name', {'id': ONE, 'name': '  anna '}))['data'], {'name': 'Anna'})
        self.assertEqual(self.service.people['Anna'], 3)
        self.assertEqual((await self.load(self.urls[ONE]))[0], 404, 'its picture is gone at once')
        self.assertEqual((await self.ask('face_name', {'id': ONE, 'name': 'Ben'}))['error'], 'gone')
        self.assertEqual([f['id'] for f in (await self.ask('faces', {'age': 2}))['data']['faces']], [TWO])

    async def test_names_are_checked_here_and_there(self):
        n = len(self.service.calls)
        for name in ('', ' ', 'x' * 41, 'a/b', '../x', '-Ben', 'Ben\u0000', '<b>', None, 5, ['Ben']):
            self.assertEqual((await self.ask('face_name', {'id': ONE, 'name': name}))['error'], 'name', name)
        self.assertEqual(len(self.service.calls), n)
        self.assertEqual((await self.ask('face_name', {'id': ONE, 'name': 'Verboten'}))['error'], 'name')
        self.assertEqual((await self.ask('face_name', {'id': ONE, 'name': "Jörg-Peter O'Neil jr."}))['data']['name'], "Jörg-Peter O'Neil jr.", 'still there after a no')

    async def test_only_a_face_offered_to_this_device(self):
        n = len(self.service.calls)
        for ident in (OLD, '../personen/Anna', '', None, 7, ONE + '\n'):
            for what in ('face_name', 'face_drop'):
                self.assertEqual((await self.ask(what, {'id': ident, 'name': 'Ben'}))['error'], 'gone', ident)
        self.assertEqual((await self.ask('face_drop', {'id': ONE}, inbox='text.b'))['error'], 'gone')
        self.assertEqual(len(self.service.calls), n)

    async def test_not_remembered(self):
        self.assertEqual((await self.ask('face_drop', {'id': TWO}))['data'], {})
        self.assertNotIn(TWO, self.service.open)
        self.assertEqual(self.service.people, {'Anna': 2, 'Ben': 1})

    async def test_gone_and_away_are_told_apart(self):
        del self.service.open[ONE]
        self.assertEqual((await self.ask('face_name', {'id': ONE, 'name': 'Ben'}))['error'], 'gone')
        self.service.break_with = lambda: web.Response(status=502)
        self.assertEqual((await self.ask('face_name', {'id': TWO, 'name': 'Ben'}))['error'], 'away')
        self.assertEqual((await self.load(self.urls[TWO]))[0], 503)
        self.service.break_with = None
        self.assertTrue((await self.ask('face_name', {'id': TWO, 'name': 'Ben'}))['ok'], 'and can be tried again')


class TheSetting(Base):
    async def test_the_key_stays_here(self):
        faces = self.m.kachel_faces
        self.assertEqual(faces.view(), {'address': self.address, 'key_set': True})
        self.assertEqual(stat.S_IMODE((self.folder / kf.FILE).stat().st_mode), 0o600)
        self.assertEqual(kf.Faces(self.folder).data, {'address': self.address, 'key': KEY})
        faces.put({'address': self.address + '/', 'key': ''})
        self.assertEqual(faces.data['key'], KEY, 'the same address keeps it')
        with self.assertRaises(ValueError):
            faces.put({'address': 'http://192.168.9.9:8770'})
        self.assertEqual(faces.data['address'], self.address, 'never to an address it was not typed for')
        self.assertEqual(faces.put({'address': ''}), {'address': '', 'key_set': False})
        self.assertNotIn(KEY, (self.folder / kf.FILE).read_text())

    async def test_addresses(self):
        for given, base in (('192.168.1.5:8770', 'http://192.168.1.5:8770'), (' http://mac.local:8770/ ', 'http://mac.local:8770'),
                            ('https://mac', 'https://mac'), ('http://[fd00::5]:8770', 'http://[fd00::5]:8770')):
            self.assertEqual(kf.base_of(given), base)
        for given in ('ftp://mac', 'http://', 'http://user:pw@mac', 'http://mac/offen', 'http://mac?x=1', 'http://8.8.8.8:8770',
                      'http://mac:99999', 'http://0.0.0.0', 'http://a b', None, 5):
            self.assertIsNone(kf.base_of(given), given)
        for key in ('short', 'with space in it', 'umlaut-ü-schlüssel', 5):
            with self.assertRaises(ValueError):
                self.m.kachel_faces.put({'address': self.address, 'key': key})

    async def test_the_check_and_the_editors_routes(self):
        app = web.Application()
        kf.routes(app, self.m)
        from aiohttp.test_utils import TestClient, TestServer
        async with TestClient(TestServer(app)) as client:
            texts = []
            for method, path, body, check in (('POST', '/check', None, 'ok'), ('PUT', '', {'address': self.address, 'key': 'wrong-key-here'}, 'key'),
                                              ('PUT', '', {'address': 'http://127.0.0.1:9', 'key': KEY}, 'away'), ('GET', '', None, None),
                                              ('PUT', '', {'address': ''}, '')):
                response = await client.request(method, '/api/kachel/faces' + path, json=body)
                texts.append(await response.text())
                self.assertEqual(json.loads(texts[-1]).get('check'), check)
            self.assertNotIn(KEY, ''.join(texts))
            self.assertNotIn('wrong-key-here', ''.join(texts))

    async def test_the_editors_page_has_every_face_still_open(self):
        app = web.Application()
        kf.routes(app, self.m)
        from aiohttp.test_utils import TestClient, TestServer
        async with TestClient(TestServer(app)) as client:
            async def ask(method, path='', body=None):
                response = await client.request(method, '/api/kachel/faces/open' + path, json=body)
                return response.status, (await response.json() if response.content_type == 'application/json' else None)
            found = (await ask('GET'))[1]
            self.assertEqual([f['id'] for f in found['faces']], [ONE, TWO, OLD], 'the newest first, a ring from the left, and older rings too')
            self.assertEqual([f.get('guess') for f in found['faces']], [None, 'Anna', None])
            self.assertAlmostEqual(found['faces'][0]['at'], time.time(), delta=5)
            self.assertEqual((found['on'], found['names']), (True, ['Anna', 'Ben']))
            picture = await client.get(f'/api/kachel/faces/open/{OLD}.jpg')
            self.assertEqual((picture.status, picture.content_type, picture.headers['Cache-Control']), (200, 'image/jpeg', 'no-store'))
            for bad in ('nothing-there', '%2e%2e%2fpersonen', 'a%20b'):
                self.assertEqual((await client.get(f'/api/kachel/faces/open/{bad}.jpg')).status, 404)
            # What a tablet was offered is over as well once it is named here.
            await self.ask('faces', {'age': 4})
            self.assertEqual(await ask('POST', f'/{ONE}', {'name': ' ben '}), (200, {'name': 'Ben'}))
            self.assertEqual((await self.ask('face_name', {'id': ONE, 'name': 'Anna'}))['error'], 'gone')
            self.assertEqual(await ask('DELETE', f'/{OLD}'), (200, {}))
            self.assertEqual(list(self.service.open), [TWO])
            calls = len(self.service.calls)
            with mock.patch.object(kf, 't', lambda key, **_: key):
                routes = {r.method + ' ' + r.resource.canonical: r.handler for r in app.router.routes()}
                async def wrong(ident, body):
                    request = SimpleNamespace(method='POST', match_info={'id': ident}, json=mock.AsyncMock(return_value=body))
                    with self.assertRaises(ValueError) as error:
                        await routes['POST /api/kachel/faces/open/{id}'](request)
                    return str(error.exception).rsplit('.', 1)[1]
                for ident, body, why in ((TWO, {'name': '<b>'}, 'name'), (TWO, [], 'name'), ('../x', {'name': 'Anna'}, 'gone')):
                    self.assertEqual(await wrong(ident, body), why)
                self.assertEqual(len(self.service.calls), calls, 'checked here first')
                self.assertEqual(await wrong(OLD, {'name': 'Anna'}), 'gone')
                self.service.break_with = lambda: web.Response(status=500)
                self.assertEqual(await wrong(TWO, {'name': 'Anna'}), 'away')
            self.assertEqual((await ask('GET'))[1], {'on': True, 'faces': [], 'names': [], 'why': 'away'})
            self.assertEqual((await client.get(f'/api/kachel/faces/open/{TWO}.jpg')).status, 404)
            self.m.kachel_faces.put({'address': ''})
            self.assertEqual((await ask('GET'))[1], {'on': False, 'faces': [], 'names': []})

    async def test_who_was_there(self):
        app = web.Application()
        kf.routes(app, self.m)
        from aiohttp.test_utils import TestClient, TestServer
        async with TestClient(TestServer(app)) as client:
            async def ask(method='GET', body=None):
                return await (await client.request(method, '/api/kachel/faces/rings', json=body)).json()
            self.assertEqual(await ask(), {'can': False, 'on': False, 'rings': []}, 'a service from before')
            now = int(time.time())
            self.service.rings = {'an': True, 'klingeln': [
                {'zeit': now - 9000, 'personen': []},
                {'zeit': now - 60, 'personen': [{'name': 'Anna', 'sicher': True}, {'name': 'Ben', 'sicher': False, 'id': ONE}, {'id': TWO}, {'name': '<b>'}, 7]},
                {'zeit': 'heute'}, None]}
            found = await ask()
            self.assertEqual((found['can'], found['on']), (True, True))
            self.assertEqual([r['people'] for r in found['rings']], [[{'name': 'Anna', 'sure': True}, {'name': 'Ben', 'sure': False}, {}, {}, {}], []])
            self.assertAlmostEqual(found['rings'][0]['at'], now - 60, delta=3)
            self.assertNotIn(ONE, json.dumps(found))
            self.assertEqual(await ask('PUT', {'on': False}), {'can': True, 'on': False, 'rings': []})
            self.assertTrue((await ask('PUT', {'on': True}))['on'])
            self.service.break_with = lambda: web.Response(status=500)
            self.assertEqual(await ask(), {'can': False, 'on': False, 'rings': [], 'why': 'away'})
            self.service.break_with = None
            self.m.kachel_faces.put({'address': ''})
            self.assertEqual(await ask(), {'can': False, 'on': False, 'rings': []})

    async def test_an_automation_hears_numbers_and_nothing_else(self):
        fired = []
        async def fire(event, data):
            fired.append((event, data))
        self.m.ha = SimpleNamespace(fire=fire, kachel_faces_events=asyncio.Queue())
        self.assertEqual(await kf.count(self.m, {'seconds': 90, 'request_id': 'ring-1'}),
                         {'ok': True, 'new': 2, 'waiting': 3, 'request_id': 'ring-1'}, 'the ring just now, and an older one waits')
        self.assertEqual(fired[-1][0], 'kachel_faces_open')
        for seconds in (None, True, '90', [], float('nan')):
            self.assertEqual((await kf.count(self.m, {'seconds': seconds}))['new'], 2, seconds)
        self.assertEqual(await kf.count(self.m, None), {'ok': True, 'new': 2, 'waiting': 3})
        del self.service.open[ONE], self.service.open[TWO]
        self.assertEqual((await kf.count(self.m, {'seconds': 90}))['new'], 0, 'all known, or named meanwhile')
        self.service.break_with = lambda: web.Response(status=500)
        self.assertEqual(await kf.count(self.m, {}), {'ok': False, 'new': 0, 'waiting': 0})
        self.service.break_with = None
        self.m.kachel_faces.put({'address': ''})
        self.assertEqual(await kf.count(self.m, {}), {'ok': False, 'new': 0, 'waiting': 0})
        text = json.dumps(fired)
        for secret in (KEY, self.address, 'Anna', ONE, TWO, OLD):
            self.assertNotIn(secret, text)
        # The loop outlives a question it could not answer.
        n = len(fired)
        with mock.patch.object(kf, 'count', side_effect=[RuntimeError('x'), None]) as asked:
            task = asyncio.create_task(kf.loop(self.m))
            self.m.ha.kachel_faces_events.put_nowait({})
            self.m.ha.kachel_faces_events.put_nowait({})
            for _ in range(20):
                await asyncio.sleep(0)
            task.cancel()
            self.assertEqual(asked.call_count, 2)
        self.assertEqual(len(fired), n)

    async def test_the_log_names_nobody_and_nothing(self):
        with self.assertLogs('screen_manager', logging.DEBUG) as log:
            faces = (await self.ask('faces', {'age': 1}))['data']['faces']
            await self.load(faces[0]['url'])
            await self.ask('face_name', {'id': ONE, 'name': 'Verboten'})
            await self.ask('face_name', {'id': ONE, 'name': 'Carla'})
            await self.ask('face_drop', {'id': TWO})
            self.service.break_with = lambda: web.Response(status=500)
            for _ in range(5):
                await self.ask('faces', {'age': 1})
            self.service.break_with = None
            await self.ask('faces', {'age': 1})
            self.m.kachel_faces.put({'address': self.address, 'key': 'wrong-key-here'})
            await self.ask('faces', {'age': 1})
        text = '\n'.join(log.output)
        for secret in (KEY, 'wrong-key-here', self.address, '127.0.0.1', 'Carla', 'Verboten', 'Anna', ONE, TWO):
            self.assertNotIn(secret, text)
        self.assertEqual(text.count('does not answer'), 1, 'said once')
        self.assertEqual(text.count('refuses the key'), 1)


if __name__ == '__main__':
    unittest.main()
