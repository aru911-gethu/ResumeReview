# Security/privacy/deploy review — source @ 7786959 (read-only, static)
Corrected after the lead's check: the first version cited cumulative line numbers from concatenated output, and the lines below are the real per-file ones. Nothing was executed, so all items are **inferred from code**, not reproduced. Paths are under `source/src/forge_resume/`.

## Findings (strongest first)
1. **Medium–High, conditional: the server API key is a fallback for users without their own key.** `llm.py:46-50` returns `settings.anthropic_api_key` when the request context has no key. `main.py:84,88` passes `None` for users with no key, and signup is open (`main.py:114`). If the operator sets `ANTHROPIC_API_KEY` (`.env.example:8` has the blank slot), any registered user's LLM calls are billed to the owner. `llm.py:86` only fails when both are empty. If no server key is configured, this does not apply. DEPLOY.md describes users bringing their own key, so the fallback may not be intended. *Fix:* no fallback for non-admins.
2. **Medium, conditional: first signup becomes admin.** `auth.py:111` makes the first registrant admin, and `count_users()` then `create_user` is not atomic, so two simultaneous first signups could both get admin. This matters only for a fresh, internet-exposed instance with no users yet. The deployment-order issue is that DEPLOY.md's tunnel steps (lines 70-88) have you sign up after the tunnel is up (step 5). Register before exposing the instance, or bootstrap the admin explicitly. Admin gives access to the subscription backend (`main.py:155-156`). There is no login throttling (`main.py:125`).
3. **Unverified isolation risk: host `claude` CLI with untrusted prompt text.** `llm.py:76` runs `claude -p` with the server's cwd and default tool settings. Job-description and chat text goes into the prompt. There is **no evidence the CLI executes tools** in this mode; I did not verify it. The call is list-argv with no shell, so no command injection. Hardening suggestion only: run from a neutral cwd and disable tools.
4. **Medium: encryption key stored beside the ciphertext.** `usersettings.py:55-63`: `fernet.key` is in `data_dir` (line 57) and is written with `write_bytes` (line 61) *before* `chmod` (line 63), which is a no-op on Windows. A race between two first requests could generate two keys. A lost or overwritten key would make `decrypt` (line 91) fail, and `current_user` (`main.py:84`) would then error on every authenticated request. Anyone who gets a copy of the data dir gets all keys.
5. **Low–Medium, auth timing: username enumeration (confirmed by reading the code, not measured).** The missing-user branch calls `verify_password(..., "pbkdf2_sha256$1$00$00")` (`auth.py:124`), which is **1** PBKDF2 round. Real hashes use 600,000 rounds (`auth.py:26`). So a missing user returns far faster than a wrong password. The comment at `auth.py:123` claims equal time, but the code does not deliver it. Signup already reveals taken names (`auth.py:105`), which lowers the impact.
6. **Deployment (DEPLOY.md:55, `compose.yaml`):** no volume is defined, so data is lost when the container is recreated. `config.py:27` defaults `cookie_secure` to False, so the cookie is sent over plain HTTP unless the operator sets `FORGE_COOKIE_SECURE`.
7. **Low:**
   - Session tokens are stored raw (`auth.py:149-153`).
   - The review save is non-atomic, and `decisions` is an unbounded dict (`reviews.py:116-126`, a plain `write_text`).
   - `research.py:45,54-58` caches company research in one table keyed by company name only, so it is shared across users.
   - The default `contact_email` is a personal address (`config.py:23`).
   - Nothing in this repo creates the review files, so their provenance is unverified.

## Good controls
- Real PBKDF2-SHA256 at 600k rounds with a random salt and `hmac.compare_digest` (`auth.py:26,62-76`). (My earlier note that the dummy-hash timing equalisation works was wrong; see 5.)
- Opaque random server-side sessions (`auth.py:149`), httpOnly and SameSite=Lax cookies, and a real logout.
- All data routes use `Depends(current_user)`, and job, profile and work-graph queries are scoped by `user_id`. No IDOR found in the routes I read. `tests/test_isolation.py` exists.
- The reviews path check (ID regex `reviews.py:20,71`, plus `resolve().relative_to` at lines 73-76) holds up.
- Subscription is admin-only and non-admins are forced to `api` (`main.py:86,155`). The LLM context is cleared in `finally` (`main.py:92`).
- API keys are Fernet-encrypted and never echoed. The model choice is an allowlist. SQL is parameterised. The Docker image runs as non-root.

## Not covered
Frontend XSS, a dependency audit, a full read of the parsers, and any live execution.
