"""Kachel Manager: headlines on the screensaver (kachel_news.py). Every headline here is made up."""
import asyncio
import json
import sys
import tempfile
import unittest
from email.utils import format_datetime
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'screen_manager' / 'app'))

import kachel_ask as ka  # noqa: E402
import kachel_functions as kf  # noqa: E402
import kachel_news as kn  # noqa: E402

NOW = 1_800_000_000.0
BOX = 'text.bad'
IMG = 'https://images.tagesschau.de/image/1/2/16x9-big/bild-100.jpg'


def item(path, title, text='Ein Text.', ago=600, img=IMG, alt='Ein Zug | Agentur/Erika Beispiel'):
    when = format_datetime(datetime.fromtimestamp(NOW - ago, timezone.utc))
    picture = f'<p><a href="x"><img src="{img}?width=1920" alt="{alt}" /></a></p>' if img else ''
    return (f'<item><title>{title}</title><link>https://www.tagesschau.de/{path}</link><description>{text}</description>'
            f'<pubDate>{when}</pubDate><content:encoded><![CDATA[{picture}]]></content:encoded></item>')


def feed(*items):
    return ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">'
            f'<channel><title>x</title>{"".join(items)}</channel></rss>').encode()


BAHN = item('wirtschaft/bahn-100.html', 'Neuer Fahrplan: Mehr Züge', 'Im Frühjahr fahren mehr Züge. Von Erika Beispiel und Max Muster.')


class Stories(unittest.TestCase):
    def test_articles_of_the_three_topics_with_picture_and_credit(self):
        out = kn.stories(feed(item('video/video-1.html', 'Ein Film'), item('wetter/deutschland/x-1.html', 'Wetter'), BAHN, BAHN,
                              item('inland/museum-102.html', 'Museen &amp; Besucher', img=None), item('ausland/europa/vogel-7.html', 'Vogel')))
        self.assertEqual([(s['id'], s['topic'], s['title']) for s in out],
                         [('bahn-100', 'Wirtschaft', 'Neuer Fahrplan: Mehr Züge'), ('museum-102', 'Inland', 'Museen & Besucher'), ('vogel-7', 'Ausland', 'Vogel')])
        self.assertEqual(out[0]['text'], 'Im Frühjahr fahren mehr Züge.')
        self.assertEqual((out[0]['picture'], out[0]['credit'], out[0]['at']), (IMG, 'Agentur/Erika Beispiel', int(NOW - 600)))
        self.assertEqual(out[1]['picture'], '')

    def test_a_picture_from_elsewhere_is_left_out(self):
        for img in ('https://example.org/a.jpg', 'http://images.tagesschau.de/a.jpg', 'https://images.tagesschau.de@example.org/a.jpg', 'https://[x/a.jpg'):
            self.assertEqual(kn.stories(feed(item('inland/a-1.html', 'A', img=img)))[0]['picture'], '', img)

    def test_what_is_no_plain_feed_is_refused(self):
        with self.assertRaises(ValueError):
            kn.stories(b'<!DOCTYPE x [<!ENTITY a "b">]><rss/>')

    def test_long_words_are_cut_at_a_word(self):
        story = kn.stories(feed(item('inland/a-1.html', 'Wort ' * 60, 'Satz ' * 90)))[0]
        self.assertTrue(len(story['title']) <= 142 and story['title'].endswith('Wort …'))
        self.assertTrue(len(story['text']) <= 262)


class Asked(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.now, self.reads, self.answer = NOW, 0, feed(*(item(f'inland/a-{n}.html', f'Meldung {n}', ago=n * 7200) for n in range(14)))
        self.m = SimpleNamespace(ha=SimpleNamespace(states={}), kachel_functions=kf.Functions(folder.name))
        self.m.kachel_news = kn.News(self.read, lambda: self.now)

    async def read(self):
        self.reads += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    async def ask(self, **args):
        return await ka.ASKS['news'](self.m, BOX, None, args)

    async def test_the_first_three_read_once_in_half_an_hour(self):
        first, _ = await asyncio.gather(self.ask(width=960), self.ask())
        self.assertEqual(([n['title'] for n in first['news']], first['source'], first['seconds']), (['Meldung 0', 'Meldung 1', 'Meldung 2'], 'Tagesschau', 1800))
        self.assertEqual(first['news'][0]['picture'], IMG + '?width=960')
        self.assertEqual((await self.ask(width=1200))['news'][0]['picture'], IMG + '?width=1280')
        self.assertEqual(self.reads, 1)
        self.now += 1800
        await self.ask()
        self.assertEqual(self.reads, 2)
        self.assertLess(len(json.dumps(first, ensure_ascii=False).encode()), 3300)

    async def test_away_what_is_known_stays_for_a_day(self):
        await self.ask()
        self.answer = OSError('away')
        self.now += 7200
        out = await self.ask()
        self.assertEqual((len(out['news']), out['seconds']), (3, 300))
        self.now += 86400
        self.assertEqual((await self.ask())['news'], [])

    async def test_off_or_without_pictures_as_set_up(self):
        self.m.kachel_functions.put(BOX, {'extras': {'news': {'pictures': False}}})
        story = (await self.ask())['news'][0]
        self.assertFalse({'picture', 'credit'} & set(story))
        self.m.kachel_functions.put(BOX, {'extras': {'news': {'on': False}}})
        with self.assertRaisesRegex(ValueError, 'no_source'):
            await self.ask()


if __name__ == '__main__':
    unittest.main()
