#!/usr/bin/env python3
"""Write the OpenAPI schema to docs/openapi.json without starting a server."""

from __future__ import annotations

import json
from pathlib import Path

from ironclad.api.app import create_app
from ironclad.config import Settings


def main(argv: list[str] | None = None) -> int:
    import sys

    check = "--check" in (argv if argv is not None else sys.argv[1:])
    settings = Settings()
    app = create_app(services=None, settings=settings)
    schema = app.openapi()
    payload = json.dumps(schema, indent=2, sort_keys=True) + "\n"
    target = Path(__file__).resolve().parent.parent / "docs" / "openapi.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    if check:
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        if current != payload:
            print("docs/openapi.json is out of date; run scripts/export_openapi.py", file=sys.stderr)
            return 1
        print(f"docs/openapi.json is current ({len(schema.get('paths', {}))} paths)")
        return 0
    target.write_text(payload, encoding="utf-8")
    print(f"wrote {target} ({len(schema.get('paths', {}))} paths)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
