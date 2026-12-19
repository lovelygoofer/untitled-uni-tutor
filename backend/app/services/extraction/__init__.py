"""Tier-1 document extraction. See ``service.py`` and ``docs/EXTRACTION.md``.

Deliberately empty: the parser worker process imports this package on start, so it
must not pull in the database layer. Import from ``app.services.extraction.service``.
"""
