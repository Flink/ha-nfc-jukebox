"""Sensor platform for NFC Jukebox."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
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
    """Set up NFC Jukebox sensor entities."""
    controller: NFCJukeboxController = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            ActiveCardSensor(controller),
            LastScannedTagSensor(controller),
            MappedCardsCountSensor(controller),
        ]
    )


class ActiveCardSensor(NFCJukeboxEntity, SensorEntity):
    """Displays the alias (or UID) of the card currently in the reader."""

    _attr_icon = "mdi:music-box-outline"

    def __init__(self, controller: NFCJukeboxController) -> None:
        super().__init__(controller, "active_card")

    @property
    def native_value(self) -> str:
        return self._controller.active_card_label

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        tag = self._controller.present_tag
        if not tag:
            return {"tag_id": None, "mapped": False}
        card = self._controller.mappings.get(tag)
        return {
            "tag_id": tag,
            "mapped": card is not None,
            "media_id": card.media_id if card else None,
        }


class LastScannedTagSensor(NFCJukeboxEntity, SensorEntity):
    """Displays the UID of the most recently scanned tag (for mapping UI)."""

    _attr_icon = "mdi:nfc"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, controller: NFCJukeboxController) -> None:
        super().__init__(controller, "last_scanned_tag")

    @property
    def native_value(self) -> str:
        return self._controller.last_scanned_tag or "none"


class MappedCardsCountSensor(NFCJukeboxEntity, SensorEntity):
    """Displays total number of mapped cards."""

    _attr_icon = "mdi:cards-outline"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, controller: NFCJukeboxController) -> None:
        super().__init__(controller, "mapped_cards")

    @property
    def native_value(self) -> int:
        return len(self._controller.mappings)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {
            "cards": {
                tag: card.alias or card.media_id
                for tag, card in self._controller.mappings.items()
            }
        }
