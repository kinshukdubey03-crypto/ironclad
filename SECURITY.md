# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| 1.0.x | Yes |
| < 1.0 | No |

Report a vulnerability privately through GitHub Security Advisories on
`kinshukdubey03-crypto/ironclad`. Do not open a public issue with exploit
details. Include the version, a reproduction, and the impact you observed.

## Threat model

### In scope

| Threat | Mitigation |
| --- | --- |
| Unauthenticated network access | Loopback bind by default; every route except `/health/live` requires a token; remote bind needs an explicit flag and an existing token. |
| Stolen session cookie | `HttpOnly`, `SameSite=Strict`, signed token, server-side revocation, expiry. |
| CSRF | CSRF header plus same-origin `Origin`/`Referer` check on cookie mutations. |
| Command injection through paths, tags, patterns or schedule expressions | Argument lists only, no shell, strict grammars, reserved tag prefix. |
| Password leakage through argv, logs, database or API | `RESTIC_PASSWORD_FILE` temporary file; redaction filter; credential references only in SQLite; no secret fields in responses. |
| Reading a password file with unsafe permissions | Mode `0600`, regular file, no symlink, owner check; critical finding otherwise. |
| Restore writing over the system or into the repository | Absolute target, blocked path list, repository containment check. |
| Accidental destructive retention | Mandatory dry-run preview, single-use token, zero-keep guard, job-scoped tags, separate prune step. |
| Large request or log causing memory exhaustion | Request body cap, bounded subprocess tails, truncated JSONL reads. |
| Concurrent restic writers | `flock` repository and job locks plus restic's own locks. |
| Secrets in git history | `scripts/check_secrets.py --history` in CI. |

### Out of scope / limitations

- **Ransomware and root compromise.** A local repository writable by the same host
  is not ransomware-proof. An attacker with root can delete or encrypt it. Keep an
  offline or append-only copy and test restoring it. IRONCLAD says this in the
  dashboard instead of implying otherwise.
- **TLS termination.** IRONCLAD serves plain HTTP. Any non-loopback deployment
  needs a reverse proxy with TLS. The CSP and cookies assume a single origin.
- **Password strength and storage.** IRONCLAD enforces file permissions, not
  passphrase quality. Losing the password loses the data; leaking it exposes the
  repository.
- **Physical access, kernel compromise, malicious restic binary.** Install restic
  from a trusted source and verify the checksum.
- **Multi-user isolation.** IRONCLAD is a single-operator tool. It does not model
  per-user permissions inside a repository.
- **Metadata confidentiality.** restic encrypts file contents and names are in
  encrypted metadata, but repository size and timing leak information. A local
  user who can read repository files may infer activity patterns.
- **Malicious files inside snapshots.** Restoring untrusted content is the
  operator's decision. IRONCLAD validates the target path, not file contents.
- **Denial of service by an authenticated operator.** An authenticated user can
  start expensive jobs. This is intentional; there is no second approval role.

## Secret handling rules

- The bootstrap token is created with mode `0600` and displayed once.
- Session tokens are signed and can be revoked; the signing key lives in the config
  directory with mode `0600`.
- Restic passwords are read from a file or an environment variable, registered
  with the in-process redactor, passed to restic through a temporary file and
  deleted in `finally`.
- `password_command` credentials are not supported in v1.0.0.
- Audit metadata is redacted before storage. Run logs are redacted per line.
- The API never returns a password, a token or a signing key.

## Hardening checklist

- [ ] Keep the service on loopback, or terminate TLS in front of it.
- [ ] Use a long random restic passphrase stored outside the backup host.
- [ ] Keep the repository on a separate disk or host with restricted permissions.
- [ ] Keep an offline copy and test restoring it.
- [ ] Enable systemd lingering for user timers.
- [ ] Set `IRONCLAD_SMTP_PASSWORD` in the unit environment, not in SQLite.
- [ ] Run `ironclad doctor` after every upgrade.
- [ ] Review the audit trail after any destructive operation.
