# Contributing to Pocket Memory

## Reporting an issue

Search for an existing issue first. Include the Pocket Memory version, Windows version, steps to reproduce, expected result and actual result. Use a small public or synthetic example. Redact personal notes, document contents, credentials and identifying paths from screenshots and logs.

## Pull requests

1. Describe the user-visible change and keep the pull request focused.
2. Add or update a small regression test when behavior changes. For changes to retrieval or citations, give an example question, the relevant excerpt and the expected source location.
3. Run the core tests from a fresh checkout.

```powershell
python -m unittest discover -s tests -q
node tests/frontend/test_note_citation_spans.cjs
```

Keep release archives, model weights, local databases and generated test outputs out of commits. Document user-facing changes in the [changelog](../CHANGELOG.md). See the [architecture guide](../docs/ARCHITECTURE.md) for the local service and its boundaries.
