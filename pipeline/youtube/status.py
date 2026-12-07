"""Published check: has the owner made an uploaded episode public?

    from pipeline.youtube import status
    status.check(ep, client)   # client = auth.youtube(cfg)

Advances uploaded_private -> published (which stores published_at) once the
video's privacy status is public.
"""
from pipeline.episode import Episode


def privacy(video_id: str, client) -> str | None:
    """The video's privacyStatus, or None when YouTube does not return it."""
    resp = client.videos().list(part="status", id=video_id).execute()
    items = resp.get("items") or []
    return items[0]["status"]["privacyStatus"] if items else None


def check(ep: Episode, client) -> bool:
    if ep.state != "uploaded_private" or not ep.video_id:
        return False
    if privacy(ep.video_id, client) != "public":
        return False
    ep.advance("published")
    return True
