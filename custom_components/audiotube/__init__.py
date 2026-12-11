"""AudioTube Home Assistant integration."""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

import voluptuous as vol
import yarl
from homeassistant.components import frontend
from homeassistant.components.http import StaticPathConfig
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.typing import ConfigType

from .api import (
    AudioTubeAudioView,
    AudioTubeIndexView,
    AudioTubePinnedView,
    AudioTubePrefetchView,
    AudioTubePrepareView,
    AudioTubeResolveView,
    AudioTubeSearchView,
    AudioTubeSettingsView,
    AudioTubeSharedPlaylistsView,
    AudioTubeSharedStateView,
    AudioTubeStreamView,
    AudioTubeVersionView,
    AudioTubeWaveformView,
)
from .cache import async_schedule_purge
from .coordinator import AudioTubeCoordinator
from .runtime import YtDlpRuntime

_LOGGER = logging.getLogger(__name__)

DOMAIN = "audiotube"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PANEL_URL_PATH = DOMAIN
PANEL_TITLE = "AudioTube"
PANEL_ICON = "mdi:music-note"

SUPPORT_CLEAR_PLAYLIST = 8192
SUPPORT_MEDIA_ENQUEUE = 2097152

YTDLP_UPDATE_INTERVAL = timedelta(hours=24)

AUDIO_PATH_RE = re.compile(r"^/api/audiotube/(audio|stream)/[A-Za-z0-9_-]{6,15}\.mp3$")
AUDIO_URL_VALID = timedelta(hours=24)


def _sign_audio_url(hass: HomeAssistant, media_url: str) -> str:
    """Speakers fetch audio without a login, so hand them a signed, expiring URL."""
    url = yarl.URL(media_url)
    if not AUDIO_PATH_RE.match(url.path) or "authSig" in url.query:
        return media_url
    signed = async_sign_path(hass, url.path, AUDIO_URL_VALID, use_content_user=True)
    return str(url.join(yarl.URL(signed)))


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up the AudioTube integration."""
    return True


async def async_setup_entry(hass: HomeAssistant, entry) -> bool:
    """Set up AudioTube from a config entry."""
    await _async_register(hass)
    entry.async_on_unload(async_schedule_purge(hass))

    runtime: YtDlpRuntime = hass.data[DOMAIN]["runtime"]
    entry.async_create_background_task(
        hass, runtime.async_prepare(), f"{DOMAIN} install yt-dlp"
    )

    async def _async_update_ytdlp(_now: datetime) -> None:
        await runtime.async_update()

    entry.async_on_unload(
        async_track_time_interval(
            hass, _async_update_ytdlp, YTDLP_UPDATE_INTERVAL, cancel_on_shutdown=True
        )
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry) -> bool:
    """Unload the AudioTube config entry."""
    if coordinator := hass.data.get(DOMAIN, {}).get("coordinator"):
        await coordinator.async_shutdown()
    return True


async def _async_register(hass: HomeAssistant) -> None:
    """Register static assets, HTTP views, the service, and the panel once."""
    data = hass.data.setdefault(DOMAIN, {})
    if data.get("registered"):
        return

    # Not in backups on HA 2026.6+, which excludes <config>/.cache.
    data["runtime"] = YtDlpRuntime(hass, Path(hass.config.path(".cache", DOMAIN, "bin")))

    coordinator = AudioTubeCoordinator(hass)
    await coordinator.async_load()
    data["coordinator"] = coordinator

    frontend_path = Path(__file__).parent / "frontend"
    # index.html is registered as its own no-cache view BEFORE the static
    # path below, so this more specific route wins over the static handler
    # for that one file (see AudioTubeIndexView for why).
    hass.http.register_view(AudioTubeIndexView(frontend_path / "index.html"))
    # Cacheable: every frontend file that changes gets a bumped ?v= query string,
    # so real HTTP caching here is safe and fixes slow repeat loads.
    await hass.http.async_register_static_paths(
        [StaticPathConfig(f"/{DOMAIN}", str(frontend_path), cache_headers=True)]
    )

    hass.http.register_view(AudioTubeSearchView())
    hass.http.register_view(AudioTubeResolveView())
    hass.http.register_view(AudioTubePrepareView())
    hass.http.register_view(AudioTubePrefetchView())
    hass.http.register_view(AudioTubePinnedView())
    hass.http.register_view(AudioTubeAudioView())
    hass.http.register_view(AudioTubeStreamView())
    hass.http.register_view(AudioTubeSettingsView(coordinator))
    hass.http.register_view(AudioTubeWaveformView())
    hass.http.register_view(AudioTubeVersionView(Path(__file__).parent / "manifest.json"))
    hass.http.register_view(AudioTubeSharedStateView(coordinator))
    hass.http.register_view(AudioTubeSharedPlaylistsView(coordinator))

    async def async_play_media(call) -> None:
        entity_ids = call.data["entity_id"]
        if isinstance(entity_ids, str):
            entity_ids = [entity_ids]

        # A group's members are addressed independently (see AppController's
        # `group:<id>` targets): one incompatible/unavailable member must not
        # abort playback on the rest, so each entity's failure is caught and
        # logged instead of propagating.
        errors: list[str] = []
        for entity_id in entity_ids:
            try:
                features = 0
                if (state := hass.states.get(entity_id)) is not None:
                    features = state.attributes.get("supported_features") or 0

                data = {
                    "entity_id": entity_id,
                    "media_content_id": _sign_audio_url(hass, call.data["media_url"]),
                    "media_content_type": "music",
                }
                if features & SUPPORT_MEDIA_ENQUEUE:
                    # Queued playback carries track metadata; handing a speaker a bare
                    # URI makes the Sonos app show "unknown content". AudioTube keeps
                    # its own queue, so the speaker's queue is cleared first.
                    if features & SUPPORT_CLEAR_PLAYLIST:
                        await hass.services.async_call(
                            "media_player", "clear_playlist", {"entity_id": entity_id},
                            blocking=True,
                        )
                    data["enqueue"] = "play"

                await hass.services.async_call(
                    "media_player", "play_media", data, blocking=True
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("AudioTube play_media failed for %s: %s", entity_id, err)
                errors.append(entity_id)

        if len(errors) == len(entity_ids):
            raise HomeAssistantError(
                f"Wiedergabe auf keinem der Lautsprecher möglich: {', '.join(errors)}"
            )

    hass.services.async_register(
        DOMAIN,
        "play_media",
        async_play_media,
        schema=vol.Schema({
            vol.Required("entity_id"): cv.entity_ids,
            vol.Required("media_url"): cv.string,
            vol.Required("title"): cv.string,
            vol.Optional("artist", default=""): cv.string,
        }),
    )

    frontend.async_register_built_in_panel(
        hass,
        component_name="iframe",
        sidebar_title=PANEL_TITLE,
        sidebar_icon=PANEL_ICON,
        frontend_url_path=PANEL_URL_PATH,
        config={"url": f"/{DOMAIN}/index.html"},
        require_admin=False,
    )

    data["registered"] = True
    _LOGGER.info("AudioTube panel registered at /%s", PANEL_URL_PATH)
