# Specification: Optional Authentication and Multi-User Support

**Issue:** #11 · **Parent:** #4 · **Status:** Decided at specification level (D-019 in `docs/DECISIONS.md`): local hardening (U5) approved; remote access and multi-user deferred
**Related:** optional cloud deployment (#12) · **Baseline:** SPEC — local web application, one user (unchanged by this document)

Issue #11 asks for an exploration, not a feature. This document does **not** change the approved single-user baseline. It answers the issue's questions, proposes what to do now (a small amount of local hardening that is useful regardless) and what to defer, and documents the path if multi-user support is ever wanted. The owner answered the decisions in section 9 on PR #26 (recorded as D-019). Approval is at specification level only: it does not authorize implementing optional or deferred parts early.

## 1. Which need are we talking about?
Answers open question 1. "Multi-user" covers three very different needs:

| Need | Example | What it really requires |
|---|---|---|
| **A. Several profiles on one device** | A second person in the household wants their own courses; or the same person wants a "test" profile | Separate data. No passwords are needed if the people trust each other; the OS already separates people who don't. |
| **B. Remote access by the same user** | Checking deadlines from a phone or laptop while the app runs on the home PC (or on a server, #12) | Authentication of one owner, protection of the connection, and not exposing the app to the internet. |
| **C. Independent users on a shared instance** | Friends or a study group using one hosted copy | Real accounts, per-user data isolation everywhere, account recovery and deletion, operational responsibility for other people's data. |

There is no concrete use case for **C** today, and SPEC lists "multi-user/social features" as out of scope. **B** is plausible and is the one that interacts with #12. **A** can be solved almost for free.

## 2. Can Windows accounts solve the immediate need?
Answers open question 2. **Yes, for need A**, with one small change. Today the database and file store default to `./data/` *inside the repository checkout* (`APP_DATABASE_URL`, `APP_STORAGE_DIR`). If two Windows users each have their own checkout, or each set those two variables to a folder in their own profile (`%LOCALAPPDATA%\UntitledUniTutor\`), their data is fully separated by the operating system's own file permissions, with no application code at all.

**Recommendation:** document this in the README ("Using the app with more than one Windows account"), and later consider making the per-user application data folder the default for a packaged release. No in-app profiles.

An **in-app profile switcher** (one SQLite file per profile, chosen at startup) is possible later if the owner wants profiles inside one Windows account. It must be described honestly as **convenience, not security**: anyone who can use the browser can switch profiles.

## 3. Is authentication worth it now?
Answers open question 3. **Not for the local single-user workflow.** Adding login to an app that only listens on `127.0.0.1` adds a password to remember, account recovery to design and code to maintain, and protects against almost nothing that the OS login doesn't already cover.

Authentication becomes necessary the moment the app is reachable from **another device** (need B) or by **another person** (need C). The rule is therefore: **the app refuses to listen on anything other than a loopback address unless authentication is configured** (§5).

## 4. Local hardening to do now (independent of accounts)
"Local only" does not mean "safe from the browser". A web page the user visits can make the browser send requests to `http://localhost:8000`. CORS stops that page from *reading* responses, but not from *sending* some requests, and DNS rebinding can make an attacker's domain resolve to `127.0.0.1`. These measures are cheap and useful even with one user:

1. **Bind to loopback by default.** Document `127.0.0.1` as the only supported host in local mode (uvicorn's default). Add a startup check: if `APP_ENV=production` or the host is not loopback and no authentication is configured, refuse to start with a clear message.
2. **Host header check** (protects against DNS rebinding): only accept requests whose `Host` is `localhost`, `127.0.0.1` or `[::1]` with the configured port, using Starlette's `TrustedHostMiddleware`.
3. **Cross-site request protection:** state-changing endpoints accept only `application/json` bodies (which a plain HTML form can't send cross-site without CORS preflight) and require a custom header (e.g. `X-Requested-With: untitled-uni-tutor`) that the frontend always sends. Requests with an `Origin` that isn't in `APP_CORS_ORIGINS` are rejected for unsafe methods.
4. **No wildcard CORS**, ever (already true).

These are small backend changes. Decision U5 requires them **before the first state-changing API endpoint is exposed**. They are defence in depth: no single one of them is sufficient CSRF protection on its own, so all of them are applied together. Binding to a non-loopback address stays refused unless a separately approved, authenticated remote mode exists.

## 5. If remote access by the owner is wanted (need B)
Design, to be implemented only after the owner chooses it (U3) and together with #12:

- **Network first:** the recommended way to reach the app from one's own devices is a **private network** (a mesh VPN such as Tailscale or plain WireGuard) or an SSH tunnel, so the app is never reachable from the public internet. Port forwarding on a home router is not supported.
- **One owner account, no sign-up.** Enabling remote mode runs a setup command that creates the single owner credential. There is no registration page.
- **Credential:** a password hashed with **Argon2id** through an established library (`argon2-cffi`, or `pwdlib`), never a home-grown scheme. Passkeys (WebAuthn, through an established library) are a good later addition, because they remove passwords entirely.
- **Sessions:** server-side session records in SQLite with a random 256-bit ID, sent as a cookie with `HttpOnly`, `Secure`, `SameSite=Strict`, a 7-day idle timeout and a 30-day absolute timeout; the session ID is rotated on login; logout and "sign out everywhere" delete the records. Session IDs are stored hashed.
- **HTTPS is mandatory** in remote mode (the VPN's TLS certificates, or a reverse proxy, #12). The `Secure` cookie flag makes plain-HTTP use fail closed.
- **Login protection:** rate limiting and increasing delays after failed attempts; failed and successful logins recorded in the audit log without the password.
- **Authorization at the backend:** a single dependency on every API route requires a valid session in remote mode; the frontend hiding things is never the control. The health endpoint stays public but reveals nothing beyond up/down.
- **Recovery:** a command-line reset on the host machine (whoever controls the host controls the data anyway). No email-based recovery, which would need an email service and personal data.

## 6. If independent users are ever wanted (need C)
Recommendation: **defer, and decide against it unless a concrete use case appears** (U2). For the record, it would need:

- **Identity:** accounts through an established library or an external identity provider (OpenID Connect); still no home-grown password or session crypto.
- **Data isolation:** an `owner_id` on every top-level record (courses, submissions, stored files, evaluations, AI operations, audit events), enforced in one place in the data-access layer and covered by tests that try to read and change every resource type as the wrong user. File-store blobs are content-addressed and shared (#6 §4.1), so cross-user access must be checked through `file_references`, never by blob hash alone; deduplication across users must not reveal that another user has the same file.
- **Roles:** none beyond "user" (and possibly "instance admin" for operations). No teacher/student roles without a concrete need.
- **Account lifecycle:** creation, export (the JSON backup from D-008, scoped to the user), deletion (the trash → permanent-delete flow from #6 §4.2, per user), and a privacy notice.
- **AI keys:** per-user keys or a shared instance key with per-user usage limits (#7). Per-user consent records.
- **Operational duties:** backups, breach response, abuse handling. This is the main reason to avoid it.

## 7. Keeping the door open without paying for it now
Cheap habits that make a later move possible, without adding accounts:
- Keep all database access in services and repositories that receive their scope (course, and later owner) as a parameter, not from global state. This is how the code is already structured.
- Don't put user-identifying data in file paths or blob names (already true: content-addressed store).
- **Migration path, if C is ever approved:** an Alembic migration adds `users` and `owner_id` columns (nullable first), creates the first user from the existing installation, back-fills `owner_id` for every row, then makes the column required. The single-user mode keeps working as "one user, no login" on loopback.

## 8. Risks and costs
| Item | Cost or risk |
|---|---|
| Local hardening (§4) | Small; a few middleware and header checks with tests |
| Remote owner access (§5) | Moderate: login UI, sessions, rate limiting, setup command, HTTPS documentation. Risk: misconfiguration exposing the app; mitigated by refusing to bind beyond loopback without auth and by recommending a VPN |
| Multi-user (§6) | Large and permanent: every query, file access and AI record gains an ownership check; tests multiply; legal and operational duties for other people's data |

## 9. Decisions
| # | Decision | Recommendation | Owner decision |
|---|---|---|---|
| U1 | Which need, if any (open question 1) | None urgently. A is solved by Windows accounts (U4); B is the only one worth designing; C has no use case. | **Decided:** no immediate need for in-app profiles or remote access; remote access may be reconsidered if actually needed. |
| U2 | Multi-user support (need C) | **Defer** (effectively reject for now). Revisit only with a concrete use case. Record the decision so it isn't silently reopened. | **Accepted:** independent multi-user support deferred. |
| U3 | Remote access by the owner (need B) | Defer until #12 is decided. If wanted: one owner account, Argon2id, server-side sessions, HTTPS, reachable only through a private network (§5). | **Deferred:** no remote access until the owner explicitly requests it and the cloud/private-network design is settled. |
| U4 | Separate Windows accounts for separate people (open question 2) | Yes. Document per-account data folders in the README; no in-app profiles for now. | **Accepted.** Document per-account data locations. |
| U5 | Local hardening (§4) | Do it now, in a small PR independent of everything else: loopback-only check, Host header check, JSON-only and custom-header protection for unsafe methods. | **Accepted, with timing:** implement before the first state-changing API is exposed. These checks are defence in depth, not individually sufficient CSRF protection. Non-loopback binding stays refused unless a separately approved authenticated remote mode exists. |
| U6 | Authentication libraries if ever needed | `argon2-cffi` or `pwdlib` for password hashing; an established WebAuthn library for passkeys; an OpenID Connect library only for need C. | **Accepted.** No authentication dependencies until authentication is actually approved. |
| U7 | Schema preparation for multi-user | None now; keep scoping in services (§7). | **Accepted.** No multi-user schema fields now. |

Recorded as D-019. Only U5 leads to implementation, before the first state-changing endpoint; nothing else in this document is to be built until the owner explicitly asks.

## 10. Testing
- **Now (U5):** requests with a foreign `Host` header are rejected; a cross-origin form-encoded `POST` is rejected; a `POST` without the custom header is rejected; startup refuses a non-loopback host without authentication.
- **If U3 is implemented:** login success and failure; rate limiting; session cookie flags; session expiry and rotation; logout everywhere; every route rejects unauthenticated requests in remote mode; passwords and session IDs never appear in logs.
- **If C is ever implemented:** an automated cross-user access test for every resource type and every endpoint.

## 11. Known limitations
- In local mode, anyone who can use the logged-in Windows session can use the app. That is the intended trust boundary.
- In-app profiles, if added, would not be a security boundary.
