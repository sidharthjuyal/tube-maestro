# API research

Official Google docs, fetched 2026-12-01 through a page-fetching agent. Pages showed no
"last updated" line where checked. Items marked **unverified** are not settled by the docs read.

## Feasibility and quota

Three daily buckets, reset at midnight Pacific: **10,000 general units**, **100 `search.list`
calls**, **100 `videos.insert` calls**. Invalid requests cost at least 1 unit. Each extra page is
charged again.

| Need | Method | Cost | Notes |
|---|---|---|---|
| Channel overview | `channels.list` (`mine=true`) | 1 | |
| List own videos | `channels.list`, `playlistItems.list` on uploads playlist, `videos.list` | 3 per page | Docs don't say private videos appear in the uploads playlist; a live check on 2026-12-01 showed they do. Batch limit for `videos.list` ids is not stated; the tool uses 50. |
| Per-video stats | `videos.list` | 1 | |
| Public search | `search.list` | 1 call (search bucket) | Max 50 results per page. |
| Analytics | `reports.query` (`ids=channel==MINE`) | see conflicts | 48-72 h latency. |
| Edit video metadata / privacy / schedule | `videos.update` | 50 | |
| Upload | `videos.insert` | 1 call (upload bucket) | Max 256 GB. |
| Thumbnail | `thumbnails.set` | 50 | JPEG/PNG, max 50 MB (raised from 2 MB on 2026-09-14). |
| Playlist create / update | `playlists.insert` / `update` | 50 | |
| Playlist add video | `playlistItems.insert` | 50 | |
| Playlist remove video | `playlistItems.delete` **only** | 50 | `playlistItems.update` cannot remove. |
| Channel description / keywords / language | `channels.update` (`brandingSettings`) | 50 | |

### Not possible

- **Channel name:** changing `brandingSettings.channel.title` returns `channelTitleUpdateForbidden`.
- **Handle, profile picture:** not in the settable properties of `channels.update`. No page states
  this outright.
- **Video audio language** (`defaultAudioLanguage`): not in the settable list of `videos.update`.
  `defaultLanguage` (metadata language) is settable.

## Write gotchas

- **Omitted fields are erased** on `videos.update`, `channels.update`, `playlists.update` and
  `playlistItems.update`. Every update must read, merge, then write the whole part.
- `videos.update` on `snippet` requires `title` and `categoryId`.
- Limits: video title 100 chars, description 5000 bytes (no `<` `>`), tags 500 chars total;
  channel description 1000 chars, keywords 500 chars total.
- `publishAt`: only with `privacyStatus=private`, only on a never-published video. A past time
  publishes **immediately**.
- Uploads: since 2026-11-02, unverified API projects are **no longer locked to private**, and
  `privacyStatus` **defaults to public** if unset. Always set `private` explicitly and read it back.
- `notifySubscribers` defaults to true. Docs don't say how it interacts with scheduled publishing.
- `hasPaidProductPlacement` is not listed as settable on `videos.insert`, so the tool does not send it.
- Resumable upload: chunks in multiples of 256 KB; `308` means incomplete; an expired session
  returns `404`.
- Since 2026-11-16, `hasPaidProductPlacement` no longer defaults to false.
- Thumbnails for Shorts only after processing succeeds. **Unverified:** the page does not mention
  channel verification; expect 403 if the channel lacks custom thumbnails.
- Playlist item `position` needs the playlist set to manual ordering.

## Analytics

- Totals: no dimensions; `views`, `estimatedMinutesWatched`, `averageViewDuration`,
  `subscribersGained`, `subscribersLost`.
- Traffic sources: dimension `insightTrafficSourceType`; only `views`, `engagedViews`,
  `estimatedMinutesWatched`. No average duration or subscribers by source.
- Geography: dimension `country`; supports all the totals metrics.
- Per video: `filters=video==ID,...` (up to 500). Subscriber counts then cover the watch page only.
- View counting changed on 2026-08-27 and 2026-11-16 (co-views), so trends across those dates are
  not like for like. `engagedViews` is the stable comparison.

## OAuth

- External app in **Testing**: refresh token **expires after 7 days**. Move to **In production**.
- In production but unverified: warning screen, 100-new-user lifetime cap.
- A **Personal** user type is described as exempt from verification and expiry, but the choice is
  one-time. **Unverified** whether it works with a Brand Account identity.
- **Unverified:** whether the YouTube scopes are classed sensitive or restricted. Check in Console.
- Refresh tokens also die after 6 months unused, on user revocation, or past 100 per account per
  client (oldest dropped silently).
- Desktop flow: loopback `http://127.0.0.1:port`, PKCE S256, client secret not confidential, no
  incremental authorization.
- Revocation is described as removing all scopes granted to the **project**. Expect revoking the
  write token to kill the read token too.
- No service accounts.

### Scopes

- Read token: `youtube.readonly` + `yt-analytics.readonly`.
- Write token: `youtube` (covers update, upload, thumbnail, playlists, channel).
- No scope allows editing while technically forbidding deletion. "No delete" is enforced by our
  code only; a leaked write token could delete.

## Brand Account

- People added through **channel permissions** "can't manage via YouTube APIs"
  ([help page](https://support.google.com/youtube/answer/9367690)). API access needs the Brand
  Account owner/manager route.
- **Undocumented:** the channel picker during consent. A token is bound to one channel identity, and
  picking the personal one is easy. Verify with `channels.list?mine=true` and compare to the
  profile's channel ID before storing the token and before each write.

## Doc conflicts

1. Upload cost: the [calculator](https://developers.google.com/youtube/v3/determine_quota_cost) and
   method page say 1 unit in a 100/day bucket; the revision history (2025-12-04) says "approximately
   100 units".
2. Analytics scope: the query page requires `youtube.readonly`; the authorization page lists
   `yt-analytics.readonly`. Request both.
3. Analytics quota: one page says 1 unit per request; another says cost is evaluated per query.
4. `channels.update` lists `status.selfDeclaredMadeForKids` as settable but allows no `status` part.
5. The channel resource page omits `localizations` from updatable parts; the update page includes it.

## Policy note

The [developer policies](https://developers.google.com/youtube/terms/developer-policies) set 30-day
refresh/delete rules for stored API data (read only as a summary, **unverified**). This sits awkwardly
with a permanent audit log of before/after snapshots.

## Sources

- <https://developers.google.com/youtube/v3/determine_quota_cost>
- <https://developers.google.com/youtube/v3/getting-started>
- <https://developers.google.com/youtube/v3/revision_history>
- <https://developers.google.com/youtube/v3/docs/> (`videos`, `channels`, `search`, `playlists`,
  `playlistItems`, `thumbnails`)
- <https://developers.google.com/youtube/analytics/reference/reports/query>
- <https://developers.google.com/youtube/analytics/channel_reports>
- <https://developers.google.com/youtube/reporting/guides/authorization>
- <https://developers.google.com/identity/protocols/oauth2>
- <https://developers.google.com/identity/protocols/oauth2/native-app>
- <https://support.google.com/cloud/answer/15549945>
- <https://support.google.com/cloud/answer/7454865>
