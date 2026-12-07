"""Text platform for NFC Jukebox UI mapping."""

from __future__ import annotations

from homeassistant.components.text import TextEntity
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
    """Set up NFC Jukebox text entities."""
    controller: NFCJukeboxController = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            MediaIdText(controller),
            CardAliasText(controller),
        ]
    )


class MediaIdText(NFCJukeboxEntity, TextEntity):
    """Text input for the Spotify URL, Music Assistant URI, or folder path."""

    _attr_icon = "mdi:link-variant"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_max = 255

    def __init__(self, controller: NFCJukeboxController) -> None:
        super().__init__(controller, "media_id")

    @property
    def native_value(self) -> str:
        return self._controller.form_media_id

    async def async_set_value(self, value: str) -> None:
        self._controller.form_media_id = value.strip()
        self.async_write_ha_state()


class CardAliasText(NFCJukeboxEntity, TextEntity):
    """Text input for the human-readable card alias."""

    _attr_icon = "mdi:label-outline"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_max = 120

    def __init__(self, controller: NFCJukeboxController) -> None:
        super().__init__(controller, "card_alias")

    @property
    def native_value(self) -> str:
        return self._controller.form_alias

    async def async_set_value(self, value: str) -> None:
        self._controller.form_alias = value.strip()
        self.async_write_ha_state()
