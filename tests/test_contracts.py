"""Contracts between the parts that only meet at runtime.

Two blockers in this project came from glue rather than logic: a form field whose
key did not match what the handler read (the toggle was dead), and a default that
was written down in two files (the service never used it). A behavioural test cannot
see either - the code runs, it just reads the wrong thing. These tests read the
source instead, so a mismatch fails without anyone having to think of the case.
"""

from __future__ import annotations

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "custom_components" / "wattmap"
CONFIG_FLOW = PACKAGE / "config_flow.py"
SERVICES = PACKAGE / "services.py"


def _name(node: ast.AST | None) -> str | None:
    """A constant's name, bare or through the module (``CONF_X``, ``ATTR_X``)."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _schema_keys(schema: ast.AST) -> set[str] | None:
    """The CONF_* keys of a ``vol.Schema({...})`` call, or None if not literal."""
    if not isinstance(schema, ast.Call) or not schema.args:
        return None
    body = schema.args[0]
    if not isinstance(body, ast.Dict):
        return None
    keys: set[str] = set()
    for key in body.keys:
        if key is None:  # ``**something``
            return None
        name = None
        if isinstance(key, ast.Call) and key.args:
            # vol.Optional(CONF_X, ...) / vol.Required(CONF_X, ...)
            name = _name(key.args[0])
        else:
            name = _name(key)
        if name is None:
            return None
        keys.add(name)
    return keys


def _form_schema(step: ast.AST) -> set[str] | None:
    """The schema of the ``async_show_form`` a step returns, if it shows one."""
    for node in ast.walk(step):
        if not isinstance(node, ast.Call):
            continue
        if not isinstance(node.func, ast.Attribute) or node.func.attr != "async_show_form":
            continue
        for keyword in node.keywords:
            if keyword.arg == "data_schema":
                return _schema_keys(keyword.value)
        return None
    return None


def _aliases(node: ast.AST) -> dict[str, set[str]]:
    """Loop variables bound to a tuple of constants.

    ``for key in (CONF_A, CONF_B): user_input[key]`` reads two fields, and a scan
    that only looks at the subscript would report the variable name instead.
    """
    found: dict[str, set[str]] = {}
    for child in ast.walk(node):
        if not isinstance(child, ast.For) or not isinstance(child.target, ast.Name):
            continue
        items = (
            child.iter.elts if isinstance(child.iter, (ast.Tuple, ast.List)) else []
        )
        names = {_name(item) for item in items}
        if names and None not in names:
            found.setdefault(child.target.id, set()).update(names)
    return found


def _reads(node: ast.AST, mapping: str) -> set[str]:
    """CONF_* keys read from ``user_input`` / ``call.data``."""
    aliases = _aliases(node)

    def resolve(expression: ast.AST | None) -> set[str]:
        name = _name(expression)
        if name in aliases:
            return set(aliases[name])
        return {name} if name else set()

    found: set[str] = set()
    for child in ast.walk(node):
        if (
            isinstance(child, ast.Call)
            and isinstance(child.func, ast.Attribute)
            and child.func.attr == "get"
            and isinstance(child.func.value, ast.Name)
            and child.func.value.id == mapping
            and child.args
        ):
            found |= resolve(child.args[0])
        elif (
            isinstance(child, ast.Subscript)
            and isinstance(child.value, ast.Name)
            and child.value.id == mapping
        ):
            found |= resolve(child.slice)
    return found


def _steps(tree: ast.Module):
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for item in node.body:
            if isinstance(item, ast.AsyncFunctionDef) and item.name.startswith(
                "async_step_"
            ):
                yield node.name, item


def test_every_field_a_step_reads_is_in_its_form() -> None:
    """A step that reads a key its own schema does not declare reads nothing.

    That is how the hourly-spread toggle died: the schema carried `spread_gaps`
    while the handler asked for `spread_hours`, so the value was silently dropped.
    """
    tree = ast.parse(CONFIG_FLOW.read_text(encoding="utf-8"))
    problems: list[str] = []
    checked = 0
    for owner, step in _steps(tree):
        declared = _form_schema(step)
        if declared is None:
            continue
        checked += 1
        read = _reads(step, "user_input")
        if undeclared := read - declared:
            problems.append(
                f"{owner}.{step.name} reads {sorted(undeclared)} "
                f"but declares {sorted(declared)}"
            )
    assert checked >= 8, "the scan found almost no forms - did the file move?"
    assert not problems, "\n".join(problems)


def _registered_services(tree: ast.Module) -> dict[str, tuple[str, set[str] | None]]:
    """service constant -> (handler function, schema keys), from the registration."""
    schemas: dict[str, set[str] | None] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if isinstance(target, ast.Name) and target.id.startswith("SERVICE_SCHEMA_"):
            schemas[target.id] = _schema_keys(node.value)

    found: dict[str, tuple[str, set[str] | None]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name != "async_register_services":
            continue
        wrappers = {
            item.name: item
            for item in node.body
            if isinstance(item, ast.AsyncFunctionDef)
        }
        for call in ast.walk(node):
            if not isinstance(call, ast.Call) or len(call.args) < 3:
                continue
            name = call.func
            if not (
                (isinstance(name, ast.Name) and name.id.endswith("_service"))
                or (isinstance(name, ast.Attribute) and name.attr == "async_register")
            ):
                continue
            # admin registration passes hass first, the plain one does not
            service, handler = call.args[-2], call.args[-1]
            if not isinstance(service, ast.Name) or not isinstance(handler, ast.Name):
                continue
            schema = next(
                (
                    keyword.value
                    for keyword in call.keywords
                    if keyword.arg == "schema"
                ),
                None,
            )
            keys = None
            if isinstance(schema, ast.Name):
                keys = schemas.get(schema.id)
            # the registered handler is a thin wrapper: follow it to the real one
            target = wrappers.get(handler.id)
            implementation = handler.id
            if target is not None:
                for inner in ast.walk(target):
                    if (
                        isinstance(inner, ast.Call)
                        and isinstance(inner.func, ast.Name)
                        and inner.func.id.startswith("_")
                    ):
                        implementation = inner.func.id
            found[service.id] = (implementation, keys)
    return found


def test_every_key_a_service_reads_is_in_its_schema() -> None:
    """The same trap one layer down: a handler asking for a key nobody declared."""
    tree = ast.parse(SERVICES.read_text(encoding="utf-8"))
    functions = {
        node.name: node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    registered = _registered_services(tree)
    assert len(registered) >= 5, f"the scan found {sorted(registered)}"

    problems: list[str] = []
    for service, (implementation, keys) in registered.items():
        assert keys, f"{service}: no literal schema found"
        function = functions.get(implementation)
        assert function is not None, f"{service}: {implementation} not found"
        undeclared = _reads(function, "call") - keys
        if undeclared:
            problems.append(
                f"{service} ({implementation}) reads {sorted(undeclared)} "
                f"but declares {sorted(keys)}"
            )
    assert not problems, "\n".join(problems)
