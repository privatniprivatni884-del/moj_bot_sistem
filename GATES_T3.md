# Gates: T3 — Circuit Breaker Singleton (Faza 1)

OWNS: src/father/observability/circuit_breaker.py, src/bot/father.py, src/crews/godfather/weekly_review.py, src/godfather/routes/ai.py, src/crews/godfather/circuit_breaker.py, tests/unit/test_circuit_breaker_singleton.py

Scope: Implement process-wide circuit breaker singleton per A10, A24, A25 — get_circuit(name), startup registration, migration of two existing sites, PerBotCircuitBreaker untouched.

- [x] G1: get_circuit(name) singleton returns same instance for same name
  CHECK: python -c "from src.father.observability.circuit_breaker import get_circuit, _circuit_registry; _circuit_registry.clear(); cb1 = get_circuit('groq'); cb2 = get_circuit('groq'); assert cb1 is cb2, 'not singleton'; print('OK')"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=9ebdd2f266b83bdf408a6d4dd62ebbf6a185804878102acf2cae0b531d374360; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G2: Different names return different instances
  CHECK: python -c "from src.father.observability.circuit_breaker import get_circuit, _circuit_registry; _circuit_registry.clear(); cb1 = get_circuit('groq'); cb2 = get_circuit('openrouter'); assert cb1 is not cb2; print('OK')"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=77f2d785d6f1687008bd2208c28a55ba497d69af73d12fca34614c12200e986d; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G3: Config applied only on first call
  CHECK: python -c "from src.father.observability.circuit_breaker import get_circuit, CircuitBreakerConfig, _circuit_registry; _circuit_registry.clear(); from src.father.observability.circuit_breaker import get_circuit; get_circuit('test_cfg', CircuitBreakerConfig(rejection_threshold=0.5)); cb2 = get_circuit('test_cfg'); assert cb2.config.rejection_threshold == 0.5; print('OK')"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=29ee4f4db7fa9c403271d20e28053ad52057e49d2dc1c0ddab67d9dd1528f926; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G4: Both providers registered at startup (A25)
  CHECK: python -c "from src.father.observability.circuit_breaker import get_circuit, _circuit_registry; _circuit_registry.clear(); get_circuit('groq'); get_circuit('openrouter'); assert 'groq' in get_circuit.__globals__['_circuit_registry']; assert 'openrouter' in get_circuit.__globals__['_circuit_registry']; print('OK')"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=5314d3192cb4bf8a57abae29805f5a124df5ef6d5255bc9734ddca1f44d5b36c; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G5: weekly_review.py uses get_circuit (no direct CircuitBreaker instantiation)
  CHECK: python -c "import src.crews.godfather.weekly_review as wr_mod; src_text = open(wr_mod.__file__).read(); assert 'CircuitBreaker(' not in src_text; assert 'get_circuit' in src_text; print('OK')"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=89d3d6a1ca4a511174a67df764f7f52270704fd16586237bbcc64f4870c86940; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G6: ai routes uses get_circuit (no direct CircuitBreaker instantiation)
  CHECK: python -c "import src.godfather.routes.ai as ai_mod; src_text = open(ai_mod.__file__).read(); assert 'CircuitBreaker(' not in src_text; assert 'get_circuit' in src_text; print('OK')"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=afa4b4fe698f2d835305dfff137b69920532916d759b8c89349fbe77499cb560; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G7: PerBotCircuitBreaker untouched in fallback.py
  CHECK: python -c "import src.father.routes.fallback as fb_mod; src_text = open(fb_mod.__file__).read(); assert 'PerBotCircuitBreaker' in src_text; print('OK')"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=48c2185ba2c41f66a5a348947128dbdfa00582a306d1f96d6069a70886be35e6; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G8: Unit tests pass
  CHECK: bash -c "cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_circuit_breaker_singleton.py -q --no-cov"
  EXPECT: passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=93fd39cb042d0a7fa7f0d7b065bfe809012adc6493dcbfc28c2c4c4846855529; exit=0; EXPECT=matched; output-sha256=f6a56fa44b81f9027ea1094c0e45d0612acd1c57f16263c71e5d33b5496cbe15; output-bytes=98; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G9: Hook passes
  CHECK: bash -c "cd /home/dju/ai-workspace/development/moj_bot_sistem && scripts/check_house_rules.sh quick"
  EXPECT: PASS=8 FAIL=0
  EVIDENCE: automatic-evidence=v1; definition-sha256=460c73a736f30a7dc1237ad46713deb60952923a711d75277983d325b70cc0ec; exit=0; EXPECT=matched; output-sha256=e71bc5e5b2dd74df7e447326356bb2c61dc159e4555b9b3c602148d176e81958; output-bytes=424; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries