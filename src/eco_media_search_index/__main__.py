"""Command-line interface for the media catalog search index."""

import argparse
import json
import sys
from collections.abc import Sequence

from . import EcoMediaSearchIndexStore


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="media-search.sqlite3", help="SQLite database path")
    commands = parser.add_subparsers(dest="command", required=True)

    asset = commands.add_parser("add-asset", help="add or update a media asset")
    asset.add_argument("--id", required=True)
    asset.add_argument("--title", required=True)
    asset.add_argument("--type", required=True, choices=("audio", "document", "image", "other", "video"))
    asset.add_argument("--description", default="")
    asset.add_argument("--tag", action="append", default=[])

    release = commands.add_parser("add-release", help="add or update a release")
    release.add_argument("--id", required=True)
    release.add_argument("--asset-id", required=True)
    release.add_argument("--title", required=True)
    release.add_argument("--version", required=True)
    release.add_argument(
        "--status", default="draft", choices=("archived", "draft", "published", "scheduled")
    )
    release.add_argument("--notes", default="")

    catalog = commands.add_parser("add-catalog", help="add or update a catalog")
    catalog.add_argument("--id", required=True)
    catalog.add_argument("--title", required=True)
    catalog.add_argument("--description", default="")

    membership = commands.add_parser("catalog-asset", help="place an asset in a catalog")
    membership.add_argument("--catalog-id", required=True)
    membership.add_argument("--asset-id", required=True)
    membership.add_argument("--position", type=int, default=0)

    search = commands.add_parser("search", help="search assets, releases, and catalogs")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=20)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    store = EcoMediaSearchIndexStore(args.db)
    try:
        if args.command == "add-asset":
            result = store.add_asset(
                args.id,
                args.title,
                args.type,
                description=args.description,
                tags=args.tag,
            )
        elif args.command == "add-release":
            result = store.add_release(
                args.id,
                args.asset_id,
                args.title,
                args.version,
                status=args.status,
                notes=args.notes,
            )
        elif args.command == "add-catalog":
            result = store.add_catalog(args.id, args.title, description=args.description)
        elif args.command == "catalog-asset":
            result = store.add_to_catalog(
                args.catalog_id, args.asset_id, position=args.position
            )
        else:
            result = store.search(args.query, limit=args.limit)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
