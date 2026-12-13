"""Instagram publishing credentials, D1 (a): the Instagram account linked to a Facebook Page, and a
Page access token (docs/specs/2026-12-08-instagram-spec.md §4).

    python -m pipeline.instagram.auth login     # hidden prompts: app id, app secret, a Graph API Explorer user token
    python -m pipeline.instagram.auth whoami    # the Page, the Instagram account and the token's permissions

login exchanges the short-lived user token for a long-lived one, finds the Page that carries the
Instagram account (config `instagram_handle`, else the only Page), and saves
{app_id, page_id, page_name, ig_user_id, ig_username, page_token, saved_at} to
<config_dir>/instagram.json and the app secret to <config_dir>/meta_app.secret, both mode 0600.
Secrets are read only from hidden prompts (or stdin when piped), never from arguments, and never
printed: errors carry Meta's message, never the request.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from pipeline.config import Config, load_config

GRAPH = "https://graph.facebook.com/v27.0"
CREDS = "instagram.json"
SECRET = "meta_app.secret"
PUBLISH_SCOPES = ("instagram_basic", "instagram_content_publish", "pages_read_engagement", "pages_show_list")
LATER_SCOPES = ("instagram_manage_comments", "instagram_manage_insights")


class InstagramAuthError(Exception):
    pass


def _get(path: str, params: dict, opener=urllib.request.urlopen) -> dict:
    url = f"{GRAPH}/{path.lstrip('/')}?{urllib.parse.urlencode(params)}"
    try:
        with opener(urllib.request.Request(url)) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:     # Meta's error body names the problem; the URL carries secrets
        try:
            msg = json.loads(e.read().decode()).get("error", {}).get("message", "")
        except Exception:
            msg = ""
        raise InstagramAuthError(f"Meta refused {path.split('?')[0]}: HTTP {e.code} {msg}".strip()) from None
    except Exception as e:
        raise InstagramAuthError(f"request to {path.split('?')[0]} failed: {type(e).__name__}") from None


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.chmod(path, 0o600)


def pick_page(pages: list[dict], handle: str = "") -> dict:
    """The Page whose linked Instagram account is `handle` (never another account when a handle is set);
    with no handle, the only Page with one."""
    linked = [p for p in pages if (p.get("instagram_business_account") or {}).get("id")]
    want = handle.lstrip("@").lower()
    if want:
        for p in linked:
            if p["instagram_business_account"].get("username", "").lower() == want:
                return p
        seen = ", ".join(f"{p.get('name')} (@{p['instagram_business_account'].get('username')})"
                         for p in linked) or "none"
        raise InstagramAuthError(f"no Page the token can see is linked to @{want} (it sees: {seen}): make the token "
                                 "as a Facebook user who manages that Page, and tick the Page and the account "
                                 "when the Explorer asks which to share")
    if len(linked) == 1:
        return linked[0]
    if not linked:
        raise InstagramAuthError("no Facebook Page with a linked Instagram account: link the account to the Page "
                                 "(Instagram: Settings > Accounts Center), and grant pages_show_list to the token")
    names = ", ".join(f"{p.get('name')} (@{p['instagram_business_account'].get('username')})" for p in linked)
    raise InstagramAuthError(f"several Pages carry an Instagram account ({names}); set instagram_handle in config.toml")


def login(cfg: Config, app_id: str, app_secret: str, user_token: str, opener=urllib.request.urlopen) -> dict:
    long_user = _get("oauth/access_token", {"grant_type": "fb_exchange_token", "client_id": app_id,
                                            "client_secret": app_secret, "fb_exchange_token": user_token},
                     opener)["access_token"]
    pages = _get("me/accounts", {"fields": "id,name,access_token,instagram_business_account{id,username}",
                                 "access_token": long_user}, opener).get("data", [])
    page = pick_page(pages, cfg.instagram_handle)
    ig = page["instagram_business_account"]
    creds = {"app_id": app_id, "page_id": page["id"], "page_name": page.get("name", ""),
             "ig_user_id": ig["id"], "ig_username": ig.get("username", ""),
             "page_token": page["access_token"], "saved_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    _write_private(cfg.config_dir / CREDS, json.dumps(creds, indent=1) + "\n")
    _write_private(cfg.config_dir / SECRET, app_secret + "\n")
    return creds


def load(cfg: Config) -> dict:
    path = cfg.config_dir / CREDS
    if not path.is_file():
        raise InstagramAuthError(f"no {path}: run python -m pipeline.instagram.auth login")
    return json.loads(path.read_text())


def whoami(cfg: Config, opener=urllib.request.urlopen) -> dict:
    """The account, the Page and the Page token's scopes and expiry (debug_token with the app token)."""
    c = load(cfg)
    secret = (cfg.config_dir / SECRET).read_text().strip()
    acct = _get(c["ig_user_id"], {"fields": "username,name,followers_count,media_count",
                                  "access_token": c["page_token"]}, opener)
    dbg = _get("debug_token", {"input_token": c["page_token"], "access_token": f"{c['app_id']}|{secret}"},
               opener).get("data", {})
    scopes = sorted(dbg.get("scopes", []))
    return {"page": f"{c['page_name']} ({c['page_id']})", "instagram": f"@{acct.get('username')}",
            "followers": acct.get("followers_count"), "posts": acct.get("media_count"),
            "token_valid": bool(dbg.get("is_valid")), "expires_at": dbg.get("expires_at"),
            "scopes": scopes, "missing_to_publish": [s for s in PUBLISH_SCOPES if s not in scopes],
            "missing_for_later": [s for s in LATER_SCOPES if s not in scopes]}


def _ask(label: str, secret: bool) -> str:
    if not sys.stdin.isatty():
        return sys.stdin.readline().strip()
    return (getpass.getpass(f"{label}: ") if secret else input(f"{label}: ")).strip()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.instagram.auth")
    ap.add_argument("command", choices=("login", "whoami"))
    ap.add_argument("--config")
    a = ap.parse_args(argv)
    cfg = load_config(Path(a.config) if a.config else None)
    try:
        if a.command == "login":
            app_id = _ask("Meta App ID", secret=False)
            app_secret = _ask("Meta App Secret (hidden)", secret=True)
            token = _ask("Graph API Explorer user token (hidden)", secret=True)
            if not (app_id.isdigit() and app_secret and token):
                print("login: the App ID is a number, and the secret and token are required", file=sys.stderr)
                return 2
            c = login(cfg, app_id, app_secret, token)
            print(f"ok   Page {c['page_name']} ({c['page_id']}) carries @{c['ig_username']} ({c['ig_user_id']})")
            print(f"     saved to {cfg.config_dir / CREDS} and {cfg.config_dir / SECRET} (0600); "
                  "next: python -m pipeline.instagram.auth whoami")
            return 0
        w = whoami(cfg)
        for k, v in w.items():
            print(f"{k:20} {v}")
        return 1 if (not w["token_valid"] or w["missing_to_publish"]) else 0
    except InstagramAuthError as e:
        print(f"instagram auth: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
