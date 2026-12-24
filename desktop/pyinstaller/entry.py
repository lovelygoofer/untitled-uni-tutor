"""Entry point of the packaged desktop backend (uut-backend.exe), #54."""

import sys

from app.desktop import main

if __name__ == "__main__":
    sys.exit(main())
