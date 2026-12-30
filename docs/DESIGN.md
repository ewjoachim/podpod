# podpod — design doc

Web app + server, invite-only accounts · used from iPhone and Mac · Mockups:
[`mockups.html`](./mockups.html) (they predate the web-app decision and the pivot date: ignore
CarPlay, the widget and follow/browse)

This describes the target. §8 says what's built and what isn't.

## 1. Why

Apple Podcasts makes the wrong things its center: discovery, "new", recommendations. I need
**one predictable listening stack**: everything I'm subscribed to that I haven't heard yet, in an
order that I control and that doesn't move around between launches.

Specific failures this app fixes:

| Apple Podcasts problem | podpod answer |
|---|---|
| No single list of everything unplayed; favors recent over catch-up | **The Stack** is the home screen and lists *all* eligible unplayed episodes, deterministically ordered |
| "Keeping up" and "exploring the back catalog" are treated the same | Each show has a **pivot date**: after it, episodes play in order and come first; before it, they're filler, newest first (§4.3) |
| Multi-part releases (1/4, 2/4…) get lost or played out of order | **Groups**: auto-detected + manual, played contiguously and in order, never preempted (§4.4) |
| One accidental second of playback marks things as started/played | **Thresholds**: "started" needs ≥30 s of real playback; "played" needs reaching the end (§4.2) |
| Stopping midway = the app thinks I moved on | **Nothing is ever inferred as abandoned.** An unfinished episode keeps its place near the top until I finish it or explicitly dismiss it (§4.3) |

### Non-goals

Video podcasts (filtered out entirely), recommendations, charts, "new episodes" feeds, social
features, native apps, notifications on new episodes.

### Why not an existing app

Castro (inbox/queue triage), Overcast (priority podcasts + smart playlists) and Pocket Casts
(filters + Up Next) each cover ~40 % of this. None do backlog-locking, group atomicity or
"never assume abandoned". So building is justified.

## 2. Glossary

- **Subscription (sub)**: a show I listen to, with my settings (rank, pivot date, filters, trims).
- **Pivot date**: splits a show in two. By default, the moment I subscribed.
- **New side**: episodes published on or after the pivot. Played oldest first.
- **Old side**: episodes published before the pivot. Played newest first, as filler.
- **Eligible episode**: belongs to an active sub, isn't older than the sub's age limit (§4.3),
  passes its filters, is audio, and is neither played nor dismissed.
- **In progress**: eligible and has ≥ `started_threshold` (default 30 s) of *actual* playback.
- **Item**: the unit the scheduler moves through — a single episode, or a whole group.
- **Current show**: the show I last listened to for at least `started_threshold`. The stack stays
  on it while it has new-side episodes. Derived, never stored (§4.3).

## 3. Product shape

```
┌──────────── Stack (home, the app) ────────────┐
│ Now playing card                               │
│ Up next     (current show, then unfinished     │
│              ones, then by rank)               │
│ Older       (shows take turns, newest first)   │
└────────────────────────────────────────────────┘
   │ toolbar: [Subscriptions] [Settings]  ← everything else is peripheral
   ├── Subscriptions: reorder (drag), add (search / URL / OPML)
   │     └── Subscription: Unplayed (stack order) · Played (newest first) · Hidden
   │           └── Settings: pivot, age limit, filters, trims, jingles, groups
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

The new side plays **oldest first**, the old side **newest first**. There is no per-show sort
setting: moving the pivot covers it (pivot at the beginning = the whole show in order).

Key: `pub_date`, then `itunes:episode`, then parsed part index ("2/4"), then feed position. The
tie-breakers matter: multi-part releases often share an identical `pubDate` to the second, and
feeds list them in arbitrary order.

**Groups always play in part order, on both sides.** Group members are pulled together into one
item, so a series released over weeks, interleaved with standalone episodes, is played
contiguously. On the new side a group is placed by its *oldest* remaining member's date, on the
old side by its *newest*. A group that straddles the pivot belongs entirely to the new side:
part 3 is no use without part 1.

The sub's "Unplayed" list uses the same order as the stack, so the two views never disagree.

### 4.3 The Stack algorithm

Each sub has three settings that matter here:

- **Rank**: every sub has one. I order the list.
- **Pivot date** (`pivot_at`): the moment I subscribed by default, or the beginning, or a given
  episode. It never moves by itself, so an episode never changes side unless I move the pivot.
- **Age limit** (`oldest_at`), none by default: old-side episodes published before it are left
  out. Setting it to the pivot means "no old episodes at all". It doesn't affect the new side.

What plays next, in order:

1. **The current show**: its unfinished episodes, then its new side. I stay on it until that's
   empty, even if a higher-ranked show publishes.
2. **Shows with an unfinished episode**, by rank. Each one brings its unfinished episode, then
   the rest of its new side: resuming a show means being back on it.
3. **The new side of every other show**, by rank.
4. **Old sides**, only when all of the above is empty. Shows take turns **round-robin**, one item
   each: the show I completed an episode of least recently goes first, rank breaks ties. An
   episode that arrives meanwhile goes next, but never cuts off the one playing.

**Groups** stay together on either side: after part 1, part 2 is next, before anything else.

**Picking an episode by hand is how I change shows.** After 30 s of listening its show is the
current one. If I left another show in the middle of an episode, that episode waits in step 2.

New and old sides differ on purpose. The new side is catching up, so staying on one show makes
sense. A back catalog may never run out, so staying there would mean hearing one show for months.

```text
build_stack(subs, episodes, states, groups):
  E             = eligible episodes
  unfinished(s) = E ∩ s where listened_s ≥ threshold, ORDER BY last_played_at DESC
  new(s)        = (E ∩ s, on or after the pivot) − unfinished, groups folded, oldest first (§4.2)
  old(s)        = (E ∩ s, before the pivot)      − unfinished, groups folded, newest first

  p       = most recently played episode with listened_s ≥ threshold, finished or not
  current = sub(p)
  block(s) = for each e in [p if in s] ++ unfinished(s):
                 e if unfinished, then the remaining members of its group, in part order
          ++ new(s)

  ranked = subs ORDER BY rank
  turns  = subs ORDER BY last_completed_at(s) ASC NULLS FIRST, rank

  return block(current)
       ++ concat(block(s) for s in ranked, s ≠ current, unfinished(s) ≠ ∅)
       ++ concat(new(s)   for s in ranked, s ≠ current, unfinished(s) = ∅)
       ++ interleave(old(s) for s in turns)          -- S1[0], S2[0], S3[0], S1[1], …
     without repeating an item
```

Everything here is derived from subscriptions and `episode_state`, so there's no "current show"
or "whose turn" state to store or corrupt.

Properties I want to hold (they become the unit tests):

1. **Deterministic**: same data ⇒ same stack, on every device, every launch.
2. **Only three things move the stack**: new episodes arriving, me playing/marking, me
   reordering/reconfiguring.
3. **What I just paused is first** when I come back, however long I was away.
4. **Unfinished episodes are never lost**: they stay ahead of every show I'm not in the middle of.
5. Only listening changes the current show; marking an episode played or dismissed doesn't.
6. **No old-side episode is ever ahead of a new-side one**, except unfinished episodes and the
   rest of a group I'm in.

What this gives:

| I want | Setting |
|---|---|
| Keep up with a show, and hear older episodes when there's nothing new | default |
| Keep up, never hear older episodes | age limit = pivot |
| Older episodes, but not the ones from before 2020 | age limit = 2020 |
| A story from the start | pivot = the beginning |
| "Catch me up" after falling behind | pivot = now; what I skipped joins the old side |

**A long story keeps me on it.** With the pivot at the beginning, a 200-episode show stays current
until it's drained or I pick something else. Its rank decides when I first reach it. Once I leave
it mid-episode, step 2 brings it back ahead of higher-ranked shows I haven't started; dismissing
that episode drops the show back to its rank.

**Manual play** (picking an episode from a sub's list) doesn't change the ranking. Episodes hidden
by the age limit or a filter can still be played this way.

**Import** uses the default like any other subscription: back catalogs of 30 shows are harmless
on the old side.

#### Examples (to become tests)

Tech (rank 1) has T1, T2 new; Story (2) has S1–S200 new, pivot at the beginning; Science (3) has
C1, C2 new; History (4) has nothing new. Tech, Science and History also have old episodes: t9, t8…
c9, c8… h9, h8… `½` = unfinished. Each case stands alone.

| Situation | Stack |
|---|---|
| Nothing played | T1 T2 S1…S200 C1 C2, t9 c9 h9 t8 c8 h8… |
| T1, T2, S1–S5 finished in that order, T3 arrives | S6…S200 T3 C1 C2, old… |
| Same, then halfway through S6, I tap C1 | C1 C2 S6½ S7…S200 T3, old… |
| Nothing new anywhere; History completed longest ago, then Science; t9 playing | t9½ h9 c9 t8 h8 c8… |
| Same, C3 arrives | t9½ C3 h9 c9 t8…; once C3 is finished: h9 t8 c9… |
| Sampled h9, C1, then T1, one minute each | T1½ T2 C1½ C2 h9½ S1…S200, old… |

### 4.4 Groups

Auto-detection, run on the server after each feed refresh:

1. Parse part markers from titles: `(\d+)\s*/\s*(\d+)`, `part(ie)?\s*(\d+)`, `épisode\s*(\d+)\s*(sur|/)\s*(\d+)`, `[IVX]+$`…
2. `group_key` = title with the marker stripped, lowercased, punctuation-normalized.
3. Episodes sharing `group_key` (and compatible `part_total`) in the same sub form a group,
   **even when released weeks apart**.
4. Fallback signal: ≥2 episodes with identical `pubDate` and a common title prefix ≥ 60 %.

Manual overrides: "Group these…" multi-select, and "Not a group" to reject a false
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
  steering wheel, AirPods, Bluetooth. Physical buttons that only send "next" / "previous"
  (steering wheels, AirPods gestures) skip within the episode too.
- **Auto-advance** happens only when an episode *ends on its own*: the next stack item starts.
  No button does it.
- **No "next episode" button on remote surfaces.** In this design "next" would mean "not this
  one right now", which leaves it in Unfinished. That's rare, and it's a decision to make on the
  phone, not on a steering wheel.
- Media Session `seekbackward`/`seekforward`, **plus** `previoustrack`/`nexttrack` mapped to
  −15/+30 s, and `seekto` so the lock screen's progress bar can be dragged. The spike (§6.1) showed the lock screen keeps the ±skip icons even with the
  track handlers set, and without them AirPods' double/triple press does nothing.
- **±10 s on the lock screen, because that's what iOS draws.** A page can't change the icons or
  the requested interval; jumping 15/30 s under a "10" icon is possible but confusing. AirPods and
  steering-wheel buttons have no icon, so they get −15/+30 s.

Also:

- One `<audio>` element reused for every episode (swapping `src` on `ended` is what keeps
  auto-advance alive in the background), `navigator.audioSession.type = 'playback'` where
  available.
- **Smart rewind on resume**, scaled by pause length: < 1 min → 3 s, < 1 h → 10 s, else 20 s.
- Interruptions (calls, Siri) pause and resume with smart rewind; headphones unplugged → pause.
- Per-sub speed (default global). Per-sub **start rule** and **end trim** (§5); "played" at
  `duration − trim_end`.
- Sleep timer later.

### 4.7 Downloads

Keep the next **2 hours of listening** on the device (`prefetch_minutes`, default 120), whatever
the number of episodes that takes. Delete played files after 24 h. Streaming works when not downloaded. No video enclosures. There's no Wi-Fi-only option: Safari
doesn't tell a page which kind of connection it's on.

The prefetch window, walking the stack from the top:

```text
budget = prefetch_minutes
for item in stack:                       -- in stack order, groups as their parts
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
- Storage stays bounded by time too: 2 h is ≈120–230 MB at typical bitrates (≈60 MB if the
  server re-encodes to ~64 kbps, §6.3).

Downloads are only for listening offline and saving data, so they don't have to happen in the
background. The stack is deterministic and changes slowly, so filling the window **every time
the app is opened or playing** covers nearly everything: the next items were usually fetched
on the previous open. The only miss is an episode published while the app was closed,
when you then open it with no signal.

Mechanism: foreground `fetch` into IndexedDB/OPFS, played from a `blob:` URL. That avoids
answering Safari's byte-range requests from a service worker, a well-known gotcha. Offline
playback must only walk downloaded items: one that isn't saved fails right away.

Downloads come from the server's copy, not the podcast's host: most hosts send no CORS headers, so
a page can play their audio but can't fetch the file to keep it.

### 4.8 Add podcasts

Search via the iTunes Search API (`itunes.apple.com/search?media=podcast&term=…`, no key, returns
`feedUrl`), paste a feed URL, or import OPML. Caveat: Apple-exclusive / Apple Podcasts
Subscriptions (paid) shows have no public RSS — they're unreachable for any third-party app.

**Import from Apple Podcasts: via a Shortcut** (the route other apps use; Apple Podcasts has no
OPML export). The shortcut runs *Get Podcasts from Library*, then *Get Details of Podcast →
Feed URL* for each show, and hands the list to podpod:

- It opens `https://<podpod>/import#feeds=<url-encoded list>` (a fragment, so the list never
  reaches server logs). One show per line, `<feed URL> <title>`; Apple-only shows have no URL.
  The same page takes an OPML file.

Import screen: list each show by title, with its episode count once imported. Shows with no feed
URL are listed as "can't import". Imported shows get the default pivot (now), ranked in import
order after existing ones, ready to re-rank. The import page explains how to build the shortcut;
an iCloud link to it should replace that.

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
   first ~10 min (numpy, on the server; cheap), and if the match score passes the threshold, start
   playback at the jingle's end. Generalizes to *ad-break bumpers*: if a show uses a stinger
   before and after its ad breaks, mark both and skip between them. Effort: 3–5 sessions,
   mostly threshold tuning; risk: shows that vary their music.
4. **Transcript + LLM** (stretch): transcribe on the server, then classify segments ("this
   episode is brought to you by…"). Feasible, but heavy for a small server. Experiment.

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

**DAI and positions**: two downloads of the same episode may carry different ads, so the same
`position_s` could point to different content. The server therefore downloads each episode once
and serves that copy to every device: positions and markers stay valid.

## 6. Platform & tech stack

### 6.1 The decision: a web app plus a small server

Decided 2026-12-29. The alternative was a native Swift app with iCloud sync and no server. One
question separated them: **does a home-screen web app keep playing, skipping and auto-advancing
on a locked iPhone?** A throwaway page answered it. Its code is in this repository's history:
`git show c88090b^:spike/app.js`.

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

**For the player**, handled in the spike's code, mostly as precautions rather than problems seen
on the phone:

- Changing `src` on the `<audio>` element fires a `pause` event. Tell it apart from a pause we
  didn't ask for (call, Siri, headphones), which is the only sign of an interruption.
- iOS can resume by itself after an interruption, without our `play()`: apply the smart rewind on
  `playing` too, not just on our own play button.
- Set `currentTime` again on `loadedmetadata`: setting it right after `src` doesn't always stick.
- `play()` can be refused (`NotAllowedError`): handle it and show a play button.
- iOS can kill the page in the background: save the position every few seconds and on pause, not
  on exit.
- Call `setPositionState` after loading, seeking and speed changes, or the lock screen's progress
  bar is wrong.
- Seeking needs a server that answers byte-range requests.
- The home-screen app and Safari have separate storage, so downloads in one don't exist in the
  other. Safari also deletes a site's data after 7 days without a visit; home-screen apps are
  exempt.
- When testing locally, `python3 -m http.server` ignores range requests: seeking silently goes back
  to 0:00.
- Service worker: network first for the app shell, cache as the offline fallback, audio left out
  (§4.7).

**Still untested**, to check with the real player:

- **The car.** Expected to behave like AirPods and the lock screen, but: it may show ⏮/⏭ instead of
  ±skip (harmless, they're mapped), connecting may pause playback, and Siri can't target a web app.
- **Resuming hours later.** iOS may have killed the page, so the car or AirPods may not restart it.
  Tapping play on the phone first is acceptable.
- **Long locked playback** (40+ min).

Safari's behaviour can change with iOS releases: re-run the key tests after each major update.

### 6.2 Why not native

- **Given up**: a CarPlay app (the Now Playing screen is enough, since the stack decides what's
  next), background downloads (§4.7), widgets, 15/30 s skip icons.
- **Gained**: no sync engine (one database on the server), scheduled feed refresh, one audio copy
  for every device, a single UI for iPhone and Mac, no $99/yr developer account, no Xcode.
- **Cost**: running a server.
- **Way back**: if web playback disappoints, a thin native player can use the same server API.

The full native design is in git history.

### 6.3 Architecture

Self-hosted as a single container. *Planned* marks what isn't built yet.

| Concern | Choice | Why |
|---|---|---|
| Backend | **FastAPI** on granian (ASGI) | JSON API + background jobs + file serving; OpenAPI → generated TS types for the client |
| Database | **SQLite**, **SQLAlchemy 2 async** + `aiosqlite`, **Alembic** | One file, WAL, consistent online backups, nothing else to run. Async because the job loop shares the event loop: a sync query waiting on `busy_timeout` would freeze the server |
| Background work | A loop inside the app process (hence one worker) refreshes feeds every 30 min. *Planned*: audio downloads, jingle matching | No Redis/Celery, no second container |
| HTTP client | httpx with the SSRF guard below | Fetches feeds, and later audio, for users |
| Audio (*planned*) | Download once, serve the original file; numpy for jingle matching | Re-encoding with ffmpeg (mono ~64 kbps) is optional, later: smaller files, reliable seeking in VBR MP3s |
| Login | **OIDC** (authorization code + PKCE) via Authlib; Google first | Providers are configuration; identities are (issuer, `sub`) |
| Frontend | **TypeScript + Vite + Svelte 5** (no SvelteKit). *Planned*: service worker, IndexedDB | Home-screen app; same origin as the API; offline later |
| Static + audio serving | `StaticFiles` (hashed assets, long cache). *Planned*: `FileResponse` for audio (range requests) behind the session check | One process serves everything |
| Tooling | uv, ruff, ty, prek, pytest, Renovate, digest-pinned images, SHA-pinned Actions | |

**Async SQLAlchemy rules:** every relationship is `lazy="raise"` (a forgotten eager load fails
in tests, not intermittently in production); every transaction starts with `BEGIN IMMEDIATE`
(SQLAlchemy doesn't do it for you); WAL + `busy_timeout` on
connect. The stack engine stays a pure, synchronous function.

#### Accounts, invites, admin

- **Users with OIDC identities.** `user` ← `identity` (issuer, `sub`, email). *Planned*: linking
  more identities while signed in. **Never link by email automatically** (account takeover).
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
  container (`podpod create-invite --admin`), which prints an admin invite
  link. No bootstrap email in configuration.
- **Admin view + API** (admins only): list users (identities, admin flag, created, last seen,
  invited by, active sessions), disable/enable a user (disabling also ends their sessions), grant
  or remove admin (never on yourself); list invites, create, revoke.
- **Sessions** are rows in SQLite (only a hash of the token is stored), referenced by an
  HttpOnly, Secure, SameSite=Lax cookie, valid 400 days and renewed on use. Disabling a user
  or signing out deletes the row.
- **CSRF:** SameSite=Lax plus an `Origin` check on every state-changing request; the API only
  accepts JSON bodies.
- **To check on the phone:** signing in from the *home-screen app*. It has its own cookies,
  separate from Safari's, and leaves the app for the provider's page.

#### SSRF guard

The server fetches URLs that users type in, on a machine where other services listen on
loopback. Every fetch the server makes of a user-supplied URL (feeds today; audio and chapters
later) goes through one client that:

- allows only `http` and `https`;
- resolves the host itself and **refuses any address that isn't globally routable**: loopback,
  private, link-local, CGNAT, multicast, reserved, unique-local IPv6, and IPv4-mapped forms of
  those;
- **connects to the address it checked**, so DNS rebinding between check and connect doesn't
  work. The check runs at connect time, so it applies to **every redirect** too;
- ignores proxy environment variables, caps redirects (5), sets timeouts and maximum response
  sizes (feeds 20 MB; planned for audio: 1 GB).

This applies to every account, admins included.

Artwork isn't fetched by the server: the browser loads it straight from the podcast's host, which
therefore sees the listener's IP address (but no referrer).

#### Deployment

One image, `ghcr.io/ewjoachim/podpod`, built on push to `main` (calendar version + GitHub
release). It runs as a non-root user with only `/data` writable, migrates on start, and
exposes `/healthz` so the host can roll back a bad image. TLS and the public hostname are the
reverse proxy's job. Secrets (session key, OIDC client secrets) come in as environment
variables. Back up `/data/podpod.db` (SQLite online backup); **`/data/audio` doesn't need
backing up**: it can always be downloaded again.

#### Client (*planned*)

- **Stack engine** runs on the server. The client gets the projected stack (it's deterministic)
  and simply walks it while offline; it re-syncs when back online.
- **Offline writes**: position/status changes go to a small outbox in IndexedDB and are replayed
  on reconnect. Per-field LWW (§7) against one server, so no peer-to-peer merges.
- Playback per §4.6, downloads per §4.7, shell cached by a service worker.

## 7. Data schema

One SQLite database on the server (§6.3). Three kinds of tables: **accounts**, the **shared
catalog** (feeds and episodes, fetched once however many users subscribe), and **per-user
state** (what each user decided or did). Timestamps are ISO 8601 UTC text; ids are UUIDs.

**Tables that exist are defined in [`models.py`](../server/podpod/models.py)**: `user`,
`identity`, `session`, `invite`, `feed`, `episode`, `subscription`. This section only covers what
is still to build.

### 7.1 Shared catalog: audio

```sql
CREATE TABLE audio_file (                  -- the server's copy, shared by all users
  episode_id   TEXT PRIMARY KEY REFERENCES episode(id),
  path         TEXT,                       -- under /data/audio (not backed up)
  bytes        INTEGER,
  duration_s   REAL,
  status       TEXT NOT NULL CHECK (status IN ('queued','running','done','failed')),
  error        TEXT,
  completed_at TEXT
);
```

`audio_file.status` doubles as the download queue, so there's no separate job table.

### 7.2 Per-user state ("what I decided / did")

```sql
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
  default_speed       REAL    NOT NULL DEFAULT 1.0,
  started_threshold_s INTEGER NOT NULL DEFAULT 30,
  prefetch_minutes    INTEGER NOT NULL DEFAULT 120, -- listening time kept on device (§4.7)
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
- **`rank` as a fractional index**: moving a sub writes one row.
- **No "whose turn" column**: the round-robin order comes from the newest completed
  `episode_state.status_at` per sub.
- **Filters as JSON on the sub**: always edited as a unit. Shape:
  `[{"field":"title","op":"not_contains","value":"Best of","action":"exclude"}]`.
- **`audio_marker` is per server copy**: offsets are only valid for the analysed file, which is
  also the file every device plays (§5).
- Many feeds only list their last 100–300 episodes; `gone_from_feed_at` keeps what we've seen.

## 8. Status and roadmap

**Built**: sign-in with Google, invite links, admin view; subscribe by feed URL, reorder, episode
lists; pivot date and age limit; import from Apple Podcasts and OPML; feed refresh.

**Next**, in order:

1. **Episode state and the stack engine**: `episode_state`, thresholds, undo, §4.3. A pure
   function, tests first. This is the product.
2. **Playback and audio**: server-side copy, player, remote buttons, smart rewind, trims, offline.
3. **Groups, filters, jingle matching.** Groups and jingles need real feeds and tuning.

Unscheduled: podcast search (§4.8), transcript-based ad detection, silence trimming.

## 9. Risks

- **iOS releases can break web playback** (§6.1).
- **Feed quality**: unstable GUIDs, wrong durations, multi-part episodes with identical
  timestamps, feeds that rewrite titles. Build a fixtures folder of real feeds early.
- **Group detection is noisy**: heuristics on titles will need manual overrides.

## 10. Open questions

Numbers are kept from earlier versions; missing ones are resolved.

- **Q5 — Group contiguity**: a series released over weeks with standalone episodes in between:
  play the series contiguously (proposed) or interleave by date?
