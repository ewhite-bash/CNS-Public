"""generate_fixes: build llms.txt, JSON-LD, FAQ starters and an AI info page outline. Never invents facts."""
import json
from urllib.parse import urlsplit

from . import checker


def _ph(what):
    return "[ADD: %s]" % what


def generate(url, business_name, facts=None, **o):
    facts = facts or {}
    name = (business_name or "").strip() or _ph("business name")
    site = url if "://" in url else "https://" + url
    site = site.rstrip("/") + "/"
    desc = (o.get("description") or "").strip() or facts.get("meta_description") or ""
    phone = (o.get("phone") or "").strip()
    addr = (o.get("address") or "").strip()
    found = []
    if not phone and facts.get("phones_found"):
        phone = facts["phones_found"][0]
        found.append("phone (%s)" % phone)
    if not addr and facts.get("addresses_found"):
        addr = facts["addresses_found"][0]
        found.append("address (%s)" % addr)
    email, hours = (o.get("email") or "").strip(), (o.get("hours") or "").strip()
    city, btype = (o.get("city") or "").strip(), (o.get("business_type") or "").strip()
    services = [s.strip() for s in (o.get("services") or []) if isinstance(s, str) and s.strip()][:12]
    same_as = [s.strip() for s in (o.get("same_as") or []) if isinstance(s, str) and s.strip().startswith(("http://", "https://"))][:10]
    area = (o.get("service_area") or "").strip()
    D = desc or _ph("one or two plain sentences: what you do, for whom, and where")
    P, A = phone or _ph("phone number"), addr or _ph("street address, city, state, ZIP")
    E_, H = email or _ph("email address"), hours or _ph("opening hours")

    # llms.txt
    lines = ["# " + name, "", "> " + D, ""]
    lines += ["## About", "- Business type: " + (btype or _ph("for example, plumbing contractor")),
              "- Location: " + (city or A), "- Service area: " + (area or _ph("cities or regions you serve")),
              "- Phone: " + P, "- Email: " + E_, "- Hours: " + H, ""]
    lines.append("## Services")
    lines += ["- " + s for s in services] or ["- " + _ph("service one, with one plain sentence"), "- " + _ph("service two")]
    lines += ["", "## Key pages", "- [Home](%s): what we do" % site,
              "- [About](%sabout): " % site + _ph("confirm this page exists"),
              "- [Contact](%scontact): " % site + _ph("confirm this page exists"),
              "- [FAQ](%sfaq): " % site + _ph("confirm this page exists")]
    llms = "\n".join(lines) + "\n"

    # JSON-LD
    use_local = bool(addr or phone or btype or city)
    ld = {"@context": "https://schema.org", "@type": "LocalBusiness" if use_local else "Organization",
          "name": name, "url": site, "description": D}
    if use_local:
        ld["telephone"] = P
        ld["email"] = E_
        ld["address"] = {"@type": "PostalAddress", "streetAddress": _ph("street"), "addressLocality": _ph("city"),
                         "addressRegion": _ph("state"), "postalCode": _ph("ZIP"), "addressCountry": "US"}
        ld["openingHours"] = H
        ld["areaServed"] = area or _ph("cities or regions you serve")
    if services:
        ld["knowsAbout"] = services
    ld["sameAs"] = same_as or [_ph("link to your Google Business Profile, LinkedIn or Facebook page")]
    jsonld = '<script type="application/ld+json">\n%s\n</script>' % json.dumps(ld, indent=2)

    # FAQ starters
    svc = ", ".join(services) if services else _ph("your services")
    where = area or city or _ph("where you work")
    faq = [
        ("What does %s do?" % name, "%s %s" % (desc or _ph("one plain sentence about what you do"), "We offer: " + svc + ".")),
        ("Where does %s work?" % name, "We serve %s." % where),
        ("How do I contact %s?" % name, "Call %s or email %s. Hours: %s." % (P, E_, H)),
        ("How do I get a quote or book %s?" % name, _ph("your real steps, for example: call, describe the job, get a written quote within one business day")),
        ("Why choose %s?" % name, _ph("two or three true facts: years in business, licenses, insurance, guarantees")),
    ]
    faq_ld = {"@context": "https://schema.org", "@type": "FAQPage",
              "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}
    outline = [
        "# About " + name,
        "1. One-paragraph summary: " + (desc or _ph("what you do, for whom, where")),
        "2. Facts table: legal name, year started " + _ph("year") + ", owner or lead " + _ph("name") + ", licenses " + _ph("license numbers") + ", insurance " + _ph("yes or no, carrier optional"),
        "3. Services: one short paragraph each" + ((" (" + svc + ")") if services else ""),
        "4. Service area: " + where,
        "5. Contact block, same wording as your Google Business Profile: " + name + ", " + A + ", " + P,
        "6. Proof you can document: " + _ph("reviews count and source, projects completed, certifications"),
        "7. FAQ block (use the five answers above) with FAQPage schema",
        "8. Links to your profiles: " + (", ".join(same_as) or _ph("Google Business Profile, LinkedIn, Facebook")),
    ]
    return {
        "ok": True,
        "notes": ["Every [ADD: ...] marker is a fact only you can supply. Replace each one before you publish. Nothing here was guessed."]
                 + (["Taken from your site, please confirm: " + "; ".join(found) + "."] if found else []),
        "llms_txt": {"save_as": site + "llms.txt", "content": llms},
        "json_ld": {"place_in": "the <head> of your home page", "code": jsonld},
        "faq_starters": [{"question": q, "answer": a} for q, a in faq],
        "faq_json_ld": '<script type="application/ld+json">\n%s\n</script>' % json.dumps(faq_ld, indent=2),
        "ai_info_page_outline": "\n".join(outline),
        "next_step": "Want this done for you? Use get_aeo_offer.",
    }
