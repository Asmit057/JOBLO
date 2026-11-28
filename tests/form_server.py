"""A tiny local web server with ATS-like application forms, so the browser engine can be tested for real
without touching any real job site."""

import email
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

FIELDS = """
<label for="first_name">First Name *</label><input id="first_name" name="first_name" required>
<label for="last_name">Last Name *</label><input id="last_name" name="last_name" required>
<label for="email">Email *</label><input id="email" name="email" type="email" required>
<label for="phone">Phone</label><input id="phone" name="phone" type="tel">
<label for="resume">Resume/CV *</label><input id="resume" name="resume" type="file" required>
<label for="linkedin">LinkedIn Profile</label><input id="linkedin" name="linkedin">
<label for="auth">Are you legally authorized to work in India? *</label>
<select id="auth" name="auth" required><option value="">Select...</option><option>Yes</option><option>No</option></select>
<label for="gender">Gender</label>
<select id="gender" name="gender"><option value="">Select...</option><option>Male</option><option>Female</option>
<option>Decline to self-identify</option></select>
<fieldset><legend>Willing to relocate? *</legend>
<label><input type="radio" name="relocate" value="yes" required>Yes</label>
<label><input type="radio" name="relocate" value="no">No</label></fieldset>
"""


def page(body: str) -> str:
    return f"<!doctype html><html><head><title>Job</title></head><body><h1>Backend Engineer</h1>{body}</body></html>"


def form(action: str = "/submit", extra: str = "", attrs: str = "") -> str:
    return (f'<form id="application-form" action="{action}" method="post" enctype="multipart/form-data" {attrs}>'
            f'{FIELDS}{extra}<button type="submit">Submit application</button></form>')


PAGES = {
    "/form": page(form()),
    "/job": page('<p>Great role.</p><a href="/form">Apply now</a>'),
    "/captcha": page(form(extra='<div class="g-recaptcha" data-sitekey="test-key"></div>')),
    "/login": page('<form action="/login"><label>Email<input name="u"></label>'
                   '<label>Password<input type="password" name="p"></label><button>Sign in</button></form>'),
    "/question": page(form(extra='<label for="why">Why do you want to join us? *</label>'
                                 '<textarea id="why" name="why" required></textarea>')),
    "/silent-form": page(form(action="/silent")),
    # A person completes the CAPTCHA and submits a few seconds later (simulated by a timer).
    "/assist-user": page(form(extra='<div class="g-recaptcha" data-sitekey="test-key"></div>')
                         + "<script>setTimeout(() => document.forms[0].submit(), 4000)</script>"),
    # Fields rendered without a <form> element, like Ashby's application page.
    "/spa": page('<div id="app"><label for="n">Full name *</label><input id="n" required>'
                 '<label for="e">Email *</label><input id="e" type="email" required>'
                 '<label for="r">Resume *</label><input id="r" type="file" required>'
                 '<label for="p">Phone</label><input id="p" type="tel"><button>Submit Application</button></div>'),
    "/validation": page(form(attrs='onsubmit="event.preventDefault(); document.getElementById(\'email\')'
                                   '.setAttribute(\'aria-invalid\', \'true\'); document.body.insertAdjacentHTML('
                                   '\'beforeend\', \'<div role=alert>Email is invalid</div>\')"')),
}


class FormServer:
    def __init__(self) -> None:
        self.submissions: list[dict[str, Any]] = []
        server_self = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:  # silence
                pass

            def _send(self, html: str, code: int = 200) -> None:
                data = html.encode()
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/robots.txt":
                    return self._send("User-agent: *\nAllow: /\n")
                html = PAGES.get(self.path.split("?")[0])
                self._send(html or "not found", 200 if html else 404)

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", 0))
                raw = self.rfile.read(length)
                msg = email.message_from_bytes(
                    f"Content-Type: {self.headers['Content-Type']}\r\n\r\n".encode() + raw)
                fields: dict[str, Any] = {}
                for part in msg.walk() if msg.is_multipart() else []:
                    name = part.get_param("name", header="content-disposition")
                    if not name:
                        continue
                    filename = part.get_filename()
                    payload = part.get_payload(decode=True) or b""
                    fields[name] = {"filename": filename, "bytes": payload} if filename else payload.decode()
                server_self.submissions.append({"path": self.path, "fields": fields})
                if self.path == "/submit":
                    return self._send(page("<h2>Thank you for applying!</h2><p>We will be in touch.</p>"))
                return self._send(page("<p>Processing...</p>"))

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self) -> "FormServer":
        self.thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
