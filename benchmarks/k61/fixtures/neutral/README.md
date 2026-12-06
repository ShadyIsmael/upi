# Neutral Ledger

Small double-entry ledger service. `POST /ledger/entries` validates a posting,
persists it with an assigned entry id and appends an audit record.

Layers:

- `src/server.ts` — HTTP entry point.
- `src/ledger/posting-service.ts` — orchestration.
- `src/ledger/posting-validator.ts` — input validation rules.
- `src/ledger/ledger-repository.ts` — in-memory persistence and entry-id sequence.
- `src/ledger/audit-log.ts` — audit records.
- `src/domain/` — entry and account types.
