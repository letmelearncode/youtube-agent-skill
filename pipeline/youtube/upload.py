"""Upload an episode to YouTube as a PRIVATE draft. Never publishes.

    python -m pipeline.youtube.upload --episode <slug>           # dry run: print the body and files, no API calls
    python -m pipeline.youtube.upload --episode <slug> --live    # real upload

--live is refused until config.toml has api_audited = true (YouTube locks
videos from unaudited API projects). Until then, upload by hand from UPLOAD.md.
A live upload needs state ready_to_upload and a clean package check; it sends
videos.insert (resumable), thumbnails.set and captions.insert (en, "English" by default),
then records the video id, which moves the episode to uploaded_private. The category, the
caption language and the default language come from the episode's profile (pipeline.profile).
"""
import argparse
import json
import sys
from pathlib import Path

from pipeline.config import Config, load_config
from pipeline.episode import Episode, EpisodeError
from pipeline.package import ready
from pipeline.youtube.auth import AuthError

FILES = ("out/final.mp4", "out/thumbnail.jpg", "out/captions.srt")


def body(ep: Episode) -> dict:
    prof = ep.profile()
    return {
        "snippet": {"title": ep.meta("title.txt"), "description": ep.meta("description.md"),
                    "tags": ep.meta_lines("tags.txt"),
                    "categoryId": prof.category["youtube_category_id"],       # "27" Education by default
                    "defaultLanguage": prof.language["youtube_default_language"],
                    "defaultAudioLanguage": prof.language["youtube_default_language"]},
        "status": {"privacyStatus": "private",                              # hard-coded, never a parameter
                   "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": ep.uses_synthetic_media()},
    }


def run(ep: Episode, cfg: Config, live: bool = False, client=None) -> str | None:
    if not live:
        print(json.dumps(body(ep), indent=2, ensure_ascii=False))
        for rel in FILES:
            print(f"would upload: {ep.folder / rel}")
        return None
    if cfg.api_audited is not True:
        raise EpisodeError("upload by hand from UPLOAD.md until the audit is approved "
                           "(set api_audited = true in config.toml once it is)")
    if ep.state != "ready_to_upload":
        raise EpisodeError(f"live upload needs state ready_to_upload, but {ep.folder.name} "
                           f"is {ep.state}")
    problems = ready.validate(ep)
    if problems:
        raise EpisodeError("package is not ready:\n" + "\n".join(problems))

    from googleapiclient.http import MediaFileUpload

    if client is None:
        from pipeline.youtube import auth
        client = auth.youtube(cfg)
    video, thumb, srt = (ep.folder / rel for rel in FILES)
    request = client.videos().insert(
        part="snippet,status", body=body(ep),
        media_body=MediaFileUpload(str(video), mimetype="video/mp4", resumable=True))
    response = None
    while response is None:
        _, response = request.next_chunk()
    video_id = response["id"]
    # Link first: the video exists now, so a failure below must not cause a second upload.
    ep.link(f"https://youtu.be/{video_id}")
    client.thumbnails().set(
        videoId=video_id, media_body=MediaFileUpload(str(thumb), mimetype="image/jpeg")).execute()
    lang = ep.profile().language
    client.captions().insert(
        part="snippet",
        body={"snippet": {"videoId": video_id, "language": lang["caption_language"],
                          "name": lang["caption_name"]}},
        media_body=MediaFileUpload(str(srt), mimetype="application/octet-stream")).execute()
    return video_id


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.youtube.upload",
                                 description=__doc__.split("\n")[0])
    ap.add_argument("--episode", required=True)
    ap.add_argument("--dry-run", action="store_true", help="the default; accepted for symmetry")
    ap.add_argument("--live", action="store_true",
                    help="really upload (needs api_audited = true); default is a dry run")
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    if args.live and args.dry_run:
        ap.error("--live and --dry-run contradict each other")
    cfg = load_config(Path(args.config) if args.config else None)
    try:
        ep = Episode.load(cfg, args.episode)
        video_id = run(ep, cfg, live=args.live)
    except (EpisodeError, AuthError) as e:
        print(e)
        return 2
    if video_id:
        print(f"{ep.folder.name}: uploaded private as {video_id} ({ep.state})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
