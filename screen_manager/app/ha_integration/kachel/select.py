"""Kachel selects."""

from __future__ import annotations

from typing import Any

from aioesphomeapi import SelectInfo, SelectState
from homeassistant.components.assist_pipeline.select import (
    AssistPipelineSelect,
    VadSensitivitySelect,
)
from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import KachelConfigEntry
from .const import DOMAIN
from .entity import KachelEntity, async_setup_platform
from .manager import KachelData

# The option for an empty wake word slot (translated, as in Home Assistant's ESPHome integration).
NO_WAKE_WORD = "no_wake_word"
# A device may offer more slots; more than two are not offered here (as in ESPHome).
MAX_SLOTS = 2


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KachelConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up selects: the device's own, and, once it offers a voice assistant, the pipeline and
    "finished speaking" choices Home Assistant keeps for it (as for an ESPHome satellite)."""
    async_setup_platform(hass, entry, async_add_entities, "select", {SelectInfo: KachelSelect})
    data = entry.runtime_data
    added = False

    @callback
    def on_connect() -> None:
        nonlocal added
        if added or not data.voice_features:
            return
        added = True
        async_add_entities(
            [KachelPipelineSelect(hass, data), KachelVadSensitivitySelect(hass, data)]
        )

    entry.async_on_unload(data.async_add_connect_listener(on_connect))

    slots = 0

    @callback
    def on_wake_words() -> None:
        """The wake words were read: a choice per slot the device has, a second slot with its own pipeline."""
        nonlocal slots
        config = data.satellite.async_get_configuration()
        if not config.available_wake_words:
            return
        entities: list[SelectEntity] = []
        for slot in range(slots, min(config.max_active_wake_words, MAX_SLOTS)):
            entities.append(KachelWakeWordSelect(data, slot))
            if slot:
                entities.append(KachelPipelineSelect(hass, data, slot))
            slots = slot + 1
        if entities:
            async_add_entities(entities)

    entry.async_on_unload(data.async_add_wake_word_listener(on_wake_words))


def _voice_prefix(data: KachelData) -> str:
    return f"{data.mac}-{data.adoption_id}" if data.adoption_id else data.mac


class _VoiceSelectMixin:
    """Belongs to the device; available while it is connected and offers a voice assistant."""

    _attr_has_entity_name = True
    _data: KachelData

    @property
    def available(self) -> bool:
        return self._data.available and bool(self._data.voice_features)


class KachelPipelineSelect(_VoiceSelectMixin, AssistPipelineSelect):
    """Which Assist pipeline the device's voice assistant uses, per wake word slot."""

    def __init__(self, hass: HomeAssistant, data: KachelData, slot: int = 0) -> None:
        """Bind to the device."""
        self._data = data
        self._slot = slot
        AssistPipelineSelect.__init__(self, hass, DOMAIN, _voice_prefix(data), index=slot)
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, data.mac)})

    async def async_added_to_hass(self) -> None:
        """A new second slot starts with the first one's pipeline: until now that answered both words."""
        await super().async_added_to_hass()
        if not self._slot or await self.async_get_last_state() is not None:
            return
        first = er.async_get(self.hass).async_get_entity_id(
            Platform.SELECT, DOMAIN, f"{_voice_prefix(self._data)}-pipeline"
        )
        state = self.hass.states.get(first) if first else None
        if state is not None and state.state in self.options:
            self._attr_current_option = state.state


class KachelVadSensitivitySelect(_VoiceSelectMixin, VadSensitivitySelect):
    """How quickly the assistant decides the speaker has finished."""

    def __init__(self, hass: HomeAssistant, data: KachelData) -> None:
        """Bind to the device."""
        self._data = data
        VadSensitivitySelect.__init__(self, hass, _voice_prefix(data))
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, data.mac)})


class KachelWakeWordSelect(SelectEntity):
    """Which wake word the device listens for in a slot. The device keeps the choice, not Home Assistant."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, data: KachelData, slot: int) -> None:
        """Bind to the device."""
        self._data = data
        self._slot = slot
        self._attr_translation_key = "wake_word_n" if slot else "wake_word"
        if slot:
            self._attr_translation_placeholders = {"index": str(slot + 1)}
        suffix = f"_{slot + 1}" if slot else ""
        self._attr_unique_id = f"{_voice_prefix(data)}-wake_word{suffix}"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, data.mac)})

    @property
    def _config(self) -> Any:
        satellite = self._data.satellite
        return satellite.async_get_configuration() if satellite is not None else None

    @property
    def available(self) -> bool:
        """Available while connected and the device has this slot."""
        config = self._config
        return (
            self._data.available
            and bool(self._data.voice_features)
            and config is not None
            and bool(config.available_wake_words)
            and config.max_active_wake_words > self._slot
        )

    @property
    def options(self) -> list[str]:
        """No wake word, and the ones the device has."""
        words = self._config.available_wake_words if self._config else []
        return [NO_WAKE_WORD, *sorted({w.wake_word for w in words})]

    @property
    def current_option(self) -> str | None:
        """What the device listens for in this slot."""
        if (config := self._config) is None:
            return None
        if self._slot >= len(config.active_wake_words):
            return NO_WAKE_WORD
        active = config.active_wake_words[self._slot]
        return next((w.wake_word for w in config.available_wake_words if w.id == active), None)

    async def async_added_to_hass(self) -> None:
        """Follow the connection and the device's wake words."""
        await super().async_added_to_hass()
        self._data.availability_listeners.append(self.async_write_ha_state)
        self.async_on_remove(
            lambda: self._data.availability_listeners.remove(self.async_write_ha_state)
        )
        self.async_on_remove(self._data.async_add_wake_word_listener(self.async_write_ha_state))

    async def async_select_option(self, option: str) -> None:
        """Choose on the device."""
        config = self._config
        wake_word_id = next(
            (w.id for w in config.available_wake_words if w.wake_word == option), None
        )
        await self._data.satellite.async_choose_wake_word(self._slot, wake_word_id)


class KachelSelect(KachelEntity, SelectEntity):
    """A choice of a Kachel device."""

    def _on_info(self, info: SelectInfo) -> None:
        self._attr_options = list(info.options)

    @property
    def current_option(self) -> str | None:
        """The option chosen; unknown while the device has no value."""
        if self._missing:
            return None
        assert isinstance(self._state, SelectState)
        return self._state.state or None

    async def async_select_option(self, option: str) -> None:
        """Choose on the device."""
        self._client.select_command(self._key, option, device_id=self._device_id)
