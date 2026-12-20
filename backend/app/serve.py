"""Supported local-only server launcher; never trust proxy headers."""

import argparse

import uvicorn

from app.core.config import Settings, get_settings


def run(settings: Settings, *, reload: bool = False) -> None:
    if settings.env == "production":
        raise RuntimeError("Production mode requires an approved authenticated design.")
    if settings.bind_host not in {"127.0.0.1", "::1"}:
        raise ValueError("Only loopback binding is supported.")
    uvicorn.run(
        "app.main:app",
        host=settings.bind_host,
        port=settings.bind_port,
        reload=reload,
        proxy_headers=False,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    run(get_settings(), reload=args.reload)


if __name__ == "__main__":
    main()
