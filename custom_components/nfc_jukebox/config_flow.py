"""Config flow and options flow for NFC Jukebox."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_BUTTON_EVENT,
    CONF_MA_FILESYSTEM,
    CONF_MA_USERNAME,
    CONF_MAPPING_FILE,
    CONF_MEDIA_PLAYER,
    CONF_NAME,
    CONF_SPOTIFY_PROVIDER,
    CONF_TAG_SENSOR,
    DEFAULT_MAPPING_FILE,
    DEFAULT_NAME,
    DOMAIN,
)


def _build_schema(defaults: dict[str, Any] | None = None, *, include_name: bool = True) -> vol.Schema:
    """Build the config/options schema with current defaults."""
    cfg = defaults or {}
    fields: dict[Any, Any] = {}

    if include_name:
        fields[vol.Required(CONF_NAME, default=cfg.get(CONF_NAME, DEFAULT_NAME))] = (
            selector.TextSelector()
        )

    fields[
        vol.Required(
            CONF_TAG_SENSOR,
            default=cfg.get(CONF_TAG_SENSOR, vol.UNDEFINED),
        )
    ] = selector.EntitySelector(
        selector.EntitySelectorConfig(domain=["sensor", "input_text"])
    )

    fields[
        vol.Required(
            CONF_MEDIA_PLAYER,
            default=cfg.get(CONF_MEDIA_PLAYER, vol.UNDEFINED),
        )
    ] = selector.EntitySelector(
        selector.EntitySelectorConfig(domain="media_player", integration="music_assistant")
    )

    btn_val = cfg.get(CONF_BUTTON_EVENT)
    fields[
        vol.Optional(
            CONF_BUTTON_EVENT,
            **({"description": {"suggested_value": btn_val}} if btn_val else {}),
        )
    ] = selector.EntitySelector(selector.EntitySelectorConfig(domain="event"))

    sp_val = cfg.get(CONF_SPOTIFY_PROVIDER)
    fields[
        vol.Optional(
            CONF_SPOTIFY_PROVIDER,
            **({"description": {"suggested_value": sp_val}} if sp_val else {}),
        )
    ] = selector.TextSelector()

    user_val = cfg.get(CONF_MA_USERNAME)
    fields[
        vol.Optional(
            CONF_MA_USERNAME,
            **({"description": {"suggested_value": user_val}} if user_val else {}),
        )
    ] = selector.TextSelector()

    fs_val = cfg.get(CONF_MA_FILESYSTEM)
    fields[
        vol.Optional(
            CONF_MA_FILESYSTEM,
            **({"description": {"suggested_value": fs_val}} if fs_val else {}),
        )
    ] = selector.TextSelector()

    fields[
        vol.Optional(
            CONF_MAPPING_FILE,
            default=cfg.get(CONF_MAPPING_FILE, DEFAULT_MAPPING_FILE),
        )
    ] = selector.TextSelector()

    return vol.Schema(fields)


def _clean_user_input(user_input: dict[str, Any]) -> dict[str, Any]:
    """Normalize optional string fields cleanly."""
    cleaned = dict(user_input)
    for key in (CONF_BUTTON_EVENT, CONF_SPOTIFY_PROVIDER, CONF_MA_USERNAME, CONF_MA_FILESYSTEM):
        val = cleaned.get(key)
        if not val or not str(val).strip():
            cleaned[key] = ""
        else:
            cleaned[key] = str(val).strip()
    cleaned[CONF_MAPPING_FILE] = (
        str(cleaned.get(CONF_MAPPING_FILE) or DEFAULT_MAPPING_FILE).strip()
        or DEFAULT_MAPPING_FILE
    )
    return cleaned


class NFCJukeboxConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle initial setup of NFC Jukebox."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the user configuration step."""
        if user_input is not None:
            cleaned = _clean_user_input(user_input)
            title = cleaned.get(CONF_NAME) or DEFAULT_NAME
            return self.async_create_entry(title=title, data=cleaned)

        return self.async_show_form(
            step_id="user",
            data_schema=_build_schema(include_name=True),
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow handler."""
        return NFCJukeboxOptionsFlow()


class NFCJukeboxOptionsFlow(OptionsFlow):
    """Handle runtime option updates without recreating the integration."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage NFC Jukebox options."""
        if user_input is not None:
            cleaned = _clean_user_input(user_input)
            return self.async_create_entry(title="", data=cleaned)

        current = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=_build_schema(current, include_name=False),
        )
