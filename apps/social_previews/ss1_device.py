"""Temporary SS1 Sunset Test card acceptance. Never import the workspace WSGI app."""
import argparse
from base64 import b64encode
from io import BytesIO
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import UUID
import webbrowser

from django.conf import settings
from django.http import HttpRequest
from django.template.loader import render_to_string
from PIL import Image

from .ss1_stage import LOCAL, SITE_TITLE, Selection, configure, gateway, read_only, verify

SUNSET = UUID("510865ac-31ef-4bde-a649-d349dad3bbcd")
PAGE = "/_ss1/device"
DATA = PAGE + "/card"
TTL = 900


def snapshot(selected):
    from .service import current, digest, galleries, resolve, site_fixture
    from .watermarks import studio_label

    if not site_fixture() or selected.gallery != SUNSET:
        return None
    row = current(SUNSET, selected.version)
    if not row:
        return None
    gallery = galleries().filter(public_id=SUNSET).first()
    source = resolve(gallery)
    if not source or gallery.name != SITE_TITLE or row.revision != source.revision:
        return None
    meta = dict(title=SITE_TITLE, brand=studio_label(gallery.photographer)[:100],
                marked=bool(source.options["mark"]))
    meta["version"] = digest([row.pk, row.revision, meta])
    return meta


def payload(selected, version):
    from .imaging import SIZE
    from .views import image

    with read_only():
        meta = snapshot(selected)
        if not meta:
            return None
        if version is not None:
            return b"" if version == meta["version"] else None
        request = HttpRequest()
        request.method = "GET"
        response = image(request, selected.gallery, selected.version)
        if response.status_code != 200:
            return None
        with Image.open(BytesIO(response.content)) as photo:
            if photo.format != "JPEG" or photo.size != SIZE or photo.getexif():
                return None
            photo.load()
        if snapshot(selected) != meta:
            return None
        return json.dumps(dict(meta, path=selected.short_path, jpeg=b64encode(response.content).decode("ascii"))).encode()


def shell(nonce):
    root = Path(__file__).resolve().parents[2] / "static"
    css = (root / "css/social_cards.css").read_text(encoding="utf-8")
    js = (root / "js/social_cards.js").read_text(encoding="utf-8")
    modal = render_to_string("photographer_workspace/galleries/social_cards.html", {"device_test": True})
    # No gallery data or session token in the HTML, request path or query string.
    return (f'<!doctype html><html lang="en"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>SS1 card acceptance</title><style nonce="{nonce}">'
            'body{font:16px system-ui;text-align:center;padding:24px}dialog{text-align:left}'
            'button{font:inherit;padding:12px}#lp-social [data-enlarge-card] i:after{content:"↗"}'
            f'{css}</style><body><h1>SS1 card acceptance</h1>'
            '<p>Private test session. Share only the exported image or gallery link.</p>'
            '<button id="ss1-device">Open card</button>'
            f'{modal}<script nonce="{nonce}">{js}</script></body></html>').encode()


def device_gateway(selected, origin, token):
    if selected.gallery != SUNSET or not token:
        raise ValueError("A pinned Sunset Test session is required.")
    public = gateway(selected, origin)
    host = origin.removeprefix("https://") if origin else LOCAL
    deadline = monotonic() + TTL

    def application(env, start):
        def respond(status="404 Not Found", body=b"", mime="text/plain", policy="default-src 'none'"):
            start(status, [("Content-Type", mime), ("Content-Length", str(len(body))),
                           ("Cache-Control", "private, no-store"), ("Referrer-Policy", "no-referrer"),
                           ("X-Robots-Tag", "noindex, noarchive"), ("X-Content-Type-Options", "nosniff"),
                           ("Content-Security-Policy", policy)])
            return [body]

        if monotonic() >= deadline:
            return respond()
        path = env.get("PATH_INFO")
        if path not in (PAGE, DATA):
            return public(env, start)
        if (env.get("HTTP_HOST") != host or env.get("REQUEST_METHOD") != "GET"
                or env.get("QUERY_STRING") or env.get("HTTP_TRANSFER_ENCODING")
                or env.get("CONTENT_LENGTH", "") not in ("", "0")):
            return respond()
        if path == PAGE:
            nonce = secrets.token_hex(16)
            policy = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
                      "img-src data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            return respond("200 OK", shell(nonce), "text/html; charset=utf-8", policy)
        supplied = env.get("HTTP_X_SS1_DEVICE", "")
        if not supplied.isascii() or not secrets.compare_digest(supplied, token):
            return respond()
        version = env.get("HTTP_X_SS1_VERSION")
        try:
            data = payload(selected, version)
        except Exception:
            return respond("503 Service Unavailable")
        if data is None or monotonic() >= deadline:
            return respond()
        return respond("204 No Content" if version is not None else "200 OK", data, "application/json")

    return application


def main():
    import qrcode
    from waitress import serve

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cover", type=UUID, required=True)
    parser.add_argument("--origin")
    args = parser.parse_args()
    selected = Selection(SUNSET, args.cover)
    try:
        gateway(selected, args.origin)
        configure(args.origin, selected)
        if not getattr(settings, "SS1_SITE_FIXTURE", False):
            raise ValueError("Start in the SS1 SITE session.")
        verify(selected)
        if not payload(selected, None):
            raise ValueError("Regenerate and verify the approved Sunset Test cover.")
    except ValueError as error:
        parser.error(str(error))
    token = secrets.token_urlsafe(32)
    app = device_gateway(selected, args.origin, token)
    url = (args.origin or "http://" + LOCAL) + PAGE + "#" + token
    with TemporaryDirectory(prefix="ss1-device-") as folder:
        if args.origin:
            qr = Path(folder) / "private-qr.png"
            qrcode.make(url).save(qr)
            print("Scan privately. If the QR does not open, open", qr, flush=True)
            webbrowser.open(qr.as_uri())
        else:
            print("Local test only. Open privately:", url, flush=True)
        print("15-minute session. Stop with Ctrl+C. Never forward the QR or device URL.", flush=True)
        serve(app, listen=LOCAL, threads=2, connection_limit=32, max_request_body_size=1024,
              max_request_header_size=16384, channel_timeout=30, expose_tracebacks=False)


if __name__ == "__main__":
    main()
