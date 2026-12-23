"""Ending a voice timer from the device's screen.

Asked for by Philip (2026-12-23: a running timer can be ended on the display too). A timer set by voice
belongs to Home Assistant's timer manager; the device only hears about it (assist_satellite.py).
- **timers:** at every connect the device is told that this integration can end a timer
  (`kachel_message` {"op": "timers", "cancel": true}); only then it shows a "Stop" for such a timer. An older
  echod refuses the message, and nothing changes there.
- **Stop:** the device fires `esphome.kachel_timer_cancel` {"id": timer id} (here
  `kachel.kachel_timer_cancel`). Only a timer of that very device is ended. Home Assistant then tells the
  device that it was cancelled, as for one ended by voice, and only that takes it off the screen.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.components.intent.const import TIMER_DATA
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.intent import IntentHandleError

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.components.intent.timers import TimerManager
    from homeassistant.config_entries import ConfigEntry

    from .manager import KachelData

_LOGGER = logging.getLogger(__name__)

TIMER_CANCEL_EVENT = f"{DOMAIN}.kachel_timer_cancel"


class TimerFlow:
    """The timers' side of one Kachel device."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, data: KachelData) -> None:
        """Bind to one device."""
        self.hass = hass
        self.entry = entry
        self.data = data

    @callback
    def async_start(self) -> None:
        """Follow connects and the device's "Stop"."""
        self.entry.async_on_unload(self.data.async_add_connect_listener(self._on_connect))
        self.entry.async_on_unload(self.hass.bus.async_listen(TIMER_CANCEL_EVENT, self._on_cancel))

    @callback
    def _on_connect(self) -> None:
        self.entry.async_create_background_task(
            self.hass,
            self.data.media_flow.async_send({"op": "timers", "cancel": True}),
            "kachel_timers",
        )

    @callback
    def _on_cancel(self, event: Event) -> None:
        device_id = event.data.get(ATTR_DEVICE_ID)
        if device_id is None or device_id != self.data.main_device_id:
            return
        timer_id = event.data.get("id")
        manager = self.hass.data.get(TIMER_DATA)
        timer = manager.timers.get(timer_id) if manager and isinstance(timer_id, str) else None
        if timer is None or timer.device_id != device_id:
            _LOGGER.warning("Kachel %s: no timer %r of this device", self.data.name, timer_id)
            return
        self.entry.async_create_task(
            self.hass, self._async_cancel(manager, timer_id), "kachel_timer_cancel"
        )

    async def _async_cancel(self, manager: TimerManager, timer_id: str) -> None:
        """End the timer; Home Assistant 2026.12 renamed the manager's method and made it a coroutine."""
        try:
            if hasattr(manager, "async_cancel_timer"):
                await manager.async_cancel_timer(timer_id)
            else:
                manager.cancel_timer(timer_id)
        except IntentHandleError as err:
            _LOGGER.warning("Kachel %s: timer %r not cancelled: %s", self.data.name, timer_id, err)
