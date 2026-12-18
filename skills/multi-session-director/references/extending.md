# Extending

Everything project-specific is in `.director/config.json`. Check it with
`python3 scripts/director_config.py --check`; print the effective values without `--check`.
Unknown keys are errors, so a typing mistake does not pass unnoticed. Keys starting with `_` are
comments. `tiers` and `notes` add to the defaults; every other key replaces its default.

## A resource

```json
{"resources": {"port": {"slots": ["4001", "4002"], "scope": "machine"}}}
```

`reslock.py run port --owner api -- ./serve.sh --port {slot}` works at once. See
[locks.md](locks.md) for the other keys.

## A tier, and model names

```json
{"tiers": {"decide": {"use_for": "open decisions", "model": "<your host's large model>"},
           "translate": {"use_for": "strings with a fixed glossary", "model": "<a small one>"}}}
```

Model names belong here and nowhere else, so that a new model means one edit.

## A note type

```json
{"notes": {"review": {"max_words": 300, "fields": ["Verdict"],
                      "sections": {"Findings": ["Findings"], "Not checked": ["Not checked"]}}}}
```

Then `notecheck.py review notes/reviews/*.md` checks the title, fields, sections, length and
leftover placeholders.

## Translated headings

Each section lists the titles it accepts. Redefining `brief` or `handoff` replaces that whole
entry, so copy the default from `director_config.py` and add to it:

```json
{"notes": {"brief": {"max_words": 400, "fields": ["Tier"], "sections": {
  "Goal": ["Goal", "Ziel"], "Read first": ["Read first", "Zuerst lesen"], "Owns": ["Owns", "Dateien"],
  "Done when": ["Done when", "Fertig wenn"], "Decided": ["Decided", "Entschieden"]}}}}
```

The "Key: value" names at the top stay in English.

## Statuses

`statuses` maps each word to the number of evidence cells it needs (0 to 3, in the order of the
evidence table). `archive_statuses` lists those that allow closing a session.

## Prices

```json
{"prices": [{"match": "small", "input": 1, "cache_read": 0.1, "cache_write": 1.25, "output": 5}]}
```

Per million tokens, from your provider's page. The first entry whose `match` is part of the
model name applies. One `cache_write` price covers all cache durations; use the one you pay.

## Logs of another host

In `sessiontokens.py`, add a function beside `codex_requests(root, since)` that yields one
dictionary per request with the same keys, then call it in `collect()`. Two things are easy to
get wrong: a response that is logged more than once, and an input count that already includes
the cached part. Add a small made-up log to the tests for both.
