"""Select platform for NFC Jukebox media type."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN, MEDIA_TYPES
from .entity import NFCJukeboxEntity
from .jukebox import NFCJukeboxController


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up NFC Jukebox select entity."""
    controller: NFCJukeboxController = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([MediaTypeSelect(controller)])


class MediaTypeSelect(NFCJukeboxEntity, SelectEntity):
    """Select media type (defaults to auto-detection from Spotify URL / MA URI)."""

    _attr_icon = "mdi:music-circle-outline"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_options = list(MEDIA_TYPES)

    def __init__(self, controller: NFCJukeboxController) -> None:
        super().__init__(controller, "media_type")

    @property
    def current_option(self) -> str:
        return self._controller.form_media_type

    async def async_select_option(self, option: str) -> None:
        self._controller.form_media_type = option
        self.async_write_ha_state()
