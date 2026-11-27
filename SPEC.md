# Specification

## Intent
Derived from grill session. See `.main-flow/grill-transcript.md`.

## Goals
- TBD from grill

## Non-Goals
- TBD from grill

## Constraints
- Language: python
- Test framework: pytest

## Approaches
- Approach 1: TBD
- Approach 2: TBD
- **Chosen:** TBD

## Data Model
From GLOSSARY:
# Glossary

> **Source:** Generated from grill session for: Test Infrastructure Fix (Prioritet: Visok):
1. Fix SQLite test infrastructure - SQLite ne podržava schema (PostgreSQL-specific features)
2. Dodaj PostgreSQL test fixture za CI (testcontainers ili dedicated test DB)
3. Fix postojeće testove koji pucaju zbog SQLite ne podržava schema (father schema, FK constraints, etc.)

Pravila: Kreiraj 3 zasebna tiketa sa Acceptance Criteria, zavisnostima, prioritetima.
Svaki tiket da bude actionable i merljiv.

| Term | Definition | Aliases |
|------|------------|---------|
| Todo | A task item with title, description, and completion status | Task, Item |
| User | Person who creates and manages todos | Actor |


## ADRs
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


## Risks
- TBD
