# Privacy and data (draft, publish as the privacy policy page)

Last updated: 2026-12-07. Contact: `<contact email>`.

This tool ("yt-pipeline") uses YouTube API Services. It is a command-line tool run by one person, the owner of one YouTube channel (`<your channel URL>`), on their own computer. It has no other users, no website, no server and no public app. By using it, the owner is also bound by the YouTube Terms of Service (https://www.youtube.com/t/terms) and Google's Privacy Policy (https://policies.google.com/privacy).

## Data read
- The owner's own channel only. The privacy status of the owner's own uploaded videos.
- Retention data (`audienceWatchRatio` by `elapsedVideoTimeRatio`) for the owner's own videos, from the YouTube Analytics API, read once per published video about 72 hours after publication.

## Data written
- Uploads of the owner's own videos as private, their thumbnail and caption file, with the synthetic-media disclosure set when a cloned voice is used. The tool never makes a video public; the owner does that by hand in YouTube Studio.

## Data stored and where
- OAuth token: `token.json` in the config directory (default `~/.config/yt-pipeline/`; a different `config_dir` in `config.toml` moves it), local disk, mode 0600.
- Desktop OAuth client file: `client_secret.json`, same directory.
- Local settings: `config.toml`, same directory.
- Episode `state.json` files: the uploaded video id and, once public, a published timestamp.
- Analytics reports: `reports/retention.csv`, `retention.json` and `retention.txt` in the owner's local episode folder.
- Nothing is uploaded elsewhere, shared, sold, or used for advertising. No cookies or tracking.

## Retention
- The token is kept while the owner uses the tool, and refreshed when it expires.
- Analytics reports are the owner's own data, kept in the episode folder. The Developer Policies allow Analytics data to be kept longer than 30 days if authorization is re-verified every 30 days; the weekly use of the tool refreshes the token. If the token stops working, the tool tells the owner to run `python -m pipeline.youtube.auth` again.

## Deletion and revocation
Do these in this order:
1. Revoke access at https://myaccount.google.com/permissions (Google security settings).
2. Delete `token.json` and `client_secret.json` from the config directory (default `~/.config/yt-pipeline/`; use the `config_dir` from `config.toml` if one is set). Warning: the same folder also holds `config.toml` and any other keys the owner kept there (for example a text-to-speech API key); delete the whole folder only if those are not wanted.
3. Delete the video id and published timestamp from each episode's `state.json`, and any saved analytics reports (`reports/retention.*`), if wanted.
Deleting local files does not remove anything from YouTube.

## Scopes
`youtube.upload`, `youtube.readonly`, `yt-analytics.readonly`, `youtube.force-ssl` (used only to attach caption files). See `form-answers.md`.
