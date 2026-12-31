/** Temporary: what happens to the sound on this device, to find out why it doesn't resume after an alarm on iOS. */
const KEY = 'playback-log';
const KEPT = 150;
const TICK_MS = 10_000;

export const read = (): string[] => JSON.parse(localStorage.getItem(KEY) ?? '[]');

export function log(what: string): void {
  if (!localStorage.getItem('me')) return; // signing out leaves nothing on the device
  const now = new Date();
  const time = `${now.getDate()}/${now.getMonth() + 1} ${now.toTimeString().slice(0, 8)}`;
  try {
    localStorage.setItem(KEY, JSON.stringify([...read(), `${time} ${what}`].slice(-KEPT)));
  } catch {
    // No room left: playing matters more.
  }
}

export function watch(audio: HTMLAudioElement): void {
  // Safari only.
  const session = (navigator as { audioSession?: EventTarget & { state: string } }).audioSession;
  const state = (): string =>
    [
      `at ${Math.round(audio.currentTime)}s`,
      audio.paused ? 'paused' : 'not paused',
      `network ${audio.networkState}`,
      `ready ${audio.readyState}`,
      session && `session ${session.state}`,
      document.visibilityState,
    ]
      .filter(Boolean)
      .join(', ');

  log('app opened');
  for (const name of ['play', 'playing', 'pause', 'ended', 'waiting', 'stalled', 'emptied', 'error']) {
    audio.addEventListener(name, () => log(`${name}${name === 'error' ? ` ${audio.error?.code}` : ''} (${state()})`));
  }
  session?.addEventListener('statechange', () => log(`session changed (${state()})`));
  document.addEventListener('visibilitychange', () => log(`now ${document.visibilityState} (${state()})`));
  addEventListener('pagehide', () => log('page hidden'));
  addEventListener('pageshow', () => log('page shown'));

  let ticked = Date.now();
  setInterval(() => {
    const late = Date.now() - ticked - TICK_MS;
    if (late > TICK_MS) log(`was asleep for ${Math.round(late / 1000)}s (${state()})`);
    ticked = Date.now();
  }, TICK_MS);
}
