"""Kachel Manager: headlines for the screensaver (wish of 2026-12-27): the first few of the Tagesschau's front page from
Germany, abroad and the economy, each with its picture.

The device asks (kachel_ask `news` {width}, the pixels its picture is wide) and gets {source, news, seconds}: `seconds`
until it should ask again, `news` a list of

    {"id": "…", "title": "…", "text": "…", "topic": "Inland", "at": 1798380000, "picture": "https://…", "credit": "dpa"}

`text`, `picture` and `credit` are left out when there is none, `picture` also with the extra's part `pictures` turned off.
The device loads the picture itself, from PICTURES alone. `no_source` with the extra `news` off.

The source is the feed of tagesschau.de, free for private, non-commercial use and not for publishing: so the device asks
only once its owner has turned the card on there, and source and credit are on it. It is read at most every
SECONDS for all devices together, only while a device asks, and nothing about the devices goes there.
"""
import asyncio
import html
import logging
import re
import time
import xml.etree.ElementTree as ElementTree
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

import aiohttp

import kachel_geocode

LOG = logging.getLogger('screen_manager')

FEED = 'https://www.tagesschau.de/index~rss2.xml'
SOURCE = 'Tagesschau'
PAGES, PICTURES = 'www.tagesschau.de', 'images.tagesschau.de'
TOPICS = {'inland': 'Inland', 'ausland': 'Ausland', 'wirtschaft': 'Wirtschaft'}
COUNT = 3
OLDEST = 24 * 3600
SECONDS, RETRY_SECONDS = 1800, 300
TIMEOUT = 15
MOST = 4 * 1024 * 1024
WIDTHS = (640, 960, 1280, 1920)
CONTENT = '{http://purl.org/rss/1.0/modules/content/}encoded'
# Who wrote it closes many a text: „… . Von Erika Beispiel.“
_BY = re.compile(r'\s+Von (?:[A-ZÄÖÜ][\w.\-]*\s?|und |, ?)+\.?$')
_IMG = re.compile(r'<img\b[^>]*>', re.I)
_ATTR = re.compile(r'\b(src|alt)="([^"]*)"', re.I)


async def fetch():
    """The feed's bytes; a name of its own for the tests."""
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT),
                                     headers={'User-Agent': kachel_geocode.user_agent()}) as session:
        async with session.get(FEED, allow_redirects=False) as response:
            response.raise_for_status()
            if response.status != 200:
                raise ValueError('moved')
            data = bytearray()
            async for part in response.content.iter_chunked(65536):
                data += part
                if len(data) > MOST:
                    raise ValueError('too long')
            return bytes(data)


def _words(text, most):
    """Plain words on one line, cut at a word with an ellipsis."""
    text = ' '.join(html.unescape(re.sub(r'<[^>]*>', ' ', text or '')).split())
    if len(text) <= most:
        return text
    return text[:most].rsplit(' ', 1)[0].rstrip(' ,;:–-') + ' …'


def _picture(content):
    """(address without its width, credit) of the first picture; ('', '') for none from PICTURES."""
    found = _IMG.search(content or '')
    attrs = {name.lower(): html.unescape(value) for name, value in _ATTR.findall(found.group(0))} if found else {}
    try:
        link = urlsplit(attrs.get('src', ''))
        ours = link.scheme == 'https' and link.netloc == PICTURES
    except ValueError:
        ours = False
    if not ours:
        return '', ''
    credit = attrs.get('alt', '').partition(' | ')[2]
    return f'https://{PICTURES}{link.path}', _words(credit.partition(' | ')[0], 48)


def stories(data):
    """The feed's articles of TOPICS in its order: [{id, title, text, topic, at, picture, credit}]."""
    if b'<!DOCTYPE' in data or b'<!ENTITY' in data:
        raise ValueError('not a feed')
    out, seen = [], set()
    for item in ElementTree.fromstring(data).iter('item'):
        try:
            link = urlsplit((item.findtext('link') or '').strip())
            at = int(parsedate_to_datetime(item.findtext('pubDate') or '').timestamp())
        except (TypeError, ValueError):
            continue
        topic = TOPICS.get(link.path.strip('/').split('/')[0])
        title = _words(item.findtext('title'), 140)
        if link.netloc != PAGES or not topic or not title or link.path in seen:
            continue
        seen.add(link.path)
        text = _words(_BY.sub('', ' '.join((item.findtext('description') or '').split())), 260)
        picture, credit = _picture(item.findtext(CONTENT))
        out.append({'id': link.path.rsplit('/', 1)[-1].removesuffix('.html')[-60:], 'title': title, 'text': '' if text == title else text,
                    'topic': topic, 'at': at, 'picture': picture, 'credit': credit})
    return out


class News:
    """What the feed said last, shared by the devices."""

    def __init__(self, get=None, clock=time.time):
        self.get = get or (lambda: fetch())
        self.clock = clock
        self.lock = asyncio.Lock()
        self.at, self.ok, self.known = None, False, []

    async def show(self, width, pictures):
        async with self.lock:
            now = self.clock()
            if self.at is None or now - self.at >= (SECONDS if self.ok else RETRY_SECONDS) - 5:
                try:
                    self.known, self.ok = stories(await self.get()), True
                except asyncio.CancelledError:
                    raise
                except Exception as error:  # noqa: BLE001 - the source is away: what is known stays until it is old
                    LOG.info('News: the headlines could not be read (%s)', type(error).__name__)
                    self.ok = False
                self.at = now
        news = []
        for story in [s for s in self.known if now - OLDEST < s['at'] <= now + 600][:COUNT]:
            story = {k: v for k, v in story.items() if v and (pictures or k not in ('picture', 'credit'))}
            if 'picture' in story:
                story['picture'] += f'?width={next((w for w in WIDTHS if w >= width), WIDTHS[-1])}'
            news.append(story)
        return {'source': SOURCE, 'news': news, 'seconds': SECONDS if self.ok else RETRY_SECONDS}


def keeper(manager):
    if getattr(manager, 'kachel_news', None) is None:
        manager.kachel_news = News()
    return manager.kachel_news


async def news(manager, inbox, screen, args):
    """The ask."""
    import kachel_extras
    import kachel_ideas
    extra = kachel_extras.full(kachel_ideas._functions(manager, inbox).get('extras'), ['news'])['news']
    if not extra['on']:
        raise ValueError('no_source')
    width = args.get('width')
    if isinstance(width, bool) or not isinstance(width, int) or not 0 < width <= 4096:
        width = 960
    return await keeper(manager).show(width, extra['pictures'])
