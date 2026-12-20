/**
 * AudioTube built-in search provider.
 * Talks only to the AudioTube Home Assistant integration's own HTTP API
 * (search, resolve, audio) — no external proxy or Invidious instance needed.
 * @module core/search/InvidiousSearchProvider
 */
import { log } from '../log.js';
import { haFetch } from '../../../js/haAuth.js?v=20261220-1';

const DEFAULT_TIMEOUT_MS = 90000; // first search after install waits for yt-dlp to download
const PREPARE_TIMEOUT_MS = 180000;

export class InvidiousSearchProvider {
  // ─── SearchProvider interface ─────────────────────────────────────────────

  /**
   * @param {string} query
   * @param {'track'|'playlist'|'all'} type
   * @returns {Promise<SearchResult[]>}
   */
  async search(query, type = 'all') {
    if (!query.trim() || type === 'playlist') return [];
    const params = new URLSearchParams({ q: query });
    return this.#fetchJson(`/api/audiotube/search?${params}`);
  }

  /**
   * Resolves a YouTube video or playlist URL to SearchResult(s).
   * @param {string} url
   * @returns {Promise<SearchResult[]>}
   */
  async resolveUrl(url) {
    const params = new URLSearchParams({ url });
    const results = await this.#fetchJson(`/api/audiotube/resolve?${params}`);
    if (results.length <= 1) return results;

    // Multiple entries: treat as a playlist so the queue can expand them.
    return [{
      type: 'playlist',
      id: results[0]?.id || url,
      title: 'Playlist',
      artist: '',
      durationSec: 0,
      trackCount: results.length,
      thumbnailUrl: results[0]?.thumbnailUrl || '',
      videoUrl: url,
      _videos: results,
    }];
  }

  /**
   * Returns the audio-only stream URL for a video, served by the integration itself.
   * Absolute, so LAN speakers (e.g. Sonos) can resolve it independent of the
   * browser's page context. The file is downloaded and cached first, because
   * speakers time out if the very first request has to wait for yt-dlp.
   * @param {string} videoId
   * @returns {Promise<string>}
   */
  async getAudioStreamUrl(videoId) {
    const data = await this.#fetchJson(
      `/api/audiotube/prepare/${encodeURIComponent(videoId)}`,
      PREPARE_TIMEOUT_MS,
    );
    // Signed URL: the <audio> element and speakers can't send the login token.
    return `${location.origin}${data.url}`;
  }

  /**
   * Real (server-analyzed, not fake/random) amplitude peaks for the track's
   * waveform progress bar, 0..1 per bar. Returns null while the audio itself
   * is still being downloaded for playback (202 "pending") — the caller
   * should retry shortly instead of treating that as a hard failure.
   * @param {string} videoId
   * @returns {Promise<number[]|null>}
   */
  async getWaveform(videoId) {
    const { peaks, pending } = await this.#fetchJson(
      `/api/audiotube/waveform/${encodeURIComponent(videoId)}`,
      DEFAULT_TIMEOUT_MS,
    );
    // Empty (not null) when no file will ever exist, e.g. in stream mode, so callers stop retrying.
    return peaks ?? (pending ? null : []);
  }

  /**
   * Asks the integration to download the given tracks in the background, so
   * the next queue entries are already cached before they're played.
   * Fire-and-forget: resolves as soon as the downloads are queued.
   * @param {string[]} videoIds
   */
  async prefetch(videoIds) {
    if (!videoIds.length) return;
    await this.#fetchJson('/api/audiotube/prefetch', DEFAULT_TIMEOUT_MS, {
      method: 'POST',
      body: JSON.stringify({ video_ids: videoIds }),
    });
  }

  /**
   * Marks these tracks as exempt from the cache's TTL purge (every track
   * currently saved in a playlist), so their MP3s stay on disk.
   * @param {string[]} videoIds
   */
  async setPinnedTracks(videoIds) {
    await this.#fetchJson('/api/audiotube/pinned', DEFAULT_TIMEOUT_MS, {
      method: 'POST',
      body: JSON.stringify({ video_ids: videoIds }),
    });
  }

  // ─── Private helpers ──────────────────────────────────────────────────────

  async #fetchJson(url, timeoutMs = DEFAULT_TIMEOUT_MS, options = {}) {
    log.debug('request', { url });
    const headers = {};
    if (options.body) headers['Content-Type'] = 'application/json';

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    let res;
    try {
      res = await haFetch(url, { ...options, headers, signal: controller.signal });
    } catch (err) {
      log.error('fetch threw before a response was received', { url, error: err.message });
      throw err;
    } finally {
      clearTimeout(timer);
    }
    log.debug('response', { url, status: res.status });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      log.error('request failed', { url, status: res.status, body: err });
      throw new Error(err.error || `Anfrage fehlgeschlagen: HTTP ${res.status}`);
    }
    return res.json();
  }
}

