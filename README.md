<div align="center">

# 🎵 AudioTube

### *your music, your speakers*

A modern, lightweight **YouTube-audio player** built as a native **Home Assistant
integration**, installed from the Home Assistant Marketplace or HACS. AudioTube runs **100% inside Home
Assistant** — no cloud, no subscriptions, no separate proxy service. Search,
queue, favorites, playlists and playback all live in your own Home Assistant
instance, streaming straight to your `media_player` entities (Sonos and more).

[![HACS Custom Repository](https://img.shields.io/badge/HACS-Custom-41BDF5.svg?logo=home-assistant&logoColor=white)](https://hacs.xyz/)
&nbsp;
![Version](https://img.shields.io/badge/version-0.7.0-success.svg)
&nbsp;
![Local & private](https://img.shields.io/badge/100%25-local%20%26%20private-success.svg)

<br>

<!-- ha-marketplace:exclude-start -->
**One-click install — add the repository to the Marketplace or HACS:**

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=LuMeX88&repository=AudioTube&category=integration)
<!-- ha-marketplace:exclude-end -->

<br>

If AudioTube makes your life easier, you can support its development:

<a href="https://www.buymeacoffee.com/LuMeX88" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy me a coffee" height="50"></a>

</div>

---

## ⚠️ Prerequisites

| Requirement | Notes |
|---|---|
| **Home Assistant 2024.7 or newer** | Any installation type: OS, Container, Supervised, or Core. |
| **64-bit Linux (x86_64 or aarch64)** | Covers every current Home Assistant system, including Raspberry Pi 4/5 and VMs. |
| **Marketplace or HACS** | The Marketplace is built into Home Assistant 2026.11 and newer. On older versions, use HACS. |
| **Internet access to GitHub on first start** | AudioTube downloads `yt-dlp` and QuickJS (about 6 MB) once, then keeps `yt-dlp` up to date. |
| **`ffmpeg` on the Home Assistant host** | Already included in Home Assistant OS, Supervised, and the official Docker images. |
| **One or more `media_player` entities** | Sonos, or anything else that supports `media_player.play_media`. |

---

## 🤔 Why AudioTube?

Most YouTube-to-speaker setups need a separate proxy container, an API key, or
a subscription. AudioTube doesn't. Everything — the sidebar frontend, the
search, and the audio resolution (via `yt-dlp`) — runs inside Home Assistant
itself and is served from the same host and port Home Assistant already uses.
Speakers fetch audio directly from there — no extra host or port to open up.

---

## ✨ Features

- **🔍 Search** – Find tracks and playlists on YouTube, or paste a URL directly.
- **📃 Shared queue** – Every Home Assistant user sees and edits the same queue.
  Playback and auto-advance run in the integration backend, so the queue keeps
  playing after every browser, website, or Companion App has been closed.
  Queued tracks are downloaded ahead of time so the next track starts instantly.
- **⚡ Download or stream** – One switch in the settings: download each track
  first (seekable, instant replays), or stream it so playback starts within
  seconds without storing anything.
- **❤️ Favorites & 📁 Private/shared playlists** – Favorites and private playlists
  sync across every device logged into the same Home Assistant account. A playlist
  can also be shared so every Home Assistant user can see, edit, queue, and play it.
  Playlist tracks are kept on disk permanently, so saved playlists start instantly.
- **🔊 Speaker groups** – Combine several `media_player` entities into a group
  (a speaker can belong to more than one group) and pick the group as a single
  playback target — every member gets the same play/pause/volume commands.
- **🎚️ Vertical volume popover** – A "+"/"−" stepper and a draggable vertical
  slider, matching the app's dark player bar.
- **🌊 Real waveform progress bar** – The progress bar shows the track's actual
  analyzed amplitude (via `ffmpeg`), with the played portion colored
  differently from what's still ahead (for downloaded tracks).
- **🎨 6 themes** – Light, Dark, System, OLED Black, Sepia and High Contrast.
- **💾 Backup & Restore** – Export favorites & playlists to a YAML file and
  import them again.
- **🌍 Multilingual** – German & English.
- **🔐 Home Assistant sidebar panel** – Opens straight from the HA sidebar;
  authentication handled by Home Assistant itself.

---

<!-- ha-marketplace:exclude-start -->
## 🚀 Installation

### Option A — one-click (recommended)

Click the button below to open Home Assistant and add the AudioTube repository
to the Marketplace (or HACS), then install it from there:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=LuMeX88&repository=AudioTube&category=integration)

### Option B — custom repository link

1. Open **Settings → Marketplace** (Home Assistant 2026.11+) or **HACS → Integrations**, and select the three-dot menu.
2. Choose **Custom repositories**.
3. Add `https://github.com/LuMeX88/AudioTube` with category **Integration**.
4. Install **AudioTube** and restart Home Assistant when asked.
5. In Home Assistant, open **Settings → Devices & services → Add integration**,
   then choose **AudioTube**.

### Option C — by hand

Copy `custom_components/audiotube` into the `custom_components` folder of your
Home Assistant configuration, restart, and add the integration as in step 5.

No configuration is required. The AudioTube sidebar entry appears immediately after setup.
<!-- ha-marketplace:exclude-end -->

---

## 🔊 How Playback Works

AudioTube gets audio-only tracks from YouTube and serves them as MP3 from Home
Assistant's own web server — either from a downloaded file or as a live stream
(see below). Speakers such as Sonos fetch the audio from the same host and port
Home Assistant is already reachable on, through signed links that expire after
24 hours — no separate proxy host or port to open up.

Tracks in your **queue are prefetched** in the background as soon as they're
queued, so playback starts without waiting on a download. In stream mode,
prefetching only looks the tracks up.

### Download or stream

In **Settings → Playback**, a switch chooses how tracks reach your speakers
(for all users):

| Mode | How it works | Good for |
|---|---|---|
| **Download** (default) | The whole track is downloaded and converted to MP3 first, then played from Home Assistant. | Seeking, replays that start instantly, the Media browser, waveforms. |
| **Stream** | AudioTube only looks up the audio on YouTube (a few seconds), then Home Assistant converts it to MP3 on the fly while the speaker plays. Nothing is stored. | Fast starts, slow systems such as a Raspberry Pi. Seeking is not possible. |

Tracks that were already downloaded keep playing from storage in both modes.

Cached audio files (and their analyzed waveform data) are automatically deleted
after **21 days** — except tracks that are saved in a **playlist**, which are
pinned and kept indefinitely.

### Always-current yt-dlp

YouTube changes often, and an outdated `yt-dlp` is the usual reason why new
videos stop loading while cached ones still play. So AudioTube brings its own:
on first start it downloads `yt-dlp`'s platform-independent release, which runs
on Home Assistant's own Python, and
[QuickJS-NG](https://github.com/quickjs-ng/quickjs), the JavaScript runtime
YouTube now requires, into `<config>/.cache/audiotube/bin`, and checks their
SHA-256 checksums. `yt-dlp` then updates itself every 24 hours and whenever the
integration is reloaded — no AudioTube or Home Assistant update needed.

---

## 🛠️ Tech Stack

| Layer | Technology |
|---|---|
| Frontend | Vanilla JS (ES modules, no bundler/build step) + CSS custom properties |
| Backend | Home Assistant custom integration (Python), served through HA's own HTTP layer |
| Audio resolution | `yt-dlp` (run by Home Assistant's Python) with QuickJS-NG, auto-updated daily |
| Waveform analysis | `ffmpeg` (raw PCM decode) + pure-Python bucketing |
| Sync | Home Assistant's per-user `frontend/set_user_data` websocket API |
| Auth | Home Assistant (via the embedded sidebar panel) |

---

## ✅ Tested environments

AudioTube's interface is actively tested on:

- **Google Chrome** (desktop)
- **Microsoft Edge** (desktop)
- **Home Assistant Companion app** (Android)

Other modern browsers are expected to work but are not regularly tested.

---

## ☕ Support

AudioTube is free and open-source. If it makes your setup better, consider
buying me a coffee — it genuinely helps and is hugely appreciated. 🙏

<a href="https://www.buymeacoffee.com/LuMeX88" target="_blank"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-yellow.png" alt="Buy me a coffee" height="60"></a>

---

## 🧭 Philosophy

> your music. your speakers. your data.

AudioTube is built on the belief that a simple YouTube-to-speaker bridge
shouldn't need a cloud account. No accounts, no sync servers, no telemetry —
everything runs on your own Home Assistant instance.

---

## 🩺 Troubleshooting

- If AudioTube cannot search or play audio, check **Settings → System → Logs** for errors from `custom_components.audiotube`.
- If new videos stop loading while cached ones still play, reload the AudioTube integration in **Settings → Devices & services**. That updates `yt-dlp` right away.
- If the logs say AudioTube could not install `yt-dlp`, make sure Home Assistant can reach `github.com`, then reload the integration.
- If a speaker fails to play, confirm it can reach the Home Assistant host on its usual port and that the selected entity supports `media_player.play_media`.
- If a track takes long to start, switch to **Stream** in **Settings → Playback**. If a speaker doesn't play streamed tracks, switch back to **Download**.
- If the sidebar panel is missing after installation, restart Home Assistant and add the AudioTube integration through **Settings → Devices & services**.
- If audio resolution fails, confirm `ffmpeg` is installed and on `PATH` on the Home Assistant host.
- For detailed diagnostics, enable debug logging by adding this to `configuration.yaml` and restarting:

  ```yaml
  logger:
    default: warning
    logs:
      custom_components.audiotube: debug
  ```

  This also logs yt-dlp's error messages (for example bot checks or region blocks), and the browser console shows matching `[AudioTube]`-prefixed request/response details for the search and resolve calls.

---

## 📁 Repository Layout

```text
custom_components/audiotube/  HACS custom integration, backend, and bundled frontend
```

---

## 📜 Legal Disclaimer

### Deutsch

> **Wichtiger Hinweis & Rechtlicher Haftungsausschluss (Disclaimer)**
>
> **1. Speicherung & Funktionsweise:**
>
> Diese Anwendung lädt Mediendateien (inkl. MP3-Audiodateien) direkt und lokal auf das Endgerät des Nutzers herunter. Es werden keine Inhalte auf externen Servern des Entwicklers gespeichert, gehostet oder bereitgestellt.
>
> **2. Akzeptanz der Bedingungen (Nutzung, Cloning, Contributing):**
>
> Durch das Verwenden, Herunterladen, Klonen (*cloning*), Verzweigen (*forking*), Kompilieren, Ausführen oder Beitragen (*contributing*) zu diesem Repository und dem Quellcode erklärt sich der Nutzer bzw. Mitwirkende ausdrücklich mit diesen Bestimmungen und dem vollständigen Haftungsausschluss des Entwicklers einverstanden.
>
> **3. Eigenverantwortung der Nutzer:**
>
> Die gesamte Nutzung der Software erfolgt auf eigene Verantwortung. Jeder Nutzer und Mitwirkende ist selbst und vollumfänglich dafür verantwortlich, sicherzustellen, dass das Herunterladen, Speichern und Nutzen der jeweiligen Inhalte den in seinem jeweiligen Land geltenden Gesetzen, Urheberrechtsbestimmungen sowie den Nutzungsbedingungen der Quellplattformen entspricht.
>
> **4. Vollständiger Haftungsausschluss:**
>
> Der Entwickler übernimmt keinerlei Haftung, Gewährleistung oder Verantwortung für die Nutzung, Funktion oder Folgen dieser Software. Jegliche rechtliche Haftung für Urheberrechtsverletzungen, unbefugtes Herunterladen, Datenverluste oder sonstige Gesetzesverstöße, die durch den Einsatz oder die Weiterentwicklung dieser Anwendung entstehen, wird hiermit ausdrücklich und vollumfänglich ausgeschlossen.

### English

> **Important Notice & Legal Disclaimer**
>
> **1. Local Storage:**
>
> This application downloads media files (including MP3 audio) directly and locally to the user's device. No content is stored, hosted, or distributed on servers managed by the developer.
>
> **2. Acceptance of Terms (Usage, Cloning, Contributing):**
>
> By using, downloading, cloning, forking, compiling, running, or contributing to this repository and software, you explicitly acknowledge and agree to this full legal disclaimer and the complete exclusion of developer liability.
>
> **3. User Responsibility:**
>
> Use of this software is entirely at your own risk. Each user and contributor is solely responsible for ensuring that downloading, storing, and using any content complies with local laws, copyright regulations, and the terms of service of the respective source platforms in their jurisdiction.
>
> **4. Complete Limitation of Liability:**
>
> The developer assumes no liability, warranty, or responsibility for the use, operation, or consequences of this software. Any legal liability regarding copyright infringement, unauthorized downloads, or other statutory violations arising from the use, cloning, or contribution to this application is expressly disclaimed in full.

