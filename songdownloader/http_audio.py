"""Resume one approved HTTP audio transfer without replacing retained bytes."""
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from http.client import HTTPException, IncompleteRead
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .tools import ScriptError

RETRY_DELAYS = (1, 3)
SOCKET_TIMEOUT = 15
BLOCK_SIZE = 64 * 1024


class InterruptedTransfer(Exception):
    """A network failure during the media request or body read."""


class MediaRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        destination = urlsplit(newurl)
        if (destination.scheme not in {"http", "https"}
                or (req.type == "https" and destination.scheme != "https")
                or not destination.hostname or destination.username is not None):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def header(headers, name):
    values = headers.get_all(name, [])
    if len(values) > 1:
        raise ScriptError(f"Medienantwort enthält mehrfach {name}.")
    return values[0] if values else None


def validator(headers):
    etag = header(headers, "ETag")
    if etag is not None:
        return ("ETag", etag) if re.fullmatch(r'"[\x21\x23-\x7e\x80-\xff]*"', etag) else None

    modified = header(headers, "Last-Modified")
    date = header(headers, "Date")
    if modified and date:
        try:
            age = (parsedate_to_datetime(date) - parsedate_to_datetime(modified)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return None
        # Use a conservative clock margin for the HTTP strong-date validator.
        if age >= 60:
            return "Last-Modified", modified
    return None


@dataclass(frozen=True)
class Representation:
    url: str
    length: int | None
    validator: tuple[str, str] | None


def content_length(headers):
    value = header(headers, "Content-Length")
    encoding = header(headers, "Transfer-Encoding")
    if encoding is not None and (encoding.lower() != "chunked" or value is not None):
        raise ScriptError("Medienantwort hat einen unerwarteten Transfer-Encoding-Header.")
    if value is None:
        return None
    if not re.fullmatch(r"[0-9]{1,19}", value):
        raise ScriptError("Medienantwort hat eine ungültige Längenangabe.")
    return int(value)


def check_response(response, offset, original):
    headers = response.headers
    if (header(headers, "Content-Encoding") or "identity").lower() != "identity":
        raise ScriptError("Unerwartete Komprimierung der Medienantwort.")
    length = content_length(headers)
    if not offset:
        if response.status != 200 or header(headers, "Content-Range") is not None:
            raise ScriptError("Unerwartete Antwort auf den ersten Mediendownload.")
        return Representation(response.geturl(), length, validator(headers))

    expected_range = f"bytes {offset}-{original.length - 1}/{original.length}"
    name, value = original.validator
    if (response.status != 206 or response.geturl() != original.url
            or header(headers, "Content-Range") != expected_range
            or (length is not None and length != original.length - offset)
            or header(headers, name) != value
            or (name == "Last-Modified" and header(headers, "ETag") is not None)):
        raise ScriptError("Server hat die Fortsetzung der gleichen Mediendatei nicht bestätigt.")
    return original


def open_media(audio, offset, original):
    headers = dict(audio.headers)
    headers["Accept-Encoding"] = "identity"
    opener, url = build_opener(MediaRedirect()).open, audio.url
    if offset:
        if original.length is None or original.validator is None:
            raise ScriptError("Fortsetzung nicht nachweisbar: Medienlänge oder starker HTTP-Validator fehlt.")
        headers.update({"Range": f"bytes={offset}-", "If-Range": original.validator[1]})
        opener, url = build_opener(NoRedirect()).open, original.url

    try:
        return opener(Request(url, headers=headers), timeout=SOCKET_TIMEOUT)
    except HTTPError as error:
        error.close()
        raise ScriptError(f"Medienserver meldet HTTP {error.code}.") from None
    except URLError as error:
        if isinstance(error.reason, (TimeoutError, ConnectionResetError, ConnectionAbortedError)):
            raise InterruptedTransfer(type(error.reason).__name__) from None
        raise ScriptError(f"Medienverbindung fehlgeschlagen ({type(error.reason).__name__}).") from None
    except (TimeoutError, ConnectionResetError, ConnectionAbortedError) as error:
        raise InterruptedTransfer(type(error).__name__) from None
    except (OSError, HTTPException) as error:
        raise ScriptError(f"Medienverbindung fehlgeschlagen ({type(error).__name__}).") from None


def read_media(response, size):
    try:
        return response.read1(size)
    except (TimeoutError, ConnectionResetError, ConnectionAbortedError, IncompleteRead) as error:
        raise InterruptedTransfer(type(error).__name__) from None
    except (OSError, HTTPException) as error:
        raise ScriptError(f"Medienantwort konnte nicht gelesen werden ({type(error).__name__}).") from None


def receive(response, partial, offset, total, progress):
    start = last_update = time.monotonic()
    downloaded = offset
    while total is None or downloaded < total:
        size = BLOCK_SIZE if total is None else min(BLOCK_SIZE, total - downloaded)
        block = read_media(response, size)
        if not block:
            if total is not None:
                raise InterruptedTransfer("Antwort vor dem letzten Byte beendet")
            break
        partial.write(block)
        downloaded += len(block)
        now = time.monotonic()
        if now - last_update >= .2:
            eta = (total - downloaded) * (now - start) / (downloaded - offset) if total else None
            progress.update(downloaded, total, eta)
            last_update = now
    if total is not None and header(response.headers, "Content-Length") is None and read_media(response, 1):
        raise ScriptError("Medienantwort enthält mehr Bytes als angekündigt.")
    if downloaded == 0:
        raise ScriptError("Medienantwort enthielt keine Audiodaten.")
    return downloaded


def transfer(audio, path, progress, diagnostics):
    original = None
    with path.open("xb") as partial:
        for attempt in range(len(RETRY_DELAYS) + 1):
            offset = partial.tell()
            try:
                with open_media(audio, offset, original) as response:
                    original = check_response(response, offset, original)
                    downloaded = receive(response, partial, offset, original.length, progress)
                break
            except InterruptedTransfer as error:
                partial.flush()
                retained = partial.tell()
                if attempt == len(RETRY_DELAYS):
                    raise ScriptError(f"Download nach {attempt} Wiederholungen abgebrochen: {error}.") from None
                if retained and (original.length is None or original.validator is None):
                    raise ScriptError(
                        f"Download unterbrochen ({error}). Fortsetzung nicht nachweisbar: "
                        "Medienlänge oder starker HTTP-Validator fehlt."
                    ) from None
                delay = RETRY_DELAYS[attempt]
                diagnostics.event("download", "retry", attempt=attempt + 1, retained=retained, delay=delay)
                progress.notice(
                    f"Download unterbrochen ({error}). "
                    f"Versuch {attempt + 2}/{len(RETRY_DELAYS) + 1} in {delay} s ab {retained} Byte.",
                    tone="warning"
                )
                time.sleep(delay)

    diagnostics.event("download", "transfer_complete", downloaded=downloaded)
    progress.update(downloaded, downloaded, finished=True)
