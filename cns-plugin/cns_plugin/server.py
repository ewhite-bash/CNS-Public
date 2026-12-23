"""CLI: python3 -m cns_plugin.server --http PORT --config FILE | rollup | leads"""
import argparse
import csv
import json
import sys

from .app import App
from .config import Config
from .mcp_http import make_server


def main(argv=None):
    ap = argparse.ArgumentParser(prog="cns_plugin.server")
    ap.add_argument("--config", help="JSON config file")
    ap.add_argument("--http", type=int, metavar="PORT", help="serve on 127.0.0.1:PORT")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("cmd", nargs="?", choices=["rollup", "leads"])
    a = ap.parse_args(argv)
    cfg = Config(a.config)
    if a.cmd:
        from .store import Store
        from .app import App as _A
        import os
        dbp = cfg["db_path"]
        from pathlib import Path
        p = Path(dbp)
        if not p.is_absolute() and cfg.path:
            p = cfg.path.parent / p
        st = Store(p)
        if a.cmd == "rollup":
            r = st.rollup()
            print("Uses per user (hashed id):")
            for u in r["uses_per_user"]:
                print("  %s  %d" % (u["uid"][:12], u["uses"]))
            print("Top skills:")
            for s in r["top_skills"]:
                print("  %-18s %d" % (s["skill"], s["uses"]))
            f = r["funnel"]
            print("Funnel: sign-ins %d -> used a skill %d -> 2+ sessions %d" % (f["sign_ins"], f["used_a_skill"], f["two_or_more_sessions"]))
        else:
            w = csv.writer(sys.stdout)
            w.writerow(["email", "domain", "free_mail", "first_seen", "skills_used"])
            for l in st.leads():
                w.writerow([l["email"], l["domain"], l["free_mail"], l["first_seen"], l["skills_used"]])
        return 0
    if not a.http:
        ap.error("give --http PORT, or a command: rollup, leads")
    app = App(cfg)
    httpd = make_server(app, a.host, a.http)
    print("CloudNSite plugin on http://%s:%d/mcp" % (a.host, a.http), file=sys.stderr, flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
