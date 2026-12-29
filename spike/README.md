# Platform spike: can a web app be the player?

One question decides native vs web (see `docs/DESIGN.md` §6): **does a home-screen web app
keep playing, skipping and auto-advancing on a locked iPhone, with AirPods and in the car?**

This folder is a throwaway static page that tests exactly that. There's no build step.

## What's in it

- `index.html`, `app.js`: a 3-episode queue with auto-advance; ±15/30 s on the lock screen
  through the Media Session API; three remote-button mappings; smart rewind on resume;
  an "offline copy" stored in IndexedDB and played from a `blob:` URL; an event log with
  timestamps, kept across reloads; a test checklist; "Copy report".
- `audio/ep*.mp3`: test episodes (2, 3 and 2 min). A voice announces the elapsed time every 10 s
  ("Episode two, one minute twenty"), so you can check skips and resumes by ear while driving.
  Regenerate with `python3 tools/gen_audio.py` (needs espeak-ng, ffmpeg, numpy).
- `sw.js`: caches the page itself so it opens in Airplane Mode. Audio is not cached there.

## Hosting

Published copy: repo `ewjoachim/podpod-spike`, served by GitHub Pages at
https://ewjoachim.github.io/podpod-spike/ (copy this folder there to update it).

Any other host needs **HTTPS** (for Add to Home Screen, the service worker and storage) and must
answer **byte-range requests** (for seeking; every real static host does). Alternatives:

- **Netlify Drop**: drag the `spike/` folder onto app.netlify.com/drop. You get a URL in seconds.
- **Cloudflare Pages**: upload `spike/` as a direct upload project.

`python3 -m http.server` won't do: it ignores range requests, so seeking silently fails.

## Protocol

1. Open the URL in Safari, then **Share → Add to Home Screen**, and open it **from the home
   screen** (the banner turns green). Repeat a few key tests in a plain Safari tab too: the
   two can behave differently.
2. Run the tests in the checklist. Mark each one pass / partial / fail and add a note.
3. The log is the source of truth, especially for things that happen while the phone is locked:
   - `PAGE LOADED … last alive 3h ago, was paused` means **iOS killed the page** in between.
   - `play() REJECTED (NotAllowedError)` means iOS refused to start audio (e.g. on auto-advance).
   - `pause NOT requested by the app` means an interruption, route change or the system paused it.
   - Orange `[remote] …` lines are the buttons iOS actually delivered, and as which action.
4. **Copy report** and paste it to Claude.

### Round 1 → round 2

Round 1 ran in a Safari tab and skipped the car. Round 2, from the **home-screen app**:
- "Re-run from the home-screen app": lock-screen skip, both auto-advance tests, offline.
- AirPods in **Track → seek** (now the default mode).
- The skip-interval test: 10 s as iOS asks, or forced 15/30 with mismatched icons.
- The car tests, resume hours later, and a real feed episode.

Round-2 changes to the page: Track → seek is the default and listed first; "Force 15/30 s"
toggle; the log notes when iOS resumes playback by itself (and applies smart rewind then);
`seekto` logs its target; play reasons are labelled correctly; a finished queue no longer
reports "was PLAYING" on reload. The home-screen app has its own storage, separate from the
Safari tab, so it starts with an empty checklist and log, and with the new defaults.

### What "pass" means for the decision

Must pass for web to be viable: **auto-advance while locked** (both tests), **lock screen ±skip**,
**car Now Playing + steering wheel**, **auto-advance in the car**.
Acceptable if partial: resume hours later (unlocking and tapping play before driving off is
livable), interruptions, AirPods mapping.
Offline and real-feed streaming are expected to work; they're there to catch surprises.
