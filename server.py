"""Inkwell: a local-only PDF signing workspace. Run: python server.py"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import os
import secrets
import socket
import threading
import time
import webbrowser
from collections import OrderedDict
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pypdfium2 as pdfium
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from editor_pdf import normalize_pdf, inspect_page, source_page, draw_element

ROOT = Path(__file__).resolve().parent
INSTANCE_ID = hashlib.sha256(os.fsencode(os.path.normcase(str(ROOT)))).hexdigest()
MAX_UPLOAD = 50 * 1024 * 1024
PDF_LOCK = threading.RLock()  # PDFium is not thread-safe.
DOCUMENTS: OrderedDict[str, tuple[bytes, float]] = OrderedDict()


def register_document(data: bytes) -> dict:
    if not data.lstrip().startswith(b"%PDF-"):
        raise ValueError("That file isn't a PDF. Please choose a .pdf file.")
    with PDF_LOCK:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("This PDF is password-protected. Unlock it before opening it here.")
        data = normalize_pdf(data)
        with pdfium.PdfDocument(data) as doc:
            if not 0 < len(doc) <= 500:
                raise ValueError("Please use a PDF with 1 to 500 pages.")
            pages = []
            for i in range(len(doc)):
                page = doc[i]
                try:
                    w, h = page.get_size()
                    pages.append({"width": w, "height": h})
                finally:
                    page.close()
        now = time.monotonic()
        for key, (_, created) in list(DOCUMENTS.items()):
            if now - created > 3600:
                del DOCUMENTS[key]
        while len(DOCUMENTS) >= 6:
            DOCUMENTS.popitem(last=False)
        key = secrets.token_urlsafe(24)
        DOCUMENTS[key] = (data, now)
        return {"id": key, "pages": pages}


def document_bytes(key: str) -> bytes:
    with PDF_LOCK:
        item = DOCUMENTS.get(key)
        if not item or time.monotonic() - item[1] > 3600:
            DOCUMENTS.pop(key, None)
            raise ValueError("This document session has expired. Please open your PDF again.")
        return item[0]


def render_page(data: bytes, index: int, width: int) -> bytes:
    with PDF_LOCK, pdfium.PdfDocument(data) as doc:
        if not 0 <= index < len(doc):
            raise ValueError("This page doesn't exist.")
        page = doc[index]
        try:
            w, h = page.get_size()
            scale = min(max(width, 100) / w, 2200 / max(w, h))
            bitmap = page.render(scale=scale)
            try:
                image = bitmap.to_pil()
                result = io.BytesIO()
                image.save(result, format="PNG")
                return result.getvalue()
            finally:
                bitmap.close()
        finally:
            page.close()


def export_pdf(data: bytes, kept: list[int], signatures: list[dict], elements=None) -> bytes:
    reader = PdfReader(io.BytesIO(data))
    if (not isinstance(kept, list) or not kept or len(kept) != len(set(kept))
            or any(type(p) is not int or not 0 <= p < len(reader.pages) for p in kept)):
        raise ValueError("Keep at least one valid page in your PDF.")
    if not isinstance(signatures, list) or len(signatures) > 200:
        raise ValueError("Please use at most 200 signatures.")
    elements = [] if elements is None else elements
    if not isinstance(elements,list) or len(elements)>1000 or any(not isinstance(e,dict) or e.get('kind') not in ('text','image','deleted') or type(e.get('page')) is not int or not 0 <= e['page'] < len(reader.pages) for e in elements):
        raise ValueError('Please use at most 1,000 valid text and image elements.')
    if elements:
        data = normalize_pdf(data)
        reader = PdfReader(io.BytesIO(data))
    writer = PdfWriter()
    for index in kept:
        additions = [e for e in elements if e['page']==index]
        removed = [e['source'] for e in additions if e.get('source') is not None]
        if removed:
            with PDF_LOCK:
                edited = source_page(data,index,removed)
            page = writer.add_page(PdfReader(io.BytesIO(edited)).pages[0])
        else:
            page = writer.add_page(reader.pages[index])
        page.transfer_rotation_to_content()
        crop = page.cropbox
        media = page.mediabox
        left, bottom = max(float(crop.left), float(media.left)), max(float(crop.bottom), float(media.bottom))
        right, top = min(float(crop.right), float(media.right)), min(float(crop.top), float(media.top))
        width, height = right - left, top - bottom
        on_page = [s for s in signatures if s.get("page") == index]
        if on_page or any(item.get('kind')!='deleted' for item in additions):
            stream = io.BytesIO()
            overlay = canvas.Canvas(stream, pagesize=(max(right, float(media.right)), max(top, float(media.top))))
            for item in additions:
                draw_element(overlay,item,left,top,width,height)
            for s in on_page:
                values = [s.get(k) for k in ("x", "y", "width", "height")]
                if any(type(v) not in (float, int) or not math.isfinite(v) for v in values):
                    raise ValueError("A signature has an invalid position.")
                x, y, sw, sh = values
                if min(x, y) < 0 or min(sw, sh) <= 0 or x + sw > 1.001 or y + sh > 1.001:
                    raise ValueError("Place the entire signature inside the page.")
                image_data = s.get("image", "")
                if not image_data.startswith("data:image/png;base64,") or len(image_data) > 6_000_000:
                    raise ValueError("Please use a smaller PNG signature.")
                raw = base64.b64decode(image_data.split(",", 1)[1], validate=True)
                with Image.open(io.BytesIO(raw)) as image:
                    if image.width * image.height > 10_000_000:
                        raise ValueError("This signature image is too large.")
                    overlay.drawImage(ImageReader(image.convert("RGBA")), left + x * width,
                                      top - (y + sh) * height, sw * width, sh * height, mask="auto")
            overlay.save()
            page.merge_page(PdfReader(io.BytesIO(stream.getvalue())).pages[0])
    writer.add_metadata({"/Producer": "Inkwell - local PDF workspace"})
    result = io.BytesIO()
    writer.write(result)
    return result.getvalue()


def sample_pdf() -> bytes:
    output = io.BytesIO()
    c = canvas.Canvas(output, pagesize=(595, 842))
    green = (0.19, 0.31, 0.25)
    def text(x, y, value, size=10, font="Helvetica", color=(0.29, 0.30, 0.28)):
        c.setFillColorRGB(*color)
        c.setFont(font, size)
        c.drawString(x, y, value)
    def rule(y):
        c.setStrokeColorRGB(0.84, 0.85, 0.82)
        c.setLineWidth(0.6)
        c.line(55, y, 540, y)
    def base(number, title, sub):
        text(55, 785, "N / STUDIO NORTH", 11, "Helvetica-Bold", green)
        text(430, 785, "SAMPLE DOCUMENT", 8)
        rule(762)
        text(55, 704, title, 29, "Times-Roman", green)
        text(55, 679, sub, 10)
        rule(55)
        text(55, 36, "STUDIO NORTH  /  INDEPENDENT SERVICES AGREEMENT", 7)
        text(501, 36, f"0{number} / 03", 8)
    base(1, "Independent services agreement", "A good beginning, in writing.")
    text(55, 625, "PREPARED FOR", 8, "Helvetica-Bold", green)
    text(320, 625, "AGREEMENT DATE", 8, "Helvetica-Bold", green)
    text(55, 603, "Alex Morgan", 12, "Helvetica-Bold")
    text(320, 603, "November 11, 2026", 12)
    rule(577)
    sections = [
        (539, "01   The agreement", ["This agreement is made between Studio North (the Client) and Alex Morgan",
                                       "(the Consultant) for the services outlined below. Both parties agree to work",
                                       "together with care, clarity, and mutual respect."]),
        (432, "02   Scope of services", ["The Consultant will provide creative direction and design services for the",
                                         "Client's upcoming project. Specific deliverables, milestones, and timelines",
                                         "will be agreed upon in writing before work begins."]),
        (325, "03   Compensation & terms", ["The Client will compensate the Consultant as outlined in the project proposal.",
                                             "Invoices are payable within 30 days of receipt. Any additional work will be",
                                             "discussed and approved by both parties in advance."])]
    for y, title, lines in sections:
        text(55, y, title, 12, "Helvetica-Bold", green)
        for i, line in enumerate(lines):
            text(55, y - 25 - i * 17, line, 10)
    rule(216)
    text(55, 190, "Agreed and accepted", 12, "Times-Italic", green)
    c.setStrokeColorRGB(0.65, 0.68, 0.64)
    c.line(55, 111, 280, 111)
    c.line(340, 111, 540, 111)
    text(55, 92, "CONSULTANT SIGNATURE", 7)
    text(340, 92, "DATE", 7)
    c.showPage()
    base(2, "The details that matter", "A shared understanding, from the start.")
    for y, title, lines in [
        (605, "04   Confidentiality", ["Both parties will keep confidential information shared during the project",
                                       "private. This responsibility continues after the project is complete."]),
        (491, "05   Ownership", ["Once all invoices are paid, the final agreed deliverables become the Client's",
                                  "property. The Consultant retains ownership of unused concepts and tools."]),
        (377, "06   Changes & cancellation", ["Either party may end this agreement with 14 days' written notice. The Client",
                                                 "will pay for services completed up to the cancellation date."])]:
        text(55, y, title, 13, "Helvetica-Bold", green)
        for i, line in enumerate(lines):
            text(55, y - 30 - i * 18, line)
    text(55, 150, "This is a sample agreement for trying out Inkwell.", 10, "Times-Italic")
    text(55, 131, "Open your own PDF to sign a real document.", 10, "Times-Italic")
    c.showPage()
    base(3, "Ready when you are.", "A final check before the next chapter.")
    for i, line in enumerate(["Review the scope and timeline.", "Confirm the details with your collaborator.", "Add your signature and keep a copy."]):
        text(55, 602 - i * 55, f"0{i+1}", 10, "Helvetica-Bold", green)
        text(95, 602 - i * 55, line, 12)
    rule(330)
    text(55, 292, "For the Client", 16, "Times-Roman", green)
    c.line(55, 200, 320, 200)
    text(55, 180, "AUTHORIZED SIGNATURE", 8)
    c.save()
    return output.getvalue()


class LocalServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def service_actions(self):
        now = time.monotonic()
        with PDF_LOCK:
            for key, (_, created) in list(DOCUMENTS.items()):
                if now - created > 3600:
                    del DOCUMENTS[key]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass  # Document names and request bodies are never logged.

    def respond(self, data, mime="application/json", status=200, extra=None):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; object-src 'none'; frame-ancestors 'none'")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def valid_host(self):
        return self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

    def do_GET(self):
        try:
            if not self.valid_host():
                return self.respond({"error": "Local access only."}, status=403)
            parsed = urlparse(self.path)
            if parsed.path == "/signature.jpg":
                signature = ROOT / "Signature.jpeg"
                if signature.is_file():
                    return self.respond(signature.read_bytes(), "image/jpeg")
                return self.respond({"error": "No default signature configured."}, status=404)
            if parsed.path == "/api/page":
                q = parse_qs(parsed.query)
                data = document_bytes(q.get("id", [""])[0])
                return self.respond(render_page(data, int(q.get("page", ["0"])[0]), int(q.get("width", ["1200"])[0])), "image/png")
            if parsed.path == '/api/content':
                q = parse_qs(parsed.query)
                with PDF_LOCK:
                    content = inspect_page(document_bytes(q.get('id',[''])[0]),int(q.get('page',['0'])[0]))
                return self.respond({'objects':content})
            static = {"/": ("index.html", "text/html; charset=utf-8"),
                      "/app.js": ("app.js", "text/javascript; charset=utf-8"),
                      "/styles.css": ("styles.css", "text/css; charset=utf-8"),
                      "/favicon.svg": ("favicon.svg", "image/svg+xml")}
            if parsed.path in static:
                name, mime = static[parsed.path]
                extra = {"X-Inkwell-Instance": INSTANCE_ID} if parsed.path == "/" else None
                return self.respond((ROOT / "web" / name).read_bytes(), mime, extra=extra)
            self.respond({"error": "Not found"}, status=404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            self.respond({"error": str(exc) if isinstance(exc, ValueError) else "Couldn't render this PDF. Please try another file."}, status=400)

    def do_POST(self):
        try:
            origin = self.headers.get("Origin")
            if not self.valid_host() or (origin and origin != f"http://{self.headers.get('Host')}"):
                return self.respond({"error": "Local access only."}, status=403)
            length = int(self.headers.get("Content-Length", 0))
            if not 0 <= length <= MAX_UPLOAD:
                return self.respond({"error": "Please choose a PDF smaller than 50 MB."}, status=413)
            body = self.rfile.read(length)
            if self.path == "/api/open":
                return self.respond(register_document(body))
            if self.path == "/api/sample":
                return self.respond(register_document(sample_pdf()))
            if self.path == "/api/close":
                key = json.loads(body).get("id")
                with PDF_LOCK:
                    DOCUMENTS.pop(key, None)
                return self.respond({"ok": True})
            if self.path == "/api/export":
                request = json.loads(body)
                data = document_bytes(request.get("id", ""))
                result = export_pdf(data, request.get("pages"), request.get("signatures", []), request.get('elements',[]))
                return self.respond(result, "application/pdf", extra={"Content-Disposition": 'attachment; filename="signed-document.pdf"'})
            if self.path == '/api/preview':
                request = json.loads(body)
                removed = request.get('removed',[])
                if not isinstance(removed,list) or len(removed)>1000:
                    raise ValueError('Too many changes on this page.')
                with PDF_LOCK:
                    data = source_page(document_bytes(request.get('id','')),int(request.get('page',0)),removed)
                    result = render_page(data,0,1500)
                return self.respond(result,'image/png')
            self.respond({"error": "Not found"}, status=404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Couldn't process this PDF. It may be damaged or unsupported. Please try another file."
            self.respond({"error": message}, status=400)


def is_running_here(port):
    connection = HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        connection.request("GET", "/")
        with connection.getresponse() as response:
            return response.status == 200 and response.getheader("X-Inkwell-Instance") == INSTANCE_ID
    except (OSError, HTTPException):
        return False
    finally:
        connection.close()


def main(windowless=False):
    import argparse
    parser = argparse.ArgumentParser(description="Start Inkwell, your offline PDF signing workspace.")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    try:
        server = LocalServer(("127.0.0.1", args.port), Handler)
    except OSError as error:
        message = f"Port {args.port} is busy. Use --port {args.port + 1} or close the app using this port."
        if windowless:
            if not is_running_here(args.port):
                raise RuntimeError(message) from error
            if not args.no_browser:
                os.startfile(f"http://127.0.0.1:{args.port}")
        else:
            print(message)
        return
    url = f"http://127.0.0.1:{server.server_port}"
    try:
        if windowless:
            if not args.no_browser:
                os.startfile(url)
        else:
            print(f"Inkwell is ready at {url}")
            print("Everything stays on this computer. Press Ctrl+C to close.")
            if not args.no_browser:
                threading.Timer(0.5, lambda: webbrowser.open(url)).start()
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        DOCUMENTS.clear()


if __name__ == "__main__":
    main()
