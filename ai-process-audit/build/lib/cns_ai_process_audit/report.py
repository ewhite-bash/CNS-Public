"""Markdown report from a score result."""
from .scoring import score

NEXT = ("Next step: the free CloudNSite AI Readiness Mini Assessment at https://cloudnsite.com/mini-assessment "
        "gives a matched next step for your business.")


def markdown(answers):
    r = score(answers)
    e = r["estimate"]
    L = ["# AI Process Audit", ""]
    if r["missing_questions"]:
        L += ["**Partial result:** these questions are still unanswered: " + ", ".join(r["missing_questions"]) + ".", ""]
    L += ["## Hours and dollars (an estimate)",
          "About %s to %s hours a week could come back; midpoint %s hours, about $%s a year at $%s an hour."
          % (e["hours_per_week_low"], e["hours_per_week_high"], e["hours_per_week_mid"],
             format(e["dollars_per_year_mid"], ","), e["hourly_cost_used"]),
          e["note"] + " These are planning numbers from your answers, not a promise.", ""]
    L.append("## Three places AI can help")
    L += ["- **%s:** %s" % (o["area"], o["what"]) for o in r["top_opportunities"]] or ["- Not enough answers yet."]
    L.append("")
    fw = r["first_workflow"]
    L += ["## Your first workflow", fw["what"] if fw else "Not enough answers yet.", ""]
    L += ["## Where a person checks the work"] + ["- " + p for p in r["human_review_points"]] + [""]
    L += ["## Data check", r["data_check"]["message"], ""]
    L += ["## Your foundations", r["foundations"], ""]
    L += ["Worth a closer look: " + ("yes" if r["worth_a_closer_look"] else "not yet; the estimate is under 5 hours a week."), "", NEXT, ""]
    return "\n".join(L)
