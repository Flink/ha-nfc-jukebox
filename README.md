# NFC Jukebox for Home Assistant & Music Assistant

Turn any ESPHome NFC/RFID reader (e.g. M5Stack Atom Lite + Unit RFID 2) and a Music Assistant speaker into a physical card-based jukebox.

## Features

- **Card in = Play, Card out = Pause**: automatically pauses playback when the card is removed and resumes where it left off if the same card is reinserted (restarts cleanly if playback ended or external media played in between).
- **Automatic Spotify URL & multi-account handling**: paste any `https://open.spotify.com/...` URL (track, album, playlist, artist, show, episode). Media type is auto-detected, and if a Music Assistant Spotify provider instance (e.g. `spotify--a1b2c3d4`) is configured, all Spotify URLs are transparently routed through that account.
- **UI card mapping + YAML file**: place a card on the reader, paste the URL + alias + optional shuffle/volume in Home Assistant, and press **Map scanned tag** — saved atomically to `/config/nfc_jukebox_mappings.yaml` (also batch-editable by hand and hot-reloadable without restarting HA).
- **Physical button support**: optional ESPHome `event` entity (`single` = play/pause, `double` = next track).
- **Per-card properties**: `alias`, `media_type`, `shuffle`, `volume`, `enqueue` (defaults to `replace`), `radio_mode`, `spotify_provider`, `start_item`, `username`.

<!-- ha-marketplace:exclude-start -->
## Installation (Home Assistant 2026.11+ Marketplace)

1. Open **Settings → Marketplace** in Home Assistant.
2. Add this repository URL as a custom repository (type **Integration**).
3. Click **Install** — the setup flow opens immediately without restarting Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Example `nfc_jukebox_mappings.yaml`

```yaml
"04-59-E6-9C-E7-2A-81":
  alias: "Atlas — Will Bates"
  media_id: "https://open.spotify.com/track/6e1gMdBlzeaolPx56zHbhF"

"04-D2-34-9F-E8-2A-81":
  alias: "Dangerous — Michael Jackson"
  media_id: "https://open.spotify.com/album/0oX4SealMgNXrvRDhqqOKg"

"04-AA-BB-CC-DD-EE-81":
  alias: "Michael Jackson — Les incontournables"
  media_id: "https://open.spotify.com/playlist/37i9dQZF1DZ06evO1SVXaM"
  shuffle: true
  volume: 35
```
