"""Console entry points: `python -m vnp_sim <demo|gateway>` (PLAN.md section 4.1)."""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: python -m vnp_sim <demo|gateway> [options]", file=sys.stderr)
        return 2
    command, rest = argv[0], argv[1:]

    if command == "demo":
        from vnp_sim.demo import main as demo_main

        return demo_main(rest)

    if command == "gateway":
        parser = argparse.ArgumentParser(
            prog="python -m vnp_sim gateway",
            description="Realtime multi-scale gateway (ASTRO v2).",
        )
        parser.add_argument("--host", default="127.0.0.1")
        parser.add_argument("--port", type=int, default=8765)
        parser.add_argument("--seed", type=int, default=42)
        parser.add_argument("--tps", type=float, default=10.0)
        parser.add_argument(
            "--bots", type=int, default=2, help="autonomous bot ships at start"
        )
        parser.add_argument(
            "--bot-module",
            default=None,
            help="bot module (default: VNP_BOT_MODULE env or vnp_sim.bots.demo_bot)",
        )
        parser.add_argument("--log-level", default="info")
        args = parser.parse_args(rest)

        from vnp_sim.gateway.server import run_gateway

        run_gateway(
            host=args.host,
            port=args.port,
            seed=args.seed,
            tps=args.tps,
            bots=args.bots,
            bot_module=args.bot_module,
            log_level=args.log_level,
        )
        return 0

    print(f"unknown command: {command!r} (expected demo|gateway)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
