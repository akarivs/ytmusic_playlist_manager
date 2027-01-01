"""Authentication helpers for YouTube Music fetch/cURL snippets, raw headers, and JSON files."""

from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
from pathlib import Path

import ytmusicapi
from ytmusicapi.helpers import get_authorization

from ytm_manager.domain.exceptions import AuthError

# Request-specific headers that break ytmusicapi's own JSON requests if forwarded verbatim
_DROP_HEADERS = {
    "content-encoding",
    "content-length",
    "accept-encoding",
    "host",
    "priority",
}


def extract_headers_from_input(raw_input: str) -> str:
    """Normalize pasted Copy-as-Fetch (Node.js), Copy-as-cURL (bash), or raw Request Headers."""
    cleaned = raw_input.strip()
    if not cleaned:
        raise AuthError(
            "Вставте Copy as fetch (Node.js), Copy as cURL (bash) або Request Headers із DevTools."
        )

    if re.match(r"^(await\s+)?fetch\s*\(", cleaned):
        return _parse_fetch_headers(cleaned)

    if cleaned.startswith(("curl ", "curl\n")):
        return _parse_curl_headers(cleaned)

    return _filter_raw_header_lines(cleaned)


def _parse_fetch_headers(fetch_text: str) -> str:
    """Extract the JSON `headers` object from one or more pasted Chrome `fetch(...)` snippets."""
    decoder = json.JSONDecoder()
    for match in re.finditer(r'"headers"\s*:\s*\{', fetch_text):
        brace_idx = match.end() - 1
        try:
            headers_obj, _ = decoder.raw_decode(fetch_text, brace_idx)
        except json.JSONDecodeError:
            continue
        if isinstance(headers_obj, dict) and headers_obj:
            lines: list[str] = []
            for key, val in headers_obj.items():
                k = str(key).strip()
                if not k or k.startswith(":") or k.lower() in _DROP_HEADERS:
                    continue
                lines.append(f"{k}: {val}")
            if lines:
                return "\n".join(lines)

    raise AuthError(
        "Не вдалося знайти об'єкт \"headers\" у вставленому fetch(...). "
        "Переконайтесь, що ви обрали саме «Copy as fetch (Node.js)» на запиті browse."
    )


def _parse_curl_headers(curl_cmd: str) -> str:
    """Extract -H/--header and -b/--cookie flags from a pasted cURL command."""
    normalized = curl_cmd.replace("\\\r\n", " ").replace("\\\n", " ")
    try:
        tokens = shlex.split(normalized)
    except ValueError as exc:
        raise AuthError(f"Не вдалося розібрати cURL-команду: {exc}") from exc

    header_lines: list[str] = []
    idx = 0
    while idx < len(tokens):
        tok = tokens[idx]
        if tok in ("-H", "--header") and idx + 1 < len(tokens):
            hdr = tokens[idx + 1].strip()
            name = hdr.split(":", 1)[0].strip().lower()
            if hdr and not hdr.startswith(":") and name not in _DROP_HEADERS:
                header_lines.append(hdr)
            idx += 2
        elif tok in ("-b", "--cookie") and idx + 1 < len(tokens):
            cookie_val = tokens[idx + 1].strip()
            if cookie_val:
                header_lines.append(f"cookie: {cookie_val}")
            idx += 2
        else:
            idx += 1

    if not header_lines:
        raise AuthError(
            "У cURL-команді не знайдено заголовків (-H / -b). "
            "Переконайтесь, що ви обрали саме «Copy as cURL (bash)» на запиті browse."
        )
    return "\n".join(header_lines)


def _filter_raw_header_lines(raw_headers: str) -> str:
    """Remove transport-specific headers (like content-encoding: gzip) from raw header text."""
    kept: list[str] = []
    skip_next_value = False
    for line in raw_headers.splitlines():
        stripped = line.strip()
        if skip_next_value:
            skip_next_value = False
            continue
        if ":" in stripped and not stripped.startswith(":"):
            key, rest = stripped.split(":", 1)
            if key.strip().lower() in _DROP_HEADERS:
                if not rest.strip():
                    skip_next_value = True
                continue
        kept.append(line)
    return "\n".join(kept)


def create_browser_auth_file(headers_raw: str, output_path: Path) -> Path:
    """Parse fetch/cURL/raw headers from DevTools and save browser.json securely."""
    normalized_headers = extract_headers_from_input(headers_raw)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        ytmusicapi.setup(filepath=str(output_path), headers_raw=normalized_headers)
    except Exception as exc:
        raise AuthError(
            "Не вдалося розпізнати заголовки браузера. Переконайтесь, що ви скопіювали "
            "Copy as fetch (Node.js), Copy as cURL (bash) або Request Headers із POST-запиту "
            "browse на music.youtube.com (з'являється після кліку на «Бібліотека»).\n"
            f"Деталі: {exc}"
        ) from exc

    # Restrict permissions to owner read/write only (0600)
    with contextlib.suppress(OSError):
        os.chmod(output_path, 0o600)

    validate_auth_file(output_path)
    return output_path


def create_browser_auth_from_cookies(
    cookies: dict[str, str],
    output_path: Path,
    auth_user: str = "0",
) -> Path:
    """Build a valid ytmusicapi browser.json directly from YouTube session cookies."""
    sapisid = cookies.get("SAPISID") or cookies.get("__Secure-3PAPISID") or ""
    has_sid = bool(cookies.get("SID") or cookies.get("__Secure-3PSID"))
    if not sapisid or not has_sid:
        raise AuthError(
            "Сесія ще не авторизована (відсутні SAPISID / SID). "
            "Завершіть вхід у YouTube Music і повторіть спробу."
        )

    origin = "https://music.youtube.com"
    cookie_header = "; ".join(f"{k}={v}" for k, v in cookies.items() if k and v)
    authorization = get_authorization(f"{sapisid} {origin}")

    raw_headers = "\n".join(
        [
            "Accept: */*",
            f"Authorization: {authorization}",
            f"Cookie: {cookie_header}",
            f"Origin: {origin}",
            f"X-Goog-AuthUser: {auth_user}",
            f"X-Origin: {origin}",
        ]
    )
    return create_browser_auth_file(raw_headers, output_path)


def validate_auth_file(auth_path: Path) -> None:
    """Perform structural validation of a browser.json / oauth.json file."""
    if not auth_path.exists():
        raise AuthError(f"Файл авторизації не знайдено: {auth_path}")
    try:
        data = json.loads(auth_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AuthError(f"Пошкоджений JSON у файлі авторизації: {exc}") from exc

    if not isinstance(data, dict):
        raise AuthError("Файл авторизації має містити JSON-об'єкт.")

    lower_keys = {k.lower() for k in data}
    has_cookie = "cookie" in lower_keys
    has_oauth = "access_token" in lower_keys or "refresh_token" in lower_keys
    if not (has_cookie or has_oauth):
        raise AuthError(
            "У файлі авторизації відсутні Cookie або OAuth-токени. "
            "Скопіюйте заголовки авторизованого запиту з music.youtube.com."
        )
