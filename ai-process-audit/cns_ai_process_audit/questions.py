"""The question set and its branching. Mirrors the free CloudNSite AI Readiness Mini Assessment."""

VOLUME = [
    ("low", "Low (dozens)", 0),
    ("medium", "Medium (hundreds)", 1),
    ("high", "High (thousands)", 2),
    ("very-high", "Very high (tens of thousands or more)", 3),
]
REGULATED = ("healthcare", "legal-pro", "finance")
REG_LEGEND = {
    "healthcare": "Would AI touch patient information (PHI) in this work?",
    "legal-pro": "Would AI touch privileged client matters or confidential case files?",
    "finance": "Would AI touch client accounts, tax, audit or other regulated financial records?",
}


def _o(rows):
    return [{"value": r[0], "label": r[1], **({"points": r[2]} if len(r) > 2 and r[2] is not None else {}),
             **({"rate": r[3]} if len(r) > 3 else {})} for r in rows]


Q = {
    "path": {"multi": True, "text": "What is slowing your business down?", "options": _o([
        ("growth", "Growth: answering and following up with customers faster"),
        ("ops", "Operations: the work behind the scenes is slow, manual, or error prone"),
        ("both", "Both: growth and operations are each holding us back")])},
    "industry": {"multi": True, "text": "Which best describes your business?", "options": _o([
        ("healthcare", "Healthcare"), ("legal-pro", "Legal / professional services"),
        ("real-estate", "Real estate"), ("hospitality", "Hospitality"), ("ecommerce", "E-commerce"),
        ("finance", "Finance / accounting"), ("field", "Field services"),
        ("general", "General operations / other")])},
    "size": {"multi": False, "text": "How many people work at your company?", "options": _o([
        ("1-10", "1 to 10"), ("11-50", "11 to 50"), ("51-249", "51 to 249"), ("250plus", "250 or more")])},
    "role": {"multi": True, "text": "What is your role?", "options": _o([
        ("owner", "Owner or founder"), ("ops", "Operations or office manager"),
        ("sales", "Sales or customer-facing lead"), ("tech", "IT or technology"), ("other", "Something else")])},
    "systems": {"multi": True, "text": "What are your main systems today?", "options": _o([
        ("sheets", "Spreadsheets and email", 0), ("crm", "A CRM or industry software that mostly works", 0),
        ("scattered", "Several tools that do not talk to each other", 1),
        ("legacy", "A custom or older system", 1)])},
    "g_stall": {"multi": True, "text": "Where does growth stall?", "options": _o([
        ("leads", "Inquiries arrive in too many places and some get lost"),
        ("followup", "Inquiries arrive, but follow-up is slow or inconsistent"),
        ("afterhours", "Calls, texts, and web inquiries go unanswered"),
        ("quotes", "Quotes and proposals take too long to send"),
        ("retention", "Customers do not hear from us after the first job")])},
    "g_inquiries": {"multi": True, "text": "How do you handle customer inquiries and support requests?", "options": _o([
        ("hi-repeat", "High volume, mostly repetitive questions", 2),
        ("mod-repeat", "Moderate volume with some repetitive patterns", 1),
        ("low-complex", "Low volume, mostly complex or unique issues", 0),
        ("minimal", "Minimal customer-facing operations", 0)])},
    "g_volume": {"multi": False, "text": "Roughly how many new inquiries reach you each month?", "options": _o(VOLUME)},
    "o_workflow": {"multi": True, "text": "Which workflows do you want to fix? (the first one you pick is where to start)", "options": _o([
        ("intake", "Intake / onboarding"), ("scheduling", "Scheduling / coordination"),
        ("documents", "Document processing"), ("support", "Customer support"),
        ("billing", "Billing / invoicing"), ("dispatch", "Dispatch / field coordination"),
        ("reporting", "Reporting / data entry"), ("other", "Something else")])},
    "o_hours": {"multi": False, "text": "How much time does your team spend each week on that workflow and other repetitive manual work?", "options": _o([
        ("under5", "Minimal time (less than 5 hours a week)", 0),
        ("5to10", "Some time (5 to 10 hours a week)", 1),
        ("10to20", "Moderate time (10 to 20 hours a week)", 2),
        ("20plus", "Significant time (20+ hours a week across the team)", 3)])},
    "o_cost": {"multi": False, "text": "About what does one hour of that work cost you? (a rough loaded hourly cost is fine)", "options": _o([
        ("under25", "Under $25 an hour", None, 20), ("25to50", "$25 to $50 an hour", None, 37),
        ("50to100", "$50 to $100 an hour", None, 75), ("100plus", "More than $100 an hour", None, 125)])},
    "o_volume": {"multi": False, "text": "Roughly how much volume runs through that workflow each month?", "options": _o(VOLUME)},
    "trigger": {"multi": True, "text": "What usually starts that work?", "options": _o([
        ("call", "A call or message comes in"), ("form", "A web form or email arrives"),
        ("schedule", "It runs on a schedule, daily or weekly"), ("doc", "A document or file arrives"),
        ("person", "A person hands it off by hand")])},
    "review": {"multi": True, "text": "Where would you want a person to check the work?", "options": _o([
        ("each", "Every item before it goes out"), ("exceptions", "Only the exceptions and edge cases"),
        ("final", "The final output before it reaches a customer"), ("unsure", "Not sure yet")])},
    "reg": {"multi": False, "text": "(asked only for healthcare, legal or finance)", "options": _o([
        ("yes", "Yes, directly", 1), ("some", "Some of it", 1), ("no", "No", 0), ("unsure", "Not sure yet", 0)])},
    "need": {"multi": True, "text": "What would help your business most?", "options": _o([
        ("concierge", "Answer routine calls, texts and web inquiries and book the next step"),
        ("knowledge", "Write down how we work so staff and AI follow one playbook"),
        ("redesign", "Redesign a process that is slow or error prone"),
        ("workflows", "Connect our tools so work moves without re-keying"),
        ("build", "Build the whole system for us"),
        ("run", "Keep what we already have running and improving"),
        ("unsure", "I am not sure yet. Show me where to start")])},
}

BRANCH = {
    "growth": ["g_stall", "g_inquiries", "g_volume"],
    "ops": ["o_workflow", "o_hours", "o_cost", "o_volume"],
    "both": ["g_stall", "g_inquiries", "g_volume", "o_workflow", "o_hours", "o_cost"],
}


def sel(a, qid):
    v = a.get(qid)
    if v is None:
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def path_of(a):
    p = sel(a, "path")
    if not p:
        return None
    if "both" in p or ("growth" in p and "ops" in p):
        return "both"
    return p[0]


def is_regulated(a):
    return any(v in REGULATED for v in sel(a, "industry"))


def flow_for(a):
    p = path_of(a)
    if p not in BRANCH:
        return ["path"]
    ids = ["path", "industry", "size", "role", "systems"] + BRANCH[p] + ["trigger", "review"]
    if is_regulated(a):
        ids.append("reg")
    ids.append("need")
    return ids


def question_for(qid, a):
    q = dict(Q[qid])
    if qid == "reg":
        for v in sel(a, "industry"):
            if v in REGULATED:
                q["text"] = REG_LEGEND[v]
                break
    return {"id": qid, **q}


def valid_values(qid):
    return {o["value"] for o in Q[qid]["options"]}


def validate(answers):
    """Return a list of problems with the answers (unknown question, unknown value, several picks on a single-pick question)."""
    problems = []
    if not isinstance(answers, dict):
        return ["answers must be an object of question id to answer"]
    for qid, v in answers.items():
        if qid not in Q:
            problems.append(f"unknown question id: {qid}")
            continue
        vals = sel(answers, qid)
        if not Q[qid]["multi"] and len(vals) > 1:
            problems.append(f"{qid}: pick one value")
        for x in vals:
            if not isinstance(x, str) or x not in valid_values(qid):
                problems.append(f"{qid}: unknown value {x!r}")
    return problems


def prune(answers):
    ok = set(flow_for(answers))
    return {k: v for k, v in answers.items() if k in ok}


def next_questions(answers):
    """Questions still unanswered, in order."""
    return [question_for(q, answers) for q in flow_for(answers) if q not in answers]
