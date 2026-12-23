"""Read a site's home page, robots.txt, llms.txt and sitemap.xml into facts (used by generate_fixes). Scoring is in readiness.py."""
import json
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from . import safe_fetch

AI_CRAWLERS = [
    ("GPTBot", "OpenAI model training"),
    ("OAI-SearchBot", "ChatGPT search"),
    ("ChatGPT-User", "ChatGPT when a person asks it to open a page"),
    ("ClaudeBot", "Anthropic model training"),
    ("Claude-SearchBot", "Claude search"),
    ("PerplexityBot", "Perplexity search"),
    ("Google-Extended", "Google Gemini training and grounding"),
    ("Bingbot", "Bing, which feeds Copilot and ChatGPT search"),
    ("CCBot", "Common Crawl, used to train many models"),
    ("Applebot-Extended", "Apple AI features"),
]

PHONE_RE = re.compile(r"(?<!\d)(?:\+?1[\s.\-]?)?\(?([2-9]\d{2})\)?[\s.\-]?([2-9]\d{2})[\s.\-]?(\d{4})(?!\d)")
ADDR_RE = re.compile(r"\b\d{1,6}\s+(?:[NSEW]\.?\s+)?[A-Z][A-Za-z0-9.'\- ]{1,40}?\s(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Way|Court|Ct|Highway|Hwy|Parkway|Pkwy|Place|Pl|Suite|Ste)\b\.?"
                     r"(?:[,\s]+(?:Suite|Ste|Unit|#)\s?\w+)?[,\s]+[A-Z][A-Za-z.\- ]{2,30},?\s+[A-Z]{2}\s+\d{5}(?:-\d{4})?")
ABOUT_RE = re.compile(r"about|facts|who[- ]we[- ]are|our[- ]story|company|press|info", re.I)
BUSINESS_TYPES = {"organization", "localbusiness", "professionalservice", "homeandconstructionbusiness", "generalcontractor",
                  "plumber", "electrician", "roofingcontractor", "hvacbusiness", "legalservice", "attorney", "dentist",
                  "physician", "medicalbusiness", "store", "restaurant", "realestateagent", "accountingservice",
                  "financialservice", "autorepair", "healthandbeautybusiness", "automotivebusiness", "corporation",
                  "movingcompany", "locksmith", "housepainter", "lodgingbusiness", "childcare", "educationalorganization"}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.desc, self.ld, self.links, self.text = "", "", [], [], []
        self._in_title = self._in_ld = False
        self._skip = 0
        self._ldbuf = []
        self._href = None
        self._atext = []
        self.details = 0
        self.headings = []
        self._h = None
        self._hbuf = []
        self.tels = []
        self.h1, self.robots_meta, self.site_name = [], "", ""

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self._in_title = not self.title      # the first one only: icons (svg) carry their own <title>
        elif tag == "meta" and (a.get("name") or "").lower() == "description":
            self.desc = (a.get("content") or "").strip()
        elif tag == "meta" and (a.get("name") or "").lower() == "robots":
            self.robots_meta = a.get("content") or ""
        elif tag == "meta" and (a.get("property") or "").lower() == "og:site_name":
            self.site_name = (a.get("content") or "").strip()
        elif tag == "script":
            if "ld+json" in (a.get("type") or "").lower():
                self._in_ld, self._ldbuf = True, []
            else:
                self._skip += 1
        elif tag == "style":
            self._skip += 1
        elif tag == "a":
            self._href, self._atext = a.get("href"), []
            if (a.get("href") or "").lower().startswith("tel:"):
                self.tels.append(a["href"][4:])
        elif tag == "details":
            self.details += 1
        elif tag in ("h1", "h2", "h3", "h4", "summary"):
            self._h, self._hbuf = tag, []

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "script":
            if self._in_ld:
                self._in_ld = False
                self.ld.append("".join(self._ldbuf))
            elif self._skip:
                self._skip -= 1
        elif tag == "style" and self._skip:
            self._skip -= 1
        elif tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._atext).split())))
            self._href = None
        elif tag == self._h:
            self.headings.append(" ".join("".join(self._hbuf).split()))
            if tag == "h1":
                self.h1.append(self.headings[-1])
            self._h = None

    def handle_data(self, d):
        if self._in_title:
            self.title += d
        if self._in_ld:
            self._ldbuf.append(d)
            return
        if self._skip:
            return
        self.text.append(d)
        if self._href is not None:
            self._atext.append(d)
        if self._h:
            self._hbuf.append(d)


def _types(node, out):
    if isinstance(node, list):
        for n in node:
            _types(n, out)
    elif isinstance(node, dict):
        t = node.get("@type")
        for x in (t if isinstance(t, list) else [t]):
            if isinstance(x, str):
                out.append(x)
        for v in node.values():
            if isinstance(v, (list, dict)):
                _types(v, out)


def _ld_info(blocks):
    types, nodes, bad = [], [], 0
    for b in blocks:
        try:
            d = json.loads(b)
        except ValueError:
            bad += 1
            continue
        _types(d, types)
        stack = [d]
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack.extend(x)
            elif isinstance(x, dict):
                nodes.append(x)
                stack.extend(v for v in x.values() if isinstance(v, (list, dict)))
    return types, nodes, bad


def parse_robots(text):
    """Return {user-agent token (lower): [(directive, path)]}."""
    groups, cur, last_was_ua = {}, [], False
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        k, v = [s.strip() for s in line.split(":", 1)]
        k = k.lower()
        if k == "user-agent":
            if not last_was_ua:
                cur = []
            cur.append(v.lower())
            groups.setdefault(v.lower(), [])
            last_was_ua = True
        elif k in ("allow", "disallow"):
            for ua in cur:
                groups[ua].append((k, v))
            last_was_ua = False
        else:
            last_was_ua = False
    return groups


def crawler_status(groups, token):
    """'allowed', 'blocked' or 'blocked_partly' for one crawler, plus whether it was named."""
    t = token.lower()
    named = t in groups
    rules = groups.get(t) if named else groups.get("*")
    if not rules:
        return ("allowed", named)
    dis = [p for k, p in rules if k == "disallow" and p]
    alw = [p for k, p in rules if k == "allow" and p]
    if "/" in dis and not any(p == "/" for p in alw):
        return ("blocked", named)
    if dis:
        return ("blocked_partly", named)
    return ("allowed", named)


def _llms_valid(r):
    if not r or r["status"] != 200:
        return False
    b = r["body"].lstrip()
    return bool(b) and not b.lower().startswith(("<!doctype", "<html")) and "html" not in r["content_type"] \
        and b.startswith("#") and len(b) >= 40


def _origin(u):
    p = urlsplit(u)
    return "%s://%s" % (p.scheme, p.netloc)


def collect(url, fetcher=None):
    """Fetch and read the site. Returns a facts dict (no score)."""
    f = fetcher or safe_fetch.Fetcher()
    notes = []
    try:
        home = f.get(url)
    except safe_fetch.Refused as e:
        return {"error": str(e), "refused": True}
    except safe_fetch.FetchError as e:
        return {"error": "The home page could not be read: %s." % e}
    origin = _origin(home["url"])
    facts = {"url": url, "final_url": home["url"], "https": home["url"].startswith("https://"),
             "home_status": home["status"], "notes": notes}
    if home["status"] >= 400:
        notes.append("The home page answered with status %d." % home["status"])

    def side(path):
        try:
            return f.get(origin + path)
        except (safe_fetch.Refused, safe_fetch.FetchError) as e:
            notes.append("%s not read: %s" % (path, e))
            return None

    robots, llms, sm = side("/robots.txt"), side("/llms.txt"), side("/sitemap.xml")
    # robots.txt
    rtxt = robots["body"] if robots and robots["status"] == 200 and "html" not in robots["content_type"] else None
    groups = parse_robots(rtxt) if rtxt else {}
    facts["robots_present"] = rtxt is not None
    facts["crawlers"] = []
    for tok, what in AI_CRAWLERS:
        st, named = crawler_status(groups, tok)
        facts["crawlers"].append({"crawler": tok, "used_for": what, "status": st, "named_in_robots": named})
    facts["robots_sitemap_line"] = bool(rtxt and re.search(r"(?im)^\s*sitemap\s*:", rtxt))
    # llms.txt
    facts["llms_txt_present"] = bool(llms and llms["status"] == 200 and llms["body"].strip()
                                     and not llms["body"].lstrip().lower().startswith(("<!doctype", "<html")))
    facts["llms_txt_valid"] = _llms_valid(llms)
    # sitemap
    facts["sitemap_present"] = bool((sm and sm["status"] == 200 and "<" in sm["body"][:200]
                                     and ("urlset" in sm["body"][:2000] or "sitemapindex" in sm["body"][:2000]))
                                    or facts["robots_sitemap_line"])
    # page
    p = _Page()
    try:
        p.feed(home["body"])
        p.close()
    except Exception:
        notes.append("Some of the page markup could not be read.")
    title = " ".join(p.title.split())
    text = " ".join(" ".join(p.text).split())
    types, nodes, bad = _ld_info(p.ld)
    low = {t.lower() for t in types}
    facts["title"], facts["meta_description"] = title, " ".join(p.desc.split())
    facts["jsonld_blocks"], facts["jsonld_invalid_blocks"], facts["jsonld_types"] = len(p.ld), bad, sorted(set(types))
    facts["has_business_schema"] = bool(low & BUSINESS_TYPES)
    facts["has_faq_schema"] = "faqpage" in low
    phones = []
    for m in PHONE_RE.finditer(text):
        phones.append("(%s) %s-%s" % m.groups())
    for t in p.tels:
        m = PHONE_RE.search(t.replace("%20", " "))
        if m:
            phones.append("(%s) %s-%s" % m.groups())
    facts["phones_found"] = list(dict.fromkeys(phones))[:5]
    addrs = [" ".join(m.group(0).split()) for m in ADDR_RE.finditer(text)]
    for n in nodes:
        a = n.get("address")
        if isinstance(a, dict) and a.get("streetAddress"):
            addrs.append(", ".join(str(a.get(k)) for k in ("streetAddress", "addressLocality", "addressRegion", "postalCode") if a.get(k)))
    facts["addresses_found"] = list(dict.fromkeys(addrs))[:4]
    sphones = []
    for n in nodes:
        if isinstance(n.get("telephone"), str):
            mm = PHONE_RE.search(n["telephone"])
            if mm:
                sphones.append("".join(mm.groups()))
    page_digits = {re.sub(r"\D", "", x)[-10:] for x in facts["phones_found"]}
    facts["schema_phone_matches_page"] = (set(sphones) <= page_digits) if (sphones and page_digits) else None
    qs = [h for h in p.headings if h.endswith("?")]
    facts["faq_on_page"] = bool(facts["has_faq_schema"] or p.details >= 2 or len(qs) >= 2
                                or re.search(r"frequently asked questions|\bFAQs?\b", text, re.I))
    about = None
    for href, label in p.links:
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:")):
            continue
        path = urlsplit(urljoin(home["url"], href)).path
        if ABOUT_RE.search(path) or ABOUT_RE.search(label) and len(label) < 40:
            about = urljoin(home["url"], href)
            break
    facts["about_or_facts_link"] = about
    facts["same_site_links"] = sum(1 for h, _ in p.links if h and not h.startswith(("#", "mailto:", "tel:")))
    facts["text_length"] = len(text)
    facts["page_truncated"] = home["truncated"]
    if len(text) < 300:
        notes.append("The home page has very little readable text. If it loads with JavaScript, many AI crawlers will see an empty page.")
    return facts
