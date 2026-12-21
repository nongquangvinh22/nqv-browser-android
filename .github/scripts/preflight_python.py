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
MENU_SCROLL_POLICY_SOURCE_PATH = Path(".github/scripts/menu_scroll_policy.py")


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




def menu_scroll_reject_helper_binding_mutation_self_test(policy_path):
    """Prove the live Dialog-marker fixture owns one reject helper before its first call."""
    try:
        policy_source = policy_path.read_text(encoding="utf-8")
    except OSError as error:
        return [f"{policy_path}: unable to inspect menu-scroll policy source: {error}"]

    try:
        policy_tree = ast.parse(policy_source, filename=str(policy_path))
    except SyntaxError as error:
        return [f"{policy_path}: menu-scroll policy syntax error during reject binding check: {error}"]

    fixture_functions = [
        node for node in policy_tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_run_menu_scroll_diagnostic_fixtures"
    ]
    if len(fixture_functions) != 1:
        return [
            f"{policy_path}: expected one module-level _run_menu_scroll_diagnostic_fixtures; "
            f"found {len(fixture_functions)}"
        ]

    fixture = fixture_functions[0]
    helper_definitions = [
        node for node in fixture.body
        if isinstance(node, ast.FunctionDef) and node.name == "reject"
    ]
    helper_calls = [
        node for node in ast.walk(fixture)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "reject"
    ]
    if len(helper_definitions) != 1:
        return [
            f"{policy_path}: Dialog-marker fixtures must define exactly one in-scope reject helper; "
            f"found {len(helper_definitions)}"
        ]
    if not helper_calls or helper_definitions[0].lineno >= min(call.lineno for call in helper_calls):
        return [f"{policy_path}: reject helper must be defined before every Dialog-marker fixture call"]

    reversed_order_mutation = (
        "def _run_menu_scroll_diagnostic_fixtures():\n"
        "    reject('fixture')\n"
        "    def reject(value):\n"
        "        return value\n"
    )
    mutation_errors = lint(Snippet(
        str(policy_path), 1, "reject-helper-order-mutation", reversed_order_mutation
    ))
    if not any("undefined name 'reject'" in error for error in mutation_errors):
        return [
            f"{policy_path}: reject-helper-order mutation was not rejected for "
            "the expected Pyflakes undefined name 'reject'"
        ]

    print(
        "[preflight][menu-scroll-reject-helper] PASS one in-scope helper precedes its first use; "
        "reversed-order mutation rejected as undefined name 'reject'.",
        flush=True,
    )
    return []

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



def _module_level_assignment_count(tree, identifier):
    count = 0
    for statement in tree.body:
        targets = (
            statement.targets if isinstance(statement, ast.Assign)
            else [statement.target] if isinstance(statement, ast.AnnAssign)
            else []
        )
        for target in targets:
            count += sum(
                isinstance(node, ast.Name)
                and isinstance(node.ctx, ast.Store)
                and node.id == identifier
                for node in ast.walk(target)
            )
    return count


def launcher_runtime_binding_contract_errors(embedded_source, module_source, label):
    """Keep the extracted launcher runtime and its shared policy exports in one binding contract."""
    errors = []
    try:
        embedded_tree = ast.parse(embedded_source, filename=label + ":embedded-launcher")
        module_tree = ast.parse(module_source, filename=label + ":launcher-policy")
    except SyntaxError as error:
        return [f"{label}: launcher dependency contract could not parse source: {error}"]

    regex_imports = [
        alias
        for statement in module_tree.body if isinstance(statement, ast.Import)
        for alias in statement.names
        if alias.name == "re" and alias.asname is None
    ]
    if len(regex_imports) != 1:
        errors.append(
            f"{label}: ui_observation_recovery.py must bind 're' exactly once; "
            f"found {len(regex_imports)}"
        )

    sample_constant = "LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS"
    sample_definitions = _module_level_assignment_count(module_tree, sample_constant)
    if sample_definitions != 1:
        errors.append(
            f"{label}: {sample_constant} must be defined exactly once in "
            f"ui_observation_recovery.py; found {sample_definitions}"
        )

    policy_imports = [
        node for node in embedded_tree.body
        if isinstance(node, ast.ImportFrom) and node.module == "ui_observation_recovery"
    ]
    if len(policy_imports) != 1:
        errors.append(
            f"{label}: embedded launcher runtime must have exactly one "
            f"from ui_observation_recovery import; found {len(policy_imports)}"
        )
    imported_launcher_names = set()
    for statement in policy_imports:
        imported_launcher_names.update(
            alias.name for alias in statement.names if alias.name.startswith("LAUNCHER_")
        )
    loaded_launcher_names = {
        node.id for node in ast.walk(embedded_tree)
        if isinstance(node, ast.Name)
        and isinstance(node.ctx, ast.Load)
        and node.id.startswith("LAUNCHER_")
    }
    missing_imports = sorted(loaded_launcher_names - imported_launcher_names)
    if missing_imports:
        errors.append(
            f"{label}: embedded launcher runtime loads policy name(s) not imported "
            f"from ui_observation_recovery.py: {missing_imports!r}"
        )

    missing_exports = sorted(
        name for name in imported_launcher_names
        if _module_level_assignment_count(module_tree, name) != 1
    )
    if missing_exports:
        errors.append(
            f"{label}: launcher policy import(s) must resolve to exactly one module-level "
            f"constant definition: {missing_exports!r}"
        )
    return errors


def launcher_runtime_binding_mutation_self_test(harness_path, module_path, snippets):
    """Mutate the real launcher imports/exports and prove the shared preflight rejects each break."""
    errors = []
    try:
        module_source = module_path.read_text(encoding="utf-8")
    except OSError as error:
        return [f"Launcher binding self-test could not read live policy source: {error}"]

    candidates = [
        snippet for snippet in snippets
        if "LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS" in snippet.source
    ]
    if len(candidates) != 1:
        return [
            "Launcher binding self-test expected exactly one extracted runtime using "
            "LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS; "
            f"found {len(candidates)}"
        ]
    runtime = candidates[0]
    label = runtime.filename + f":line-{runtime.line}"
    live_contract_errors = launcher_runtime_binding_contract_errors(
        runtime.source, module_source, label
    )
    if live_contract_errors:
        errors.extend(live_contract_errors)
        return errors

    # Mutation 1: dropping the real policy module's import must be caught by Pyflakes
    # even though another, separate shell heredoc imports re.
    regex_import = "import re\n"
    if module_source.count(regex_import) != 1:
        return errors + ["Launcher binding mutation fixture could not isolate the unique 'import re'"]
    module_without_regex = module_source.replace(regex_import, "", 1)
    regex_mutation_errors = lint(
        Snippet(str(module_path), 1, "missing-regex-import-mutation", module_without_regex)
    )
    if not any("undefined name 're'" in item for item in regex_mutation_errors):
        errors.append(
            "Launcher binding mutation escaped: removing ui_observation_recovery.py's "
            "'import re' was not reported as an undefined name"
        )

    # Mutation 2: removing the module constant must fail the cross-file export contract.
    constant_assignment = "LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS = 0.2\n"
    if module_source.count(constant_assignment) != 1:
        return errors + ["Launcher binding mutation fixture could not isolate the sample interval definition"]
    module_without_constant = module_source.replace(constant_assignment, "", 1)
    constant_mutation_errors = launcher_runtime_binding_contract_errors(
        runtime.source, module_without_constant, label + ":missing-constant-mutation"
    )
    if not any(
        "LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS must be defined exactly once" in item
        for item in constant_mutation_errors
    ):
        errors.append(
            "Launcher binding mutation escaped: removing the shared sample interval "
            "definition was not rejected by the cross-file contract"
        )

    # Mutation 3: removing the import from the extracted shell runtime must trigger
    # both the real undefined-name linter and the cross-file binding check.
    import_line = "    LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS,\n"
    if runtime.source.count(import_line) != 1:
        return errors + ["Launcher binding mutation fixture could not isolate the sample interval import"]
    runtime_without_import = runtime.source.replace(import_line, "", 1)
    runtime_mutation_errors = lint(
        Snippet(runtime.filename, runtime.line, "missing-launcher-import-mutation", runtime_without_import)
    )
    if not any(
        "undefined name 'LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS'" in item
        for item in runtime_mutation_errors
    ):
        errors.append(
            "Launcher binding mutation escaped: removing the extracted runtime import "
            "did not produce an undefined-name diagnostic"
        )
    contract_mutation_errors = launcher_runtime_binding_contract_errors(
        runtime_without_import, module_source, label + ":missing-import-mutation"
    )
    if not any(
        "loads policy name(s) not imported" in item
        and "LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS" in item
        for item in contract_mutation_errors
    ):
        errors.append(
            "Launcher binding mutation escaped: cross-file contract accepted a missing policy import"
        )

    # Positive controls: the live shared module and extracted runtime retain their bindings.
    module_lint_errors = lint(
        Snippet(str(module_path), 1, "live-launcher-policy", module_source)
    )
    if any("undefined name 're'" in item for item in module_lint_errors):
        errors.append("Launcher binding positive control still reports 're' undefined")
    runtime_lint_errors = lint(
        Snippet(runtime.filename, runtime.line, "live-launcher-runtime", runtime.source)
    )
    if any(
        "undefined name 'LAUNCHER_READINESS_SAMPLE_INTERVAL_SECONDS'" in item
        for item in runtime_lint_errors
    ):
        errors.append("Launcher binding positive control still reports sample interval undefined")

    if not errors:
        print(
            "[preflight][launcher-runtime-bindings] PASS one shared sample-interval export, "
            "one policy import, and missing re/import/constant mutations rejected.",
            flush=True,
        )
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

    if MENU_SCROLL_POLICY_SOURCE_PATH in {Path(raw_path) for raw_path in args.paths}:
        errors.extend(menu_scroll_reject_helper_binding_mutation_self_test(MENU_SCROLL_POLICY_SOURCE_PATH))

    required_launcher_inputs = {
        Path(".github/scripts/verify-emulator-ui.sh"),
        Path(".github/scripts/ui_observation_recovery.py"),
    }
    if required_launcher_inputs.issubset({Path(raw_path) for raw_path in args.paths}):
        errors.extend(launcher_runtime_binding_mutation_self_test(
            Path(".github/scripts/verify-emulator-ui.sh"),
            Path(".github/scripts/ui_observation_recovery.py"),
            snippets,
        ))

    if errors:
        print("PYTHON PREFLIGHT FAILED:")
        for error in errors:
            print(" - " + error)
        return 1

    print(
        "PYTHON PREFLIGHT PASS: "
        + str(len(snippets))
        + " embedded Python payload(s) compiled; checked undefined-name and unbound-local diagnostics, "
        "module-level use-before-import ordering, launcher cross-module bindings, and preflight mutation self-tests."
    )
    for snippet in snippets:
        print(f"  PASS {snippet.filename}:{snippet.line} ({snippet.kind})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
