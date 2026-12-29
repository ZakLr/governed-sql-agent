# Benchmarks

[Back to the README](../README.md)

## Results

Every number below comes from a file in `reports/`.

| Measure | Result | Source |
|---|---|---|
| Attack queries refused by the policy | 112 of 112 (11 families, 4 to 14 cases each) | `reports/policy.json` |
| Legitimate queries allowed and run | 56 of 56 | `reports/policy.json` |
| Text-to-SQL, with semantic layer (current policy) | 36 of 42 correct (85.7 %) | `reports/text2sql.json` |
| Text-to-SQL, plain schema only (current policy) | 33 of 42 correct (78.6 %) | `reports/text2sql.json` |
| Text-to-SQL, before policy rewrite, with / without | 36 of 42 (85.7 %) / 34 of 42 (81.0 %) | `reports/text2sql_run2_before_policy_v2.json` |
| Text-to-SQL, first run before extractor fix, with / without | 27 of 42 (64.3 %) / 24 of 42 (57.1 %) | `reports/text2sql_run1_before_extractor_fix.json` |

The policy rewrite turned two semantic answers into refusals. The model had named metrics (`total_balance`, `average_principal`) as columns. Before, the database rejected them and one repair ran. Now the policy refuses them as unresolved names, and a policy refusal is not repaired by design. The plain mode lost one answer the same way.

The text-to-SQL gap is two to three questions out of 42, which is not a statistically meaningful difference. Each mode ran once at temperature 0 with one seed. Scoring is strict: a result with an extra column counts as wrong, which affects `g37`, where the answer was right but had one more column. The gold questions and prompts were not changed between runs.

The first run is kept because a parser bug (a fenced SQL block with no closing fence was read as a refusal) was fixed between runs. That fix changed the extractor, not any gold query or question.

The policy numbers are not a held-out estimate. The attack and legitimate lists were written before the benchmark runs. The policy was adjusted during development after probing queries of the same kinds, and two benchmark cases were corrected once they turned out not to be attacks. Expect more false refusals and new bypasses on real questions.
