"""Constants for the NFC Jukebox integration."""

from __future__ import annotations

DOMAIN = "nfc_jukebox"

CONF_NAME = "name"
CONF_TAG_SENSOR = "tag_sensor"
CONF_MEDIA_PLAYER = "media_player"
CONF_BUTTON_EVENT = "button_event"
CONF_SPOTIFY_PROVIDER = "spotify_provider"
CONF_MA_USERNAME = "ma_username"
CONF_MA_FILESYSTEM = "ma_filesystem"
CONF_MAPPING_FILE = "mapping_file"

DEFAULT_NAME = "NFC Jukebox"
DEFAULT_MAPPING_FILE = "nfc_jukebox_mappings.yaml"

MEDIA_TYPE_AUTO = "auto"
MEDIA_TYPES = [
    MEDIA_TYPE_AUTO,
    "track",
    "album",
    "playlist",
    "artist",
    "podcast",
    "audiobook",
    "radio",
    "folder",
]

DEFAULT_ENQUEUE = "replace"
VALID_ENQUEUE_MODES = {"play", "replace", "next", "replace_next", "add"}

EMPTY_TAG_STATES = {"none", ""}
IGNORED_TAG_STATES = {"unknown", "unavailable"}
