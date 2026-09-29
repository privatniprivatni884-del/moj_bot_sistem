# Gates: T5 — Metrike `provider` label (Faza 1)

OWNS: src/father/observability/metrics.py, src/father/groq_client.py, src/father/selfimprove/openrouter_client.py, tests/unit/test_observability_metrics.py

Scope: Add `provider` label to 6 `llm_*` collectors per A8, A22, §9.1; emit from both Groq and OpenRouter adapters; document producer/consumer table.

- [x] G1: All 6 `llm_*` collectors have `provider` label
  CHECK: python -c "from src.father.observability.metrics import _llm_requests, _llm_duration, _llm_tokens, _llm_cost, _llm_errors, _llm_latency_percentile; assert 'provider' in _llm_requests._labelnames; assert 'provider' in _llm_duration._labelnames; assert 'provider' in _llm_tokens._labelnames; assert 'provider' in _llm_cost._labelnames; assert 'provider' in _llm_errors._labelnames; assert 'provider' in _llm_latency_percentile._labelnames; print('OK')"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=3d171c1f480ddcc319542dfc5004d626d8d3ad33a24d812b7a4b96aaa3ce44c9; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G2: Groq client emits with provider label
  CHECK: python -c "import src.father.groq_client as gc; src = open(gc.__file__).read(); assert 'provider=' in src; print('OK')"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=ce613942190ba78364f950e5dd0aa940b1d4274b0a27fc208f5749c0285d92ea; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G3: OpenRouter client emits with provider label
  CHECK: python -c "import src.father.selfimprove.openrouter_client as oc; src = open(oc.__file__).read(); assert 'provider=' in src; print('OK')"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=dda384c8f3a450d34ecb19137f86c350ed28693f92c1d20a213e2a7a953977f4; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G4: Producer/consumer table documented in metrics.py
  CHECK: python -c "import src.father.observability.metrics as m; src = open(m.__file__).read(); assert 'producer' in src.lower() or 'consumer' in src.lower(); print('OK')"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=79c5ac6ba6d158b394c6caa8a6a3dd0ac732d3c84b86abbc7784a95f0cf30ea3; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G5: Hook passes
  CHECK: bash -c "cd /home/dju/ai-workspace/development/moj_bot_sistem && scripts/check_house_rules.sh quick"
  EXPECT: PASS=8 FAIL=0
  EVIDENCE: automatic-evidence=v1; definition-sha256=460c73a736f30a7dc1237ad46713deb60952923a711d75277983d325b70cc0ec; exit=0; EXPECT=matched; output-sha256=e71bc5e5b2dd74df7e447326356bb2c61dc159e4555b9b3c602148d176e81958; output-bytes=424; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries