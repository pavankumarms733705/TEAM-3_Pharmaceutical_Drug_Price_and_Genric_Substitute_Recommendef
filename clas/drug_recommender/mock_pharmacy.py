"""A local demo pharmacy website. ALL brands and prices are invented."""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# (group, brand, composition, form, release, pack, type, base price)
PRODUCTS = [
    ("pcm500", "BrandCalm", "Paracetamol 500mg", "tablet", "regular", 10, "branded", 32),
    ("pcm500", "GenPara", "Acetaminophen 500 mg", "tablet", "regular", 10, "generic", 11),
    ("pcmcaf", "BrandHead", "Paracetamol 500mg + Caffeine 30mg", "tablet", "regular", 10, "branded", 48),
    ("pcmcaf", "GenHead", "Caffeine (30mg) + Paracetamol (500mg)", "tablet", "regular", 10, "generic", 19),
    ("amoxclav", "BrandClav", "Amoxycillin 500mg + Clavulanic Acid 125mg", "tablet", "regular", 10, "branded", 210),
    ("amoxclav", "GenClav", "Amoxicillin 0.5g + Clavulanic Acid 125mg", "tablet", "regular", 10, "generic", 118),
    ("met500sr", "BrandGlu SR", "Metformin 500mg", "tablet", "sustained", 15, "branded", 45),
    ("met500sr", "GenMet SR", "Metformin 500mg", "tablet", "sustained", 15, "generic", 22),
    ("met500", "GenMet", "Metformin 500mg", "tablet", "regular", 15, "generic", 14),
    ("pcmsyp", "BrandKid", "Paracetamol 125mg/5ml", "syrup", "regular", 60, "branded", 42),
    ("pcmsyp", "GenKid", "Paracetamol 125 mg / 5 ml", "syrup", "regular", 60, "generic", 24),
    ("thy50", "BrandThy", "Levothyroxine 50mcg", "tablet", "regular", 100, "branded", 190),
    ("thy50", "GenThy", "Levothyroxine 0.05mg", "tablet", "regular", 100, "generic", 130),
]
PER_PAGE = 5


def serve(price_factor):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.path == "/robots.txt":
                return self.send("User-agent: *\nDisallow: /admin\n")
            page = int(self.path.split("page=")[-1]) if "page=" in self.path else 1
            rows = PRODUCTS[(page - 1) * PER_PAGE: page * PER_PAGE]
            html = "".join(
                f'<div class="product" data-name="{b}" data-composition="{c}" data-form="{f}" '
                f'data-release="{r}" data-pack="{n}" data-type="{t}" '
                f'data-mrp="Rs. {p * price_factor:.2f}"></div>'
                for _, b, c, f, r, n, t, p in rows)
            if page * PER_PAGE < len(PRODUCTS):
                html += f'<a rel="next" href="/catalog?page={page + 1}">Next</a>'
            self.send(html)

        def send(self, body):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body.encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}"
