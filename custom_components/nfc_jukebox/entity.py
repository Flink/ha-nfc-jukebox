"""Shared base entity for NFC Jukebox."""

from __future__ import annotations

from homeassistant.helpers.entity import Entity

from .jukebox import NFCJukeboxController


class NFCJukeboxEntity(Entity):
    """Base entity wired to an NFCJukeboxController instance."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, controller: NFCJukeboxController, key: str) -> None:
        self._controller = controller
        self._attr_unique_id = f"{controller.entry.entry_id}_{key}"
        self._attr_device_info = controller.device_info
        self._attr_translation_key = key

    async def async_added_to_hass(self) -> None:
        """Subscribe to controller updates."""
        await super().async_added_to_hass()
        self.async_on_remove(
            self._controller.register_listener(self.async_write_ha_state)
        )
