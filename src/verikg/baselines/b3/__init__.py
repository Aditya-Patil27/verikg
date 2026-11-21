"""b3 - Rule-based OpenIE-style baseline pipeline.

P1.6, Weeks 3-5, Gate M1. Config: configs/baselines/B3.yaml.

This is a NON-LLM reference point. It does not go through extract / detect /
verify / retry. Its sole purpose is to produce a column in the results table so
the LLM pipeline's gains can be measured against an information-extraction
lower bound.

Output: candidates.jsonl rows shaped like every other system's output — the
eval harness (owned by Sakshant) scores them identically.

Non-LLM field conventions (confirm with Aditya/Sanket before merging):
  model_id         = "openie.rules.v1"         (sentinel — not a real model)
  prompt_id        = "openie.rules.v1#sha256:<hash-of-version-string>"
  raw_response_ref = "cache:sha256:<hash-of-raw-extraction-bytes>"
"""
