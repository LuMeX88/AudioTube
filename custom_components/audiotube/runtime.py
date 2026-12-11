"""Download, update and run yt-dlp, with QuickJS as the JavaScript runtime YouTube needs.

yt-dlp's platform-independent release runs on Home Assistant's own Python, so
AudioTube works on every installation type and gets yt-dlp updates without a
Home Assistant update.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import platform
import sys
from pathlib import Path

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

_LOGGER = logging.getLogger(__name__)

YTDLP_URL = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/"
YTDLP_ASSET = "yt-dlp"  # zipapp, runs on any Python 3.10+
QJS_URL = "https://github.com/quickjs-ng/quickjs/releases/download/v0.18.0/"
QJS_SHA256 = {
    "x86_64": "85ded23b9fabe8c1644fc40a8d2bbdd71157affcbd807359c618cc717ee24d7d",
    "aarch64": "2c005c7171424a598d31c53c8dc4a0ae2e4958eb6fbb37908c885a307c78187c",
}
ARCHES = {"x86_64": "x86_64", "amd64": "x86_64", "aarch64": "aarch64", "arm64": "aarch64"}
DOWNLOAD_TIMEOUT = aiohttp.ClientTimeout(total=900)


class YtDlpError(Exception):
    """yt-dlp could not be installed or failed."""


class YtDlpRuntime:
    """The yt-dlp and QuickJS binaries."""

    def __init__(self, hass: HomeAssistant, directory: Path) -> None:
        """Initialize."""
        self._hass = hass
        self._dir = directory
        self._ytdlp = directory / "yt-dlp.pyz"
        self._qjs = directory / "qjs"
        self._lock = asyncio.Lock()

    async def async_prepare(self) -> None:
        """Install the binaries, or update yt-dlp when they are already there."""
        try:
            if await self._hass.async_add_executor_job(self._installed):
                await self.async_update()
            else:
                await self.async_ensure()
            _LOGGER.info("AudioTube uses yt-dlp %s", await self.async_version())
        except (YtDlpError, aiohttp.ClientError, OSError, TimeoutError) as err:
            _LOGGER.error("AudioTube could not install yt-dlp: %s", err)

    async def async_update(self) -> None:
        """Update yt-dlp, since YouTube changes often break older versions."""
        try:
            out = await self.async_run("-U", timeout=600)
            _LOGGER.debug("yt-dlp update: %s", out.strip().splitlines()[-1:])
        except YtDlpError as err:
            _LOGGER.warning("AudioTube could not update yt-dlp: %s", err)

    async def async_version(self) -> str:
        """Return the installed yt-dlp version."""
        return (await self.async_run("--version", timeout=60)).strip()

    async def async_ensure(self) -> None:
        """Download the binaries that are missing."""
        async with self._lock:
            if await self._hass.async_add_executor_job(self._installed):
                return
            if sys.platform != "linux" or not (
                arch := ARCHES.get(platform.machine().lower())
            ):
                raise YtDlpError(
                    f"AudioTube does not support {sys.platform}/{platform.machine()}"
                )

            def prepare_dir() -> None:
                self._dir.mkdir(parents=True, exist_ok=True)
                # Self-extracting binary of AudioTube 0.6.0, which failed on some systems.
                (self._dir / "yt-dlp").unlink(missing_ok=True)

            await self._hass.async_add_executor_job(prepare_dir)
            if not await self._hass.async_add_executor_job(self._qjs.is_file):
                await self._async_download(
                    f"{QJS_URL}qjs-linux-{arch}", self._qjs, QJS_SHA256[arch]
                )
            sums = (await self._async_fetch(f"{YTDLP_URL}SHA2-256SUMS")).decode()
            expected = next(
                (p[0] for p in map(str.split, sums.splitlines()) if p[1:] == [YTDLP_ASSET]),
                None,
            )
            if expected is None:
                raise YtDlpError(f"No checksum published for {YTDLP_ASSET}")
            await self._async_download(f"{YTDLP_URL}{YTDLP_ASSET}", self._ytdlp, expected)

    async def async_run(self, *args: str, timeout: float) -> str:
        """Run yt-dlp and return its output."""
        await self.async_ensure()
        proc = await asyncio.create_subprocess_exec(
            *self._command(*args),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout)
        except TimeoutError:
            proc.kill()
            await proc.wait()
            raise YtDlpError(f"yt-dlp timed out after {timeout:.0f}s") from None
        if proc.returncode:
            lines = stderr.decode(errors="replace").strip().splitlines()
            errors = [line for line in lines if "ERROR" in line] or lines[-1:]
            raise YtDlpError(
                f"yt-dlp exit {proc.returncode}: {errors[-1] if errors else 'no output'}"
            )
        return stdout.decode(errors="replace")

    async def async_start(self, *args: str, stdout: int) -> asyncio.subprocess.Process:
        """Start yt-dlp writing to `stdout`, e.g. one end of a pipe."""
        await self.async_ensure()
        return await asyncio.create_subprocess_exec(
            *self._command(*args),
            stdout=stdout,
            stderr=asyncio.subprocess.PIPE,
        )

    def _command(self, *args: str) -> list[str]:
        return [
            sys.executable,
            str(self._ytdlp),
            "--cache-dir",
            str(self._dir / "cache"),
            # Fetches YouTube's challenge solver when the yt-dlp-ejs package is missing.
            "--remote-components",
            "ejs:github",
            "--no-js-runtimes",
            "--js-runtimes",
            f"quickjs:{self._qjs}",
            *args,
        ]

    def _installed(self) -> bool:
        return self._ytdlp.is_file() and self._qjs.is_file()

    async def _async_fetch(self, url: str) -> bytes:
        session = async_get_clientsession(self._hass)
        async with session.get(url, timeout=DOWNLOAD_TIMEOUT) as resp:
            resp.raise_for_status()
            return await resp.read()

    async def _async_download(self, url: str, dest: Path, sha256: str) -> None:
        data = await self._async_fetch(url)

        def verify_and_write() -> None:
            if hashlib.sha256(data).hexdigest() != sha256:
                raise YtDlpError(f"Checksum mismatch for {url}")
            tmp = dest.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.chmod(0o755)
            tmp.replace(dest)

        await self._hass.async_add_executor_job(verify_and_write)
