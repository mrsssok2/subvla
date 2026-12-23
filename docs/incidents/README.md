# Incident log (`incidents.jsonl`)
One JSON object per line, added in the same commit as the fix, **only for confirmed root causes**. Old records are never rewritten; a
correction is a new record. `tests/test_repo_rules.py` checks the format.

Fields: `id` (`SV-INC-YYYY-MM-DD-NN`), `date` (UTC, ISO 8601), `component` (safety, checker, exam, sim, vla, unity, infra), `symptom`,
`root_cause`, `evidence` (list of strings), `fix_commit` (hash or "this commit"), `test_added` (test name, or "none: why").
