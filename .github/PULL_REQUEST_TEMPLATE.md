## What and why

<!-- One paragraph. What changes, and what it unblocks. -->

## The three questions (§12.1)

- **Which FR?** <!-- e.g. FR-6 (retry controller). "None" means justify the scope. -->
- **Which ADR?** <!-- The decision this follows, or the ADR this supersedes. -->
- **Experiment logged?** <!-- run_id + row in EXPERIMENTS.md, or "n/a — no run". -->

## Checklist

- [ ] `make ci` is green locally
- [ ] Tests added (new behaviour) or a failing-first test (bug fix)
- [ ] Schema changed → ran `make schemas` and committed `docs/schemas/`
- [ ] Prompt changed → bumped to a new version file, did **not** edit in place
- [ ] No component reads the gold set (ADR-007)
- [ ] Tuning done on `dev` only; `test` untouched
- [ ] No secrets, keys, or restricted ontology content in the diff
- [ ] Files still under 500 lines

## Reviewer

<!-- Tag the owner of the area you touched — see README. -->
