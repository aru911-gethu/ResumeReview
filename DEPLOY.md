# Deploying forge_resume

> Historical legacy instructions, not the integrated workspace deployment guide. Public signup and default model egress are now disabled. Use DEPLOY-WORKSPACE.md; no tunnel, account login or external-model activation is authorized by this document.

forge_resume is a multi-user FastAPI app. Each person signs up (first user = admin), gets a private
profile and resume, and brings their own Anthropic API key (BYOK) in the Settings view. The admin
can instead use the local Claude subscription. Pick the option that fits.

## 0. Keys and who provides them

There are three ways the model gets called, chosen per user in the app's **Settings** view:

| Who | Backend | Where the key comes from |
|---|---|---|
| Any user | `api` (BYOK) | they paste their own `sk-ant-...` key; it's Fernet-encrypted at rest |
| Admin (you) | `subscription` | the local `claude` CLI, logged into your Claude Max plan — **no key** |
| Fallback | `api` | `ANTHROPIC_API_KEY` in `.env`, used only if a user set no key |

So `.env` is now mostly optional. Copy `.env.example` to `.env` and set what you need:

```
# Optional fallback key (users normally bring their own in Settings):
ANTHROPIC_API_KEY=sk-ant-...
FORGE_CONTACT_EMAIL=aru91190@gmail.com
# REQUIRED once served over HTTPS (e.g. behind the Cloudflare Tunnel):
FORGE_COOKIE_SECURE=true
```

`.env` is git-ignored. Never commit it. The per-user key-encryption secret lives in
`data/fernet.key` (generated on first use) — back it up with the DB, keep it out of git.

### Two run modes — pick by whether you need the subscription backend

- **Host (uvicorn) — required for the admin `subscription` backend.** The `claude` CLI is installed
  on your machine, not inside a container, so the subscription path only works when the app runs on
  the host. This is the mode to use on your laptop behind the Cloudflare Tunnel.
- **Docker — BYOK only.** The container has no `claude` CLI, so every user (including you) uses an
  API key. Good for a keyless VPS later.

## 1. Run it locally (no Docker)

```bash
uv sync
uv run python -m forge_resume.cli serve --reload   # http://127.0.0.1:8000
```

(The `forge` launcher is blocked by Windows Application Control on this machine, so use the
`python -m` form.)

## 2. Run it in Docker (your laptop)

```bash
docker compose up --build        # http://127.0.0.1:8000
```

The image is dependency-light (no lxml/python-docx), so it builds the same on Windows and Linux.
Data (the SQLite db, built resumes) lives in the container; add a volume in `compose.yaml` if you
want it to persist across rebuilds:

```yaml
    volumes:
      - forge-data:/app/data
# and at the bottom:
volumes:
  forge-data:
```

## 3. Put it on your domain (review.techideas.tech)

A website on your domain needs the app reachable from the internet with HTTPS. Two honest paths:

### A. Cloudflare Tunnel — from your laptop, no open ports (your chosen setup)

Your laptop must be on for the site to be up. No port-forwarding, no fixed IP, free TLS. Because the
app runs **on the host** here, your admin `subscription` backend works; other users bring their own key.

1. Make sure `claude` is logged into your subscription on this machine (`claude` once, interactively).
2. Set `FORGE_COOKIE_SECURE=true` in `.env` (the tunnel is HTTPS), then run the app **on the host**
   (option 1 above, not Docker) on port 8000:
   ```bash
   uv run python -m forge_resume.cli serve --host 127.0.0.1 --port 8000
   ```
3. Install `cloudflared` and log in: `cloudflared tunnel login`.
4. Create a tunnel and route your domain to it:
   ```bash
   cloudflared tunnel create forge
   cloudflared tunnel route dns forge review.techideas.tech
   cloudflared tunnel run --url http://localhost:8000 forge
   ```
5. Open `https://review.techideas.tech`, sign up (you're the first user, so you're the admin), and in
   **Settings** choose `subscription` or paste a key. Everyone else signs up and pastes their own key.

When the laptop sleeps, the site is down. That's the trade-off of laptop hosting. Auth (login +
per-user isolation) is not sufficient approval for remote access. The current local login path has bounded attempt limits, but this historical tunnel recipe has not been security-reviewed and must not be used as workspace deployment approval.

### B. A small always-on VPS (the site stays up)

A $5/month VPS (Hetzner, DigitalOcean, etc.) keeps the site up 24/7.

1. On the VPS: install Docker, copy this repo (or pull the image), add `.env`.
2. `docker compose up -d --build`.
3. Put a reverse proxy with automatic TLS in front. Caddy is the least work — a `Caddyfile`:
   ```
   review.techideas.tech {
       reverse_proxy localhost:8000
   }
   ```
   `caddy run` gets a Let's Encrypt certificate automatically.
4. At your DNS (Hostinger or Cloudflare), point `review` (an A record) at the VPS IP. The CNAME your
   handoff mentioned was for Vercel; for a VPS you use an A record to the server's IP instead.

### Which to pick

- Just you, occasional use, fine with "up while my laptop is on" -> **Cloudflare Tunnel**.
- Want it always reachable (phone, anywhere, anytime) -> **VPS + Caddy**.

## 4. Health

`GET /health` returns `{"status":"ok"}` — the Docker `HEALTHCHECK` and any uptime monitor use it.
