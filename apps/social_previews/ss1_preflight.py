"""Read-only preflight for an operator-approved public SS1 test gallery."""
import argparse
import hashlib
from datetime import datetime, timezone
from html.parser import HTMLParser
from io import BytesIO
import json
import re
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PIL import Image

UUID = r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url, mime, limit):
    request = Request(url, headers={"Accept": mime, "User-Agent": "LumisPixel-SS1-Preflight/1"})
    with build_opener(NoRedirect).open(request, timeout=15) as response:
        if response.status != 200 or response.headers.get_content_type() != mime:
            raise ValueError(f"Expected HTTP 200 and {mime}")
        data = response.read(limit)
        if len(data) >= limit:
            raise ValueError(f"{mime} exceeded preflight size budget")
        return data


class Head(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = {}
        self.in_head = False

    def handle_starttag(self, tag, attrs):
        if tag == "head":
            self.in_head = True
        if not self.in_head:
            return
        fields = dict(attrs)
        if tag == "meta":
            key = fields.get("property") or fields.get("name") or ""
            self.tags.setdefault(key.lower(), []).append(fields.get("content"))
        elif tag == "link" and fields.get("rel") == "canonical":
            self.tags.setdefault("canonical", []).append(fields.get("href"))

    def handle_endtag(self, tag):
        if tag == "head":
            self.in_head = False


def check(url, title, *, read=fetch):
    from .links import decode_gallery_code

    parts = urlsplit(url)
    canonical = url
    short = re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?/g/([A-Za-z0-9_-]{22})", url)
    if short:
        canonical = f"https://{parts.netloc}/galleries/g/{decode_gallery_code(short[1])}/"
    if (not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?/galleries/g/" + UUID + "/", canonical)
            or not parts.hostname or not title.strip()):
        raise ValueError("Supply an HTTPS stable gallery URL without parameters and a test title")
    head = Head()
    head.feed(read(url, "text/html", 8_000_000).decode("utf-8"))
    images = head.tags.get("og:image", [])
    if len(images) != 1 or not re.fullmatch(re.escape(canonical) + "social/" + UUID + r"\.jpg", images[0] or ""):
        raise ValueError("Expected one current same-gallery social cover. Check policy, worker and public origin")
    image = images[0]
    expected = {
        "canonical": canonical, "og:url": canonical, "og:title": title, "twitter:title": title,
        "og:image:secure_url": image, "twitter:image": image, "twitter:card": "summary_large_image",
        "og:image:width": "1200", "og:image:height": "630", "og:image:type": "image/jpeg",
    }
    for key, value in expected.items():
        if head.tags.get(key) != [value]:
            raise ValueError(f"Missing, duplicate or unexpected {key}")
    if {"og:description", "twitter:description"} & head.tags.keys():
        raise ValueError("Unexpected social description")
    data = read(image, "image/jpeg", 600_000)
    with Image.open(BytesIO(data)) as cover:
        if cover.format != "JPEG" or cover.size != (1200, 630) or cover.getexif():
            raise ValueError("Unexpected format, dimensions or EXIF")
        cover.load()
    return {
        "checked_utc": datetime.now(timezone.utc).isoformat(),
        "result": "origin_preflight_passed", "device_acceptance": "pending",
        "gallery_sha256": hashlib.sha256(url.encode()).hexdigest(),
        "cover_sha256": hashlib.sha256(data).hexdigest(), "cover_bytes": len(data),
        "cover_version": image.rsplit("/", 1)[1][:-4],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("title")
    args = parser.parse_args()
    try:
        report = check(args.url, args.title)
    except (ValueError, OSError, Image.DecompressionBombError) as error:
        parser.exit(1, f"Preflight failed: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
