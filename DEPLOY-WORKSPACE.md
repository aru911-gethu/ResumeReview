# Deploying the workspace stack locally

Status: **written, not executed.** No Docker engine was available on the authoring machine, so no
image was built, no container started and no network, renderer or restore behaviour was observed.
Every "does" below is the configured intent; the checks in "Verify" are the gates that must pass.

## Topology

| Service | Image | Networks | Host port | Data volume | Secret |
|---|---|---|---|---|---|
| web | `forge-workspace-app:local` (Dockerfile target `app`) | frontdoor, core | `127.0.0.1:8000` | `forge-data:/data` | `forge-master-key` |
| worker | same image, `python -m forge_resume.workspace_worker run` | core | none | `forge-data:/data` | `forge-master-key` |
| renderer | `forge-workspace-renderer:local` (`renderer/Dockerfile`) | core | none | none | none |

`core` is `internal: true`, so worker and renderer have no route out. `web` is also on `frontdoor`
for port publishing, which gives it a route out: a documented residual risk, controlled only by
`web` having no outbound client besides the fixed renderer address. All containers are read-only
with `/tmp` tmpfs, `no-new-privileges`, all capabilities dropped and memory/PID limits. App
containers run as UID 10001; the renderer as Playwright's `pwuser`.

## Builds

- Frontend: `node:22.12.0-bookworm-slim`, `npm ci --ignore-scripts` from the checked-in
  `frontend/package-lock.json`. The build fails if `web_dist/index.html` is missing; it never falls
  back to the legacy UI or to host build output (`web_dist`, `node_modules` are excluded from context).
- Python: `python:3.12.8-slim-bookworm`, `uv 0.12.12`, `uv sync --frozen` from `uv.lock`.
- Renderer: `mcr.microsoft.com/playwright/python:v1.49.1-noble` with its bundled Chromium and
  Debian `fonts-dejavu-core`; the build fails unless the installed Playwright package is 1.49.1.

## 1. Master key file (outside the checkout and data)

Create it in a private folder under your profile, never in this repository or the volume:

```powershell
$dir = "$env:USERPROFILE\forge-secrets"
New-Item -ItemType Directory -Force $dir | Out-Null
icacls $dir /inheritance:r /grant:r "$($env:USERNAME):(OI)(CI)F" | Out-Null
$bytes = New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
[IO.File]::WriteAllText("$dir\forge-master-key", [Convert]::ToBase64String($bytes))
$env:FORGE_SECRET_FILE = "$dir\forge-master-key"
```

Compose refuses to start when `FORGE_SECRET_FILE` is unset. Set it in the shell, not in a `.env`
file: Compose reads a `.env` in the project directory for interpolation, so remove or rename any
`.env` in the checkout before running. The services themselves read no `.env` and no host home.

### How the key is used

`web` and `worker` get `FORGE_FERNET_KEY_FILE=/run/secrets/forge-master-key` and
`FORGE_REQUIRE_SECRET_KEY=true`, so stored Anthropic API keys are encrypted with this file only.
The file holds 32 random bytes as standard or urlsafe base64 (a Fernet key is also accepted).
With the flag set, `usersettings` never generates or reads `/data/fernet.key`.

Both services fail closed. `web` runs `python -m forge_resume.workspace_worker check-key` before
`forge serve`, and `worker run` does the same check first. Either exits 3, and the container does not
serve, when the file is missing, unreadable, empty or malformed, or when it does not decrypt every
stored API key. The check prints the source, error code, warnings and blockers. It never prints key
material. Outside containers, with neither variable set, the local fallback `data_dir/fernet.key`
still works as before.

`GET /api/workspace/operations` → `key_custody` reports the key that is actually configured
(`source` is `file`, `env`, `data_dir` or `none`), plus `external_key_valid`, `startup_ok`,
`undecryptable_api_keys`, warnings (`legacy_key_in_data_dir`) and blockers
(`external_key_unavailable`, `encrypted_api_keys_without_external_key`,
`configured_key_does_not_decrypt_api_keys`).

### Non-root readability (unverified)

The app runs as UID 10001. Plain `docker compose` mounts a file-based secret as a bind mount, so the
file keeps its host owner and mode. Compose ignores the `uid`/`gid`/`mode` secret options outside
Swarm.

- On a **Linux host**, a `0600` file owned by your user is unreadable to UID 10001, and `check-key`
  then fails with `key_file_unreadable`. Grant read to that UID only, for example
  `setfacl -m u:10001:r <file>` (with `x` on each parent directory), or `chown 10001 <file>; chmod 0400 <file>`.
  Do not make the file world-readable.
- On **Docker Desktop (Windows/macOS)**, file-sharing permission mapping decides readability. The
  `icacls` lock-down above limits other host accounts and has not been tested against the container.
- Either way, a failed read fails closed and is never silently skipped. Confirm with
  `docker compose run --rm web python -m forge_resume.workspace_worker check-key` (Verify 1b).

### Migrating an existing `/data/fernet.key`

Keys encrypted by the earlier local fallback do not decrypt with a new random master key, and
`check-key` refuses to start. Either clear and re-enter the stored API keys, or move the old key out
of the volume. A `fernet.key` value is a valid master-key file:

```powershell
docker compose run --rm --no-deps web cat /data/fernet.key | Out-File -Encoding ascii -NoNewline "$dir\forge-master-key"
docker compose run --rm --no-deps web python -m forge_resume.workspace_worker check-key   # expect startup_ok true
docker compose run --rm --no-deps web rm /data/fernet.key
```

Use `Out-File -Encoding ascii`. Plain PowerShell `>` writes UTF-16, which `check-key` rejects as `key_invalid`.

## 2. Build, start and bootstrap

```powershell
docker compose build
docker compose up -d
docker compose run --rm web forge bootstrap --username <owner>   # password prompted on the TTY
```

Public signup is disabled; bootstrap refuses a second owner.

Local login is limited to 10 attempts per direct peer and 30 across the instance per 60-second fixed window, persisted across server restarts. All attempts count, including successful logins. A 429 includes `Retry-After`; an unavailable limiter fails closed with 503. Existing sessions can still be used without a new login. `forge serve` ignores forwarded-peer headers. If running Uvicorn directly, use `--no-proxy-headers`. A proxy or Docker gateway can collapse all clients into the same 10/minute peer bucket. Anyone who can reach the port can exhaust shared login budgets and temporarily deny new logins. This does not make LAN/tunnel access approved or DoS-safe; keep loopback binding. Clock changes can alter window expiry and fixed-window boundary bursts remain possible.


## 3. Backup and restore (CLI only; no HTTP restore)

```powershell
docker compose exec worker python -m forge_resume.workspace_worker backup
docker compose exec worker python -m forge_resume.workspace_worker validate-backup /data/backups/<archive>.zip
docker compose cp worker:/data/backups/<archive>.zip <folder outside the checkout>
```

- The archive holds SQLite online-backup copies of `workspace.db` and `forge.db`, `work_graph.json`
  and `workspace_artifacts/**`, plus `manifest.json` with SHA-256 and sizes.
- It never contains `fernet.key`, `*.key`, `.env`, WAL/SHM files or older backups. Back up the
  master key separately. The manifest states `restore_completeness`: `complete_without_keys`, or
  `incomplete_encrypted_keys_without_key` if encrypted API keys exist. That label describes the
  archive, which never holds the key. It does not mean the keys cannot be recovered.
- `validate-backup` is read-only: entry names (no absolute, `..`, symlink or key entries), manifest
  and file hashes, SQLite `integrity_check` and schema version, in a temporary directory.
- `restore ARCHIVE --target DIR` validates first, accepts only a new or empty directory that is not
  the live data directory, and invalidates restored sessions. An incomplete-key backup is refused
  unless `--verify-key` proves the separately held key (`FORGE_FERNET_KEY_FILE`/`FORGE_FERNET_KEY`,
  never `/data/fernet.key`) decrypts every encrypted API key in the archive. The other way through is
  `--accept-missing-keys`, after which stored API keys must be re-entered. `validate-backup --verify-key` runs the same
  check read-only and exits 1 if the key is missing or wrong. In its output, `valid` covers archive integrity only, and the key result is in `key_verification`. The key is used in memory only and is
  never written to the archive or the target. Point a fresh
  stack at the restored directory/volume afterwards; restore never overwrites live data.

## Verify (none executed yet)

1. `docker compose config` resolves with `FORGE_SECRET_FILE` set and fails without it.
   1b. `docker compose run --rm web python -m forge_resume.workspace_worker check-key` exits 0 as UID
   10001. With the host file unreadable, or replaced by a different key while API keys are stored,
   it exits 3 and `web`/`worker` do not stay up.
2. `docker compose build` from a clean clone (no `node_modules`, no `web_dist`).
3. `docker compose ps`: only `127.0.0.1:8000` published; `/health` 200; `/` serves the React UI.
4. From worker and renderer: an outbound connection (for example to `1.1.1.1:443`) fails.
5. `docker compose exec web python -c "..."` cannot read the host home or Docker socket.
6. Renderer: `GET /api/workspace/operations` shows `renderer.state == "reachable"`; a candidate
   render on a fixture resume passes validation; an oversized resume is rejected with
   `page_count_exceeded` or `layout_overflow`; extracted text and fonts match.
7. Worker: kill during a task, restart, and confirm lease recovery without duplicate results.
8. Backup, copy out, restore into a fresh volume with `--verify-key`, start a stack on it and read
   the records back. No restore drill has been recorded.

## Gaps

- Image digests are not pinned (tags only); pin after the first reviewed pull.
- WAL on a named volume shared by two containers, internal-network isolation with port publishing,
  Chromium sandboxing inside the container (Playwright's default launches without the Chromium
  sandbox; the container is the boundary) and PDF byte determinism are all untested.
- Font licence is a declared allowlist (DejaVu), not a file-level licence check; font hashes are
  recorded per render but not compared to a pinned value.
- The inline candidate PDF is served `inline` with a sandbox CSP, but a browser can still save it;
  only the release route is the authoritative download.
- API POST/PUT/PATCH/DELETE bodies (legacy and workspace) are bounded at 32 MiB by the ASGI wrapper before parsing; parsed UTF-8 learning text/line/session limits are lower. Discovery run imports retain an authenticated 16 MiB transport limit and a 2 MiB aggregate raw cap. This is a request-memory ceiling, not a login-rate limit.
- No scheduled backups, task cancel endpoint or restore drill timing yet.
