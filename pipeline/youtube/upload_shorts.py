"""Upload an episode's Shorts to YouTube as PRIVATE videos. Never publishes.

    python -m pipeline.youtube.upload_shorts --episode <slug>           # dry run: print each body, no API calls
    python -m pipeline.youtube.upload_shorts --episode <slug> --live    # real upload

Reads meta/shorts_upload.json, written by /yt-shorts:

    [{"file": "out/shorts/short1.mp4", "title": "... #Shorts", "description": "...{video_url}...",
      "tags": ["optional", "list"]}, ...]

"{video_url}" in a description becomes the main video's link, so the main video must be
uploaded first (the episode has a video id). Each Short goes up private, Education,
not made for kids, with the same synthetic-media answer as the main video. Uploaded ids
are recorded in meta/shorts_uploaded.json as each one finishes, and a re-run skips those,
so a failure part-way never uploads a Short twice. --live has the same rule as the main
upload: refused until api_audited = true. The related-video link of a Short is set in
Studio by hand: the API has no field for it.

A standalone Short (format_mode "standalone_short", genvideo spec §7.2) has no main video: --live
needs the episode at ready_to_upload with pipeline.package.ready passing, uploads the Short with no
video id needed (unless a description still asks for "{video_url}"), adds out/captions.srt as its
caption track when there is one, and links the episode to the Short (ready_to_upload ->
uploaded_private).
"""
import argparse
import json
import sys
from pathlib import Path

from pipeline.config import Config, load_config
from pipeline.episode import Episode, EpisodeError
from pipeline.youtube.auth import AuthError

SPEC = "meta/shorts_upload.json"
DONE = "meta/shorts_uploaded.json"
MAX_TITLE = 100
MAX_DESCRIPTION_BYTES = 5000
DEFAULT_TAGS = ["Shorts"]


def load_spec(ep: Episode) -> list[dict]:
    path = ep.folder / SPEC
    if not path.is_file():
        raise EpisodeError(f"no {path}: /yt-shorts writes it (file, title, description per Short)")
    try:
        spec = json.loads(path.read_text())
    except ValueError as e:
        raise EpisodeError(f"{path} is not valid JSON: {e}") from None
    if not isinstance(spec, list) or not spec:
        raise EpisodeError(f"{path} must be a non-empty list of Shorts")
    return spec


def problems(ep: Episode, spec: list[dict]) -> list[str]:
    out = []
    seen = set()
    for n, s in enumerate(spec, 1):
        if not isinstance(s, dict):
            out.append(f"Short {n}: not an object")
            continue
        f, title, desc = s.get("file"), s.get("title"), s.get("description")
        if not isinstance(f, str) or not (ep.folder / f).is_file():
            out.append(f"Short {n}: file {f!r} not found under {ep.folder}")
        elif f in seen:
            out.append(f"Short {n}: {f} is listed twice")
        else:
            seen.add(f)
        if not isinstance(title, str) or not title.strip():
            out.append(f"Short {n}: no title")
        elif len(title) > MAX_TITLE:
            out.append(f"Short {n}: title is {len(title)} characters (max {MAX_TITLE})")
        if not isinstance(desc, str):
            out.append(f"Short {n}: no description")
        elif len(desc.encode()) > MAX_DESCRIPTION_BYTES:
            out.append(f"Short {n}: description is {len(desc.encode())} bytes (max {MAX_DESCRIPTION_BYTES})")
        for name, text in (("title", title), ("description", desc)):
            if isinstance(text, str) and ("<" in text or ">" in text):
                out.append(f"Short {n}: {name} contains < or >, which YouTube refuses")
        if "tags" in s and not (isinstance(s["tags"], list) and all(isinstance(t, str) for t in s["tags"])):
            out.append(f"Short {n}: tags must be a list of strings")
    return out


def body(ep: Episode, s: dict) -> dict:
    url = f"https://youtu.be/{ep.video_id}" if ep.video_id else "{video_url}"
    prof = ep.profile()
    return {
        "snippet": {"title": s["title"], "description": s["description"].replace("{video_url}", url),
                    "tags": s.get("tags", DEFAULT_TAGS),
                    "categoryId": prof.category["youtube_category_id"],      # "27" Education by default
                    "defaultLanguage": prof.language["youtube_default_language"],
                    "defaultAudioLanguage": prof.language["youtube_default_language"]},
        "status": {"privacyStatus": "private",                                       # hard-coded
                   "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": ep.uses_synthetic_media()},
    }


def _done(ep: Episode) -> list[dict]:
    path = ep.folder / DONE
    return json.loads(path.read_text()) if path.is_file() else []


def run(ep: Episode, cfg: Config, live: bool = False, client=None) -> list[dict]:
    spec = load_spec(ep)
    found = problems(ep, spec)
    if found:
        raise EpisodeError("meta/shorts_upload.json has problems:\n  " + "\n  ".join(found))
    if not live:
        for s in spec:
            print(json.dumps(body(ep, s), indent=2, ensure_ascii=False))
            print(f"would upload: {ep.folder / s['file']}")
        return []
    if cfg.api_audited is not True:
        raise EpisodeError("upload the Shorts by hand in Studio until the audit is approved "
                           "(set api_audited = true in config.toml once it is)")
    wants_link = any("{video_url}" in s["description"] for s in spec)
    if ep.standalone_short:
        from pipeline.package import ready
        if ep.state != "ready_to_upload":
            raise EpisodeError(f"{ep.folder.name} is {ep.state}; a standalone Short uploads from ready_to_upload")
        found = ready.validate(ep)
        if found:
            raise EpisodeError("not ready to upload:\n  " + "\n  ".join(found))
        if wants_link and not ep.video_id:
            raise EpisodeError('a standalone Short has no main video: remove "{video_url}" from its description')
    elif not ep.video_id:
        raise EpisodeError("upload the main video first: the Shorts link to it "
                           f"({ep.folder.name} has no video id)")

    from googleapiclient.http import MediaFileUpload

    if client is None:
        from pipeline.youtube import auth
        client = auth.youtube(cfg)
    done = _done(ep)
    already = {d["file"] for d in done}
    for s in spec:
        if s["file"] in already:
            continue
        request = client.videos().insert(
            part="snippet,status", body=body(ep, s),
            media_body=MediaFileUpload(str(ep.folder / s["file"]), mimetype="video/mp4", resumable=True))
        response = None
        while response is None:
            _, response = request.next_chunk()
        done.append({"file": s["file"], "video_id": response["id"], "title": s["title"]})
        # Record each one as it lands, so a failure on the next never re-uploads this one.
        (ep.folder / DONE).write_text(json.dumps(done, indent=2, ensure_ascii=False) + "\n")
    if ep.standalone_short and done and ep.state == "ready_to_upload":
        # Link first: the Short exists now, so a caption failure must not lead to a second upload.
        ep.link(f"https://youtu.be/{done[0]['video_id']}")
        _standalone_captions(ep, client, done[0]["video_id"])
    return done


def _standalone_captions(ep: Episode, client, video_id: str) -> None:
    """out/captions.srt as the standalone Short's caption track, when there is one."""
    srt = ep.folder / "out" / "captions.srt"
    if not srt.is_file():
        return
    from googleapiclient.http import MediaFileUpload
    lang = ep.profile().language
    client.captions().insert(
        part="snippet", media_body=MediaFileUpload(str(srt), mimetype="application/octet-stream"),
        body={"snippet": {"videoId": video_id, "language": lang["caption_language"],
                          "name": lang["caption_name"]}}).execute()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.youtube.upload_shorts",
                                 description=__doc__.split("\n")[0])
    ap.add_argument("--episode", required=True)
    ap.add_argument("--live", action="store_true", help="really upload (needs api_audited = true)")
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config) if args.config else None)
    try:
        ep = Episode.load(cfg, args.episode)
        done = run(ep, cfg, live=args.live)
    except (EpisodeError, AuthError) as e:
        print(e)
        return 2
    for d in done:
        print(f"{d['file']}: private as https://youtu.be/{d['video_id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
