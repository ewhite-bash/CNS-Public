"""Hours and dollars estimate, opportunities, review points and data check. Ported from the mini assessment."""
from .questions import Q, sel, path_of, is_regulated, valid_values, REG_LEGEND

OPS_POOL = {"20plus": (20, 30), "10to20": (10, 20), "5to10": (5, 10), "under5": (2, 5)}
GROWTH_HOURS = [(1, 2), (2, 3), (2, 4), (3, 5), (4, 6), (5, 8), (6, 9), (7, 10), (8, 12)]
DEFAULT_RATE = 40
WEEKS = 52
WORTH_A_LOOK_HOURS = 5


def jsround(x):
    """JavaScript Math.round (halves round up), so results match the web mini assessment."""
    return int(x + 0.5) if x >= 0 else -int(-x + 0.5)

WORKFLOW_PLAN = {
    "intake": "Collect new-customer details once, check them, and open the record without retyping.",
    "scheduling": "Offer open times, confirm, and remind, with a person handling the conflicts.",
    "documents": "Read, sort and file incoming paperwork and flag what does not fit.",
    "support": "Draft answers to the repeat questions from your own materials; a person sends or handles the rest.",
    "billing": "Prepare invoices and follow-ups from the job record; a person approves what goes out.",
    "dispatch": "Match the job to the crew and send the details; a person settles exceptions.",
    "reporting": "Pull the same numbers into the same report each time and flag gaps instead of guessing.",
    "other": "Write the steps down first; the repeat steps are the candidates.",
}
STALL_PLAN = {
    "leads": "Bring every inquiry into one list so none gets lost.",
    "followup": "Draft a same-day reply to each inquiry for a person to approve.",
    "afterhours": "Answer routine calls, texts and web inquiries after hours and book the next step.",
    "quotes": "Draft quotes and proposals from your past jobs for a person to approve.",
    "retention": "Send a check-in after each finished job, with a person handling any reply that needs one.",
}


def option(qid, answers):
    """The picked option with the most points (union scoring), as the mini assessment does."""
    opts = {o["value"]: o for o in Q[qid]["options"]}
    picked = [opts[v] for v in sel(answers, qid) if v in opts]
    if not picked:
        return None
    best = picked[0]
    for o in picked:
        if "points" in o and ("points" not in best or o["points"] > best["points"]):
            best = o
    return best


def ops_range(a):
    pool = OPS_POOL.get(a.get("o_hours"))
    if not pool:
        return (0, 0)
    n = max(1, len(sel(a, "o_workflow")))
    return (max(1, jsround(pool[0] * min(0.6, 0.15 * n))), max(1, jsround(pool[1] * min(0.75, 0.25 * n))))


def growth_range(a):
    gi = sel(a, "g_inquiries")
    if (gi == ["minimal"]) or ("g_inquiries" not in a and "g_volume" not in a):
        return (0, 0)
    extra = min(3, max(0, len(sel(a, "g_stall")) - 1))
    p = (option("g_inquiries", a) or {}).get("points", 0) + (option("g_volume", a) or {}).get("points", 0) + extra
    return GROWTH_HOURS[min(p, len(GROWTH_HOURS) - 1)]


def hours_range(a):
    p = path_of(a)
    if p == "growth":
        return growth_range(a)
    ops = ops_range(a)
    if p == "both":
        g = growth_range(a)
        return (ops[0] + g[0], ops[1] + g[1])
    return ops


def hourly_rate(a):
    o = option("o_cost", a) if "o_cost" in a else None
    if o and o.get("rate"):
        return o["rate"], False
    return DEFAULT_RATE, True


def estimate(a):
    lo, hi = hours_range(a)
    mid = (lo + hi) / 2
    rate, assumed = hourly_rate(a)
    mid_r = jsround(mid * 10) / 10
    return {"hours_per_week_low": lo, "hours_per_week_high": hi, "hours_per_week_mid": mid_r,
            "hourly_cost_used": rate, "hourly_cost_assumed": assumed,
            "dollars_per_year_mid": jsround(mid_r * WEEKS * rate),
            "note": (("Assumes $%d an hour: the growth questions do not ask for an hourly cost." % rate)
                     if assumed and path_of(a) == "growth" else
                     ("Assumes $%d an hour because the cost question was not answered." % rate) if assumed
                     else "Uses your hourly cost answer."),
            "is_estimate": True}


def opportunities(a):
    """Up to three places AI can help, from the picks. Each is a person-approved draft step, never an unattended send."""
    out = []
    for v in sel(a, "o_workflow"):
        out.append({"area": v, "what": WORKFLOW_PLAN[v]})
    for v in sel(a, "g_stall"):
        out.append({"area": v, "what": STALL_PLAN[v]})
    return out[:3]


def review_points(a):
    labels = {"each": "A person approves every item before it goes out.",
              "exceptions": "A person handles the exceptions and edge cases.",
              "final": "A person signs off the final output before a customer sees it.",
              "unsure": "Review points are not set yet: decide them before anything goes live."}
    pts = [labels[v] for v in sel(a, "review") if v in labels]
    return pts or ["Not answered: decide who approves the work before anything goes live."]


def data_check(a):
    if not is_regulated(a):
        return {"applies": False, "message": "No regulated-data flag from your industry answer. Still keep customer data out of tools you have not approved."}
    ans = (sel(a, "reg") or [None])[0]
    legend = next(REG_LEGEND[v] for v in sel(a, "industry") if v in REG_LEGEND)
    if ans in ("yes", "some"):
        msg = "Regulated data is involved. Use only tools that sign the right agreement for it, and plan the workflow so the AI step sees the minimum. Settle this before building."
    elif ans == "no":
        msg = "You said no regulated data. Confirm that with whoever owns compliance before you start."
    else:
        msg = "Not answered or unsure. Find out first: it decides which tools are allowed."
    return {"applies": True, "question": legend, "answer": ans, "message": msg}


def foundations(a):
    o = option("systems", a)
    if not o:
        return "Systems not answered."
    if o["value"] in ("scattered", "legacy"):
        return "Your tools do not share data easily. Expect connecting them to be part of the first project."
    return "Your main systems are a workable base for a first workflow."


def first_workflow(a):
    o = sel(a, "o_workflow")
    if o:
        return {"area": o[0], "what": WORKFLOW_PLAN[o[0]]}
    s = sel(a, "g_stall")
    if s:
        return {"area": s[0], "what": STALL_PLAN[s[0]]}
    return None


def score(answers):
    from .questions import prune, flow_for
    a = prune(answers)
    e = estimate(a)
    return {
        "path": path_of(a),
        "worth_a_closer_look": ((e["hours_per_week_low"] + e["hours_per_week_high"]) / 2) >= WORTH_A_LOOK_HOURS,
        "estimate": e,
        "top_opportunities": opportunities(a),
        "first_workflow": first_workflow(a),
        "human_review_points": review_points(a),
        "data_check": data_check(a),
        "foundations": foundations(a),
        "missing_questions": [q for q in flow_for(a) if q not in a],
    }
