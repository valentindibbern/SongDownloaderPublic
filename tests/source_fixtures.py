"""Controlled public-source metadata, without media requests."""
from songdownloader.source_probe import validate_probe
from songdownloader.sources import source_item

YOUTUBE_URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"
SOUNDCLOUD_URL = "https://soundcloud.com/artist/track"


def document(provider="SoundCloud", **changes):
    result = {"id": "1234" if provider == "SoundCloud" else "jNQXAC9IVRw",
              "extractor_key": provider, "webpage_url": SOUNDCLOUD_URL if provider == "SoundCloud" else YOUTUBE_URL,
              "title": "Context", "uploader": "Uploader", "duration": 3, "track": "Track", "artist": "Artist",
              "formats": [{"format_id": "http_mp3", "ext": "mp3", "vcodec": "none", "acodec": "mp3",
                           "url": "https://media.example.test/audio.mp3?token=secret", "protocol": "https"}]}
    result.update(changes)
    return result


def checked(provider="YouTube"):
    value = document(provider)
    return validate_probe(value, source_item(value["webpage_url"]))
