"""Kachel: the Kachel tablets (echod) in Home Assistant, under their own integration.

A Kachel device speaks the ESPHome native API. This integration is its client in place of Home
Assistant's ESPHome integration (decided 2026-11-19, "Weg E"): same protocol and key, own name,
own devices and entities. A device is in one of the two integrations, never in both.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import assist_satellite, camera_link, ffmpeg_proxy, icons, picture_link
from .bluetooth import async_remove_entry_scanner
from .const import CONF_ADOPTION_ID, DOMAIN
from .manager import KachelData, KachelManager, async_zeroconf, client_from_entry
from .media_flow import MediaFlow
from .services import (
    actions_store,
    async_remove_device_actions,
    async_remove_stored_actions,
    async_restore_device_actions,
)
from .timer_flow import TimerFlow

PLATFORMS: list[Platform] = [
    Platform.ASSIST_SATELLITE,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.LIGHT,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TEXT,
    Platform.UPDATE,
]

type KachelConfigEntry = ConfigEntry[KachelData]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Once for all devices: ffmpeg proxy, wake words, icon set `kachel:`, camera and picture links."""
    ffmpeg_proxy.async_setup(hass)
    camera_link.async_setup(hass)
    picture_link.async_setup(hass)
    await assist_satellite.async_setup(hass)
    await icons.async_setup(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: KachelConfigEntry) -> bool:
    """Set up one Kachel device: platforms first, then the connection (in the background)."""
    zeroconf_instance = await async_zeroconf(hass)
    data = KachelData(
        client=client_from_entry(entry, zeroconf_instance, hass.config.time_zone),
        adoption_id=entry.data.get(CONF_ADOPTION_ID, ""),
        title=entry.title,
        actions_store=actions_store(hass, entry.entry_id),
    )
    entry.runtime_data = data
    # The device's actions from the last time it was connected, there from now on (0.8.6): an automation that
    # calls one while the device is away gets "not connected", not "action not found" (and no repair issue).
    await async_restore_device_actions(hass, data)
    data.media_flow = MediaFlow(hass, entry, data)
    data.media_flow.async_start()
    TimerFlow(hass, entry, data).async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    manager = KachelManager(hass, entry, data, zeroconf_instance)
    entry.async_on_unload(manager.async_stop)
    await manager.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: KachelConfigEntry) -> bool:
    """Unload a Kachel device: its entities and its actions."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        async_remove_device_actions(hass, entry.runtime_data)
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: KachelConfigEntry) -> None:
    """A deleted device leaves nothing behind: its Bluetooth scanner goes with it."""
    async_remove_entry_scanner(hass, entry)
    await async_remove_stored_actions(hass, entry.entry_id)
