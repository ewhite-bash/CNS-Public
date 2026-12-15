"""Command line: print the questions, or score an answers JSON file."""
import argparse
import json
import sys

from . import questions, report, scoring


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cns-ai-process-audit")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("questions", help="print the audit questions in order for the answers given").add_argument("--answers", help="answers JSON file (optional)")
    s = sub.add_parser("report", help="print the markdown report for an answers JSON file")
    s.add_argument("answers")
    j = sub.add_parser("score", help="print the structured result as JSON")
    j.add_argument("answers")
    args = ap.parse_args(argv)
    ans = {}
    path = getattr(args, "answers", None)
    if path:
        with open(path, encoding="utf-8") as f:
            ans = json.load(f)
    bad = questions.validate(ans)
    if bad:
        print("\n".join(bad), file=sys.stderr)
        return 2
    if args.cmd == "questions":
        print(json.dumps(questions.next_questions(questions.prune(ans)), indent=2))
    elif args.cmd == "report":
        print(report.markdown(ans))
    else:
        print(json.dumps(scoring.score(ans), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
