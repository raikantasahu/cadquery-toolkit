"""params.py - Model-parameter display and parsing for the model builder form.

Toolkit-free: turns a parameter's annotation into the short type name shown in
its label, and the text typed into its entry into a Python value.
"""
import inspect
from typing import Union, get_args, get_origin


def get_type_name(annotation) -> str:
    """Get human-readable type name from annotation"""
    if annotation == inspect.Parameter.empty:
        return ""

    origin = get_origin(annotation)
    if origin is Union:
        args = get_args(annotation)
        non_none_args = [a for a in args if a is not type(None)]
        if len(non_none_args) == 1:
            return f"{non_none_args[0].__name__}?"
        return str(annotation)

    if hasattr(annotation, '__name__'):
        return annotation.__name__
    return str(annotation)


def convert_value(value_str: str, annotation, param_name: str, has_default: bool):
    """Convert string to appropriate Python type"""
    value_str = value_str.strip()

    if not value_str:
        origin = get_origin(annotation)
        if origin is Union:
            args = get_args(annotation)
            if type(None) in args:
                return None
        if has_default:
            return None
        raise ValueError(f"Parameter '{param_name}' is required")

    if value_str.lower() in ('none', 'null'):
        return None

    if annotation == bool:
        if value_str.lower() in ('true', 'yes', '1'):
            return True
        elif value_str.lower() in ('false', 'no', '0'):
            return False
        raise ValueError(f"Parameter '{param_name}' expects boolean")

    if annotation == int:
        try:
            return int(value_str)
        except ValueError:
            raise ValueError(f"Parameter '{param_name}' expects integer")

    if annotation == float:
        try:
            return float(value_str)
        except ValueError:
            raise ValueError(f"Parameter '{param_name}' expects number")

    if annotation == str:
        return value_str

    origin = get_origin(annotation)
    if origin is Union:
        args = get_args(annotation)
        non_none_args = [a for a in args if a is not type(None)]
        if non_none_args:
            return convert_value(value_str, non_none_args[0], param_name, has_default)

    if annotation == inspect.Parameter.empty:
        if value_str.lower() in ('none', 'null'):
            return None
        if value_str.lower() in ('true', 'yes'):
            return True
        if value_str.lower() in ('false', 'no'):
            return False
        try:
            return float(value_str) if '.' in value_str else int(value_str)
        except ValueError:
            return value_str

    return value_str
