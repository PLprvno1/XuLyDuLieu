"""Tool 11B · Pilot gợi ý cảm xúc và đánh giá blind."""

import argparse
import csv
from pathlib import Path
import sys

import evaluation
from pilot import HERE, predict, run_path, sources


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("verify")
    for mode in ("run-small", "run-full"):
        command = modes.add_parser(mode)
        command.add_argument("--provider", choices=("gemini", "openai"), required=True)
        command.add_argument("--env-file", type=Path, default=HERE / ".env")
        if mode == "run-full":
            command.add_argument("--approve-full", action="store_true", required=True)
    for mode in ("prepare-eval", "annotate-eval", "analyze-eval"):
        modes.add_parser(mode).add_argument("--run", required=True)
    args = parser.parse_args(argv)
    try:
        if args.mode == "annotate-eval":
            evaluation.open_window(run_path(HERE, args.run))
            return 0
        source = sources(HERE.parent)
        if args.mode == "verify":
            print(f"Đã kiểm chứng {len(source.rows)} bình luận, guideline v1.1 và {len(source.examples)} ví dụ Gold.")
        elif args.mode in ("run-small", "run-full"):
            path, summary = predict(HERE, source, args.provider, args.env_file,
                                    full=args.mode == "run-full", approve_full=getattr(args, "approve_full", False))
            print(f"Run ID · {path.name}. Có {summary['valid_predictions']} gợi ý hợp lệ. Báo cáo · {path / 'report.md'}")
        else:
            path = run_path(HERE, args.run)
            if args.mode == "prepare-eval":
                print(f"Gói blind · {evaluation.prepare(path, source)}")
            else:
                print(f"Kết quả đánh giá · {evaluation.analyze(path, source)}")
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as error:
        print(f"Tool 11B dừng · {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
