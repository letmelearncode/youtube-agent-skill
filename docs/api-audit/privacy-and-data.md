# Privacy and data (draft, publish as the privacy policy page)

Last updated: 2026-12-07. Contact: `<contact email>`.

This tool ("yt-pipeline") uses YouTube API Services. It is a command-line tool run by one person, the owner of one YouTube channel (`<your channel URL>`), on their own computer. It has no other users, no website, no server and no public app. By using it, the owner is also bound by the YouTube Terms of Service (https://www.youtube.com/t/terms) and Google's Privacy Policy (https://policies.google.com/privacy).

## Data read
- The owner's own channel only. The privacy status of the owner's own uploaded videos.
- Planned: retention data (`audienceWatchRatio` by `elapsedVideoTimeRatio`) for the owner's own videos, from the YouTube Analytics API.

## Data written
- Uploads of the owner's own videos as private, their thumbnail and caption file, with the synthetic-media disclosure set when a cloned voice is used. The tool never makes a video public; the owner does that by hand in YouTube Studio.

## Data stored and where
- OAuth token: `~/.config/yt-pipeline/token.json`, local disk, mode 0600.
- Analytics reports (planned): markdown files in the owner's local episode folder.
- Nothing is uploaded elsewhere, shared, sold, or used for advertising. No cookies or tracking.

## Retention
- The token is kept while the owner uses the tool, and refreshed when it expires.
- Analytics reports are the owner's own data, kept in the episode folder. The Developer Policies allow Analytics data to be kept longer than 30 days if authorization is re-verified every 30 days; the weekly use of the tool refreshes the token. If the token stops working, the tool tells the owner to run `python -m pipeline.youtube.auth` again.

## Deletion and revocation
1. Delete the folder `~/.config/yt-pipeline/` (removes the token and client secret).
2. Delete any saved analytics markdown in the episode folders.
3. Revoke access at https://myaccount.google.com/permissions (Google security settings).
Deleting local files does not remove anything from YouTube.

## Scopes
`youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`, `youtube.force-ssl` (used only to attach caption files). See `form-answers.md`.
