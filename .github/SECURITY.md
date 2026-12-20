<!-- Created: 2026-12-20 | Last updated: 2026-12-20 | Edit count: 1 -->
# Security Policy

## Supported Versions

Security updates apply only to the latest commit on `main`.

| Branch / Version | Supported |
| --- | --- |
| `main` (current) | Yes |
| Older snapshots / feature branches | No |

## Reporting a Vulnerability

**Do not open a public GitHub issue** for security vulnerabilities, exposed credentials, or data leaks.

Report privately via **GitHub Security Advisories** (`Security` tab → `Report a vulnerability`) or contact the repository maintainers directly. Include:

- Affected file path, script, or dependency
- Steps to reproduce (without sharing live secrets or raw database dumps)
- Potential impact (e.g., credential exposure, write access to the L0 mirror, dependency CVE)

## Response Timeline

This is a team capstone repository. Maintainers aim to:

- Acknowledge reports within **3 days**
- Confirm severity and decide on a fix/rotation plan within **7 days**
- Rotate any leaked credentials immediately upon confirmation

## Repository-Specific Rules

- **Never commit or print secrets:** `src/.env`, database URLs, API keys, and connection strings must stay out of Git, logs, notebooks, issues, and PRs. Use `src/.env.example` as the contract.
- **L0 mirror protection:** `illicit.*` and `licit.*` are read-only outside `src/scripts/etl/extract/main.py`.
- **Dependency updates:** Automated updates are monitored via `.github/dependabot.yml`.
- **If a secret is accidentally committed:** Rotate the credential first, then purge it from Git history and notify maintainers. Removing it only in a new commit is not enough.
