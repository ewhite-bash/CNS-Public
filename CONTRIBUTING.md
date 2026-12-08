# Contributing

- Python 3 standard library only. No network calls in tool code.
- Instructions and knowledge files must stay byte-identical in every output; tests enforce it.
- Platform facts live in `mover/platforms.py` with a checked date and a source URL. If a fact is not verified, mark it "unknown".
- Run `python3 -m unittest discover -s tests -v` and `python3 scripts/release_check.py` before opening a pull request.
