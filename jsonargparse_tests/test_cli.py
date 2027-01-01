from __future__ import annotations

import asyncio
import json
import os
from contextlib import redirect_stderr, redirect_stdout, suppress
from dataclasses import asdict, dataclass
from io import StringIO
from pathlib import Path
from typing import Callable, Literal, Optional
from unittest.mock import patch

import pytest

from jsonargparse import CLI, ArgumentParser, add_instantiator, auto_cli, auto_parser, capture_parser, lazy_instance
from jsonargparse._namespace import Namespace
from jsonargparse._optionals import docstring_parser_support
from jsonargparse.typing import final
from jsonargparse_tests.conftest import (
    docstring_parser_v1,
    json_or_yaml_dump,
    json_or_yaml_load,
    skip_if_docstring_parser_unavailable,
    skip_if_yaml_comments_unavailable,
)


def get_cli_stdout(*args, **kwargs) -> str:
    out = StringIO()
    with redirect_stdout(out), suppress(SystemExit), patch.dict(os.environ, {"COLUMNS": "150"}):
        auto_cli(*args, **kwargs)
    return out.getvalue()


def get_cli_stderr(*args, **kwargs) -> str:
    err = StringIO()
    with redirect_stderr(err), pytest.raises(SystemExit):
        auto_cli(*args, **kwargs)
    return err.getvalue()


def simple_main(a1: int = 0, a2: bool = False):
    pass  # pragma: no cover


def test_auto_parser():
    parser = auto_parser(simple_main)
    assert parser.parse_args([]) == Namespace(config=None, a1=0, a2=False)


# failure cases


@pytest.mark.parametrize("cli_fn", [CLI, auto_cli])
@pytest.mark.parametrize("components", [0, [], {"x": 0}])
def test_unexpected_components(cli_fn, components):
    with pytest.raises(ValueError):
        cli_fn(components)


class ConflictingSubcommandKey:
    def subcommand(self, x: int = 0):
        return x  # pragma: no cover


def test_conflicting_subcommand_key():
    with pytest.raises(ValueError) as ctx:
        auto_cli(ConflictingSubcommandKey, args=["subcommand", "--x=1"])
    assert ctx.match("subcommand name can't be the same")


# single function tests


def single_function(a1: float):
    """Description of single_function"""
    return a1


@pytest.mark.parametrize("cli_fn", [CLI, auto_cli])
def test_single_function_return(cli_fn):
    assert cli_fn(single_function, args=["1.2"]) == 1.2


def test_single_function_in_list_no_subcommand():
    assert auto_cli([single_function], args=["1.2"]) == 1.2


def test_single_function_set_defaults():
    def run_cli():
        auto_cli(single_function, set_defaults={"a1": 3.4})

    parser = capture_parser(run_cli)
    assert parser.get_defaults().a1 == 3.4


def test_single_function_help():
    out = get_cli_stdout(single_function, args=["--help"])
    assert "a1" in out
    if docstring_parser_support:
        assert "Description of single_function" in out
    else:
        assert "function single_function" in out


def function_with_config_param(p1: int = 1, config: dict = {}):
    print(f"p1: {p1}, config: {config}")


def test_single_function_with_config_parameter():
    out = get_cli_stdout(function_with_config_param, args=["--p1=2"])
    assert out.strip() == "p1: 2, config: {}"


# callable class tests


class CallableClass:
    """Description of CallableClass"""

    def __call__(self, x: int):
        return x


callable_instance = CallableClass()


def test_callable_instance():
    assert auto_cli(callable_instance, as_positional=False, args=["--x=3"]) == 3


# multiple functions tests


def cmd1(a1: int):
    """Description of cmd1
    Warning: this command deletes the original.

    Args:
        a1: Number of files.
    """
    return a1


def cmd2(a2: str = "X"):
    return a2


def test_multiple_functions_return():
    assert auto_cli([cmd1, cmd2], args=["cmd1", "5"]) == 5
    assert auto_cli([cmd1, cmd2], args=["cmd2", "--a2=Y"]) == "Y"


def test_multiple_functions_set_defaults():
    def run_cli():
        auto_cli([cmd1, cmd2], set_defaults={"cmd2.a2": "Z"})

    parser = capture_parser(run_cli)
    assert parser.parse_args(["cmd2"]).cmd2.a2 == "Z"


def test_multiple_functions_allow_abbrev():
    assert auto_cli([cmd1, cmd2], args=["cmd2", "--a=Y"], allow_abbrev=True) == "Y"
    with redirect_stderr(StringIO()) as err, pytest.raises(SystemExit):
        auto_cli([cmd1, cmd2], args=["cmd2", "--a=Y"])
    assert "--a=Y" in err.getvalue()


def test_multiple_functions_main_help():
    out = get_cli_stdout([cmd1, cmd2], args=["--help"])
    assert "{cmd1,cmd2}" in out


def test_multiple_functions_subcommand_help():
    out = get_cli_stdout([cmd1, cmd2], args=["cmd2", "--help"])
    assert "--a2 A2" in out


@skip_if_docstring_parser_unavailable
def test_cli_docstring_description():
    warning = "Warning: this command deletes the original."
    assert warning not in get_cli_stdout(cmd1, args=["--help"])
    kwargs = {"docstring_description": lambda doc: doc.description}
    assert warning in get_cli_stdout(cmd1, args=["--help"], **kwargs)
    assert warning not in get_cli_stdout(cmd1, args=["--help"], description="Custom help", **kwargs)
    commands = {"files": {"delete": cmd1}}
    summary = get_cli_stdout(commands, args=["files", "--help"], **kwargs)
    assert "Description of cmd1" in summary
    assert warning not in summary
    details = get_cli_stdout(commands, args=["files", "delete", "--help"], **kwargs)
    assert "Description of cmd1" in details
    assert warning in details
    assert "Args:" not in details


def function_with_config_param_in_list(p1: int = 1, config: dict = {}):
    return f"p1: {p1}, config: {config}"


def test_function_in_list_with_config_parameter():
    result = auto_cli(
        [function_with_config_param_in_list, cmd1],
        args=["function_with_config_param_in_list", "--p1=4"],
    )
    assert result == "p1: 4, config: {}"


def conditionalA(foo: int = 1):
    return foo  # pragma: no cover


def conditionalB(bar: int = 2):
    return bar  # pragma: no cover


def conditional_function(fn: "Literal['A', 'B']", *args, **kwargs):  # pragma: no cover
    if fn == "A":
        return conditionalA(*args, **kwargs)
    elif fn == "B":
        return conditionalB(*args, **kwargs)
    raise NotImplementedError(fn)


def test_literal_conditional_function():
    out = get_cli_stdout(conditional_function, args=["--help"])
    assert "Conditional arguments" in out
    assert "--foo FOO             (type: int, default: Conditional<ast-resolver> {1, NOT_ACCEPTED})" in out
    assert "--bar BAR             (type: int, default: Conditional<ast-resolver> {2, NOT_ACCEPTED})" in out


# single class tests


class Class1:
    """Description of Class1"""

    def __init__(self, i1: str):
        self.i1 = i1

    def method1(self, m1: int):
        """Description of method1

        Additional method details.
        """
        return self.i1, m1


@skip_if_docstring_parser_unavailable
def test_cli_method_docstring_description():
    kwargs = {"docstring_description": lambda doc: doc.description}
    assert "Additional method details" not in get_cli_stdout(Class1, args=["--help"], **kwargs)
    assert "Additional method details" in get_cli_stdout(Class1, args=["x", "method1", "--help"], **kwargs)


def test_single_class_return():
    assert auto_cli(Class1, args=["0", "method1", "2"]) == ("0", 2)
    assert auto_cli(Class1, args=['--config={"i1": "3", "method1": {"m1": 4}}']) == ("3", 4)
    assert auto_cli(Class1, args=["5", "method1", '--config={"m1": 6}']) == ("5", 6)


def test_single_class_return_instance():
    result = auto_cli(Class1, return_instance=True, args=["0"])
    assert isinstance(result, Class1)
    assert result.i1 == "0"
    result = auto_cli(Class1, return_instance=True, args=['--config={"i1": "3"}'])
    assert isinstance(result, Class1)
    assert result.i1 == "3"


def test_single_class_missing_required_init():
    assert "the following arguments are required: i1" in get_cli_stderr(
        Class1, args=['--config={"method1": {"m1": 2}}']
    )


def test_single_class_invalid_method_parameter():
    assert 'key "m1"' in get_cli_stderr(Class1, args=['--config={"i1": "0", "method1": {"m1": "A"}}'])


def test_single_class_main_help():
    out = get_cli_stdout(Class1, args=["--help"])
    assert " i1" in out
    if docstring_parser_support:
        assert "Description of Class1" in out
        assert "Description of method1" in out
    else:
        assert "function Class1.method1" in out


def test_single_class_subcommand_help():
    out = get_cli_stdout(Class1, args=["x", "method1", "--help"])
    assert " m1" in out
    if docstring_parser_support:
        assert "Description of method1" in out


def test_single_class_main_help_return_instance():
    out = get_cli_stdout(Class1, args=["--help"], return_instance=True)
    assert " i1" in out
    assert "method1" not in out


class MalformedMethodDocstring:
    def method1(self, m1: int):
        """Description of method1

        Args:
            m1 without a colon
        """


@skip_if_docstring_parser_unavailable
def test_single_class_help_docstring_parse_error():
    out = get_cli_stdout(MalformedMethodDocstring, args=["method1", "--help"])
    assert "m1" in out
    assert ("Description of method1" in out) is docstring_parser_v1


def test_single_class_print_config_after_subcommand():
    out = get_cli_stdout(Class1, args=["0", "method1", "2", "--print_config"])
    assert json_or_yaml_load(out) == {"m1": 2}


def test_single_class_print_config_before_subcommand():
    out = get_cli_stdout(Class1, args=["--print_config", "0", "method1", "2"])
    cfg = json_or_yaml_load(out)
    assert cfg == {"i1": "0", "method1": {"m1": 2}}


class MethodWithConfigParam:
    def cmd(self, p1: int = 1, config: dict = {}):
        print(f"p1: {p1}, config: {config}")


def test_method_with_config_parameter():
    out = get_cli_stdout(MethodWithConfigParam, args=["cmd"])
    assert out.strip() == "p1: 1, config: {}"


class ClassWithConfigInitParam:
    def __init__(self, config: dict = {}):
        self.config = config

    def cmd(self, p1: int = 1):
        print(f"p1: {p1}, config: {self.config}")


def test_single_class_with_config_init_parameter():
    out = get_cli_stdout(ClassWithConfigInitParam, args=["cmd", "--p1=3"])
    assert out.strip() == "p1: 3, config: {}"


class WithProperty:
    def __init__(self, num: int = 1):
        self._num = num

    @property
    def prop(self):
        """Description of property"""
        return self._num + 1


def test_class_property_value():
    assert auto_cli(WithProperty, args=["--num=2", "prop"]) == 3
    if docstring_parser_support:
        help_str = get_cli_stdout(WithProperty, args=["--help"])
        assert "Description of property" in help_str
        help_str = get_cli_stdout(WithProperty, args=["prop", "--help"])
        assert "Description of property" in help_str


# positional-only and var-positional parameters tests


def function_positional_only(a: int, /, b: str = "-"):
    return a, b


def function_var_positional(first: int, *rest: float, flag: bool = False):
    return first, rest, flag


class PositionalOnlyAndVarPositional:
    def __init__(self, x: int, /, *extra: str):
        self.x = x
        self.extra = extra

    def method(self, a: int, /, *rest: int):
        return self.x, self.extra, a, rest


def test_function_positional_only():
    assert auto_cli(function_positional_only, args=["1"]) == (1, "-")


def test_function_var_positional():
    assert auto_cli(function_var_positional, args=["1", "2.5", "3"]) == (1, (2.5, 3.0), False)
    assert auto_cli(function_var_positional, args=["1", "--flag=true"]) == (1, (), True)
    config = '--config={"first": 1, "rest": [2.5]}'
    assert auto_cli(function_var_positional, args=[config]) == (1, (2.5,), False)
    assert auto_cli(function_var_positional, args=[config, "1", "3"]) == (1, (3.0,), False)
    assert auto_cli(function_var_positional, as_positional=False, args=[config]) == (1, (2.5,), False)
    help_str = get_cli_stdout(function_var_positional, args=["--help"])
    assert "first [rest ...]" in help_str


def test_class_positional_only_and_var_positional():
    args = ["--x=1", '--extra=["a"]', "method", "--a=2", "--rest=[3,4]"]
    assert auto_cli(PositionalOnlyAndVarPositional, as_positional=False, args=args) == (1, ("a",), 2, (3, 4))
    obj = auto_cli(PositionalOnlyAndVarPositional, args=["1", "a", "b"], return_instance=True)
    assert (obj.x, obj.extra) == (1, ("a", "b"))


def test_class_var_positional_and_subcommands_unsupported():
    with pytest.raises(ValueError) as ctx:
        auto_parser(PositionalOnlyAndVarPositional)
    ctx.match("'extra' accepts a variable number of values")
    ctx.match("as_positional=False")


def test_subcommands_positional_only_and_var_positional():
    components = {"fn": {"po": function_positional_only}, "cls": PositionalOnlyAndVarPositional}
    assert auto_cli(components, as_positional=False, args=["fn", "po", "--a=1"]) == (1, "-")
    assert auto_cli(components, as_positional=False, args=["cls", "--x=1", "method", "--a=2"]) == (1, (), 2, ())


# function and class tests


class Cmd2:
    def __init__(self, i1: str = "d"):
        """Description of Cmd2"""
        self.i1 = i1

    def method1(self, m1: float):
        return self.i1, m1

    def method2(self, m2: int = 0):
        """Description of method2"""
        return self.i1, m2

    def method3(self):
        return "Cmd2.method3"


def cmd3():
    return "cmd3"


@pytest.mark.parametrize(
    ["expected", "args"],
    [
        (5, ["cmd1", "5"]),
        (("d", 1.2), ["Cmd2", "method1", "1.2"]),
        (("b", 3), ["Cmd2", "--i1=b", "method2", "--m2=3"]),
        (4, ['--config={"cmd1": {"a1": 4}}']),
        (("a", 4.5), ['--config={"Cmd2": {"i1": "a", "method1": {"m1": 4.5}}}']),
        (("c", 6.7), ["Cmd2", "--i1=c", "method1", '--config={"m1": 6.7}']),
        (("d", 8.9), ["Cmd2", '--config={"method1": {"m1": 8.9}}']),
        ("Cmd2.method3", ["Cmd2", "method3"]),
        ("cmd3", ["cmd3"]),
    ],
)
def test_function_and_class_return(expected, args):
    assert expected == auto_cli([cmd1, Cmd2, cmd3], args=args)


def test_function_and_class_main_help():
    out = get_cli_stdout([cmd1, Cmd2, cmd3], args=["--help"])
    assert "{cmd1,Cmd2,cmd3}" in out
    assert "function cmd3" in out
    if docstring_parser_support:
        assert "Description of cmd1" in out
        assert "Description of Cmd2" in out
    else:
        assert "function cmd1" in out
        assert ".test_cli.Cmd2" in out


def test_function_and_class_subcommand_help():
    out = get_cli_stdout([cmd1, Cmd2, cmd3], args=["Cmd2", "--help"])
    assert "{method1,method2,method3}" in out
    if docstring_parser_support:
        assert "Description of Cmd2:" in out
        assert "Description of method2" in out
    else:
        assert "function Cmd2.method2" in out


def test_function_and_class_subsubcommand_help():
    out = get_cli_stdout([cmd1, Cmd2, cmd3], args=["Cmd2", "method2", "--help"])
    assert "--m2 M2" in out
    if docstring_parser_support:
        assert "Description of method2" in out


def test_function_and_class_print_config_after_subsubcommand():
    out = get_cli_stdout([cmd1, Cmd2, cmd3], args=["Cmd2", "method2", "--print_config"])
    assert json_or_yaml_load(out) == {"m2": 0}


def test_function_and_class_print_config_in_between_subcommands():
    out = get_cli_stdout([cmd1, Cmd2, cmd3], args=["Cmd2", "--print_config", "method2"])
    assert json_or_yaml_load(out) == {"i1": "d", "method2": {"m2": 0}}


def test_function_and_class_print_config_before_subcommands():
    out = get_cli_stdout([cmd1, Cmd2, cmd3], args=["--print_config", "Cmd2", "method2"])
    assert json_or_yaml_load(out) == {"Cmd2": {"i1": "d", "method2": {"m2": 0}}}


@skip_if_yaml_comments_unavailable
def test_function_and_class_print_config_comments():
    out = get_cli_stdout([cmd1, Cmd2, cmd3], args=["--print_config=comments", "Cmd2", "method2"])
    assert "# Description of Cmd2" in out
    assert "# Description of method2" in out


def test_function_and_class_method_without_parameters():
    out = get_cli_stdout([cmd1, Cmd2, cmd3], args=["Cmd2", "method3", "--help"])
    assert "--config" not in out


def test_function_and_class_function_without_parameters():
    out = get_cli_stdout([cmd1, Cmd2, cmd3], args=["cmd3", "--help"])
    assert "--config" not in out


# class without methods tests


@dataclass
class SettingsClass:
    p1: str
    p2: int = 3


def test_dataclass_without_methods_response():
    settings = auto_cli(SettingsClass, args=["--p1=x", "--p2=0"], as_positional=False)
    assert isinstance(settings, SettingsClass)
    assert asdict(settings) == {"p1": "x", "p2": 0}


def test_dataclass_without_methods_parser_groups():
    parser = capture_parser(lambda: auto_cli(SettingsClass, args=[], as_positional=False))
    assert parser.groups == {}


# call-scoped instantiators tests


class ScopedInjected:
    def __init__(self, value: int = 1):
        self.value = value


def scoped_instantiator(cls, *args, **kwargs):
    instance = cls(*args, **kwargs)
    instance.instantiator = "scoped"
    return instance


def use_injected(injected: ScopedInjected):
    return injected


def test_call_scoped_instantiators_single_component():
    injected = auto_cli(
        use_injected,
        args=[f"--injected={__name__}.ScopedInjected", "--injected.value=2"],
        as_positional=False,
        instantiators=[(scoped_instantiator, ScopedInjected, True)],
    )
    assert isinstance(injected, ScopedInjected)
    assert injected.value == 2
    assert injected.instantiator == "scoped"


def test_call_scoped_instantiators_multiple_components():
    injected = auto_cli(
        [use_injected, single_function],
        args=["use_injected", f"--injected={__name__}.ScopedInjected"],
        as_positional=False,
        instantiators=[(scoped_instantiator, ScopedInjected, True)],
    )
    assert isinstance(injected, ScopedInjected)
    assert injected.instantiator == "scoped"


def test_call_scoped_instantiators_parser_class_instantiate_override():
    class InstantiateOverride(ArgumentParser):
        def instantiate(self, cfg, instantiate_groups=True):
            return super().instantiate(cfg, instantiate_groups=instantiate_groups)

    assert auto_cli(single_function, args=["1.5"], parser_class=InstantiateOverride) == 1.5
    injected = auto_cli(
        use_injected,
        args=[f"--injected={__name__}.ScopedInjected"],
        as_positional=False,
        parser_class=InstantiateOverride,
        instantiators=[(scoped_instantiator, ScopedInjected, True)],
    )
    assert injected.instantiator == "scoped"


class ScopedComponent:
    def __init__(self, value: int = 1):
        self.value = value

    def method(self):
        return self


def test_call_scoped_instantiators_class_component_return_instance():
    instance = auto_cli(
        ScopedComponent,
        args=["--value=2"],
        return_instance=True,
        instantiators=[(scoped_instantiator, ScopedComponent, True)],
    )
    assert isinstance(instance, ScopedComponent)
    assert instance.value == 2
    assert instance.instantiator == "scoped"


def test_call_scoped_instantiators_class_component_method():
    instance = auto_cli(
        ScopedComponent,
        args=["--value=2", "method"],
        instantiators=[(scoped_instantiator, ScopedComponent, True)],
    )
    assert isinstance(instance, ScopedComponent)
    assert instance.value == 2
    assert instance.instantiator == "scoped"


def instantiate_in_own_parser(value: int = 1):
    parser = ArgumentParser(exit_on_error=False)
    parser.add_argument("--injected", type=ScopedInjected)
    return parser.instantiate(parser.parse_args([f"--injected={__name__}.ScopedInjected"])).injected


def test_call_scoped_instantiators_not_used_by_other_parsers_in_component():
    injected = auto_cli(
        instantiate_in_own_parser,
        args=[],
        instantiators=[(scoped_instantiator, ScopedInjected, True)],
    )
    assert isinstance(injected, ScopedInjected)
    assert not hasattr(injected, "instantiator")


def test_global_instantiator_class_component(clear_instantiators):
    add_instantiator(scoped_instantiator, ScopedComponent)
    instance = auto_cli(ScopedComponent, args=["method"])
    assert instance.instantiator == "scoped"


# named components tests


def test_named_components_shallow():
    components = {"cmd1": single_function, "cmd2": callable_instance}
    assert auto_cli(components, args=["cmd1", "3.4"]) == 3.4
    assert auto_cli(components, as_positional=False, args=["cmd2", "--x=5"]) == 5
    out = get_cli_stdout(components, args=["--help"])
    if docstring_parser_support:
        assert "Description of single_function" in out
        assert "Description of CallableClass" in out


def test_named_components_deep():
    components = {
        "lv1_a": {
            "_help": "Description of lv1_a",
            "lv2_x": single_function,
            "lv2_y": {"_help": "Description of lv2_y", "lv3_p": callable_instance},
        },
        "lv1_b": {
            "_help": "Description of lv1_b",
            "lv2_z": {
                "_help": "Description of lv2_z",
                "lv3_q": Class1,
            },
        },
    }
    kw = {"as_positional": False}
    out = get_cli_stdout(components, args=["--help"], **kw)
    assert " {lv1_a,lv1_b} ..." in out
    assert "Description of lv1_a" in out
    assert "Description of lv1_b" in out
    out = get_cli_stdout(components, args=["lv1_a", "--help"], **kw)
    assert " {lv2_x,lv2_y} ..." in out
    assert "Description of lv1_a" in out
    if docstring_parser_support:
        assert "Description of single_function" in out
    assert "Description of lv2_y" in out
    out = get_cli_stdout(components, args=["lv1_a", "lv2_x", "--help"], **kw)
    assert " --a1 A1" in out
    if docstring_parser_support:
        assert "Description of single_function" in out
    out = get_cli_stdout(components, args=["lv1_a", "lv2_y", "--help"], **kw)
    assert " {lv3_p} ..." in out
    assert "Description of lv2_y" in out
    if docstring_parser_support:
        assert "Description of CallableClass" in out
    out = get_cli_stdout(components, args=["lv1_a", "lv2_y", "lv3_p", "--help"], **kw)
    assert " --x X" in out
    if docstring_parser_support:
        assert "Description of CallableClass" in out
    out = get_cli_stdout(components, args=["lv1_b", "--help"], **kw)
    assert " {lv2_z} ..." in out
    assert "Description of lv1_b" in out
    assert "Description of lv2_z" in out
    out = get_cli_stdout(components, args=["lv1_b", "lv2_z", "--help"], **kw)
    assert " {lv3_q} ..." in out
    assert "Description of lv2_z" in out
    if docstring_parser_support:
        assert "Description of Class1" in out
    out = get_cli_stdout(components, args=["lv1_b", "lv2_z", "lv3_q", "--help"], **kw)
    assert " {method1} ..." in out
    if docstring_parser_support:
        assert "Description of Class1" in out
        assert "Description of method1" in out
    out = get_cli_stdout(components, args=["lv1_b", "lv2_z", "lv3_q", "method1", "--help"], **kw)
    assert " --m1 M1" in out
    if docstring_parser_support:
        assert "Description of method1" in out

    assert auto_cli(components, args=["lv1_a", "lv2_x", "--a1=5.6"], **kw) == 5.6
    assert auto_cli(components, args=["lv1_a", "lv2_y", "lv3_p", "--x=7"], **kw) == 7
    assert auto_cli(components, args=["lv1_b", "lv2_z", "lv3_q", "--i1=w", "method1", "--m1=9"], **kw) == ("w", 9)


def test_named_components_deep_return_instance():
    components = {"lv1_b": {"lv2_z": {"lv3_q": Class1}}}
    result = auto_cli(components, args=["lv1_b", "lv2_z", "lv3_q", "--i1=w"], as_positional=False, return_instance=True)
    assert isinstance(result, Class1)
    assert result.i1 == "w"


# config file tests


class A:
    def __init__(self, p1: str = "a default"):
        self.p1 = p1


class B:
    def __init__(self, a: A = A()):
        self.a = a


class C:
    def __init__(self, a: A = lazy_instance(A), b: Optional[B] = None):
        self.a = a
        self.b = b

    def cmd_a(self):
        print(self.a.p1)

    def cmd_b(self):
        if self.b:
            print(self.b.a.p1)


def test_subclass_type_config_file(tmp_cwd):
    a_conf = {"class_path": f"{__name__}.A", "init_args": {"p1": "a yaml"}}
    Path("config.yaml").write_text(json_or_yaml_dump({"a": "a.yaml"}))
    Path("a.yaml").write_text(json_or_yaml_dump(a_conf))

    out = get_cli_stdout(C, args=["--config=config.yaml", "cmd_a"])
    assert out == "a yaml\n"

    out = get_cli_stdout(C, args=["cmd_a", "--help"])
    assert "--config" not in out

    b_conf = {"class_path": f"{__name__}.B", "init_args": {"a": "a.yaml"}}
    Path("config.yaml").write_text(json_or_yaml_dump({"a": "a.yaml", "b": "b.yaml"}))
    Path("b.yaml").write_text(json_or_yaml_dump(b_conf))

    out = get_cli_stdout(C, args=["--config=config.yaml", "cmd_b"])
    assert out == "a yaml\n"


@final
class BF:
    def __init__(self, a: A):
        self.a = a


def run_bf(b: BF):
    return b.a.p1


def test_final_and_subclass_type_config_file(tmp_cwd):
    a_conf = {"class_path": f"{__name__}.A", "init_args": {"p1": "a yaml"}}
    Path("config.yaml").write_text(json_or_yaml_dump({"b": "b.yaml"}))
    Path("b.yaml").write_text(json_or_yaml_dump({"a": "a.yaml"}))
    Path("a.yaml").write_text(json_or_yaml_dump(a_conf))

    out = auto_cli(run_bf, args=["--config=config.yaml"])
    assert out == "a yaml"


# async tests


async def run_async(time: float = 0.1):
    await asyncio.sleep(time)
    return "done"


def test_async_function():
    assert auto_cli(run_async, args=["--time=0.0"]) == "done"


class AsyncMethod:
    def __init__(self, time: float = 0.1, require_async: bool = False):
        self.time = time
        if require_async:
            self.loop = asyncio.get_event_loop()

    async def run(self):
        await asyncio.sleep(self.time)
        return "done"


def test_async_method():
    assert auto_cli(AsyncMethod, args=["--time=0.0", "run"]) == "done"


async def run_async_instance(cls: Callable[[], AsyncMethod]):
    return await cls().run()


def test_async_instance():
    config = {
        "cls": {
            "class_path": f"{__name__}.AsyncMethod",
            "init_args": {"time": 0.0, "require_async": True},
        }
    }
    assert auto_cli(run_async_instance, args=[f"--config={json.dumps(config)}"]) == "done"
