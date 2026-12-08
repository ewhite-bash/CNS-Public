import argparse
import sys
from pathlib import Path

from . import brand, model, report
from .platforms import TARGET_NAMES
from .targets import Ctx, actions
from .targets.registry import TARGETS


def parse_targets(s):
    ts = list(TARGET_NAMES) if s == "all" else [x.strip() for x in s.split(",") if x.strip()]
    bad = [t for t in ts if t not in TARGETS]
    if bad:
        raise ValueError(f"unknown target(s): {bad}; choose from {list(TARGETS)} or all")
    return ts


def write_assistant(a, folder):
    import json
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "assistant.json").write_text(json.dumps(a, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (folder / "CAPTURE-GUIDE.md").write_text(model.CAPTURE_GUIDE, encoding="utf-8")
    return folder / "assistant.json"


def cmd_init(args):
    text = Path(args.from_text).read_bytes().decode("utf-8")
    a = model.blank(args.name or Path(args.from_text).stem.replace("_", " ").replace("-", " ").title(), text, args.source)
    p = write_assistant(a, args.out)
    print(f"wrote {p} and CAPTURE-GUIDE.md. Fill in the empty fields, then run: python3 -m mover build {p}")


def ask(prompt, default=""):
    v = input(f"{prompt}: ").strip()
    return v or default


def cmd_new(args):
    print(f"{brand.NAME}: answer the prompts. Press Enter to skip optional ones.")
    src = ask("Source (chatgpt-gpt or gemini-gem)", "chatgpt-gpt")
    name = ask("Name")
    desc = ask("Description")
    ipath = ask("Path to a text file holding the instructions")
    a = model.blank(name, Path(ipath).read_bytes().decode("utf-8") if ipath else "", src)
    a["description"] = desc
    print("Conversation starters, one per line, blank line to finish:")
    while True:
        s = input().strip()
        if not s:
            break
        a["conversation_starters"].append(s)
    for c in model.CAPS:
        v = ask(f"Capability {c} on? (y/n, Enter to skip)").lower()
        if v in ("y", "n"):
            a["capabilities"][c] = v == "y"
    m = ask("Model (Enter to skip)")
    a["model"] = m or None
    sh = ask(f"Sharing {model.SHARED} (Enter to skip)")
    a["shared"] = sh or None
    p = write_assistant(a, args.out)
    errs = model.validate(a, Path(args.out))
    print(f"wrote {p}")
    if errs:
        print("Still to fix before build:\n- " + "\n- ".join(errs))


def cmd_build(args):
    a, base = model.load(args.assistant)
    ts = parse_targets(args.targets)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    ctx = Ctx(a, base)
    made = []
    for t in ts:
        made += TARGETS[t].build(ctx, out)
    if a.get("actions"):
        made += actions.build(ctx, out)
    report.write(report.build_report(a, ts), out)
    print(f"built {len(made)} files for {', '.join(ts)} in {out}; see {out / 'REPORT.md'}")


def cmd_report(args):
    a, _ = model.load(args.assistant)
    report.write(report.build_report(a, parse_targets(args.targets)), args.out)
    print(f"wrote {Path(args.out) / 'REPORT.md'} and report.json")


def cmd_history(a):
    from .importers.history import import_history
    s = import_history(a.exports, a.out, since=a.since, min_repeats=a.min_repeats,
                       include_samples=a.include_samples)
    print(f"Read {s['conversations_read']} conversations, found {len(s['candidates']) if isinstance(s['candidates'], list) else s['candidates']} repeat jobs.")
    print(f"Next: open {a.out}/DRAFT-SKILLS-PROMPT.md, read it, then paste it into your own AI to write the skills.")
    print("Personal data was reduced, not guaranteed removed: read the files before you share them.")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mover", description=f"{brand.NAME}: move a Custom GPT or Gem to SKILL.md. {brand.HOMEPAGE}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", help="start assistant.json from an instructions text file")
    p.add_argument("--from-text", required=True)
    p.add_argument("--name")
    p.add_argument("--source", choices=model.SOURCES, default="chatgpt-gpt")
    p.add_argument("--out", default=".")
    p.set_defaults(fn=cmd_init)
    p = sub.add_parser("new", help="interactive prompts that write assistant.json")
    p.add_argument("--out", default=".")
    p.set_defaults(fn=cmd_new)
    p = sub.add_parser("build", help="build outputs and the loss report")
    p.add_argument("assistant")
    p.add_argument("--targets", default="all")
    p.add_argument("--out", default="dist")
    p.set_defaults(fn=cmd_build)
    p = sub.add_parser("report", help="write only the loss report")
    p.add_argument("assistant")
    p.add_argument("--targets", default="all")
    p.add_argument("--out", default="dist")
    p.set_defaults(fn=cmd_report)
    from . import library
    library.register(sub)
    p = sub.add_parser("history", help="find repeat work in a ChatGPT or Claude export (offline, personal data reduced)")
    p.add_argument("exports", nargs="+", help="export .zip or conversations.json files")
    p.add_argument("--out", required=True, help="folder for candidates.json, the draft prompt and the redaction report")
    p.add_argument("--since", help="only conversations on or after YYYY-MM-DD")
    p.add_argument("--min-repeats", type=int, default=2, help="distinct days a job must appear on (default 2)")
    p.add_argument("--include-samples", action="store_true",
                   help="also write 160-character redacted sample lines per job (off by default)")
    p.set_defaults(fn=cmd_history)
    args = ap.parse_args(argv)
    try:
        args.fn(args)
    except (ValueError, OSError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0
