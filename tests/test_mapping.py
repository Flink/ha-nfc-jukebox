"""Unit tests for NFC Jukebox media parsing and CardMapping."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import types
import unittest

# Load const.py and mapping.py directly without importing Home Assistant
PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "nfc_jukebox"
pkg = types.ModuleType("nfc_jukebox")
pkg.__path__ = [str(PKG_DIR)]
sys.modules["nfc_jukebox"] = pkg


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"nfc_jukebox.{name}", PKG_DIR / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"nfc_jukebox.{name}"] = mod
    spec.loader.exec_module(mod)
    return mod


_load("const")
mapping = _load("mapping")
CardMapping = mapping.CardMapping
parse_spotify_reference = mapping.parse_spotify_reference
resolve_media = mapping.resolve_media


class TestSpotifyParsing(unittest.TestCase):
    def test_standard_track_url(self) -> None:
        self.assertEqual(
            parse_spotify_reference("https://open.spotify.com/track/6e1gMdBlzeaolPx56zHbhF"),
            (None, "track", "6e1gMdBlzeaolPx56zHbhF"),
        )

    def test_intl_query_url(self) -> None:
        self.assertEqual(
            parse_spotify_reference(
                "https://open.spotify.com/intl-fr/track/3S2R0EVwBSAVMd5UMgKTL0?autoplay_ok=1&si=abc"
            ),
            (None, "track", "3S2R0EVwBSAVMd5UMgKTL0"),
        )

    def test_album_and_playlist_urls(self) -> None:
        self.assertEqual(
            parse_spotify_reference("https://open.spotify.com/album/0oX4SealMgNXrvRDhqqOKg"),
            (None, "album", "0oX4SealMgNXrvRDhqqOKg"),
        )
        self.assertEqual(
            parse_spotify_reference(
                "https://open.spotify.com/user/spotify/playlist/37i9dQZF1DZ06evO1SVXaM?si=123"
            ),
            (None, "playlist", "37i9dQZF1DZ06evO1SVXaM"),
        )

    def test_spotify_uris_and_provider_prefix(self) -> None:
        self.assertEqual(
            parse_spotify_reference("spotify:track:6e1gMdBlzeaolPx56zHbhF"),
            (None, "track", "6e1gMdBlzeaolPx56zHbhF"),
        )
        self.assertEqual(
            parse_spotify_reference("spotify--aelia01://playlist/37i9dQZF1DZ06evO1SVXaM"),
            ("spotify--aelia01", "playlist", "37i9dQZF1DZ06evO1SVXaM"),
        )

    def test_non_spotify_returns_none(self) -> None:
        self.assertIsNone(parse_spotify_reference("library://playlist/12"))
        self.assertIsNone(parse_spotify_reference("histoires/petit_prince"))


class TestResolveMedia(unittest.TestCase):
    def test_spotify_rewritten_with_default_provider(self) -> None:
        card = CardMapping(
            media_id="https://open.spotify.com/intl-fr/track/3S2R0EVwBSAVMd5UMgKTL0?autoplay_ok=1"
        )
        res = resolve_media(card, default_spotify_provider="spotify--aelia42")
        self.assertEqual(res.media_id, "spotify--aelia42://track/3S2R0EVwBSAVMd5UMgKTL0")
        self.assertEqual(res.media_type, "track")

    def test_embedded_provider_takes_precedence(self) -> None:
        card = CardMapping(
            media_id="spotify--loic99://album/0oX4SealMgNXrvRDhqqOKg",
            spotify_provider="spotify--override",
        )
        res = resolve_media(card, default_spotify_provider="spotify--aelia42")
        self.assertEqual(res.media_id, "spotify--loic99://album/0oX4SealMgNXrvRDhqqOKg")
        self.assertEqual(res.media_type, "album")

    def test_per_card_provider_overrides_default(self) -> None:
        card = CardMapping(
            media_id="https://open.spotify.com/album/0oX4SealMgNXrvRDhqqOKg",
            spotify_provider="spotify--custom",
        )
        res = resolve_media(card, default_spotify_provider="spotify--aelia42")
        self.assertEqual(res.media_id, "spotify--custom://album/0oX4SealMgNXrvRDhqqOKg")
        self.assertEqual(res.media_type, "album")

    def test_without_provider_normalizes_url(self) -> None:
        card = CardMapping(
            media_id="https://open.spotify.com/intl-fr/playlist/37i9dQZF1DZ06evO1SVXaM?si=xyz"
        )
        res = resolve_media(card)
        self.assertEqual(res.media_id, "https://open.spotify.com/playlist/37i9dQZF1DZ06evO1SVXaM")
        self.assertEqual(res.media_type, "playlist")

    def test_spotify_show_and_episode(self) -> None:
        show = CardMapping(media_id="https://open.spotify.com/show/12345abc")
        res_show = resolve_media(show, default_spotify_provider="spotify--aelia")
        self.assertEqual(res_show.media_id, "spotify--aelia://show/12345abc")
        self.assertEqual(res_show.media_type, "podcast")

        ep = CardMapping(media_id="https://open.spotify.com/episode/99999xyz")
        res_ep = resolve_media(ep, default_spotify_provider="spotify--aelia")
        self.assertEqual(res_ep.media_id, "spotify--aelia://episode/99999xyz")
        self.assertIsNone(res_ep.media_type)

    def test_folder_resolution(self) -> None:
        card = CardMapping(media_id="/histoires/martine", media_type="folder")
        res = resolve_media(card, ma_filesystem="filesystem_smb--5iJ4npRi")
        self.assertEqual(res.media_id, "filesystem_smb--5iJ4npRi://folder/histoires/martine")
        self.assertEqual(res.media_type, "folder")

    def test_generic_ma_uri_auto_type(self) -> None:
        card = CardMapping(media_id="library://audiobook/7")
        res = resolve_media(card)
        self.assertEqual(res.media_id, "library://audiobook/7")
        self.assertEqual(res.media_type, "audiobook")


class TestCardMappingModel(unittest.TestCase):
    def test_roundtrip_and_extra_preservation(self) -> None:
        raw = {
            "alias": "Michael Jackson — Les incontournables",
            "media_id": "https://open.spotify.com/playlist/37i9dQZF1DZ06evO1SVXaM",
            "shuffle": True,
            "volume": 35,
            "radio_mode": False,
            "custom_note": "Noël 2026",
        }
        card = CardMapping.from_raw("04-AA", raw)
        assert card is not None
        self.assertEqual(card.alias, "Michael Jackson — Les incontournables")
        self.assertTrue(card.shuffle)
        self.assertEqual(card.volume, 35)
        self.assertFalse(card.radio_mode)
        self.assertEqual(card.extra, {"custom_note": "Noël 2026"})

        dumped = card.to_dict()
        self.assertEqual(dumped["custom_note"], "Noël 2026")
        self.assertEqual(dumped["volume"], 35)
        self.assertTrue(dumped["shuffle"])
        self.assertNotIn("media_type", dumped)  # auto omitted for cleanliness

    def test_shorthand_string_entry(self) -> None:
        card = CardMapping.from_raw("04-11", "https://open.spotify.com/track/abc")
        assert card is not None
        self.assertEqual(card.media_id, "https://open.spotify.com/track/abc")
        self.assertEqual(card.alias, "04-11")

    def test_invalid_volume_ignored(self) -> None:
        card = CardMapping.from_raw("04-22", {"media_id": "x", "volume": 150})
        assert card is not None
        self.assertIsNone(card.volume)


if __name__ == "__main__":
    unittest.main()
