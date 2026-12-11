"""Command line entry point: `python -m flightbi.cli <command>`."""
from __future__ import annotations

import argparse
import json
import logging

from .ingest import ddl, files, weather


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="flightbi")
    p.add_argument("command", choices=[
        "init-schema", "load-openflights", "load-bts", "load-weather", "ingest-all",
        "correlations", "network", "model", "analytics-all",
    ])
    p.add_argument("--force", action="store_true", help="reload files even if unchanged")
    args = p.parse_args()

    out = None
    if args.command == "init-schema":
        ddl.ensure_raw_schema()
    elif args.command == "load-openflights":
        out = files.load_openflights(force=args.force)
    elif args.command == "load-bts":
        out = files.load_bts(force=args.force)
    elif args.command == "load-weather":
        out = weather.load_all_weather()
    elif args.command == "ingest-all":
        out = {
            "openflights": files.load_openflights(force=args.force),
            "bts": files.load_bts(force=args.force),
            "weather": weather.load_all_weather(),
        }
    elif args.command in ("correlations", "network", "model", "analytics-all"):
        from .analytics import correlation, model, network   # heavy imports only when needed
        if args.command in ("network", "analytics-all"):
            network.run()
        if args.command in ("correlations", "analytics-all"):
            correlation.run()
        if args.command in ("model", "analytics-all"):
            out = model.run()
    if out is not None:
        print(json.dumps(out, indent=2, default=str)[:4000])


if __name__ == "__main__":
    main()
