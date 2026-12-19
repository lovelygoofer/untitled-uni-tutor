"""Regenerate the synthetic extraction fixtures in this folder.

Run from ``backend/``:  python tests/fixtures/extraction/make_fixtures.py

Every fixture is synthetic: written by this script, with no real course content or
personal data. PDFs are hand-assembled (small, readable objects); DOCX files come
from python-docx or are built as raw zip packages for the malformed cases.
"""

from __future__ import annotations

import datetime as dt
import io
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


# --------------------------------------------------------------------------- PDF


def _pdf_string(text: str) -> str:
    return "(" + text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"


def make_pdf(
    pages: list[list[str] | None],
    *,
    title: str | None = None,
    font: str = "Helvetica",
    encrypted: bool = False,
) -> bytes:
    """A minimal PDF. Each page is a list of text lines, or None for an image-only page."""
    objects: list[bytes] = []

    def add(body: str | bytes) -> int:
        objects.append(body.encode("latin-1") if isinstance(body, str) else body)
        return len(objects)

    catalog = add("")  # placeholders, filled below
    pages_obj = add("")
    font_obj = add(f"<< /Type /Font /Subtype /Type1 /BaseFont /{font} >>")
    kids: list[int] = []
    for lines in pages:
        if lines is None:
            content = b"q 0.9 g 72 72 468 648 re f Q"  # a grey rectangle, no text
        else:
            ops = ["BT", "/F1 12 Tf", "16 TL", "72 720 Td"]
            for line in lines:
                ops.append(f"{_pdf_string(line)} Tj T*")
            ops.append("ET")
            content = "\n".join(ops).encode("latin-1")
        stream = add(
            b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content
            + b"\nendstream"
        )  # fmt: skip
        page = add(
            f"<< /Type /Page /Parent {pages_obj} 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_obj} 0 R >> >> /Contents {stream} 0 R >>"
        )
        kids.append(page)
    objects[catalog - 1] = f"<< /Type /Catalog /Pages {pages_obj} 0 R >>".encode()
    kid_refs = " ".join(f"{k} 0 R" for k in kids)
    objects[pages_obj - 1] = f"<< /Type /Pages /Kids [{kid_refs}] /Count {len(kids)} >>".encode()
    info = add(f"<< /Title {_pdf_string(title)} /Producer (fixture) >>") if title else None
    encrypt = None
    if encrypted:
        # A standard security handler whose user password is not empty: PDFium asks
        # for a password and refuses to open the file (we never try to decrypt).
        encrypt = add(f"<< /Filter /Standard /V 1 /R 2 /P -4 /O <{'11' * 32}> /U <{'22' * 32}> >>")

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    trailer = f"<< /Size {len(objects) + 1} /Root {catalog} 0 R"
    if info:
        trailer += f" /Info {info} 0 R"
    if encrypt:
        trailer += f" /Encrypt {encrypt} 0 R /ID [<{'ab' * 16}> <{'ab' * 16}>]"
    trailer += " >>"
    out.write(f"trailer\n{trailer}\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


# -------------------------------------------------------------------------- DOCX


def make_docx() -> bytes:
    import docx

    document = docx.Document()
    document.core_properties.title = "Synthetic Lecture Notes"
    document.core_properties.subject = "Fixture"
    document.core_properties.author = "Fixture Author"
    fixed = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
    document.core_properties.created = fixed
    document.core_properties.modified = fixed
    document.add_heading("Week 1: Limits", level=1)
    document.add_paragraph("A limit describes the value a function approaches.")
    document.add_heading("Examples", level=2)
    document.add_paragraph("First example of a limit.", style="List Bullet")
    document.add_paragraph("Second example of a limit.", style="List Bullet")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Function"
    table.cell(0, 1).text = "Limit"
    table.cell(1, 0).text = "1/x as x grows"
    table.cell(1, 1).text = "0"
    document.add_paragraph("Closing paragraph after the table.")
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


def make_empty_docx() -> bytes:
    import docx

    out = io.BytesIO()
    docx.Document().save(out)
    return out.getvalue()


_DOCUMENT_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
    "<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>"
)


def _raw_docx(document_xml: str, extra: dict[str, bytes] | None = None) -> bytes:
    """A DOCX package written by hand, reusing python-docx's other parts."""
    base = zipfile.ZipFile(io.BytesIO(make_empty_docx()))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as package:
        for info in base.infolist():
            data = base.read(info.filename)
            if info.filename == "word/document.xml":
                data = document_xml.encode("utf-8")
            package.writestr(info.filename, data)
        for name, data in (extra or {}).items():
            package.writestr(name, data)
    return out.getvalue()


def make_xxe_docx() -> bytes:
    """document.xml declares an external entity; it must never be resolved."""
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<!DOCTYPE w:document [<!ENTITY secret SYSTEM "file:///etc/hostname">'
        '<!ENTITY inner "INNER-ENTITY-TEXT">]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>before &secret; &inner; after</w:t></w:r></w:p>"
        "</w:body></w:document>"
    )
    return _raw_docx(xml)


def make_macro_docx() -> bytes:
    return _raw_docx(_DOCUMENT_XML.format(text="macro"), {"word/vbaProject.bin": b"\x00" * 64})


def make_encrypted_docx_stub() -> bytes:
    """Structural stub of a password-protected Office file: an OLE (CFB) header and
    the UTF-16 name of the "EncryptedPackage" stream. Not a complete CFB container."""
    header = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504
    directory = "EncryptedPackage".encode("utf-16-le").ljust(64, b"\x00") + b"\x00" * 64
    return header + directory + b"\x00" * 512


# --------------------------------------------------------------------- text-like

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <title>Synthetic Course: Lecture 1</title>
  <meta name="description" content="A synthetic course page used as a test fixture.">
  <link rel="canonical" href="https://example.org/course/lecture-1">
  <style>body { color: red; }</style>
  <script>document.write("SCRIPT-TEXT-MUST-NOT-APPEAR");</script>
</head>
<body>
  <header><p>HEADER-TEXT-MUST-NOT-APPEAR</p></header>
  <nav><a href="/home">NAV-TEXT-MUST-NOT-APPEAR</a></nav>
  <main>
    <h1>Lecture 1: Introduction</h1>
    <p>Read the <a href="https://example.org/notes.pdf">lecture notes</a> before class.
       Avoid <a href="javascript:alert(1)">this link</a>.</p>
    <h2>Topics</h2>
    <ul>
      <li>Sets and functions</li>
      <li>Proof techniques</li>
    </ul>
    <table>
      <tr><th>Week</th><th>Topic</th></tr>
      <tr><td>1</td><td>Introduction</td></tr>
    </table>
    <pre>print("never executed")</pre>
    <form><input value="FORM-TEXT-MUST-NOT-APPEAR"></form>
    <div>Loose text in a div.</div>
  </main>
  <footer>FOOTER-TEXT-MUST-NOT-APPEAR</footer>
</body>
</html>
"""

MARKDOWN = """# Problem Set 1

Solve the following problems.
Show your work.

## Part A

- Compute the derivative.
- Simplify the result.

```python
print("never executed")
```
"""

PLAIN = "First paragraph line one.\nLine two.\n\nSecond paragraph.\n"
CODE = "def area(r):\n    return 3.14159 * r * r\n\nprint(area(2))\n"
VTT = """WEBVTT

NOTE synthetic captions

00:00:01.000 --> 00:00:04.000
<v Lecturer>Welcome to the <b>first</b> lecture.

00:00:05.500 --> 00:00:08.000
Today we cover limits.
"""
SRT = """1
00:00:01,000 --> 00:00:03,000
Hello and welcome.

2
00:00:04,000 --> 00:00:06,500
Let us begin.
"""
SRT_BAD_TIMESTAMP = """1
00:00:01,000 --> 00:00:03,000
Readable cue.

2
00:00:xx,000 --> 00:00:06,500
Cue with a broken timestamp.
"""


FIXTURES: dict[str, bytes] = {}


def build() -> dict[str, bytes]:
    sample_pdf = make_pdf(
        [
            ["Lecture 1: Introduction", "Calculus studies change."],
            ["Page two text", "Limits and derivatives."],
        ],
        title="Synthetic PDF",
    )
    return {
        "sample.pdf": sample_pdf,
        "scanned.pdf": make_pdf([None, None]),
        "mixed.pdf": make_pdf([["Only the first page has text."], None]),
        "encrypted.pdf": make_pdf([["secret"]], encrypted=True),
        "truncated.pdf": sample_pdf[: len(sample_pdf) // 2],
        "malformed.pdf": b"%PDF-1.4\nthis is not a real pdf body\n%%EOF\n",
        "sample.docx": make_docx(),
        "empty.docx": make_empty_docx(),
        "xxe.docx": make_xxe_docx(),
        "macro.docx": make_macro_docx(),
        "encrypted.docx": make_encrypted_docx_stub(),
        "truncated.docx": make_docx()[:3000],
        "page.html": HTML_PAGE.encode("utf-8"),
        "notes.md": MARKDOWN.encode("utf-8"),
        "plain.txt": PLAIN.encode("utf-8"),
        "area.py": CODE.encode("utf-8"),
        "lecture.vtt": VTT.encode("utf-8"),
        "lecture.srt": SRT.encode("utf-8"),
        "bad-timestamp.srt": SRT_BAD_TIMESTAMP.encode("utf-8"),
    }


if __name__ == "__main__":
    for name, data in build().items():
        (HERE / name).write_bytes(data)
        print(f"wrote {name} ({len(data)} bytes)")
