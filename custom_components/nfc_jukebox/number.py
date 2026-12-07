"""Number platform for NFC Jukebox optional per-card volume."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, EntityCategory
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
    """Set up NFC Jukebox number entity."""
    controller: NFCJukeboxController = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([CardVolumeNumber(controller)])


class CardVolumeNumber(NFCJukeboxEntity, NumberEntity):
    """Optional startup volume percentage for the card (0 = keep current volume)."""

    _attr_icon = "mdi:volume-medium"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 5
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.BOX

    def __init__(self, controller: NFCJukeboxController) -> None:
        super().__init__(controller, "volume")

    @property
    def native_value(self) -> float:
        return float(self._controller.form_volume)

    async def async_set_native_value(self, value: float) -> None:
        self._controller.form_volume = max(0, min(100, int(round(value))))
        self.async_write_ha_state()
