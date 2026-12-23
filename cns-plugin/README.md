# cns_plugin

One email-gated, lead-capturing MCP server for CloudNSite. Standard library only.

Run: `CNS_PLUGIN_HMAC_KEYS=k1:<secret> CNS_PLUGIN_SALT=<salt> python3 -m cns_plugin.server --http 8787 --config config.json`
Reports: `python3 -m cns_plugin.server --config config.json rollup` and `... leads` (CSV).
Test: `python3 -m unittest discover -s tests`

Env: CNS_PLUGIN_HMAC_KEYS (kid:secret,kid2:secret2; the first signs), CNS_PLUGIN_SALT, optional CNS_PLUGIN_PUBLIC_BASE_URL, CNS_PLUGIN_REPO_ROOT.
Config keys: see cns_plugin/config.py DEFAULTS. Pluggable: App(send_code=..., on_new_lead=...).
