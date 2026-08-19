# Open Decisions — Aditya's board

**What this file is.** A list of choices that are **not made yet**.

**What it is not.** It is not a history. `docs/adr/` and Master Guide §5 hold the
choices that are already settled. This file holds the ones still waiting.

**How the two connect.**

```
DECISIONS.md  (open, shrinks)  ──decide──▶  ADR  (settled, grows forever)
```

When you decide something here, delete the entry and write an ADR. If the choice
was small, a config commit is enough — no ADR needed.

**Who this is for.** Aditya Patil — extraction agent, prompt suite, retry
controller, cache, cost meter (`FR-2`, `FR-6`, ADR-009, ADR-010).

It also lists choices owned by **other people that block your work**. You cannot
decide those. But you must chase them, so they are on your board.

**How to use it.** Read Part 1 every Friday (§6.9 slot). It is one screen. Open a
Part 2 page only when that decision comes due.

---

## Where you are

| | |
|---|---|
| Today | 2026-08-18 |
| Project week | **Week 2 of 26** |
| Phase | P0 — Foundation |
| Next gate | **M0**, end of Week 2 (2026-08-23) |
| Code written | None. `src/verikg/` is empty stubs. |

**Two facts that shape this whole board:**

1. **API budget is ₹0.** You have free tiers only — NVIDIA NIM, OpenRouter,
   Gemini. Your limit is **calls per day**, not money.
2. **Your laptop has 6 GB VRAM and 16 GB RAM.** Enough to fine-tune a base-size
   encoder. Not enough to serve a big model and run the pipeline at once.

---

# Part 1 — The board

Read this every Friday. Nothing else.

**Reversibility** means: how bad is it to change your mind later?
`Easy` = change it any time. `Medium` = costs you a re-run. `Hard` = throws away
work you already paid for.

## Your decisions

| ID | The choice | Decide by | Blocks | Reverse | Page | State |
|---|---|---|---|---|---|---|
| D-01 | Which LLM, and which exact version string | Wk 3 · Aug 30 | everything | **Hard** | [↓](#d-01) | OPEN |
| D-02 | What "cost" means when you have no money | Wk 3 · Aug 30 | O5, the paper | Easy | [↓](#d-02) | OPEN |
| D-03 | What goes inside the cache key | Wk 2 · **Aug 23** | every run | **Hard** | [↓](#d-03) | OPEN |
| D-04 | How a run survives daily rate limits | Wk 3 · Aug 30 | every big run | Medium | [↓](#d-04) | OPEN |
| D-05 | Span fuzzy-match floor (how close is close enough) | Wk 4 · Sep 6 | ADR-002 | Easy | — | OPEN |
| D-06 | Forced JSON output, or free text plus a repair step | Wk 3 · Aug 30 | FR-2.2 | Medium | [↓](#d-06) | OPEN |
| D-07 | Few-shot examples in the extract prompt | Wk 4 · Sep 6 | FR-2 quality | Easy | — | OPEN |
| D-08 | How much the retry prompt tells the model | Wk 11 · Oct 25 | **the contribution** | Medium | [↓](#d-08) | OPEN |
| D-09 | Retry budget `k`, and a different `k` per reason | Wk 12 · Nov 1 | O4, O5 | Easy | [↓](#d-09) | OPEN |
| D-10 | What counts as "the retry changed nothing" | Wk 11 · Oct 25 | termination | Easy | — | OPEN |
| D-11 | What counts as "we have seen this state before" | Wk 11 · Oct 25 | termination | Easy | — | OPEN |
| D-12 | Throw away or send to a human when `k` runs out | Wk 12 · Nov 1 | FR-6.4 | Easy | — | OPEN |
| D-13 | How often a run saves its progress | Wk 4 · Sep 6 | NFR-3 | Medium | — | OPEN |
| D-14 | How to measure run-to-run variance | Wk 15 · Nov 22 | §7.4 | Easy | — | OPEN |
| D-15 | Which local model for offline code testing | Wk 3 · Aug 30 | your dev speed | Easy | — | OPEN |

## Blocked on other people

You cannot decide these. Chase them.

| ID | The choice | Owner | Needed by | What stops without it | State |
|---|---|---|---|---|---|
| B-01 | The final list of failure reason codes (max 8) | Priyansh **+ you** | Wk 10 · Oct 18 | **Every retry prompt you write** | [↓](#b-01) |
| B-02 | What detail the verifier sends with each failure | Priyansh | Wk 10 · Oct 18 | Retry prompts get vague | OPEN |
| B-03 | Detector ready; what its score means; ABSTAIN band | Prathmesh | Wk 8 (NLI) · Wk 12 (trained) | The loop cannot run | OPEN |
| B-04 | Gold labels ready (≥500 on dev) | Sakshant | Wk 9 · Oct 11 | No metric works | OPEN |
| B-05 | Splits frozen by `doc_id` | Sakshant | Wk 5 · Sep 13 | You cannot tune anything | OPEN |
| B-06 | 50-passage smoke corpus delivered | Sakshant | Wk 2 · **Aug 23** | **You cannot start at all** | OPEN |
| B-07 | Where the response cache lives on disk | Sanket | Wk 3 · Aug 30 | Cache fills your laptop | OPEN |

## Due in the next two weeks

If you only act on five things, act on these.

1. **B-06** — chase Sakshant for the 50 passages. You are blocked without them.
2. **D-03** — cache key. Get it wrong now and you throw the cache away later.
3. **D-01** — pick the model and pin the version.
4. **D-06** — decide how the model returns JSON.
5. **D-02** — settle the cost unit before you write the meter.

---

# Part 2 — The eight big ones

<a name="d-01"></a>
## D-01 — Which LLM, and which exact version

**Decide by:** Week 3, 2026-08-30 · **Reverse:** Hard · **Owner:** you

### Why now

Every cached response is filed under the model name (ADR-009). Change the model
in Week 8 and **the whole cache becomes useless**. You re-spend every call you
already made — and on a free tier you cannot just buy them back. You wait days.

Also `FR-3.1` says every run must record the model version. "Gemini" is not a
version. `gemini-2.5-flash-001` is.

### Your options

| | Free API (Gemini / NVIDIA NIM / OpenRouter) | Local model on your 6 GB GPU |
|---|---|---|
| Extraction quality | Good | Weaker |
| Cost | Free, but capped per day | Free, no cap |
| Speed | Fast per call, limited per day | Slow, unlimited |
| Reproducible in 2 years | Only if you keep the cache | Yes, fully |
| Risk | Free tier changes its terms | None |

### What I recommend

**Use a free hosted API for every number in the paper. Use the local model only
to test that your code runs.**

Pick a **Gemini Flash-class model on AI Studio** as your first choice. Reason: it
supports forced JSON output natively, which solves D-06 for free. Keep NVIDIA NIM
as your second choice if Gemini's daily cap becomes the bottleneck.

**Pin the exact string** the API gives you. Write it into `configs/base.yaml`.
Never write just the family name.

### Do this

- [ ] Make an account on all three. Note today's real daily limit for each.
- [ ] Send one call to each. Record the exact model string returned.
- [ ] Put the winner in `configs/base.yaml` as `model_id`.
- [ ] Write **ADR-019** — it amends ADR-001, because ADR-001 assumed a paid API.

### Signs you chose wrong

- Smoke set parse rate drops below 95% → `FR-2` acceptance fails. Switch.
- You hit the daily cap before finishing 500 dev passages in one day. Switch or
  add a second provider (see D-04).

### One rule you must not break

**One run = one model.** Never let half a run come from Gemini and half from
NVIDIA. If you do, your numbers mean nothing and you will not notice.

---

<a name="d-02"></a>
## D-02 — What "cost" means when you have no money

**Decide by:** Week 3, 2026-08-30 · **Reverse:** Easy · **Owner:** you

### Why now

Objective **O5** promises practitioners a "cost per recovered triple". The base
paper reports cost. You have ₹0. So right now that number does not exist, and O5
cannot be answered.

You must fix the unit before you build the cost meter (ADR-010), not after.

### Your options

| Unit | Good | Bad |
|---|---|---|
| Rupees / dollars | What the base paper used | You spend zero. The number is always 0. Useless. |
| **Tokens** | You really do spend these. Anyone can verify. Price-independent. | Reader must convert to money themselves. |
| API calls | Simplest to count | Hides that a retry prompt is longer than the first |
| Wall-clock time | Feels concrete | Depends on your wifi. Not comparable to anyone. |

### What I recommend

**Report tokens as the real unit. Add a shadow price next to it.**

Meter every call: input tokens, output tokens, call count. That is what you
actually spend.

Then, in the paper, also show what those tokens **would have cost** at the pinned
model's public list price. Call it clearly a shadow price, not a bill.

You get both: an honest measured number, and a rupee figure a practitioner can
use.

### Why this is better, not worse

Tokens are more reproducible than money. Prices change every few months; token
counts do not. A reader in 2028 can check your token numbers. They cannot check
your 2026 invoice.

Say this in the paper in one sentence. It reads as rigour, not as an excuse.

### Do this

- [ ] Cost meter records `input_tokens`, `output_tokens`, `n_calls` per run.
- [ ] `results.json` carries all three plus `shadow_usd` and the price you used.
- [ ] Update `EXPERIMENTS.md` — the `cost` column becomes `tokens / shadow $`.
- [ ] Tell Sakshant, because §7.2 and the results tables change.

### Signs you chose wrong

A reviewer asks "what did this actually cost you?" and you have no answer. As
long as you report both numbers, you do.

---

<a name="d-03"></a>
## D-03 — What goes inside the cache key

**Decide by:** Week 2, **2026-08-23** · **Reverse:** Hard · **Owner:** you

### Why now

This is the earliest hard-to-reverse choice on your board. Fix it before you
cache your first call. Changing it later throws away everything cached so far.

ADR-009 says: key on `sha256(model_id + prompt_text + params)`. That is the
right shape. What it does **not** say is what counts as "params" — and that gap
is where the bug lives.

### The trap

If you leave something out of the key, two different requests collide. You get a
cache hit for a call you never made. **Nothing crashes.** Your results are just
quietly wrong.

If you put too much in, you get fewer hits and burn more free calls. That is
annoying but safe.

**So when in doubt, put it in.** A missing field is a silent wrong answer. An
extra field is a slower run.

### What I recommend

Hash all of this:

```
model_id          exact version string, from D-01
prompt_text       the FULL final text sent, after variables are filled in
temperature
max_tokens
top_p
response_format   JSON schema mode on/off, and the schema itself (see D-06)
system_prompt     if you send one separately
provider          "gemini" / "nvidia" / "openrouter"
cache_version     an integer you bump by hand to force a full refresh
```

Two notes on that list:

- **`prompt_text` is the final text.** Not the template. The passage is already
  inside it, so you do not add `passage_id` separately.
- **`provider` matters** even if the model name looks the same. The same model
  served by two providers can answer differently.
- **`cache_version`** is your escape hatch. If you ever must invalidate
  everything, bump it from 1 to 2. One line, no deleting files.

### Do this

- [ ] Write `src/verikg/common/cache.py` with the key above.
- [ ] Unit test: change any one field → key changes. Change nothing → key same.
- [ ] Store the key **and the full request** on disk, so you can always audit a
      hit.

### Signs you chose wrong

Your cache hit rate is suspiciously near 100% on runs that should differ. Stop
and audit — you probably left a field out.

---

<a name="d-04"></a>
## D-04 — How a run survives daily rate limits

**Decide by:** Week 3, 2026-08-30 · **Reverse:** Medium · **Owner:** you

### Why now

`NFR-1` says 500 passages per hour. **On a free tier this is not possible.** The
number is wrong as written and needs replacing before anyone plans a schedule
around it.

### The real numbers

Your total work, roughly:

| | |
|---|---|
| Passages across all splits | 2,050 |
| Estimated unique LLM calls, whole project | **10,000–12,000** |
| Free calls per day, all providers together | 500–1,000 *(check yours)* |
| **Days of actual running** | **~12–20** |

You have about 20 weeks left. **Volume is not your problem.**

Your problem is this: **one full `test` run takes 2 to 4 days.** You cannot do it
in an evening.

### What I recommend

Three changes.

**1. Rewrite NFR-1.** New wording:

> Throughput is measured, not promised. A run declares a rate-limit budget
> (calls/minute and calls/day). The runner respects it and reports achieved
> passages/hour. Multi-day runs are normal and expected.

**2. Runs must resume.** This makes `NFR-3` load-bearing, not nice-to-have. A run
that spans three days *will* be interrupted — your laptop sleeps, the cap resets,
wifi drops. It must continue, not restart. See D-13.

**3. Plan runs backwards from gates.** A 3-day run needs to start 5 days before
you need it. Put it on a calendar.

### On using all three providers at once

Tempting — it multiplies your daily cap. But it breaks D-01's one rule.

Safe split:

| Path | Providers |
|---|---|
| Producing paper numbers | **One provider. One model. Always.** |
| Debugging, smoke tests, prompt drafts | Any of them, mix freely |

If you ever must route across providers on an experimental path, record
`provider` and `model_id` on **every single call**, and report the mix. Do not
average across them silently.

### Signs you chose wrong

You miss a gate because a run did not finish. That is the only failure mode here,
and it is fully preventable by starting earlier.

---

<a name="d-06"></a>
## D-06 — Forced JSON, or free text plus a repair step

**Decide by:** Week 3, 2026-08-30 · **Reverse:** Medium · **Owner:** you

### Why now

`FR-2.2` says malformed output triggers a bounded repair, then a logged hard
failure. `MALFORMED` is one of your eight reason codes (Appendix C) and it is
marked **high** retry-worthy.

But how often `MALFORMED` fires depends entirely on this choice. And that changes
your reason-code distribution, which is **Figure 5 in the paper**.

### Your options

| | Forced JSON schema mode | Free text + parse + repair prompt |
|---|---|---|
| Malformed rate | Near zero | A few percent |
| Works on every provider | No — support varies | Yes, always |
| Extra calls burned on repair | None | Some, and they cost you daily quota |
| `MALFORMED` code | Almost never fires | Fires normally |
| Matches the base papers | Less | More |

### What I recommend

**Use forced JSON schema mode. Keep the repair path built but rarely used.**

Reasons:

1. You are on a free tier. Repair calls burn quota you cannot buy back.
2. It removes a whole error class you did not want to study anyway. Your paper is
   about *hallucination*, not about *bad brackets*.
3. It is a strong reason to prefer Gemini in D-01 — the two decisions support
   each other.

**But do this too:** run one small comparison on the smoke set — forced JSON vs
free text — and record the malformed rate for both. One paragraph in the paper.
It shows you knew the choice was there and did not just take the easy road.

### Be honest about the consequence

If `MALFORMED` almost never fires, say so plainly. Do not hide it. Write:

> With schema-constrained decoding the `MALFORMED` rate was under X%. We report
> the remaining seven reason codes.

A reviewer respects that. A reviewer does not respect a reason code that
mysteriously has zero counts and no explanation.

### Do this

- [ ] Check which of your three providers supports schema mode today.
- [ ] Put the JSON schema in `prompts/` — it is part of the prompt, not code.
- [ ] Remember the schema is inside the cache key (D-03).
- [ ] Build the repair path anyway. You need it for whatever falls through.

---

<a name="d-08"></a>
## D-08 — How much the retry prompt tells the model

**Decide by:** Week 11, 2026-10-25 · **Reverse:** Medium · **Owner:** you

### Why this is the most important entry on the board

This is the contribution. The whole paper says: *a targeted retry beats a generic
retry.* This decision is **what "targeted" means.**

If you pick too little context, `A4` will not beat `A4-random`, and Gate M4 fails
in Week 14. If you pick too much, a reviewer asks whether you just gave the model
the answer.

### Your options

| Level | The retry prompt contains | Risk |
|---|---|---|
| L1 | The reason code only. "This failed: `RANGE_VIOLATION`." | Too thin. May not beat random. |
| L2 | Reason + the exact violated constraint in plain words | Balanced |
| L3 | L2 + an example of a triple that would pass | Strong — but is it leaking the answer? |

### What I recommend

**Ship L2 as the default. Run all three as an ablation.**

L2 is defensible: the constraint comes from the **T-Box**, which ADR-007 says is
allowed inside the loop. You are not showing the model the gold answer. You are
showing it the schema rule it broke — the same thing a compiler error does.

L3 needs care. If the example is generated **from the T-Box** it is fine. If it
is drawn from gold triples, it is leakage and ADR-007 is violated. Be explicit
about which, in the paper and in the code.

### Turn this into a result, not just a config

This is Tier-1 improvement #2 in §10. Do not just pick one and move on. Running
L1 / L2 / L3 is cheap once the loop exists, and it answers the question a
reviewer will definitely ask: **why does targeting work?**

That is a table in your paper. Own it — it is in your lane.

### The escape hatch you must not forget

Appendix D says it, and it matters more than it sounds:

> Every retry prompt must let the model answer **"no valid triple exists here."**

Without that option, the model will invent something to satisfy you. Then you
have not built a hallucination fixer. You have built a hallucination generator.

### Signs you chose wrong

At Gate M4 (Week 14), `A4` does not beat `A4-random` on dev recall. Before you
descope, check this decision first — thin retry prompts are the most likely
cause, and the cheapest to fix.

---

<a name="d-09"></a>
## D-09 — Retry budget `k`, and a different `k` per reason

**Decide by:** Week 12, 2026-11-01 · **Reverse:** Easy · **Owner:** you

### Why now

ADR-006 sets `k = 3` as a default. That default was a guess. Week 12 is when you
have real data to replace the guess with a measurement.

### The simple part

Keep `k = 3` as the headline default. Sweep `k ∈ {0,1,2,3,4,5}` on `test` for the
efficiency curve (objective O4, Figure 3).

Note that `k = 0` must produce output **bit-identical** to verify-and-discard.
That is the `FR-6` acceptance test and it is a good sanity check on your whole
loop.

### The interesting part

Not every failure deserves three tries. Appendix C already guesses which:

| Reason code | Guessed worth retrying? |
|---|---|
| `SPAN_UNRESOLVABLE` | High — usually just a formatting slip |
| `RELATION_UNKNOWN` | High — often a paraphrase of a real relation |
| `DOMAIN_VIOLATION` | High |
| `RANGE_VIOLATION` | High |
| `ENTITY_TYPE_INVALID` | High |
| `MALFORMED` | High — a repair usually works |
| `CARDINALITY_VIOLATION` | Medium |
| `NO_SPAN_SUPPORT` | **Low** — the fact is probably just not there |

**That table is a hypothesis, not a finding.** Appendix C says so itself.
Measuring it is Tier-1 improvement #1 and it is a paper-worthy result on its own.

### What I recommend

Two stages.

1. **Week 12:** flat `k = 3` for everything. Get the loop working and measured.
2. **Week 15–16:** measure recovery rate per reason code. Then set per-reason
   budgets from the data. Report both the flat and the tuned policy.

Do not tune per-reason budgets before the flat version works. You will not know
what improved.

### The number you must also report

**Retry regression rate** — triples that were correct before a retry and wrong
after (ADR-006, §7.2).

This will not flatter you. Report it anyway. A reviewer will ask, and having the
number is a strength. Not having it looks like you did not check.

If regressions exceed recoveries for a given reason code, set that code's budget
to zero. That is a finding, not a failure.

---

<a name="b-01"></a>
## B-01 — The final failure reason codes

**Owner:** Priyansh — **but you are the co-owner** (task P3.6)
**Needed by:** Week 10, 2026-10-18 · **Reverse:** Hard

### Why this is on your board

You own the retry prompt suite. There is **one prompt file per reason code**
(`prompts/retry/<code>.v1.md`). So the code list decides how many prompts you
write and what each one says.

If the list changes in Week 12, you rewrite every prompt in Week 12 — the same
week you are supposed to be tuning the loop. That is how Gate M4 gets missed.

The eight files already exist in `prompts/retry/`. They are scaffolds. They match
Appendix C. **Do not treat that as settled** — Appendix C was written before
anyone built the validator.

### What can go wrong

| Problem | What it does to you |
|---|---|
| Codes too coarse | Your retry prompt cannot say anything specific. Targeting stops working. `A4` ≈ `A4-random`. Paper dies. |
| Codes too fine | More than 8 prompt files to write and maintain. ADR-006 caps it at 8 for this reason. |
| Codes renamed late | You rewrite every prompt during your busiest week. |
| Two codes overlap | Figure 5 becomes unreadable. |

The first row is the dangerous one. It is also **Risk R3** in the register, and
you own R3.

### What to ask Priyansh for

Not just names. For each code, in writing:

1. The exact code string, final.
2. What it means, in one sentence.
3. **What extra detail the verifier attaches** — this is B-02, and it is what
   your prompt actually shows the model. `RANGE_VIOLATION` alone is thin.
   `RANGE_VIOLATION: relation "treats" expects object of type Disease, got Drug`
   is a prompt you can write.
4. One real example of a triple that triggers it.

Point 3 is the one that gets forgotten and the one you need most.

### Do this

- [ ] Book a session with Priyansh in **Week 9**, before the Week 10 deadline.
- [ ] Bring your eight draft prompts. Ask: can I write a good prompt from what
      your validator will send me?
- [ ] Freeze the list at Gate M3 (Week 10). Write it as an ADR.
- [ ] Only then write the real prompt files. Version them `.v1`.

### Signs you chose wrong

You are writing a retry prompt and find yourself saying "something was wrong with
the types". That means the code is too coarse. Go back to Priyansh.

---

# Upkeep

Every Friday, in the §6.9 demo slot, spend five minutes:

1. Anything decided this week → delete the entry, write the ADR, note it below.
2. Anything new that is open → add a row.
3. Any date now in the past → deal with it today, or move it and say why.

This file only works if it **gets shorter**. A board that only grows is a board
nobody reads.

## Decided and moved out

| ID | Decision | Date | Where it went |
|---|---|---|---|
| — | _(nothing yet)_ | | |
