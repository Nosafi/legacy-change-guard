#!/usr/bin/env python3

from __future__ import annotations

import argparse
import json

from lcg.packaging import build_package, install_package, smoke_test_package, validate_package, validate_skill_tree


def main() -> int:
    parser = argparse.ArgumentParser(description="Build, validate, install, and smoke-test legacy-change-guard.skill.")
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate")
    validate.add_argument("--root")
    validate.add_argument("--package")
    build = commands.add_parser("build")
    build.add_argument("--root", required=True)
    build.add_argument("--output", required=True)
    install = commands.add_parser("install")
    install.add_argument("--package", required=True)
    install.add_argument("--destination", required=True)
    smoke = commands.add_parser("smoke")
    smoke.add_argument("--package", required=True)
    smoke.add_argument("--workdir", required=True)
    args = parser.parse_args()

    if args.command == "validate":
        if args.root:
            issues = validate_skill_tree(args.root)
            result = {"status": "VALID" if not issues else "INVALID", "issues": issues}
        else:
            result = validate_package(args.package)
    elif args.command == "build":
        result = build_package(args.root, args.output)
    elif args.command == "install":
        result = {"status": "INSTALLED", "root": str(install_package(args.package, args.destination))}
    else:
        result = smoke_test_package(args.package, args.workdir)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
