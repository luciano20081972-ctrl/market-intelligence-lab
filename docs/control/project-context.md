# Market Intelligence Lab — Control project context

Read README.md, SECURITY.md, docs/architecture.md, project tests, and relevant docs/operations guidance. Main inspected baseline d49c2a73eae441c76f82147a8b991152c5eb41c7.

Architecture: Python/FastAPI backend, React/TypeScript frontend, SQLAlchemy/Alembic, PostgreSQL test services, synthetic/real market-data provider boundaries, and paper-only research/strategy simulation. No brokerage access, real-money execution, trading orders, or unsupported market-data authenticity claims.

Existing CI workflows contain backend, frontend, PostgreSQL 17, PostgreSQL 18 reconciliation, and supply-chain checks. Preserve these checks and their current coverage/negative tests; this foundation check is an additive structural guard, not their replacement.

At the inspected baseline, PR #27 is a separate draft isolated MIL–Daniel data-contract integration (head 84b2a6b8a5ee38dbf39ed5b72dc2cff370b32487); exact-head CI had passed, with an optional baseline snapshot smoke skipped. Do not treat contract fixture acceptance as real provider provenance or validation against Daniel's frozen contract. Never relabel synthetic fixture data as REAL. Do not include private Daniel content in this public repository.

Verify exact commit/PR state from GitHub before new decisions; do not treat the above as live truth. Merging contract code and deploying/trading are separate owner gates.
