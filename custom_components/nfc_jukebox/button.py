"""Button platform for NFC Jukebox actions."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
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
    """Set up NFC Jukebox buttons."""
    controller: NFCJukeboxController = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            MapTagButton(controller),
            RemoveTagButton(controller),
            ReloadMappingsButton(controller),
        ]
    )


class MapTagButton(NFCJukeboxEntity, ButtonEntity):
    """Save the current form values for the last scanned tag."""

    _attr_icon = "mdi:tag-plus"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, controller: NFCJukeboxController) -> None:
        super().__init__(controller, "map_tag")

    async def async_press(self) -> None:
        vol = self._controller.form_volume if self._controller.form_volume > 0 else None
        await self._controller.async_map_tag(
            self._controller.last_scanned_tag,
            self._controller.form_media_id,
            alias=self._controller.form_alias,
            media_type=self._controller.form_media_type,
            shuffle=self._controller.form_shuffle,
            volume=vol,
        )


class RemoveTagButton(NFCJukeboxEntity, ButtonEntity):
    """Remove the mapping for the last scanned tag."""

    _attr_icon = "mdi:tag-remove"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, controller: NFCJukeboxController) -> None:
        super().__init__(controller, "remove_tag")

    async def async_press(self) -> None:
        await self._controller.async_remove_tag(self._controller.last_scanned_tag)


class ReloadMappingsButton(NFCJukeboxEntity, ButtonEntity):
    """Reload mappings from the YAML file without restarting Home Assistant."""

    _attr_icon = "mdi:reload"
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, controller: NFCJukeboxController) -> None:
        super().__init__(controller, "reload_mappings")

    async def async_press(self) -> None:
        await self._controller.async_reload_mappings()
