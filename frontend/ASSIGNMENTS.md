# Assignments integration

Targets PR #41 at a437c93c155a51f6468705facce76531b85b379d.
Uses the verified list envelopes, create and patch JSON bodies, and empty
204 deletion response. The API client handles 204 without parsing JSON.
Until PR #41 is integrated, missing routes are reported as unavailable.

Personal deadlines use UTC explicitly for both input and display, avoiding
daylight-saving ambiguity. Official deadlines are read-only source strings.
Completion and skipping use the patch endpoint; only source=user exposes
deletion. Successful writes reload server records; no optimistic persistence.
Tests cover pure presentation and request path helpers. Live CRUD and browser
acceptance require a running backend with PR #41 integrated.
