"""yt-dlp powered search, resolution, and audio download for AudioTube.

Runs entirely inside the Home Assistant integration process, so no
separate proxy service is required.
"""
from __future__ import annotations

import array
import asyncio
import json
import logging
import os
import subprocess
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant

from .runtime import YtDlpRuntime

_LOGGER = logging.getLogger(__name__)

_AUDIO_SUFFIXES = {".mp3", ".m4a", ".webm", ".opus", ".ogg", ".aac"}

_download_locks: dict[str, asyncio.Lock] = {}
_stream_locks: dict[str, asyncio.Lock] = {}

# YouTube's audio URLs expire after about 6 hours.
STREAM_INFO_MAX_AGE = 3 * 3600
STREAM_CHUNK = 64 * 1024


def _runtime(hass: HomeAssistant) -> YtDlpRuntime:
    return hass.data["audiotube"]["runtime"]


def _thumbnail_url(video_id: str) -> str:
    return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"


def _entry_to_result(entry: dict[str, Any] | None) -> dict[str, Any] | None:
    if not entry:
        return None
    video_id = entry.get("id")
    if not video_id:
        return None
    return {
        "type": "track",
        "id": video_id,
        "title": entry.get("title") or "Unbekannter Titel",
        "artist": entry.get("channel") or entry.get("uploader") or "Unbekannter Kanal",
        "durationSec": round(entry.get("duration") or 0),
        "trackCount": 0,
        "thumbnailUrl": _thumbnail_url(video_id),
        "videoUrl": f"https://www.youtube.com/watch?v={video_id}",
    }


async def _async_info(hass: HomeAssistant, url: str, timeout: float) -> dict[str, Any]:
    out = await _runtime(hass).async_run(
        "--flat-playlist", "--dump-single-json", "--", url, timeout=timeout
    )
    return json.loads(out)


async def async_search(
    hass: HomeAssistant, query: str, limit: int = 25
) -> list[dict[str, Any]]:
    """Search YouTube for audio tracks and return them as SearchResult dicts."""
    query = (query or "").strip()
    if not query:
        return []
    _LOGGER.debug("Searching yt-dlp for query=%r limit=%d", query, limit)
    info = await _async_info(hass, f"ytsearch{limit}:{query}", timeout=90)

    results = []
    for entry in info.get("entries") or []:
        if result := _entry_to_result(entry):
            results.append(result)
    _LOGGER.debug("yt-dlp search for %r returned %d result(s)", query, len(results))
    return results


async def async_resolve(hass: HomeAssistant, url: str) -> list[dict[str, Any]]:
    """Resolve a YouTube video or playlist URL to one or more SearchResult dicts."""
    url = (url or "").strip()
    if not url:
        return []
    info = await _async_info(hass, url, timeout=120)

    if info.get("_type") == "playlist":
        results = []
        for entry in info.get("entries") or []:
            if result := _entry_to_result(entry):
                results.append(result)
        return results

    result = _entry_to_result(info)
    return [result] if result else []


def _find_audio_file(directory: Path, video_id: str) -> Path | None:
    """Return the cached audio file, ignoring leftover thumbnail images.

    Files are named "Title [video_id].ext" (see _async_download), so
    look for the "[video_id]" marker anywhere in the filename rather than
    requiring it as a strict prefix.
    """
    if not directory.is_dir():
        return None
    marker = f"[{video_id}]"
    for candidate in directory.iterdir():
        if (
            candidate.is_file()
            and candidate.suffix.lower() in _AUDIO_SUFFIXES
            and candidate.stat().st_size > 0
            and marker in candidate.stem
        ):
            return candidate
    return None


async def _async_download(hass: HomeAssistant, directory: Path, video_id: str) -> Path:
    await hass.async_add_executor_job(
        lambda: directory.mkdir(parents=True, exist_ok=True)
    )
    if cached := await hass.async_add_executor_job(_find_audio_file, directory, video_id):
        _LOGGER.debug("Using cached audio file for %s: %s", video_id, cached.name)
        return cached

    _LOGGER.debug("Downloading audio for video_id=%r", video_id)
    await _runtime(hass).async_run(
        "--format", "bestaudio/best",
        # MP3 has the broadest Sonos S1 compatibility.
        "--extract-audio", "--audio-format", "mp3",
        # Speakers read title, artist and cover art from the file's own tags.
        "--embed-metadata", "--embed-thumbnail",
        "--no-playlist", "--no-progress", "--quiet",
        # Human-readable filename (shows up in HA's Media browser); the video
        # ID stays embedded in brackets so _find_audio_file can still locate it.
        "--output", str(directory / "%(title)s [%(id)s].%(ext)s"),
        "--", f"https://www.youtube.com/watch?v={video_id}",
        timeout=900,
    )

    if downloaded := await hass.async_add_executor_job(_find_audio_file, directory, video_id):
        _LOGGER.debug("Downloaded audio for %s: %s", video_id, downloaded.name)
        return downloaded
    raise FileNotFoundError(f"Audio file for {video_id} was not created")


async def async_ensure_audio_file(
    hass: HomeAssistant, directory: Path, video_id: str
) -> Path:
    """Return the cached audio-only file for a video, downloading it if needed."""
    lock = _download_locks.setdefault(video_id, asyncio.Lock())
    async with lock:
        try:
            return await _async_download(hass, directory, video_id)
        finally:
            _download_locks.pop(video_id, None)


def _stream_info_path(hass: HomeAssistant, video_id: str) -> Path:
    return Path(hass.config.path(".cache", "audiotube", "stream", f"{video_id}.info.json"))


def _fresh(path: Path) -> bool:
    return path.is_file() and time.time() - path.stat().st_mtime < STREAM_INFO_MAX_AGE


async def async_prepare_stream(
    hass: HomeAssistant, video_id: str, *, refresh: bool = False
) -> Path:
    """Resolve a video's audio URL without downloading the audio (stream mode)."""
    path = _stream_info_path(hass, video_id)
    lock = _stream_locks.setdefault(video_id, asyncio.Lock())
    async with lock:
        try:
            if not refresh and await hass.async_add_executor_job(_fresh, path):
                return path
            info = await _runtime(hass).async_run(
                "--dump-json", "--no-playlist", "--format", "bestaudio/best",
                "--", f"https://www.youtube.com/watch?v={video_id}",
                timeout=120,
            )

            def write() -> None:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(info, encoding="utf-8")

            await hass.async_add_executor_job(write)
            return path
        finally:
            _stream_locks.pop(video_id, None)


async def async_stream_audio(
    hass: HomeAssistant, video_id: str, write: Callable[[bytes], Awaitable[None]]
) -> None:
    """Stream a video's audio as MP3 while yt-dlp fetches it, without a cache file."""
    started = time.monotonic()
    for attempt in range(2):
        info = await async_prepare_stream(hass, video_id, refresh=attempt > 0)
        _LOGGER.debug("Stream %s resolved after %.1fs", video_id, time.monotonic() - started)
        # ffmpeg reading the resolved URL itself skips a second yt-dlp start-up.
        source = await hass.async_add_executor_job(_direct_source, info)
        if source and await _async_direct_mp3(*source, write):
            return
        if await _async_pipe_mp3(hass, info, write):
            return
        _LOGGER.debug("Stream for %s produced no audio, resolving again", video_id)
    raise FileNotFoundError(f"Audio stream for {video_id} could not be opened")


_FFMPEG_MP3_OUT = (
    "-vn",
    # MP3 has the broadest Sonos S1 compatibility.
    "-c:a", "libmp3lame", "-b:a", "192k", "-f", "mp3", "pipe:1",
)


def _direct_source(info: Path) -> tuple[str, dict[str, str]] | None:
    """Return the audio URL and headers yt-dlp resolved, if ffmpeg can read it directly."""
    try:
        data = json.loads(info.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    url = data.get("url")
    if (
        not isinstance(url, str)
        or not url.startswith("https://")
        or data.get("protocol") not in (None, "http", "https")
    ):
        return None
    headers = {
        str(key): str(value)
        for key, value in (data.get("http_headers") or {}).items()
        if not any(c in f"{key}{value}" for c in "\r\n")
    }
    return url, headers


async def _async_forward(
    ffmpeg: asyncio.subprocess.Process, write: Callable[[bytes], Awaitable[None]]
) -> bool:
    """Pass ffmpeg's MP3 output on; False if nothing came out."""
    sent = False
    try:
        while chunk := await ffmpeg.stdout.read(STREAM_CHUNK):
            await write(chunk)
            sent = True
    finally:
        if ffmpeg.returncode is None:
            ffmpeg.kill()
        await ffmpeg.wait()
    return sent


async def _async_direct_mp3(
    url: str, headers: dict[str, str], write: Callable[[bytes], Awaitable[None]]
) -> bool:
    """Let ffmpeg fetch the resolved audio URL itself and convert it to MP3."""
    header_args = (
        ("-headers", "".join(f"{key}: {value}\r\n" for key, value in headers.items()))
        if headers
        else ()
    )
    ffmpeg = await asyncio.create_subprocess_exec(
        "ffmpeg", "-v", "error",
        "-protocol_whitelist", "https,tls,tcp",
        "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "5",
        *header_args,
        "-i", url, *_FFMPEG_MP3_OUT,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    sent = await _async_forward(ffmpeg, write)
    if not sent:
        _LOGGER.debug("Direct stream produced no audio (ffmpeg exit %s)", ffmpeg.returncode)
    return sent


async def _async_pipe_mp3(
    hass: HomeAssistant, info: Path, write: Callable[[bytes], Awaitable[None]]
) -> bool:
    """Pipe yt-dlp into ffmpeg and pass the MP3 on; False if nothing came out."""
    read_fd, write_fd = os.pipe()
    ytdlp = ffmpeg = None
    try:
        ytdlp = await _runtime(hass).async_start(
            "--load-info-json", str(info), "--format", "bestaudio/best",
            "--quiet", "--no-progress", "--output", "-",
            stdout=write_fd,
        )
        ffmpeg = await asyncio.create_subprocess_exec(
            "ffmpeg", "-v", "error", "-i", "pipe:0", *_FFMPEG_MP3_OUT,
            stdin=read_fd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    finally:
        os.close(read_fd)
        os.close(write_fd)

    sent = False
    try:
        sent = await _async_forward(ffmpeg, write)
    finally:
        if ytdlp:
            if ytdlp.returncode is None:
                ytdlp.kill()
            _, stderr = await ytdlp.communicate()
            if not sent and stderr:
                _LOGGER.warning("AudioTube stream: %s", stderr.decode(errors="replace").strip()[-300:])
    return sent


async def async_get_cached_audio_file(
    hass: HomeAssistant, directory: Path, video_id: str
) -> Path | None:
    """Return the audio file only if it's already cached, without downloading.

    Used by the waveform endpoint so it never competes with (or piggybacks a
    second concurrent yt-dlp invocation onto) the actual playback-critical
    download kicked off by /api/audiotube/prepare — waveform generation is a
    nice-to-have and must never add latency to "the track actually starts
    playing".
    """
    return await hass.async_add_executor_job(_find_audio_file, directory, video_id)


def _waveform_cache_path(directory: Path, video_id: str) -> Path:
    return directory / f"{video_id}.waveform.json"


def _generate_waveform_sync(directory: Path, video_id: str, bars: int) -> list[float]:
    """Decode the cached audio file with ffmpeg and bucket it into peak values.

    Real amplitude analysis (not a fake/random pattern), cached as a small JSON
    sidecar file so it's only computed once per track. Decodes to low-sample-rate
    mono 16-bit PCM (ffmpeg is already a hard dependency via yt-dlp's own
    FFmpegExtractAudio postprocessor, so no extra runtime dependency here) and
    takes the peak absolute sample per bucket, normalized to 0..1.
    """
    cache_path = _waveform_cache_path(directory, video_id)
    if cache_path.is_file():
        try:
            return json.loads(cache_path.read_text("utf-8"))
        except (json.JSONDecodeError, OSError):
            _LOGGER.debug("Waveform cache for %s was unreadable, regenerating", video_id)

    audio_path = _find_audio_file(directory, video_id)
    if not audio_path:
        raise FileNotFoundError(f"Audio file for {video_id} is not cached yet")

    sample_rate = 4000
    proc = subprocess.run(
        [
            "ffmpeg", "-v", "error", "-i", str(audio_path),
            "-ac", "1", "-ar", str(sample_rate), "-f", "s16le", "-",
        ],
        capture_output=True,
        check=True,
    )

    samples = array.array("h")
    usable_len = len(proc.stdout) - (len(proc.stdout) % samples.itemsize)
    samples.frombytes(proc.stdout[:usable_len])

    sample_count = len(samples)
    peaks: list[float] = []
    if sample_count == 0:
        peaks = [0.0] * bars
    else:
        bucket_size = max(1, sample_count // bars)
        for i in range(bars):
            start = i * bucket_size
            end = sample_count if i == bars - 1 else min(sample_count, start + bucket_size)
            chunk = samples[start:end] or samples[start:start + 1]
            peak = max(abs(s) for s in chunk) / 32768
            peaks.append(round(peak, 4))

    cache_path.write_text(json.dumps(peaks), encoding="utf-8")
    return peaks


async def async_ensure_waveform(
    hass: HomeAssistant, directory: Path, video_id: str, bars: int = 100
) -> list[float]:
    """Return cached (or freshly generated) waveform peak data for a track."""
    return await hass.async_add_executor_job(
        _generate_waveform_sync, directory, video_id, bars
    )
