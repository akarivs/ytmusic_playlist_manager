"""Unit tests for Copy-as-Fetch (Node.js), Copy-as-cURL, and raw Request Headers auth parsing."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ytm_manager.domain.exceptions import AuthError
from ytm_manager.infrastructure.youtube.auth import (
    create_browser_auth_file,
    create_browser_auth_from_cookies,
)


def test_parse_chrome_copy_as_fetch_nodejs_and_multiple_calls(tmp_path: Path) -> None:
    fetch_sample = """fetch("https://music.youtube.com/youtubei/v1/browse?prettyPrint=false", {
  "headers": {
    "accept": "*/*",
    "authorization": "SAPISIDHASH 1700000000_abcdef",
    "content-encoding": "gzip",
    "content-type": "application/json",
    "priority": "u=1, i",
    "x-goog-authuser": "0",
    "x-origin": "https://music.youtube.com",
    "cookie": "SAPISID=xyz123; __Secure-3PAPISID=abc456"
  },
  "body": "{\\"browseId\\":\\"FEmusic_library_landing\\"}",
  "method": "POST"
}); ;
fetch("https://music.youtube.com/youtubei/v1/browse?ctoken=abc", {
  "headers": {"accept": "*/*"},
  "method": "POST"
});"""
    out = tmp_path / "browser.json"
    saved = create_browser_auth_file(fetch_sample, out)
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert "SAPISID=xyz123" in data["cookie"]
    assert data["x-goog-authuser"] == "0"
    assert data["authorization"] == "SAPISIDHASH 1700000000_abcdef"
    # Non-standard Chrome headers must be stripped cleanly
    assert "priority" not in data


def test_parse_chrome_copy_as_curl_bash(tmp_path: Path) -> None:
    curl_sample = """curl 'https://music.youtube.com/youtubei/v1/browse?prettyPrint=false' \\
  -H 'accept: */*' \\
  -H 'authorization: SAPISIDHASH 1700000000_abcdef' \\
  -H 'content-encoding: gzip' \\
  -b 'SAPISID=xyz123; __Secure-3PAPISID=abc456' \\
  -H 'origin: https://music.youtube.com' \\
  -H 'x-goog-authuser: 0' \\
  -H 'x-origin: https://music.youtube.com' \\
  --data-raw '{"context":{}}'
"""
    out = tmp_path / "browser.json"
    saved = create_browser_auth_file(curl_sample, out)
    assert saved.exists()
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert "SAPISID=xyz123" in data["cookie"]
    assert data["x-goog-authuser"] == "0"
    assert data["authorization"].startswith("SAPISIDHASH")


def test_parse_raw_request_headers(tmp_path: Path) -> None:
    headers_sample = (
        "Accept: */*\n"
        "Authorization: SAPISIDHASH 1700000000_abcdef\n"
        "Content-Encoding: gzip\n"
        "Cookie: SAPISID=xyz123; SID=abc\n"
        "X-Goog-AuthUser: 0\n"
    )
    out = tmp_path / "browser.json"
    saved = create_browser_auth_file(headers_sample, out)
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert data["cookie"] == "SAPISID=xyz123; SID=abc"
    assert data["x-goog-authuser"] == "0"


def test_empty_input_raises_auth_error(tmp_path: Path) -> None:
    with pytest.raises(AuthError):
        create_browser_auth_file("   ", tmp_path / "browser.json")


def test_create_browser_auth_from_embedded_cookies(tmp_path: Path) -> None:
    out = tmp_path / "browser.json"
    saved = create_browser_auth_from_cookies(
        {
            "SID": "test_sid_val",
            "SAPISID": "test_sapisid_val",
            "__Secure-3PAPISID": "test_3p_val",
        },
        out,
    )
    data = json.loads(saved.read_text(encoding="utf-8"))
    assert "SAPISID=test_sapisid_val" in data["cookie"]
    assert data["authorization"].startswith("SAPISIDHASH ")
    assert data["x-goog-authuser"] == "0"


def test_create_browser_auth_from_incomplete_cookies_raises(tmp_path: Path) -> None:
    with pytest.raises(AuthError):
        create_browser_auth_from_cookies({"VISITOR_INFO1_LIVE": "abc"}, tmp_path / "browser.json")
