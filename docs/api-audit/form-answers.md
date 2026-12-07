# Form answers (draft)

Labels are from the form as fetched on 2026-12-07 (`https://support.google.com/youtube/contact/yt_api_form`, text truncated after Project #2 quota). Confirm on the live form. Fields not covered by the fetch are marked as such.

## 1. Request Type
"Select the reason for your request": start an audit (first application, no earlier audit).

## 2. Organization and Contact Information
Fill from the owner's own details: applying as an individual, `<your full legal name>`, no organization or parent company, `<contact email>` for the primary, technical and business contacts, organization website `<your channel URL>`. Do not invent an organization.

## 3. Business Model and Google Contacts
- Work related to YouTube: a single creator runs one YouTube channel and uses a private script to prepare and upload their own videos and read their own analytics.
- Target audience: none. It is a personal tool with no users other than the channel owner.
- Monetization: none. The tool earns nothing and sells no ads or sponsorships inside video content.
- Partner manager, content owner IDs, Google Ads IDs: none.
- How did you learn about the API: Google's developer documentation.

## 4. API Client Overview and Access Information
- API Client Name: a plain name that does not contain "YouTube" (for example "yt-pipeline").
- Primary Access URL / Privacy Policy URL: `<privacy policy URL>` (host `privacy-and-data.md`; a public page or repository page is needed. The tool has no web UI of its own).
- Is your API Client publicly accessible: No. It is a command-line tool that runs on the owner's own computer; no other person can sign in.
- Demo account and login fields: not applicable. There is no login page. Do not enter any password into this form on the tool's behalf; offer a screen recording instead if the reviewer asks.
- Special instructions: "Single-channel, owner-only command-line tool. Authorization is by a Desktop OAuth client on the owner's machine."

## 5. Use Cases and Quota Extension Details
- Project numbers: 1 (`<project number>`).
- Use case: uploading the owner's own videos to their own channel, and reading the owner's own channel data.
- Requires users to sign in with a Google Account (OAuth 2.0): Yes, but only one user, the channel owner, using a Desktop OAuth client.
- Expected API usage volume: about one to two uploads a week; a handful of read calls a week. Default quota is enough; no extra quota is wanted. (Owner: before submitting, make sure the reason for applying is confirmed; see the warning at the top of README.md.)
- Quota details / total quota requested / justification: no increase beyond default quota is requested. Uploads for this project are private only, from a single-channel tool, at about one to two a week.
- Screenshots and evidence (privacy policy, homepage, OAuth, upload screens): field names from the fetch. Supply the privacy page, the OAuth consent screen, a terminal capture of the dry run, and a Studio capture showing a private upload. There is no homepage.

### What the tool does (use for any free-text "describe how you use the API")
It uploads each finished episode as **private only**. The privacy status is hard-coded to `private` in `pipeline/youtube/upload.py` and is not a parameter. It never publishes. The owner reviews the video and publishes by hand in YouTube Studio. When the cloned voice is used, the upload sets the synthetic-media disclosure (`containsSyntheticMedia`). It sets made-for-kids to false. A separate check (`status.py`) reads only the privacy status of the owner's own uploaded video, to notice when the owner has made it public. A planned feature reads retention (`audienceWatchRatio` by `elapsedVideoTimeRatio`) for the owner's own videos and saves a markdown report on the owner's disk.

### Scopes requested (one line each, matching `auth.SCOPES`)

| Scope | Why, as the code uses it |
|---|---|
| `https://www.googleapis.com/auth/youtube.upload` | `videos.insert` (private upload, resumable) and `thumbnails.set` for the owner's own video. |
| `https://www.googleapis.com/auth/youtube.readonly` | `videos.list` with `part=status`, to read the privacy status of the owner's own uploaded video (`status.py`). |
| `https://www.googleapis.com/auth/yt-analytics.readonly` | Planned (Task 10, not yet built): YouTube Analytics API retention report for the owner's own videos. |
| `https://www.googleapis.com/auth/youtube.force-ssl` | Used only for `captions.insert`, to attach the English caption file to the uploaded video. Nothing else in the code needs it. |

Honesty note on `youtube.force-ssl`: it is broader than `youtube.upload` (it manages the account's videos and captions). It is requested because `captions.insert` is documented as requiring it (or a partner scope); I did not re-fetch that reference page today, so confirm it before submitting. If captions are uploaded by hand instead, drop the scope from `auth.SCOPES` and from this form. Likewise, if the Analytics feature is not built before submission, say it is planned rather than in use.

### Data stored
All on the owner's local disk, in `~/.config/yt-pipeline/` unless `config_dir` is set otherwise: the OAuth token (`token.json`, mode 0600, written atomically so it is never wider), the Desktop OAuth client file (`client_secret.json`), and local settings (`config.toml`). Each episode's local `state.json` holds the uploaded video id and, once public, a published timestamp. Analytics reports, when built, are local markdown files in the episode folder. Nothing is sent to any third party; there is no server, database or cloud storage. No third-party users, no public app.

### Deletion and revocation
Revoke the app at https://myaccount.google.com/permissions first, then delete `token.json` and `client_secret.json` from the config directory. Details in `privacy-and-data.md`.

### Terms acknowledgments
The "Required agreement and acknowledgement" items are for the owner to read and tick personally.
