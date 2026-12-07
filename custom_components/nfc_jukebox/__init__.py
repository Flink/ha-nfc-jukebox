"""The NFC Jukebox integration for Home Assistant & Music Assistant."""

from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall

from .const import DOMAIN, MEDIA_TYPE_AUTO, MEDIA_TYPES
from .jukebox import NFCJukeboxController

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.SENSOR,
    Platform.TEXT,
    Platform.SELECT,
    Platform.SWITCH,
    Platform.NUMBER,
    Platform.BUTTON,
]

SERVICE_MAP_TAG = "map_tag"
SERVICE_REMOVE_TAG = "remove_tag"
SERVICE_RELOAD_MAPPINGS = "reload_mappings"

MAP_TAG_SCHEMA = vol.Schema(
    {
        vol.Optional("entry_id"): str,
        vol.Required("tag_id"): str,
        vol.Required("media_id"): str,
        vol.Optional("alias", default=""): str,
        vol.Optional("media_type", default=MEDIA_TYPE_AUTO): vol.In(MEDIA_TYPES),
        vol.Optional("shuffle", default=False): bool,
        vol.Optional("volume"): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
    }
)

REMOVE_TAG_SCHEMA = vol.Schema(
    {
        vol.Optional("entry_id"): str,
        vol.Required("tag_id"): str,
    }
)

RELOAD_SCHEMA = vol.Schema({vol.Optional("entry_id"): str})


def _resolve_controllers(
    hass: HomeAssistant, entry_id: str | None
) -> list[NFCJukeboxController]:
    """Return matching NFCJukeboxController instances for a service call."""
    controllers: dict[str, NFCJukeboxController] = hass.data.get(DOMAIN, {})
    if entry_id:
        ctrl = controllers.get(entry_id)
        return [ctrl] if ctrl else []
    return list(controllers.values())


def _register_services(hass: HomeAssistant) -> None:
    """Register domain services once."""
    if hass.services.has_service(DOMAIN, SERVICE_MAP_TAG):
        return

    async def handle_map_tag(call: ServiceCall) -> None:
        for ctrl in _resolve_controllers(hass, call.data.get("entry_id")):
            await ctrl.async_map_tag(
                call.data["tag_id"],
                call.data["media_id"],
                alias=call.data.get("alias", ""),
                media_type=call.data.get("media_type", MEDIA_TYPE_AUTO),
                shuffle=call.data.get("shuffle", False),
                volume=call.data.get("volume"),
            )

    async def handle_remove_tag(call: ServiceCall) -> None:
        for ctrl in _resolve_controllers(hass, call.data.get("entry_id")):
            await ctrl.async_remove_tag(call.data["tag_id"])

    async def handle_reload_mappings(call: ServiceCall) -> None:
        for ctrl in _resolve_controllers(hass, call.data.get("entry_id")):
            await ctrl.async_reload_mappings()

    hass.services.async_register(DOMAIN, SERVICE_MAP_TAG, handle_map_tag, schema=MAP_TAG_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_REMOVE_TAG, handle_remove_tag, schema=REMOVE_TAG_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_RELOAD_MAPPINGS, handle_reload_mappings, schema=RELOAD_SCHEMA
    )


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up NFC Jukebox from a config entry."""
    hass.data.setdefault(DOMAIN, {})
    controller = NFCJukeboxController(hass, entry)
    hass.data[DOMAIN][entry.entry_id] = controller

    await controller.async_setup()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    _register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        controller: NFCJukeboxController | None = hass.data.get(DOMAIN, {}).pop(
            entry.entry_id, None
        )
        if controller is not None:
            await controller.async_unload()
        if not hass.data.get(DOMAIN):
            for service in (SERVICE_MAP_TAG, SERVICE_REMOVE_TAG, SERVICE_RELOAD_MAPPINGS):
                hass.services.async_remove(DOMAIN, service)
    return unload_ok


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload entry cleanly when options are updated in the UI."""
    await hass.config_entries.async_reload(entry.entry_id)
