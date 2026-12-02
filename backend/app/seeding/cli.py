from __future__ import annotations

import argparse
import sys

from app.seeding.generator import generate_minimal


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate deterministic Lighthouse Edu data.")
    parser.add_argument("--preset", choices=["minimal"], default="minimal")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Clear existing business data before generating the preset.",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Confirm the destructive --reset operation.",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    try:
        result = generate_minimal(reset=args.reset, confirmed=args.yes)
    except Exception as exc:
        print(f"Seed generation failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    if not result.counts:
        return
    print("Seed generation complete.")
    for table, count in result.counts.items():
        print(f"{table}: {count}")
    print("Accounts: manager01, teacher01, staff01, student01")
    if result.password:
        print(f"Shared initial password: {result.password}")
        print("All generated users must change this password after first login.")
    else:
        print("Existing accounts retain their current passwords.")


if __name__ == "__main__":
    main()
