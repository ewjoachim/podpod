# podpod — design doc

Status: draft v1 · Web app + server, invite-only accounts · iPhone + Mac · Mockups: [`mockups.html`](./mockups.html)

## 1. Why

Apple Podcasts makes the wrong things its center: discovery, "new", recommendations. I need
**one predictable listening stack**: everything I'm subscribed to that I haven't heard yet, in an
order that I control and that doesn't move around between launches.

Specific failures this app fixes:

| Apple Podcasts problem | podpod answer |
|---|---|
| No single list of everything unplayed; favors recent over catch-up | **The Stack** is the home screen and lists *all* eligible unplayed episodes, deterministically ordered |
| "Follow in order" vs "discovering an old show" are treated the same | Per-subscription **mode**: `follow` (ranked, oldest first, always before) / `browse` (unranked, newest first, filler) (§4.3) |
| Multi-part releases (1/4, 2/4…) get lost or played out of order | **Groups**: auto-detected + manual, played contiguously and in order, never preempted (§4.4) |
| One accidental second of playback marks things as started/played | **Thresholds**: "started" needs ≥30 s of real playback; "played" needs reaching the end (§4.2) |
| Stopping midway = the app thinks I moved on | **Nothing is ever inferred as abandoned.** An unfinished episode stays at the top until I finish it or explicitly dismiss it |

### Non-goals

Video podcasts (filtered out entirely), recommendations, charts, "new episodes" feeds, social
features, multi-user, Android/web, notifications on new episodes.

### Before building — a challenge

Castro (inbox/queue triage), Overcast (priority podcasts + smart playlists) and Pocket Casts
(filters + Up Next) each cover ~40 % of this. None do backlog-locking, group atomicity or
"never assume abandoned". So building is justified — but spend 30 min with Castro first if you
haven't; its queue model may change how you think about §4.

## 2. Glossary

- **Subscription (sub)**: a feed I follow, with my settings (rank, mode, filters, trims).
- **Eligible episode**: belongs to an active sub, published on/after the sub's `listen_from`,
  passes its filters, is audio, and is neither played nor dismissed.
- **In progress**: eligible and has ≥ `started_threshold` (default 30 s) of *actual* playback.
- **Item**: the unit the scheduler moves through — a single episode, or a whole group.
- **Lock**: the scheduler's current commitment (a follow-mode sub's backlog, or a group). Derived, never stored (§4.3).

## 3. Product shape

```
┌──────────── Stack (home, the app) ────────────┐
│ Now playing card                               │
│ Unfinished  (in-progress, most recent first)   │
│ Up next     (locked, then follow by rank)      │
│ Browse      (round-robin filler, newest first) │
└────────────────────────────────────────────────┘
   │ toolbar: [Subscriptions] [Settings]  ← everything else is peripheral
   ├── Subscriptions: reorder (drag), add (search / URL / OPML)
   │     └── Subscription: Unplayed (stack order) · Played (newest first) · Hidden
   │           └── Settings: mode, start point, filters, trims, jingles, groups
   └── Now Playing (full screen)
```

No tab bar. The Stack is the app; every other screen is one tap away and one swipe back.

## 4. Core behaviour

### 4.1 Episode lifecycle

```
              ≥30 s real playback                reach end (≥ duration − trim_end − 15 s)
  untouched ───────────────────────▶ in progress ─────────────────────────────▶ played (completed)
      │                                   │
      │  "Mark played" / "Dismiss"        │  "Mark played" / "Dismiss"  (explicit only)
      └───────────────────────────────────┴──────────────────────────▶ played (manual) / dismissed
```

There is **no** transition from *in progress* to anything except by reaching the end or an
explicit action. Pausing, switching to another episode, app kill, a week passing: nothing.
All transitions are undoable (Played/Hidden tabs show them; "Mark unplayed" restores).

`listened_s` counts real playback time (not seek distance), so scrubbing through an episode
doesn't make it "started", and a mis-tap that plays 2 s changes nothing visible.

### 4.2 Ordering inside a subscription

Direction is per sub, defaulting from its mode: **follow → oldest first, browse → newest
first** (`sort_order` overrides it, e.g. a narrative show discovered late that must start at
episode 1). Key: `pub_date`, then `itunes:episode`, then parsed part index ("2/4"), then feed
position. The tie-breakers matter: multi-part releases often share an identical `pubDate` to
the second, and feeds list them in arbitrary order.

**Groups always play in part order, whatever the sub's direction.** In a newest-first sub,
the group is placed by its *newest* member's date, then played 1/4 → 4/4. Group members are
pulled together into one item (so a series released over weeks, interleaved with standalone
episodes, is played contiguously).

The sub's "Unplayed" list uses the same direction as the stack, so the two views never
disagree. This replaces "unread always oldest first".

### 4.3 The Stack algorithm — modes are about *preemption*

The modes are two **scheduling classes**, not two flavours of the same thing:

- **`follow`**: shows I keep up with. **Ranked** by me, oldest first, and **always ahead of any
  browse show**. *Non-preemptible until drained*: once I've completed one episode of a follow
  sub, I stay on it until its backlog is empty, even if a higher-ranked follow sub publishes.
- **`browse`**: back catalogs I'm discovering. **Not ranked**, newest first, and only played
  **when every follow backlog is empty** (filler). *Preemptible at every episode boundary*:
  after each browse episode, any follow episode that arrived meanwhile goes first. Browse subs
  take turns **round-robin**: the one played least recently goes next, one item per turn.
- **Groups** are non-preemptible in either class: once I complete part 1, I get part 2 next.

Within the follow class, the lock is what makes the ranking safe: if nothing new ever arrived,
the follow part of the stack would just be each backlog concatenated in rank order. The lock
only decides *when a newly arrived episode from a higher-ranked sub may cut in*: not until the
sub I'm in is drained.

```text
build_stack(subs, episodes, states, groups):
  E          = eligible episodes
  unfinished = E where listened_s ≥ threshold, ORDER BY last_played_at DESC
  items(s)   = (E ∩ s) − unfinished, groups folded into single items, ordered per §4.2

  c = most recent episode with status = played AND status_source = 'completed'
  lock =
    group(c)        if c ∈ group g and items still has members of g
    sub(c)          elif sub(c).mode = follow and items(sub(c)) ≠ ∅
    none            otherwise

  follow = subs where mode = follow, ORDER BY rank
  browse = subs where mode = browse,
           ORDER BY last_completed_at(s) ASC NULLS FIRST, subscribed_at   -- round-robin turn

  return unfinished
       ++ remaining members of locked group (if any)
       ++ items(locked sub) (if follow)
       ++ concat(items(s) for s in follow, s ≠ locked)
       ++ interleave(items(s) for s in browse)       -- B1[0], B2[0], B3[0], B1[1], …
```

Every input to the round-robin is derived from `episode_state` (the time of each sub's last
completed episode), so the order is still deterministic and nothing extra is synced.

Properties I want to hold (they become the unit tests):

1. **Deterministic**: same data ⇒ same stack, on every device, every launch.
2. **Only three things move the stack**: new episodes arriving, me playing/marking, me
   reordering/reconfiguring.
3. **Unfinished episodes never leave the top** without an explicit action.
4. The lock is **derived** from `episode_state` (the last *completed* episode), so there's no
   "current mode" state to sync or corrupt. Manually marking an episode played does not move
   the lock — only listening to the end does.

> ⚠️ **Consequence to watch: browse may starve.** With ~10 follow shows each publishing weekly,
> the follow backlog may rarely be empty, so browse shows almost never play. If that's what you
> want, good: that's what "filler" means. If not, the escape hatches (not in v1) are
> "1 browse item every N follow items", or a manual "play a browse episode now". Wait and see
> before adding one. See Q1.
>
> Trap on the follow side: a `follow` sub with a huge backlog locks you in for weeks. Hence:

**Start point on subscribe.** Adding a sub asks "start from: *latest episode* / *a given
episode* / *the beginning*", stored as `listen_from`. Earlier episodes stay browsable in the
sub's "Hidden" tab and can be played manually, but aren't in the stack. "Catch me up" on a sub
= set `listen_from = now`. Browse subs default to no start point (the whole catalog).

**Switching modes.** browse → follow would otherwise queue the entire unheard catalog oldest
first, which is almost never what you mean. So the switch asks for a start point, defaulting
to "from now on". follow → browse just changes the class and direction.

**Manual play** (picking an episode from a sub's list) plays it without changing the ranking;
if I cut it, it joins Unfinished like anything else.

### 4.4 Groups

Auto-detection, run locally per sub after each feed refresh (deterministic ⇒ no need to sync):

1. Parse part markers from titles: `(\d+)\s*/\s*(\d+)`, `part(ie)?\s*(\d+)`, `épisode\s*(\d+)\s*(sur|/)\s*(\d+)`, `[IVX]+$`…
2. `group_key` = title with the marker stripped, lowercased, punctuation-normalized.
3. Episodes sharing `group_key` (and compatible `part_total`) in the same sub form a group,
   **even when released weeks apart**.
4. Fallback signal: ≥2 episodes with identical `pubDate` and a common title prefix ≥ 60 %.

Manual overrides (synced): "Group these…" multi-select, and "Not a group" to reject a false
positive. Optional per-sub toggle: **hold incomplete series** — don't surface a group until
all `part_total` parts are published (cheap once groups exist, great for binge listening).

### 4.5 Filters

Per sub, a small rule list: `title contains / doesn't contain / matches regex`,
`duration < / >`, `type is trailer / bonus`. Semantics: excluded if **any** exclude rule
matches; if include rules exist, at least one must match. Filtered episodes are not deleted —
they're in the sub's "Hidden" tab with the reason shown ("excluded: title contains 'Best of'"),
so filters are debuggable and retroactive (they're evaluated, not baked into stored state).

### 4.6 Playback

**Buttons move within an episode; the stack moves between episodes.** Two separate mechanisms:

- **Every remote button is ±skip**: lock screen, Control Center, car Now Playing screen,
  steering wheel, AirPods, Bluetooth. Handle skip-backward (15 s) / skip-forward (30 s), and
  *disable* previous/next track so the system shows ±seconds icons. Physical buttons that only
  send "next" / "previous" (steering wheels, AirPods gestures) are mapped to +30 / −15 s.
- **Auto-advance** happens only when an episode *ends on its own*: the next stack item starts.
  No button does it.
- **No "next episode" button on remote surfaces.** In this design "next" would mean "not this
  one right now", which leaves it in Unfinished. That's rare, and it's a decision to make on the
  phone, not on a steering wheel. (A "double-press next = next episode" mapping is technically
  possible; the spike tests it, but it delays every single press by ~0.5 s. Not planned.)
- Native: `MPRemoteCommandCenter` (`skipBackwardCommand`/`skipForwardCommand` with
  `preferredIntervals` 15/30, track commands remapped). Web: Media Session
  `seekbackward`/`seekforward`, **plus** `previoustrack`/`nexttrack` mapped to −15/+30 s.
  Spike round 1 (Safari 27.2) showed the lock screen keeps the ±skip icons even with the track
  handlers set, and without them AirPods' double/triple press does nothing.
- **Web limitation: iOS draws ±10 s icons and asks for 10 s.** A page can't change the icons.
  It can ignore the requested 10 s and jump 15/30 anyway, at the cost of icons that don't
  match. The spike lets you try both; default to 10/10 unless the mismatch doesn't bother you.

Also:

- Native: `AVPlayer` + `AVAudioSession(.playback, mode: .spokenAudio)`, background audio mode.
  Web: one `<audio>` element reused for every episode (swapping `src` on `ended` is what keeps
  auto-advance alive in the background), `navigator.audioSession.type = 'playback'` where
  available.
- **Smart rewind on resume**, scaled by pause length: < 1 min → 3 s, < 1 h → 10 s, else 20 s.
- Interruptions (calls, Siri) pause and resume with smart rewind; headphones unplugged → pause.
- Per-sub speed (default global). Per-sub **start rule** and **end trim** (§5); "played" at
  `duration − trim_end`.
- Sleep timer later.

### 4.7 Downloads

Keep the next **2 hours of listening** on the device (`prefetch_minutes`, default 120; Wi-Fi
only option), whatever the number of episodes that takes. Delete played files after 24 h.
Streaming works when not downloaded. No video enclosures.

The prefetch window, walking the stack from the top:

```text
budget = prefetch_minutes
for item in stack:                       -- unfinished first, groups as their parts
    cost = (duration − position − trims) / speed   -- listening time left, not file length
    ensure item is on the device
    budget -= cost
    if budget ≤ 0: stop
```

- **Time, not episode count**, because episode length varies from 10 min to 3 h: five items
  could be 50 minutes or a whole day.
- **It counts listening time**: what's left of an unfinished episode, minus trims, at the sub's
  speed. 2 h at 1.5× is 3 h of audio.
- **The item that crosses the budget is still fetched**, so the current episode and the one
  after it are always there, even when one alone is longer than 2 h.
- Durations come from the feed and are sometimes wrong; they're corrected from the file once
  it's downloaded.
- Storage stays bounded by time too: 2 h at ~64 kbps (server re-encode, §6.3) is ≈60 MB,
  ≈120–230 MB at typical original bitrates.

Downloads are only for listening offline and saving data, so they don't have to happen in the
background. The stack is deterministic and changes slowly, so filling the window **every time
the app is opened or playing** covers nearly everything: the next items were usually fetched
on the previous open. The only miss is an episode published while the app was closed,
when you then open it with no signal.

- Native: background `URLSession` (a bonus, not a requirement).
- Web: foreground `fetch` into IndexedDB/OPFS, played from a `blob:` URL. That avoids
  answering Safari's byte-range requests from a service worker, a well-known gotcha.
  With a server (§6.3), episodes can be re-encoded to mono ~64 kbps (≈30 MB/h) so prefetching
  takes seconds.

### 4.8 Add podcasts

Search via the iTunes Search API (`itunes.apple.com/search?media=podcast&term=…`, no key, returns
`feedUrl`), paste a feed URL, or import OPML. Caveat: Apple-exclusive / Apple Podcasts
Subscriptions (paid) shows have no public RSS — they're unreachable for any third-party app.

**Import from Apple Podcasts: via a Shortcut** (the route other apps use; Apple Podcasts has no
OPML export). The shortcut runs *Get Podcasts from Library*, then *Get Details of Podcast →
Feed URL* for each show, and hands the list to podpod:

- Web: open `https://<podpod>/import#feeds=<url-encoded list>` (a fragment, so the list never
  reaches server logs). One show per line, `<feed URL> <title>`; Apple-only shows have no URL.
  The same page takes an OPML file.
- Native: a URL scheme, or better, an App Intent "Import feeds into podpod" that the shortcut
  calls directly.

Import screen: list each show by title, with its episode count once imported. Shows with no feed URL are
listed as "Apple-only, can't import". Defaults for everything imported: **follow**, start
point **from now on** (so 30 shows don't dump their back catalogs into the stack), ranked in
import order, ready to re-rank. Distribute the shortcut as an iCloud link from the app's
Settings.

## 5. Ad / intro skipping — what's actually possible

Being honest here, because it determines whether this feature is an afternoon or a month.

1. **Ad metadata: essentially none.** Most ads are *dynamically inserted* (DAI) server-side at
   download time, differ per listener/date/country, and are not described in the feed.
   Podcasting 2.0 chapters (`podcast:chapters`) sometimes exist but rarely mark DAI ads.
2. **Fixed trims (first/last N s)**: trivial, *but fragile*: DAI pre-rolls vary from 0 to 90 s
   between downloads, so "skip the first 45 s" sometimes skips content and sometimes lands in
   an ad. Fine for outros (end credits are usually stable), weak for intros.
3. **Jingle detection** — *more robust than fixed trims, and the right fix for intros.* I mark
   the jingle once on one episode (select a 3–8 s region). We store a compact fingerprint
   (log-mel spectrogram frames, a few KB). After each download, cross-correlate against the
   first ~10 min (Accelerate/vDSP; cheap), and if the match score passes the threshold, start
   playback at the jingle's end. Generalizes to *ad-break bumpers*: if a show uses a stinger
   before and after its ad breaks, mark both and skip between them. Effort: 3–5 sessions,
   mostly threshold tuning; risk: shows that vary their music.
4. **Transcript + on-device LLM** (stretch): `SpeechAnalyzer` (iOS 26+) transcribes on device,
   the Foundation Models framework classifies segments ("this episode is brought to you by…").
   Feasible, fun, experimental, battery-hungry; run only while charging. 5+ sessions.

Recommendation: ship 2 (for outros) + 3 (for intros/bumpers); treat 4 as a later experiment.

**Start rule** (per sub), evaluated when an episode is first played:

```text
if sub has an intro marker and it matches within the first `search_window_s` (e.g. 5 min):
    start at match.end + offset_s
else:
    start at trim_start_s            -- fixed fallback (0 = none)
```

So "skip until the jingle if it's in the first X min, otherwise skip 30 s" is one setting.

**A "jingle" doesn't have to be music.** The matcher works on any audio that's *identical in
every episode*: a sting, a recorded cold open, the same 30 s spoken intro. If your
"fixed 30 s at start" shows play the *same recording* each time, fingerprint the intro
itself: it then stays correct when an ad of varying length is inserted before it, which a
fixed trim can't. Use the fixed trim only when the first 30 s differ per episode (the host
improvises) *and* nothing is inserted before them. Only you know which of those your shows do.

Later, possibly: auto-detect a recurring intro by cross-correlating the first few minutes of
two episodes of the same sub. The common segment is the intro, so you wouldn't need to mark it.

**Hidden DAI trap for sync**: iPhone and Mac download the same episode separately and may get
different ads ⇒ the same `position_s` points to different content. Usually the shift equals the
pre-roll length difference. Mitigation later: store a short audio fingerprint around the saved
position and re-anchor on the other device (re-uses the jingle matcher). For v1, accept it and
rely on smart rewind.

## 6. Platform & tech stack — decided by a spike

### 6.1 The decision

Two viable shapes: **A, native** (Swift, iCloud, no server) and **B, a web app plus a small
server**. The product core (stack engine, modes, groups, filters) is the same in both.
What separates them is one question: **does a home-screen web app keep playing, skipping and
auto-advancing on a locked iPhone, with AirPods and in the car?**

A CarPlay *app* isn't needed to answer it. The stack decides what's next and advances by
itself, so in the car you only need the Now Playing screen, ±skip and auto-advance. iOS gives
those to any app that plays audio and reports what it's playing, web pages included.

**M0 = the spike in [podpod-spike](https://github.com/ewjoachim/podpod-spike)**: a throwaway page (3-episode queue,
lock-screen ±skip, auto-advance, offline copy, event log kept across reloads) run on the real
iPhone, AirPods and car.

- Auto-advance (locked and in the car), lock-screen ±skip and steering-wheel buttons all pass
  → **B**.
- Any of those fails → **A**.
- "Resume hours later" failing is not a blocker on its own: tapping play on the phone before
  driving off is livable.

**Spike results** (2026-12-29, iPhone, Safari 27.2). Round 1 ran in a Safari tab, round 2 from
the home-screen app:

| Test | Tab (round 1) | Home-screen app (round 2) |
|---|---|---|
| Lock screen ±skip icons and skips | ✅ ±10 s | ✅ ±10 s, icons kept with track handlers set |
| Auto-advance while locked | ✅ | ✅ |
| Auto-advance after 3 min locked | ✅ | not run |
| AirPods (Track → seek) | (tested in wrong mode) | ✅ double press +30 s, triple −15 s |
| Interruption | ✅ iOS resumed by itself | not run |
| Offline: shell + saved episode, seeking | ✅ | ✅, and `storage.persist()` granted |
| Car (3 tests), resume hours later, real feed, 15/30 forcing | not run | not run |

Also learned: an episode that isn't saved fails right away when offline (`MEDIA_ERR_SRC_NOT_SUPPORTED`),
so offline playback must only walk downloaded items. In a Safari tab `storage.persist()` was
refused, while the home-screen app got it granted: the real app runs from the home screen.

So far nothing points to A. **Provisional decision: B.** Still open: the car (same commands as
AirPods and the lock screen, so likely fine, but untested), long locked playback (40+ min, via the
real-feed test) and resume hours later. If the car fails later, the hybrid escape hatch above
still applies: a thin native player on the same server, without redoing the rest.

| | A: native | B: web + server |
|---|---|---|
| CarPlay | Full (list + Now Playing); needs entitlement | Now Playing only (enough: §6.1) |
| Background downloads | Yes | No; prefetch while open (§4.7) |
| Background playback, auto-advance | Solid | Works in a Safari tab (round 1); car and home-screen app to verify |
| Skip intervals | Any (15/30) with matching icons | iOS shows ±10 s; can force 15/30 with mismatched icons |
| Widgets, Siri/Shortcuts, Control Center | Yes | No (Shortcuts can still open URLs) |
| Sync | CloudKit/`CKSyncEngine`: hardest correctness work | Not needed: one database on the server |
| Feed refresh | Best-effort on device | Server, on a schedule |
| Audio analysis (jingles) | On device, Accelerate | Server, ffmpeg + numpy; easier to debug |
| DAI ads differ per device | Yes (§5 trap) | No, if the server serves one copy to all devices |
| Mac | Second UI target | A browser tab / Add to Dock |
| Cost | $99/yr Apple Developer Program, Xcode on Mac | Hosting (small VPS or similar), storage, bandwidth |
| Dev loop | Xcode on the Mac, devices for testing | Anywhere, including cloud Claude sessions |
| You run a server | No | Yes, permanently |

Hybrid escape hatch: start with B, and if web playback disappoints later, add a thin native
player that talks to the same server API. That swaps CloudKit for your own API, so no sync
engine is ever needed.

### 6.2 Option A: native

**Swift + SwiftUI, native, multiplatform target (iOS + macOS).** Within the native option:
background audio, `MPRemoteCommandCenter`, CarPlay, widgets and CloudKit are all native APIs;
React Native/Flutter would fight every one of them.

| Concern | Choice | Why |
|---|---|---|
| UI | SwiftUI, one multiplatform app target | Mac gets a sidebar layout for free-ish |
| Local DB | **SQLite via GRDB** | Explicit schema, real SQL, unique constraints, easy migrations, testable |
| Sync | **CloudKit private DB via `CKSyncEngine`** | Handles change tokens, push, retries; I own the merge |
| Feeds | `URLSession` + `XMLParser` (or FeedKit) | ETag / If-Modified-Since for cheap refresh |
| Audio | AVFoundation, MediaPlayer, Accelerate (jingles) | |
| Background | `BGAppRefreshTask` for feed refresh, background `URLSession` for downloads | iOS schedules these when it likes; the stack is recomputed on open anyway |
| CarPlay | `CPTemplateApplicationScene`, `CPListTemplate` + `CPNowPlayingTemplate` | Needs Apple-granted entitlement (§9) |
| Widgets/Intents | WidgetKit + App Intents ("Play my stack") | Also gives Siri/Shortcuts for free |
| Core logic | **`StackEngine` Swift package, pure functions, no Apple frameworks** | Unit-testable anywhere, including Linux CI |

**Why not SwiftData + CloudKit** (the "zero sync code" option)? Its CloudKit mode forbids unique
constraints and makes every attribute optional. Two devices that both create state for the same
episode before syncing get **duplicate rows** that you must de-dupe by hand, and conflict
resolution is opaque. With `CKSyncEngine`, the record name *is* the natural key
(`episode_key`, subscription UUID), so duplicates are impossible by construction and I write
an explicit per-field merge. ~1–2 more sessions of work, much less mystery.

**Design principle: sync intent, derive everything else.** The episode catalog is re-fetchable
from RSS on each device; group detection is deterministic; the lock is derived. Only what I
*decided* or *did* goes to iCloud. That keeps the synced surface tiny (a few hundred records)
and conflicts rare and meaningful.

### 6.3 Option B (chosen): web app + server

Decided 2026-12-29 after the spike (§6.1). Self-hosted as a single container.

| Concern | Choice | Why |
|---|---|---|
| Backend | **FastAPI** on granian (ASGI) | JSON API + background jobs + file serving; OpenAPI → generated TS types for the client |
| Database | **SQLite**, **SQLAlchemy 2 async** + `aiosqlite`, **Alembic** | One file, WAL, consistent online backups, nothing else to run. Async because the job loop shares the event loop: a sync query waiting on `busy_timeout` would freeze the server |
| Jobs | `job` table + an asyncio worker started with the app | Feed refresh, downloads, ffmpeg re-encode, jingle matching. No Redis/Celery, no second container |
| HTTP client | httpx with the SSRF guard below | Fetches feeds and audio for users |
| Audio | ffmpeg (subprocess), numpy for matching | Re-encode to mono ~64 kbps; one copy served to every device |
| Login | **OIDC** (authorization code + PKCE) via Authlib; Google first | Providers are configuration; identities are (issuer, `sub`) |
| Frontend | **TypeScript + Vite + Svelte 5** (no SvelteKit), vite-plugin-pwa, IndexedDB | Home-screen app; offline outbox; same origin as the API |
| Static + audio serving | FastAPI `StaticFiles` (hashed assets, long cache) and `FileResponse` (range requests) behind the session check | No nginx coupling beyond the usual reverse proxy; `X-Accel-Redirect` is a later optimisation |
| Tooling | uv, ruff, ty, prek, pytest, Renovate, digest-pinned images, SHA-pinned Actions | |

**Async SQLAlchemy rules:** every relationship is `lazy="raise"` (a forgotten eager load fails
in tests, not intermittently in production); every transaction starts with `BEGIN IMMEDIATE`
(SQLAlchemy doesn't do it for you); WAL + `busy_timeout` on
connect. The stack engine stays a pure, synchronous function.

#### Accounts, invites, admin

- **Users with OIDC identities.** `user` ← `identity` (issuer, `sub`, email). A user can later
  link more identities while signed in. **Never link by email automatically** (account takeover).
  Real OIDC providers are a config entry (issuer, client id, secret); GitHub (plain OAuth2) or
  Apple (quirky, needs a paid developer account) would need adapters.
- **Sign-up is by invite link only.** Anyone can *sign in* with the provider, but an identity
  that isn't attached to a user only becomes an account if the login started from a valid invite
  link. Without one: "you need an invite", and nothing is stored.
- **Invite links** are single-use, expire (default 7 days), carry an optional note ("for Eve")
  and can be revoked. Only a hash of the token is stored, so **the link is shown once, at
  creation**; the admin list shows every invite's status (pending / used by whom / expired /
  revoked) but can't re-display a link. Lost link → revoke and create a new one.
- **Bootstrap:** with no users, the first admin is created through a CLI command run in the
  container (`podman exec podpod podpod create-invite --admin`), which prints an admin invite
  link. No bootstrap email in configuration.
- **Admin view + API** (admins only): list users (identities, admin flag, created, last seen,
  invited by, active sessions), disable/enable a user (disabling also ends their sessions), grant
  or remove admin (never on yourself); list invites, create, revoke.
- **Sessions** are rows in SQLite (only a hash of the token is stored), referenced by an
  HttpOnly, Secure, SameSite=Lax cookie, valid 400 days and renewed on use. Disabling a user
  or signing out deletes the row.
- **CSRF:** SameSite=Lax plus an `Origin` check on every state-changing request; the API only
  accepts JSON bodies.
- **Risk to test early:** signing in from the *home-screen app* (separate cookie jar, leaves the
  app for the provider's page). It needs the real server, so it's the first thing to check on
  the deployed skeleton, before building features on top.

#### SSRF guard

The server fetches URLs that users type in, on a machine where other services listen on
loopback. Every outgoing fetch (feeds, artwork, audio, chapters) goes through one client that:

- allows only `http` and `https`;
- resolves the host itself and **refuses any address that isn't globally routable**: loopback,
  private, link-local, CGNAT, multicast, reserved, unique-local IPv6, and IPv4-mapped forms of
  those;
- **connects to the address it checked**, so DNS rebinding between check and connect doesn't
  work. The check runs at connect time, so it applies to **every redirect** too;
- ignores proxy environment variables, caps redirects (5), sets timeouts and maximum response
  sizes (feeds 20 MB, audio 1 GB).

This applies to every account, admins included.

#### Deployment

One image, `ghcr.io/ewjoachim/podpod`, built on push to `main` (calendar version + GitHub
release). It runs as a non-root user with only `/data` writable, migrates on start, and
exposes `/healthz` so the host can roll back a bad image. TLS and the public hostname are the
reverse proxy's job. Secrets (session key, OIDC client secrets) come in as environment
variables. Back up `/data/podpod.db` (SQLite online backup); **`/data/audio` doesn't need
backing up**: it can always be downloaded again. The actual deployment configuration lives
outside this repository.

**Client** (home-screen web app):

- **Stack engine** runs on the server. The client gets the projected stack (it's deterministic)
  and simply walks it while offline; it re-syncs when back online.
- **Offline writes**: position/status changes go to a small outbox in IndexedDB and are replayed
  on reconnect. Per-field LWW (§7) against one server, so no peer-to-peer merges.
- Playback per §4.6, downloads per §4.7, shell cached by a service worker.

Effort compared to §8: sync (3–4) becomes server API + auth + outbox (≈2–3), plus ≈1 for
accounts/invites/admin; CarPlay and widgets drop out; jingle matching gets easier.

## 7. Data schema

One SQLite database on the server (§6.3). Three kinds of tables: **accounts**, the **shared
catalog** (feeds and episodes, fetched once however many users subscribe), and **per-user
state** (what each user decided or did). Timestamps are ISO 8601 UTC text; ids are UUIDs.
The option-A (CloudKit) variant of this schema is in git history.

### 7.1 Accounts

```sql
CREATE TABLE user (
  id            TEXT PRIMARY KEY,
  display_name  TEXT,
  email         TEXT,                      -- last seen from the provider; display only
  is_admin      INTEGER NOT NULL DEFAULT 0,
  disabled_at   TEXT,                      -- NULL = active
  invited_by_id TEXT REFERENCES user(id),
  created_at    TEXT NOT NULL,
  last_seen_at  TEXT
);

CREATE TABLE identity (                    -- one per (provider account) linked to a user
  id             TEXT PRIMARY KEY,
  user_id        TEXT NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  issuer         TEXT NOT NULL,            -- OIDC `iss`
  subject        TEXT NOT NULL,            -- OIDC `sub`: the stable identifier
  email          TEXT,
  email_verified INTEGER NOT NULL DEFAULT 0,
  created_at     TEXT NOT NULL,
  last_login_at  TEXT,
  UNIQUE (issuer, subject)
);

CREATE TABLE session (
  token_hash   TEXT PRIMARY KEY,           -- sha256 of the cookie value; the value isn't stored
  user_id      TEXT NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  created_at   TEXT NOT NULL,
  last_used_at TEXT NOT NULL,
  expires_at   TEXT NOT NULL,
  user_agent   TEXT
);

CREATE TABLE invite (
  id            TEXT PRIMARY KEY,
  token_hash    TEXT NOT NULL UNIQUE,      -- link shown once at creation
  grants_admin  INTEGER NOT NULL DEFAULT 0,
  note          TEXT,
  created_by_id TEXT REFERENCES user(id),  -- NULL = created by the bootstrap CLI
  created_at    TEXT NOT NULL,
  expires_at    TEXT NOT NULL,
  used_at       TEXT,
  used_by_id    TEXT REFERENCES user(id),
  revoked_at    TEXT
);
```

### 7.2 Shared catalog (rebuildable from the network)

```sql
CREATE TABLE feed (
  id            TEXT PRIMARY KEY,
  url           TEXT NOT NULL UNIQUE,      -- updated on permanent (301) redirect
  etag          TEXT,
  last_modified TEXT,
  fetched_at    TEXT,
  last_error    TEXT,
  title TEXT, author TEXT, artwork_url TEXT, description TEXT
);

CREATE TABLE episode (
  id              TEXT PRIMARY KEY,
  feed_id         TEXT NOT NULL REFERENCES feed(id),
  guid_hash       TEXT NOT NULL,           -- sha1 of normalised guid (fallbacks below)
  title           TEXT NOT NULL,
  pub_date        TEXT NOT NULL,
  duration_s      INTEGER,                 -- from feed; corrected from the file once known
  enclosure_url   TEXT NOT NULL,
  enclosure_type  TEXT,
  is_video        INTEGER NOT NULL DEFAULT 0,
  itunes_episode  INTEGER,
  itunes_season   INTEGER,
  episode_type    TEXT,                    -- full | trailer | bonus
  feed_index      INTEGER,                 -- position in feed document (tie-break)
  part_index      INTEGER,                 -- parsed "2" of "2/4"
  part_total      INTEGER,                 -- parsed "4"
  group_key       TEXT,                    -- auto-detected group (§4.4)
  chapters_url    TEXT,
  description     TEXT,
  first_seen_at   TEXT NOT NULL,
  gone_from_feed_at TEXT,                  -- feeds prune old items; keep the row
  UNIQUE (feed_id, guid_hash)
);
CREATE INDEX episode_backlog ON episode(feed_id, pub_date, itunes_episode, part_index);

CREATE TABLE audio_file (                  -- the server's re-encoded copy, shared by all users
  episode_id   TEXT PRIMARY KEY REFERENCES episode(id),
  path         TEXT,                       -- under /data/audio (not backed up)
  bytes        INTEGER,
  duration_s   REAL,
  status       TEXT NOT NULL CHECK (status IN ('queued','running','done','failed')),
  error        TEXT,
  completed_at TEXT
);

CREATE TABLE job (
  id         TEXT PRIMARY KEY,
  kind       TEXT NOT NULL,                -- refresh_feed | fetch_audio | match_jingles
  payload    TEXT NOT NULL,                -- JSON
  run_after  TEXT NOT NULL,
  attempts   INTEGER NOT NULL DEFAULT 0,
  locked_at  TEXT,
  last_error TEXT
);
```

### 7.3 Per-user state ("what I decided / did")

```sql
CREATE TABLE subscription (
  id             TEXT PRIMARY KEY,
  user_id        TEXT NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  feed_id        TEXT NOT NULL REFERENCES feed(id),
  mode           TEXT NOT NULL DEFAULT 'follow' CHECK (mode IN ('follow','browse')),
  rank           TEXT,                     -- fractional index; used only when mode = follow
  sort_order     TEXT CHECK (sort_order IN ('oldest_first','newest_first')),
                                           -- NULL = mode default (follow: oldest, browse: newest)
  listen_from    TEXT,                     -- NULL = whole back catalog
  subscribed_at  TEXT NOT NULL,            -- round-robin tie-break for browse
  filters_json   TEXT NOT NULL DEFAULT '[]',
  trim_start_s   INTEGER NOT NULL DEFAULT 0, -- fallback when no intro marker matches
  trim_end_s     INTEGER NOT NULL DEFAULT 0,
  speed          REAL,                     -- NULL = user default
  hold_incomplete_groups INTEGER NOT NULL DEFAULT 0,
  paused         INTEGER NOT NULL DEFAULT 0, -- out of the stack, still subscribed
  updated_at     TEXT NOT NULL,
  UNIQUE (user_id, feed_id)
);

-- One row per episode a user has *touched*. No row = untouched.
CREATE TABLE episode_state (
  user_id         TEXT NOT NULL REFERENCES user(id) ON DELETE CASCADE,
  episode_id      TEXT NOT NULL REFERENCES episode(id),
  position_s      REAL NOT NULL DEFAULT 0,
  position_at     TEXT,                    -- LWW clock for position
  listened_s      REAL NOT NULL DEFAULT 0, -- real playback time; merge = max
  last_played_at  TEXT,
  status          TEXT CHECK (status IN ('played','dismissed')), -- NULL = open
  status_source   TEXT CHECK (status_source IN ('completed','manual')),
  status_at       TEXT,                    -- LWW clock for status
  PRIMARY KEY (user_id, episode_id)
);

CREATE TABLE group_override (              -- only overrides of auto-detection
  id              TEXT PRIMARY KEY,
  subscription_id TEXT NOT NULL REFERENCES subscription(id) ON DELETE CASCADE,
  kind            TEXT NOT NULL CHECK (kind IN ('manual','reject_auto')),
  group_key       TEXT,                    -- reject_auto: the auto group rejected
  title           TEXT,                    -- manual: display name
  member_ids      TEXT,                    -- manual: JSON array of episode ids, in order
  updated_at      TEXT NOT NULL
);

CREATE TABLE jingle (
  id              TEXT PRIMARY KEY,
  subscription_id TEXT NOT NULL REFERENCES subscription(id) ON DELETE CASCADE,
  role            TEXT NOT NULL CHECK (role IN ('intro_end','break_start','break_end')),
  fingerprint     BLOB NOT NULL,           -- log-mel frames, ~2–10 KB; any recurring audio
  duration_s      REAL NOT NULL,
  search_window_s REAL NOT NULL DEFAULT 300, -- intro_end: only look this far in
  offset_s        REAL NOT NULL DEFAULT 0,   -- start this long after the match ends
  threshold       REAL NOT NULL DEFAULT 0.6,
  updated_at      TEXT NOT NULL
);

CREATE TABLE audio_marker (                -- jingle matches on the server's copy
  episode_id TEXT NOT NULL REFERENCES episode(id),
  jingle_id  TEXT NOT NULL REFERENCES jingle(id) ON DELETE CASCADE,
  start_s    REAL NOT NULL,
  end_s      REAL NOT NULL,
  score      REAL NOT NULL,
  PRIMARY KEY (episode_id, jingle_id, start_s)
);

CREATE TABLE user_settings (
  user_id             TEXT PRIMARY KEY REFERENCES user(id) ON DELETE CASCADE,
  skip_back_s         INTEGER NOT NULL DEFAULT 15,
  skip_fwd_s          INTEGER NOT NULL DEFAULT 30,
  default_speed       REAL    NOT NULL DEFAULT 1.0,
  started_threshold_s INTEGER NOT NULL DEFAULT 30,
  prefetch_minutes    INTEGER NOT NULL DEFAULT 120, -- listening time kept on device (§4.7)
  wifi_only_downloads INTEGER NOT NULL DEFAULT 1,
  updated_at          TEXT NOT NULL
);
```

Design notes:

- **Shared catalog, per-user state.** Two users subscribed to the same feed share its fetches,
  episodes and audio files; everything that's a decision (`subscription`, `episode_state`,
  overrides, jingles, settings) has a user. Jingles belong to the subscription, so two users can
  mark different intros; `audio_marker` rows follow the jingle.
- **Episode identity is (feed, `guid_hash`)**: hash the `<guid>` (fallback: enclosure URL
  without query string, then title + pubDate). GUID instability is the #1 cause of "episodes
  reappear as new" bugs; worth a normalisation function with tests. The feed id survives a URL
  change (301), so history isn't orphaned.
- **Per-field LWW**: `position` and `status` have their own clocks, so a pause on the Mac and a
  "mark played" on the phone, replayed from two offline outboxes, don't overwrite each other.
  `listened_s` merges with `max`.
- **`rank` as a fractional index**: moving a sub writes one row. Kept (but ignored) when a sub
  switches to browse, so switching back restores its place.
- **No "browse turn" column**: the round-robin order comes from the newest completed
  `episode_state.status_at` per sub.
- **Filters as JSON on the sub**: always edited as a unit. Shape:
  `[{"field":"title","op":"not_contains","value":"Best of","action":"exclude"}]`.
- **`audio_marker` is per server copy**: offsets are only valid for the analysed file, which is
  also the file every device plays (§5, DAI trap solved by serving one copy).
- Many feeds only list their last 100–300 episodes; `gone_from_feed_at` keeps what we've seen.

## 8. Effort estimate

Unit = a focused session (~half a day) with Claude writing most of the code and you driving
Xcode and testing on device. Assumes you're comfortable reading Swift but not a seasoned iOS dev.

| Feature | Effort | Risk | Notes |
|---|---|---|---|
| App skeleton, feed fetch/parse, subscribe by URL, sub episode lists | 2–3 | low | Feed parsing edge cases are a long tail |
| Search (iTunes API) + OPML import | 0.5–1 | low | |
| **StackEngine** (pure, tested) + Stack screen | 2–3 | low tech / **high design** | The product. Write the tests first. |
| Started/played thresholds, never-abandon, undo | 0.5 | low | Falls out of the state model |
| Modes, `listen_from`, lock | (in StackEngine) | low | |
| Filters (+ "why hidden" display) | 1 | low | |
| Groups: auto-detect + manual + hold-incomplete | 1.5–2 | medium | Heuristics are noisy; needs real feeds as fixtures |
| Playback core: background, remote commands ±skip, smart rewind, interruptions, Bluetooth, per-sub speed | 2–3 | medium | Interruption/route-change edge cases |
| Downloads (background session, retention) | 1.5–2 | medium | |
| Fixed trims | 0.5 | low | |
| Jingle matching (intro + ad bumpers) | 3–5 | medium-high | DSP threshold tuning |
| Transcript + LLM ad detection | 5+ | high | Experiment |
| iCloud sync with CKSyncEngine | 3–4 | **medium-high** | The hardest *correctness* work; needs two real devices |
| Mac app (sidebar layout, same engine) | 1–2 | low-medium | More if you want it polished |
| Widget + Control Center control + "Play my stack" intent | 1 | low | |
| CarPlay | 1–2 | entitlement | Code is small; waiting on Apple isn't |

**MVP (daily-drivable on iPhone):** skeleton + search + StackEngine + thresholds + modes +
filters + playback + trims + streaming ≈ **9–13 sessions**. Everything listed ≈ 30–40.

### Suggested milestones

0. **M0 — platform spike** (≈1 session, mostly testing on the phone and in the car): run
   [podpod-spike](https://github.com/ewjoachim/podpod-spike) and decide A or B (§6.1). The estimates below are for A;
   §6.3 says what changes for B.
1. **M1 — "I use it every day"** (iPhone only, streaming, no sync): everything in the MVP line.
   Design the synced/local split from day one even though sync isn't wired yet.
2. **M2 — "it's mine everywhere"**: downloads, groups, CloudKit sync, Mac app.
3. **M3 — "it's nice"**: CarPlay, widgets, jingle matching.
4. **M4 — experiments**: transcript-based ad detection, DAI position re-anchoring, silence trimming.

## 9. Practical prerequisites & risks

- **Option A only: Apple Developer Program ($99/yr) is required**, even without sync. Three independent reasons:
  CloudKit doesn't work with a free account; **CarPlay** needs the
  `com.apple.developer.carplay-audio` entitlement, which you request from Apple and which must be
  in a provisioning profile you can only create with a paid account (per Apple's guide, even the
  CarPlay *Simulator* won't recognise an audio app without such a profile); and free-provisioned
  apps expire after 7 days, so you'd reinstall from Xcode every week. Free is fine for M1
  prototyping on your own phone, but not beyond.
- **This cloud session can't build iOS apps** (Linux, no Xcode). Do the build/run loop with
  Claude Code on your Mac. Keep `StackEngine` a plain Swift package so its tests also run on Linux
  and in CI.
- **CarPlay** entitlement: request it early (CarPlay contact form, accept the entitlement
  addendum); turnaround is unpredictable.
- **Option A: background feed refresh is best-effort** (iOS decides when `BGAppRefreshTask`
  runs). That's fine: you don't want "new" notifications, and the stack refreshes when you open
  the app. Option B refreshes on the server.
- **Option B: Safari's web-app behaviour can change with iOS releases.** Re-run the spike's
  key tests after each major iOS update.
- **Feed quality**: unstable GUIDs, wrong durations, multi-part episodes with identical
  timestamps, feeds that rewrite titles. Build a fixtures folder of real feeds early.

## 10. Open questions

- **Q1 — resolved:** browse always comes after follow, unranked, round-robin, newest first.
  Remaining question: if browse starves in practice, which escape hatch do you want (§4.3)?
- **Q2 — manual play of a follow-mode episode out of order** (e.g. ep 12 while 9–11 are
  unplayed): should completing it lock onto that sub? Proposed: yes (it's a completion like
  any other), but 9–11 stay ahead of 13 in its backlog.
- **Q3 — Unfinished ordering**: most-recently-played first (proposed: "resume what I just
  paused") or by sub rank?
- **Q4 — Mac role**: full listening device, or mostly a management console (reorder, filters,
  marking jingles on a big waveform)? Changes how much Mac UI polish is worth.
- **Q5 — Group contiguity**: a series released over weeks with standalone episodes in between:
  play the series contiguously (proposed) or interleave by date?
