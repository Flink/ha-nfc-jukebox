"""Switch platform for NFC Jukebox per-card shuffle option."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import NFCJukeboxEntity
from .jukebox import NFCJukeboxController


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up NFC Jukebox switch entity."""
    controller: NFCJukeboxController = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([CardShuffleSwitch(controller)])


class CardShuffleSwitch(NFCJukeboxEntity, SwitchEntity):
    """Toggle shuffle playback for the card being mapped."""

    _attr_icon = "mdi:shuffle-variant"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, controller: NFCJukeboxController) -> None:
        super().__init__(controller, "shuffle")

    @property
    def is_on(self) -> bool:
        return self._controller.form_shuffle

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._controller.form_shuffle = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._controller.form_shuffle = False
        self.async_write_ha_state()
