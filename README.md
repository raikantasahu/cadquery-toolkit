# CadQuery Model Studio

A Python application for building parametric CAD parts and assemblies with
[CadQuery](https://github.com/CadQuery/cadquery), exporting them to STEP and
to a custom `CADModelData` JSON format, and visualizing the results in a
PyVista-based viewer.

The `CADModelData` JSON envelope is the wire format consumed by a sibling C#
application (`RSA.Model.CADModelData`); the schemas are kept in sync so the
two sides interoperate.

## Features

- **Parametric parts.** Drop a Python function into `app/models/parts/` and it
  becomes available everywhere — GUI, CLI, and assembly YAML — via auto-discovery.
- **Declarative YAML assemblies and parametric Python assemblies.** Describe an
  assembly as a list of part instances with parameters and per-instance transforms
  in YAML, or author a Python assembly that computes derived placements in code
  (e.g. `bolted_single_lap_joint`). Both are auto-discovered.
- **STEP and CADModelData export.** STEP is a passthrough to cadquery's native
  writers. JSON export goes through a `CadQuery → CADModelData` converter that
  walks topology, tessellates faces, and builds the multi-model envelope used by
  the C# consumer.
- **STEP import with assembly hierarchy.** Read a STEP file back into a
  `CADModelData` envelope with component names and per-instance transforms
  recovered from the STEP product structure.
- **Identity-based deduplication.** A shape used multiple times in an assembly
  produces a single PART entry referenced by multiple `Component`s.
- **Qt 6 GUI and four CLIs**, all sharing the same converter / exporter / mesher /
  viewer pipeline, on Linux and Windows. The GUI has Parts, Assemblies and
  Imported STEP tabs and face/edge/vertex picking in the viewer for tagging mesh
  entity owners.
- **Volumetric meshing** via Gmsh — tet/hex elements (`tet4`/`tet10`/`hex8`/
  `hex20`/`hex27`), optional curvature-driven refinement via `relativeSagTolerance`
  (max sag/radius on curved faces), and export to the `MeshData` wire format
  (XML or JSON), legacy mesh JSON, or native Gmsh `.msh`.
- **Structured extruded hex8.** For prismatic parts, name a planar cap face and
  the mesher quad-meshes it and sweeps that mesh through the part thickness in
  `numLayers` explicit layers, yielding a clean all-hex mesh with boundary
  edges/faces and entity containers classified onto the original solid. Hex
  meshes are validated and rejected if any element is inverted.
- **MeshData export.** Volumetric meshes serialize to a versioned `MeshData`
  envelope (one `MeshFragment` per Part, boundary edges/faces, and entity
  containers) consumed by the sibling C# `RSA.Mesh` application.

## Requirements

This project depends on a stack that is easiest to install via conda:

- [`cadquery`](https://github.com/CadQuery/cadquery) (uses OCP / OpenCascade)
- [`freecad`](https://www.freecad.org) (used internally for face tessellation
  and topology walking — invoked via its Python API, not the GUI)
- [`pyvista`](https://github.com/pyvista/pyvista) for the 3D viewer
- [`gmsh`](https://gmsh.info) for volumetric meshing
- `PyYAML` for YAML assembly specs
- Qt 6 via PySide6 for the GUI (FreeCAD brings it)

Everything, GUI included, lives in one conda environment, pinned in
[`environment.yml`](environment.yml). Create it from the repo root (Linux and
Windows):

```bash
conda env create -f environment.yml
```

### Windows 11

The GUI, the CLIs, and the test suite all run on Windows.

1. Install [Miniforge](https://conda-forge.org/download/) ("Just Me").
2. In a Miniforge Prompt, from the repo root:
   `conda env create -f environment.yml`
3. Run the GUI or the CLIs from `app\`, either in a Miniforge Prompt after
   `conda activate cadquery`, or from any shell (cmd, PowerShell, Git Bash)
   with `conda run`:

   ```bat
   conda run -n cadquery python app_qt.py
   conda run -n cadquery python app_cli.py box --kind part -o box.json
   conda run -n cadquery python mesh_step_model.py input.step mesh_config.yaml
   ```

4. Or start the GUI and the viewer with the launchers in `app\`. They find
   conda themselves (`CONDA_EXE`, else the usual Miniforge / Miniconda /
   Anaconda install locations), so conda need not be on `PATH`:

   | Launcher | Use |
   |---|---|
   | `app_qt.vbs` | Double-click to open the GUI with no console window. |
   | `app_qt.bat` | Run from cmd (or double-click) to open the GUI with its output in a console. On failure, the console stays open. |
   | `visualize.vbs` | Double-click for a file picker, or drop a file on it, to open the viewer with no console window. |
   | `visualize.bat` | Run from cmd, e.g. `visualize.bat model.json`, or double-click it or drop a file on it, with the output in a console. On failure, the console stays open. |

   Each `.vbs` launch writes its output to its own log in `%TEMP%`
   (`app_qt-*.log` or `visualize-*.log`), so several GUIs or viewers can run
   at once. The launcher deletes the log when the app exits without an error.
   On an error, it keeps the log and shows its end in a dialog.

5. Tests: `conda run -n cadquery python -m pytest` in `app\`. The GUI tests run
   without a display (Qt's offscreen platform).

Files written by the app are UTF-8 with LF line endings on every platform, so
outputs are byte-identical to Linux.

## Quick start

All commands are run from `app/`:

```bash
cd app
```

### Build a part interactively (GUI)

```bash
python app_qt.py
```

On Windows, double-click `app\app_qt.vbs` instead: it runs the GUI in the
`cadquery` env with no console window and shows the log
(`%TEMP%\app_qt-*.log`, one per launch) if it fails. `app_qt.bat` does the
same from cmd, with the output in the console. See
[Windows 11](#windows-11) for all the launchers.

Pick a model from the dropdown (e.g. `box`, `hex_bolt`, `bracket`, or
`thick_tube` — a hollow tube that can be restricted to an angular sector via
`sweep_angle_deg` for modeling a quarter under symmetric loads), set its
parameters, and use **Model → View** to render it or **Model → Export** to
write a STEP or `CADModelData` JSON file.

### Build an assembly from a YAML spec

```bash
python build_assembly.py models/assemblies/bolted_plate.yaml -o bolted_plate.json
python build_assembly.py models/assemblies/bolted_plate.yaml -o bolted_plate.step
python build_assembly.py models/assemblies/bolted_plate.yaml --view
```

A minimal `models/assemblies/*.yaml` looks like this:

```yaml
name: bolted_plate
units: mm
instances:
  - id: plate
    part: box
    params: { boxx: 40, boxy: 40, boxz: 5 }
    location: { translate: [0, 0, 0], rotate: [0, 0, 0] }
  - id: bolt
    part: hex_bolt
    params: { diameter: 6, length: 20, head_width: 10, head_height: 4 }
    location: { translate: [0, 0, 2.5], rotate: [0, 0, 0] }
  - id: nut
    part: hex_nut
    params: { across_flats: 10, thickness: 5, hole_diameter: 6 }
    location: { translate: [0, 0, -7.5], rotate: [0, 0, 0] }
```

### Convert a STEP file to CADModelData JSON

```bash
python step_to_cadmodeldata.py input.step
python step_to_cadmodeldata.py input.step -o output.json
python step_to_cadmodeldata.py input.step --name my_part
```

From outside the conda env, use the wrappers (see the next section):
`./step_to_cadmodeldata.sh input.step` (Linux) or
`step_to_cadmodeldata.bat input.step` (Windows).

If the STEP file contains assembly structure, the output is a multi-model
envelope with component names and per-instance transforms recovered from the
STEP product hierarchy. Single-shape STEPs produce a one-PART envelope.

### Mesh a STEP file from the CLI

```bash
python mesh_step_model.py input.step mesh_config.yaml
python mesh_step_model.py input.step mesh_config.yaml -o output.json
python mesh_step_model.py input.step mesh_config.yaml --name my_part
```

The config's `output.format` (`xml`, `json` or `msh`) chooses the file format.
An `-o` path's extension (`.xml`, `.json`, `.msh`) overrides it, with a note on
stderr; any other extension stops the CLI with an error before meshing.

For callers that don't run inside the conda env (other tools, scripts), the
wrappers activate it and pass all arguments through, returning the CLI's exit
code:

```bash
./mesh_step_model.sh input.step mesh_config.yaml -o output.json   # Linux
mesh_step_model.bat input.step mesh_config.yaml -o output.json    # Windows
```

The `.bat` wrappers (`mesh_step_model.bat`, `step_to_cadmodeldata.bat`) work
without conda on `PATH`: they use `CONDA_EXE` if set, otherwise the usual
Miniforge / Miniconda / Anaconda install locations.

Mesh controls and output format come from a YAML config:

```yaml
mesh:
  elementType: tet4             # tet4, tet10, hex8, hex20, hex27
  elementSize: 5.0
  relativeSagTolerance: 0.01    # optional; max sag/radius on curved faces

output:
  format: xml                   # xml, json (MeshData formats), or msh
```

For a prismatic part, add a `mesh.extrusion` block to build a structured
all-hex mesh swept from a cap face (requires `elementType: hex8`):

```yaml
mesh:
  elementType: hex8
  elementSize: 5.0
  extrusion:
    capFace: F4                 # PersistentID of the planar cap face to sweep
    numLayers: 8                # hex layers through the thickness
```

In an assembly, each part can have its own controls. Give the component index
path of the part. A part with no entry, and an absent `elementType`,
`elementSize` or `relativeSagTolerance`, takes the value of the `mesh` block:

```yaml
mesh:
  elementType: tet4
  elementSize: 5.0
  parts:
    - part: [0]                 # an extruded hex8 part
      extrusion:
        capFace: F4             # a face id of this part, or its centroid [x, y, z]
        numLayers: 3
    - part: [1]
      elementType: hex8
      elementSize: 2.0
    - part: [2, 0]              # a part in a sub-assembly
      elementType: tet10
      localRefinement:          # one entry, or a list
        at: [0, 0, 12]          # a vertex; or samples: [[x, y, z], ...] on an edge
        fineSize: 0.5
        radius: 4.0
```

When a part has its own element type, extrusion or refinement, each part is
meshed alone. Then a global `extrusion`, `localRefinement` or
`contactRefinement` is not permitted. To refine a contact, give each of the two
parts a `localRefinement` there. On an extruded part, a refinement must touch
the cap face.

### Visualize a model or mesh

```bash
python visualize.py model.json    # CADModelData (envelope or flat)
python visualize.py part.step     # STEP file (assembly hierarchy preserved)
python visualize.py mesh.xml      # MeshData XML (volumetric)
python visualize.py mesh.json     # MeshData JSON or legacy mesh JSON
python visualize.py mesh.msh      # Gmsh volumetric mesh
python visualize.py               # opens a file picker
```

MeshData JSON and XML files can be single or composite. For a mesh with two or
more parts, each part has its own color and a checkbox that hides or shows it.

On Windows, double-click `visualize.vbs` for the file picker or drop a file on
it (no console window), or run `visualize.bat model.json` from cmd.

## Screenshots

### Model Studio (GUI)

Use the **Parts** tab to pick a part, or the **Assemblies** tab to pick an
assembly; set its parameters, then view or export it.

![Model Studio with a parametric gear loaded](docs/screenshots/Model-Studio-Parametric-Gear.png)
![Model Studio with a cylinder-with-holes loaded](docs/screenshots/Model-Studio-cylinder-with-holes.png)
![Model Studio with the bolted single-lap joint assembly loaded](docs/screenshots/Model-Studio-bolted-single-lap-joint.png)

### Rendered model

The PyVista viewer used by **Model → View** and `visualize.py`.

![Parametric gear rendered in the viewer](docs/screenshots/Model-Parametric-Gear.png)
![Cylinder-with-holes rendered in the viewer](docs/screenshots/Model-cylinder-with-holes.png)
![Bolted single-lap joint rendered in the viewer](docs/screenshots/Model-bolted-single-lap-joint.png)

### Volumetric meshing

**Mesh → Create Mesh** generates a volumetric mesh via Gmsh and displays it
in the same viewer; statistics are available from **Mesh → Show Stats**.
#### Mesh Settings
![Mesh settings dialog](docs/screenshots/Create-Mesh-Settings.png)
#### Mesh Settings of single parts
For an assembly, the **Part Settings** tab gives a part its own mesh type, element
size, sag tolerance, extrusion and refinements. The list is empty at first. Add a
part with **Pick Part…** (3D viewer) or **Add Part** (by name), and then use
**Edit Part…**. A control of a part overrides the one
for all parts.
#### Mesh Settings with Extrusion
![Mesh settings with extrusion dialog](docs/screenshots/Create-Mesh-Settings-Extrusion.png)
#### Mesh of Parametric Gear
![Volumetric mesh of a parametric gear](docs/screenshots/Mesh-Parametric-Gear.png)
#### Mesh of Cylinder with Holes
![Volumetric mesh of a cylinder-with-holes](docs/screenshots/Mesh-cylinder-with-holes.png)
#### Extruded Mesh of Thick Tube
![Extruded mesh of a thick tube](docs/screenshots/Extruded-Mesh-Thick-Tube.png)
#### Mesh Statistics
![Mesh statistics dialog](docs/screenshots/Mesh-Statistics.png)

## Project layout

```
app/
  app_qt.py                 # Qt 6 GUI entry point (Linux + Windows)
  app_qt.vbs / .bat         #   Windows launchers (no console / cmd)
  app_core.py               # GUI-toolkit-free core shared by GUI + CLIs
  app_cli.py                # CLI: registry model → mesh (+ owners, refinement)
  build_assembly.py         # CLI: YAML assembly → STEP / CADModelData
  step_to_cadmodeldata.py   # CLI: STEP file → CADModelData JSON
  step_to_cadmodeldata.sh / .bat  # wrappers that run it in the conda env
  mesh_step_model.py        # CLI: STEP file + YAML config → MeshData / .msh
  mesh_step_model.sh / .bat #   wrappers that run it in the conda env
  visualize.py              # CLI: open viewer for any supported format
  visualize.vbs / .bat      #   Windows launchers (no console / cmd)
  _find_conda.bat           # locates conda for all the .bat files
  assembly.py               # YAML assembly loader

  models/
    parts/                  # auto-discovered part functions (box, hex_bolt, ...)
    assemblies/             # parametric Python assemblies + static YAML specs
    common/                 # shared helpers (placeholder)
  model/                    # CADModelData dataclass (mirrors C# schema)

  importer/                 # file → CadQuery objects
    step_importer.py        #   STEP file → cq.Assembly | cq.Workplane
  converter/                # CadQuery objects → CADModelData
    converter.py            #   convert_part_to_modeldata, convert_assembly_to_modeldata,
                            #   convert_step_model_to_cadmodeldata, to_modeldata
    _freecad.py             #   private FreeCAD-bound geometry walker
  exporter/                 # CadQuery / CADModelData → files
    step_exporter.py        #   passthrough to cadquery's native STEP writers
    cadmodeldata_exporter.py#   write CADModelData envelope JSON

  viewer/                   # PyVista viewer
  mesher/                   # Gmsh volumetric mesh generation
    gmsh_mesher.py          #   mesh generation + curvature refinement
    meshdata_reader.py      #   MeshData JSON/XML → PyVista
    export/                 #   MeshData collection + XML/JSON exporters
  gui/                      # Qt GUI: main window, model-source tabs, dialogs,
                            #   plus toolkit-free form/file-type/settings helpers
```

## CADModelData JSON format

`CADModelData` is a tree of CAD model entries (one per Part or Assembly) with
shared topology, mass properties, parameters, and assembly child references.
The Python writer emits the envelope format produced by the C# `CADModelDataWriter`:

```json
{
  "rootIndex": 0,
  "models": [
    {
      "cadName": "CadQuery",
      "modelName": "bolted_plate",
      "modelTypeValue": "ASSEMBLY",
      "childComponents": [
        { "transformToParent": [16 doubles], "childIndex": 1 },
        { "transformToParent": [16 doubles], "childIndex": 2 }
      ]
    },
    { "modelTypeValue": "PART", "vertexList": [...], "edgeList": [...], "faceList": [...] },
    ...
  ]
}
```

Each PART entry holds its own topology in its local frame. The `childComponents`
on an ASSEMBLY hold per-instance placements (4×4 row-major affine matrices) and
integer references into the flat `models` array — so a shape used N times
appears once and is referenced N times.

Property names are camelCase. `modelTypeValue` is the enum name string
(`"PART"` / `"ASSEMBLY"`) for readability. The C# reader is configured with
`PropertyNameCaseInsensitive = true` and `JsonStringEnumConverter`, so the
envelope round-trips between the Python writer and C# reader.

## MeshData format

Volumetric meshes serialize to a separate `MeshData` wire format, available in
both JSON and XML and consumed by the sibling C# `RSA.Mesh` application. Every
file is stamped with a schema identifier and version (`schema: "rsa.mesh"`,
`version: 1`) so readers can discriminate layout changes:

```json
{
  "schema": "rsa.mesh",
  "version": 1,
  "id": "mesh",
  "owner": "model",
  "nodes": [ { "id": 1, "location": [0.0, 0.0, 0.0] }, ... ],
  "fragments": [
    {
      "elementType": "Tet4",
      "owner": "plate",
      "elements": [ { "id": 1, "nodes": [1, 2, 3, 4] }, ... ]
    },
    ...
  ],
  "boundaryEdges": [ ... ],
  "boundaryFaces": [ ... ],
  "meshEntityContainers": [ ... ]
}
```

A mesh is split into one `MeshFragment` per Part, each tagged with the element
type (PascalCase, matching the C# `ElementType` enum — `Tet4`, `Hex8`, `Tet10`,
`Hex20`, `Hex27`, `Wedge6`, `Pyramid5`) and an `owner`. Boundary edges/faces and
mesh entity containers are emitted alongside the fragments; the `owner` and
entity owners come from the mesh config (and from viewer face picking in the
GUI). The XML format carries the same data under a `<Mesh>` root.

## License

This project is licensed under the MIT License — see [LICENSE](LICENSE) for details.
