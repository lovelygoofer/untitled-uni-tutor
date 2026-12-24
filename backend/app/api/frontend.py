"""Serve the static frontend export on the backend's own origin (desktop app, #54).

The desktop app has no Node.js server: ``npm run build:desktop`` writes plain files,
and this router serves them from ``APP_FRONTEND_DIR``. The page and the API then share
one loopback origin, so the U5 Host/Origin checks apply unchanged.

Only files inside that folder are served. Every course shares the single exported
page ``courses/_``; the page reads the real course id from the URL.
"""

import re
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

COURSE_PATH = re.compile(r"courses/(?P<id>[^/.]+)(?P<rest>\.html|\.txt|/.+)?")
NOT_COURSE_IDS = frozenset({"_", "import"})
SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9_$.\-]+$")
MEDIA_TYPES = {".txt": "text/plain; charset=utf-8", ".html": "text/html; charset=utf-8"}
HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
}


def build_frontend_router(root: Path) -> APIRouter:
    root = root.resolve()
    if not (root / "index.html").is_file():
        raise RuntimeError(f"The frontend folder has no index.html: {root}")
    router = APIRouter(include_in_schema=False)

    def inside(relative: str) -> Path | None:
        parts = relative.split("/")
        if not all(SAFE_SEGMENT.fullmatch(part) and not part.startswith(".") for part in parts):
            return None
        candidate = (root / relative).resolve()
        if candidate.is_relative_to(root) and candidate.is_file():
            return candidate
        return None

    def resolve(path: str) -> Path | None:
        path = path.strip("/")
        if not path:
            return inside("index.html")
        if direct := inside(path):
            return direct
        match = COURSE_PATH.fullmatch(path)
        if match and match.group("id") not in NOT_COURSE_IDS:
            return inside("courses/_" + (match.group("rest") or ".html"))
        if "." in path.rsplit("/", 1)[-1]:
            return None
        return inside(path + ".html")

    @router.api_route("/{path:path}", methods=["GET", "HEAD"])
    async def frontend(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(status_code=404)
        file = resolve(path)
        status = 200
        if file is None:
            file, status = inside("404.html"), 404
            if file is None:
                raise HTTPException(status_code=404)
        headers = dict(HEADERS)
        if path.startswith("_next/static/"):
            headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            headers["Cache-Control"] = "no-cache"
        return FileResponse(
            file,
            status_code=status,
            headers=headers,
            media_type=MEDIA_TYPES.get(file.suffix),
        )

    return router
