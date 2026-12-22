#!/usr/bin/env python3
"""Render an early preview of a call in the new format."""

import argparse
from pathlib import Path

from src.call_spec import load_call_spec, with_bang
from src.preview_render import formation_label, render_preview
from src.spec_choreography import build_call_timeline


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("call", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--bang", action="store_true", help="Override the called move with Bang")
    parser.add_argument("--defence", choices=("hinge", "spread", "stationary"), default="hinge")
    args = parser.parse_args()

    spec = load_call_spec(args.call)
    if args.bang:
        spec = with_bang(spec)
    timeline = build_call_timeline(spec, defence=args.defence)
    banner = {
        "formation": formation_label(spec.formation),
        "call": f"{spec.call} / Bang" if args.bang else spec.call,
        "play": spec.play.title(),
    }
    output = render_preview(timeline, args.out, banner)
    print(f"Preview saved to {output}")


if __name__ == "__main__":
    main()
