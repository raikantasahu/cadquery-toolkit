"""gui - the Qt GUI.

Deliberately imports nothing: the toolkit-free helper modules here (params,
file_formats, refinements) must load without PySide6, so the widget modules are
imported directly by their users.
"""
