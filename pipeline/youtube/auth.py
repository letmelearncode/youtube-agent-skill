"""YouTube OAuth: load, refresh and store credentials; build API clients.

Run once, from a terminal with a browser, after saving client_secret.json
(a Desktop OAuth client) into the config directory:

    python -m pipeline.youtube.auth [--config PATH]

The token is stored as token.json in the config directory (default
~/.config/yt-pipeline/), mode 0600 from the moment it is created. Tokens and
secrets are never printed.
"""
import argparse
import os
import sys
import tempfile
from pathlib import Path

from pipeline.config import Config, load_config

SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/youtube.force-ssl",
]
FIX = "run: python -m pipeline.youtube.auth"


class AuthError(Exception):
    pass


def token_path(cfg: Config) -> Path:
    return cfg.config_dir / "token.json"


def secret_path(cfg: Config) -> Path:
    return cfg.config_dir / "client_secret.json"


def write_token(cfg: Config, text: str) -> None:
    """Write token.json atomically; mkstemp creates the file 0600, so it is never wider."""
    cfg.config_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(dir=cfg.config_dir, prefix="token.json.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            f.write(text)
        os.replace(tmp, token_path(cfg))
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def credentials(cfg: Config, save_token: bool = True):
    """Stored credentials, refreshed (and re-saved unless save_token is False, as in a
    --dry-run) when expired. Never opens a browser."""
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    if not token_path(cfg).is_file():
        raise AuthError(f"no token at {token_path(cfg)}; {FIX}")
    creds = Credentials.from_authorized_user_file(str(token_path(cfg)), SCOPES)
    if not creds.valid:
        if not (creds.expired and creds.refresh_token):
            raise AuthError(f"stored token is unusable; {FIX}")
        creds.refresh(Request())
        if save_token:
            write_token(cfg, creds.to_json())
    return creds


def youtube(cfg: Config, save_token: bool = True):
    from googleapiclient.discovery import build
    return build("youtube", "v3", credentials=credentials(cfg, save_token))


def analytics(cfg: Config, save_token: bool = True):
    from googleapiclient.discovery import build
    return build("youtubeAnalytics", "v2", credentials=credentials(cfg, save_token))


def authorize(cfg: Config) -> None:
    from google_auth_oauthlib.flow import InstalledAppFlow

    if not secret_path(cfg).is_file():
        raise AuthError(f"missing {secret_path(cfg)}: save the Desktop OAuth client there first")
    flow = InstalledAppFlow.from_client_secrets_file(str(secret_path(cfg)), SCOPES)
    creds = flow.run_local_server(port=0)
    write_token(cfg, creds.to_json())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m pipeline.youtube.auth",
                                 description=__doc__.split("\n")[0])
    ap.add_argument("--config", help="path to config.toml")
    args = ap.parse_args(argv)
    cfg = load_config(Path(args.config) if args.config else None)
    try:
        authorize(cfg)
    except AuthError as e:
        print(e)
        return 2
    print(f"token saved to {token_path(cfg)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
