"""Contracts between the parts that only meet at runtime.

Two blockers in this project came from glue rather than logic: a form field whose
key did not match what the handler read (the toggle was dead), and a default that
was written down in two files (the service never used it). A behavioural test cannot
see either - the code runs, it just reads the wrong thing. These tests read the
source instead, so a mismatch fails without anyone having to think of the case.
"""

from __future__ import annotations

import ast
import json
import re
import string
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "custom_components" / "spot_of_shade"
CONFIG_FLOW = PACKAGE / "config_flow.py"
SERVICES = PACKAGE / "services.py"
TRANSLATIONS = ("strings.json", "translations/en.json", "translations/de.json")
NOTIFICATIONS = ("notifications/en.json", "notifications/de.json")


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
        if (
            not isinstance(node.func, ast.Attribute)
            or node.func.attr != "async_show_form"
        ):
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
        if (
            not isinstance(node, ast.FunctionDef)
            or node.name != "async_register_services"
        ):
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
    assert len(registered) >= 3, f"the scan found {sorted(registered)}"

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


def _constant_strings() -> dict[str, str]:
    """Map every module-level string constant to its value (``CONF_X`` -> ``x``)."""
    found: dict[str, str] = {}
    for path in (PACKAGE / "const.py", CONFIG_FLOW, SERVICES):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                target, value = node.target, node.value
            elif (
                isinstance(node, ast.Assign)
                and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
            ):
                target, value = node.targets[0], node.value
            else:
                continue
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                found.setdefault(target.id, value.value)
    return found


def _languages() -> dict[str, dict]:
    return {
        name: json.loads((PACKAGE / name).read_text(encoding="utf-8"))
        for name in TRANSLATIONS
    }


def _notifications() -> dict[str, dict]:
    return {
        name: json.loads((PACKAGE / name).read_text(encoding="utf-8"))
        for name in NOTIFICATIONS
    }


def _step_id(step: ast.AST) -> str:
    """The step id an ``async_show_form`` call names, else the function's."""
    for node in ast.walk(step):
        if not isinstance(node, ast.Call):
            continue
        if (
            not isinstance(node.func, ast.Attribute)
            or node.func.attr != "async_show_form"
        ):
            continue
        for keyword in node.keywords:
            if keyword.arg == "step_id" and isinstance(keyword.value, ast.Constant):
                return str(keyword.value.value)
    return step.name[len("async_step_"):]  # type: ignore[attr-defined]


def test_every_form_field_has_a_label_in_every_language() -> None:
    """A schema key without text is rendered as the raw key.

    Home Assistant renders a field as `spread_gaps` when it finds no label for it -
    either because the translation is missing from the file, or because the browser
    still holds an older translation bundle (a hard reload fixes the second case).
    The two look identical on screen, so the file side is what a test can pin.
    """
    values = _constant_strings()
    tree = ast.parse(CONFIG_FLOW.read_text(encoding="utf-8"))
    languages = _languages()
    problems: list[str] = []
    checked = 0
    for owner, step in _steps(tree):
        keys = _form_schema(step)
        if keys is None:
            continue
        step_id = _step_id(step)
        scope = "options" if "Options" in owner else "config"
        fields = [values.get(key, key) for key in keys]
        checked += len(fields)
        for name, data in languages.items():
            entry = data.get(scope, {}).get("step", {}).get(step_id)
            if entry is None:
                problems.append(f"{name}: {scope}.step.{step_id} is missing")
                continue
            labels = entry.get("data", {})
            descriptions = entry.get("data_description", {})
            for field in fields:
                if not labels.get(field):
                    problems.append(
                        f"{name}: {scope}.step.{step_id}.data.{field} has no label"
                    )
                if not descriptions.get(field):
                    problems.append(
                        f"{name}: {scope}.step.{step_id}.data_description.{field} "
                        "has no text"
                    )
    assert checked >= 20, f"the scan found {checked} fields - did the flow move?"
    assert not problems, "\n".join(problems)


def test_every_service_field_has_a_name_in_every_language() -> None:
    """The same for the service fields a user picks in the automation editor."""
    values = _constant_strings()
    registered = _registered_services(ast.parse(SERVICES.read_text(encoding="utf-8")))
    languages = _languages()
    problems: list[str] = []
    checked = 0
    for service, (_implementation, keys) in registered.items():
        assert keys, f"{service}: no literal schema found"
        service_id = values.get(service, service)
        fields = [values.get(key, key) for key in keys]
        checked += len(fields)
        for name, data in languages.items():
            entry = data.get("services", {}).get(service_id, {}).get("fields", {})
            for field in fields:
                if not entry.get(field, {}).get("name"):
                    problems.append(
                        f"{name}: services.{service_id}.fields.{field} has no name"
                    )
    assert checked >= 8, f"the scan found {checked} service fields"
    assert not problems, "\n".join(problems)


#: strings that are identical in both languages on purpose
SAME_IN_BOTH = {
    ("entity", "image", "heatmap", "name"),  # "Heatmap"
    ("entity", "sensor", "status", "name"),  # "Status"
}


def _leaves(node: dict, prefix: tuple[str, ...] = ()) -> dict[tuple[str, ...], str]:
    """Every text in a translation file, keyed by its path."""
    found: dict[tuple[str, ...], str] = {}
    for key, value in node.items():
        path = prefix + (key,)
        if isinstance(value, dict):
            found.update(_leaves(value, path))
        else:
            found[path] = str(value)
    return found


def _placeholders(text: str) -> set[str]:
    return {
        name for _, name, _, _ in string.Formatter().parse(text) if name is not None
    }


def test_every_message_renders_with_its_placeholders() -> None:
    """A message renders without an error and leaves no brace behind.

    This catches malformed fields (``{a b}``, an unclosed brace) and a field
    that was escaped by accident. Whether the *code* fills every field is the
    other direction: the placeholder lock in ``test_flow_texts.py`` pins the step
    texts, and ``test_every_language_names_the_same_placeholders`` catches a
    field that exists in one language only.
    """
    for name, data in _languages().items():
        for path, text in _leaves(data).items():
            try:
                rendered = text.format(**dict.fromkeys(_placeholders(text), "1"))
            except (KeyError, IndexError, ValueError) as err:
                raise AssertionError(f"{name}: {'/'.join(path)}: {err}") from err
            assert "{" not in rendered, f"{name}: {'/'.join(path)}"
            assert "}" not in rendered, f"{name}: {'/'.join(path)}"


def test_every_language_names_the_same_placeholders() -> None:
    """A translation that forgets a field renders it as the raw braces."""
    languages = _languages()
    reference = {
        path: _placeholders(text)
        for path, text in _leaves(languages["strings.json"]).items()
    }
    for name in ("translations/en.json", "translations/de.json"):
        actual = {
            path: _placeholders(text) for path, text in _leaves(languages[name]).items()
        }
        assert set(actual) == set(reference), name
        for path, wanted in reference.items():
            assert actual[path] == wanted, f"{name}: {'/'.join(path)}"


def test_the_german_translation_is_translated() -> None:
    """A German string that is still English is a forgotten translation.

    The exceptions are the terms the UI keeps in English; anything else that is
    identical in both files has to be added here deliberately.
    """
    languages = _languages()
    english = _leaves(languages["translations/en.json"])
    german = _leaves(languages["translations/de.json"])
    identical = {path for path in english if english[path] == german.get(path)}
    assert identical == SAME_IN_BOTH


def test_the_english_translation_matches_strings_json() -> None:
    """`strings.json` is the source; `translations/en.json` is what HA loads.

    The two checks above only look for the presence of a key, so a reworded or
    newly added sentence in one file passes them while English users get the
    stale copy. Parsed, not byte-wise: JSON formatting is not the contract.
    """
    source = json.loads((PACKAGE / "strings.json").read_text(encoding="utf-8"))
    english = json.loads(
        (PACKAGE / "translations" / "en.json").read_text(encoding="utf-8")
    )
    assert english == source


def test_every_notification_renders_with_its_placeholders() -> None:
    """Notification texts follow the same placeholder rules as UI strings."""
    for name, data in _notifications().items():
        for path, text in _leaves(data).items():
            try:
                rendered = text.format(**dict.fromkeys(_placeholders(text), "1"))
            except (KeyError, IndexError, ValueError) as err:
                raise AssertionError(f"{name}: {'/'.join(path)}: {err}") from err
            assert "{" not in rendered, f"{name}: {'/'.join(path)}"
            assert "}" not in rendered, f"{name}: {'/'.join(path)}"


def test_the_german_notifications_are_translated() -> None:
    """Every notification has a German text that is not the English wording."""
    notifications = _notifications()
    english = _leaves(notifications[NOTIFICATIONS[0]])
    german = _leaves(notifications[NOTIFICATIONS[1]])
    assert set(german) == set(english)
    identical = {path for path in english if english[path] == german[path]}
    assert not identical


def test_icon_translations_cover_the_status_icon() -> None:
    """The icon lives in icons.json now, so the file must not drift from the key."""
    icons = json.loads((PACKAGE / "icons.json").read_text())
    assert (
        icons["entity"]["sensor"]["status"]["default"] == "mdi:chart-scatter-plot"
    )


def test_every_download_placeholder_uses_the_helper() -> None:
    """A hand-built link is how the same-origin routing bug came back twice."""
    tree = ast.parse(CONFIG_FLOW.read_text(encoding="utf-8"))
    found = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if isinstance(key, ast.Constant) and key.value == "download":
                    found += 1
                    assert isinstance(value, ast.Call), ast.dump(value)
                    assert _name(value.func) == "download_link", ast.dump(value.func)
        if (
            isinstance(node, ast.Call)
            and _name(node.func) == "_with_name"
        ):
            for keyword in node.keywords:
                if keyword.arg == "download":
                    found += 1
                    assert isinstance(keyword.value, ast.Call), ast.dump(keyword.value)
                    assert _name(keyword.value.func) == "download_link", ast.dump(
                        keyword.value.func
                    )
    assert found == 2


def test_no_direct_voluptuous_imports() -> None:
    """The product validates with probatio; nothing imports the shim name."""
    roots = (PACKAGE, Path(__file__).resolve().parent)
    offenders: list[str] = []
    for root in roots:
        for path in sorted(root.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module:
                    modules = [node.module]
                else:
                    continue
                offenders += [
                    f"{path.name}:{node.lineno}"
                    for module in modules
                    if module.split(".")[0] == "voluptuous"
                ]
    assert not offenders, offenders


_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
RETIRED_GRID_TERMS = re.compile(
    r"(?<![a-z])(?:bin(?:s|ned|ning)?|bucket(?:s|ed|ing)?)(?![a-z])",
    re.IGNORECASE,
)


def _has_retired_grid_term(text: str) -> bool:
    """Match whole words and fragments of compound or camelCase names."""
    return bool(RETIRED_GRID_TERMS.search(_CAMEL_BOUNDARY.sub(" ", text)))


def _docstrings(tree: ast.AST) -> set[int]:
    """Node ids of module, class and function docstrings."""
    found: set[int] = set()
    for node in ast.walk(tree):
        if not isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        ):
            continue
        if not node.body or not isinstance(node.body[0], ast.Expr):
            continue
        value = node.body[0].value
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            found.add(id(value))
    return found


def test_public_names_avoid_retired_grid_terms() -> None:
    """Every non-docstring literal and translation text avoids retired words.

    The glossary retires bin/bucket and their inflections for public names and
    user copy. Internal locals, comments and docstrings may still describe the
    old mechanisms.
    """
    scanned = 0
    problems: list[str] = []
    for path in sorted(PACKAGE.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        docstrings = _docstrings(tree)
        for node in ast.walk(tree):
            if (
                not isinstance(node, ast.Constant)
                or not isinstance(node.value, str)
                or id(node) in docstrings
            ):
                continue
            scanned += 1
            if _has_retired_grid_term(node.value):
                problems.append(
                    f"{path.relative_to(PACKAGE)}:{node.lineno}: {node.value!r}"
                )
    for name, data in _languages().items():
        for leaf, text in _leaves(data).items():
            scanned += 1
            label = ".".join(str(part) for part in leaf)
            if _has_retired_grid_term(label) or _has_retired_grid_term(text):
                problems.append(f"{name}:{label}: {text!r}")
    assert scanned > 100, f"the scan found {scanned} string literals"
    assert not problems, "\n".join(problems)


def test_options_menu_title_has_no_placeholders() -> None:
    """The options menu title is not formatted; {name} would show as an error.

    Home Assistant renders the menu description through formatjs but leaves the
    title fixed. The entry name therefore lives in the description.
    """
    for name, data in _languages().items():
        step = data["options"]["step"]["init"]
        assert "{" not in step["title"], f"{name}: menu title has a placeholder"
        assert "{name}" in step["description"], name
