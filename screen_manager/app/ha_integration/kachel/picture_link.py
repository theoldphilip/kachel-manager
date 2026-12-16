"""Pictures of the Kachel Manager for Kachel devices, through Home Assistant (Philip 2026-12-16: "B").

The Kachel Manager paints the pictures of a Kachel device itself (photo frame, covers of a media_player, its
camera tiles) and hands them out as random, short-lived links on its camera port (8098) inside its container.
That port is not open on the LAN (on the LAN, 8098 is Tessera's), so a device cannot reach it. Home Assistant
can: the add-on's address in the Supervisor's network (its host name, e.g. `a0d7b954-kachel-manager`).

The action `kachel.picture_link` takes such an internal address and gives back one on Home Assistant:

    http://<KM host>:8098/camera/<km token>.jpg  ->  <HA>/api/kachel/picture/<token>.jpg

Loading it fetches the Kachel Manager's address and passes the answer through as it is: the picture, 304 with
its ETag (If-None-Match goes along), 404 when the Kachel Manager's link is gone, 503 while it has no picture;
a `.mjpeg` is passed through as a stream, with the query (`?room=WxH`) of the device's request.

Talking (0.8.5, kachel-manager-addon 2026-12-16): the Kachel Manager's `/camera/<km token>/talk` becomes
`<HA>/api/kachel/picture/<token>.talk`, which takes only POST. The device's body (16 kHz PCM, chunked, as long
as someone speaks) goes on to the Kachel Manager as it comes, and its answer comes back as it comes, both at
once: the answer's head (`200`, `live`) reaches the device while it is still sending. 404/409/499/503 of the
Kachel Manager go through as they are.

The address is the only key, as with `kachel.camera_link`: 32 random bytes, no Home Assistant token. A link
lives as long as it is used (like the Kachel Manager's own): it goes `seconds` after its last load (default
120 s, at most 1 hour), and at once when the Kachel Manager answers 404 for it. Only camera-port addresses of an
add-on are taken (http, a single host name or an address in the Supervisor's network 172.30.32.0/23, path
`/camera/<token>.jpg|bmp|mjpeg` or `/camera/<token>/talk`), so the action cannot make Home Assistant fetch anything else.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import timedelta
from http import HTTPStatus
import ipaddress
import logging
import re
import secrets

import aiohttp
from aiohttp import web
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.util import dt as dt_util
import voluptuous as vol
from yarl import URL

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SERVICE_PICTURE_LINK = "picture_link"
ATTR_URL = "url"
ATTR_URLS = "urls"
ATTR_SECONDS = "seconds"
DEFAULT_SECONDS = 120
MAX_SECONDS = 3600
# One call for a page of tiles or a few photos at once.
MAX_URLS = 64
# A device's pages and photos together; the oldest unused go first.
MAX_LINKS = 1024
# A still the Kachel Manager paints (a map on an old Raspberry Pi takes seconds); a stream runs as long as it runs.
STILL_TIMEOUT = aiohttp.ClientTimeout(total=20)
STREAM_TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=60)
# After `live` the Kachel Manager says nothing until the talk ends: no read limit.
TALK_TIMEOUT = aiohttp.ClientTimeout(total=None, sock_connect=10, sock_read=None)
# What the Kachel Manager may answer a talk, passed on as it is (unknown link: 404, handled apart).
_TALK_STATUS = (409, 499, 503)
MAX_STILL_BYTES = 16 * 1024 * 1024
_PATH = "/api/kachel/picture"
_DATA = f"{DOMAIN}_picture_links"
# The Kachel Manager's camera port (picture_links.web_app): /camera/<token>.<suffix>, and its talk (POST).
_KM_PATH = re.compile(r"/camera/[A-Za-z0-9_-]{16,64}(?:\.(?:jpg|bmp|mjpeg)|/talk)")
_HOST = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_SUPERVISOR_NETWORK = ipaddress.ip_network("172.30.32.0/23")
_TYPES = {"jpg": "image/jpeg", "bmp": "image/bmp"}
_PASSED_HEADERS = ("ETag", "Last-Modified", "Cache-Control")


def _addon_address(value: str) -> str:
    """`value` if it is a picture address on an add-on's camera port, else vol.Invalid."""
    try:
        url = URL(str(value))
    except ValueError as err:
        raise vol.Invalid("not an address") from err
    host = (url.host or "").lower()
    if url.scheme != "http" or url.user or url.password or url.query_string or url.fragment:
        raise vol.Invalid("only http://<add-on>:<port>/camera/<token>.<suffix>")
    try:
        inside = ipaddress.ip_address(host) in _SUPERVISOR_NETWORK
    except ValueError:
        inside = bool(_HOST.fullmatch(host)) and host != "localhost"
    if not inside or not _KM_PATH.fullmatch(url.path):
        raise vol.Invalid("only http://<add-on>:<port>/camera/<token>.<suffix>")
    return str(url)


SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Exclusive(ATTR_URL, "address"): _addon_address,
            vol.Exclusive(ATTR_URLS, "address"): vol.All(
                cv.ensure_list, vol.Length(min=1, max=MAX_URLS), [_addon_address]
            ),
            vol.Optional(ATTR_SECONDS, default=DEFAULT_SECONDS): vol.All(
                vol.Coerce(int), vol.Range(min=5, max=MAX_SECONDS)
            ),
        }
    ),
    cv.has_at_least_one_key(ATTR_URL, ATTR_URLS),
)


def _suffix(target: str) -> str:
    """`talk` for a talk address, else the picture's ending."""
    path = URL(target).path
    return "talk" if path.endswith("/talk") else path.rsplit(".", 1)[1]


@dataclass
class _Link:
    target: str
    seconds: int
    used: float


def _links(hass: HomeAssistant) -> dict[str, _Link]:
    return hass.data.setdefault(_DATA, {})


def _now() -> float:
    return dt_util.utcnow().timestamp()


def _prune(hass: HomeAssistant) -> None:
    """Links unused for their `seconds` go; past MAX_LINKS the longest unused go too."""
    now = _now()
    links = _links(hass)
    for old in [t for t, link in links.items() if now - link.used >= link.seconds]:
        del links[old]
    while len(links) >= MAX_LINKS:
        del links[min(links, key=lambda t: links[t].used)]


def _valid(hass: HomeAssistant, token: str) -> _Link | None:
    """The link of `token` while it is still valid, used once more."""
    link = _links(hass).get(token)
    now = _now()
    if link is None:
        return None
    if now - link.used >= link.seconds:
        del _links(hass)[token]
        return None
    link.used = now
    return link


def async_create_links(hass: HomeAssistant, targets: list[str], seconds: int) -> list[str]:
    """New addresses on Home Assistant for the Kachel Manager's `targets`, in their order."""
    try:
        base = get_url(hass, prefer_external=False, allow_cloud=False)
    except NoURLAvailableError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="camera_link_no_url"
        ) from err
    out = []
    for target in targets:
        _prune(hass)
        token = secrets.token_urlsafe(32)
        _links(hass)[token] = _Link(target, seconds, _now())
        suffix = _suffix(target)
        out.append(f"{base}{_PATH}/{token}.{suffix}")
    return out


async def _handle_picture_link(call: ServiceCall) -> ServiceResponse:
    seconds: int = call.data[ATTR_SECONDS]
    expires = (dt_util.utcnow() + timedelta(seconds=seconds)).isoformat()
    if ATTR_URL in call.data:
        (url,) = async_create_links(call.hass, [call.data[ATTR_URL]], seconds)
        return {"url": url, "expires": expires}
    return {
        "urls": async_create_links(call.hass, call.data[ATTR_URLS], seconds),
        "expires": expires,
    }


class KachelPictureView(HomeAssistantView):
    """Passes a Kachel Manager picture through a link of `kachel.picture_link` (no other authentication)."""

    url = _PATH + "/{token}.{suffix}"
    name = "api:kachel:picture"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        """Bind to Home Assistant."""
        self.hass = hass

    async def get(self, request: web.Request, token: str, suffix: str) -> web.StreamResponse:
        """The Kachel Manager's answer for the link, while it is valid."""
        if suffix == "talk":
            return web.Response(status=HTTPStatus.METHOD_NOT_ALLOWED, headers={"Allow": "POST"})
        link = _valid(self.hass, token)
        if link is None or _suffix(link.target) != suffix:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        target = URL(link.target)
        if suffix == "mjpeg":
            return await self._stream(request, token, target.with_query(request.query_string))
        return await self._still(request, token, target, suffix)

    async def post(self, request: web.Request, token: str, suffix: str) -> web.StreamResponse:
        """A device's talk, passed on to the Kachel Manager and back at once (only `.talk`)."""
        if suffix != "talk":
            return web.Response(status=HTTPStatus.METHOD_NOT_ALLOWED, headers={"Allow": "GET"})
        link = _valid(self.hass, token)
        if link is None or _suffix(link.target) != "talk":
            return web.Response(status=HTTPStatus.NOT_FOUND)
        return await self._talk(request, token, URL(link.target))

    def _gone(self, token: str) -> web.Response:
        """The Kachel Manager forgot its link: ours goes too."""
        _links(self.hass).pop(token, None)
        return web.Response(status=HTTPStatus.NOT_FOUND)

    async def _still(
        self, request: web.Request, token: str, target: URL, suffix: str
    ) -> web.Response:
        headers = {}
        if tag := request.headers.get("If-None-Match"):
            headers["If-None-Match"] = tag
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                target, headers=headers, timeout=STILL_TIMEOUT, allow_redirects=False
            ) as answer:
                passed = {h: answer.headers[h] for h in _PASSED_HEADERS if h in answer.headers}
                passed.setdefault("Cache-Control", "no-cache")
                if answer.status == HTTPStatus.NOT_FOUND:
                    return self._gone(token)
                if answer.status == HTTPStatus.NOT_MODIFIED:
                    return web.Response(status=HTTPStatus.NOT_MODIFIED, headers=passed)
                if answer.status == HTTPStatus.SERVICE_UNAVAILABLE:
                    return web.Response(status=HTTPStatus.SERVICE_UNAVAILABLE, headers=passed)
                if answer.status != HTTPStatus.OK:
                    _LOGGER.debug("Kachel picture: the Kachel Manager answered %s", answer.status)
                    return web.Response(status=HTTPStatus.BAD_GATEWAY)
                body = bytearray()
                async for chunk in answer.content.iter_chunked(65536):
                    body += chunk
                    if len(body) > MAX_STILL_BYTES:
                        _LOGGER.debug("Kachel picture: too large")
                        return web.Response(status=HTTPStatus.BAD_GATEWAY)
                kind = answer.content_type
                if not kind.startswith("image/"):
                    kind = _TYPES[suffix]
                return web.Response(body=bytes(body), content_type=kind, headers=passed)
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.debug("Kachel picture: the Kachel Manager cannot be reached: %s", err)
            return web.Response(status=HTTPStatus.BAD_GATEWAY)

    async def _stream(self, request: web.Request, token: str, target: URL) -> web.StreamResponse:
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(target, timeout=STREAM_TIMEOUT, allow_redirects=False) as answer:
                if answer.status == HTTPStatus.NOT_FOUND:
                    return self._gone(token)
                if answer.status != HTTPStatus.OK:
                    _LOGGER.debug("Kachel stream: the Kachel Manager answered %s", answer.status)
                    return web.Response(
                        status=HTTPStatus.SERVICE_UNAVAILABLE
                        if answer.status == HTTPStatus.SERVICE_UNAVAILABLE
                        else HTTPStatus.BAD_GATEWAY
                    )
                response = web.StreamResponse(
                    headers={
                        "Content-Type": answer.headers.get(
                            "Content-Type", "multipart/x-mixed-replace"
                        ),
                        "Cache-Control": "no-cache",
                    }
                )
                await response.prepare(request)
                try:
                    async for chunk in answer.content.iter_any():
                        await response.write(chunk)
                        if link := _links(self.hass).get(token):
                            link.used = _now()
                except (ConnectionResetError, aiohttp.ClientError, TimeoutError) as err:
                    _LOGGER.debug("Kachel stream ended: %s", err)
                return response
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.debug("Kachel stream: the Kachel Manager cannot be reached: %s", err)
            return web.Response(status=HTTPStatus.BAD_GATEWAY)
        except asyncio.CancelledError:
            raise

    async def _talk(self, request: web.Request, token: str, target: URL) -> web.StreamResponse:
        def used() -> None:
            if link := _links(self.hass).get(token):
                link.used = _now()

        async def spoken():
            # The device's voice as it comes; aiohttp sends it from its own task, so the answer's head can
            # come back meanwhile.
            async for chunk in request.content.iter_any():
                used()
                yield chunk

        headers = {"Content-Type": request.headers.get("Content-Type", "application/octet-stream")}
        session = async_get_clientsession(self.hass)
        try:
            async with session.post(
                target,
                data=spoken(),
                headers=headers,
                timeout=TALK_TIMEOUT,
                allow_redirects=False,
            ) as answer:
                if answer.status == HTTPStatus.NOT_FOUND:
                    return self._gone(token)
                if answer.status in _TALK_STATUS:
                    return web.Response(status=answer.status, text=await answer.text())
                if answer.status != HTTPStatus.OK:
                    _LOGGER.debug("Kachel talk: the Kachel Manager answered %s", answer.status)
                    return web.Response(status=HTTPStatus.BAD_GATEWAY)
                response = web.StreamResponse(
                    headers={
                        "Content-Type": answer.headers.get("Content-Type", "text/plain"),
                        "Cache-Control": "no-cache",
                    }
                )
                response.force_close()
                await response.prepare(request)
                try:
                    async for chunk in answer.content.iter_any():
                        await response.write(chunk)
                        used()
                except (ConnectionResetError, aiohttp.ClientError) as err:
                    _LOGGER.debug("Kachel talk ended: %s", err)
                return response
        except (aiohttp.ClientError, TimeoutError) as err:
            _LOGGER.debug("Kachel talk: the Kachel Manager cannot be reached: %s", err)
            return web.Response(status=HTTPStatus.BAD_GATEWAY)


def async_setup(hass: HomeAssistant) -> None:
    """The view and the action, once for all devices."""
    hass.http.register_view(KachelPictureView(hass))
    hass.services.async_register(
        DOMAIN,
        SERVICE_PICTURE_LINK,
        _handle_picture_link,
        schema=SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
