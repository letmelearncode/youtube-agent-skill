# YouTube API audit application: drafts

The channel owner submits the form, from their own Google account. Claude drafted
these documents and did not submit anything.

> **Read first: the audit may not be needed.** Google's Quota and Compliance Audits guide says uploads from unverified projects are not restricted to private: public and unlisted uploads are allowed within the default quota with no audit. This contradicts the premise in spec 6a (a private lock on unaudited projects, from secondary sources). Before applying, the owner confirms the lock for real: after OAuth setup, make one real API upload as private (`python -m pipeline.youtube.upload --episode <slug> --live` needs `api_audited = true` in `config.toml`; set it temporarily for this test) and see whether it stays private and can be made public in Studio. An audit application that asks for no quota increase may be unnecessary. The `api_audited` gate in `upload.py` and spec 6a rests on the same unconfirmed premise.

Files:
- `form-answers.md`: answers, one section per form field.
- `privacy-and-data.md`: what data is touched, where it lives, retention, deletion. The form asks for a Privacy Policy URL, so host this text (or a trimmed copy) at a public URL first.

## Sources read (2026-12-07)

- Quota and Compliance Audits guide: https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits (fetched). It names the "Audit and Quota Extension Form", says a project must pass an audit before getting quota above the default, and also says unverified projects need no audit to upload public or unlisted videos within default quota (see the warning above). It does not list the form fields.
- YouTube API Services Developer Policies: https://developers.google.com/youtube/terms/developer-policies (fetched). Points used: a stored-data retention rule (most authorized data 30 days, Analytics data longer if authorization is re-verified every 30 days), deletion within 7 days of a request or in-app revocation, revocation via Google security settings, privacy policy contents, request only the scopes in use.
- The form itself: https://support.google.com/youtube/contact/yt_api_form (fetched on 2026-12-07; the fetched text was truncated after the Project #2 quota section, so later fields are unconfirmed). Field labels in `form-answers.md` come from this fetch. A web search also noted a possible change to the quota extension form from 1 June 2026 that could not be confirmed. **Re-check every field label against the live form before submitting.**

## Owner prerequisites

1. A Google Cloud project, with YouTube Data API v3 and YouTube Analytics API both enabled.
2. OAuth consent screen set to "In production" (stays unverified; only the owner uses it). "Testing" status expires the refresh token after 7 days.
3. A Desktop OAuth client; save its JSON as `~/.config/yt-pipeline/client_secret.json`.
4. Run `python -m pipeline.youtube.auth` and approve the four scopes.
5. A working dry run: `python -m pipeline.youtube.upload --episode <slug>`.
6. A public privacy-policy URL and a primary access URL (see the notes in `form-answers.md`), then submit the form.

After approval, set `api_audited = true` in `config.toml`.

## Placeholders to fill

`<your channel URL>`, `<your full legal name>`, `<project number>`, `<privacy policy URL>`, `<contact email>`. No personal details are included in these drafts.

## Status of the code described

Built: auth, private upload (`upload.py`), published check (`status.py`). Planned (Task 10, not built): retention pull via the Analytics API (`audienceWatchRatio` by `elapsedVideoTimeRatio`, owner's own videos), which is what `yt-analytics.readonly` is for.
