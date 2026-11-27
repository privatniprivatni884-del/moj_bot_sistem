# ADR: Initial Architecture Decision

## Context
Test Infrastructure Fix (Prioritet: Visok):
1. Fix SQLite test infrastructure - SQLite ne podržava schema (PostgreSQL-specific features)
2. Dodaj PostgreSQL test fixture za CI (testcontainers ili dedicated test DB)
3. Fix postojeće testove koji pucaju zbog SQLite ne podržava schema (father schema, FK constraints, etc.)

Pravila: Kreiraj 3 zasebna tiketa sa Acceptance Criteria, zavisnostima, prioritetima.
Svaki tiket da bude actionable i merljiv.

## Decision
TBD - to be resolved during grilling.

## Consequences
TBD
