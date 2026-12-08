"""Core runtime controller for NFC Jukebox."""

from __future__ import annotations

from collections.abc import Callable
import logging
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    STATE_IDLE,
    STATE_PAUSED,
    STATE_PLAYING,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.event import async_track_state_change_event

from .const import (
    CONF_BUTTON_EVENT,
    CONF_MA_FILESYSTEM,
    CONF_MA_USERNAME,
    CONF_MAPPING_FILE,
    CONF_MEDIA_PLAYER,
    CONF_NAME,
    CONF_SPOTIFY_PROVIDER,
    CONF_TAG_SENSOR,
    DEFAULT_ENQUEUE,
    DEFAULT_MAPPING_FILE,
    DEFAULT_NAME,
    DOMAIN,
    EMPTY_TAG_STATES,
    IGNORED_TAG_STATES,
    MEDIA_TYPE_AUTO,
)
from .mapping import CardMapping, load_mappings_file, resolve_media, save_mappings_file

_LOGGER = logging.getLogger(__name__)


class NFCJukeboxController:
    """Orchestrates NFC card detection, Music Assistant playback, and UI mapping."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry

        cfg = {**entry.data, **entry.options}
        self.name: str = cfg.get(CONF_NAME) or entry.title or DEFAULT_NAME
        self.tag_sensor: str = cfg[CONF_TAG_SENSOR]
        self.media_player: str = cfg[CONF_MEDIA_PLAYER]
        self.button_event: str | None = cfg.get(CONF_BUTTON_EVENT) or None
        self.spotify_provider: str | None = (cfg.get(CONF_SPOTIFY_PROVIDER) or "").strip() or None
        self.ma_username: str | None = (cfg.get(CONF_MA_USERNAME) or "").strip() or None
        self.ma_filesystem: str | None = (cfg.get(CONF_MA_FILESYSTEM) or "").strip() or None
        self.mapping_file_rel: str = (cfg.get(CONF_MAPPING_FILE) or DEFAULT_MAPPING_FILE).strip()

        self.mappings: dict[str, CardMapping] = {}

        # Runtime state
        self.present_tag: str | None = None
        self.last_scanned_tag: str | None = None
        self.active_playback_tag: str | None = None
        self.paused_by_jukebox: bool = False
        self._last_button_timestamp: str | None = None

        # Form state shown in HA UI entities for mapping / editing cards
        self.form_media_id: str = ""
        self.form_alias: str = ""
        self.form_media_type: str = MEDIA_TYPE_AUTO
        self.form_shuffle: bool = False
        self.form_volume: int = 0  # 0 means "keep current player volume"

        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[Callable[[], None]] = []

    @property
    def device_info(self) -> DeviceInfo:
        """Return Home Assistant device metadata grouping all jukebox entities."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.entry.entry_id)},
            name=self.name,
            manufacturer="NFC Jukebox",
            model="Music Assistant NFC Reader",
        )

    @property
    def mapping_path(self) -> Path:
        """Return the absolute path to the YAML mapping file inside HA config."""
        raw = Path(self.mapping_file_rel)
        if raw.is_absolute():
            return raw
        return Path(self.hass.config.path(self.mapping_file_rel))

    @property
    def active_card_label(self) -> str:
        """Human-readable label for the card currently in the reader."""
        if not self.present_tag:
            return "none"
        card = self.mappings.get(self.present_tag)
        if card and card.alias:
            return card.alias
        return self.present_tag

    def register_listener(self, update_callback: Callable[[], None]) -> Callable[[], None]:
        """Register an entity state refresh callback."""
        self._listeners.append(update_callback)

        def _remove() -> None:
            if update_callback in self._listeners:
                self._listeners.remove(update_callback)

        return _remove

    def _notify_listeners(self) -> None:
        """Notify all attached entities that controller state changed."""
        for listener in list(self._listeners):
            listener()

    async def async_setup(self) -> None:
        """Load mappings and subscribe to HA entity state changes."""
        await self.async_reload_mappings()

        self._unsubs.append(
            async_track_state_change_event(
                self.hass, [self.tag_sensor], self._async_on_tag_sensor_change
            )
        )
        self._unsubs.append(
            async_track_state_change_event(
                self.hass, [self.media_player], self._async_on_player_state_change
            )
        )
        if self.button_event:
            current_btn = self.hass.states.get(self.button_event)
            if current_btn is not None and current_btn.state not in {
                STATE_UNKNOWN,
                STATE_UNAVAILABLE,
            }:
                self._last_button_timestamp = current_btn.state
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, [self.button_event], self._async_on_button_event
                )
            )

        # Initialize present_tag from current sensor state without unexpectedly blasting music at HA boot
        current = self.hass.states.get(self.tag_sensor)
        if current is not None:
            raw_state = (current.state or "").strip()
            if raw_state.lower() not in EMPTY_TAG_STATES and raw_state.lower() not in IGNORED_TAG_STATES:
                self.present_tag = raw_state
                self.last_scanned_tag = raw_state
                self._populate_form_from_tag(raw_state)

    async def async_unload(self) -> None:
        """Unsubscribe from all HA state listeners."""
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()

    def _populate_form_from_tag(self, tag_id: str) -> None:
        """Fill UI mapping entities with existing mapping or clean defaults."""
        card = self.mappings.get(tag_id)
        if card is not None:
            self.form_media_id = card.media_id
            self.form_alias = card.alias
            self.form_media_type = card.media_type
            self.form_shuffle = card.shuffle
            self.form_volume = card.volume or 0
        else:
            self.form_media_id = ""
            self.form_alias = ""
            self.form_media_type = MEDIA_TYPE_AUTO
            self.form_shuffle = False
            self.form_volume = 0

    @callback
    def _async_on_player_state_change(self, event: Event) -> None:
        """Track playback resumption and invalidate resume token on external playback."""
        new_state = event.data.get("new_state")
        if new_state is None:
            return
        if new_state.state == STATE_PLAYING:
            self.paused_by_jukebox = False
            if self.present_tag is None and self.active_playback_tag is not None:
                _LOGGER.debug(
                    "Player %s started externally without card; clearing resume tag %s",
                    self.media_player,
                    self.active_playback_tag,
                )
                self.active_playback_tag = None

    async def _async_on_tag_sensor_change(self, event: Event) -> None:
        """Handle card insertion or removal from the ESPHome text sensor."""
        old_state = event.data.get("old_state")
        new_state = event.data.get("new_state")
        if new_state is None:
            return

        raw_tag = (new_state.state or "").strip()
        if old_state is not None and (old_state.state or "").strip() == raw_tag:
            return

        lowered = raw_tag.lower()

        # Ignore ESP reboot / Wi-Fi hiccups so playback isn't interrupted
        if lowered in IGNORED_TAG_STATES:
            _LOGGER.debug("Ignoring transient tag sensor state: %s", raw_tag)
            return

        if lowered in EMPTY_TAG_STATES:
            await self._handle_tag_removed()
            return

        await self._handle_tag_inserted(raw_tag)

    async def _handle_tag_inserted(self, tag_id: str) -> None:
        """Process a newly presented NFC card."""
        if self.present_tag == tag_id:
            return
        self.present_tag = tag_id
        self.last_scanned_tag = tag_id
        self._populate_form_from_tag(tag_id)
        self._notify_listeners()

        card = self.mappings.get(tag_id)
        if card is None:
            _LOGGER.info("Unmapped NFC tag scanned: %s", tag_id)
            return

        player_state = self.hass.states.get(self.media_player)
        can_resume = (
            self.active_playback_tag == tag_id
            and player_state is not None
            and (
                player_state.state == STATE_PAUSED
                or (
                    self.paused_by_jukebox
                    and player_state.state == STATE_IDLE
                    and bool(player_state.attributes.get("media_content_id"))
                )
            )
        )
        if can_resume:
            _LOGGER.info(
                "Resuming paused playback for tag %s (%s)", tag_id, card.alias or card.media_id
            )
            ok = await self._async_call_service(
                "media_player",
                "media_play",
                {"entity_id": self.media_player},
            )
            if ok:
                self.paused_by_jukebox = False
                return

        await self._async_play_card(tag_id, card)

    async def _handle_tag_removed(self) -> None:
        """Pause playback when the NFC card is removed."""
        self.present_tag = None
        self._notify_listeners()

        if self.active_playback_tag is None:
            return

        player_state = self.hass.states.get(self.media_player)
        if player_state is not None and player_state.state == STATE_PLAYING:
            _LOGGER.info("Tag removed; pausing %s", self.media_player)
            ok = await self._async_call_service(
                "media_player",
                "media_pause",
                {"entity_id": self.media_player},
            )
            if ok:
                self.paused_by_jukebox = True

    async def _async_on_button_event(self, event: Event) -> None:
        """Handle single/double click events from the Atom Lite button."""
        old_state = event.data.get("old_state")
        new_state = event.data.get("new_state")
        if old_state is None or new_state is None:
            return
        if new_state.state in {STATE_UNKNOWN, STATE_UNAVAILABLE}:
            return
        if old_state.state == STATE_UNAVAILABLE:
            self._last_button_timestamp = new_state.state
            return
        if old_state.state == new_state.state or new_state.state == self._last_button_timestamp:
            return
        self._last_button_timestamp = new_state.state

        event_type = (new_state.attributes.get("event_type") or "").strip().lower()
        if event_type == "single":
            player_state = self.hass.states.get(self.media_player)
            was_playing = player_state is not None and player_state.state == STATE_PLAYING
            ok = await self._async_call_service(
                "media_player",
                "media_play_pause",
                {"entity_id": self.media_player},
            )
            if ok and self.active_playback_tag is not None:
                self.paused_by_jukebox = was_playing
        elif event_type == "double":
            await self._async_call_service(
                "media_player",
                "media_next_track",
                {"entity_id": self.media_player},
            )

    async def _async_play_card(self, tag_id: str, card: CardMapping) -> None:
        """Start Music Assistant playback for a mapped card."""
        resolved = resolve_media(
            card,
            default_spotify_provider=self.spotify_provider,
            ma_filesystem=self.ma_filesystem,
        )

        if card.volume is not None and 1 <= card.volume <= 100:
            await self._async_call_service(
                "media_player",
                "volume_set",
                {
                    "entity_id": self.media_player,
                    "volume_level": round(card.volume / 100.0, 2),
                },
            )

        service_data: dict[str, Any] = {
            "entity_id": self.media_player,
            "media_id": resolved.media_id,
            "enqueue": card.enqueue or DEFAULT_ENQUEUE,
            "shuffle": bool(card.shuffle),
        }
        if resolved.media_type:
            service_data["media_type"] = resolved.media_type
        if card.radio_mode is not None:
            service_data["radio_mode"] = card.radio_mode
        if card.start_item:
            service_data["start_item"] = card.start_item
        effective_username = card.username or self.ma_username
        if effective_username:
            service_data["username"] = effective_username

        _LOGGER.info(
            "Playing card %s (%s) -> %s (type=%s, shuffle=%s)",
            tag_id,
            card.alias or "-",
            resolved.media_id,
            resolved.media_type or "auto",
            card.shuffle,
        )
        ok = await self._async_call_service("music_assistant", "play_media", service_data)
        if ok:
            self.active_playback_tag = tag_id
            self.paused_by_jukebox = False

    async def _async_call_service(
        self, domain: str, service: str, data: dict[str, Any]
    ) -> bool:
        """Call a Home Assistant service with error logging."""
        try:
            await self.hass.services.async_call(domain, service, data, blocking=True)
            return True
        except HomeAssistantError as err:
            _LOGGER.error("Service %s.%s failed (%s): %s", domain, service, data, err)
            return False

    async def async_reload_mappings(self) -> None:
        """Reload card mappings from disk without restarting Home Assistant."""
        self.mappings = await self.hass.async_add_executor_job(
            load_mappings_file, self.mapping_path
        )
        if self.last_scanned_tag:
            self._populate_form_from_tag(self.last_scanned_tag)
        self._notify_listeners()

    async def async_map_tag(
        self,
        tag_id: str | None,
        media_id: str,
        *,
        alias: str = "",
        media_type: str = MEDIA_TYPE_AUTO,
        shuffle: bool = False,
        volume: int | None = None,
        play_if_present: bool = True,
    ) -> bool:
        """Create or update a card mapping, persist to YAML, and optionally play now."""
        clean_tag = (tag_id or "").strip()
        clean_media = media_id.strip()
        if not clean_tag or not clean_media:
            _LOGGER.warning(
                "Cannot map tag: missing tag_id (%r) or media_id (%r)", clean_tag, clean_media
            )
            return False

        existing = self.mappings.get(clean_tag)
        clean_volume = volume if (volume is not None and 1 <= volume <= 100) else None
        card = CardMapping(
            media_id=clean_media,
            alias=alias.strip(),
            media_type=media_type or MEDIA_TYPE_AUTO,
            shuffle=bool(shuffle),
            volume=clean_volume,
            enqueue=existing.enqueue if existing else DEFAULT_ENQUEUE,
            radio_mode=existing.radio_mode if existing else None,
            spotify_provider=existing.spotify_provider if existing else None,
            start_item=existing.start_item if existing else None,
            username=existing.username if existing else None,
            extra=existing.extra if existing else None,
        )

        self.mappings[clean_tag] = card
        await self.hass.async_add_executor_job(
            save_mappings_file, self.mapping_path, self.mappings
        )
        self.active_playback_tag = None
        self.paused_by_jukebox = False
        self._populate_form_from_tag(clean_tag)
        self._notify_listeners()

        if play_if_present and self.present_tag == clean_tag:
            await self._async_play_card(clean_tag, card)
        return True

    async def async_remove_tag(self, tag_id: str | None) -> bool:
        """Delete a card mapping and persist to YAML."""
        clean_tag = (tag_id or "").strip()
        if not clean_tag or clean_tag not in self.mappings:
            _LOGGER.warning("Cannot remove unmapped tag %r", clean_tag)
            return False

        self.mappings.pop(clean_tag)
        await self.hass.async_add_executor_job(
            save_mappings_file, self.mapping_path, self.mappings
        )
        if self.active_playback_tag == clean_tag:
            self.active_playback_tag = None
            self.paused_by_jukebox = False
        if self.last_scanned_tag == clean_tag:
            self._populate_form_from_tag(clean_tag)
        self._notify_listeners()
        return True
