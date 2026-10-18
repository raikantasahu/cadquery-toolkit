# Test Plan: Windows 11 portability

Tests verify `Feature.md` (R1–R8). Everything except the Windows run (T7) is
headless and runs on Linux in the `cadquery` env, so regressions show up without
the laptop. T7 is the acceptance gate: the full suite green on Windows 11.

## Oracle
- **Bytes, not strings.** Encoding and line-ending checks read the written file
  in binary and assert on the bytes (UTF-8 sequences present; no `b"\r\n"`), so a
  Linux run proves what a Windows run would write.
- **Static scan for R8.** An AST walk is version-stable and points at file:line;
  it doesn't depend on which code paths a test happens to exercise.

## Fixtures
- **N-name:** a one-part model whose part/component name is `Bolt—M8 ø`
  (em dash: in cp1252; `ø`: in cp1252 but a multibyte UTF-8 sequence) plus `→`
  (not in cp1252) — exercises both "wrong bytes" and "crash" failure modes.
- **F-box:** `box` from the parts registry — smallest model that goes through
  convert → mesh → every exporter.
- **NIST STEP:** the vendored `tests/models/nist_ctc_01_asme1_ap242-e1.stp` for the
  foreign-STEP CLI path.

## Test groups

### T1 — Encoding guard (R8, keystone)
AST-scan every tracked `*.py` under `app/` (app code and tests). For each call to
`open(...)`, `Path.open(...)`, `read_text(...)`, `write_text(...)` whose mode is
text (no `b` in the mode), assert an `encoding=` keyword is present. Failure
message lists every offending `file:line`. Before P1 this test is **red** with the
~30 sites found in the 2026-10-17 survey; after P1 it is green.

T1 also flags `subprocess.*(text=True)` without `encoding=` (locale-decoded
child output), and — app code only — text writes without `newline=`.

Finding (P1): every JSON writer uses `json.dump(s)` with the default
`ensure_ascii=True`, so JSON output is **pure ASCII** on every platform (names
become `—`-style escapes). The real JSON risk is the *read* side: a file
with raw UTF-8 (e.g. from the C# writer) decoded as cp1252. T2 tests both.

### T2 — CADModelData round-trip with non-ASCII names (R1, R2)
Build an assembly with a component named N-name, convert, then:
(a) `save` → no `b"\r\n"`, bytes are ASCII (escaped), `load` returns the name;
(b) the same envelope written with raw UTF-8 (`ensure_ascii=False`) `load`s with
the name intact.

### T3 — Mesh exporters write UTF-8 + LF (R1, R2)
Mesh F-box; write MeshData JSON, MeshData XML, and legacy mesh JSON with
owner/title N-name. For each: no `b"\r\n"`; JSON round-trips the name; XML
starts with `<?xml version='1.0' encoding='utf-8'?>` and carries the name as raw
UTF-8 bytes.

### T4 — Subprocess CLIs decode consistently (Decisions)
All test subprocess calls use `encoding="utf-8"`; `conftest.py` sets
`PYTHONIOENCODING=utf-8` so children encode to match. New case: run
`mesh_step_model.py` with a YAML config written as raw UTF-8
(`allow_unicode=True`) whose face/vertex owners are non-ASCII (`Fläche—unten`,
`Kontakt→ø`); the output containers carry those exact names. (`app_cli.py`
can't take a non-ASCII model name — names come from the registry — so the YAML
path is the realistic one.)

### T5 — Platform guards (R3, R4)
- With `sys.platform` monkeypatched to `"win32"` and a clean env, the env-setup
  helper extracted from `app_gtk.main` leaves `DISPLAY` unset.
- On `"linux"` with no `DISPLAY`, it sets `DISPLAY=:0`.
- Neither platform sets `__GLX_VENDOR_LIBRARY_NAME` or `LIBGL_ALWAYS_SOFTWARE`
  (guards the removal against coming back).
- Subprocess: block `gi` via an import hook (as `test_t13_import_guard` blocks
  cadquery), import `app_gtk`; it raises `ImportError` whose message names all
  three CLIs and keeps the original `No module named 'gi'`.

### T6 — GTK-only tests skip off Linux (R4)
Tests that import the GTK layer carry `helpers.requires_gtk`, which skips off
Linux ("GTK GUI is Linux-only") or when `gi` isn't installed (reason gives the
install line). On Linux with GTK they still run — check the report shows no
skips there.

### T7 — Windows acceptance (manual, on the laptop)
1. `conda env create -f environment.yml` succeeds on Windows 11 (R6).
2. `conda run -n cadquery python -m pytest` in `app\` — all green except the T6
   skips, which show their reason.
3. CLI smoke, outputs compared byte-for-byte with the same commands on Linux:
   - `app_cli.py box --kind part -o box.json` (MeshData JSON)
   - `mesh_step_model.py <NIST STEP> <config> -o nist.xml` (MeshData XML)
   - `step_to_cadmodeldata.py <NIST STEP> -o nist_cmd.json`
   Identical files, or differences explained (e.g. float formatting) and recorded.
   Meshes: compare node/element/boundary counts (within ~1%), total volume, no
   inverted elements, and quality (min / 1st percentile / mean) — not bytes
   (see Feature R2).
4. `git status` on a fresh Windows clone is clean (R7).
5. The `.bat` wrappers (R5), from a **plain `cmd`** (not Miniforge Prompt, so
   conda isn't on `PATH`):
   - `mesh_step_model.bat <NIST STEP> --list-entities` prints the manifest;
   - `step_to_cadmodeldata.bat <NIST STEP> -o w.json` writes a file identical
     to the `conda run` one in step 3;
   - each exits non-zero on a bad path (`echo %ERRORLEVEL%`).

## Out of scope
GTK GUI behavior on Windows; Qt GUI; installer; env size.
