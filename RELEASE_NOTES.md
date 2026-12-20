# Release Notes

## 0.7.1 - 2026-12-20

- Fixed Home Assistant banning the IP address (`ip_bans.yaml`) when the Companion App returns from the background with an expired login: AudioTube now waits for Home Assistant's own connection, sends only one request until a login is confirmed, and never reuses a rejected login. If the login stays invalid, AudioTube pauses its requests for 60 seconds instead of retrying.
- Speaker status and playback commands now use Home Assistant's existing connection instead of polling `/api/states` every second.
- Background refreshes pause while AudioTube is not visible.
- Faster start in **Stream** mode: ffmpeg reads the audio directly instead of starting yt-dlp a second time. If that fails, the previous method is used.
- Stream mode no longer keeps asking for a waveform that can't exist.

## 0.7.0 - 2026-12-11

- New **Stream** mode, switched on in **Settings → Playback**: instead of downloading a whole track first, AudioTube only looks up the audio on YouTube and Home Assistant converts it to MP3 while the speaker plays. Playback starts within seconds, and nothing is stored. Seeking is not possible in this mode.
- **Download** stays the default and works as before. Tracks already downloaded play from storage in both modes.
- The setting applies to all users and to automatic track changes in the shared queue.

## 0.6.1 - 2026-12-11

- Fixed search and playback failing on some systems with `yt-dlp exit 127`: AudioTube now uses `yt-dlp`'s platform-independent release, run by Home Assistant's own Python, instead of the self-extracting binary. The first download shrinks from about 45 MB to about 6 MB.
- yt-dlp errors in the log now include yt-dlp's own message.

## 0.6.0 - 2026-12-11

- Fixed new videos not loading while cached ones still played: AudioTube now ships its own standalone `yt-dlp` with QuickJS-NG, the JavaScript runtime YouTube requires, instead of the outdated `yt-dlp` package inside Home Assistant.
- `yt-dlp` updates itself every 24 hours and whenever the integration is reloaded.
- Works on every installation type (OS, Container, Supervised, Core) on x86_64 and aarch64. The first start downloads about 45 MB from GitHub, with verified checksums.
- Ready for the Home Assistant Marketplace (2026.11+) and HACS: categories, connectivity, code owner, single config entry, and hassfest/HACS validation on GitHub.
- Gave the first search more time, since it waits for the one-time download.
- Secured the audio endpoint: it now needs a login, and speakers and the browser get signed URLs that expire after 24 hours. Before, anyone who could reach Home Assistant could trigger downloads through it.

## 0.5.0 - 2026-09-25

- Moved queue ownership and auto-advance into the Home Assistant backend.
- Kept playback running while no AudioTube browser or Companion App is connected.
- Made the queue global so every Home Assistant user sees and edits the same list.
- Added private and shared playlist visibility when creating a playlist.
- Kept private playlists scoped to their Home Assistant user account.
- Made shared playlists visible and editable for every authenticated Home Assistant user.
- Persisted the shared queue, playback session, and shared playlists across Home Assistant restarts.