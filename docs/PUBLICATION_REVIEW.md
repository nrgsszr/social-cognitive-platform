# Publication readiness review — 2026-12-10

## Verified for this release candidate

- The provided V3 source was extracted into a clean preparation copy (without Python caches).
- `python -m pytest -q --disable-warnings` completed with **252 passed** in the preparation environment.
- The Python package manifest, command-line runners, tests, documentation, configuration and bundled sample outputs are included.
- A local scan of the text files for *common* GitHub/OpenAI/Google/AWS key patterns and PEM private keys found no matches. **This is not a complete security audit or proof no credentials exist.**
- The archive's contents were checked for accidental tracked caches and files outside the project root.
- The research README explicitly distinguishes engineering tests from validated thesis outcomes.
- The owner states that public publication and accurate research-role attribution are authorized.

## Limitations and remaining checks

- This is a fresh, standalone source snapshot; it does not reproduce the project's complete historical Git authorship. Verify the team's exact contribution record separately.
- The code has **not** been retested on every GitHub Actions Python version (3.11, 3.12 and 3.13); CI will need to execute after the repository is pushed.
- No external-LLM, real-world environment, privacy audit, or scientific validity study is claimed.
- Historical source notes and example output files are retained because they document engineering behavior; collaborators should verify the contents are appropriate for public disclosure.
- A separate open-source license has **not** been granted. Public visibility does not automatically authorize reuse or redistribution by others.

## Reproduce the tests

```bash
python -m venv .venv
# Activate the environment (Windows: .venv\Scripts\activate; Linux/macOS: source .venv/bin/activate)
python -m pip install -e '.[dev]'
python -m pytest -q
```
