# ADR-026 — The retry runs from 2026-11-13 use Claude Haiku 5.5 on donated credits

- **Status:** Accepted
- **Date:** 2026-11-13
- **Deciders:** Aditya Patil
- **Affects:** ADR-009, ADR-019, ADR-022, D-01, `src/verikg/common/providers/claude.py`,
  `src/verikg/extract/agent.py`, `src/verikg/retry/`, test touch 2

## Context

ADR-022 pinned Groq `openai/gpt-oss-120b` on the free tier. The dev arms and
test touch 1 ran on it.

Groq's free tier allows 200K tokens per day per account. A full retry arm on
dev uses most of that. The remaining runs (the dev arms with the fine-tuned
detector, B0, and test touch 2) would take several more days.

The project has donated Claude API credits. They are approved for three
models only (see ADR-025): `claude-opus-4-6`, `claude-sonnet-5`,
`claude-haiku-5-5`. **The credits end on 2026-11-15.**

## Decision

The remaining runs use **Claude Haiku 5.5** (`claude-haiku-5-5`), the cheapest
approved model:

```
llm.provider=anthropic llm.model_id=claude-haiku-5-5
llm.calls_per_minute=null llm.calls_per_day=null
```

- **One model per run (D-01) still holds.** Every arm, B0, and test touch 2
  are rerun on Claude. No Claude number is compared with a gpt-oss number.
  The gpt-oss results stay as they are, as a separate set.
- **Test touch 2 is a cross-model replication.** It is not a second look at
  the gpt-oss system.
- **All Claude calls must finish by 2026-11-15.** Every answer is saved in the
  response cache, so scoring and re-scoring after that date cost nothing.

### What changes in the adapter

1. **No sampling settings are sent.** Haiku 5.5 rejects any `temperature` other
   than the default. `temperature` stays in the request, so it is still part of
   the cache key, but Claude samples at its own default. That includes the
   random arm's `resample_temperature` of 0.7.
2. **`seed` is a cache-key field only.** The Claude API has no seed. The retry
   loop gives each resample a different seed so it is a new call, not a cache
   hit. The adapter does not send the seed. A resample is ordinary sampling.
3. **A refusal is a recorded answer, not a crash.** Claude can refuse a request
   on safety grounds. Some biomedical text can trigger this. The answer comes
   back with empty text and `finish_reason="refusal:<category>"`. It is cached
   and its tokens are counted.
   - On attempt 0, the passage gives no triples. It is counted as `n_refused`
     (B0) or `n_refused_attempt0` (retry arms). No format repair is sent.
   - On a retry, the chain ends with the new termination `refused`.
4. **A `max_tokens` cut is malformed.** It is never parsed, even if the cut
   text happens to be valid JSON. It goes to the shared format-repair path,
   the same as a cut-off gpt-oss answer.

## Consequences

- (+) The runs finish in hours, not days. Haiku 5.5 is cheap. The 50-passage
  smoke run used 255 calls and about $0.10 (about 1.8K input and 0.4K output
  tokens per call, at $0.10 / $0.50 per million tokens).
- (+) Two models give two independent results. If the targeted arm helps on
  both, the claim is stronger than one model alone.
- (−) **This breaks ADR-019's ₹0 rule** for these runs. The credits are donated,
  so the project still pays nothing, but a reader without credits cannot
  rerun the calls. They can replay the published cache.
- (−) **Temperature 0 is gone.** ADR-009 needs temperature 0 for the cache to
  be sound. On Claude, the cache is the only thing that makes a run
  repeatable. A run without the cache gives different answers.
- (−) Refused passages give no triples. That lowers recall. The refusal counts
  are reported with every result so a reader can see how much.
- (−) After 2026-11-15, no new Claude calls are possible. A bug found later can
  only be fixed in scoring, not in extraction.

**Revisit if:** the refusal rate on dev goes above 5% of passages, or the
credits are extended.

## Amendment 1 (2026-11-13): Claude Sonnet 5.5 as a second Claude model

- **What:** `claude-sonnet-5-5` is added to the approved list in the adapter.
  The project lead confirmed it is covered by the credits.
- **Why:** About $91 of credits were left after the Haiku runs, which cost about
  $1. A stronger model on the same configs shows whether the result holds
  across model size, not only across vendors.
- **Haiku stays the main Claude model.** Sonnet 5.5 runs are a separate set.
  D-01 still holds: every arm in one comparison uses one model. No Sonnet number
  is compared with a Haiku number in the same table row.
- **Same settings as Haiku**, so the two sets differ only in the model:
  `thinking_level=low`, the same prompts, the same `max_tokens` unless a
  truncation rate above 1% forces a change (record it here if it does).
- **Live calls only.** The Message Batches API is not used. The one large batch
  (2026-11-11) was cancelled, and a 30-request batch took 45 minutes, which is
  too slow for the 2026-11-15 deadline.
- **Adapter change:** Sonnet 5.5 rejects `thinking: {"type": "disabled"}`.
  `thinking_level=minimal` sends `{"type": "between_tools"}` for this model.
- **Price:** $2 / $10 per million input / output tokens, 20× Haiku.

### Measured refusals (2026-11-13)

Counted per passage, on the first extraction call.

| Run | Prompt | Split | Refused | Malformed |
|---|---|---|---|---|
| B0 and the three retry arms | `extract.v2` | dev | 0 of 100 | 0 |
| B0-entities | `extract.v3` | train smoke | 1 of 50 | 0 |
| B0-entities | `extract.v3` | dev | 0 of 100 | 0 |
| B0-entities-glean, second pass | `glean.v1` | train smoke | 0 of 49 | 0 |
| B0-entities-glean, second pass | `glean.v1` | dev | 0 of 100 | 0 |

No retry chain ended with `refused` on dev. The dev rate is 0%, well under the
5% line above.

## Alternatives considered

| Option | Why not (yet) |
|---|---|
| Stay on Groq gpt-oss-120b | 200K tokens a day. The remaining runs would not finish in time |
| Claude Sonnet 5 or Opus 4.6 | Approved, but more expensive. Haiku is enough for extraction, and the credits must also cover test touch 2 |
| Mix Claude and gpt-oss in one comparison | Breaks D-01 (one model per run) |
| Send refusals to another model | Haiku 5.5 has no server-side fallback, and a second model breaks D-01 |
| Run the arms on Kaggle | The runs wait on the API, not on a GPU. The detector is small and runs on the local 6 GB GPU. Kaggle would add uploads, a secret, and session limits for no speed gain |
