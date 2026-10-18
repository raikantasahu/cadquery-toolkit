# Feature: Windows 11 portability (core + CLIs)

Status: **shipped** (2026-10-17) — P1 text I/O (`4516e7a`) → P2 platform
guards (`b4eece4`) → P3 environment + repo (`66b0b6c`) → P4 verified on a
Windows 11 laptop (94 passed, 5 GTK skips; CLI/.bat outputs equivalent to
Linux). GUI port to Qt is a separate, later feature; this one leaves the GTK GUI
Linux-only.

## Summary
Make the meshing pipeline — model build, STEP import, CADModelData/MeshData
export, gmsh meshing — and its CLIs (`app_cli.py`, `mesh_step_model.py`,
`step_to_cadmodeldata.py`, `build_assembly.py`, `visualize.py`) run on Windows 11
from a conda env, with the headless test suite green there. Output files are
byte-identical across platforms.

## Why this is needed
The product is the STEP → mesh path (see the app-purpose note); the sibling C#
consumers are Windows-native. Today the code assumes Linux in a few places:
platform-default text encoding (cp1252 on Windows), a bash-only wrapper script,
X11/Mesa environment tweaks, and no reproducible env spec. A Qt 6 + VTK spike
(`spikes/qt-hello`, 2026-10-17) already confirmed the conda-forge stack installs
and renders on Win11, so the remaining risk is in this repo's code, not the
toolchain.

## What already works (no change needed)
- Paths: `pathlib` / `os.path.join` / `Path(__file__)` throughout; no `/`-joined
  strings or POSIX-only APIs (`fork`, `signal.SIGALRM`, `getuid`, …).
- Temp files (`converter/_freecad.py`, `mesher/gmsh_mesher.py`) are closed before
  reuse and deleted in `finally` — Windows-safe.
- MeshData XML is written UTF-8 (`ElementTree.write(filename, encoding="unicode")`
  opens the file as UTF-8).
- Model registry discovery uses `pkgutil.iter_modules` on a `Path`.

## Requirements (behavior)

- **R1 — Text files are UTF-8 everywhere.** Every text-mode read/write of a
  config (YAML), CADModelData JSON, MeshData JSON/XML, or legacy mesh JSON names
  `encoding="utf-8"`. A STEP product name such as `Bolt—M8 ø` survives a
  save → load round-trip on Windows exactly as on Linux.
- **R2 — Exported files are the same across platforms.** Data files the app
  writes use UTF-8 and `\n` line endings on every OS (not CRLF on Windows), and
  their content is geometrically identical. Not bit-identical: computed floats
  may differ in the last 1–2 ulps, and OCCT/FreeCAD may emit a face's triangles
  in a different order (same triangles, same winding) — measured 2026-10-17, see
  Implementation P4.
  **Meshes are equivalent, not identical** (user-accepted 2026-10-17): gmsh is
  deterministic per platform, but its 2D surface mesher diverges between the
  Windows (MSVC) and Linux (GCC) builds of the same version. Same quality class,
  no inverted elements, element counts within ~1%, volume within ~1 ppm. Nothing
  may assume a mesh made on one OS matches one made on the other node-for-node.
- **R3 — No Linux-only side effects off Linux.** The X11 `DISPLAY` default in
  `app_gtk.main` runs only on Linux. The Mesa software-rendering overrides
  (`__GLX_VENDOR_LIBRARY_NAME=mesa`, `LIBGL_ALWAYS_SOFTWARE=1`) are removed — see
  Decisions.
- **R4 — The GTK GUI fails loudly without GTK.** Importing/launching `app_gtk.py`
  without `gi` raises an `ImportError` that says what to do — on Linux, the
  `conda install` line; elsewhere, that the GUI is Linux-only — and names the
  CLIs to use instead, chained to the original error. Not routed through
  `_IMPORT_ERROR`: that path ends in a GTK dialog, and without `gi` the module
  can't even define `CadQueryApp(Gtk.Window)`.
- **R5 — Every entry point is reachable on Windows.** `mesh_step_model.sh` stays
  unchanged — external tools invoke it on Linux — and gains a Windows
  counterpart, `mesh_step_model.bat`, with the same contract (args passed
  through, exit code propagated), runnable without conda on `PATH`. The README documents
  `conda run -n cadquery python <cli>.py …`, which works in bash, PowerShell, and
  cmd, as the cross-platform way to run every CLI.
- **R6 — Reproducible environment.** A pinned `environment.yml` (conda-forge, no
  pip section) creates a working env on Linux and Windows. GTK (`gtk3`,
  `pygobject`) is not in it; the README gives the one-line Linux GUI add-on.
- **R7 — Line-ending hygiene in git.** A repo-root `.gitattributes` keeps source
  LF on checkout everywhere and marks STEP fixtures binary, so a Windows clone
  neither rewrites test inputs nor shows whitespace-only diffs.
- **R8 — Regressions are caught on Linux.** A test fails (naming file:line) if any
  app or test module opens a text file without an explicit encoding — so R1 does
  not silently rot between Windows runs.

## Non-goals
- The GTK → Qt GUI migration (separate feature; GTK is replaced, not kept, when
  that lands).
- Installers, file associations, or env slimming. Platform size differences
  (e.g. MKL on Windows) are accepted.
- Running the GTK GUI on Windows.

## Decisions
- **Encoding is fixed in code, not by `PYTHONUTF8=1`.** Env vars are easy to lose
  (a different shell, an IDE, a future installer); explicit `encoding=` is
  self-contained. R8 keeps it from regressing.
- **Linux GL overrides are removed, not guarded.** `app_gtk.main` forced Mesa
  software rendering with no recorded reason (present since the initial import,
  `080fb92`). With them removed, the user verified on 2026-10-17 (NVIDIA GTX 745,
  driver 580) that model view, mesh view, and face/edge/vertex picking all work on
  hardware OpenGL.
- **Subprocess tests decode UTF-8 explicitly.** They pass `encoding="utf-8"` and
  set `PYTHONIOENCODING=utf-8` for the child, so captured output is decoded the
  same way on every OS.
- **GTK-only tests skip off Linux** with an explicit reason, rather than being
  excluded by path, so the skip is visible in the test report.
