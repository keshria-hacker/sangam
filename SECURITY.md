# Security Policy

## Supported version

Only the latest `1.x` release receives fixes.

## Reporting a vulnerability

Do not open a public issue for a security concern. Report it privately via a GitHub Security Advisory on `keshria-hacker/sangam` (github.com/keshria-hacker/sangam/security/advisories) with reproduction steps and impact details. Until a fix ships, do not include the vulnerability details in any public issue, discussion, or commit message.

## Deployment note

Sangam v1.0.0 is a local-first application with owner-scoped local accounts (no multi-tenant RBAC, OAuth/SCIM, or admin role). It uses a locally stored account session with **scrypt** password hashing (N=16384, r=8, p=1). Provider API keys added from Settings → Providers are **encrypted at rest** using **Fernet (AES-128-CBC with HMAC-SHA256)** with a `MASTER_KEY` from the environment. Sessions use **Bearer tokens** + **HTTP-only cookies** with **CSRF double-submit cookie protection**.

### Do not expose this instance to the public internet without:
- Setting `ENV=production`
- Setting strong `ALLOWED_ORIGINS` (no `null` origin)
- Adding your public hostname to `SANGAM_ALLOWED_HOSTS` (Host
  validation refuses public hostnames by default; loopback, LAN
  and Tailscale addresses need no configuration)
- Using a reverse proxy with TLS
- Rotating `MASTER_KEY` periodically
- Reviewing rate limits for your threat model

See `ARCHITECTURE.md` for the security architecture overview.
