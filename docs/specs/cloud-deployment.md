# Specification: Optional Cloud Deployment Profile

**Issue:** #12 · **Parent:** #4 · **Status:** Decided at specification level (D-020 in `docs/DECISIONS.md`): no cloud work now; local backup/restore prioritized under D-008
**Related:** authentication (#11), file store (#6 §4.1), AI integrations (#7), backup and restore (D-008) · **Baseline:** SPEC — local web application (unchanged by this document)

Issue #12 asks whether a hosted deployment is worth supporting, without making the product cloud-first. This document compares the options, documents a threat model and data flows, and recommends a staged answer. The owner answered the decisions in section 9 on PR #26 (recorded as D-020). Approval is at specification level only: it does not authorize implementing optional or deferred parts early. No server is rented and no recurring hosting cost is incurred without a separate explicit decision (C3). No hosting provider is chosen here (requirement 9).

## 1. What would cloud access be for?
Answers open questions 1 and 2. The concrete reasons a single student might want it:

1. **Use from other devices** — check the schedule on a phone, work on a laptop away from home.
2. **Always on** — no need to keep the home PC running.
3. **Heavier work elsewhere** — OCR or code runs on a machine with more power.

Reason 1 does **not** need cloud hosting: the home PC can be reached privately from the user's own devices (§2, profile **R**). Reasons 2 and 3 do. Multi-user hosting is not a goal (#11 recommends deferring it), so every hosted profile below is **single-user**.

## 2. Deployment profiles
| Profile | What it is | Who runs it | Needs auth (#11) | Status |
|---|---|---|---|---|
| **L — Local** (default) | Backend and frontend on the user's PC, bound to `127.0.0.1` | User | No | The approved baseline. Always fully functional without any cloud account. |
| **R — Remote access to local** | Profile L, plus a private network (mesh VPN such as Tailscale, or WireGuard, or an SSH tunnel) so the user's own devices can reach it | User | Yes (owner login, #11 §5) | Recommended first step if remote access is wanted. Almost no new code beyond #11 §5. |
| **S — Self-hosted single-user server** | The same app packaged as containers on a small server the user rents or owns (home server, VPS), behind a reverse proxy with TLS | User | Yes | Possible second step, documented as an optional profile. |
| **M — Managed service** | Someone operates the app for users | A provider | Yes, multi-user | **Not recommended**: it implies multi-user support, operations, billing and responsibility for other people's data. |

**Recommendation:** none now; if wanted, **R first**, **S later**, **M rejected** (open question 4: self-hostable only).

## 3. Architecture of profile S
```
 Browser (user's devices)
     │  HTTPS (TLS certificate managed by the reverse proxy)
     ▼
 Reverse proxy (Caddy or similar)  ── only ports 80/443 open; optionally only reachable through the VPN
     │                    │
     ▼                    ▼
 Frontend (Next.js      Backend (FastAPI, uvicorn)
 standalone server)       │   ├─ SQLite database  ──┐
                          │   ├─ File store (blobs) ─┤  on one persistent volume
                          │   └─ Job worker (in-process, #5 D3)
                          │
                          ├──► OCW (downloads, polite rate limits, #5 §7)
                          └──► AI providers (#7), only with consent
 Backups ──► encrypted copies to a second location (another disk, or object storage)
```

- **Containers:** one image for the backend, one for the frontend, built from Dockerfiles in the repository, plus a `compose.yaml` for profile S. Images contain no secrets (requirement 7).
- **Database:** SQLite remains the database, on a **persistent volume**. For one user it is fast and simple. It must not live on ephemeral container storage or on a network filesystem that doesn't support SQLite's file locking (requirement 8). Hosting platforms that only offer ephemeral disks are unsuitable for this profile unless a persistent volume is attached.
- **Files:** the content-addressed file store (#6 §4.1) on the same volume. An object-storage backend for `FileStore` is possible later because all file access goes through that interface, but is not needed for one user.
- **Background work:** the in-process job worker stays. Heavy OCR or code execution on the server follows the same limits as locally (#6 §8, #10).
- **Configuration:** the same `APP_*` variables. Secrets (AI keys, the session secret) come from the host's environment or a secrets file mounted read-only, never from the image or the repository.
- **Migrations:** `alembic upgrade head` runs at container start, after an automatic pre-migration backup (§5). A failed migration stops the start and keeps the old data untouched.
- **Updates and rollback:** images are tagged by version; rolling back means starting the previous image **and** restoring the pre-migration backup if the schema changed (Alembic downgrades exist but are not relied on for data safety).
- **Observability:** structured logs to stdout (with the redaction from #7 §5), the existing `/api/health` for uptime checks, and disk-usage warnings. No third-party telemetry.

## 4. Threat model (profiles R and S)
| Threat | Mitigation |
|---|---|
| App reachable by strangers | R: only through the private network. S: reverse proxy with TLS, owner login (#11 §5), optionally restricted to the VPN. The app refuses to bind beyond loopback without authentication (#11 §4). |
| Credential guessing | Argon2id hashes, rate limiting, audit of failed logins (#11 §5) |
| Traffic interception | TLS only; `Secure` cookies; HSTS at the proxy |
| Stolen AI keys | Keys only in server environment or secrets file; never sent to the browser; redacted from logs (#7 §5) |
| Server compromise or provider access | Minimal image, non-root user, only the proxy port exposed, automatic OS security updates; data on the provider's disks is readable by the provider, so encrypted backups and a provider in an acceptable jurisdiction (§6) |
| Data loss | Daily backups to a second location with restore tested (§5) |
| Malicious content (OCW pages, uploads, code) | The same parsing limits, process separation and sandboxing as locally (#5, #6, #10). Code execution stays off on servers unless the runner is available and the owner enables it. |
| Exposed development server | Never: the development servers (`uvicorn --reload`, `next dev`) are documented as local-only, and the production profile uses production builds (requirement 3) |
| Cost runaway | AI soft budget (#7 §9); fixed-price server; download quotas (#5 §6.4) |

## 5. Backup, restore and disaster recovery
Applies to every profile; for L it's good practice, for S it's required (requirement 5).
- **Consistent database copy:** SQLite's online backup (`VACUUM INTO` or the backup API) while the app runs, never a plain file copy of a live database.
- **Files:** the file store is content-addressed and append-mostly, so incremental copies (only new blobs) are cheap.
- **Format:** the full-fidelity JSON backup and file manifest from D-008 for portability between machines and versions, plus the raw SQLite copy for fast restore.
- **Schedule (S):** daily, keeping 7 daily and 4 weekly copies, encrypted before leaving the server, stored in a second location.
- **Restore** is a documented, tested command. A restore drill is part of the profile's acceptance (restore onto a clean machine and open the app).
- **Moving between profiles:** backup on L, restore on S (and back) with the same commands. Local mode never depends on the server.

## 6. Data ownership, residency, retention and deletion
Requirement 6, answering the privacy part of open question 3.
- The user owns all data. Profiles R and S keep it on hardware the user controls or rents; no project-operated service ever receives it.
- On a rented server, the hosting provider can technically access the disk. The user chooses the provider and region; the documentation says this plainly.
- Retention and deletion follow #6 §4.2 everywhere. On S, permanent deletion also covers backups after their rotation period, which the documentation states (deleted data can survive in backups until they rotate out).
- Export at any time through the JSON backup.

## 7. Cost model
Answers the budget part of open question 3. Indicative only, to be checked when a provider is chosen:

| Item | Profile R | Profile S |
|---|---|---|
| Hosting | none (the home PC) | a small virtual server (1–2 vCPU, 2 GB RAM, 20–40 GB disk) typically costs a few to around ten US dollars per month at mainstream providers |
| Domain | not needed (VPN names) | optional, roughly the price of a domain per year; not needed when only reached through a VPN |
| TLS certificate | provided by the VPN tool | free (ACME, via the reverse proxy) |
| Backup storage | a second local disk | object storage for a few GB costs well under a dollar per month at most providers |
| VPN | free personal tiers exist (Tailscale), or self-run WireGuard | same |
| AI usage | the same as local, from the user's provider account (#7 §9) | same |
| **Operational burden** | Low: keep the PC on, keep the VPN app running | Moderate: server updates, monitoring disk and backups, restore drills, renewing anything that expires |

## 8. What changes in the code base
Nothing for profile L. For R: the authentication work in #11 §5 and the hardening in #11 §4. For S additionally: Dockerfiles and `compose.yaml`; a production start script that runs migrations after a backup; the Next.js standalone output; configuration for the trusted host names and the public origin; documentation (`docs/deploy/self-hosted.md`) including a restore drill. All optional and not required for any earlier milestone.

## 9. Decisions
| # | Decision | Recommendation | Owner decision |
|---|---|---|---|
| C1 | Concrete use case (open question 1) | Use from the owner's other devices. Nothing that needs a managed cloud service. | **Decided:** other-device access is a possible future convenience, not a current requirement. |
| C2 | Remote access from own devices vs multi-user hosting (open question 2) | Own devices only; no multi-user hosting (consistent with #11 U2). | **Accepted:** if remote access is ever added, it is for the owner's own devices only. |
| C3 | Budget and privacy (open question 3) | Prefer zero-cost profile R; if S, a small fixed-price server chosen by the owner, data in a jurisdiction the owner accepts, encrypted backups. | **Decided:** prefer zero-cost private-network access to the home PC. No rented server or recurring hosting cost without a separate explicit decision. |
| C4 | Self-hosted vs managed (open question 4) | Self-hostable only. No managed service. | **Accepted.** |
| C5 | Whether to build anything now | No. Write the backup/restore commands (useful locally) when D-008 is implemented; do profile R together with #11 U3 when the owner wants remote access; profile S after that, only if needed. | **Accepted:** no cloud deployment work now. Reliable local backup/restore is prioritized as part of D-008; profile R revisited only if requested. |
| C6 | Database in hosted mode | SQLite on a persistent volume; no move to a database server for a single user. | **Accepted** for any hosted profile that is ever approved. |
| C7 | Reverse proxy and TLS | A reverse proxy with automatic ACME certificates (Caddy is the simplest), or the VPN's own certificates. Chosen when S is built. | **Deferred** until deployment is requested; prefer VPN-provided certificates or Caddy with automatic TLS where appropriate. |
| C8 | Backups | Online SQLite backup + JSON/manifest backup (D-008); daily, 7 daily + 4 weekly, encrypted, second location; restore drill required. | **Accepted** for any future hosted profile. Local backup/restore is implemented earlier, as part of D-008. |

Recorded as D-020. No cloud implementation follows. The local backup/restore in §5 is built earlier, as part of D-008.

## 10. Acceptance criteria for implementing a profile (later)
- Local mode works with no cloud credentials and no network access other than OCW and optional AI (requirement 1).
- The hosted profile is opt-in and documented separately (requirement 2).
- A fresh server can be set up from the documentation alone; the app is reachable only over HTTPS and only after login.
- A backup taken on L restores on S and the reverse; a restore drill on a clean machine succeeds.
- A failed migration leaves the previous version runnable with its data.
- No secret appears in images, the repository, the browser bundle or logs.

## 11. Known limitations
- SQLite with one writer suits one user; it is not a path to many concurrent users.
- On rented servers, the provider can access data at rest; encryption at rest on the server doesn't protect against the provider itself.
- Running services on a server adds maintenance that local mode doesn't have.
