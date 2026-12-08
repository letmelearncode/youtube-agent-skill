# Instagram for every Short: spec and build plan (2026-12-08)

Goal: every Short the pipeline makes also gets an Instagram Reel, a numbers carousel and a Story
image, made automatically, so Instagram sends people to the YouTube channel. Publishing to
Instagram is always public, so it sits behind an owner gate, like the YouTube gates.

Owner accounts:
- Instagram `@the_business_decode_976`, already a **professional** account.
- YouTube "The Business Decode", `@thebusinessdecode-q8u`, channel `UC4c5XCLCelIZq1uWGkiZXHA`.

Reference episode: `episodes/2026-W50-chenab-bridge` (standalone genvideo Short). Its YouTube video
is `xj8IaDIhibg`, private as of 2026-12-08.

## 1. What the Instagram API allows (read 2026-12-08, API v27.0)

Sources:
- https://developers.facebook.com/documentation/instagram-platform/content-publishing
- https://developers.facebook.com/documentation/instagram-platform/instagram-graph-api/reference/ig-user/media

Re-read both before the live phase. Meta changes this API often.

**Logins**
- **Instagram Login** ("Business Login for Instagram"):
  - host `graph.instagram.com`, with an Instagram User access token;
  - permissions `instagram_business_basic` and `instagram_business_content_publish`;
  - needs no Facebook Page;
  - **the video must be at a public URL that Meta fetches.**
- **Facebook Login for Business**:
  - host `graph.facebook.com`, with a Page token;
  - permissions `instagram_basic`, `instagram_content_publish` and `pages_read_engagement`;
  - needs the Instagram account linked to a Facebook Page;
  - **allows a resumable direct upload** to `rupload.facebook.com` (the file is sent from this Mac, with no public hosting).

**Reels**
- Create: `POST /<IG_ID>/media` with:
  - `media_type=REELS`;
  - `video_url`, or `upload_type=resumable` with Facebook Login only;
  - optional: `caption`, `share_to_feed`, `cover_url`, `thumb_offset`, `collaborators` (up to 3), `audio_name`, `is_ai_generated`.
- Then poll `GET /<container>?fields=status_code`. Values: `IN_PROGRESS`, `FINISHED`, `ERROR`, `EXPIRED`, `PUBLISHED`. Poll about once a minute for at most 5 minutes.
- Then publish: `POST /<IG_ID>/media_publish` with `creation_id`.
- Containers expire after 24 h.
- A published Reel reads back as `media_type` VIDEO; check `media_product_type` to tell it's a Reel.

**Reel file rules**
- MP4/MOV with the moov atom first (`-movflags +faststart`), no edit lists.
- Video: H.264 or HEVC, progressive, closed GOP, 4:2:0, 23–60 fps, at most 1920 px wide, VBR at most 25 Mbps.
- Audio: AAC at most 48 kHz, 128 kbps.
- 3 s to 15 min, at most 300 MB.
- Caption: at most 2200 characters, 30 hashtags, 20 @tags.
- `cover_url`: JPEG, at most 8 MB, 9:16.

**Carousels**
- One child container per item, with `is_carousel_item=true`. Reels cannot be children.
- Then a parent with `media_type=CAROUSEL` and `children=<ids>`. The caption goes on the parent only.
- Up to 20 items. Images must be JPEG, at most 8 MB, aspect 4:5 to 1.91:1, 320–1440 px wide, sRGB.
- Every image is cropped to the first one's aspect ratio.
- `is_ai_generated` is set on the parent.

**Stories**
- `media_type=STORIES` with an image or a video (3–60 s).
- **No stickers through the API: no link sticker, no poll.**
- So the Story that links to YouTube must be posted by hand in the app. The pipeline only makes its image.

**Limits**
- Published posts per account: the publishing guide says 100 in a moving 24 h window in one place and 50 in another. A carousel counts as one.
- Containers: 400 per 24 h.
- Check usage at runtime with `GET /<IG_ID>/content_publishing_limit`. Never hard-code the cap.

**Not on the pages read; check these before relying on them**
- Posting a comment on our own media (likely `POST /<media-id>/comments` with a comment-management permission). Pinning a comment is probably not possible.
- Token lifetime and refresh. Instagram Login long-lived tokens have been 60 days, refreshed with `GET graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token`.
- Insights fields and permissions.

## 2. Owner decisions

The build waits on these only where marked.

| # | Decision | Default | Blocks |
| --- | --- | --- | --- |
| D1 | **Decided 2026-12-08 by the owner: (a), "Link a fb page"; the Meta app is already created.** How the video reaches Meta: **(a)** link the Instagram account to a Facebook Page and use Facebook Login with the resumable upload (no hosting), or **(b)** Instagram Login with a temporary public link on storage the owner sets up (for example a Cloudflare R2 bucket and a presigned URL valid 15 min, deleted after publish) | (a) if the owner has or will make a Page, since nothing leaves this Mac except to Meta | phase 3 only |
| D2 | Reel content: the full Short, or a 20–30 s teaser ending on the open question | the full Short | nothing (`meta/insta.json` can switch later) |
| D3 | When Instagram posts can go out | only after the YouTube video is **public**, checked through the YouTube API, so "link in bio" leads somewhere | phase 2 rule |

## 3. What the pipeline makes for every Short

The first target is a genvideo standalone Short. A long-form episode's three cut-down Shorts are phase 4.

| File | What |
| --- | --- |
| `out/insta/reel.mp4` | The Short with the **Instagram end card** (below), the same captions and mix. Encode: H.264 yuv420p 30 fps, AAC 48 kHz 128 kbps, `+faststart`, at most 25 Mbps. Checked with ffprobe against §1. |
| `out/insta/cover.jpg` | A 1080×1920 JPEG of the frame at `meta/thumbnail.json` `t`, at most 8 MB. |
| `out/insta/carousel/NN.jpg` | 1080×1350 (4:5) JPEG slides, at most 10:<br>1. a title slide (the hook question over a darkened frame of line 1);<br>2. one slide per line with a `typed` stat card, showing the card text big over a darkened frame of that line's clip, with a small "Source: <short source title>" from `sources.md`;<br>3. a last slide: "Full story on YouTube", the channel name and the YouTube handle. |
| `out/insta/story.jpg` | A 1080×1920 JPEG: the strongest frame, the hook question, and a blank band for the link sticker the owner adds by hand. |
| `meta/insta.json` | What gets posted (schema below), written by the `/yt-shorts` step or a new `/yt-insta` skill, checked by code. |

**Instagram end card.** This is the same `endscreen_png` as the YouTube one (`pipeline/genvideo/assemble.py`), with a `variant`:
- `youtube` (today): name, red SUBSCRIBE, YouTube and Instagram handles.
- `instagram`: name, an accent pill "FULL STORY ON YOUTUBE", then the YouTube handle with its icon. There's no Instagram handle (the viewer is already there) and no "SUBSCRIBE".

`assemble.render` and `captions` take `endcard="youtube"|"instagram"`. The genvideo engine's standalone plan gains three steps after the YouTube Short: an Instagram render to `out/insta/reel_raw.mp4`, captions to `out/insta/reel.mp4`, and stills plus carousel to `out/insta/`. All run under `GENVIDEO_NO_SPEND=1`, with no paid calls.

`meta/insta.json`:

```json
{
  "reel": {"file": "out/insta/reel.mp4", "cover": "out/insta/cover.jpg", "share_to_feed": true,
           "caption": "...", "first_comment": "Full breakdown on YouTube, link in bio."},
  "carousel": {"files": ["out/insta/carousel/01.jpg", "..."], "caption": "..."},
  "story": {"file": "out/insta/story.jpg", "manual": true}
}
```

Caption rules, checked in code:
- at most 2200 characters, 3–5 hashtags (never over 30), no `<` or `>`;
- every number in a caption must also appear in the script lines that carry `sources`. Reuse the `pipeline.sources` digit check: no new claims on Instagram;
- the synthetic-media disclosure (the credits block without its `<!-- -->` marker lines) is in the Reel caption;
- `is_ai_generated` is sent as true whenever `Episode.uses_synthetic_media()` is true.

## 4. Publishing, behind the owner's gate

`python -m pipeline.instagram.publish --episode <slug> [--live] [--only reel,carousel]`

- **Dry run is the default.** It prints each container body, the file checks and the content-publishing limit (with `--check-limit`, one read call). Nothing is posted.
- `--live` refuses unless all of these hold:
  1. `config.toml` has `instagram_live = true`. The default is false, the same pattern as `api_audited`.
  2. `meta/insta_approved.json` exists, written only by `python -m pipeline.instagram.approve --episode <slug> --owner-words "<the owner's message, quoted exactly>"`, holding the sha256 of every file and caption being posted. Any change after approval means a new approval, the same rule as `film/keyframes_approved.json` in `pipeline/genvideo/qc.py`. **Never write the owner's words for them.**
  3. The YouTube video is **public** (D3): `videos.list(part=status)` with the episode's `video_id`.
  4. The `pipeline.instagram.check` file and caption checks pass.
- Order: the Reel (container, poll, publish, then the first comment if the permission works), then the carousel. The Story is never posted by the API (no link sticker); the dry run reminds the owner to post `story.jpg` by hand with a link sticker to the video.
- Each finished post goes into `meta/insta_posted.json` (`media_id`, `permalink`, `at`). A re-run skips what is already there, so nothing is posted twice.
- D1 (b) only: the temporary public object is deleted after `FINISHED` or after an error, in a `finally` block.

**Auth for D1 (a).** The token that publishes is a **Page access token** with `instagram_basic`,
`instagram_content_publish`, `pages_read_engagement` and `pages_show_list` (plus
`instagram_manage_comments` for the first comment and `instagram_manage_insights` for phase 4,
once their pages are read). It is not the app's "client token". `auth login` takes the app id and
the app secret, and a short-lived user token from the Graph API Explorer, each from a hidden prompt.
It exchanges the user token for a long-lived one (`GET /oauth/access_token?grant_type=fb_exchange_token`),
reads `GET /me/accounts` for the Page token (it does not expire while the user token's grant
stands), then reads `GET /<page-id>?fields=instagram_business_account` for the IG user id. It saves
`{page_id, ig_user_id, page_token, app_id}` to `<config_dir>/instagram.json` (0600), with the app
secret in `<config_dir>/meta_app.secret` (0600). Check the exchange and `me/accounts` steps against
Meta's current Facebook Login docs before P3.

**Transport.** Build `ResumablePublisher` (D1 a) first. `UrlPublisher` stays an interface stub with
a test only. Write one `Publisher` with two backends behind it, `ResumablePublisher` (D1 a) and `UrlPublisher` (D1 b, with a small `Host` interface: put, URL, delete). Build both with a fake HTTP opener in phase 2; phase 3 wires up the one the owner picks.

**Auth.** `python -m pipeline.instagram.auth`:
- `login`: the owner pastes the token from the Meta app's dashboard into a hidden prompt, never as an argument. It is saved to `<config_dir>/instagram.json` (mode 0600, with `ig_user_id` and `expires_at`).
- `refresh`: refreshes the long-lived token.
- `whoami`: prints the username and account type only.

The token is never printed, logged or committed. Add its file to `pipeline.secrets_scan`, and an Instagram token pattern if one is clear.

**Doctor.** Add two checks: the Instagram token is present, and it has more than 10 days left (warn and suggest `auth refresh`). Both are informational, like `gemini_key`.

## 5. Phases (each is a commit on `feat/instagram`, branched from `feat/genvideo-p2`)

1. **P1, no network.** The end-card `variant`; `out/insta/` reel, cover, carousel and story; `meta/insta.json` schema and `pipeline.instagram.check` (caption, numbers, disclosure, ffprobe specs); the genvideo standalone plan steps; tests, including the fixture e2e at 180×320 making every insta file and passing check. Run it on chenab-bridge (`GENVIDEO_NO_SPEND=1`) and show the owner the carousel and the end card.
2. **P2, mocked network.**
   - `pipeline/instagram/{auth,publish,approve}.py`;
   - both publisher backends;
   - the approval gate, the YouTube-public check (mocked) and the limit read;
   - doctor checks and the secrets scan.

   Tests use a fake opener only, with zero network.
3. **P3, attended and live.** Owner set-up (§6), D1 answered, `auth login`, `whoami`, then a dry run on chenab-bridge. Then **stop and ask for the owner's words**, `approve`, and `--live` for the Reel only. Check the permalink, then the carousel.
4. **P4.**
   - The same for the cut-down Shorts of long-form episodes (`meta/shorts.json`).
   - A weekly `reports/insta.md`: Reel plays, saves, shares, profile visits and link taps if available, next to YouTube Studio's "External → Instagram" traffic.
   - A `/yt-insta` skill note in `skills/` and the yt-week runbook.

## 6. Owner set-up (the owner does these; the agent never accepts terms or creates accounts)

1. At developers.facebook.com: create an app (type Business), add the Instagram product, and choose the login from D1. Keep the app in **development mode**: posting to your own account doesn't need app review.
2. Add `@the_business_decode_976` as an Instagram tester or app role, and accept the invite in the Instagram app.
3. Generate a token in the app dashboard, then run `python -m pipeline.instagram.auth login` and paste it there.
4. For D1 (a): link the Instagram account to a Facebook Page (Instagram → Settings → Accounts Center). For D1 (b): create the storage bucket and give the agent its name. The keys go in a config file, never in chat.
5. Set `instagram_live = true` in `~/.config/yt-pipeline/config.toml` when ready for the first live post.

## 7. Rules (as in `docs/HANDOFF.md`, plus these)

- Instagram posts are public the moment they publish: **no `--live` without `insta_approved.json` holding the owner's own words for exactly these files.**
- No money: the Instagram API is free, and genvideo steps stay under `GENVIDEO_NO_SPEND=1`. D1 (b) storage on a free tier is the owner's to set up.
- No reseller or scheduling services. Call Meta's API only.
- Never print or commit tokens. Run `pipeline.secrets_scan --staged` before each commit.
- Don't edit the cinematic-film plugin. Don't push or open PRs without the owner's say.
