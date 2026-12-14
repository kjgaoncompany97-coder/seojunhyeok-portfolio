# -*- coding: utf-8 -*-
"""Build the A4 part-by-part PDF of the career archive.

Serves the repo on a local port, loads print/career-archive.html in Chromium,
reports how full each A4 part page is, writes Seo_Junyeok_Career_Archive.pdf,
checks the PDF page count, and renders every page to PNG for a visual check.
"""
import functools
import http.server
import os
import socketserver
import sys
import threading

from playwright.sync_api import sync_playwright

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = "print/career-archive.html"
PDF = os.path.join(REPO, "Seo_Junhyeok_Career_Archive.pdf")
PNG_DIR = os.path.join(REPO, "print", "pages")
MM = 96.0 / 25.4  # CSS px per mm


def serve(directory):
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=directory)
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, port


def measure(page):
    return page.evaluate(
        """() => {
        const out = [];
        document.querySelectorAll('.page').forEach((p, i) => {
          const cs = getComputedStyle(p);
          const pr = p.getBoundingClientRect();
          const padTop = parseFloat(cs.paddingTop);
          const innerTop = pr.top + padTop;
          const innerBottom = pr.bottom - parseFloat(cs.paddingBottom);
          const foot = p.querySelector('.pg-foot');
          const footTop = foot ? foot.getBoundingClientRect().top : innerBottom;
          let low = innerTop, lowTag = '', lowCls = '';
          const scope = p.querySelector('.pg-body') || p;
          scope.querySelectorAll('*').forEach(el => {
            const er = el.getBoundingClientRect();
            if ((er.height === 0 && er.width === 0) || er.height === 0) return;
            if (er.bottom > low) { low = er.bottom; lowTag = el.tagName; lowCls = el.className || ''; }
          });
          const contentH = low - innerTop;
          const availH = footTop - innerTop;
          out.push({
            index: i + 1,
            part: p.dataset.part || '',
            pageH: pr.height / (96/25.4),
            footTopMm: (footTop - pr.top) / (96/25.4),
            scrollH: p.scrollHeight,
            clientH: p.clientHeight,
            contentBottom: contentH,
            availH: availH,
            fill: contentH / availH,
            slackMm: (availH - contentH) / (96/25.4),
            lowest: lowTag + '.' + String(lowCls).slice(0, 40),
            overflow: p.scrollHeight > p.clientHeight + 1
          });
        });
        return out;
      }"""
    )


def main():
    httpd, port = serve(REPO)
    url = "http://127.0.0.1:%d/%s" % (port, SRC)
    os.makedirs(PNG_DIR, exist_ok=True)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1000, "height": 1400})
            page.goto(url, wait_until="load")
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(600)
            page.emulate_media(media="print")
            page.wait_for_timeout(200)

            rows = measure(page)
            print("%-3s %-26s %8s %9s %8s  %s" % ("pg", "part", "page(mm)", "fill(%)", "slack(mm)", "overflow / lowest"))
            bad = False
            for r in rows:
                if r["overflow"] or r["slackMm"] < -0.5:
                    bad = True

            page.pdf(path=PDF, format="A4", print_background=True,
                     margin={"top": "0", "bottom": "0", "left": "0", "right": "0"},
                     prefer_css_page_size=True)
            browser.close()
    finally:
        httpd.shutdown()

    from pypdf import PdfReader
    reader = PdfReader(PDF)
    n = len(reader.pages)
    box = reader.pages[0].mediabox
    print("\nPDF: %s pages=%d  size=%.1f x %.1f mm  %.1f KB" % (
        os.path.basename(PDF), n, float(box.width) * 25.4 / 72, float(box.height) * 25.4 / 72,
        os.path.getsize(PDF) / 1024))
    if n != len(rows):
        print("!! page count %d does not match %d parts" % (n, len(rows)))
        bad = True

    import pymupdf
    from PIL import Image
    import hashlib
    DPI = 110
    mm_px = DPI / 25.4
    tag = hashlib.md5(open(os.path.join(REPO, SRC), "rb").read()).hexdigest()[:6]
    print("\nbuild", tag)
    print("%-3s %-26s %8s %10s %s" % ("pg", "part", "foot(mm)", "content(mm)", "빈 공간(mm)"))
    for i, pdfpage in enumerate(pymupdf.open(PDF), 1):
        pix = pdfpage.get_pixmap(dpi=DPI)
        path = os.path.join(PNG_DIR, "page-%02d-%s.png" % (i, tag))
        pix.save(path)
        im = Image.open(path).convert("L")
        w, h = im.size
        foot_top = rows[i - 1]["footTopMm"] * mm_px if i - 1 < len(rows) else h - 40
        limit = int(foot_top - 2 * mm_px)
        px = im.load()
        last = 0
        for y in range(limit, -1, -1):
            found = False
            for x in range(0, w, 2):
                if px[x, y] < 246:
                    found = True
                    break
            if found:
                last = y
                break
        gap = (limit - last) / mm_px
        part = rows[i - 1]["part"] if i - 1 < len(rows) else ""
        print("%-3d %-26s %8.1f %10.1f %8.1f  %s" % (
            i, part, foot_top / mm_px, (last + 2 * mm_px) / mm_px, gap,
            "OVERFLOW" if i - 1 < len(rows) and rows[i - 1]["overflow"] else ""))
        if i - 1 < len(rows) and (rows[i - 1]["overflow"] or gap < 0):
            bad = True
        print("    png", path, w, "x", h)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
