# Vera · Phase 01 setup and data

**Run everything from the folder that contains judge_simulator.py and dataset/.** Keep the downloaded installer outside the project. All Python and configuration files are already written. The one-time setup requires internet access to download Python packages.

## Windows 11 and VS Code

1. Install 64-bit CPython 3.12.x if needed. Check with `py -3.12 --version`. A working 3.12.10 installation is fine. Install the Microsoft Python extension in VS Code for interpreter selection. Git is optional for local checks.
2. Open the existing project root. If using the supplied archive helper, run it from the original project in PowerShell as described in START-HERE.txt. Alternatively, open the extracted magicpin_chlnge folder as a separate clean project.
3. Open Terminal > New Terminal and run the following command.

```powershell
py -3.12 setup_phase1.py
```

4. Wait for `PHASE 01 PASSED`. Use Ctrl+Shift+P, Python: Select Interpreter, Enter interpreter path and select `.venv\Scripts\python.exe`. No script activation or PowerShell execution policy change is needed.
5. To check again without downloading dependencies, run `py -3.12 setup_phase1.py --check`. On Linux or macOS use `python3.12 setup_phase1.py` or `python3.12 setup_phase1.py --check`.

The script creates a dedicated .venv, installs the six direct dependencies and their pinned dependencies from requirements.lock with SHA-256 checks, verifies package compatibility and source integrity, runs Ruff lint and formatting checks, generates expanded/ and runs pytest. The test suite also rebuilds twice independently. Existing valid output is reused. Invalid output is left intact and reported.

## File placement

All paths below are relative to magicpin_chlnge/. The archive contains the complete file contents. The installer creates missing parent directories for you.

| Location | Files | Purpose |
|---|---|---|
| Root | challenge-brief.md, challenge-testing-brief.md, engagement-design.md, engagement-research.md, instructions.pdf, judge_simulator.py | Original files, unchanged |
| Root | Vera-Execution-Plan.md, Vera-Phased-Plan.md | Reference plans, existing copies kept |
| dataset/ | generate_dataset.py, merchants_seed.json, customers_seed.json, triggers_seed.json | Original generator and seeds |
| dataset/categories/ | dentists.json, salons.json, restaurants.json, gyms.json, pharmacies.json | Original category files |
| examples/ | api-call-examples.md, case-studies.md | Original API and quality references |
| Root | setup_phase1.py, .python-version, pyproject.toml, requirements.in, requirements.lock | Bootstrap, interpreter, dependencies and lint/test configuration |
| Root | .env.example, .gitignore, .gitattributes, PHASE1.md | Sample configuration, exclusions, line endings and this guide |
| .github/workflows/ | phase1.yml | Fresh Windows and Linux jobs on GitHub Actions |
| docs/decisions/ | 0001-phase01.md, sources.sha256 | Decision record, source precedence, checksum baseline |
| tools/ | __init__.py, test_phase.py | Phase test runner |
| tools/data/ | __init__.py, corpus.py, prepare.py | Regeneration and integrity checks |
| tests/ | __init__.py | Local test package |
| tests/fixtures/ | __init__.py, loader.py, scenario_times.json, splits.json, heldout_variants.json, manifest.json | Empty state, isolated scenarios, split, optional synthetic overrides and canonical mapping |
| tests/p01/ | __init__.py, test_baseline.py | Phase 01 acceptance and negative tests |
| .venv/ | Created on your machine | Dedicated virtual environment, ignored by Git |
| expanded/ | categories/ (5), merchants/ (50), customers/ (200), triggers/ (100), test_pairs.json (30 rows) | 356 generated JSON files, ignored by Git |

## Exact dependency pins

| Package | Version | Use |
|---|---|---|
| FastAPI | 0.141.1 | HTTP service in later phases |
| Pydantic | 2.13.4 | Contracts in Phase 02 |
| Uvicorn | 0.52.1 | ASGI server in later phases |
| pytest | 9.0.3 | Regression tests |
| HTTPX | 0.28.1 | API tests |
| Ruff | 0.14.10 | Lint and formatting |

No model, database, cloud account or real messaging integration is required. No .env file is needed. Leave judge_simulator.py unchanged. The dotfiles and CI workflow belong in the project root and must be included in your private repository if you use Git.

## Useful commands after installation

```powershell
# Run Phase 01 tests only
.\.venv\Scripts\python.exe -m tools.test_phase 01

# Run every implemented phase
.\.venv\Scripts\python.exe -m tools.test_phase all

# Generate if absent, or verify existing data
.\.venv\Scripts\python.exe -X utf8 -m tools.data.prepare

# Show the first development example
.\.venv\Scripts\python.exe -X utf8 -c "from tests.fixtures.loader import cases; print(next(cases())['base_trigger_id'])"
```

Future phases use tests/p02/test_*.py through tests/p12/test_*.py. For example, after Phase 02 exists, run `python -m tools.test_phase 02 --through` using the virtual environment. Requesting an unimplemented phase fails explicitly.

The wrapper calls `python -X utf8 dataset/generate_dataset.py --seed-dir dataset --out <fresh-folder>` and publishes a verified result as expanded/. UTF-8 mode matters on Windows. Do not generate over populated folders manually. Baseline SHA-256 of the normalized parsed corpus is `c488ebe521a916730b7e1737ac2b769d89eb672add863e9145d61e1af07529e5`.

## Test boundaries

The loader belongs in tests only. `empty_store()` returns four empty, independent mappings. `cases()` yields isolated development copies with supplied clocks. `cases("holdout", allow_holdout=True)` is reserved for Phase 10. The holdout cases are local synthetic variants. The tags describe their original base trigger. The actual judge supplies new data at runtime. Never import these fixtures or the simulator into the application.

## Troubleshooting

- If the launcher cannot find 3.12, install Python 3.12 or point directly to its python.exe. Confirm the reported version before continuing.
- If a source differs, compare with the clean extracted folder. Preserve local changes. Text line endings may be LF or CRLF. If instructions.pdf is a different copy, keep it separately and use the original supplied reference for this project. Never edit the checksum file just to get a pass.
- If a conflicting .gitignore or pyproject.toml exists, the helper stops before writing. Either use the clean folder or reconcile the files manually. Never discard repository-specific settings.
- If .venv belongs to another project, move it aside before setup. If expanded/ is stale, rename it to a backup outside the repository and rerun. No recursive deletion is required.
- If package download fails, check the connection, Python version and package mirror. Keep hash verification enabled. No separate uv installation is required. Maintainers can regenerate a reviewed lock in a separate workspace with uv 0.13.15 and `uv pip compile requirements.in --universal --python-version 3.12 --generate-hashes --no-header -o requirements.lock`.
- A green local test run verifies Phase 01. The service, live state and bot endpoints belong to subsequent phases. No server should be running yet.

[Python virtual environments](https://docs.python.org/3.12/library/venv.html) · [UTF-8 on Windows](https://docs.python.org/3.12/using/windows.html) · [GitHub Actions Python setup](https://docs.github.com/en/actions/tutorials/build-and-test-code/python)
