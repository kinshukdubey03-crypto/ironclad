# IRONCLAD backlog

Prioritized post-core work. Each item is real hardening, not filler.

1. **Adversarial QA** — interrupted backup mid-write, stale-lock age boundaries,
   Unicode/quote/newline filenames, 5,000+ file `ls --json` pagination.
2. **UI/UX and accessibility** — keyboard-only navigation, contrast, mobile
   overflow, empty states, screenshot regression across all views.
3. **Migration upgrade test** — migrate an older schema forward, WAL crash
   recovery, corrupted-SQLite refusal message.
4. **Cross-distro smoke** — `install.sh --dry-run` and wheel install inside
   Arch/Debian/Ubuntu/Fedora containers where Docker is present.
5. **Performance** — bounded RAM on streaming parsers, `EXPLAIN QUERY PLAN` on
   history/finding queries, startup migration timing, bundle size.
6. **Security review** — every route, subprocess call, file write, and HTML
   report escaper (XSS in generated reports).
7. **Docs parity** — every CLI flag, env var, route, and exit code exercised.
