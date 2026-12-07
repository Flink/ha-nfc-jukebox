"""Card mapping model, media URI resolution, and YAML persistence."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import os
from pathlib import Path
import re
import tempfile
from typing import Any
from urllib.parse import urlparse

from .const import DEFAULT_ENQUEUE, MEDIA_TYPE_AUTO, MEDIA_TYPES, VALID_ENQUEUE_MODES

_LOGGER = logging.getLogger(__name__)

# Matches open.spotify.com paths like:
#   /track/6e1gMdBlzeaolPx56zHbhF
#   /intl-fr/track/3S2R0EVwBSAVMd5UMgKTL0
#   /embed/album/0oX4SealMgNXrvRDhqqOKg
#   /user/someone/playlist/37i9dQZF1DZ06evO1SVXaM
_SPOTIFY_PATH_RE = re.compile(
    r"^(?:/(?:intl-[a-z0-9-]+|embed))?"
    r"(?:/user/[^/]+)?"
    r"/(track|album|playlist|artist|show|episode)/([A-Za-z0-9]+)"
)

# Matches spotify:track:<id> or spotify://track/<id> or spotify--abc123://playlist/<id>
_SPOTIFY_URI_RE = re.compile(
    r"^(spotify(?:--[A-Za-z0-9_-]+)?)(?::|://)(track|album|playlist|artist|show|episode)(?::|/)([A-Za-z0-9]+)$"
)

# Matches generic Music Assistant provider URIs like library://playlist/5 or filesystem_smb--x://folder/a
_MA_URI_RE = re.compile(r"^[a-z][a-z0-9_-]*://([a-z_]+)/.+$")

# Map Spotify URL/URI segment types to Music Assistant play_media media_type values
_SPOTIFY_TO_MA_TYPE: dict[str, str] = {
    "track": "track",
    "album": "album",
    "playlist": "playlist",
    "artist": "artist",
    "show": "podcast",
    "episode": "podcast",
}

_KNOWN_KEYS = {
    "alias",
    "media_id",
    "media_type",
    "shuffle",
    "volume",
    "enqueue",
    "radio_mode",
    "spotify_provider",
    "start_item",
    "username",
}


@dataclass(slots=True)
class CardMapping:
    """Configuration for a single NFC card."""

    media_id: str
    alias: str = ""
    media_type: str = MEDIA_TYPE_AUTO
    shuffle: bool = False
    volume: int | None = None
    enqueue: str = DEFAULT_ENQUEUE
    radio_mode: bool | None = None
    spotify_provider: str | None = None
    start_item: str | None = None
    username: str | None = None
    extra: dict[str, Any] | None = None

    @classmethod
    def from_raw(cls, tag_id: str, raw: Any) -> CardMapping | None:
        """Build a CardMapping from a YAML entry (dict or shorthand string)."""
        if isinstance(raw, str):
            media_id = raw.strip()
            return cls(media_id=media_id, alias=tag_id) if media_id else None

        if not isinstance(raw, dict):
            return None

        media_id = str(raw.get("media_id") or raw.get("uri") or raw.get("name") or "").strip()
        if not media_id:
            return None

        raw_type = str(raw.get("media_type") or raw.get("type") or MEDIA_TYPE_AUTO).strip().lower()
        media_type = raw_type if raw_type in MEDIA_TYPES else MEDIA_TYPE_AUTO

        raw_volume = raw.get("volume")
        volume: int | None = None
        if raw_volume is not None and raw_volume != "":
            try:
                parsed = int(round(float(raw_volume)))
                if 1 <= parsed <= 100:
                    volume = parsed
            except (TypeError, ValueError):
                _LOGGER.warning("Ignoring invalid volume %r for tag %s", raw_volume, tag_id)

        raw_enqueue = str(raw.get("enqueue") or DEFAULT_ENQUEUE).strip().lower()
        enqueue = raw_enqueue if raw_enqueue in VALID_ENQUEUE_MODES else DEFAULT_ENQUEUE

        raw_radio = raw.get("radio_mode")
        radio_mode = bool(raw_radio) if raw_radio is not None else None

        raw_provider = raw.get("spotify_provider")
        spotify_provider = str(raw_provider).strip() if raw_provider else None

        raw_start = raw.get("start_item")
        start_item = str(raw_start).strip() if raw_start else None

        raw_user = raw.get("username")
        username = str(raw_user).strip() if raw_user else None

        extra = {k: v for k, v in raw.items() if k not in _KNOWN_KEYS and k not in {"uri", "name", "type"}}

        return cls(
            media_id=media_id,
            alias=str(raw.get("alias") or "").strip(),
            media_type=media_type,
            shuffle=bool(raw.get("shuffle", False)),
            volume=volume,
            enqueue=enqueue,
            radio_mode=radio_mode,
            spotify_provider=spotify_provider,
            start_item=start_item,
            username=username,
            extra=extra or None,
        )

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a clean, human-readable YAML dictionary."""
        data: dict[str, Any] = {}
        if self.alias:
            data["alias"] = self.alias
        data["media_id"] = self.media_id
        if self.media_type and self.media_type != MEDIA_TYPE_AUTO:
            data["media_type"] = self.media_type
        if self.shuffle:
            data["shuffle"] = True
        if self.volume is not None and 1 <= self.volume <= 100:
            data["volume"] = self.volume
        if self.enqueue and self.enqueue != DEFAULT_ENQUEUE:
            data["enqueue"] = self.enqueue
        if self.radio_mode is not None:
            data["radio_mode"] = self.radio_mode
        if self.spotify_provider:
            data["spotify_provider"] = self.spotify_provider
        if self.start_item:
            data["start_item"] = self.start_item
        if self.username:
            data["username"] = self.username
        if self.extra:
            data.update(self.extra)
        return data


@dataclass(frozen=True, slots=True)
class ResolvedMedia:
    """Resolved Music Assistant play_media parameters."""

    media_id: str
    media_type: str | None


def parse_spotify_reference(raw: str) -> tuple[str | None, str, str] | None:
    """Parse a Spotify URL or URI into (provider_or_none, spotify_kind, item_id)."""
    value = raw.strip()
    if not value:
        return None

    uri_match = _SPOTIFY_URI_RE.match(value)
    if uri_match:
        provider, kind, item_id = uri_match.groups()
        specific_provider = provider if "--" in provider else None
        return specific_provider, kind, item_id

    parsed = urlparse(value)
    if parsed.scheme in {"http", "https"} and parsed.netloc.lower() in {
        "open.spotify.com",
        "play.spotify.com",
    }:
        path_match = _SPOTIFY_PATH_RE.match(parsed.path)
        if path_match:
            kind, item_id = path_match.groups()
            return None, kind, item_id

    return None


def resolve_media(
    mapping: CardMapping,
    *,
    default_spotify_provider: str | None = None,
    ma_filesystem: str | None = None,
) -> ResolvedMedia:
    """Resolve a CardMapping into Music Assistant media_id and optional media_type."""
    raw_id = mapping.media_id.strip()
    explicit_type = None if mapping.media_type == MEDIA_TYPE_AUTO else mapping.media_type

    # 1) Explicit folder shortcut -> "<filesystem>://folder/<path>"
    if explicit_type == "folder":
        if "://" in raw_id:
            return ResolvedMedia(media_id=raw_id, media_type="folder")
        if ma_filesystem:
            clean_path = raw_id.lstrip("/\\").replace("\\", "/")
            return ResolvedMedia(
                media_id=f"{ma_filesystem.strip()}://folder/{clean_path}",
                media_type="folder",
            )
        return ResolvedMedia(media_id=raw_id, media_type="folder")

    # 2) Spotify URL or URI -> rewrite to configured provider instance if set
    spotify_ref = parse_spotify_reference(raw_id)
    if spotify_ref is not None:
        embedded_provider, kind, item_id = spotify_ref
        target_provider = (
            embedded_provider
            or (mapping.spotify_provider.strip() if mapping.spotify_provider else None)
            or (default_spotify_provider.strip() if default_spotify_provider else None)
        )
        # Note: Spotify episodes cannot use media_type="podcast" for single episode URIs;
        # leaving media_type=None lets Music Assistant resolve episode URIs accurately.
        inferred_type = None if kind == "episode" else _SPOTIFY_TO_MA_TYPE.get(kind)
        resolved_type = explicit_type or inferred_type

        if target_provider:
            return ResolvedMedia(
                media_id=f"{target_provider}://{kind}/{item_id}",
                media_type=resolved_type,
            )
        # Normalize to clean open.spotify.com URL (strips ?si=... / /intl-fr/)
        return ResolvedMedia(
            media_id=f"https://open.spotify.com/{kind}/{item_id}",
            media_type=resolved_type,
        )

    # 3) Generic Music Assistant URI (e.g. library://playlist/5, filesystem_smb--x://folder/a)
    ma_match = _MA_URI_RE.match(raw_id)
    if ma_match:
        inferred = ma_match.group(1)
        resolved_type = explicit_type or (inferred if inferred in MEDIA_TYPES else None)
        return ResolvedMedia(media_id=raw_id, media_type=resolved_type)

    # 4) Plain title / search query / custom media_id
    return ResolvedMedia(media_id=raw_id, media_type=explicit_type)


def load_mappings_file(file_path: str | Path) -> dict[str, CardMapping]:
    """Load NFC tag mappings from a YAML file on disk."""
    import yaml

    path = Path(file_path)
    if not path.exists():
        _LOGGER.info("Mapping file %s does not exist yet; starting empty", path)
        return {}

    try:
        raw_content = path.read_text(encoding="utf-8")
        parsed = yaml.safe_load(raw_content)
    except (OSError, yaml.YAMLError) as err:
        _LOGGER.error("Failed to read mapping file %s: %s", path, err)
        return {}

    if parsed is None:
        return {}
    if not isinstance(parsed, dict):
        _LOGGER.warning("Mapping file %s must contain a YAML dictionary at top level", path)
        return {}

    mappings: dict[str, CardMapping] = {}
    for raw_tag, raw_entry in parsed.items():
        tag_id = str(raw_tag).strip()
        if not tag_id:
            continue
        card = CardMapping.from_raw(tag_id, raw_entry)
        if card is not None:
            mappings[tag_id] = card
        else:
            _LOGGER.warning("Skipping invalid mapping entry for tag %s", tag_id)

    _LOGGER.info("Loaded %d NFC jukebox mappings from %s", len(mappings), path)
    return mappings


def save_mappings_file(file_path: str | Path, mappings: dict[str, CardMapping]) -> None:
    """Atomically write NFC tag mappings to a YAML file with UTF-8 Unicode support."""
    import yaml

    path = Path(file_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    serialized = {tag_id: card.to_dict() for tag_id, card in mappings.items()}

    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
            yaml.safe_dump(
                serialized,
                tmp_file,
                allow_unicode=True,
                default_flow_style=False,
                sort_keys=False,
            )
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.chmod(tmp_name, 0o644)
        os.replace(tmp_name, path)
        _LOGGER.info("Saved %d NFC jukebox mappings to %s", len(mappings), path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
