"""Camera pictures for Kachel devices without a Home Assistant token (decided 2026-11-28, Philip "Ja, bauen").

A base device (Fire, Laufband) holds no Home Assistant token and cannot ask Home Assistant for a camera. Here
Home Assistant does it: the action `kachel.camera_link` makes a short, random, time-limited address for one
camera and returns it. Whoever sends the doorbell to a device (the Kachel Manager, an automation) passes that
address on, e.g. as `picture` of the device's `notify_picture`; kacheld fetches an http(s) address as it is.

    /api/kachel/camera/<token>/picture.jpg?camera=<entity_id>   the camera's picture now (each fetch a new one)
    /api/kachel/camera/<token>/stream.mjpeg  its MJPEG stream (where the camera has one)

The address is the only key (like the ffmpeg proxy's addresses): 32 random bytes, for one camera, gone after
`seconds` (default 120 s, at most 15 min). Nothing else of Home Assistant is reachable with it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from http import HTTPStatus
import logging
import secrets
from urllib.parse import quote

from aiohttp import web
from homeassistant.components import camera
from homeassistant.components.http import HomeAssistantView
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.util import dt as dt_util
import voluptuous as vol

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SERVICE_CAMERA_LINK = "camera_link"
ATTR_SECONDS = "seconds"
DEFAULT_SECONDS = 120
MAX_SECONDS = 900
_PATH = "/api/kachel/camera"
_DATA = f"{DOMAIN}_camera_links"

SCHEMA = vol.Schema(
    {
        vol.Required("entity_id"): cv.entity_domain("camera"),
        vol.Optional(ATTR_SECONDS, default=DEFAULT_SECONDS): vol.All(
            vol.Coerce(int), vol.Range(min=5, max=MAX_SECONDS)
        ),
    }
)


@dataclass
class _Link:
    entity_id: str
    expires: float


def _links(hass: HomeAssistant) -> dict[str, _Link]:
    return hass.data.setdefault(_DATA, {})


def _valid(hass: HomeAssistant, token: str) -> _Link | None:
    """The link of `token`, if it is still valid; old links are dropped on the way."""
    now = dt_util.utcnow().timestamp()
    links = _links(hass)
    for old in [t for t, link in links.items() if link.expires <= now]:
        del links[old]
    return links.get(token)


def async_create_link(hass: HomeAssistant, entity_id: str, seconds: int) -> dict[str, str]:
    """A new address for `entity_id`, valid for `seconds`: the picture, the stream and when it ends."""
    try:
        base = get_url(hass, prefer_external=False, allow_cloud=False)
    except NoURLAvailableError as err:
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="camera_link_no_url"
        ) from err
    token = secrets.token_urlsafe(32)
    expires = dt_util.utcnow() + timedelta(seconds=seconds)
    _links(hass)[token] = _Link(entity_id, expires.timestamp())
    return {
        # ?camera= tells kacheld which camera the still is (its buttons and the AI note, fire-app
        # 2026-11-29 point 4); the view ignores the query.
        "picture": f"{base}{_PATH}/{token}/picture.jpg?camera={quote(entity_id, safe='._')}",
        "stream": f"{base}{_PATH}/{token}/stream.mjpeg",
        "expires": expires.isoformat(),
    }


async def _handle_camera_link(call: ServiceCall) -> ServiceResponse:
    hass = call.hass
    entity_id: str = call.data["entity_id"]
    if hass.states.get(entity_id) is None:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="camera_link_unknown_camera",
            translation_placeholders={"entity_id": entity_id},
        )
    return async_create_link(hass, entity_id, call.data[ATTR_SECONDS])


class KachelCameraView(HomeAssistantView):
    """Serves a camera through a link of `kachel.camera_link` (no other authentication)."""

    url = _PATH + "/{token}/{kind}"
    name = "api:kachel:camera"
    requires_auth = False

    def __init__(self, hass: HomeAssistant) -> None:
        """Bind to Home Assistant."""
        self.hass = hass

    async def get(self, request: web.Request, token: str, kind: str) -> web.StreamResponse:
        """The picture or the stream, while the link is valid."""
        link = _valid(self.hass, token)
        if link is None or kind not in ("picture.jpg", "stream.mjpeg"):
            return web.Response(status=HTTPStatus.NOT_FOUND)
        if kind == "picture.jpg":
            try:
                image = await camera.async_get_image(self.hass, link.entity_id)
            except HomeAssistantError as err:
                _LOGGER.debug("Kachel camera %s: no picture: %s", link.entity_id, err)
                return web.Response(status=HTTPStatus.SERVICE_UNAVAILABLE)
            return web.Response(
                body=image.content,
                content_type=image.content_type,
                headers={"Cache-Control": "no-store"},
            )
        try:
            stream = await camera.async_get_mjpeg_stream(self.hass, request, link.entity_id)
        except HomeAssistantError as err:
            _LOGGER.debug("Kachel camera %s: no stream: %s", link.entity_id, err)
            stream = None
        return stream or web.Response(status=HTTPStatus.SERVICE_UNAVAILABLE)


def async_setup(hass: HomeAssistant) -> None:
    """The view and the action, once for all devices."""
    hass.http.register_view(KachelCameraView(hass))
    hass.services.async_register(
        DOMAIN,
        SERVICE_CAMERA_LINK,
        _handle_camera_link,
        schema=SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
