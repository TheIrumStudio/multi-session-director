# When splitting pays

## What a new session costs

1. **The start.** System instructions, tool definitions and project files load again. Measure
   yours: `sessiontokens.py report` prints the median first request.
2. **Catching up.** It reads the brief, the notes and the code the first session already knew.
3. **What was never written down.** Rejected options, odd constraints, why a line looks strange.
   This does not appear in any token count until the work is redone.
4. **Attention.** Each session asks its own questions and needs its own review.

## What it saves

Each request sends the whole conversation again, so a long session re-reads a lot. Two short
ones re-read less. Both effects are simple sums:

```
python3 scripts/sessiontokens.py split --start 70000 --growth 1500 --requests 30  --parts 3 --reread 15000
python3 scripts/sessiontokens.py split --start 70000 --growth 1500 --requests 200 --parts 4 --reread 15000
```

With those made-up inputs, splitting costs 44% more for the 30-request job and 36% less for the
200-request job, weighted by the default cache prices. The second gain is gone after about 97
extra requests spent re-learning or redoing. This is an **estimate**: take `--start` from your
own report, and `--growth` as (largest request - first request) / requests.

The sum ignores that hosts summarise long conversations by themselves, which removes part of
the gain from splitting, and that a summary can lose detail, which removes part of the gain
from not splitting.

## The rule that held up

Fine splitting was tried first: one output per session, hand over when the context is about
40% full, close a session that waits for an answer. Re-reading went down. But sessions opened
to build something closed after settling a few questions, and the next one started cold. The
rule was replaced with **one feature, one session**: from the open questions to the finished
change, letting the host summarise when needed. Splitting stayed for work with its own outcome.

So treat the arithmetic as a veto, not as a reason. If it says splitting costs more, do not
split. If it says splitting saves, split only where the outcome is separate too.

## A worked decision

"Add a settings screen, translate it into five languages, and find out why the build is slow."

- Settings screen: this session. Its open questions and its code belong together.
- Translation: depends on the final texts. Same session afterwards, as a cheap helper agent,
  because the strings are the only input it needs.
- Slow build: shares no files and no knowledge. A separate session, or a helper if only the
  answer is wanted.

## Parallel work

Run two sessions at once only if neither needs the other's result, their `Owns` lists do not
overlap (`notecheck.py brief a.md b.md` compares them), and they do not need the same single
resource. Shared generated files (lock files, project files, string tables) count as overlap:
give them to one session, and let the others list the change they need in their handoff.
