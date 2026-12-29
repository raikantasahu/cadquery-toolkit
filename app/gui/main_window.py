"""
main_window.py - CadQuery Model Studio main window (Qt).

Thin Qt shell over the toolkit-free app_core.AppCore: window, tabs, menus,
dialogs and menu handlers that translate UI <-> core. Domain logic lives in the
core (see docs/plans/Core-UI-Separation.md). The 3D views open as separate
pyvista windows through viewer.ModelViewer; the window is disabled while one is
open.
"""
import os
from pathlib import Path
from typing import Optional

import cadquery as cq
from PySide6.QtGui import QAction, QFont, QIcon
from PySide6.QtWidgets import (
    QApplication, QDialog, QDialogButtonBox, QGridLayout, QLabel, QMainWindow,
    QMenu, QTabWidget, QVBoxLayout, QWidget,
)
from PySide6.QtCore import Qt

from app_core import AppCore
from gui import messages
from gui.entity_picker import pick_entities
from gui.file_dialogs import ask_export_file, ask_save_mesh_file
from gui.mesh_settings import ask_mesh_settings
from gui.part_settings import ask_part_settings
from gui.model_builder import ModelBuilder
from gui.selection_editor import edit_selection
from gui.step_import_panel import StepImportPanel
from models.assemblies import get_all_assemblies
from mesher import HAS_GMSH
from models.parts import get_all_parts
from viewer import ModelViewer, show_mesh

ICON_PATH = Path(__file__).resolve().parent.parent / "images" / "parametric_gear.png"


class MainWindow(QMainWindow):
    """Main application window"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("CadQuery Model Studio")
        self.resize(700, 600)
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))

        # Model + mesh state live in the toolkit-free core; the window keeps
        # only UI/selection state (the picks below) and delegates domain logic.
        self._core = AppCore()
        # Face / vertex / edge picks: lists of (persistent_id, owner_label).
        # Populated by the model viewer's pick modes; consumed by the MeshData
        # save flow as entity_owners. Cleared on model change. Kept separate so
        # each picker pre-populates and edits only its own entity type.
        self._picked_faces: list = []
        self._picked_vertices: list = []
        self._picked_edges: list = []
        # Single cap face (persistent_id, label) for extruded hex, or None.
        self._cap_face: tuple = None
        # Refinement regions: list of dicts, each anchored on a picked vertex
        # or edge; resolved to coordinates/parts at mesh time.
        self._refinements: list = []
        # Last-used Mesh Settings, persisted across dialog invocations for the
        # same model; reset to None (dialog defaults) when the model changes.
        self._mesh_settings: dict = None
        # Last directory a model/mesh was saved to (session) — save/export
        # dialogs reopen there, like the STEP import chooser.
        self._last_save_dir: str = None

        self._create_menus()
        self._create_widgets()

    # --- Construction ---

    def _add_action(self, menu, text, handler) -> QAction:
        action = QAction(text, self)
        action.setEnabled(False)
        if handler is not None:
            action.triggered.connect(lambda _checked=False: handler())
        menu.addAction(action)
        return action

    def _create_menus(self) -> None:
        """Model and Mesh menus; the actions are kept for enablement.

        The menus are created with the window as parent and kept as attributes:
        a QMenu returned by ``QMenuBar.addMenu(title)`` can be deleted with its
        Python wrapper.
        """
        self.model_menu = model_menu = QMenu("&Model", self)
        self.menuBar().addMenu(model_menu)
        self.action_view = self._add_action(model_menu, "View", self._handle_menu_view)
        self.action_export = self._add_action(
            model_menu, "Export", self._handle_menu_export)
        model_menu.addSeparator()
        self.action_pick_faces = self._add_action(
            model_menu, "Pick Faces…", self._handle_menu_pick_faces)
        self.action_edit_face_selection = self._add_action(
            model_menu, "Edit Face Selection…",
            self._handle_menu_edit_face_selection)
        self.action_pick_edges = self._add_action(
            model_menu, "Pick Edges…", self._handle_menu_pick_edges)
        self.action_edit_edge_selection = self._add_action(
            model_menu, "Edit Edge Selection…",
            self._handle_menu_edit_edge_selection)
        self.action_pick_vertices = self._add_action(
            model_menu, "Pick Vertices…", self._handle_menu_pick_vertices)
        self.action_edit_vertex_selection = self._add_action(
            model_menu, "Edit Vertex Selection…",
            self._handle_menu_edit_vertex_selection)

        self.mesh_menu = mesh_menu = QMenu("M&esh", self)
        self.menuBar().addMenu(mesh_menu)
        self.action_create_mesh = self._add_action(
            mesh_menu, "Create Mesh", self._handle_menu_create_mesh)
        self.action_view_mesh = self._add_action(
            mesh_menu, "View Mesh", self._handle_menu_view_mesh)
        self.action_save_mesh = self._add_action(
            mesh_menu, "Save Mesh", self._handle_menu_save_mesh)
        self.action_show_stats = self._add_action(
            mesh_menu, "Show Stats", self._handle_menu_show_stats)

    def _create_widgets(self) -> None:
        """Create the main UI"""
        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(10)
        self.setCentralWidget(central)

        # Header
        title_label = QLabel("CadQuery Model Studio")
        font = QFont(title_label.font())
        font.setPointSizeF(font.pointSizeF() * 1.4)
        font.setBold(True)
        title_label.setFont(font)
        title_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(title_label)

        # Three tabs: Parts and Assemblies (a ModelBuilder each, bound to its
        # registry) and an imported STEP. The "active" source — used by all
        # menu callbacks — is whichever tab is current.
        self.tabs = QTabWidget()

        self.parts_builder = ModelBuilder(
            model_functions=get_all_parts(), kind_label="Part")
        self._wire_builder(self.parts_builder)
        self.tabs.addTab(self._wrap_page(self.parts_builder), "Parts")

        self.assemblies_builder = ModelBuilder(
            model_functions=get_all_assemblies(), kind_label="Assembly")
        self._wire_builder(self.assemblies_builder)
        self.tabs.addTab(self._wrap_page(self.assemblies_builder), "Assemblies")

        # Third source: an imported external STEP, used exactly like a built
        # model. It has no params/type change; a single model_changed on import.
        self.step_panel = StepImportPanel()
        self.step_panel.view_requested.connect(self._handle_view_requested)
        self.step_panel.status_changed.connect(
            lambda message: self._handle_status_changed(self.step_panel, message))
        self.step_panel.model_changed.connect(self._invalidate_selections)
        self.tabs.addTab(self._wrap_page(self.step_panel), "Imported STEP")

        layout.addWidget(self.tabs, 1)

        # Status line (selectable, slightly smaller than body text)
        self.status_label = QLabel("Select a model type to begin")
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        status_font = QFont(self.status_label.font())
        status_font.setPointSizeF(status_font.pointSizeF() * 0.9)
        self.status_label.setFont(status_font)
        self.statusBar().addWidget(self.status_label, 1)

        # Connect the tab-switch handler only after the tabs and status_label
        # exist (addTab emits currentChanged for the first tab).
        self.tabs.currentChanged.connect(self._handle_tab_switched)
        self._sync_menu_enablement()

    def _wrap_page(self, widget: QWidget, margin: int = 10) -> QWidget:
        """Wrap a tab page so it has breathing room from the tab borders.

        The wrapper keeps a ``source`` attribute pointing at the page itself.
        """
        page = QWidget()
        page.source = widget
        box = QVBoxLayout(page)
        box.setContentsMargins(margin, margin, margin, margin)
        box.addWidget(widget)
        return page

    def _wire_builder(self, builder: ModelBuilder) -> None:
        """Connect a ModelBuilder's signals to the window's handlers."""
        builder.view_requested.connect(self._handle_view_requested)
        builder.status_changed.connect(
            lambda message: self._handle_status_changed(builder, message))
        builder.params_changed.connect(self._invalidate_selections)
        builder.model_type_changed.connect(
            lambda _name: self._invalidate_selections())

    # --- Active-source helpers ---

    def _get_source_at(self, index: int):
        page = self.tabs.widget(index)
        return getattr(page, "source", None)

    @property
    def active_source(self):
        """The current tab's model source (ModelBuilder or StepImportPanel).

        A model source is any tab the window can drive uniformly to produce a
        model; it is a duck-typed surface (see docs/plans/STEP-Import-GUI.md).
        ``None`` when no tab is current. Callers either short-circuit on
        ``None`` or are gated by menu enablement.
        """
        return self._get_source_at(self.tabs.currentIndex())

    def _handle_tab_switched(self, index: int) -> None:
        """Tab switch invalidates any held mesh, re-syncs menu enablement,
        and restores the new tab's last status."""
        source = self._get_source_at(index)
        self._invalidate_selections()
        status = source.last_status_message if source is not None else ""
        if not status:
            status = f"{self.tabs.tabText(index)} — no model selected"
        self.status_label.setText(status)

    # --- Viewer ---

    def _set_busy(self, busy: bool) -> None:
        """Disable the tabs and every menu action while a 3D window is open."""
        self.tabs.setEnabled(not busy)
        self._sync_menu_enablement(enabled=not busy)

    def _handle_view_requested(self, _model) -> None:
        """Handle a view request from the active model source"""
        self.status_label.setText("Opening viewer...")
        QApplication.processEvents()

        viewer = ModelViewer(
            on_closed=lambda v: self._handle_viewer_closed(),
            on_error=lambda v, msg: self._handle_viewer_error(msg),
        )

        # Convert the active model to CADModelData via the core and feed it to
        # the viewer (the core dispatches part vs assembly).
        model_data = self._get_current_model_data()
        if model_data is None:
            self.status_label.setText("Error: Conversion failed")
            return

        if not viewer.set_mesh_from_dict(model_data):
            self.status_label.setText("Error: Failed to load mesh")
            return

        self._set_busy(True)
        self.status_label.setText(
            "Viewer open - close viewer window to continue")

        # Show viewer (blocking)
        viewer.show_viewer()

    def _handle_viewer_error(self, message: str) -> None:
        """Handle viewer error"""
        self._set_busy(False)
        messages.show_error(self, "Viewer Error", message)
        self.status_label.setText("Error: Viewer failed")

    def _handle_viewer_closed(self) -> None:
        """Called when the viewer window is closed"""
        self._set_busy(False)
        self.raise_()
        self.activateWindow()
        self.status_label.setText("Viewer closed. Ready to continue.")

    # --- Menu callbacks ---

    def _handle_menu_view(self) -> None:
        """Handle Model > View"""
        source = self.active_source
        if source is None:
            return
        source.request_view()

    def _handle_menu_pick_faces(self) -> None:
        """Handle Model > Pick Faces."""
        self._open_pick_viewer(
            pick_mode="faces",
            title="Pick Faces",
            status_text=(
                "Face picker open — left-click a face to pick/unpick. "
                "Close window when done."
            ),
            initial_picks=self._picked_faces,
            on_closed=self._handle_pick_faces_viewer_closed,
        )

    def _handle_menu_pick_vertices(self) -> None:
        """Handle Model > Pick Vertices."""
        self._open_pick_viewer(
            pick_mode="vertices",
            title="Pick Vertices",
            status_text=(
                "Vertex picker open — left-click a vertex to pick/unpick. "
                "Close window when done."
            ),
            initial_picks=self._picked_vertices,
            on_closed=self._handle_pick_vertices_viewer_closed,
        )

    def _handle_menu_pick_edges(self) -> None:
        """Handle Model > Pick Edges."""
        self._open_pick_viewer(
            pick_mode="edges",
            title="Pick Edges",
            status_text=(
                "Edge picker open — left-click an edge to pick/unpick. "
                "Close window when done."
            ),
            initial_picks=self._picked_edges,
            on_closed=self._handle_pick_edges_viewer_closed,
        )

    def _open_pick_viewer(self, pick_mode, title, status_text,
                          initial_picks, on_closed) -> None:
        """Build the current model and open the viewer in a pick mode.

        Shared by the face, vertex and edge pickers — they differ only in mode,
        window title, status text, the pre-populated selection, and the close
        handler that commits the result.
        """
        model_data = self._get_current_model_data()
        if model_data is None:
            return

        viewer = ModelViewer(
            on_closed=on_closed,
            on_error=lambda v, msg: self._handle_viewer_error(msg),
        )

        if not viewer.set_mesh_from_dict(model_data, with_face_index=True):
            self.status_label.setText("Error: Failed to load model")
            return

        self._set_busy(True)
        self.status_label.setText(status_text)

        viewer.show_viewer(
            title=title,
            pick_faces=True,
            initial_picks=initial_picks,
            pick_mode=pick_mode,
        )

    def _handle_pick_faces_viewer_closed(self, viewer) -> None:
        """Commit face picks when the face picker closes."""
        self._picked_faces = list(viewer.picked_faces)
        self._finish_pick_viewer("face", "faces", len(self._picked_faces))

    def _handle_pick_vertices_viewer_closed(self, viewer) -> None:
        """Commit vertex picks when the vertex picker closes."""
        self._picked_vertices = list(viewer.picked_vertices)
        self._finish_pick_viewer(
            "vertex", "vertices", len(self._picked_vertices))

    def _handle_pick_edges_viewer_closed(self, viewer) -> None:
        """Commit edge picks when the edge picker closes."""
        self._picked_edges = list(viewer.picked_edges)
        self._finish_pick_viewer("edge", "edges", len(self._picked_edges))

    def _finish_pick_viewer(self, singular: str, plural: str, n: int) -> None:
        """Re-enable the window and report the count after a picker closes."""
        self._set_busy(False)
        self.raise_()
        self.activateWindow()
        if n:
            noun = singular if n == 1 else plural
            self.status_label.setText(
                f"{singular.capitalize()} picker closed. {n} {noun} selected."
            )
        else:
            self.status_label.setText(
                f"{singular.capitalize()} picker closed. No {plural} selected."
            )

    def _handle_menu_edit_face_selection(self) -> None:
        """Handle Model > Edit Face Selection."""
        if not self._picked_faces:
            return
        edited = edit_selection(self, self._picked_faces)
        if edited is None:
            return
        self._picked_faces = edited
        self._sync_menu_enablement()
        n = len(self._picked_faces)
        self.status_label.setText(
            f"Face selection updated. {n} face{'s' if n != 1 else ''}."
        )

    def _handle_menu_edit_vertex_selection(self) -> None:
        """Handle Model > Edit Vertex Selection."""
        if not self._picked_vertices:
            return
        edited = edit_selection(
            self, self._picked_vertices, title="Edit Vertex Selection")
        if edited is None:
            return
        self._picked_vertices = edited
        self._sync_menu_enablement()
        n = len(self._picked_vertices)
        self.status_label.setText(
            f"Vertex selection updated. {n} "
            f"{'vertex' if n == 1 else 'vertices'}."
        )

    def _handle_menu_edit_edge_selection(self) -> None:
        """Handle Model > Edit Edge Selection."""
        if not self._picked_edges:
            return
        edited = edit_selection(
            self, self._picked_edges, title="Edit Edge Selection")
        if edited is None:
            return
        self._picked_edges = edited
        self._sync_menu_enablement()
        n = len(self._picked_edges)
        self.status_label.setText(
            f"Edge selection updated. {n} edge{'s' if n != 1 else ''}."
        )

    def _sync_core_model(self) -> bool:
        """Build the active source's model and load it into the core.

        The window owns the source (a widget); it hands the built model +
        params to the toolkit-free core. Returns False if there's no model.
        """
        source = self.active_source
        if source is None or not source.build_model():
            return False
        model = source.get_current_model()
        name = source.get_selected_model_name() or "model"
        if isinstance(model, cq.Assembly):
            self._core.set_model(model, name)
        else:
            self._core.set_model(
                model, name,
                parameters=source.get_current_build_params(),
                param_signature=source.get_current_build_signature(),
            )
        return True

    def _get_current_model_data(self) -> Optional[dict]:
        """Sync the active model into the core and return its CADModelData dict
        for viewing/picking, or None (with an error box on conversion
        failure)."""
        if not self._sync_core_model():
            return None
        try:
            return self._core.get_model_data()
        except Exception as e:
            messages.show_error(
                self, "Conversion Error", f"Failed to convert model:\n{e}")
            return None

    def _handle_menu_export(self) -> None:
        """Handle Model > Export"""
        source = self.active_source
        if source is None:
            return
        if not self._sync_core_model():
            return

        model_name = source.get_selected_model_name() or "model"
        result = ask_export_file(self, model_name,
                                 initial_dir=self._last_save_dir)
        if result is None:
            self.status_label.setText("Export cancelled")
            return

        filename, fmt = result
        self._last_save_dir = os.path.dirname(filename)
        try:
            self._core.export_model(filename, fmt)
            self.status_label.setText(f"Exported to {Path(filename).name}")
            messages.show_info(
                self, "Export Successful", f"Model exported to:\n{filename}")
        except Exception as e:
            messages.show_error(self, "Export Error", f"Failed to export:\n{str(e)}")
            self.status_label.setText("Error: Export failed")

    def _pick_single_cap_face(self):
        """Pick ONE cap face for extruded hex; return (pid, label) or None.

        Thin wrapper over the reusable ``pick_entities`` pattern — the template
        any future face/edge/vertex mesh-control picker should follow.
        """
        model_data = self._get_current_model_data()
        if model_data is None:
            return None
        return pick_entities(
            self, model_data, kind="face", single=True,
            title="Pick Cap Face",
            initial=[self._cap_face] if self._cap_face else [],
        )

    def _pick_single_vertex(self, current):
        """Pick ONE anchor vertex for local/contact refinement.

        Returns (pid, label) or None. ``current`` is the previously picked
        vertex (pre-populates the picker), or None.
        """
        model_data = self._get_current_model_data()
        if model_data is None:
            return None
        return pick_entities(
            self, model_data, kind="vertex", single=True,
            title="Pick Refinement Vertex",
            initial=[current] if current else [],
        )

    def _pick_single_edge(self, current):
        """Pick ONE anchor edge for local/contact edge refinement.

        Returns (pid, label) or None. ``current`` pre-populates the picker.
        """
        model_data = self._get_current_model_data()
        if model_data is None:
            return None
        return pick_entities(
            self, model_data, kind="edge", single=True,
            title="Pick Refinement Edge",
            initial=[current] if current else [],
        )

    def _edit_part_controls(self, part, label, mesh_config) -> dict:
        """Run the dialog for the own mesh controls of one part.

        Returns the own controls of all the parts; unchanged on Cancel. The
        pickers show this part only, so a face on a contact can be picked too.
        """
        controls = mesh_config['parts'].get(part, {})
        while True:
            result = ask_part_settings(self, label, controls, mesh_config)
            if result is None:
                return mesh_config['parts']
            controls, action = result
            if action == 'ok':
                break
            kind = {'pick_cap': 'face', 'add_vertex': 'vertex',
                    'add_edge': 'edge'}[action]
            cap_face = controls.get('extrusion', {}).get('cap_face')
            picked = pick_entities(
                self, self._get_current_model_data(), kind=kind, single=True,
                title=("Pick Cap Face" if action == 'pick_cap'
                       else f"Pick Refinement {kind.capitalize()}"),
                initial=([(cap_face, "Cap Face")]
                         if action == 'pick_cap' and cap_face else []),
                only_part=part)
            if picked is None:
                continue
            if action == 'pick_cap':
                controls['extrusion']['cap_face'] = picked[0]
            else:
                controls.setdefault('refinements', []).append({
                    'scope': 'local', f'{kind}_pid': picked[0],
                    f'{kind}_label': picked[1],
                    'fine_size': 0.5, 'radius': 2.0,
                })
        return {**mesh_config['parts'], part: controls}

    def _handle_menu_create_mesh(self) -> None:
        """Handle Mesh > Create Mesh"""
        if not HAS_GMSH:
            messages.show_error(
                self, "Missing Dependency",
                "Gmsh is not installed.\nRun: pip install gmsh")
            return

        # Sync the active model into the core before the dialog, which shows the
        # names of the parts. The core also resolves the cap face and the
        # refinement anchors geometrically from mesh_config.
        model_data = self._get_current_model_data()
        if model_data is None:
            return
        part_labels = self._core.get_part_labels() or []

        # Settings dialog loop. ``state`` starts from the persisted last-used
        # settings, so they are restored across invocations for the same model
        # (reset to None — dialog defaults — when the model changes). A "Pick…"
        # or "Add…" button closes the dialog with a pick request; we run the
        # picker and reopen with all settings preserved.
        state = self._mesh_settings
        while True:
            cap_pid = self._cap_face[0] if self._cap_face else None
            mesh_config = ask_mesh_settings(
                self, cap_face_pid=cap_pid,
                refinements=self._refinements, initial=state,
                part_labels=part_labels)
            if mesh_config is None:
                self.status_label.setText("Mesh creation cancelled")
                return
            # Capture inline edits to the region table before any round-trip.
            self._refinements = mesh_config.get('_all_refinements', [])
            action = mesh_config.get('_action')
            if action == 'pick_cap':
                picked = self._pick_single_cap_face()
                if picked is not None:
                    self._cap_face = picked
                state = mesh_config
                continue
            if action in ('add_local', 'add_contact'):
                scope = 'local' if action == 'add_local' else 'contact'
                picked = self._pick_single_vertex(None)
                if picked is not None:
                    self._refinements.append({
                        'scope': scope, 'vertex_pid': picked[0],
                        'vertex_label': picked[1],
                        'fine_size': 0.5, 'radius': 2.0,
                    })
                state = mesh_config
                continue
            if action in ('add_local_edge', 'add_contact_edge'):
                scope = 'local' if action == 'add_local_edge' else 'contact'
                picked = self._pick_single_edge(None)
                if picked is not None:
                    self._refinements.append({
                        'scope': scope, 'edge_pid': picked[0],
                        'edge_label': picked[1],
                        'fine_size': 0.5, 'radius': 2.0,
                    })
                state = mesh_config
                continue
            if action == 'pick_part':
                picked = pick_entities(self, model_data, kind="face",
                                       single=True, title="Pick Part")
                if picked is not None:
                    part = self._core.find_part_index(picked[0])
                    mesh_config['parts'].setdefault(part, {})
                    mesh_config['selected_part'] = part
                state = mesh_config
                continue
            if action == 'edit_part':
                part = mesh_config['selected_part']
                mesh_config['parts'] = self._edit_part_controls(
                    part, part_labels[part], mesh_config)
                state = mesh_config
                continue
            break

        # Persist the accepted settings for the next invocation (same model),
        # with the own controls of the parts.
        self._mesh_settings = mesh_config

        self.status_label.setText("Generating mesh...")
        QApplication.processEvents()

        try:
            stats = self._core.mesh(mesh_config)
        except Exception as e:
            messages.show_error(
                self, "Mesh Error", f"Failed to generate mesh:\n{str(e)}")
            self.status_label.setText("Error: Mesh generation failed")
            return

        self._sync_menu_enablement()

        summary = (
            f"Nodes: {stats['node_count']}, "
            f"Elements: {stats['element_count']}, "
            f"Types: {stats['element_types']}"
        )
        self.status_label.setText(f"Mesh created — {summary}")

        if "warning" in stats:
            messages.show_error(self, "Mesh Warning", stats["warning"])

    def _handle_menu_view_mesh(self) -> None:
        """Handle Mesh > View Mesh"""
        if not self._core.has_mesh():
            return

        ugrid = self._core.mesh_object.get_pyvista_mesh(
            part_labels=self._core.get_part_labels())

        self._set_busy(True)
        self.status_label.setText(
            "Mesh viewer open - close viewer window to continue")

        if not show_mesh(ugrid, on_closed=self._handle_viewer_closed,
                         on_error=self._handle_viewer_error):
            self._set_busy(False)
            self.status_label.setText("Error: Failed to load mesh")

    def _handle_menu_save_mesh(self) -> None:
        """Handle Mesh > Save Mesh"""
        if not self._core.has_mesh():
            return

        source = self.active_source
        model_name = "model"
        if source is not None:
            model_name = source.get_selected_model_name() or model_name
        result = ask_save_mesh_file(self, model_name,
                                    initial_dir=self._last_save_dir)
        if result is None:
            self.status_label.setText("Mesh save cancelled")
            return

        filename, fmt = result
        self._last_save_dir = os.path.dirname(filename)

        # For owner containers the core needs the current model + picked owners;
        # sync them so it can resolve owner selections geometrically.
        if fmt in ("meshdata_json", "meshdata_json_composite"):
            if self._get_current_model_data() is None:
                return
            self._core.set_face_owners(self._picked_faces)
            self._core.set_vertex_owners(self._picked_vertices)
            self._core.set_edge_owners(self._picked_edges)
        try:
            self._core.save_mesh(filename, fmt, model_name=model_name)
        except Exception as e:
            messages.show_error(
                self, "Mesh Error", f"Failed to save mesh:\n{str(e)}")
            self.status_label.setText("Error: Mesh save failed")
            return

        self.status_label.setText(f"Mesh saved to {Path(filename).name}")

    def _handle_menu_show_stats(self) -> None:
        """Handle Mesh > Show Stats"""
        stats = self._core.get_mesh_stats()
        if stats is None:
            return
        MeshStatsDialog(stats, self).exec()

    # --- Menu helper methods ---

    def _sync_menu_enablement(self, enabled: bool = True) -> None:
        """Update every menu action from current model and mesh state.

        Args:
            enabled: When False, all actions are forced off regardless of
                state (used while a viewer is open).
        """
        source = self.active_source
        has_model = source is not None and source.has_model()
        has_mesh = self._core.has_mesh()
        self.action_view.setEnabled(enabled and has_model)
        self.action_export.setEnabled(enabled and has_model)
        self.action_pick_faces.setEnabled(enabled and has_model)
        self.action_edit_face_selection.setEnabled(
            enabled and bool(self._picked_faces))
        self.action_pick_vertices.setEnabled(enabled and has_model)
        self.action_edit_vertex_selection.setEnabled(
            enabled and bool(self._picked_vertices))
        self.action_pick_edges.setEnabled(enabled and has_model)
        self.action_edit_edge_selection.setEnabled(
            enabled and bool(self._picked_edges))
        self.action_create_mesh.setEnabled(enabled and has_model)
        self.action_view_mesh.setEnabled(enabled and has_mesh)
        self.action_save_mesh.setEnabled(enabled and has_mesh)
        self.action_show_stats.setEnabled(enabled and has_mesh)

    def _invalidate_selections(self) -> None:
        """Drop the held mesh and all picks/owners/refinements, then refresh
        menu enablement.

        Called whenever the active model changes — a parameter or model-type
        change, a tab switch, or a STEP import. Persistent face/vertex/edge IDs
        can shift when topology changes, so stale picks are dropped to avoid
        silently writing wrong MeshEntityContainers.
        """
        self._core.finalize()
        self._picked_faces = []
        self._picked_vertices = []
        self._picked_edges = []
        self._cap_face = None
        self._refinements = []
        self._mesh_settings = None
        self._sync_menu_enablement()

    def _handle_status_changed(self, source, message: str) -> None:
        """Show a source's status change.

        Filters out emissions from an inactive tab so they don't overwrite the
        active tab's status display.
        """
        if source is not self.active_source:
            return
        self.status_label.setText(message)
        self._sync_menu_enablement()

    def closeEvent(self, event) -> None:
        """Clean up mesh resources when the window closes"""
        self._core.finalize()
        super().closeEvent(event)


class MeshStatsDialog(QDialog):
    """Mesh > Show Stats: a two-column table of mesh statistics."""

    def __init__(self, stats: dict, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Mesh Statistics")

        rows = [
            ("Nodes", str(stats['node_count'])),
            ("Elements", str(stats['element_count'])),
            ("Element Types", str(stats['element_types'])),
        ]
        if "warning" in stats:
            rows.append(("Warning", stats["warning"]))
        self.rows = rows

        grid = QGridLayout()
        grid.setHorizontalSpacing(20)
        grid.setVerticalSpacing(8)
        for i, (prop, value) in enumerate(rows):
            prop_label = QLabel(prop)
            bold = QFont(prop_label.font())
            bold.setBold(True)
            prop_label.setFont(bold)
            grid.addWidget(prop_label, i, 0)

            val_label = QLabel(value)
            val_label.setTextFormat(Qt.TextFormat.PlainText)
            val_label.setTextInteractionFlags(
                Qt.TextInteractionFlag.TextSelectableByMouse)
            grid.addWidget(val_label, i, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 15, 20, 15)
        layout.addLayout(grid)
        layout.addWidget(buttons)
