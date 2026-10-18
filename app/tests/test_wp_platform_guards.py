"""Windows-Portability T5 — Linux-only GUI setup stays on Linux.

- ``_configure_linux_display`` sets the X ``DISPLAY`` default only on Linux, and
  never forces Mesa software rendering (removed in 300a49a; this pins it).
- Importing ``app_gtk`` without ``gi`` fails with a message naming the CLIs
  instead of a bare ``No module named 'gi'``.

Each probe runs in a fresh interpreter, like test_t13_import_guard, so
importing ``app_gtk`` (and Gtk) can't leak into the pytest session.
"""
import os
import subprocess
import sys

import pytest

from helpers import requires_gtk

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_GL_VARS = ("__GLX_VENDOR_LIBRARY_NAME", "LIBGL_ALWAYS_SOFTWARE")

_DISPLAY_PROBE = r"""
import os, sys
import app_gtk
sys.platform = {platform!r}
app_gtk._configure_linux_display()
print("DISPLAY=" + os.environ.get("DISPLAY", "<unset>"))
for var in {gl_vars!r}:
    assert var not in os.environ, var + " was set"
"""

_NO_GI_PROBE = r"""
import builtins
_real = builtins.__import__
def _fake(name, *a, **k):
    if name == "gi" or name.startswith("gi."):
        raise ImportError("No module named 'gi'")
    return _real(name, *a, **k)
builtins.__import__ = _fake

try:
    import app_gtk
except ImportError as exc:
    print(exc)
else:
    raise SystemExit("app_gtk imported without gi")
"""


def _run(code, env):
    return subprocess.run([sys.executable, "-c", code], cwd=APP_DIR, env=env,
                          capture_output=True, encoding="utf-8")


def _clean_env():
    return {k: v for k, v in os.environ.items()
            if k not in ("DISPLAY",) + _GL_VARS}


@requires_gtk
@pytest.mark.parametrize("platform, expected", [
    ("linux", "DISPLAY=:0"),
    ("win32", "DISPLAY=<unset>"),
])
def test_display_default_is_linux_only(platform, expected):
    code = _DISPLAY_PROBE.format(platform=platform, gl_vars=_GL_VARS)
    res = _run(code, _clean_env())
    assert res.returncode == 0, (res.stdout + res.stderr)[-1500:]
    assert expected in res.stdout


def test_missing_gi_names_the_clis():
    res = _run(_NO_GI_PROBE, dict(os.environ))
    assert res.returncode == 0, (res.stdout + res.stderr)[-1500:]
    for cli in ("app_cli.py", "mesh_step_model.py", "step_to_cadmodeldata.py"):
        assert cli in res.stdout
    assert "No module named 'gi'" in res.stdout  # the cause is kept
