"""Async state-machine tests for NFCJukeboxController with lightweight HA stubs."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


def _install_ha_stubs() -> None:
    """Install minimal homeassistant module stubs for offline unit testing."""
    ha = types.ModuleType("homeassistant")
    ha_ce = types.ModuleType("homeassistant.config_entries")
    ha_const = types.ModuleType("homeassistant.const")
    ha_core = types.ModuleType("homeassistant.core")
    ha_exc = types.ModuleType("homeassistant.exceptions")
    ha_helpers = types.ModuleType("homeassistant.helpers")
    ha_dev = types.ModuleType("homeassistant.helpers.device_registry")
    ha_evt = types.ModuleType("homeassistant.helpers.event")

    class ConfigEntry:
        def __init__(self, entry_id: str, title: str, data: dict, options: dict | None = None):
            self.entry_id = entry_id
            self.title = title
            self.data = data
            self.options = options or {}

    class HomeAssistantError(Exception):
        pass

    class Event:
        def __init__(self, data: dict):
            self.data = data

    class DeviceInfo(dict):
        pass

    ha_ce.ConfigEntry = ConfigEntry
    ha_const.STATE_IDLE = "idle"
    ha_const.STATE_PAUSED = "paused"
    ha_const.STATE_PLAYING = "playing"
    ha_const.STATE_UNAVAILABLE = "unavailable"
    ha_const.STATE_UNKNOWN = "unknown"
    ha_core.Event = Event
    ha_core.HomeAssistant = object
    ha_core.callback = lambda fn: fn
    ha_exc.HomeAssistantError = HomeAssistantError
    ha_dev.DeviceInfo = DeviceInfo

    def async_track_state_change_event(hass, entity_ids, action):
        for eid in entity_ids:
            hass._state_callbacks.setdefault(eid, []).append(action)

        def _unsub():
            for eid in entity_ids:
                cbs = hass._state_callbacks.get(eid, [])
                if action in cbs:
                    cbs.remove(action)

        return _unsub

    ha_evt.async_track_state_change_event = async_track_state_change_event

    for name, mod in {
        "homeassistant": ha,
        "homeassistant.config_entries": ha_ce,
        "homeassistant.const": ha_const,
        "homeassistant.core": ha_core,
        "homeassistant.exceptions": ha_exc,
        "homeassistant.helpers": ha_helpers,
        "homeassistant.helpers.device_registry": ha_dev,
        "homeassistant.helpers.event": ha_evt,
    }.items():
        sys.modules[name] = mod


_install_ha_stubs()

PKG_DIR = Path(__file__).resolve().parents[1] / "custom_components" / "nfc_jukebox"
if "nfc_jukebox" not in sys.modules:
    pkg = types.ModuleType("nfc_jukebox")
    pkg.__path__ = [str(PKG_DIR)]
    sys.modules["nfc_jukebox"] = pkg


def _load(name: str):
    full = f"nfc_jukebox.{name}"
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, PKG_DIR / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[full] = mod
    spec.loader.exec_module(mod)
    return mod


_load("const")
mapping_mod = _load("mapping")
jukebox_mod = _load("jukebox")

CardMapping = mapping_mod.CardMapping
NFCJukeboxController = jukebox_mod.NFCJukeboxController
ConfigEntry = sys.modules["homeassistant.config_entries"].ConfigEntry
Event = sys.modules["homeassistant.core"].Event


@dataclass
class FakeState:
    state: str
    attributes: dict = field(default_factory=dict)


class FakeStates:
    def __init__(self, hass: FakeHass) -> None:
        self._hass = hass
        self._store: dict[str, FakeState] = {}

    def get(self, entity_id: str) -> FakeState | None:
        return self._store.get(entity_id)

    async def async_set(self, entity_id: str, state: str, attributes: dict | None = None) -> None:
        old = self._store.get(entity_id)
        new = FakeState(state=state, attributes=attributes or {})
        self._store[entity_id] = new
        for cb in list(self._hass._state_callbacks.get(entity_id, [])):
            res = cb(Event({"entity_id": entity_id, "old_state": old, "new_state": new}))
            if asyncio.iscoroutine(res):
                await res


class FakeServices:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict]] = []

    async def async_call(self, domain: str, service: str, data: dict, blocking: bool = False) -> None:
        self.calls.append((domain, service, dict(data)))


class FakeConfig:
    def path(self, *parts: str) -> str:
        return str(Path("/tmp").joinpath(*parts))


class FakeHass:
    def __init__(self) -> None:
        self._state_callbacks: dict[str, list] = {}
        self.states = FakeStates(self)
        self.services = FakeServices()
        self.config = FakeConfig()

    async def async_add_executor_job(self, func, *args):
        return func(*args)


class TestNFCJukeboxController(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.hass = FakeHass()
        self.entry = ConfigEntry(
            entry_id="entry_aelia",
            title="Jukebox Aélia",
            data={
                "name": "Jukebox Aélia",
                "tag_sensor": "sensor.jukebox_carte_active",
                "media_player": "media_player.sonos_aelia",
                "button_event": "event.jukebox_bouton",
                "spotify_provider": "spotify--aelia123",
                "mapping_file": "nfc_jukebox_mappings.yaml",
            },
        )
        self.initial_mappings = {
            "04-ATLAS": CardMapping(
                alias="Atlas — Will Bates",
                media_id="https://open.spotify.com/track/6e1gMdBlzeaolPx56zHbhF",
                volume=30,
            ),
            "04-MJ": CardMapping(
                alias="Michael Jackson — Les incontournables",
                media_id="https://open.spotify.com/playlist/37i9dQZF1DZ06evO1SVXaM",
                shuffle=True,
            ),
        }
        self.saved_snapshots: list[dict] = []

        self.load_patch = patch.object(
            jukebox_mod, "load_mappings_file", side_effect=lambda _: dict(self.initial_mappings)
        )
        self.save_patch = patch.object(
            jukebox_mod,
            "save_mappings_file",
            side_effect=lambda _, m: self.saved_snapshots.append(dict(m)),
        )
        self.load_patch.start()
        self.save_patch.start()

        await self.hass.states.async_set("sensor.jukebox_carte_active", "none")
        await self.hass.states.async_set("media_player.sonos_aelia", "idle")
        await self.hass.states.async_set("event.jukebox_bouton", "2026-12-07T14:00:00Z", {"event_type": "single"})

        self.ctrl = NFCJukeboxController(self.hass, self.entry)
        await self.ctrl.async_setup()

    async def asyncTearDown(self) -> None:
        await self.ctrl.async_unload()
        self.load_patch.stop()
        self.save_patch.stop()

    async def test_play_pause_and_smart_resume(self) -> None:
        # 1) Insert Atlas card -> sets volume 0.30 and calls music_assistant.play_media
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-ATLAS")
        self.assertEqual(self.ctrl.active_card_label, "Atlas — Will Bates")
        self.assertEqual(
            self.hass.services.calls,
            [
                ("media_player", "volume_set", {"entity_id": "media_player.sonos_aelia", "volume_level": 0.3}),
                (
                    "music_assistant",
                    "play_media",
                    {
                        "entity_id": "media_player.sonos_aelia",
                        "media_id": "spotify--aelia123://track/6e1gMdBlzeaolPx56zHbhF",
                        "media_type": "track",
                        "enqueue": "replace",
                        "shuffle": False,
                    },
                ),
            ],
        )

        # Simulate speaker now playing
        await self.hass.states.async_set("media_player.sonos_aelia", "playing")
        self.hass.services.calls.clear()

        # 2) Remove card -> pauses speaker
        await self.hass.states.async_set("sensor.jukebox_carte_active", "none")
        self.assertEqual(self.ctrl.active_card_label, "none")
        self.assertEqual(
            self.hass.services.calls,
            [("media_player", "media_pause", {"entity_id": "media_player.sonos_aelia"})],
        )

        # Simulate speaker paused
        await self.hass.states.async_set("media_player.sonos_aelia", "paused")
        self.hass.services.calls.clear()

        # 3) Reinsert SAME card while paused -> resumes instead of restarting
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-ATLAS")
        self.assertEqual(
            self.hass.services.calls,
            [("media_player", "media_play", {"entity_id": "media_player.sonos_aelia"})],
        )

    async def test_sendspin_idle_after_pause_still_resumes(self) -> None:
        # Sendspin web player reports "idle" instead of "paused" after media_pause,
        # while keeping media_content_id loaded in the MA queue.
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-ATLAS")
        await self.hass.states.async_set(
            "media_player.sonos_aelia", "playing", {"media_content_id": "library://track/366"}
        )
        await self.hass.states.async_set("sensor.jukebox_carte_active", "none")
        await self.hass.states.async_set(
            "media_player.sonos_aelia", "idle", {"media_content_id": "library://track/366"}
        )
        self.hass.services.calls.clear()

        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-ATLAS")
        self.assertEqual(
            self.hass.services.calls,
            [("media_player", "media_play", {"entity_id": "media_player.sonos_aelia"})],
        )

    async def test_natural_end_of_track_restarts_from_beginning(self) -> None:
        # Track finishes naturally -> idle while card is still present, then card removed & reinserted
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-ATLAS")
        await self.hass.states.async_set(
            "media_player.sonos_aelia", "playing", {"media_content_id": "library://track/366"}
        )
        await self.hass.states.async_set(
            "media_player.sonos_aelia", "idle", {"media_content_id": "library://track/366"}
        )
        await self.hass.states.async_set("sensor.jukebox_carte_active", "none")
        self.hass.services.calls.clear()

        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-ATLAS")
        self.assertEqual(self.hass.services.calls[-1][0:2], ("music_assistant", "play_media"))

    async def test_button_pause_then_remove_and_reinsert_resumes(self) -> None:
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-ATLAS")
        await self.hass.states.async_set(
            "media_player.sonos_aelia", "playing", {"media_content_id": "library://track/366"}
        )
        # User clicks single button to pause, Sendspin drops to idle
        await self.hass.states.async_set(
            "event.jukebox_bouton", "2026-12-07T14:02:00Z", {"event_type": "single"}
        )
        await self.hass.states.async_set(
            "media_player.sonos_aelia", "idle", {"media_content_id": "library://track/366"}
        )
        await self.hass.states.async_set("sensor.jukebox_carte_active", "none")
        self.hass.services.calls.clear()

        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-ATLAS")
        self.assertEqual(
            self.hass.services.calls,
            [("media_player", "media_play", {"entity_id": "media_player.sonos_aelia"})],
        )

    async def test_external_playback_invalidates_resume(self) -> None:
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-ATLAS")
        await self.hass.states.async_set("media_player.sonos_aelia", "playing")
        await self.hass.states.async_set("sensor.jukebox_carte_active", "none")
        await self.hass.states.async_set("media_player.sonos_aelia", "paused")

        # Someone starts Spotify Connect externally with no card inserted, then pauses
        await self.hass.states.async_set("media_player.sonos_aelia", "playing")
        await self.hass.states.async_set("media_player.sonos_aelia", "paused")
        self.hass.services.calls.clear()

        # Reinserting 04-ATLAS must restart it, NOT resume the external track
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-ATLAS")
        self.assertEqual(self.hass.services.calls[-1][0:2], ("music_assistant", "play_media"))

    async def test_transient_unavailable_and_attribute_refresh_do_not_interrupt(self) -> None:
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-MJ")
        await self.hass.states.async_set("media_player.sonos_aelia", "playing")
        self.hass.services.calls.clear()

        # Attribute-only refresh with same UID must not restart track
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-MJ", {"rssi": -50})
        await self.hass.states.async_set("sensor.jukebox_carte_active", "unavailable")
        await self.hass.states.async_set("sensor.jukebox_carte_active", "unknown")
        # Recovering back to the same card after ESP hiccup must not restart either
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-MJ")
        self.assertEqual(self.hass.services.calls, [])

    async def test_shuffle_reset_when_switching_cards(self) -> None:
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-MJ")
        self.assertTrue(self.hass.services.calls[-1][2]["shuffle"])

        self.hass.services.calls.clear()
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-ATLAS")
        self.assertFalse(self.hass.services.calls[-1][2]["shuffle"])

    async def test_physical_button_single_and_double(self) -> None:
        await self.hass.states.async_set(
            "event.jukebox_bouton", "2026-12-07T14:01:00Z", {"event_type": "single"}
        )
        await self.hass.states.async_set(
            "event.jukebox_bouton", "2026-12-07T14:01:05Z", {"event_type": "double"}
        )
        # Same timestamp / unavailable / restored timestamp after ESP reboot must be ignored
        await self.hass.states.async_set(
            "event.jukebox_bouton", "2026-12-07T14:01:05Z", {"event_type": "double"}
        )
        await self.hass.states.async_set("event.jukebox_bouton", "unavailable")
        await self.hass.states.async_set(
            "event.jukebox_bouton", "2026-12-07T14:01:05Z", {"event_type": "double"}
        )
        # Even a different timestamp right out of unavailable (HA state restore) is ignored
        await self.hass.states.async_set("event.jukebox_bouton", "unavailable")
        await self.hass.states.async_set(
            "event.jukebox_bouton", "2026-12-07T14:01:06Z", {"event_type": "single"}
        )
        # Duplicate timestamp after unknown is also ignored
        await self.hass.states.async_set("event.jukebox_bouton", "unknown")
        await self.hass.states.async_set(
            "event.jukebox_bouton", "2026-12-07T14:01:06Z", {"event_type": "single"}
        )
        # Subsequent genuine click after recovery works normally
        await self.hass.states.async_set(
            "event.jukebox_bouton", "2026-12-07T14:02:00Z", {"event_type": "single"}
        )

        self.assertEqual(
            self.hass.services.calls,
            [
                ("media_player", "media_play_pause", {"entity_id": "media_player.sonos_aelia"}),
                ("media_player", "media_next_track", {"entity_id": "media_player.sonos_aelia"}),
                ("media_player", "media_play_pause", {"entity_id": "media_player.sonos_aelia"}),
            ],
        )

    async def test_map_tag_saves_and_plays_immediately_if_present(self) -> None:
        await self.hass.states.async_set("sensor.jukebox_carte_active", "04-NEW")
        self.assertEqual(self.ctrl.form_media_id, "")
        self.assertEqual(self.hass.services.calls, [])

        ok = await self.ctrl.async_map_tag(
            "04-NEW",
            "https://open.spotify.com/album/0oX4SealMgNXrvRDhqqOKg",
            alias="Dangerous — Michael Jackson",
        )
        self.assertTrue(ok)
        self.assertEqual(len(self.saved_snapshots), 1)
        self.assertIn("04-NEW", self.ctrl.mappings)
        self.assertEqual(
            self.hass.services.calls,
            [
                (
                    "music_assistant",
                    "play_media",
                    {
                        "entity_id": "media_player.sonos_aelia",
                        "media_id": "spotify--aelia123://album/0oX4SealMgNXrvRDhqqOKg",
                        "media_type": "album",
                        "enqueue": "replace",
                        "shuffle": False,
                    },
                )
            ],
        )

    async def test_options_override_data(self) -> None:
        entry = ConfigEntry(
            entry_id="entry_opt",
            title="Jukebox",
            data={
                "name": "Jukebox",
                "tag_sensor": "sensor.jukebox_carte_active",
                "media_player": "media_player.old_web",
                "ma_username": "loic",
            },
            options={
                "media_player": "media_player.sonos_era_100",
                "spotify_provider": "spotify--newid",
                "ma_username": "aelia",
            },
        )
        ctrl = NFCJukeboxController(self.hass, entry)
        self.assertEqual(ctrl.media_player, "media_player.sonos_era_100")
        self.assertEqual(ctrl.spotify_provider, "spotify--newid")
        self.assertEqual(ctrl.ma_username, "aelia")

    async def test_global_ma_username_and_per_card_override(self) -> None:
        entry = ConfigEntry(
            entry_id="entry_user",
            title="Jukebox Aelia",
            data={
                "name": "Jukebox Aelia",
                "tag_sensor": "sensor.jukebox_carte_active",
                "media_player": "media_player.sonos_aelia",
                "spotify_provider": "spotify--aelia123",
                "ma_username": " aelia ",
            },
        )
        ctrl = NFCJukeboxController(self.hass, entry)
        ctrl.mappings = {
            "04-ATLAS": CardMapping(
                media_id="https://open.spotify.com/track/6e1gMdBlzeaolPx56zHbhF",
                alias="Atlas",
            ),
            "04-OVERRIDE": CardMapping(
                media_id="https://open.spotify.com/track/3S2R0EVwBSAVMd5UMgKTL0",
                alias="Override",
                username="loic",
            ),
        }
        await ctrl._async_play_card("04-ATLAS", ctrl.mappings["04-ATLAS"])
        self.assertEqual(self.hass.services.calls[-1][2].get("username"), "aelia")

        await ctrl._async_play_card("04-OVERRIDE", ctrl.mappings["04-OVERRIDE"])
        self.assertEqual(self.hass.services.calls[-1][2].get("username"), "loic")

        # Empty/whitespace global ma_username omits username field
        entry_empty = ConfigEntry(
            entry_id="entry_empty_user",
            title="Jukebox",
            data={
                "name": "Jukebox",
                "tag_sensor": "sensor.jukebox_carte_active",
                "media_player": "media_player.sonos_aelia",
                "ma_username": "   ",
            },
        )
        ctrl_empty = NFCJukeboxController(self.hass, entry_empty)
        await ctrl_empty._async_play_card("04-ATLAS", ctrl.mappings["04-ATLAS"])
        self.assertNotIn("username", self.hass.services.calls[-1][2])


if __name__ == "__main__":
    unittest.main()
