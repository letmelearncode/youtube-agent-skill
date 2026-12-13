"""pipeline.instagram.auth with a fake opener: no network, and no secret in any output or error."""
from __future__ import annotations

import io
import json
import stat
import urllib.error
import urllib.parse

import pytest

from pipeline import secrets_scan
from pipeline.config import load_config
from pipeline.instagram import auth

SECRET, USER, LONG, PAGE = "s3cr3t-app-secret", "EAA" + "u" * 50, "EAA" + "l" * 50, "EAA" + "p" * 50


class Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake(pages, scopes=("instagram_basic", "instagram_content_publish", "pages_read_engagement",
                        "pages_show_list")):
    calls = []

    def opener(req):
        u = urllib.parse.urlparse(req.full_url)
        q = dict(urllib.parse.parse_qsl(u.query))
        calls.append((u.path, q))
        if u.path.endswith("/oauth/access_token"):
            assert q["client_secret"] == SECRET and q["fb_exchange_token"] == USER
            return Resp(json.dumps({"access_token": LONG}).encode())
        if u.path.endswith("/me/accounts"):
            assert q["access_token"] == LONG
            return Resp(json.dumps({"data": pages}).encode())
        if u.path.endswith("/debug_token"):
            return Resp(json.dumps({"data": {"is_valid": True, "expires_at": 0, "scopes": list(scopes)}}).encode())
        if u.path.endswith("/1789"):
            return Resp(json.dumps({"username": "decode_ig", "followers_count": 3, "media_count": 0}).encode())
        raise AssertionError(u.path)
    return opener, calls


PAGES = [{"id": "615", "name": "Decode", "access_token": PAGE,
          "instagram_business_account": {"id": "1789", "username": "decode_ig"}},
         {"id": "999", "name": "Other", "access_token": "x"}]


@pytest.fixture
def cfg(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text(f'config_dir = "{tmp_path}"\ninstagram_handle = "@decode_ig"\n')
    return load_config(f)


def test_login_saves_private_files_and_whoami(cfg):
    opener, _ = fake(PAGES)
    c = auth.login(cfg, "123", SECRET, USER, opener)
    assert (c["page_id"], c["ig_user_id"], c["page_token"]) == ("615", "1789", PAGE)
    for name in (auth.CREDS, auth.SECRET):
        p = cfg.config_dir / name
        assert stat.S_IMODE(p.stat().st_mode) == 0o600 and secrets_scan.bad_name(f"x/{name}")
    w = auth.whoami(cfg, opener)
    assert w["instagram"] == "@decode_ig" and w["missing_to_publish"] == [] and w["token_valid"]
    assert "instagram_manage_comments" in w["missing_for_later"]
    assert PAGE not in json.dumps(w) and SECRET not in json.dumps(w)


def test_pick_page_rules():
    assert auth.pick_page(PAGES)["id"] == "615"                     # the only linked Page
    two = PAGES + [{"id": "7", "name": "B", "access_token": "y",
                    "instagram_business_account": {"id": "8", "username": "b_ig"}}]
    assert auth.pick_page(two, "@B_IG")["id"] == "7"
    with pytest.raises(auth.InstagramAuthError, match="several Pages"):
        auth.pick_page(two)
    with pytest.raises(auth.InstagramAuthError, match="no Facebook Page"):
        auth.pick_page([PAGES[1]])
    with pytest.raises(auth.InstagramAuthError, match="linked to @someone_else"):  # never another account
        auth.pick_page(PAGES, "@someone_else")


def test_errors_never_carry_secrets(cfg):
    def opener(req):
        raise urllib.error.HTTPError(req.full_url, 400, "Bad", {},
                                     io.BytesIO(b'{"error": {"message": "Invalid OAuth access token."}}'))
    with pytest.raises(auth.InstagramAuthError) as e:
        auth.login(cfg, "123", SECRET, USER, opener)
    assert "Invalid OAuth" in str(e.value) and SECRET not in str(e.value) and USER not in str(e.value)


def test_secrets_scan_sees_meta_tokens():
    assert secrets_scan.scan_line(f"token {PAGE}")
