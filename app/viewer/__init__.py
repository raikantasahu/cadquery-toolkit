"""viewer - CAD model viewer package.

Lazy public API (PEP 562): a bare ``import viewer`` stays cheap and pulls in no
pyvista. The names in ``__all__`` are resolved from their submodules only when
first accessed. No module in this package imports a
GUI toolkit, so the rendering+picking logic imports and unit-tests headlessly,
per the separate-core-from-UI convention.
"""
import importlib

__all__ = ['ModelViewer', 'show_pyvista', 'show_volumetric_viewer',
           'show_mesh']

# name -> (submodule, attribute).
_LAZY = {
    'ModelViewer': ('.model_viewer', 'ModelViewer'),
    'show_pyvista': ('.viewers', 'show_pyvista'),
    'show_volumetric_viewer': ('.viewers', 'show_volumetric_viewer'),
    'show_mesh': ('.mesh_viewer', 'show_mesh'),
}


def __getattr__(name):
    target = _LAZY.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = importlib.import_module(target[0], __name__)
    attr = getattr(module, target[1])
    globals()[name] = attr  # cache: subsequent access skips __getattr__
    return attr


def __dir__():
    return sorted(__all__)
