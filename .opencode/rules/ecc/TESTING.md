# Testiranje (adapted from ECC)

## Minimum Test Coverage: 80%

Obavezni tipovi testova:
1. **Unit testovi** — pojedinačne funkcije i klase
2. **Integracioni testovi** — baza, API endpoints
3. **E2E testovi** — kritični user flow (mock Telegram API)

## TDD — Obavezan workflow
1. Napiši test prvi (RED)
2. Pokreni test — treba da PADNE
3. Napiši minimalnu implementaciju (GREEN)
4. Pokreni test — treba da PROĐE
5. Refaktoriši (ako treba)
6. Proveri coverage (80%+)

## Struktura testa (AAA)
```
# Arrange — pripremi podatke
# Act — izvrši akciju
# Assert — proveri rezultat
```

## Imenovanje testova
Opisna imena koja objašnjavaju ponašanje:
- `test_vraca_praznu_listu_kad_nema_termina`
- `test_odbija_zakazivanje_sa_blokiranim_klijentom`

## Python specifično
- Framework: **pytest**
- Coverage: `pytest --cov=src --cov-report=term-missing`
- Mark-ovi: `@pytest.mark.unit`, `@pytest.mark.integration`
