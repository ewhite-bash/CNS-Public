"""AI Readiness: read a few public pages and score them on 7 areas (100 points). Read-only, nothing stored.

Two rules hold everywhere:
- Every lost point has a problem entry with evidence, the page it was seen on and how to get the points back.
- A check that could not run is left out of the score and listed under not_checked. It is never a silent pass or fail.
"""
import datetime
import json
import re
from concurrent.futures import ThreadPoolExecutor, wait
from urllib.parse import urljoin, urlsplit

from . import safe_fetch
from .checker import ADDR_RE, AI_CRAWLERS, BUSINESS_TYPES, PHONE_RE, _ld_info, _llms_valid, _origin, _Page, parse_robots

SEARCH_BOTS = ("OAI-SearchBot", "ChatGPT-User", "Claude-SearchBot", "PerplexityBot", "Bingbot")
AREAS = [("crawler_access", "Crawler accessibility", 20), ("readability", "Content readability", 20),
         ("structured_data", "Structured data", 15), ("entity", "Business identity", 15),
         ("consistency", "Content consistency", 15), ("authority", "Authority and evidence", 10), ("freshness", "Content freshness", 5)]
PAGE_WANTS = [re.compile(p, re.I) for p in (r"/(about|who-we-are|our-story|company)([/\-_.]|$)", r"/(contact|locations?|book)([/\-_.]|$)",
                                            r"/(faqs?|facts)([/\-_.]|$)", r"/(services?|solutions|what-we-do|products?|industries)([/\-_.]|$)")]
SOCIAL = ("facebook.", "instagram.", "linkedin.", "twitter.", "x.com", "youtube.", "tiktok.", "pinterest.", "yelp.", "google.", "goo.gl")
PROOF_RE = re.compile(r"\b(certifi(?:ed|cation)|licensed|accredited|insured|case stud(?:y|ies)|testimonials?|reviews?|awards?)\b", re.I)
FOUNDED_RE = re.compile(r"\b(?:founded in|established in|in business since|est\.?)\s+((?:19|20)\d\d)\b", re.I)
MAX_FETCHES, ROUND_SECONDS, ALL_SECONDS = 12, 10, 35


def can_fetch(groups, token, path):
    """robots.txt decision for one crawler and path: the longest matching rule wins, and allow wins a tie."""
    rules = groups.get(token.lower(), groups.get("*", []))
    best, allowed = -1, True
    for kind, pat in rules:
        if not pat:
            continue
        rx = "".join(".*" if c == "*" else re.escape(c) for c in pat.rstrip("$")) + ("$" if pat.endswith("$") else "")
        if re.match(rx, path) and (len(pat) > best or (len(pat) == best and kind == "allow")):
            best, allowed = len(pat), kind == "allow"
    return allowed


def _clip(s, n=140):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 3] + "..."


def _bare(u):
    return urlsplit(u).netloc.lower().replace("www.", "", 1)


def _phone(m):
    return "(%s) %s-%s" % m.groups()


def _norm_name(s):
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\b(llc|inc|ltd|corp|co|company)\b\.?", " ", s.lower())).strip()


def read_page(r):
    """Fetched response -> the facts one page shows."""
    p, host = _Page(), urlsplit(r["url"]).netloc.lower()
    try:
        p.feed(r["body"])
        p.close()
    except Exception:
        pass
    text = " ".join(" ".join(p.text).split())
    types, nodes, bad = _ld_info(p.ld)
    biz = []
    for n in nodes:
        t = n.get("@type")
        if {str(x).lower() for x in (t if isinstance(t, list) else [t])} & BUSINESS_TYPES:
            u = n.get("url")
            own = isinstance(u, str) and urlsplit(u).netloc.lower().replace("www.", "") == host.replace("www.", "")
            if own or (n.get("telephone") and n.get("address")):
                biz.append(n)
    phones = [_phone(m) for m in PHONE_RE.finditer(text)]
    phones += [_phone(m) for m in (PHONE_RE.search(t.replace("%20", " ")) for t in p.tels) if m]
    addrs = [" ".join(m.group(0).split()) for m in ADDR_RE.finditer(text)]
    sphones, years = [], [(y, "text") for y in FOUNDED_RE.findall(text)]
    for n in biz:
        m = PHONE_RE.search(str(n.get("telephone") or ""))
        if m:
            sphones.append(_phone(m))
        a = n.get("address")
        if isinstance(a, dict) and a.get("streetAddress"):
            addrs.append(", ".join(str(a[k]) for k in ("streetAddress", "addressLocality", "addressRegion", "postalCode") if a.get(k)))
        y = re.match(r"(?:19|20)\d\d", str(n.get("foundingDate") or ""))
        if y:
            years.append((y.group(0), "schema"))
    dates = [str(n[k])[:10] for n in nodes for k in ("dateModified", "datePublished") if n.get(k)]
    same = []
    for n in biz:
        s = n.get("sameAs")
        same += [x for x in (s if isinstance(s, list) else [s]) if isinstance(x, str)]
    links = [urljoin(r["url"], h) for h, _ in p.links if h and not h.lower().startswith(("#", "mailto:", "tel:", "javascript:"))]
    return {"url": r["url"], "title": " ".join(p.title.split()), "desc": " ".join(p.desc.split()), "h1": [h for h in p.h1 if h],
            "text": text, "noindex": "noindex" in p.robots_meta.lower(), "blocks": len(p.ld), "bad_blocks": bad,
            "types": sorted(set(types)), "biz": biz, "names": list(dict.fromkeys(str(n["name"]) for n in biz if n.get("name"))),
            "phones": list(dict.fromkeys(phones)), "schema_phones": list(dict.fromkeys(sphones)), "addresses": list(dict.fromkeys(addrs)),
            "years": years, "dates": dates, "same_as": list(dict.fromkeys(same)), "links": links, "site_name": p.site_name,
            "people": "person" in {t.lower() for t in types},
            "faq": bool(p.details >= 2 or sum(h.endswith("?") for h in p.headings) >= 2
                        or re.search(r"frequently asked questions|\bFAQs?\b", text, re.I))}


def gather(url, fetcher=None):
    """Fetch the home page, robots.txt, llms.txt, sitemap.xml and up to 4 key pages. Returns facts, or {'error'}."""
    f = fetcher or safe_fetch.Fetcher(MAX_FETCHES, ALL_SECONDS)
    try:
        home = f.get(url)
    except safe_fetch.Refused as e:
        return {"error": str(e)}
    except safe_fetch.FetchError as e:
        return {"error": "The home page could not be read: %s." % e}
    if home["status"] >= 400:
        return {"error": "The home page answered with status %d, so there was nothing to score." % home["status"]}
    origin = _origin(home["url"])

    def get_all(urls):
        def one(u):
            try:
                return f.get(u)
            except (safe_fetch.Refused, safe_fetch.FetchError) as e:
                return {"failed": str(e)}
            except Exception as e:
                return {"failed": "could not read it (%s)" % type(e).__name__}
        ex = ThreadPoolExecutor(max_workers=4)
        jobs = {u: ex.submit(one, u) for u in urls}
        wait(jobs.values(), timeout=ROUND_SECONDS)
        ex.shutdown(wait=False, cancel_futures=True)
        return {u: (j.result() if j.done() and not j.cancelled() else {"failed": "took too long"}) for u, j in jobs.items()}

    side = get_all([origin + p for p in ("/robots.txt", "/llms.txt", "/sitemap.xml")])
    robots, llms, sm = (side[origin + p] for p in ("/robots.txt", "/llms.txt", "/sitemap.xml"))
    page = read_page(home)
    host = _bare(origin)
    own = [u.split("#")[0] for u in page["links"] if _bare(u) == host]
    sm_ok = "failed" not in sm and sm["status"] == 200 and re.search(r"<(urlset|sitemapindex)\b", sm["body"][:3000])
    locs = re.findall(r"<loc>\s*([^<\s]+)", sm["body"]) if sm_ok else []
    own += [u for u in locs if _bare(u) == host and not u.endswith(".xml")]
    pick = []
    for want in PAGE_WANTS:
        hits = [u for u in dict.fromkeys(own) if want.match(urlsplit(u).path) and u not in pick]   # top-level pages only
        if hits:
            pick.append(min(hits, key=lambda u: len(urlsplit(u).path)))
    got = get_all(pick)
    pages, unread = [page], []
    for u, r in got.items():
        if "failed" in r or r["status"] != 200 or "html" not in r["content_type"]:
            unread.append({"url": u, "reason": r.get("failed") or "status %s" % r["status"]})
        elif _bare(r["url"]) != host:
            unread.append({"url": u, "reason": "it leads to another website"})
        elif r["url"] not in {p["url"] for p in pages}:
            pages.append(read_page(r))
    is_txt = "failed" not in robots and robots["status"] == 200 and "html" not in robots["content_type"]
    return {"origin": origin, "https": home["url"].startswith("https://"), "pages": pages, "unread": unread,
            "robots_failed": robots.get("failed") or ("status %d" % robots["status"] if robots.get("status", 0) >= 500 else None),
            "robots": robots["body"] if is_txt else None,
            "llms_failed": llms.get("failed"), "llms_found": "failed" not in llms and llms["status"] == 200, "llms_ok": "failed" not in llms and _llms_valid(llms),
            "sitemap_failed": sm.get("failed"), "sitemap_ok": bool(sm_ok),
            "sitemap_line": bool(is_txt and re.search(r"(?im)^\s*sitemap\s*:", robots["body"])),
            "lastmods": [d[:10] for d in re.findall(r"<lastmod>\s*([^<\s]+)", sm["body"])] if sm_ok else []}


class _Card:
    def __init__(self):
        self.rows, self.problems, self.passed, self.skipped, self.notes = {a: [0.0, 0] for a, _, _ in AREAS}, [], [], [], []

    def check(self, area, name, mx, got, wrong="", evidence="", url="", fix=""):
        """got: points earned, or None when the check could not run (wrong = why)."""
        if got is None:
            self.skipped.append({"check": name, "points_left_out": mx, "why": wrong})
            return
        self.rows[area][0] += got
        self.rows[area][1] += mx
        if got >= mx:
            self.passed.append(name)
            return
        self.problems.append({"check": name, "area": dict((a, l) for a, l, _ in AREAS)[area], "points_lost": round(mx - got, 1), "out_of": mx,
                              "whats_wrong": wrong, "evidence": evidence, "where": url, "how_to_recover": fix})


def score(d, today=None):
    """Pure function: gathered facts -> the report."""
    c, home, pages = _Card(), d["pages"][0], d["pages"]
    today = today or datetime.date.today()
    U, R = home["url"], d["origin"] + "/robots.txt"

    # 1 crawler access: 20
    crawlers = []
    if d["robots_failed"]:
        c.check("crawler_access", "AI search crawlers allowed", 10, None, "robots.txt could not be read: " + d["robots_failed"])
        c.check("crawler_access", "AI training crawlers allowed", 5, None, "robots.txt could not be read: " + d["robots_failed"])
    else:
        groups = parse_robots(d["robots"] or "")
        paths = [urlsplit(p["url"]).path or "/" for p in pages]
        for tok, what in AI_CRAWLERS:
            shut = [p for p in paths if not can_fetch(groups, tok, p)]
            crawlers.append({"crawler": tok, "used_for": what, "robots_txt": "blocked" if "/" in shut or len(shut) == len(paths) else
                             "blocked on key pages" if shut else "allowed", **({"blocked_pages": shut} if shut else {})})
        for name, mx, bots in (("AI search crawlers allowed", 10, [x for x in crawlers if x["crawler"] in SEARCH_BOTS]),
                               ("AI training crawlers allowed", 5, [x for x in crawlers if x["crawler"] not in SEARCH_BOTS])):
            bad = [x for x in bots if x["robots_txt"] != "allowed"]
            lost = sum(1 if x["robots_txt"] == "blocked" else 0.5 for x in bad) * mx / len(bots)
            c.check("crawler_access", name, mx, mx - lost, "robots.txt turns away " + ", ".join(x["crawler"] for x in bad) + ".",
                    "; ".join("%s: %s" % (x["crawler"], ", ".join(x["blocked_pages"])) for x in bad), R,
                    "Remove the Disallow rules for these crawlers on your public pages.")
        other = sorted({p for k, p in groups.get("*", []) if k == "disallow" and p and p != "/"})
        if other and not any(x["robots_txt"] != "allowed" for x in crawlers):
            c.notes.append("robots.txt also closes %s. None of the pages checked are affected, so no points were lost." % _clip(", ".join(other[:6])))
    c.check("crawler_access", "Home page can be indexed", 3, 0 if home["noindex"] or not d["https"] else 3,
            "The home page tells search engines not to list it." if home["noindex"] else "The site does not use https.",
            "meta robots: noindex" if home["noindex"] else U, U, "Remove the noindex tag." if home["noindex"] else "Serve the site over https.")
    if d["sitemap_failed"] and not d["sitemap_line"]:
        c.check("crawler_access", "Sitemap", 2, None, "sitemap.xml could not be read: " + d["sitemap_failed"])
    else:
        c.check("crawler_access", "Sitemap", 2, 2 if d["sitemap_ok"] or d["sitemap_line"] else 0, "No sitemap was found.",
                "No valid /sitemap.xml and no Sitemap line in robots.txt", d["origin"] + "/sitemap.xml", "Publish sitemap.xml and list it in robots.txt.")

    # 2 readability: 20
    n = len(home["text"])
    c.check("readability", "Text readable without JavaScript", 8, 8 if n >= 1500 else 4 if n >= 300 else 0,
            "The home page has little text in its HTML. Many AI crawlers do not run JavaScript, so this is all they see.",
            "%d characters of text found" % n, U, "Put the main copy in the page's HTML, with at least a few solid paragraphs.")
    h = home["h1"]
    c.check("readability", "One clear main heading", 3, 3 if len(h) == 1 else 1.5 if h else 0,
            "The page has %d main headings (H1), so its topic is less clear." % len(h) if h else "The page has no main heading (H1).",
            "; ".join(_clip(x, 60) for x in h[:4]) or "No H1 text found", U, "Use one H1 that says what you do and where.")
    t = home["title"]
    c.check("readability", "Page title", 3, 3 if 15 <= len(t) <= 70 else 1.5 if t else 0,
            "The page title is %s." % ("missing" if not t else "too short to explain the business" if len(t) < 15 else "long and may be cut off"),
            '"%s" (%d characters)' % (_clip(t, 100), len(t)) if t else "No title text found", U, "Write a title of 15 to 70 characters: what you do, where, and your name.")
    m = home["desc"]
    c.check("readability", "Page description", 3, 3 if len(m) >= 50 else 1.5 if m else 0,
            "The meta description is %s." % ("very short" if m else "missing"), '"%s"' % _clip(m) if m else "No meta description found", U,
            "Write one or two sentences on who you serve, what you do and where.")
    if d["llms_failed"]:
        c.check("readability", "llms.txt summary", 3, None, "llms.txt could not be read: " + d["llms_failed"])
    else:
        c.check("readability", "llms.txt summary", 3, 3 if d["llms_ok"] else 0,
                "A page answers at /llms.txt, but it is not a plain-text summary." if d["llms_found"] else "There is no llms.txt file.",
                "Expected plain text that starts with a # heading", d["origin"] + "/llms.txt", "Publish a short plain-text summary of your business at /llms.txt.")

    # 3 structured data: 15
    good = home["blocks"] - home["bad_blocks"]
    c.check("structured_data", "Valid JSON-LD", 4, 0 if not good else 2 if home["bad_blocks"] else 4,
            "%d of %d JSON-LD blocks could not be parsed." % (home["bad_blocks"], home["blocks"]) if home["blocks"] else "The home page has no JSON-LD.",
            "%d blocks found, %d broken" % (home["blocks"], home["bad_blocks"]), U, "Add JSON-LD that passes a schema validator.")
    btypes = sorted({x for x in home["types"] if x.lower() in BUSINESS_TYPES})
    c.check("structured_data", "Business type in schema", 6, 6 if btypes else 0, "The schema never says what kind of business this is.",
            "Types found: " + _clip(", ".join(home["types"]) or "none"), U, "Add an Organization or LocalBusiness block.")
    miss = [k for k in ("name", "url", "telephone", "address") if not any(b.get(k) for b in home["biz"])]
    c.check("structured_data", "Name, url, phone and address in schema", 3, 3 - 0.75 * len(miss), "The business schema is missing: " + ", ".join(miss) + ".",
            "Business types read: " + (", ".join(btypes) or "none"), U, "Add the missing fields to the business block.")
    faq_pages = [p for p in pages if p["faq"]]
    faq_schema = [p for p in pages if "faqpage" in {x.lower() for x in p["types"]}]
    c.check("structured_data", "Marked-up FAQ answers", 2, 2 if faq_schema else 1 if faq_pages else 0,
            "There are questions and answers on the site, but no FAQPage schema on the pages checked." if faq_pages else "No FAQ was found on the pages checked.",
            "FAQ content on " + faq_pages[0]["url"] if faq_pages else "%d pages checked" % len(pages), (faq_pages or pages)[0]["url"],
            "Add FAQPage schema that matches the visible answers." if faq_pages else "Answer real customer questions in plain words, then mark them up.")

    # 4 business identity: 15
    name = (home["names"] or [home["site_name"]])[0]
    shown = _norm_name(" ".join([t] + h + [home["text"][:1500]]))
    c.check("entity", "Business name is clear", 4, 4 if name and set(_norm_name(name).split()) <= set(shown.split()) else 0,
            "The name in the site's data does not appear near the top of the home page." if name else "The site's data never states the business name.",
            'Name in data: "%s". Title: "%s"' % (_clip(name, 60), _clip(t, 80)) if name else "No name in business schema or og:site_name", U,
            "State the same business name in the title, the top of the page and the schema.")
    ph = [p for p in pages if p["phones"]]
    c.check("entity", "Phone number in plain text", 4, 4 if home["phones"] else 2 if ph else 0,
            "The phone number is not on the home page." if ph else "No phone number was found.",
            "%s found on %s" % (ph[0]["phones"][0], ph[0]["url"]) if ph else "%d pages checked" % len(pages), U, "Put the phone number in text on the home page.")
    ad = [p for p in pages if p["addresses"]]
    area = any(b.get("areaServed") for b in home["biz"])
    c.check("entity", "Location or service area", 4, 4 if ad or area else 0, "No street address or service area was found.",
            "%d pages checked" % len(pages), U, "State your address, or the cities you serve, in text and in the schema.")
    about = [p for p in pages[1:] if PAGE_WANTS[0].search(urlsplit(p["url"]).path)]
    lost_about = [x for x in d["unread"] if PAGE_WANTS[0].search(urlsplit(x["url"]).path)]
    if lost_about and not about and lost_about[0]["reason"] in ("status 404", "status 410"):
        c.check("entity", "About page", 3, 0, "The link to the about page is broken.", "%s answered with %s" % (lost_about[0]["url"], lost_about[0]["reason"]),
                lost_about[0]["url"], "Fix the link or publish the page.")
    elif lost_about and not about:
        c.check("entity", "About page", 3, None, "%s could not be read: %s" % (lost_about[0]["url"], lost_about[0]["reason"]))
    else:
        c.check("entity", "About page", 3, 3 if about else 0, "No about page was found from the home page or the sitemap.", "Looked for /about, /who-we-are, /our-story, /company",
                U, "Add an about page: who you are, what you do, where, since when.")

    # 5 consistency: 15, only when there is more than one page to compare
    if len(pages) < 2:
        c.check("consistency", "Same facts on every page", 15, None, "Only the home page could be read, so there was nothing to compare.")
    else:
        sp = {}
        for p in pages:
            for x in p["schema_phones"]:
                sp.setdefault(x, []).append(p["url"])
        counts = {}
        for p in pages:
            for x in p["phones"]:
                counts[x] = counts.get(x, 0) + 1
        main = next(iter(home["schema_phones"]), None) or (max(counts, key=counts.get) if counts else None)
        odd = [p for p in pages if p["phones"] and main not in p["phones"]]
        sites = {a.split(",")[0].lower() for p in pages if p["schema_phones"] for a in p["addresses"][-1:]}
        if not main:
            c.check("consistency", "Same phone everywhere", 6, None, "No phone number to compare.")
        elif len(sp) > 1 and len(sites) > 1:
            c.check("consistency", "Same phone everywhere", 6, None, "The schema lists several locations with their own numbers, so one shared number is not expected: "
                    + "; ".join("%s on %s" % (k, v[0]) for k, v in list(sp.items())[:4]))
        elif len(sp) > 1:
            c.check("consistency", "Same phone everywhere", 6, 0, "The site's schema gives different phone numbers.",
                    "; ".join("%s on %s" % (k, v[0]) for k, v in list(sp.items())[:4]), U, "Use one main number in the schema on every page.")
        else:
            c.check("consistency", "Same phone everywhere", 6, 3 if odd else 6, "Some pages show a different phone number and not the main one.",
                    "Main: %s. %s" % (main, "; ".join("%s on %s" % (p["phones"][0], p["url"]) for p in odd[:3])), odd[0]["url"] if odd else "",
                    "Show the main number on these pages too. If the other number is a fax or another office, label it.")
        by_no, where = {}, {}
        for p in pages:
            for a in p["addresses"]:
                no, z = re.match(r"\d+\s+(?:[NSEW]\.?\s+)?[A-Za-z0-9]+", a), re.search(r"\b\d{5}\b(?!.*\b\d{5}\b)", a)
                if no and z and z.start() > 0:
                    k = _norm_name(no.group(0))
                    by_no.setdefault(k, set()).add(z.group(0))
                    where.setdefault((k, z.group(0)), (a, p["url"]))
        clash = [k for k, v in by_no.items() if len(v) > 1]
        c.check("consistency", "Same address everywhere", 4, (0 if clash else 4) if by_no else None,
                "The same street address appears with different ZIP codes." if by_no else "No full address to compare.",
                "; ".join('"%s" on %s' % (_clip(a, 80), u) for (no, _), (a, u) in where.items() if no in clash)[:400], U, "Correct the address so it is identical everywhere.")
        if len(by_no) > 1:
            c.notes.append("More than one street address was found: %s. That is fine if you have several locations. If not, one is wrong. No points were lost."
                           % "; ".join('"%s" on %s' % (_clip(a, 80), u) for a, u in list(where.values())[:3]))
        names = {}
        for p in pages:
            for x in p["names"]:
                names.setdefault(_norm_name(x), (x, p["url"]))
        c.check("consistency", "Same business name in schema", 3, (3 if len(names) == 1 else 1) if names else None,
                "The schema uses more than one business name." if names else "No business name in the schema to compare.",
                "; ".join('"%s" on %s' % (_clip(a, 60), u) for a, u in list(names.values())[:4]), U, "Pick one public name. Put the legal name in legalName.")
        yrs = {}
        for p in pages:
            for y, src in p["years"]:
                yrs.setdefault(y, (src, p["url"]))
        c.check("consistency", "Same founding year", 2, (2 if len(yrs) == 1 else 0) if yrs else None,
                "The site gives different founding years." if yrs else "No founding year is stated on the pages checked.",
                "; ".join("%s (%s) on %s" % (y, s, u) for y, (s, u) in yrs.items()), U, "Use one founding year everywhere.")

    # 6 authority: 10
    sa = home["same_as"]
    c.check("authority", "Linked business profiles", 3, 3 if len(sa) >= 2 else 1.5 if sa else 0,
            "The schema links to %s of your outside profiles (sameAs)." % (len(sa) or "none"), _clip(", ".join(sa)) or "No sameAs links found", U,
            "List your Google Business Profile, LinkedIn and other real profiles in sameAs.")
    c.check("authority", "Named people", 2, 2 if any(p["people"] for p in pages) else 0, "No person is named in the site's schema.", "%d pages checked for Person" % len(pages),
            (about or pages)[0]["url"], "Name the owner or experts on the about page and add Person schema.")
    proof = next(((p, x) for p in pages for x in [PROOF_RE.search(p["text"])] if x), None)
    c.check("authority", "Proof customers can check", 3, 3 if proof else 0, "No licenses, certifications, reviews or case studies were mentioned.", "%d pages checked" % len(pages),
            U, "Add real licenses, certifications, reviews or project examples.")
    base = urlsplit(d["origin"]).netloc.replace("www.", "")
    ext = [u for p in pages for u in p["links"] if urlsplit(u).netloc and not urlsplit(u).netloc.endswith(base) and not any(s in urlsplit(u).netloc for s in SOCIAL)]
    c.check("authority", "Links to outside sources", 2, 2 if ext else 0, "The pages checked never link to an outside source that backs up a claim.", "%d pages checked" % len(pages),
            U, "Link claims to the license lookup, certifying body or published source.")

    # 7 freshness: 5
    ds = []
    for x in d["lastmods"] + [y for p in pages for y in p["dates"]]:
        try:
            v = datetime.date.fromisoformat(x)
        except ValueError:
            continue
        if v <= today + datetime.timedelta(days=1):
            ds.append(v)
    if ds:
        new = max(ds)
        age = (today - new).days
        c.check("freshness", "Recent updates", 5, 5 if age <= 180 else 3 if age <= 365 else 1, "The newest date on the site is %d days old." % age,
                "Newest date found: %s" % new.isoformat(), d["origin"] + "/sitemap.xml", "Update key pages and their dates when facts change.")
    elif d["sitemap_failed"]:
        c.check("freshness", "Recent updates", 5, None, "No date was found on the pages, and sitemap.xml could not be read: " + d["sitemap_failed"])
    else:
        c.check("freshness", "Recent updates", 5, 0, "Nothing tells an assistant when the site was last updated.", "No usable lastmod in sitemap.xml or dateModified in schema",
                d["origin"] + "/sitemap.xml", "Add real lastmod dates to the sitemap.")

    got, mx = sum(v[0] for v in c.rows.values()), sum(v[1] for v in c.rows.values())
    total = round(100 * got / mx)
    if c.problems:
        total = min(total, 99)      # never show a perfect score next to a problem
    c.problems.sort(key=lambda x: -x["points_lost"])
    return {"score": total, "grade": "Strong" if total >= 80 else "Fair" if total >= 55 else "Weak" if total >= 30 else "Barely findable",
            "score_math": "%g points earned of the %g that could be checked%s." % (round(got, 1), mx, "" if mx == 100 else
                          " = %d out of 100. The other %g points are left out, so treat this as a partial score" % (total, 100 - mx)),
            "partial": mx < 100,
            "areas": [{"area": l, "points": round(c.rows[a][0], 1), "checked": c.rows[a][1], "worth": w} for a, l, w in AREAS],
            "problems": c.problems, "passed": c.passed, "not_checked": c.skipped, "ai_crawlers": crawlers, "notes": c.notes,
            "pages_checked": [p["url"] for p in pages], "pages_not_read": d["unread"]}


LIMITS = ("This score covers whether AI assistants can reach, read and understand the site. It does not measure whether they recommend the business. "
          "Crawler results come from robots.txt; a firewall can still block a crawler that robots.txt allows.")


def check(url, fetcher=None):
    d = gather(url, fetcher)
    if "error" in d:
        return {"ok": False, "error": d["error"]}
    r = score(d)
    return {"ok": True, "url": d["pages"][0]["url"], "summary": "AI Readiness score: %d out of 100 (%s)." % (r["score"], r["grade"]), **r, "limits": LIMITS}
