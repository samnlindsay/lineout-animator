#!/usr/bin/env python3
"""Build one lineout animation or a metadata-defined batch."""

import argparse
import sys
from pathlib import Path

import yaml

from src.batch import DEFENCE_CHOICES, plan_batch
from src.call_spec import load_call_spec, with_bang
from src.preview_render import formation_label, render_preview
from src.spec_choreography import build_call_timeline


def build(path: str, out_path: str | None = None, bang: bool = False, defence: str = "hinge") -> str:
    spec = load_call_spec(path)
    if bang:
        spec = with_bang(spec)
    timeline = build_call_timeline(spec, defence=defence)
    suffix = ("-bang" if bang else "") + ("-spread" if defence == "spread" else "")
    output = Path(out_path) if out_path is not None else Path("output") / f"{Path(path).stem}{suffix}.gif"
    output.parent.mkdir(parents=True, exist_ok=True)
    banner = {"formation": formation_label(spec.formation), "call": f"{spec.call} / Bang" if bang else spec.call, "play": spec.play.title()}
    render_preview(timeline, output, banner)
    return str(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("metadata", help="Call-spec YAML file, or batch metadata with --batch")
    parser.add_argument("--out", help="Output GIF path (default: output/<filename>[-bang][-spread].gif)")
    parser.add_argument("--bang", action="store_true", help="Override the called move with Bang")
    parser.add_argument("--defence", choices=DEFENCE_CHOICES,
                        help="Defensive setup (default: hinge)")
    parser.add_argument("--batch", action="store_true", help="Read formation/call/play selections from metadata")
    parser.add_argument("--out-dir", help="Batch output directory (default: output)")
    parser.add_argument("--list", action="store_true", help="Validate and list a batch without rendering GIFs")
    args = parser.parse_args()

    if args.batch:
        if args.out is not None or args.bang or args.defence is not None:
            parser.error("--batch uses --out-dir and metadata variants/defences, not --out/--bang/--defence")
    elif args.out_dir is not None or args.list:
        parser.error("--out-dir and --list require --batch")

    try:
        if args.batch:
            jobs = plan_batch(args.metadata, args.out_dir or "output")
            for index, job in enumerate(jobs, start=1):
                if args.list:
                    variant = "bang" if job.bang else "normal"
                    print(f"{job.spec_path} [{variant}, {job.defence}] -> {job.output_path}")
                else:
                    output = build(str(job.spec_path), str(job.output_path), job.bang, job.defence)
                    print(f"[{index}/{len(jobs)}] Wrote {output}")
            print(f"{'Planned' if args.list else 'Built'} {len(jobs)} animations")
        else:
            output = build(args.metadata, args.out, args.bang, args.defence or "hinge")
            print(f"Wrote {output}")
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"Error building {args.metadata}: {exc}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
