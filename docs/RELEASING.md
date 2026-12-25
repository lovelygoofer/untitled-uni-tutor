# Releasing the desktop app and automatic updates

Installed copies of Untitled Uni Tutor check the project's latest GitHub Release
for a newer version. They tell the user and install it only when the user chooses to.
This page is for maintainers. It covers the one-time setup, how a release is made,
and how updates are kept safe.

## How updates work
- **Where the app looks:** each copy checks
  `https://github.com/lovelygoofer/untitled-uni-tutor/releases/latest/download/latest.json`.
  That is the `latest.json` file attached to the newest published release. Drafts and
  pre-releases are never offered.
- **Signing:** every installer offered as an update is signed with the project's
  updater key. The app holds the matching public key and checks the signature of
  the downloaded installer before running it. A file that doesn't match is discarded
  and nothing is installed. Tauri uses minisign (Ed25519) signatures for this. This is
  separate from Windows code signing, which the project doesn't have yet.
- **When the app checks:** about 20 seconds after it starts, then every 12 hours
  while it is open. If the check fails (offline, GitHub unreachable, no release yet),
  nothing interrupts the user. Settings → App updates explains it and offers
  **Check for updates**.
- **What the user sees:** when a newer version exists, a banner shows the installed
  and the new version, with **Download and install** and **Later**.
  - **Later** hides the banner for that version for three days. Settings still offers
    the update.
  - **Download and install** shows progress, then installs:
    1. the local backend is stopped cleanly, so the database is closed;
    2. the installer runs with a small progress window;
    3. the app reopens and reports "Updated to version X".
  - If the download is interrupted, the signature doesn't match, or the installer
    can't start, the banner says so. Nothing is changed, and the user can try again.
- **User data:** updates never touch the data folder, `%LOCALAPPDATA%\UntitledUniTutor`.
  - It holds the database, course files, submissions, evaluation history,
    deadlines, progress, `settings.env` (AI keys) and backups. It is separate from the
    program folder, `%LOCALAPPDATA%\Untitled Uni Tutor`.
  - The installer replaces only the program.
  - If a new version changes the database schema, the app copies the database to
    `backups\` before migrating on first start. A failed migration leaves the original
    and the copy in place (see [DESKTOP.md](DESKTOP.md#update)).
  - An older version refuses to open a newer database instead of changing it.
- **Which builds check for updates:** only builds made with the updater's public key.
  Development builds don't check, and Settings says so.

## One-time setup (repository owner)
### 1. Generate the updater signing key
Generate it on your own computer, not in CI, and keep the private key offline.

```bash
cd desktop
npm ci
npx tauri signer generate -w ~/.tauri/untitled-uni-tutor-updater.key
```

- Enter a strong password when asked.
- This writes `~/.tauri/untitled-uni-tutor-updater.key` (the private key, encrypted with
  the password) and `~/.tauri/untitled-uni-tutor-updater.key.pub` (the public key).
- **Back up the private key file and the password**, for example in a password
  manager. If either is lost, installed copies can no longer be updated. Everyone would
  have to install a new version by hand.
- **Never commit the private key** or paste it anywhere except the GitHub secret below.

### 2. Create the `release` environment
1. Go to GitHub → **Settings → Environments → New environment** and create `release`.
2. Under **Deployment branches and tags**, choose **Selected branches and tags** and add
   the tag rule `v*`. Only the release workflow, running for a version tag, can then
   use the signing key. Pull requests and branches cannot.
3. Optional: add yourself under **Required reviewers**. Each release then waits for
   your approval before it is built and published.

### 3. Add the secrets and the variable
| Name | Kind | Where | Value |
|---|---|---|---|
| `TAURI_SIGNING_PRIVATE_KEY` | Secret | `release` environment | The full content of `~/.tauri/untitled-uni-tutor-updater.key` |
| `TAURI_SIGNING_PRIVATE_KEY_PASSWORD` | Secret | `release` environment | The key's password |
| `UPDATER_PUBLIC_KEY` | Variable | Repository (**Settings → Secrets and variables → Actions → Variables**) | The full content of `~/.tauri/untitled-uni-tutor-updater.key.pub` |

- The public key is a repository variable, not a secret. It is not sensitive, and the
  pull-request build of the downloadable installer needs it too.
- If you prefer the GitHub CLI:

  ```bash
  gh secret set TAURI_SIGNING_PRIVATE_KEY --env release < ~/.tauri/untitled-uni-tutor-updater.key
  ```

  ```bash
  gh secret set TAURI_SIGNING_PRIVATE_KEY_PASSWORD --env release
  ```

  ```bash
  gh variable set UPDATER_PUBLIC_KEY < ~/.tauri/untitled-uni-tutor-updater.key.pub
  ```

### 4. Optional: protect version tags
Under **Settings → Rules → Rulesets**, add a tag ruleset for `v*` that only you can
create, update or delete.

## Making a release
1. **Prepare it in a pull request.** Bump every version declaration together:

   ```bash
   python desktop/scripts/version.py set 1.2.0
   ```

   This updates `tauri.conf.json`, `Cargo.toml`, `Cargo.lock`, both `package.json`
   and `package-lock.json` files, and the backend's `APP_VERSION`. A backend test
   (`tests/test_release_versions.py`) fails while they disagree. Merge the pull request
   once CI passes.
2. **Tag the merge commit on `main`:**

   ```bash
   git switch main && git pull
   ```

   ```bash
   git tag -a v1.2.0 -m "Untitled Uni Tutor 1.2.0"
   ```

   ```bash
   git push origin v1.2.0
   ```

3. **The [Release workflow](../.github/workflows/release.yml) runs.**
   - *validate:* the tag is `vX.Y.Z` on a commit on `main`; every declared version
     equals the tag; no release with that name exists yet.
   - *build* (Windows, `release` environment):
     - checks the secrets are present and builds the installer signed for the updater;
     - confirms the app checks only the project's releases over https, with the
       configured public key;
     - runs the frozen backend's self-check and scans the build for secrets;
     - verifies the signature, and the version it names, independently against
       `UPDATER_PUBLIC_KEY`;
     - writes and verifies `latest.json`;
     - installs, launches, reinstalls and uninstalls the installer on the runner.
   - *publish:*
     1. creates a **draft** release with `UntitledUniTutor_X.Y.Z_x64-setup.exe`, its
        `.sig`, `latest.json` and `SHA256SUMS.txt`;
     2. downloads every uploaded file and compares its checksum;
     3. publishes the release as the latest;
     4. checks that `releases/latest/download/latest.json` serves this version and that
        its installer link downloads the same bytes.

     If any check fails, the release is turned back into a draft.
4. **Edit the release notes** on GitHub if you like. Installed copies offer the update
   within 12 hours of being open, or straight away from Settings → Check for updates.

If a run fails before *publish*, nothing is public. Fix the problem in a new pull
request, delete the tag, and tag again:

```bash
git push origin :refs/tags/v1.2.0
```

```bash
git tag -d v1.2.0
```

A published release is never replaced. To fix one, release a new patch version.

## Testing updates without a release
`.github/workflows/desktop.yml` runs on every pull request. It tests the whole update
path on a fresh Windows runner, with a throwaway key made for that run and a local
release server (`desktop/scripts/update_server.py`). It never uses the real key.
`desktop/scripts/windows_update_check.py` then drives the installed app's window:
- the update service is unreachable at startup: the app works, no banner, and Settings
  explains;
- no release (404), malformed `latest.json`, the same version: no update offered;
- an update signed by a different key: refused, nothing installed;
- an interrupted download: refused, nothing installed; **Later** hides the banner;
- the real update from Settings: the app closes, the installer runs, the new version
  reopens and says "Updated". The database (not recreated), every table's row count,
  progress, course files, `settings.env` and backups are all unchanged.

To try it on your own Windows PC:
1. Build with a test key and a local endpoint (`UUT_UPDATER_PUBKEY`,
   `UUT_UPDATER_ENDPOINT=http://127.0.0.1:8765/latest.json`, `TAURI_SIGNING_PRIVATE_KEY`,
   `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`).
2. Build a second installer with `--version`.
3. Write its `latest.json` with `desktop/scripts/update_manifest.py write`.
4. Serve it with `update_server.py`.

## Notes and limits
- The first version that can update itself is the first one built with the updater
  key, planned as 1.2.0. Copies installed before that must install 1.2.0 by hand once.
- The project has no Windows code-signing certificate yet, so SmartScreen may warn when
  an installer is run by hand. The updater's own signature check doesn't depend on it.
- Each signature covers the installer bytes and the version it was built for: `tauri
  build` records `version:X.Y.Z` in the signature's signed comment. The app is built
  with `requireSignedVersion`, so it refuses an installer whose signed version differs
  from the one `latest.json` announces. An older genuine installer therefore can't be
  passed off as a newer version. The app also never installs a version that is not
  newer than the installed one. The release workflow checks the signed version
  before publishing.
