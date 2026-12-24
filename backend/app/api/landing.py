"""``GET /``: a small page that identifies the running backend (#81).

It links to the health check and the interactive API docs and points to the
frontend. It does not check the database itself, so it makes no claim about it.
No settings values other than the frontend address are shown.
"""

from __future__ import annotations

from html import escape
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response

from app.core.config import APP_NAME, APP_VERSION, Settings, get_settings

router = APIRouter()

HEALTH_PATH = "/api/health"
DOCS_PATH = "/api/docs"
DEFAULT_FRONTEND = "http://localhost:3000"


def frontend_url(settings: Settings) -> str:
    """The configured frontend address: the first allowed CORS origin."""
    origins = settings.cors_origin_list
    return origins[0] if origins else DEFAULT_FRONTEND


def landing_data(settings: Settings) -> dict[str, Any]:
    url = frontend_url(settings)
    return {
        "name": APP_NAME,
        "service": "backend API",
        "version": APP_VERSION,
        "status": "running",
        "health": HEALTH_PATH,
        "docs": DOCS_PATH,
        "frontend": url,
        "frontend_is_default": url == DEFAULT_FRONTEND,
    }


def landing_html(data: dict[str, Any]) -> str:
    e = {k: escape(str(v), quote=True) for k, v in data.items()}
    note = (
        " (the development default)"
        if data["frontend_is_default"]
        else " (configured by <code>APP_CORS_ORIGINS</code>)"
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e["name"]} backend</title>
<style>
body {{ font: 16px/1.5 system-ui, sans-serif; max-width: 40rem; margin: 3rem auto;
  padding: 0 1rem; color: #1c1917; }}
code {{ background: #f5f5f4; padding: 0 .25rem; border-radius: .25rem; }}
a {{ color: inherit; }}
li {{ margin: .4rem 0; }}
.muted {{ color: #57534e; font-size: .9rem; }}
</style>
</head>
<body>
<main>
<h1>{e["name"]} backend API</h1>
<p>The backend is running (version {e["version"]}).
This address serves the API only; the study app is the frontend.</p>
<ul>
<li><a href="{e["frontend"]}">Open the dashboard</a> at <code>{e["frontend"]}</code>{note}</li>
<li><a href="{e["health"]}">Health check</a> (<code>{e["health"]}</code>):
  checks the database and migrations when you open it</li>
<li><a href="{e["docs"]}">Interactive API docs</a> (<code>{e["docs"]}</code>)</li>
</ul>
<p class="muted">If the dashboard does not load, start the frontend with
<code>npm run dev</code> in <code>frontend/</code>.</p>
</main>
</body>
</html>
"""


@router.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def landing(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> Response:
    data = landing_data(settings)
    headers = {
        "Cache-Control": "no-store",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; "
        "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        "X-Content-Type-Options": "nosniff",
    }
    accept = request.headers.get("accept", "")
    if "application/json" in accept and "text/html" not in accept:
        return JSONResponse(data, headers=headers)
    return HTMLResponse(landing_html(data), headers=headers)
