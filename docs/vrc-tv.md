# /vrc/tv/: playlists for the VRChat world's theater

The theater in the wirenook.net world (the `wirenook-world` module of
cass-avatar) plays the YouTube playlists in `data/playlists.toml`. Its list
follows the playlists on YouTube without a world upload. This page records
how that works, why it works that way, and the format the world reads.

## The constraint

A VRChat world cannot make a `VRCUrl` from a string while it runs. The
constructor only runs in the editor
([External URLs](https://creators.vrchat.com/worlds/udon/external-urls)), so
a world can play only URLs baked in at build time and URLs a player types. A
list that changes after upload therefore needs URLs whose *targets* change.

## What was considered

- **A baked YouTube playlist URL.** Without `v=`, yt-dlp reads the whole
  playlist. Whichever video VRChat then picks, it is the same one every time.
  yt-dlp does not read `index=` from the URL (it picks entries with
  `--playlist-items`). With `watch?v=X&list=Y`, VRChat plays X only; that
  has been VRChat's behaviour since its June 2023 fix
  ([Canny](https://feedback.vrchat.com/feature-requests/p/add-no-playlist-to-ytdl-arguments-for-url-resolution)).
  So this URL gives you at most the first video, and loads slowly.
- **A player that expands playlists itself.** None does at run time.
  VizVid ("Load Playlist from YouTube", public playlists only) and YamaPlayer
  import a playlist in the editor. The import is a snapshot that goes stale.
- **Slots on this site.** A slot is a page at a fixed URL that sends the
  viewer on to whichever video is in that position today. GitHub Pages cannot
  answer with a 302. yt-dlp's generic extractor does follow
  `<meta http-equiv="refresh">`. This was checked with yt-dlp 2026.12.06: a
  slot page resolved to its YouTube video. wirenook.net is not on VRChat's
  [video allowlist](https://creators.vrchat.com/worlds/udon/video-players/www-whitelist/).
- **String loading** of a list. `*.github.io` is on the
  [string-loading allowlist](https://creators.vrchat.com/worlds/udon/string-loading/),
  with `gist.githubusercontent.com`, `pastebin.com`, `*.vrcdn.cloud` and
  `*.disbridge.com`. `raw.githubusercontent.com` and wirenook.net are not.
  cassidyprather.github.io redirects to wirenook.net, because the site has a
  custom domain. The docs do not say whether the loader follows that
  redirect. Downloads are limited to one every five seconds.

## The design

When the world is built, its generator reads
`https://wirenook.net/vrc/tv/playlists.json`. For each playlist it bakes:

1. **the snapshot**: every video as a plain
   `https://www.youtube.com/watch?v=<id>` VRCUrl, with its id and title.
   These are trusted URLs that play for everyone, on every platform.
2. **slots**: `https://wirenook.net/vrc/tv/<key>/<n>/` for n = 1..S, with
   headroom past the snapshot's count.

When the world loads, it string-loads `playlists.json`:

- **If the load succeeds**, the world shows the live list. To play a video,
  it uses the snapshot URL when the video's id is in the snapshot. It uses
  slot `n` only when the video is new since the upload.
- **If the load fails**, the world shows the snapshot. This happens when the
  viewer has not enabled "Allow Untrusted URLs". The world behaves as an
  ordinary baked playlist.

### Caveats

- A slot is an untrusted URL. Every viewer who should see a new video needs
  "Allow Untrusted URLs" turned on. In Public and Group Public instances, the
  world's "Video Player Allowed Domains" (vrchat.com, My Worlds, Edit World
  Info) must also list `wirenook.net`. One report says that list holds 10
  domains. The video player is synced, so a viewer without the setting sees
  an error when someone else plays a slot. The snapshot-first rule keeps
  slots to videos that are new.
- The allowlist page says "the resolved URL must match an allowlisted
  domain". It is not clear whether VRChat checks the slot URL or the YouTube
  URL it resolves to. **Test in the client, on PC and on Quest**, before
  relying on slots. VRChat's yt-dlp is a modified build. Quest has had a
  resolver "similar to the one we use on PC" since
  [2023.3.1](https://docs.vrchat.com/docs/vrchat-202331).
- Slot `n` is a position, not a video. Reordering the playlist moves what a
  slot plays. The world must read `n` from the live JSON just before it plays.
  A late joiner resolves the synced slot URL again, and a deploy in between
  can change the answer.
- A playlist must be public or unlisted.
- A change reaches the site within about 70 minutes: the hourly check, then
  a deploy, then about 10 minutes of Pages caching. A playlist longer than
  the slots baked into the world needs an upload to play past them. Adding a
  playlist also needs an upload.
- `hugo --minify` removes the quotes around `http-equiv="refresh"`, and
  yt-dlp's pattern needs them. That is why the slots are written by
  `tools/playlists.py` into `static/` rather than by a template. Keep them out
  of anything that minifies.

## The format

`tools/playlists.py pull` writes `static/vrc/tv/`. This directory is
generated at deploy time and never committed:

```
/vrc/tv/playlists.json
/vrc/tv/<key>/<n>/index.html    n = 1..count, in playlist order
```

`playlists.json`, UTF-8:

```json
{
 "version": 1,
 "updated": "2026-12-09T07:07:55Z",
 "playlists": [
  {
   "key": "music",
   "label": "Music",
   "id": "PL...",
   "url": "https://www.youtube.com/playlist?list=PL...",
   "slots": "https://wirenook.net/vrc/tv/music/",
   "count": 182,
   "items": [
    {"n": 1, "id": "fOT0BUpITw8", "title": "...", "slot": "https://wirenook.net/vrc/tv/music/1/"}
   ]
  }
 ]
}
```

- `version` changes only when a world already uploaded could misread the
  file. Adding a field does not change it.
- `key` is the URL piece the world bakes, so it never changes.
- `items` lists videos in playlist order. Private and deleted videos are left
  out, so `n` counts only playable videos.
- A slot that does not exist answers 404. A slot page contains only
  `<meta http-equiv="refresh" content="0; url=https://www.youtube.com/watch?v=<id>">`,
  plus a title and a link.

## Running it

```sh
python tools/playlists.py pull     # write static/vrc/tv/ from YouTube
python tools/playlists.py check    # compare YouTube with the live copy
```

`.github/workflows/deploy.yml` runs `pull` before Hugo. If YouTube fails to
return a playlist, the deploy keeps the live copy of it.
`.github/workflows/playlists.yml` runs `check` every hour and starts a deploy
when the two differ.
