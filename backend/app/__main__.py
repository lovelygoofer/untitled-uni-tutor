"""Start the backend safely: ``python -m app`` (from the ``backend`` folder).

Listens on ``APP_HOST``/``APP_PORT`` (default 127.0.0.1:8000) and refuses any
non-loopback address, because the app has no authentication (decision U5).
"""

import uvicorn

from app.core.config import get_settings
from app.core.security import InsecureBindError, ensure_loopback_host


def main() -> None:
    settings = get_settings()
    try:
        ensure_loopback_host(settings.host)
    except InsecureBindError as exc:
        raise SystemExit(str(exc)) from None
    uvicorn.run("app.main:app", host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
