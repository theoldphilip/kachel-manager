"""Kachel Manager 0.3.36: the pictures of a Kachel device through Home Assistant (Philip 2026-12-16: way "B").

The Kachel Manager publishes no port on the LAN (config.yaml), so its camera port (picture_links, 8098) is reachable only
inside the Supervisor's network – a link `http://<HA>:8098/camera/<token>` reached Tessera's port, which knows no token of
ours (404 at the T510). The Kachel integration forwards instead: the action `kachel.manager_proxy` {address} tells it where
this app's camera port is (this container's hostname) and answers {base} = `<Home Assistant>/api/kachel/km`; its view
`/api/kachel/km/camera/<token>.jpg|.bmp|.mjpeg|/talk` passes each request on. The token stays the secret, as on the camera
port; the device holds no Home Assistant token. Every link of a Kachel device (photos, covers, camera tiles, live) then
starts with that base (`base_for`, hooked into Manager.link_base). Without the action (integration too old) nothing
changes. Format agreed with kachel-verbindung-plugin (postfach …-bildlinks-proxy.md).
"""
import asyncio
import logging
import socket
import time

import picture_links

LOG = logging.getLogger('kachel_manager')
SERVICE = 'manager_proxy'
REFRESH = 600
RETRY = 60


def address():
    """This app's camera port as Home Assistant reaches it inside the Supervisor's network."""
    return f'http://{socket.gethostname()}:{picture_links.port()}'


def is_kachel(screen):
    screen = screen or {}
    return bool(screen.get('kachel') or screen.get('kachel_kind') or str(screen.get('id') or '').startswith('kachel:'))


def offered(manager):
    return SERVICE in ((getattr(manager.ha, 'services', None) or {}).get('kachel') or {})


def base_for(manager, screen):
    """The base of a Kachel device's picture links through Home Assistant, or None (the camera port's, as before)."""
    if not is_kachel(screen):
        return None
    state = getattr(manager, 'kachel_proxy', None) or {}
    return state.get('base')


async def refresh(manager):
    """Tells the integration where the camera port is; keeps the base it answers (None when it cannot)."""
    if not offered(manager):
        manager.kachel_proxy = {'base': None, 'at': time.monotonic()}
        return None
    try:
        answer = await manager.ha.call_answer('kachel', SERVICE, {'address': address()})
    except Exception as error:  # noqa: BLE001 - Home Assistant away, the integration refusing the address
        LOG.warning('Picture links through Home Assistant are off (%s)', error)
        answer = None
    base = answer.get('base') if isinstance(answer, dict) else None
    base = base.rstrip('/') if isinstance(base, str) and base.startswith(('http://', 'https://')) else None
    before = (getattr(manager, 'kachel_proxy', None) or {}).get('base')
    if base != before:
        LOG.info('Picture links of Kachel devices: %s', base or 'camera port (no kachel.manager_proxy)')
    manager.kachel_proxy = {'base': base, 'at': time.monotonic()}
    return base


async def loop(manager):
    """Asks again every REFRESH seconds (Home Assistant restarted, the integration updated), sooner while it has none."""
    while True:
        try:
            base = await refresh(manager)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - never stop the loop
            LOG.warning('kachel_proxy: %s', error)
            base = None
        await asyncio.sleep(REFRESH if base else RETRY)
