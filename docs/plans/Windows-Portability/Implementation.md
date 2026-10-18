# Implementation Plan: Windows 11 portability

Status: **shipped** (2026-10-17) — P1 `4516e7a`, P2 `b4eece4`, P3 `66b0b6c`
(pushed to `~/repos/CadQueryApp.git`); P4 verified on Windows 11 (results
below). Full suite green on Linux, in a fresh `environment.yml` env, and on
Windows (GTK tests skipped).

Implements `Feature.md`; verified by `Test.md`. Four phases: **P1 text I/O →
P2 platform guards → P3 environment + repo → P4 Windows verification**. P1–P3
are done and tested on Linux; P4 runs on the Win11 laptop (reached as
`Rosetta-Mint:repos/CadQueryApp.git`) and fixes whatever it finds.

## Survey (2026-10-17) — what needs changing

| Area | Site(s) | Change |
|---|---|---|
| Text I/O, app | `app_cli.py:163`, `assembly.py:53`, `cad_viewer.py:173`, `mesh_step_model.py:261`, `mesher/export/json_exporter.py:63`, `mesher/export/meshdata_json_exporter.py:64`, `model/CADModelData.py:488,623`, `visualize.py:66`, `verify_face_normals.py:28` | add `encoding="utf-8"`; writers also `newline="\n"` |
| Text I/O, XML | `mesher/export/meshdata_xml_exporter.py:90` | already UTF-8; pass an opened `newline="\n"` file so line endings are LF |
| Text I/O, tests | `test_app_cli`, `test_app_core`, `test_edge_container`, `test_edge_refinement`, `test_p1_part_tagging`, `test_p3_sources`, `test_red_baseline`, `test_step_import`, `test_t11_cli_owners` (~20 sites, incl. bare `json.load(open(...))`) | `encoding="utf-8"`; replace bare `open()` with `with` / `read_text` |
| Subprocess tests | 12 calls in 9 files (`test_app_cli`, `test_edge_container`, `test_edge_identity`, `test_edge_refinement`, `test_model_layering`, `test_t11_cli_owners`, `test_t13_import_guard`, `test_t6_manifest`, `test_viewer_imports`) | `encoding="utf-8"` + child `PYTHONIOENCODING=utf-8` |
| X11 / GL env | `app_gtk.py:936-940` | Mesa overrides (939-940) removed — done ahead of P2, user-verified; `DISPLAY` default (936-937) → `_configure_linux_display()`, run only on Linux |
| GTK import off Linux | `app_gtk.py` guarded import block | on non-Linux, `_IMPORT_ERROR` message says GUI is Linux-only and names the CLIs |
| GTK-only tests | `test_t13_import_guard`, `test_viewer_imports` (check), `test_t11_gui_bridge` (check — GTK-free core?) | `skipif` non-Linux where they need `gi` |
| Bash wrapper | `mesh_step_model.sh` | keep (external tools use it); add `mesh_step_model.bat` counterpart; README documents both + `conda run` |
| Env spec | `requirements.txt` (pip-only, unpinned) | new `environment.yml`; keep or delete `requirements.txt` (P3 decision) |
| Git | no `.gitattributes` | add at repo root |

Pins for `environment.yml`, from the working Linux `cadquery` env: `python=3.13`,
`cadquery=2.6.1`, `ocp=7.8.1.2`, `occt=7.8.1`, `freecad=1.0.0`, `gmsh=4.15.0`,
`python-gmsh=4.15.0`, `vtk-base=9.3.1`, `pyvista=0.46` (currently pip — move to
conda-forge), `numpy=2.4`, `pyyaml=6.0`, `pytest=9.0` (currently pip).

## Component changes

### P1 — UTF-8 + LF text I/O
- Add **T1** first (red), then fix every site in the survey table until green.
- Writers: `open(path, "w", encoding="utf-8", newline="\n")`.
- `meshdata_xml_exporter`: `with open(filename, "w", encoding="utf-8",
  newline="\n") as f: tree.write(f, xml_declaration=True, encoding="unicode")`.
  Note: with a file object and `encoding="unicode"`, ElementTree writes the
  declaration only if asked — keep `xml_declaration=True`, and check the
  declaration still names UTF-8 (T3); write it explicitly if it doesn't.
- Tests: `encoding="utf-8"` added to every open (mechanical; bare
  `json.load(open(...))` left as-is — CPython closes on refcount). All 12
  subprocess calls switch `text=True` → `encoding="utf-8"`; `conftest.py` sets
  `os.environ["PYTHONIOENCODING"] = "utf-8"` once for the children.
- T1 → `tests/test_wp_encoding_guard.py` (stdlib only; runs with
  `--noconftest`). T2–T4 → `tests/test_wp_text_io.py`.
- Green: T1–T4 on Linux; full suite still green.

### P2 — platform guards
- `app_gtk.py`: the Mesa overrides are already deleted (`300a49a`). Move the
  `DISPLAY` default into `_configure_linux_display()`,
  called from `main()` only when `sys.platform.startswith("linux")`.
- `app_gtk.py`: wrap the top-level `gi` import; on `ImportError`/`ValueError`
  (`require_version`) re-raise `ImportError` with the platform hint + CLI names,
  `from` the original. (`_IMPORT_ERROR` can't carry it — see Feature R4.)
- `tests/helpers.py`: `requires_gtk` skip marker — skips off Linux ("GTK GUI is
  Linux-only") or when `gi` isn't installed (gives the install line). Applied to
  `test_t13_import_guard` (module) and
  `test_viewer_imports::test_model_viewer_resolves_lazily`; `test_t11_gui_bridge`
  is GTK-free and runs everywhere.
- T5 → `tests/test_wp_platform_guards.py`; the missing-`gi` test is not
  `requires_gtk`, so it also runs on Windows.
- Keep `mesh_step_model.sh` — external tools call it (user, 2026-10-17).
- Add `mesh_step_model.bat`, its Windows counterpart (same contract: run
  `mesh_step_model.py` in the `cadquery` env with all args passed through, exit
  code propagated). External tools launch it from a plain process, so it can't
  rely on `conda activate`: it finds `conda.exe` via `CONDA_EXE` or the usual
  Miniforge/Miniconda/Anaconda install dirs (fails loudly, exit 1, if none) and
  uses `conda run --no-capture-output`. CRLF in the working tree (P3's
  `.gitattributes` keeps it so). Verified in P4 (T7).
  (Untracked `step_to_cadmodeldata.sh` is the user's — leave it.)
- Green: **T5**, **T6**; collected-test count on Linux unchanged.

### P3 — environment + repo
- `environment.yml` at repo root (`name: cadquery`, conda-forge only, pins above).
  Create it into a throwaway env on Linux (`-n cadquery-pin-check`), run the
  suite there, then remove the env.
- Finding: the working `cadquery` env got the **gmsh Python API, pyvista, and
  pytest from pip** (`conda list` → `pypi_0`). The pip `gmsh` wheel bundles its
  own libgmsh + OCC; `environment.yml` uses conda-forge `python-gmsh`, which
  links conda's OCCT 7.8.1. Meshes could differ — the suite in the pin-check env
  is the oracle; if it differs, decide pip-section vs. accept.
- `requirements.txt`: deleted (nothing referenced it; user-approved).
- `.gitattributes` finding: the three vendored NIST `.stp` fixtures are stored
  **CRLF** — `binary` (not `text=auto`) is what keeps them byte-exact.
  `--renormalize` changed only `mesh_step_model.bat` (index CRLF → LF; checkout
  stays CRLF).
- README: also fixed stale `cad_app.py` → `app_gtk.py` (Quick start + layout).
- `step_to_cadmodeldata.sh` (previously untracked, same shape as
  `mesh_step_model.sh`) is committed, plus its `step_to_cadmodeldata.bat`
  counterpart — same contract as `mesh_step_model.bat` (user, 2026-10-17).
- Pin-check env: `nodefaults` added after the first solve pulled `dbus` and
  `libllvm22` from Anaconda `defaults` via `~/.condarc`; rebuilt env is 347/347
  conda-forge. Full suite green there (GTK tests skipped — no gi), so the pip →
  conda-forge `python-gmsh` switch changed no test outcome.
- `.gitattributes` at repo root:
  ```
  * text=auto eol=lf
  *.bat text eol=crlf
  *.ps1 text eol=crlf
  *.stp  binary
  *.step binary
  *.png  binary
  ```
  Then `git add --renormalize .` and confirm it produces no content changes
  (everything is already LF).
- README: Windows section (Miniforge, `conda env create -f environment.yml`,
  `conda run` examples, GUI is Linux-only for now); Linux GUI add-on
  `conda install -c conda-forge gtk3 pygobject`.
- Push to `~/repos/CadQueryApp.git` (`git push local main`) for the laptop.

### P4 — Windows verification (laptop)
- Clone `Rosetta-Mint:repos/CadQueryApp.git`, create env, run T7.
- Bring results back with `scp` (`pytest` output, CLI output files) and diff
  against Linux outputs here.
- Fix findings on Linux, push, re-run. Expected candidates (see Risks).
- Done when T7 passes; then update `Status:` lines and commit the plan triad.

**Results (2026-10-17, Win11 laptop, clone of `66b0b6c`):**
- Env: `conda env create -f environment.yml` succeeded on Windows — no pin
  needed loosening.
- Suite: **94 passed, 5 skipped**, all skips "GTK GUI is Linux-only"
  (`test_t13_import_guard` ×2, `test_model_viewer_resolves_lazily`,
  `test_display_default_is_linux_only[linux|win32]`). 99 total = Linux count.
  FreeCAD import worked as-is (Risk did not materialize).
- `mesh_step_model.bat … --list-entities` (plain `cmd`, no conda on PATH):
  manifest identical to Linux `.sh` output (655 lines; Windows console redirect
  adds CR — stdout, not an app-written file). Bad path → `%ERRORLEVEL%` 2
  (argparse), propagated through `conda run` + the `.bat`; the Linux `.sh`
  also exits 2 — same failure signal for external tools on both.
- `step_to_cadmodeldata.bat` NIST → CADModelData JSON vs Linux `.sh`: LF only,
  same 76,820 lines and structure. **79 / 38,735 floats** differ by ≤ 2 ulps
  (max 5.7e-14). **6 / 117 faces** list triangles in a different order — same
  vertices, same triangle set, same winding, same area. Geometrically identical;
  R2 reworded accordingly (not bit-identical).
- `git status` on the Windows clone: only the run's untracked outputs — no
  modified files, so `.gitattributes` holds (R7).
- **Mesh** (`mesh_step_model.bat`, NIST STEP, tet4, size 20, MeshData XML):

  | | Nodes | Tet4 | Bnd faces | Bnd edges | Volume | Inverted | q min / 1% / mean |
  |---|---|---|---|---|---|---|---|
  | Linux | 5,223 | 19,154 | 8,144 | 1,060 | 14,724,114.2 | 0 | 0.174 / 0.304 / 0.712 |
  | Windows | 5,214 | 19,068 | 8,152 | 1,060 | 14,724,107.6 | 0 | 0.216 / 0.300 / 0.711 |

  Root cause isolated: Linux is deterministic (2 runs × pip gmsh, 2 runs ×
  conda-forge `python-gmsh` → all 4 byte-identical, so the pip → conda switch
  changes nothing). The 1D mesh matches exactly (948/948 edge nodes); divergence
  starts in the 2D surface mesh (~6% of surface nodes) and propagates to 3D —
  platform floating point inside gmsh, not app code. Accepted as equivalent
  (Feature R2).

## Risks
- **FreeCAD import on Windows.** conda-forge's Windows FreeCAD may not expose
  `freecad.app` on `sys.path` by default (`Library\bin`). If `_freecad.py`'s
  import chain fails, add a Windows-only path probe next to the existing
  conda/system fallbacks — and log loudly which one was used.
- **Float formatting differences.** Byte-identical outputs (R2) may fail on
  last-digit float differences from different BLAS/compilers (MKL on Windows vs
  OpenBLAS on Linux). If so, compare numerically with a tolerance in T7 and
  record it; don't chase bit-identity of computed geometry.
- **gmsh SIGINT handler.** `gmsh.initialize()` must stay on the main thread
  (true today for CLIs and tests).
- **Environment solve.** Exact pins may not all exist for win-64; loosen to the
  nearest available build and record it in `environment.yml` comments.
