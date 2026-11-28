# Deploying forge_resume

The app is a single FastAPI container. It needs one secret, `ANTHROPIC_API_KEY`, for the model;
everything else works offline. Pick the option that fits.

## 0. Set the key

Copy `.env.example` to `.env` and fill in:

```
ANTHROPIC_API_KEY=sk-ant-...
FORGE_CONTACT_EMAIL=aru91190@gmail.com
```

`.env` is git-ignored. Never commit it.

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

### A. Cloudflare Tunnel — from your laptop, no open ports (simplest)

Your laptop must be on for the site to be up. No port-forwarding, no fixed IP, free TLS.

1. Run the app (option 1 or 2 above) on port 8000.
2. Install `cloudflared` and log in: `cloudflared tunnel login`.
3. Create a tunnel and route your domain to it:
   ```bash
   cloudflared tunnel create forge
   cloudflared tunnel route dns forge review.techideas.tech
   cloudflared tunnel run --url http://localhost:8000 forge
   ```
4. Point `review.techideas.tech` is handled by the `route dns` step (Cloudflare must be your DNS).

When the laptop sleeps, the site is down. That's the trade-off of laptop hosting.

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
