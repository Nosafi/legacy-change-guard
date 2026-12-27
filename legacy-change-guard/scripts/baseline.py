#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json
from pathlib import Path

from lcg.execution import baseline_is_unchanged, create_baseline_snapshot


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or verify an immutable external baseline copy.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    create = subcommands.add_parser("create")
    create.add_argument("--root", required=True)
    create.add_argument("--destination", help="External empty destination; a temporary directory is used by default.")
    create.add_argument("--manifest", help="External manifest path for later verification.")
    verify = subcommands.add_parser("verify")
    verify.add_argument("--manifest", required=True)
    args = parser.parse_args()

    if args.command == "create":
        snapshot = create_baseline_snapshot(args.root, args.destination)
        manifest = {
            "schema_version": "1.0",
            "root": str(snapshot["root"]),
            "source_tree_sha256": snapshot["source_tree_sha256"],
            "includes_uncommitted": snapshot["includes_uncommitted"],
            "immutable_copy": snapshot["immutable_copy"],
        }
        if args.manifest:
            manifest_path = Path(args.manifest).resolve()
            source = Path(args.root).resolve()
            if manifest_path == source or source in manifest_path.parents:
                parser.error("baseline manifest must be outside the source project")
            manifest_path.parent.mkdir(parents=True, exist_ok=True)
            manifest_path.write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
                encoding="utf-8",
                newline="\n",
            )
        print(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True))
        return 0

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    unchanged = baseline_is_unchanged({"root": Path(manifest["root"]), "source_tree_sha256": manifest["source_tree_sha256"]})
    print(json.dumps({"unchanged": unchanged, "source_tree_sha256": manifest["source_tree_sha256"]}, sort_keys=True))
    return 0 if unchanged else 1


if __name__ == "__main__":
    raise SystemExit(main())
