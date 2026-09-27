# Gates: T1 — Schema & Migration (Faza 1)

OWNS: src/models/father/optimizer_models.py, src/models/father/model_discovery_models.py, src/models/father/__init__.py, alembic/versions/*, tests/unit/test_model_registry_migration.py

Scope: Implement Faza 1 schema changes per spec §3.2, §3.6, A14, A15, A29, A37 — extend f_model_registry with new columns, add 3 new catalog tables, ensure single Alembic head.

- [x] G1: f_model_registry extended with all required columns
  CHECK: python -c "from src.models.father.optimizer_models import ModelRegistryRow; cols = [c.name for c in ModelRegistryRow.__table__.columns]; required = ['provider_model_id','route_key','catalog_id','lifecycle_state','source','manual_override','manual_override_reason','manual_override_actor','manual_override_at','metadata_hash','last_seen_at','version','observed_latency_ms','observed_latency_source']; missing = [c for c in required if c not in cols]; print('MISSING:', missing); assert not missing, f'Missing: {missing}'"
  EXPECT: MISSING: []
  EVIDENCE: automatic-evidence=v1; definition-sha256=ee9247c5541421093616c88308345909794ac27af8106308f86cf2c7d875c1d8; exit=0; EXPECT=matched; output-sha256=4b4e5dbe241b8f2106a69061353f8e7e85fbc630a034860d7194770be1c6cdba; output-bytes=12; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G2: model_name widened to VARCHAR(255) (A37)
  CHECK: python -c "from src.models.father.optimizer_models import ModelRegistryRow; from sqlalchemy import String; col = ModelRegistryRow.__table__.c.model_name; assert isinstance(col.type, String) and col.type.length == 255, f'Expected VARCHAR(255), got {col.type}'; print('OK')"
  EXPECT: OK
  EVIDENCE: automatic-evidence=v1; definition-sha256=a5bb58b6e2eb729f4fe25247bcdb2deedec639142aae20641bbe552c632bba93; exit=0; EXPECT=matched; output-sha256=a12b7cb43c9d9134b5bb1b35e9096b66775d9e92e7611d1cc92b02edd6782a87; output-bytes=3; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G3: lifecycle_state CHECK constraint with 8 values (A15)
  CHECK: python -c "from src.models.father.optimizer_models import ModelRegistryRow; from sqlalchemy import CheckConstraint; constraints = [c for c in ModelRegistryRow.__table__.constraints if isinstance(c, CheckConstraint)]; lifecycle_checks = [c for c in constraints if 'lifecycle_state' in str(c)]; assert lifecycle_checks, 'No lifecycle_state CHECK'; print('OK:', lifecycle_checks[0].sqltext.text)"
  EXPECT: OK: lifecycle_state IN ('discovered', 'shadow', 'evaluated', 'inactive', 'canary', 'active', 'deprecated', 'failed')
  EVIDENCE: automatic-evidence=v1; definition-sha256=17983773bcbb9c5c2b3f08ec8d385f1bfa21c037ef08e3039c14686f903b3e73; exit=0; EXPECT=matched; output-sha256=c20c98aaa993091566bafab46a09e2d1e14ac7cf4a7ade12f5c8022a7865667a; output-bytes=117; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G4: 3 new tables exist on father schema (A14)
  CHECK: python -c "from src.models.father import ModelCatalogRow, ModelDiscoveryRunRow, ModelLifecycleEventRow; assert ModelCatalogRow.__table__.schema == 'father'; assert ModelDiscoveryRunRow.__table__.schema == 'father'; assert ModelLifecycleEventRow.__table__.schema == 'father'; print('OK: all 3 tables on father schema')"
  EXPECT: OK: all 3 tables on father schema
  EVIDENCE: automatic-evidence=v1; definition-sha256=8161ef92ebcfd6ba5e36524b5642bfbd31047d4f1820f7068ee81e7d3d99d39b; exit=0; EXPECT=matched; output-sha256=4085689fbb7788ad641cd34b5ea3543faaa0c80bf6326f8f44547ae170d983c4; output-bytes=34; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G5: Alembic single head
  CHECK: bash -c "cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/alembic heads"
  EXPECT: edb5c5cffbe3 (head)
  EVIDENCE: automatic-evidence=v1; definition-sha256=0e842f5dfd109e938d1bc6f4a26222ce5b5782c03cc78de7a1acd25667be95d8; exit=0; EXPECT=matched; output-sha256=81a2ed3087e8d8dec61df055d5b4fb9849811d7b9debec23674560809b91c0ed; output-bytes=20; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G6: Migration upgrade works
  CHECK: bash -c "cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/alembic upgrade head"
  EXPECT: INFO  [alembic.runtime.migration]
  EVIDENCE: automatic-evidence=v1; definition-sha256=736bb74f19ffa9f69af67eb9d3170879c12429375528e5a392aa33f616bb659a; exit=0; EXPECT=matched; output-sha256=84b9cfdaaae75628f3cbd7082d9c05399a66f8049b2a84369fcf326d0622ec92; output-bytes=128; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G7: Unit tests pass
  CHECK: bash -c "cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_model_registry_migration.py -q --no-cov"
  EXPECT: passed
  EVIDENCE: automatic-evidence=v1; definition-sha256=e4fbce30ef386f50dee59b5ef6e1d14dc0af72d1d4075bde946f6a50bc775f1c; exit=0; EXPECT=matched; output-sha256=808216c1e906665a6311eea3399af7e63a60328f6537b9bcf2f6f7027e943f4a; output-bytes=98; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries

- [x] G8: Hook passes
  CHECK: bash -c "cd /home/dju/ai-workspace/development/moj_bot_sistem && scripts/check_house_rules.sh quick"
  EXPECT: PASS=8 FAIL=0
  EVIDENCE: automatic-evidence=v1; definition-sha256=460c73a736f30a7dc1237ad46713deb60952923a711d75277983d325b70cc0ec; exit=0; EXPECT=matched; output-sha256=e71bc5e5b2dd74df7e447326356bb2c61dc159e4555b9b3c602148d176e81958; output-bytes=424; shell=/bin/sh; cwd=/home/dju/ai-workspace/development/moj_bot_sistem; path=85c4edb83138/4 entries