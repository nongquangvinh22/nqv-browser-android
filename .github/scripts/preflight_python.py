#!/usr/bin/env python3
"""Compile and statically inspect every embedded Python payload in shell/workflow files."""
from __future__ import annotations

import argparse
import ast
import builtins
import io
import re
import textwrap
from contextlib import redirect_stdout
from dataclasses import dataclass
from pathlib import Path

from pyflakes.api import check as pyflakes_check

PYTHON_COMMAND = re.compile(r"(?<![A-Za-z0-9_])python(?:[0-9]+(?:\.[0-9]+)*)?(?![A-Za-z0-9_])")
HEREDOC_MARKER = re.compile(r"<<-?\s*(?P<quote>['\"]?)(?P<tag>[A-Za-z_][A-Za-z0-9_]*)(?P=quote)")
INLINE_COMMAND = re.compile(r"(?:^|\s)-c\s+(?P<quote>['\"])(?P<code>.*?)(?P=quote)")

EMULATOR_HARNESS_SOURCE_PATH = Path(".github/scripts/verify-emulator-ui.sh")
APP_SOURCE_READ = re.compile(r"""Path\(\s*([\'"])([^\'"]+)\1\s*\)\s*\.read_text\s*\(""")
REQUIRED_EMULATOR_APP_SOURCES = {
    "app/src/main/java/vn/nongquangvinh/nqvbrowser/BottomDockLayoutPolicy.kt",
    "app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt",
    "app/src/main/java/vn/nongquangvinh/nqvbrowser/VideoToolbarPreferencePolicy.kt",
    "app/src/debug/assets/nqv-browser-fixture.html",
}


def emulator_app_source_path_errors(harness_path):
    """Validate literal app-source Path(...).read_text() references before emulator setup."""
    try:
        harness_text = harness_path.read_text(encoding="utf-8")
    except OSError as error:
        return [f"{harness_path}: unable to inspect emulator harness: {error}"]

    app_paths = sorted({
        match.group(2)
        for match in APP_SOURCE_READ.finditer(harness_text)
        if match.group(2).startswith("app/src/")
    })
    errors = []
    missing_references = sorted(REQUIRED_EMULATOR_APP_SOURCES - set(app_paths))
    if missing_references:
        errors.append(
            f"{harness_path}: required app-source reads are missing from static contracts: {missing_references!r}"
        )

    java_root = Path("app/src/main/java")
    for raw_path in app_paths:
        source_path = Path(raw_path)
        if raw_path.startswith("app/src/main/java/"):
            try:
                package_parts = source_path.parent.relative_to(java_root).parts
            except ValueError:
                errors.append(f"{harness_path}: invalid Java source root in {raw_path!r}")
            else:
                dotted_parts = [part for part in package_parts if "." in part]
                if dotted_parts:
                    errors.append(
                        f"{harness_path}: Java package path must use slash-separated directories: "
                        f"{raw_path!r} has dotted segment(s) {dotted_parts!r}"
                    )
        if not source_path.is_file():
            errors.append(f"{harness_path}: app source referenced by Path.read_text() does not exist: {raw_path}")

    if not errors:
        print(
            "[preflight][emulator-app-source-paths] PASS "
            f"{len(app_paths)} literal app-source Path(...).read_text() path(s) exist; "
            "Java package directories are slash-separated."
        )
    return errors



@dataclass(frozen=True)
class Snippet:
    filename: str
    line: int
    kind: str
    source: str


class ModuleOrderVisitor(ast.NodeVisitor):
    """Check eager module-level reads against earlier bindings; skip deferred function bodies."""

    def __init__(self):
        self.loads = {}
        self.bindings = {}
        self.comprehension_locals = []

    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load):
            if any(node.id in local_names for local_names in self.comprehension_locals):
                return
            self.loads.setdefault(node.id, node.lineno)
        elif isinstance(node.ctx, (ast.Store, ast.Del)):
            if self.comprehension_locals:
                return
            self.bindings.setdefault(node.id, node.lineno)

    @staticmethod
    def _target_names(target):
        return {
            name.id
            for name in ast.walk(target)
            if isinstance(name, ast.Name) and isinstance(name.ctx, ast.Store)
        }

    def _visit_comprehension(self, generators, value_nodes):
        local_names = set()
        self.comprehension_locals.append(local_names)
        try:
            for generator in generators:
                # The first iterable is evaluated outside the comprehension's local scope;
                # later iterables can refer to targets bound by earlier generators.
                self.visit(generator.iter)
                local_names.update(self._target_names(generator.target))
                for condition in generator.ifs:
                    self.visit(condition)
            for value in value_nodes:
                self.visit(value)
        finally:
            self.comprehension_locals.pop()

    def visit_ListComp(self, node):
        self._visit_comprehension(node.generators, [node.elt])

    def visit_SetComp(self, node):
        self._visit_comprehension(node.generators, [node.elt])

    def visit_GeneratorExp(self, node):
        self._visit_comprehension(node.generators, [node.elt])

    def visit_DictComp(self, node):
        self._visit_comprehension(node.generators, [node.key, node.value])

    def visit_Import(self, node):
        for alias in node.names:
            self.bindings.setdefault(alias.asname or alias.name.split(".", 1)[0], node.lineno)

    def visit_ImportFrom(self, node):
        for alias in node.names:
            if alias.name != "*":
                self.bindings.setdefault(alias.asname or alias.name, node.lineno)

    def visit_FunctionDef(self, node):
        for expression in node.decorator_list:
            self.visit(expression)
        for expression in node.args.defaults + [value for value in node.args.kw_defaults if value is not None]:
            self.visit(expression)
        self.bindings.setdefault(node.name, node.lineno)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node):
        for expression in node.decorator_list + node.bases:
            self.visit(expression)
        for keyword in node.keywords:
            self.visit(keyword.value)
        self.bindings.setdefault(node.name, node.lineno)

    def visit_Lambda(self, node):
        for expression in node.args.defaults + [value for value in node.args.kw_defaults if value is not None]:
            self.visit(expression)

    def visit_ExceptHandler(self, node):
        if node.type is not None:
            self.visit(node.type)
        if node.name:
            self.bindings.setdefault(node.name, node.lineno)
        for statement in node.body:
            self.visit(statement)


def order_errors(tree, filename):
    visitor = ModuleOrderVisitor()
    for statement in tree.body:
        visitor.visit(statement)
    runtime_names = set(dir(builtins)) | {"__name__", "__file__", "__package__", "__doc__"}
    errors = []
    for name, first_load in sorted(visitor.loads.items(), key=lambda pair: pair[1]):
        binding = visitor.bindings.get(name)
        if name not in runtime_names and binding is not None and first_load < binding:
            errors.append(
                f"{filename}:{first_load}: {name!r} is read at module scope before "
                f"its import/assignment at line {binding}"
            )
    return errors


def extract_snippets(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    snippets, errors = [], []
    index = 0
    while index < len(lines):
        match = PYTHON_COMMAND.search(lines[index])
        if match is None:
            index += 1
            continue
        tail = lines[index][match.end():]
        heredoc = HEREDOC_MARKER.search(tail)
        if heredoc:
            delimiter = heredoc.group("tag")
            closing = next((n for n in range(index + 1, len(lines)) if lines[n].strip() == delimiter), None)
            if closing is None:
                errors.append(f"{path}:{index + 1}: missing heredoc terminator {delimiter!r}")
                index += 1
                continue
            source = textwrap.dedent("\n".join(lines[index + 1:closing])).strip("\n") + "\n"
            snippets.append(Snippet(str(path), index + 1, "heredoc", source))
            index = closing + 1
            continue
        inline = INLINE_COMMAND.search(tail)
        if inline:
            snippets.append(Snippet(str(path), index + 1, "inline -c", inline.group("code") + "\n"))
        index += 1
    return snippets, errors


def lint(snippet):
    filename = f"{snippet.filename}:line-{snippet.line}:{snippet.kind}"
    try:
        tree = ast.parse(snippet.source, filename=filename)
        compile(tree, filename, "exec")
    except SyntaxError as error:
        return [f"{filename}:{error.lineno}:{error.offset}: SyntaxError: {error.msg}"]

    errors = order_errors(tree, filename)

    output = io.StringIO()
    with redirect_stdout(output):
        pyflakes_check(snippet.source, filename)
    fatal_text = (
        "undefined name",
        "undefined export",
        "defined in enclosing scope",
        "may be undefined",
        "referenced before assignment",
    )
    for line in output.getvalue().splitlines():
        if any(token in line.lower() for token in fatal_text):
            errors.append(f"{filename}: Pyflakes: {line}")
    return errors


def self_test():
    use_before_import = "result = Path('x')\nfrom pathlib import Path\n"
    try:
        tree = ast.parse(use_before_import, filename="preflight-use-before-import")
    except SyntaxError as error:
        return [f"Preflight self-test fixture syntax error: {error}"]
    if not order_errors(tree, "preflight-use-before-import"):
        return ["Preflight self-test failed to detect a module-level use-before-import NameError"]

    comprehension_tree = ast.parse("values = []\nitems = [node for node in values]\n")
    if order_errors(comprehension_tree, "preflight-comprehension-fixture"):
        return ["Preflight self-test incorrectly treated a comprehension target as a module-level name"]

    undefined = lint(Snippet("preflight-undefined", 1, "fixture", "def f():\n    return missing_name\n"))
    if not any("undefined name" in item.lower() for item in undefined):
        return ["Preflight self-test failed to detect an undefined name (F821)"]

    unbound_source = (
        "def outer():\n"
        "    value = 1\n"
        "    def inner():\n"
        "        print(value)\n"
        "        value = 2\n"
    )
    unbound = lint(Snippet("preflight-unbound", 1, "fixture", unbound_source))
    if not any("local variable" in item.lower() or "referenced before assignment" in item.lower() for item in unbound):
        return ["Preflight self-test failed to detect a closure/local read-before-assignment (F823)"]
    return []


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--paths", nargs="+", required=True)
    args = parser.parse_args()
    snippets, errors = [], self_test()
    for raw_path in args.paths:
        path = Path(raw_path)
        if not path.is_file():
            errors.append(f"{path}: preflight input does not exist")
        elif path.suffix == ".py":
            errors.extend(lint(Snippet(str(path), 1, "source", path.read_text(encoding="utf-8"))))
        else:
            found, extraction_errors = extract_snippets(path)
            snippets.extend(found)
            errors.extend(extraction_errors)

    # This runs in the workflow preflight stage, before Android SDK installation
    # and before the emulator is launched. Keep the harness-level guard as a
    # second line of defence for manual/local execution of the shell harness.
    if any(Path(raw_path) == EMULATOR_HARNESS_SOURCE_PATH for raw_path in args.paths):
        errors.extend(emulator_app_source_path_errors(EMULATOR_HARNESS_SOURCE_PATH))
        contract_path = Path(".github/scripts/readiness_expiry_preflight.py")
        if not contract_path.is_file():
            errors.append(f"{contract_path}: readiness-expiry static preflight module is missing")
        else:
            errors.extend(lint(Snippet(str(contract_path), 1, "source", contract_path.read_text(encoding="utf-8"))))
            from readiness_expiry_preflight import readiness_expiry_preflight_errors
            errors.extend(readiness_expiry_preflight_errors(
                Path("app/src/main/java/vn/nongquangvinh/nqvbrowser/MainActivity.kt")
            ))

    if not snippets:
        errors.append("No embedded Python heredoc or inline payloads were discovered")
    for snippet in snippets:
        errors.extend(lint(snippet))

    if errors:
        print("PYTHON PREFLIGHT FAILED:")
        for error in errors:
            print(" - " + error)
        return 1

    print(
        "PYTHON PREFLIGHT PASS: "
        + str(len(snippets))
        + " embedded Python payload(s) compiled; checked undefined-name and unbound-local diagnostics, "
        "module-level use-before-import ordering, and preflight self-tests."
    )
    for snippet in snippets:
        print(f"  PASS {snippet.filename}:{snippet.line} ({snippet.kind})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
