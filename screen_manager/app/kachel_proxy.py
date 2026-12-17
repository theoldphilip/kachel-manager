"""Kachel Manager 0.3.36: a Kachel device's pictures through Home Assistant (Philip 2026-12-16: way "B").

The Kachel Manager publishes no port on the LAN (config.yaml), so its camera port (picture_links, 8098) is reachable only
inside the Supervisor's network: a link `http://<HA>:8098/camera/<token>` reached Tessera's port, which knows no token of
ours (404 at the T510). The Kachel integration (0.8.4, format of kachel-verbindung-plugin, postfach …-picture-link.md)
passes the loads on instead: the action `kachel.picture_link` {url | urls (≤ 64), seconds} takes this app's own address of
a link, `http://<this container's hostname>:8098/camera/<token>.<jpg|bmp|mjpeg>`, and answers a random address of its own,
`<Home Assistant>/api/kachel/picture/<random>.<suffix>`, that lives `seconds` after its last load, as ours do. The device
holds no Home Assistant token. Only Kachel devices (`is_kachel`); without the action (integration before 0.8.4) the link
stays as it was. Ways through here: photos (kachel_ideas), covers (kachel_ask.picture), camera tiles (picture_service), the live
picture (kachel_ask.live); from 0.3.37 an alert's picture, a ring's stream and Talk, a call's stream and voice (server.py). A Talk
link, POST `/camera/<token>/talk`, needs integration 0.8.5; an older one refuses it and the link stays as it was.
"""
import logging
import socket

import picture_links

LOG = logging.getLogger('kachel_manager')
SERVICE = 'picture_link'
MAX_URLS = 64
SECONDS = (5, 3600)


def address():
    """This app's camera port as Home Assistant reaches it inside the Supervisor's network (the add-on's hostname)."""
    return f'http://{socket.gethostname()}:{picture_links.port()}'


def is_kachel(screen):
    """0.3.39 (T510 17.12.: `live` fell back to camera_link): `kachel`/`kachel_kind` sit only on the editor's copies
    (light_payload); `Manager.screen(inbox)` carries the inbox ("Kachel inbox" → `text.<node>_kachel_inbox`) and the
    "Kachel version" sensor (`kachel_version`, core) instead."""
    screen = screen or {}
    ident = str(screen.get('id') or '')
    return bool(screen.get('kachel') or screen.get('kachel_kind') or screen.get('kachel_version')
                or ident.startswith('kachel:') or ident.endswith('_kachel_inbox'))


def offered(manager):
    ha = getattr(manager, 'ha', None)
    return SERVICE in ((getattr(ha, 'services', None) or {}).get('kachel') or {})


def inside(url):
    """A link of the camera port with this app's own address, the base link_base gave it replaced; None for another."""
    at = url.find('/camera/') if isinstance(url, str) else -1
    return address() + url[at:] if at >= 0 else None


async def public(manager, screen, urls, seconds):
    """`urls` (camera-port links of `screen`) as Home Assistant's addresses; unchanged for a screen that is no Kachel device,
    without the action, or when Home Assistant cannot."""
    urls = list(urls)
    if not urls or not is_kachel(screen) or not offered(manager):
        return urls
    seconds = max(SECONDS[0], min(SECONDS[1], int(seconds)))
    out = []
    for start in range(0, len(urls), MAX_URLS):
        part = urls[start:start + MAX_URLS]
        # A query of ours (a stream's ?fit=contain) is not the integration's to take: it goes on its address again and
        # comes along at every load, as the device's own (?room=…) does.
        queries = [url.partition('?')[2] for url in part]
        mine = [inside(url.partition('?')[0]) for url in part]
        if None in mine:
            out.extend(part)
            continue
        try:
            answer = await manager.ha.call_answer('kachel', SERVICE, {'urls': mine, 'seconds': seconds})
        except Exception as error:  # noqa: BLE001 - Home Assistant away, an integration refusing: the old links stay
            LOG.warning('Picture links through Home Assistant failed (%s)', error)
            answer = None
        got = answer.get('urls') if isinstance(answer, dict) else None
        if isinstance(got, list) and len(got) == len(part) and all(isinstance(u, str) and u.startswith(('http://', 'https://')) for u in got):
            out.extend(f'{url}{"&" if "?" in url else "?"}{query}' if query else url for url, query in zip(got, queries))
        else:
            out.extend(part)
    return out


async def one(manager, screen, url, seconds):
    return (await public(manager, screen, [url], seconds))[0]
