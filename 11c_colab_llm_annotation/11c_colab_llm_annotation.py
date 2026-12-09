"""Task 11C CLI: import four Colab exports, prepare blind 75, open, and analyze."""

import argparse
import json

import evaluation


def parser():
    root = argparse.ArgumentParser(
        description="Task 11C Colab results and shared 75-sample blind evaluation.")
    commands = root.add_subparsers(dest="command", required=True)

    commands.add_parser("plan-core", help="Verify the fixed prediction-independent core55 plan.")

    importing = commands.add_parser("import-results", help="Validate and immutably import four 300-row CSV files.")
    importing.add_argument("--qwen-zero", required=True)
    importing.add_argument("--qwen-few", required=True)
    importing.add_argument("--gemma-zero", required=True)
    importing.add_argument("--gemma-few", required=True)

    prepare = commands.add_parser("prepare-blind", help="Select risk20 after four complete result files.")
    prepare.add_argument("--import-set", required=True)

    opening = commands.add_parser("open-blind", help="Open the Tool 09 GUI for Annotator A.")
    opening.add_argument("--session", required=True)

    analyzing = commands.add_parser("analyze", help="Analyze only after all 75 decisions are saved.")
    analyzing.add_argument("--session", required=True)
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    if args.command == "plan-core":
        plan = evaluation.core_plan()
        print(json.dumps({
            "status": "verified", "rows": plan["size"], "quotas": plan["quotas"],
            "sha256": evaluation.sha((evaluation.WORK / "evaluation" / "plan_core55.json").read_bytes()),
        }, ensure_ascii=False, indent=2))
    elif args.command == "import-results":
        set_id, folder, loaded = evaluation.import_results({
            "qwen_zero": args.qwen_zero,
            "qwen_few": args.qwen_few,
            "gemma_zero": args.gemma_zero,
            "gemma_few": args.gemma_few,
        })
        print(json.dumps({
            "import_set": set_id,
            "path": str(folder),
            "rows_per_config": {name: len(rows) for name, rows in loaded.items()},
            "next": (
                f"python -B .\\11c_colab_llm_annotation\\11c_colab_llm_annotation.py "
                f"prepare-blind --import-set {set_id}"
            ),
        }, ensure_ascii=False, indent=2))
    elif args.command == "prepare-blind":
        session_id, folder = evaluation.prepare_blind(args.import_set)
        print(json.dumps({
            "session": session_id, "path": str(folder),
            "blind_rows": 75, "risk_rows": 20, "status": "blind packet prepared",
            "next": (
                f"python -B .\\11c_colab_llm_annotation\\11c_colab_llm_annotation.py "
                f"open-blind --session {session_id}"
            ),
        }, ensure_ascii=False, indent=2))
    elif args.command == "open-blind":
        evaluation.open_blind(args.session)
    elif args.command == "analyze":
        folder, report = evaluation.analyze(args.session)
        print(json.dumps({
            "analysis_path": str(folder), "human_results_sha256": report["human_results_sha256"],
            "subsets": {name: item["n"] for name, item in report["subsets"].items()},
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

