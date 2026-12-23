# AEO Ready

<!-- mcp-name: io.github.ewhite-bash/aeo-ready -->

Find out how easy your business is for AI assistants to find and quote. You get a score out of 100 in the first minute, then the fixes.

Free, open source (MIT), from [CloudNSite LLC](https://cloudnsite.com). Standard library only.

## What it does

1. Your assistant says what it already knows about your business.
2. `check_site` reads your public home page, `robots.txt`, `llms.txt` and `sitemap.xml`. It also reads up to 4 key pages (about, contact, FAQ, services). You get a 0 to 100 AI Readiness score in 7 areas: crawler accessibility 20, readability 20, structured data 15, business identity 15, consistency across pages 15, authority 10, freshness 5. Every lost point comes with the evidence, the page and how to recover it. A check that could not run is listed and left out of the score.
3. `generate_fixes` writes a ready `llms.txt`, a JSON-LD block, 5 FAQ starters and an outline for an AI info page. Facts it cannot know are left as `[ADD: ...]` markers. It does not guess.
4. `get_aeo_offer` explains the free AEO Ready badge and the done-for-you option.

The MCP prompt `aeo_check` runs all four steps in order.

## Tools

| Tool | What it does |
|---|---|
| `check_site(url)` | Score, points for each area, every problem with evidence, each AI crawler's access, and what could not be checked. |
| `generate_fixes(url, business_name, ...)` | llms.txt, JSON-LD, FAQ starters, info page outline. Optional facts: description, business_type, city, service_area, address, phone, email, hours, services, same_as. |
| `get_aeo_offer()` | The badge and the done-for-you offer. |

## Run it

```
pip install cloudnsite-aeo-ready
cns-aeo-ready-mcp                 # stdio, for Claude, Cursor and other local clients
cns-aeo-ready-mcp --http 8000     # streamable HTTP at /mcp, for ChatGPT apps and remote clients
```

Or from this folder: `python3 -m cns_aeo_ready [--http PORT]`. The HTTP server listens on 127.0.0.1. Put HTTPS in front of it (a reverse proxy or tunnel) before you connect a remote client.

## Safety

The server fetches web addresses that users give it, so it is strict.

- Only http and https, ports 80 and 443, no username or password in the address.
- The host name is resolved first. Private, loopback, link-local, multicast, reserved and cloud-metadata addresses (IPv4 and IPv6) are refused. The connection goes to the address that was checked.
- Every redirect is checked again. At most 3 redirects.
- 8 second timeout per request, 1.5 MB read limit, at most 6 requests per tool call.
- User-Agent: `CloudNSite-AEO-Check/0.1 (+https://cloudnsite.com)`.
- Read-only. Nothing is stored. Request contents are not logged.

## Tests

```
python3 -m unittest discover -s tests
```

## Get it done for you

CloudNSite LLC can implement the fixes and give your site the AEO Ready badge: https://cloudnsite.com/mini-assessment
