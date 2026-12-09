"""Tool 10 · Đo độ nhất trí nội tại và kiểm toán nhãn pilot Highlands Coffee."""

import argparse
import csv
from importlib.util import module_from_spec, spec_from_file_location
import sys

from protocol import (HERE, PERSON, TOOL09, EarlyStore, load_round2_pilot, local_time,
                      prepare, require_wait, storage)


def round2_workbench():
    spec = spec_from_file_location("tool09_workbench", TOOL09 / "09_sentiment_annotation_ui.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Workbench


def open_round2(work, recover=False, *, allow_early=False):
    pilot, starts = load_round2_pilot(work)
    if not allow_early:
        require_wait(starts)
    import tkinter as tk

    workbench = round2_workbench()
    if allow_early:
        store = EarlyStore(work / "round2_early", pilot, starts)
        title = "Tool 10 · Gán nhãn Round 2 sớm"
    else:
        store = storage.Store(work / "round2", pilot)
        title = "Tool 10 · Gán nhãn Round 2"
    with storage.annotator_lock(store.lock):
        try:
            root = tk.Tk()
        except tk.TclError as error:
            raise OSError(f"Không mở được cửa sổ gán lại. {error}") from error
        root.withdraw()
        try:
            store.load(recover=recover)
            workbench(root, store, title=title)
            root.deiconify()
            root.mainloop()
        finally:
            try:
                root.destroy()
            except tk.TclError:
                pass


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", nargs="?", choices=("prepare", "analyze", "adjudicate"))
    parser.add_argument("--round", dest="round_number", type=int, choices=(2,))
    parser.add_argument("--annotator", choices=(PERSON,))
    parser.add_argument("--recover-backup", action="store_true")
    parser.add_argument("--allow-early", action="store_true",
                        help="Mở hoặc chọn phiên Round 2 lưu riêng trong round2_early.")
    args = parser.parse_args(argv)
    if args.command is None:
        if args.round_number != 2 or args.annotator != PERSON:
            parser.error("Dùng --round 2 --annotator A để mở giao diện gán nhãn.")
    elif args.round_number or args.annotator or args.recover_backup:
        parser.error("Các tùy chọn --round, --annotator và --recover-backup chỉ dùng để gán lại.")
    if args.command == "prepare" and args.allow_early:
        parser.error("Dùng --allow-early khi gán lại, phân tích hoặc phân xử phiên sớm.")

    try:
        if args.command == "prepare":
            manifest = prepare(HERE.parent, HERE)
            starts = load_round2_pilot(HERE)[1]
            print(f"Đã kiểm chứng {manifest['row_count']} quyết định và gói gán lại 50 mẫu.")
            print(f"Round 2 mở từ {local_time(starts)}.")
        elif args.command in ("analyze", "adjudicate"):
            from analysis import release

            review = release(HERE, allow_early=args.allow_early)
            if args.command == "analyze":
                print(f"Báo cáo độ nhất trí nội tại và hàng đợi phân xử · {review.path / 'reports'}")
            else:
                from adjudication import open_window

                open_window(review)
        else:
            open_round2(HERE, args.recover_backup, allow_early=args.allow_early)
    except (OSError, ValueError, TypeError, KeyError, csv.Error) as error:
        print(f"Tool 10 dừng · {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
