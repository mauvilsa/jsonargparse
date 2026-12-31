#!/usr/bin/env python3
"""Generate argparse compatibility tests from CPython's test_argparse.py.

This script downloads the test_argparse.py file from the CPython repository,
transforms it to work with jsonargparse, and marks tests with pytest markers
to categorize compatibility differences.

The download is done with the GitHub CLI (gh). When gh is not installed, a test
file that is skipped is generated instead. When gh is installed but not
authenticated, generation fails.

Usage:
    python -m jsonargparse_tests.argparse_tests_generate [--python_version VERSION] [--output_file FILE]

Configuration:
    TestCategories class defines which tests from CPython's test_argparse.py should be marked
    with pytest markers to categorize compatibility differences.

    All marker assignments are declarative. Each category has a consistent structure:
      - classes: List of explicit class names
      - functions: List of explicit method names, qualified as "ClassName.method_name"
      - class_patterns: List of patterns for class names (startswith matching)
      - function_patterns: List of qualified patterns for method names (startswith matching)

    Tests can appear in multiple categories to receive multiple markers.
"""

import ast
import shutil
import subprocess  # nosec B404
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Literal, Union

# ============================================================================
# Test Categorization Configuration
# ============================================================================


class TestCategories:
    """Categorized test marking for argparse compatibility tests."""

    # Marker names for each category
    MARKER_NOT_SUPPORTED = "not_supported"
    MARKER_IMPLEMENTATION_SPECIFIC = "implementation_specific"
    MARKER_INVESTIGATE = "investigate"

    # Category A: Not Supported (intentional deviations from argparse)
    NOT_SUPPORTED: Dict[str, List[str]] = {
        "classes": [
            "TestTypeRegistration",  # type functions must be idempotent, get_my_type in test isn't
            "TestTypeUserDefined",  # conflicts with type hints support, class and subclasses
            "TestTypeClassicClass",  # conflicts with type hints support, class and subclasses
            "TestSetDefaults",  # defaults only for keys that have an action
            "TestGetDefault",  # defaults only for keys that have an action
        ],
        "functions": [
            "TestAddSubparsers.test_abbreviation",  # subcommands
            "TestAddSubparsers.test_alias_invocation",  # subcommands
            "TestAddSubparsers.test_dest",  # subcommands
            "TestAddSubparsers.test_parse_args",  # subcommands
            "TestAddSubparsers.test_parse_args_failures_details",  # subcommands, error message format
            "TestAddSubparsers.test_parse_args_failures_details_custom_usage",  # subcommands, error message format
            "TestAddSubparsers.test_parse_known_args",  # parse_known_args
            "TestAddSubparsers.test_parse_known_args_to_class_namespace",  # parse_known_args
            "TestAddSubparsers.test_required_subparsers_no_destination_error",  # subcommands
            "TestParseKnownArgs.test_mixed",  # parse_known_args
            "TestIntermixedArgs.test_basic",  # parse_known_args
            "TestTypeFunctionCalledOnDefault.test_no_double_type_conversion_of_default",  # only idempotent functions
            "TestBooleanOptionalAction.test_deprecated_init_kw",  # deprecated
            "TestModule.test_deprecated__version__",  # deprecated
            "TestNargsRemainderBoundaries.test_first_positional_in_subparser",  # 3.15.3+ subcommands
            "TestNargsRemainderBoundaries.test_empty_positional_ignores_default",  # 3.15.3+ positional default
        ],
        "class_patterns": [
            "TestFileType",  # deprecated
        ],
        "function_patterns": [
            "TestParentParsers.test_subparser_parents",  # subcommands
            "TestDoubleDash.test_subparser",  # subcommands
        ],
    }

    # Single cases to remove from the successes of a class, because they are intentional deviations
    REMOVED_SUCCESSES: Dict[str, List[str]] = {
        "TestOptionalsChoices": ["-g 03"],  # int with leading zeros
    }

    # Category B: Implementation-specific Tests
    # Tests that rely on argparse internals or specific implementation details
    IMPLEMENTATION_SPECIFIC: Dict[str, List[str]] = {
        "classes": [
            "TestTypeFunctionCallOnlyOnce",  # Type function calling behavior
            "TestHelpVariableExpansion",  # positional with default, useless argparse test?
        ],
        "functions": [
            "TestImportStar.test_all_exports_everything_but_modules",  # Export checking
            "TestActionsReturned.test_misc",  # assert action.type fails
        ],
        "class_patterns": [],
        "function_patterns": [],
    }

    # Category C: Features to investigate
    # Tests that currently fail but might indicate compatibility issues to address
    INVESTIGATE: Dict[str, List[str]] = {
        "classes": [
            "TestArgumentTypeError",  # argparse prints '%(prog)s: error: %(message)s\n', jsonargparse skips prog
            "TestHelpMetavarTypeFormatter",  # FIX! ActionTypeHint metavar as positional obtained action.type.__name__
            "TestPositionalsNargsZeroOrMoreDefault",  # 3.14+ default='bar' not among choices=['a', 'b']
            "TestGroupConstructor",  # FIX! deprecated add_argument_group prefix_chars
        ],
        "functions": [
            "TestExitOnError.test_required_args_n_with_metavar",  # FIX! metavar shown in missing required
            "TestExitOnError.test_required_args_one_or_more_with_metavar",  # FIX! metavar shown in missing required
            "TestExitOnError.test_required_args_with_metavar",  # FIX! metavar shown in missing required
            "TestInvalidAction.test_modified_invalid_action",  # raise ArgumentError/AssertionError instead of TypeError
            "TestColorized.test_help_with_format_specifiers",  # FIX! %(type)s expands to None, action.type=None
            "TestNargsRemainderBoundaries.test_type_conversion_without_choices_validation",  # FIX! REMAINDER type
        ],
        "class_patterns": [],
        "function_patterns": [
            "TestOptionalsActionAppendConstWithDefault.test_successes",
            "TestPositionalsActionAppend.test_failures",
            "TestParserDefaultSuppress.test_successes",  # 3.10-3.11
            "TestParserDefault42.test_successes",  # version action gets argument_default
            "TestPositionalsActionExtend.test_failures",  # 3.13+ _ExtendAction
            "TestOptionalsNargsOptional.test_successes",  # 3.14+ default='84' not among choices=[1, 2]
            "TestPositionalsNargsOptionalDefault.test_successes",  # 3.14+ default=42 not among choices=['a', 'b']
            "TestPositionalsNargsOptionalConvertedDefault.test_successes",  # 3.14+ default='42' not among choices
            "TestNegativeNumber.test_successes",  # 3.14+ FIX! numbers with "_"
        ],
    }

    @classmethod
    def should_mark_class(cls, name: str) -> tuple[bool, list[tuple[str, str]]]:
        """Check if a class should be marked and return (should_mark, [(category, marker_name), ...])."""
        markers = []

        # Check each category
        categories = [
            ("not_supported", cls.NOT_SUPPORTED, cls.MARKER_NOT_SUPPORTED),
            ("implementation_specific", cls.IMPLEMENTATION_SPECIFIC, cls.MARKER_IMPLEMENTATION_SPECIFIC),
            ("investigate", cls.INVESTIGATE, cls.MARKER_INVESTIGATE),
        ]

        for category_name, category_data, marker in categories:
            # Check explicit class names
            if name in category_data.get("classes", []):
                markers.append((f"{category_name}:explicit", marker))

            # Check class patterns (startswith matching)
            for pattern in category_data.get("class_patterns", []):
                if name.startswith(pattern):
                    markers.append((f"{category_name}:{pattern}_pattern", marker))
                    break  # Only match once per category

        return len(markers) > 0, markers

    @classmethod
    def methods_to_mark(cls, class_name: str) -> list[tuple[str, str, list[str], list[str]]]:
        """Get the methods of a class to mark as [(category, marker_name, names, prefixes), ...]."""
        markers = []

        # Check each category
        categories = [
            ("not_supported", cls.NOT_SUPPORTED, cls.MARKER_NOT_SUPPORTED),
            ("implementation_specific", cls.IMPLEMENTATION_SPECIFIC, cls.MARKER_IMPLEMENTATION_SPECIFIC),
            ("investigate", cls.INVESTIGATE, cls.MARKER_INVESTIGATE),
        ]

        for category_name, category_data, marker in categories:
            # Function entries are qualified, i.e. "ClassName.method_name"
            names, prefixes = [
                [entry.split(".", 1)[1] for entry in category_data.get(key, []) if entry.split(".")[0] == class_name]
                for key in ["functions", "function_patterns"]
            ]
            if names or prefixes:
                markers.append((category_name, marker, names, prefixes))

        return markers


# Import replacement code to inject at the top of the test file
IMPORT_REPLACEMENT = """
import pytest
import argparse as _argparse
import jsonargparse
import jsonargparse._core

# Use argparse classes for formatters and other utilities that jsonargparse doesn't override
for attr in [
    "Action",
    "ArgumentTypeError",
    "FileType",
    "RawTextHelpFormatter",
    "RawDescriptionHelpFormatter",
    "ArgumentDefaultsHelpFormatter",
    "MetavarTypeHelpFormatter",
    "HelpFormatter",
    "BooleanOptionalAction",
    "ONE_OR_MORE",
    "OPTIONAL",
    "REMAINDER",
    "SUPPRESS",
    "ZERO_OR_MORE",
]:
    if hasattr(_argparse, attr):
        setattr(jsonargparse, attr, getattr(_argparse, attr))

# Abbreviated options are accepted by argparse, but by default not by jsonargparse
jsonargparse.set_parsing_settings(allow_abbrev=True)

# Shorthand pytest markers for categorizing compatibility differences
not_supported = pytest.mark.not_supported(reason="Intentional deviation from argparse")
implementation_specific = pytest.mark.implementation_specific(reason="Tests argparse internals")
investigate = pytest.mark.investigate(reason="Potential compatibility issue")

# Class decorator to mark methods, including the ones added by a metaclass, by name or name prefix
def mark_methods(marker, names, prefixes):
    def decorator(cls):
        for name, value in list(vars(cls).items()):
            if callable(value) and (name in names or name.startswith(tuple(prefixes))):
                setattr(cls, name, marker(value))
        return cls
    return decorator

class ActionsContainer(jsonargparse._core.ActionsContainer):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.register("action", "parsers", _argparse._SubParsersAction)

class ArgumentGroup(ActionsContainer, jsonargparse._core.ArgumentGroup):
    pass

class ArgumentParser(jsonargparse.ArgumentParser):
    parse_known_args = _argparse.ArgumentParser.parse_known_args
    add_subparsers = _argparse.ArgumentParser.add_subparsers

    def __init__(self, *args, formatter_class=_argparse.HelpFormatter, **kwargs):
        super().__init__(*args, formatter_class=formatter_class, **kwargs)
        self.register("action", "parsers", _argparse._SubParsersAction)

jsonargparse._core.ActionsContainer = ActionsContainer
jsonargparse._core.ArgumentGroup = ArgumentGroup

argparse = jsonargparse
argparse.ArgumentParser = ArgumentParser
"""


I18N_HELPER_IMPORT_REPLACEMENT = """
try:
    from test.support.i18n_helper import TestTranslationsBase, update_translation_snapshots
except ImportError:
    class TestTranslationsBase(unittest.TestCase):
        def setUp(self):
            self.skipTest(\"test.support.i18n_helper unavailable in this Python installation\")

    def update_translation_snapshots(module):
        raise RuntimeError(\"test.support.i18n_helper unavailable in this Python installation\")
"""


GH_UNAVAILABLE_MESSAGE = (
    "The GitHub CLI (gh) is required to download CPython's test_argparse.py. "
    "See https://cli.github.com for how to install it, and run 'gh auth login' "
    "to authenticate."
)

# Generated instead of the tests when gh is not installed, such that test runs
# report a skip instead of failing. A collected test is required because pytest
# exits with a failure status when no tests are collected.
GH_UNAVAILABLE_TESTS = f'''"""Placeholder for the argparse compatibility tests, which could not be generated."""

import pytest


@pytest.mark.skip(reason={GH_UNAVAILABLE_MESSAGE!r})
def test_argparse_compatibility_not_generated():
    pass
'''


# ============================================================================
# AST Transformation
# ============================================================================


class ArgparseTestTransformer(ast.NodeTransformer):
    """Transform CPython's test_argparse.py to work with jsonargparse."""

    def __init__(self):
        self.marked_tests: Dict[str, List[str]] = defaultdict(list)
        self.total_classes = 0
        self.total_functions = 0
        self.marked_classes = 0
        self.marked_functions = 0

    @staticmethod
    def add_marker_decorator(node: Union[ast.ClassDef, ast.FunctionDef], marker_name: str) -> None:
        """Add a pytest marker decorator to a class or function node.

        Args:
            node: AST class or function definition node
            marker_name: Name of the marker (e.g., 'not_supported')
        """
        # Create a simple name decorator: @marker_name
        decorator = ast.Name(id=marker_name, ctx=ast.Load())
        node.decorator_list.append(decorator)

    def visit_ClassDef(self, node: ast.ClassDef) -> Any:
        """Visit class definitions and add markers based on configuration."""
        self.total_classes += 1
        should_mark, markers = TestCategories.should_mark_class(node.name)

        if should_mark:
            self.marked_classes += 1
            # Collect all markers for reporting
            for category, marker_name in markers:
                self.marked_tests[category].append(f"class {node.name}")
            # Apply all marker decorators
            for category, marker_name in markers:
                self.add_marker_decorator(node, marker_name)

        # Mark methods with a class decorator, since some are added at runtime by a metaclass
        for category, marker_name, names, prefixes in TestCategories.methods_to_mark(node.name):
            self.marked_functions += len(names) + len(prefixes)
            for name in names + [f"{prefix}*" for prefix in prefixes]:
                self.marked_tests[category].append(f"function {node.name}.{name}")
            decorator = ast.parse(f"mark_methods({marker_name}, {names!r}, {prefixes!r})", mode="eval").body
            node.decorator_list.append(decorator)

        if node.name in TestCategories.REMOVED_SUCCESSES:
            self.remove_successes(node, TestCategories.REMOVED_SUCCESSES[node.name])

        # Continue visiting child nodes
        return self.generic_visit(node)

    def remove_successes(self, node: ast.ClassDef, cases: List[str]) -> None:
        """Remove cases, given by their arguments string, from the successes list of a class."""
        for stmt in node.body:
            if isinstance(stmt, ast.Assign) and ast.unparse(stmt.targets[0]) == "successes":
                # each element is a tuple (arguments string, expected namespace)
                stmt.value.elts = [case for case in stmt.value.elts if case.elts[0].value not in cases]  # type: ignore[attr-defined]
        self.marked_tests["not_supported:removed_successes"].extend(f"{node.name} {case!r}" for case in cases)

    def visit_FunctionDef(self, node: ast.FunctionDef) -> Any:
        """Count function definitions for reporting."""
        self.total_functions += 1
        return node

    def visit_If(self, node: ast.If) -> Any:
        """Visit if statements and filter out if __name__ == '__main__' block."""
        if isinstance(node.test, ast.Compare):
            left = node.test.left
            if isinstance(left, ast.Name) and left.id == "__name__":
                return None
        return node

    def generate_report(self) -> str:
        """Generate a detailed test marking report."""
        unmarked = self.total_classes + self.total_functions - self.marked_classes - self.marked_functions
        report_lines = [
            "=" * 70,
            "Argparse Compatibility Test Report",
            "=" * 70,
            f"Python Version: {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            "",
            "Statistics:",
            f"  Total Test Classes: {self.total_classes}",
            f"  Total Test Functions: {self.total_functions}",
            f"  Marked Classes: {self.marked_classes}",
            f"  Marked Functions: {self.marked_functions}",
            f"  Unmarked (Compatible): {unmarked}",
            "",
            "Marked Tests by Category:",
            "(Tests marked with pytest markers for categorization)",
        ]

        for reason, tests in sorted(self.marked_tests.items()):
            report_lines.append(f"\n  {reason}: {len(tests)} tests")
            for test in sorted(tests)[:10]:  # Show first 10
                report_lines.append(f"    - {test}")
            if len(tests) > 10:
                report_lines.append(f"    ... and {len(tests) - 10} more")

        report_lines.extend(
            [
                "",
                "=" * 70,
                "",
                "Marker Categories:",
                "  - not_supported: Intentional deviations from argparse",
                "  - implementation_specific: Tests relying on argparse internals",
                "  - investigate: Potential compatibility issues to address",
                "",
                "By default, marked tests are skipped. Run with pytest -m to select specific categories.",
                "Examples:",
                "  pytest -m investigate tests_argparse.py  # Run only investigate tests",
                "  pytest -m 'not not_supported' tests_argparse.py  # Run all except not_supported tests",
                "",
                "To avoid unknown marker warnings, add:  -W ignore::pytest.PytestUnknownMarkWarning",
                "To avoid tracebacks of failed tests, add:  --tb=no",
                "",
            ]
        )

        return "\n".join(report_lines)


def download_test_file(python_version: str, verbose: bool = False) -> str:
    """Download test_argparse.py from CPython repository using the GitHub CLI.

    Args:
        python_version: Python version tag (e.g., "3.12.0")
        verbose: Whether to print verbose output

    Returns:
        Content of test_argparse.py

    Raises:
        RuntimeError: If download fails, e.g. gh not authenticated
    """
    tag = f"v{python_version}"
    endpoint = f"repos/python/cpython/contents/Lib/test/test_argparse.py?ref={tag}"
    command = ["gh", "api", endpoint, "--header", "Accept: application/vnd.github.raw"]

    if verbose:
        print(f"Downloading with: {' '.join(command)}")

    try:
        process = subprocess.run(command, capture_output=True, check=True, timeout=60)  # nosec B603
    except subprocess.CalledProcessError as ex:
        stderr = ex.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"'{' '.join(command)}' failed with status {ex.returncode}: {stderr}") from ex
    except (OSError, subprocess.SubprocessError) as ex:
        raise RuntimeError(f"'{' '.join(command)}' failed: {ex}") from ex

    return process.stdout.decode("utf-8")


def replace_import_in_ast(tree: ast.Module) -> ast.Module:
    """Replace 'import argparse' with IMPORT_REPLACEMENT in the AST.

    Args:
        tree: AST tree

    Returns:
        Modified AST tree
    """
    # Find and replace the import statement
    for i, node in enumerate(tree.body):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "argparse" and alias.asname is None:
                    # Replace with the import replacement code
                    replacement_tree = ast.parse(IMPORT_REPLACEMENT)
                    tree.body[i : i + 1] = replacement_tree.body
                    break
    return tree


def replace_i18n_helper_import_in_ast(tree: ast.Module) -> ast.Module:
    """Replace the i18n helper import with a guarded fallback.

    Python 3.13+ stdlib test.support.i18n_helper can depend on CPython source-tree
    modules that are not installed system-wide. Guard the import so test collection
    still works outside a CPython checkout.

    Args:
        tree: AST tree

    Returns:
        Modified AST tree
    """
    for i, node in enumerate(tree.body):
        if isinstance(node, ast.ImportFrom) and node.module == "test.support.i18n_helper":
            replacement_tree = ast.parse(I18N_HELPER_IMPORT_REPLACEMENT)
            tree.body[i : i + 1] = replacement_tree.body
            break
    return tree


# Like CPython's regrtest, run each test from a temporary directory, since some tests create
# files with fixed names in the working directory, e.g. TestProgName, which would otherwise
# collide when several tox environments run in parallel from the same directory
TEMP_CWD_FIXTURE = """


@pytest.fixture(autouse=True)
def _run_in_temp_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
"""


def transform_test_file(source_code: str) -> tuple[str, ArgparseTestTransformer]:
    """Transform the test file to work with jsonargparse.

    Args:
        source_code: Source code of the original CPython test_argparse.py content

    Returns:
        Tuple of (transformed code, transformer with statistics)
    """
    source_code = source_code.replace("TestHelpFormattingMetaclass", "HelpFormattingMetaclass")
    tree = ast.parse(source_code)

    # Replace import statement in AST
    tree = replace_import_in_ast(tree)
    tree = replace_i18n_helper_import_in_ast(tree)

    # Apply test markers
    transformer = ArgparseTestTransformer()
    transformed_tree = transformer.visit(tree)

    # Fix missing locations (required for code generation)
    ast.fix_missing_locations(transformed_tree)

    # Generate code from transformed AST
    final_code = ast.unparse(transformed_tree) + TEMP_CWD_FIXTURE

    return final_code, transformer


def generate_tests(
    python_version: Union[str, Literal["current"]] = "current",
    keep_original: bool = False,
    output_file: str = "tests_argparse.py",
    verbose: bool = True,
) -> None:
    """Generate argparse compatibility tests.

    Args:
        python_version: Python version to download tests for
        keep_original: Whether to keep the original argparse test file
        output_file: Name of the generated test file to write in the current directory
        verbose: Whether to print verbose output
    """

    def print_verbose(message: str) -> None:
        if verbose:
            print(message)

    if python_version == "current":
        # Use current Python version
        python_version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"

    # Output to current working directory
    output_dir = Path.cwd()
    original_file = output_dir / "argparse_tests_original.py"
    generated_file = output_dir / output_file

    # Check if generated file already exists
    if generated_file.exists():
        print(f"Generated test file already exists: {generated_file}", file=sys.stderr)
        print(f"To regenerate, remove {generated_file} and run this command again.", file=sys.stderr)
        return

    # Without gh there is no way to download, so generate tests that are skipped
    if not shutil.which("gh"):
        print(GH_UNAVAILABLE_MESSAGE, file=sys.stderr)
        print(f"Generating skipped test file: {generated_file}", file=sys.stderr)
        generated_file.write_text(GH_UNAVAILABLE_TESTS)
        return

    # Download test file
    print_verbose(f"Downloading test_argparse.py for Python {python_version}...")
    try:
        source_code = download_test_file(python_version, verbose=verbose)
    except RuntimeError as ex:
        print(f"Failed to download test file: {ex}", file=sys.stderr)
        sys.exit(1)

    # Normalize the original file by parsing and unparsing through AST
    # This ensures both original and transformed files have the same AST-induced changes
    # (quote normalization, comment removal, etc.) so diffs only show actual transformations
    print_verbose("Normalizing original file through AST parse/unparse...")
    try:
        # Parse and unparse to normalize
        tree = ast.parse(source_code)
        ast.fix_missing_locations(tree)
        normalized_code = ast.unparse(tree)
        # Save normalized original
        if keep_original:
            original_file.write_text(normalized_code)
            print_verbose(f"Saved normalized original to: {original_file}")
    except SyntaxError as ex:
        print(f"Error parsing original file: {ex}", file=sys.stderr)
        sys.exit(1)

    # Transform the test file
    print_verbose("Transforming test file...")
    try:
        transformed_code, transformer = transform_test_file(source_code)
    except SyntaxError as ex:
        print(f"Error parsing test file: {ex}", file=sys.stderr)
        sys.exit(1)

    # Validate generated code
    try:
        compile(transformed_code, str(generated_file), "exec")
    except SyntaxError as ex:
        print(f"Error: Generated code has syntax errors: {ex}", file=sys.stderr)
        sys.exit(1)

    # Write generated test file
    generated_file.write_text(transformed_code)
    print_verbose(f"Generated test file: {generated_file}")

    # Generate and print report
    report = transformer.generate_report()
    print_verbose("\n" + report)


if __name__ == "__main__":
    from jsonargparse import auto_cli

    auto_cli(generate_tests)
