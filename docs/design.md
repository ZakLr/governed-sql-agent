# Design notes

[Back to the README](../README.md)

## Design decisions

1. **The role database is the real guarantee. The policy is the first check.** Each role gets a DuckDB file with only its allowed columns and rows (teller rows are filtered when the file is built). The file is opened read-only, external access is off, and the configuration is locked. A test runs every attack and legitimate case through the role database with the policy bypassed, and through the full service, and checks that no restricted value comes back. Trade-off: each role is a copy of the data, which costs a few seconds at start-up.

2. **The policy resolves names; it does not match text.** The check reads DuckDB's syntax tree (`json_serialize_sql`). Every column reference is resolved in its own scope: FROM tables, CTEs, derived tables, and outer queries for correlated sub-queries. Identifiers are compared case-insensitively, as DuckDB does. A name that cannot be resolved refuses the query, and so does a whole-row reference (`select c from customers c`) to a table with restricted columns. Node types and function names come from allow lists; anything else refuses. Trade-off: unusual but harmless SQL is refused until someone adds it to a list.

3. **The semantic layer is the only thing that differs between the two benchmark modes.** Both modes show the model the same allowed columns. The semantic mode adds descriptions, synonyms, joins and metric definitions, and links the question to the tables it names. The plain mode shows table and column names only. Trade-off: linking is a word match. A question that names no table falls back to all allowed tables.

## Limits

- Resource limits are partial. Role connections set `memory_limit` (256 MB) and one thread, and each query has a 10 s timeout that ends in a clean error (tested with a triple cross join). Cell values are cut at 200 characters. The memory limit does not stop one very large string allocation in this DuckDB version: `repeat('a', 1000000000)` completed in the role database with no error in a manual check. The policy refuses `repeat` (it is not on the function allow list), so the service path never runs it. A raw database call that bypassed the policy would.
- Dates of birth and credit scores are not checked by value in the end-to-end test, because their values share a type with many allowed date and integer columns. Their absence from the role databases is checked as a column instead.
- Text personal data is in the warehouse but no role may read it. There is no privileged role.
- Row limits are enforced by wrapping the query in `SELECT * FROM (...) LIMIT 500`. An outer `ORDER BY` is not guaranteed to survive the wrap.
- Answers are templated (row count, tables, SQL and preview rows). The model does not write the prose.
- The benchmark has one model, one seed, 42 questions and a single run per mode. The accuracy figures are a snapshot, not a ranking of models.
- The FastAPI endpoint has no authentication. Role choice is made by the caller. Do not expose the port beyond localhost.
- Each role's file lives in `data/roles`. Only one `Service` should be created per process and per role directory; a second one in the same process fails to open the role files.
- The Docker image has not been built or tested yet.
- A full session with a real MCP client was not tested, only the tool list. The tests use a fake model.
