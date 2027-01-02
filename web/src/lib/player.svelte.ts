import { m } from '../paraglide/messages.js';
import type { Episode, StackItem, Subscription } from './api';
import { downloads, syncDownloads } from './downloads.svelte';
import { record } from './outbox';
import { log, watch } from './playback-log';
import { drop, loadStack, stack } from './stack.svelte';

export type Playable = Omit<StackItem, 'section'>;

const SAVE_EVERY_MS = 15_000;
const REFRESH_EVERY_MS = 5 * 60_000;
const STARTED_S = 30; // the server's threshold: past it, the stack's order changes
const NEARLY_DONE_S = 15;

export const player = $state({
  episode: null as Playable | null,
  playing: false,
  loading: false,
  position: 0,
  duration: 0,
  error: null as string | null,
});

// One element for every episode: swapping its src is what lets iOS advance while locked.
const audio = document.createElement('audio');
audio.preload = 'auto';
document.body.append(audio);
watch(audio);

let listened = 0;
let startAt: number | null = null; // where to start once the new episode's metadata is there
let pausedAt: number | null = null;
let savedAt = 0;
let refreshedAt = 0;

export const fromEpisode = (ep: Episode, { id, feed, trim_start_s, trim_end_s, speed }: Subscription): Playable => ({
  ...ep,
  trim_start_s,
  trim_end_s,
  speed,
  episode_id: ep.id,
  subscription_id: id,
  position_s: ep.status === 'completed' ? 0 : ep.position_s,
  show_title: feed.title,
  artwork_url: feed.artwork_url,
});

/** The episode's own image, or its podcast's. */
export const image = (episode: Playable): string | null => episode.image_url ?? episode.artwork_url;

/** What's playing, or what would play. */
export const upFirst = (): Playable | undefined => player.episode ?? stack.items[0];

/** Where an episode is, whether or not it's the one in the player. */
export function current(episode: Playable): { loaded: boolean; playing: boolean; position: number; total: number } {
  const loaded = player.episode?.episode_id === episode.episode_id;
  return {
    loaded,
    playing: loaded && player.playing,
    position: loaded ? player.position : episode.position_s,
    total: (loaded && player.duration) || episode.duration_s || 0,
  };
}

/** How long the rest of an episode takes, at its podcast's speed and without the skipped parts. */
export function left(episode: Playable): number {
  const { position, total } = current(episode);
  const from = Math.max(position, episode.trim_start_s);
  return Math.max(0, total - episode.trim_end_s - from) / (episode.speed ?? 1);
}

export function play(episode: Playable): void {
  if (player.episode?.episode_id !== episode.episode_id) {
    leave();
    load(episode);
  }
  resume();
}

export const pause = (): void => audio.pause();

export function toggle(): void {
  if (audio.paused) resume();
  else audio.pause();
}

export function seekTo(seconds: number): void {
  if (startAt !== null) return;
  audio.currentTime = Math.min(Math.max(0, seconds), (audio.duration || Infinity) - 0.5);
}

export const skip = (seconds: number): void => seekTo(audio.currentTime + seconds);

/** Forget the current episode without marking it as anything. */
export function stop(): void {
  leave();
  audio.pause();
  audio.removeAttribute('src');
  player.episode = null;
}

function load(episode: Playable): void {
  startAt = episode.position_s;
  if (episode.last_played_at) startAt -= rewind(Date.now() - Date.parse(episode.last_played_at));
  startAt = Math.max(episode.trim_start_s, startAt);
  listened = episode.listened_s;
  pausedAt = null;
  savedAt = Date.now();
  Object.assign(player, {
    episode,
    loading: true,
    position: startAt,
    duration: episode.duration_s ?? 0,
    error: null,
  });
  audio.defaultPlaybackRate = episode.speed ?? 1;
  audio.src = downloads.get(episode.episode_id) ?? `/api/episodes/${episode.episode_id}/audio`;
  if ('mediaSession' in navigator) {
    const src = image(episode);
    navigator.mediaSession.metadata = new MediaMetadata({
      title: episode.title,
      artist: episode.show_title ?? '',
      artwork: src ? [{ src }] : [],
    });
  }
}

function resume(): void {
  if (audio.error) {
    // The element doesn't recover by itself: load the same episode again.
    startAt = player.position;
    player.error = null;
    player.loading = true;
    audio.load();
  }
  rewindAfterPause();
  audio.play().catch((e: DOMException) => {
    log(`play refused: ${e.name}`);
    // NotAllowedError: iOS wants a tap, and the play button is there for it.
    if (e.name !== 'AbortError') player.loading = false;
  });
}

/** Seconds to go back, depending on how long ago I stopped listening. */
function rewind(pausedMs: number): number {
  if (pausedMs < 2_000) return 0;
  return pausedMs < 60_000 ? 3 : pausedMs < 3_600_000 ? 10 : 20;
}

function rewindAfterPause(): void {
  if (pausedAt !== null && startAt === null) skip(-rewind(Date.now() - pausedAt));
  pausedAt = null;
}

/** Reloads the stack, then downloads what comes next. */
export async function refresh(): Promise<void> {
  await loadStack();
  await syncDownloads(stack.items, player.episode?.episode_id);
}

function save(): void {
  if (!player.episode || startAt !== null) return;
  savedAt = Date.now();
  void record(player.episode.episode_id, { position_s: audio.currentTime, listened_s: listened });
}

const nearlyDone = (): boolean =>
  startAt === null && audio.duration - audio.currentTime <= NEARLY_DONE_S + (player.episode?.trim_end_s ?? 0);

function leave(): void {
  if (!player.episode) return;
  if (nearlyDone()) void record(player.episode.episode_id, { status: 'completed', listened_s: listened });
  else if (!audio.paused) save();
}

function updatePositionState(): void {
  if (!('mediaSession' in navigator) || !Number.isFinite(audio.duration)) return;
  navigator.mediaSession.setPositionState({
    duration: audio.duration,
    playbackRate: audio.playbackRate,
    position: Math.min(audio.currentTime, audio.duration),
  });
}

audio.addEventListener('loadedmetadata', () => {
  if (startAt !== null) audio.currentTime = startAt;
  startAt = null;
  player.duration = audio.duration;
  updatePositionState();
});

audio.addEventListener('timeupdate', () => {
  if (startAt !== null) return;
  const delta = audio.currentTime - player.position;
  player.position = audio.currentTime;
  if (audio.paused || delta <= 0 || delta > 2) return; // a seek isn't listening
  if (player.episode?.trim_end_s && audio.duration - audio.currentTime <= player.episode.trim_end_s) {
    advance();
    return;
  }
  const wasStarted = listened >= STARTED_S;
  listened += delta;
  const now = Date.now();
  const justStarted = !wasStarted && listened >= STARTED_S;
  if (justStarted || now - savedAt > SAVE_EVERY_MS) save();
  if (justStarted || now - refreshedAt > REFRESH_EVERY_MS) {
    refreshedAt = now;
    void refresh();
  }
});

audio.addEventListener('playing', () => {
  // iOS also resumes by itself after a call, without going through resume().
  rewindAfterPause();
  player.playing = true;
  player.loading = false;
});

audio.addEventListener('waiting', () => (player.loading = true));
audio.addEventListener('canplay', () => (player.loading = false));
audio.addEventListener('seeked', () => {
  player.position = audio.currentTime;
  updatePositionState();
  if (audio.paused) save();
});

audio.addEventListener('pause', () => {
  player.playing = false;
  if (audio.ended || startAt !== null || !player.episode) return; // changing episode also fires this
  pausedAt = Date.now();
  save();
});

audio.addEventListener('ended', advance);

/** Leave the current episode, and start the next one if it was playing. */
export function moveOn(): void {
  if (audio.paused) return stop();
  leave();
  startNext();
}

function advance(): void {
  const done = player.episode;
  if (!done) return;
  void record(done.episode_id, { status: 'completed', listened_s: listened });
  startNext();
  drop(done.episode_id);
  void refresh();
}

function startNext(): void {
  // Start the next one before anything asynchronous, or iOS may refuse to while locked.
  const next = stack.items.find(
    (i) => i.episode_id !== player.episode?.episode_id && (navigator.onLine || downloads.has(i.episode_id)),
  );
  if (next) {
    load(next);
    resume();
  } else {
    audio.pause();
    player.episode = null;
  }
}

audio.addEventListener('error', () => {
  if (!player.episode) return;
  player.playing = player.loading = false;
  player.error = navigator.onLine
    ? m.audio_failed()
    : m.offline();
});

addEventListener('pagehide', () => {
  if (!audio.paused) save();
});

function handle(action: MediaSessionAction, handler: MediaSessionActionHandler): void {
  try {
    navigator.mediaSession?.setActionHandler(action, (details) => {
      log(`button: ${action}`);
      handler(details);
    });
  } catch {
    // This browser doesn't know that action.
  }
}
handle('play', resume);
handle('pause', () => audio.pause());
handle('seekbackward', (d) => skip(-(d.seekOffset ?? 10)));
handle('seekforward', (d) => skip(d.seekOffset ?? 10));
handle('seekto', (d) => seekTo(d.seekTime ?? 0));
// AirPods and steering wheels only have previous/next.
handle('previoustrack', () => skip(-15));
handle('nexttrack', () => skip(30));
