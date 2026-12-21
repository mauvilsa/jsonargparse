import json
import os
import re
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional, TypedDict, Union
from unittest.mock import patch
from uuid import UUID
from warnings import catch_warnings

import pytest

from jsonargparse import SUPPRESS, ActionYesNo, ArgumentError, ArgumentParser, Namespace, Unset, set_parsing_settings
from jsonargparse._common import _UnsetType, get_parsing_setting
from jsonargparse._typehints import UnvalidatedType
from jsonargparse_tests.conftest import (
    capture_logs,
    get_parse_args_stdout,
    get_parser_help,
    json_or_yaml_load,
)
from jsonargparse_tests.test_typehints import Optimizer


@pytest.fixture(autouse=True)
def auto_patch_parsing_settings():
    with patch.dict("jsonargparse._common.parsing_settings"):
        yield


def test_get_parsing_setting_failure():
    with pytest.raises(ValueError, match="Unknown parsing setting"):
        get_parsing_setting("unknown_setting")


# allow_abbrev


def test_set_allow_abbrev_failure():
    with pytest.raises(ValueError, match="allow_abbrev must be a boolean"):
        set_parsing_settings(allow_abbrev="invalid")


def test_allow_abbrev_disabled_by_default(parser):
    parser.add_argument("--max_epochs", type=int)
    assert parser.allow_abbrev is False
    with pytest.raises(ArgumentError, match="--max"):
        parser.parse_args(["--max", "3"])


def test_allow_abbrev_setting(parser):
    parser.add_argument("--max_epochs", type=int)
    set_parsing_settings(allow_abbrev=True)
    assert parser.parse_args(["--max", "3"]).max_epochs == 3


def test_allow_abbrev_env_var(parser, monkeypatch):
    parser.add_argument("--max_epochs", type=int)
    monkeypatch.setenv("JSONARGPARSE_ALLOW_ABBREV", "true")
    assert parser.parse_args(["--max", "3"]).max_epochs == 3
    set_parsing_settings(allow_abbrev=True)
    monkeypatch.setenv("JSONARGPARSE_ALLOW_ABBREV", "false")
    assert parser.allow_abbrev is False


def test_allow_abbrev_parser_takes_precedence(monkeypatch):
    set_parsing_settings(allow_abbrev=True)
    monkeypatch.setenv("JSONARGPARSE_ALLOW_ABBREV", "true")
    parser = ArgumentParser(exit_on_error=False, allow_abbrev=False)
    parser.add_argument("--max_epochs", type=int)
    with pytest.raises(ArgumentError, match="--max"):
        parser.parse_args(["--max", "3"])
    parser.allow_abbrev = None
    assert parser.parse_args(["--max", "3"]).max_epochs == 3


def test_allow_abbrev_invalid(parser):
    with pytest.raises(ValueError, match="allow_abbrev expects a boolean or None"):
        parser.allow_abbrev = "invalid"


# validate_defaults


def test_set_validate_defaults_failure():
    with pytest.raises(ValueError, match="validate_defaults must be a boolean"):
        set_parsing_settings(validate_defaults="invalid")


def test_validate_defaults_success(parser):
    set_parsing_settings(validate_defaults=True)

    parser.add_argument("--config", action="config")
    parser.add_argument("--num", type=int, default=1)
    parser.add_argument("--untyped", default=2)


def test_validate_defaults_failure(parser):
    set_parsing_settings(validate_defaults=True)

    with pytest.raises(ValueError, match="Default value is not valid:"):
        parser.add_argument("--num", type=int, default="x")


@dataclass
class DataWithDefault:
    param: str = "foo"


def test_validate_defaults_dataclass(parser):
    set_parsing_settings(validate_defaults=True)

    added_args = parser.add_class_arguments(DataWithDefault)
    assert added_args == ["param"]


# parse_optionals_as_positionals


def test_set_parse_optionals_as_positionals_failure():
    with pytest.raises(ValueError, match="parse_optionals_as_positionals must be a boolean"):
        set_parsing_settings(parse_optionals_as_positionals="invalid")


def test_parse_optionals_as_positionals_simple(parser, logger, subtests):
    set_parsing_settings(parse_optionals_as_positionals=True)

    parser.add_argument("p1", type=Optional[Literal["p1"]])
    parser.add_argument("--o1", type=Optional[int])
    parser.add_argument("--flag", default=False, nargs=0, action=ActionYesNo)
    parser.add_argument("--o2", type=Optional[Literal["o2"]])
    parser.add_argument("--o3")

    with subtests.test("help"):
        help_str = get_parser_help(parser)
        assert " p1 [o1 [o2 [o3]]]" in help_str
        assert "extra positionals are parsed as optionals in the order shown above" in help_str

    with subtests.test("no extra positionals"):
        cfg = parser.parse_args(["--o2=o2", "--o1=1", "p1"])
        assert cfg == Namespace(p1="p1", o1=1, o2="o2", o3=None, flag=False)

    with subtests.test("one extra positional"):
        cfg = parser.parse_args(["--o2=o2", "p1", "2"])
        assert cfg == Namespace(p1="p1", o1=2, o2="o2", o3=None, flag=False)

    with subtests.test("two extra positionals"):
        cfg = parser.parse_args(["p1", "3", "o2"])
        assert cfg == Namespace(p1="p1", o1=3, o2="o2", o3=None, flag=False)

    with subtests.test("three extra positionals"):
        cfg = parser.parse_args(["p1", "3", "o2", "v3"])
        assert cfg == Namespace(p1="p1", o1=3, o2="o2", o3="v3", flag=False)

    with subtests.test("given both as positional and by name"):
        with pytest.raises(ArgumentError, match='"o1" given both as --o1 and as positional value "3"'):
            parser.parse_args(["p1", "3", "o2", "--o1=4"])

    with subtests.test("by name in namespace of previous parse"):
        cfg = parser.parse_args(["p1", "--o1=4"])
        cfg = parser.parse_args(["p1", "5"], namespace=cfg)
        assert cfg == Namespace(p1="p1", o1=5, o2=None, o3=None, flag=False)

    with subtests.test("extra positionals invalid values"):
        with pytest.raises(ArgumentError) as ex:
            parser.parse_args(["p1", "o2", "5"])
        assert re.match('Parser key "o1".*Got value: o2', ex.value.message, re.DOTALL)
        assert "Source: command line argument o1" in ex.value.message

        with pytest.raises(ArgumentError) as ex:
            parser.parse_args(["p1", "6", "invalid"])
        assert re.match('Parser key "o2".*Got value: invalid', ex.value.message, re.DOTALL)

    parser.logger = logger
    with subtests.test("unrecognized arguments"):
        with capture_logs(logger) as logs:
            with pytest.raises(ArgumentError, match="unrecognized arguments: --unk=x"):
                parser.parse_args(["--unk=x"])
        assert "unrecognized arguments: --unk=x" in logs.getvalue()

    with subtests.test("mixed unrecognized"):
        with capture_logs(logger) as logs:
            with pytest.raises(ArgumentError, match="unrecognized arguments: --unexpected arg xyz"):
                parser.parse_args(["p1", "3", "--unexpected", "arg", "xyz"])
        assert "unrecognized arguments: --unexpected arg xyz" in logs.getvalue()


def test_parse_optionals_as_positionals_unrecognized_option(parser, subtests):
    set_parsing_settings(parse_optionals_as_positionals=True)

    parser.add_argument("name")
    parser.add_argument("--option")
    parser.add_argument("--o1", type=int)

    with subtests.test("before positional values"):
        with pytest.raises(ArgumentError) as ex:
            parser.parse_args(["name", "--option", "value", "--mistake", "something"])
        assert ex.value.message == "unrecognized arguments: --mistake something"

    with subtests.test("with value of positional type"):
        with pytest.raises(ArgumentError) as ex:
            parser.parse_args(["name", "--mistake=1"])
        assert ex.value.message == "unrecognized arguments: --mistake=1"

    with subtests.test("negative number is a value"):
        cfg = parser.parse_args(["name", "x", "-2"])
        assert cfg == Namespace(name="name", option="x", o1=-2)


def test_parse_optionals_as_positionals_separator(parser, subtests):
    set_parsing_settings(parse_optionals_as_positionals=True)

    parser.add_argument("name")
    parser.add_argument("--o1")
    parser.add_argument("--o2")

    with subtests.test("option-like values after separator"):
        cfg = parser.parse_args(["name", "--", "-x", "--o2"])
        assert cfg == Namespace(name="name", o1="-x", o2="--o2")

    with subtests.test("separator after positional values"):
        cfg = parser.parse_args(["name", "a", "--", "b"])
        assert cfg == Namespace(name="name", o1="a", o2="b")

    with subtests.test("separator as value after separator"):
        cfg = parser.parse_args(["name", "a", "--", "--"])
        assert cfg == Namespace(name="name", o1="a", o2="--")

    with subtests.test("trailing separator"):
        cfg = parser.parse_args(["name", "--o1=a", "--"])
        assert cfg == Namespace(name="name", o1="a", o2=None)

    with subtests.test("separator before all positionals"):
        cfg = parser.parse_args(["--", "name", "--", "-x"])
        assert cfg == Namespace(name="name", o1="--", o2="-x")

    with subtests.test("unrecognized option before separator"):
        with pytest.raises(ArgumentError) as ex:
            parser.parse_args(["name", "--mistake", "--", "-x"])
        assert ex.value.message == "unrecognized arguments: --mistake -- -x"


def test_parse_optionals_as_positionals_subcommands(parser, subparser, subtests):
    set_parsing_settings(parse_optionals_as_positionals=True)

    subparser.add_argument("p1", type=Optional[Literal["p1"]])
    subparser.add_argument("--o1", type=Optional[int])
    subparser.add_argument("--o2", type=Optional[Literal["o2"]])
    parser.add_argument("--g1")
    subcommands = parser.add_subcommands()
    subcommands.add_subcommand("subcmd", subparser)

    with subtests.test("help global"):
        help_str = get_parser_help(parser)
        assert " [g1]" not in help_str
        assert "extra positionals are parsed as optionals in the order shown above" not in help_str

    with subtests.test("help subcommand"):
        help_str = get_parse_args_stdout(parser, ["subcmd", "-h"])
        assert " p1 [o1 [o2]]" in help_str
        assert "extra positionals are parsed as optionals in the order shown above" in help_str

    with subtests.test("no extra positionals"):
        cfg = parser.parse_args(["subcmd", "--o2=o2", "--o1=1", "p1"])
        assert cfg.subcmd == Namespace(p1="p1", o1=1, o2="o2")

    with subtests.test("one extra positional"):
        cfg = parser.parse_args(["subcmd", "--o2=o2", "p1", "2"])
        assert cfg.subcmd == Namespace(p1="p1", o1=2, o2="o2")

    with subtests.test("two extra positionals"):
        cfg = parser.parse_args(["subcmd", "p1", "3", "o2"])
        assert cfg.subcmd == Namespace(p1="p1", o1=3, o2="o2")

    with subtests.test("by name in namespace of previous parse"):
        cfg = parser.parse_args(["subcmd", "p1", "--o1=4"])
        cfg = parser.parse_args(["subcmd", "p1", "5"], namespace=cfg)
        assert cfg.subcmd == Namespace(p1="p1", o1=5, o2=None)

    with subtests.test("extra positionals invalid values"):
        with pytest.raises(ArgumentError) as ex:
            parser.parse_args(["subcmd", "p1", "o2", "5"])
        assert re.match('Parser key "o1".*Got value: o2', ex.value.message, re.DOTALL)

    with subtests.test("mixed unrecognized"):
        with pytest.raises(ArgumentError, match="unrecognized arguments: --unexpected=arg"):
            parser.parse_args(["subcmd", "p1", "3", "--unexpected=arg"])


def test_optionals_as_positionals_usage_wrap(parser):
    set_parsing_settings(parse_optionals_as_positionals=True)

    parser.prog = "long_prog_name"
    parser.add_argument("relatively_long_positional")
    parser.add_argument("--first_long_optional")
    parser.add_argument("--second_long_optional")

    help_str = get_parser_help(parser, columns="80")
    assert "usage: long_prog_name " in help_str
    assert "                      relatively_long_positional" in help_str
    assert "                      [first_long_optional [second_long_optional]]" in help_str


@dataclass
class DataOptions:
    d1: int = 1


def test_optionals_as_positionals_unsupported_arguments(parser):
    set_parsing_settings(parse_optionals_as_positionals=True)

    parser.add_argument("p1", type=Optional[Literal["p1"]])
    parser.add_argument("--o1", type=Optimizer)
    parser.add_argument("--o2", type=Optional[int])
    parser.add_argument("--o3", type=DataOptions)
    parser.add_argument("--o4.n1", type=float)

    help_str = get_parser_help(parser)
    assert " p1 [o2 [o3.d1 [o4.n1]]]" in help_str

    help_str = get_parse_args_stdout(parser, ["--o1.help=Adam"])
    assert "extra positionals are parsed as optionals in the order shown above" not in help_str


# stubs_resolver_allow_py_files


def test_set_print_completion_argument_failure():
    with pytest.raises(ValueError, match="add_print_completion_argument must be a boolean"):
        set_parsing_settings(add_print_completion_argument="invalid")


def test_set_print_completion_argument_success():
    set_parsing_settings(add_print_completion_argument=True)
    assert get_parsing_setting("add_print_completion_argument")


def test_set_stubs_resolver_allow_py_files_failure():
    with pytest.raises(ValueError, match="stubs_resolver_allow_py_files must be a boolean"):
        set_parsing_settings(stubs_resolver_allow_py_files="invalid")


# omegaconf_absolute_to_relative_paths


def test_set_omegaconf_absolute_to_relative_paths_failure():
    with pytest.raises(ValueError, match="omegaconf_absolute_to_relative_paths must be a boolean"):
        set_parsing_settings(omegaconf_absolute_to_relative_paths="invalid")


# parse_attribute_doc_comments


def test_set_parse_attribute_doc_comments_failure():
    with pytest.raises(ValueError, match="parse_attribute_doc_comments must be a boolean"):
        set_parsing_settings(parse_attribute_doc_comments="invalid")


# paths_from_file_enabled


def test_set_paths_from_file_enabled_failure():
    with pytest.raises(ValueError, match="paths_from_file_enabled must be a boolean"):
        set_parsing_settings(paths_from_file_enabled="invalid")


# yaml_alias_max_values


@pytest.mark.parametrize("value", ["10", -1, True, 1.5])
def test_set_yaml_alias_max_values_failure(value):
    with pytest.raises(ValueError, match="yaml_alias_max_values must be a non-negative integer"):
        set_parsing_settings(yaml_alias_max_values=value)


def test_set_yaml_alias_max_values_success():
    assert get_parsing_setting("yaml_alias_max_values") == 10_000
    set_parsing_settings(yaml_alias_max_values=50_000)
    assert get_parsing_setting("yaml_alias_max_values") == 50_000


# enable/disable-subclasses


def test_default_subclass_disable_functions(subclass_behavior):
    from jsonargparse._common import subclasses_disabled_selectors

    set_parsing_settings(
        subclasses_enabled=["is_pure_dataclass", "is_pydantic_model", "is_attrs_class", "is_final_class"]
    )
    assert not subclasses_disabled_selectors


def test_unknown_subclass_disable_function():
    with pytest.raises(ValueError, match="no function 'unknown_selector'"):
        set_parsing_settings(subclasses_enabled=["unknown_selector"])


def test_invalid_item_type_subclass_enable():
    with pytest.raises(ValueError, match="Expected 'subclasses_enabled' list items to be types or strings"):
        set_parsing_settings(subclasses_enabled=[123])


def test_invalid_item_type_subclass_disable():
    with pytest.raises(ValueError, match="Expected 'subclasses_disabled' list items to be types or functions"):
        set_parsing_settings(subclasses_disabled=[123])


# unset_sentinel


def test_set_unset_sentinel_failure():
    with pytest.raises(ValueError, match="unset_sentinel must be a boolean"):
        set_parsing_settings(unset_sentinel="invalid")


def test_unset_sentinel_default_is_none(parser):
    assert get_parsing_setting("unset_sentinel") is None


def test_unset_sentinel_get_defaults(parser):
    set_parsing_settings(unset_sentinel=True)

    parser.add_argument("--num", type=int)
    defaults = parser.get_defaults()
    assert defaults.num is Unset


def test_unset_sentinel_optional_int(parser):
    set_parsing_settings(unset_sentinel=True)

    parser.add_argument("--num", type=Optional[int])

    cfg = parser.parse_args([])
    assert cfg.num is Unset

    cfg = parser.parse_args(["--num=null"])
    assert cfg.num is None

    cfg = parser.parse_args(["--num=5"])
    assert cfg.num == 5


def test_unset_sentinel_explicit_none_default_stays_none(parser):
    set_parsing_settings(unset_sentinel=True)

    parser.add_argument("--num", type=Optional[int], default=None)

    cfg = parser.parse_args([])
    assert cfg.num is None

    defaults = parser.get_defaults()
    assert defaults.num is None


def test_unset_sentinel_dump_skip_unset(parser):
    set_parsing_settings(unset_sentinel=True)

    parser.add_argument("--num", type=Optional[int])
    parser.add_argument("--name", type=str, default="hello")

    cfg = parser.parse_args([])
    assert cfg.num is Unset
    assert cfg.name == "hello"

    dump_skip = parser.dump(cfg, skip_unset=True)
    assert json_or_yaml_load(dump_skip) == {"name": "hello"}

    dump_no_skip = parser.dump(cfg, skip_unset=False)
    assert json_or_yaml_load(dump_no_skip) == {"num": "==UNSET==", "name": "hello"}


@pytest.mark.parametrize(
    "typehint",
    [
        Optional[Path],
        Optional[os.PathLike],
        Optional[timedelta],
        Optional[UUID],
        Optional[Callable[[int], int]],
    ],
    ids=["path", "pathlike", "timedelta", "uuid", "callable"],
)
def test_unset_sentinel_dump_none_in_union(parser, typehint):
    set_parsing_settings(unset_sentinel=True)

    parser.add_argument("--val", type=typehint, default=None)

    cfg = parser.parse_args([])
    assert cfg.val is None
    dump = parser.dump(cfg)
    assert json_or_yaml_load(dump) == {"val": None}
    assert parser.parse_string(dump).val is None
    assert parser.parse_args(["--val=null"]).val is None


@dataclass
class UnsetListItem:
    name: str
    value: Optional[int]


def test_unset_sentinel_list_of_dataclasses(parser):
    set_parsing_settings(unset_sentinel=True)

    parser.add_argument("--records", type=List[UnsetListItem])

    with pytest.raises(ArgumentError, match="the following arguments are required: value"):
        parser.parse_args(['--records=[{"name":"a"},{"name":"b","value":2}]'])

    cfg = parser.parse_args(['--records=[{"name":"a","value":null},{"name":"b","value":2}]'])
    assert cfg.records[0] == Namespace(name="a", value=None)
    assert cfg.records[1] == Namespace(name="b", value=2)

    defaults = parser.get_defaults()
    assert defaults == Namespace(records=Unset)

    dump_skip = parser.dump(defaults, skip_unset=True)
    assert json_or_yaml_load(dump_skip) == {}

    dump_no_skip = parser.dump(defaults, skip_unset=False)
    assert json_or_yaml_load(dump_no_skip) == {"records": "==UNSET=="}


def test_unset_sentinel_validate_skip_unset(parser):
    set_parsing_settings(unset_sentinel=True)

    parser.add_argument("--num", type=int)

    cfg = parser.parse_args([])
    assert cfg.num is Unset

    parser.validate(cfg, skip_unset=True)

    with pytest.raises(TypeError, match="Expected type: int"):
        parser.validate(cfg, skip_unset=False)


def test_unset_sentinel_required_arg(parser):
    set_parsing_settings(unset_sentinel=True)

    parser.add_argument("--num", type=int, required=True)

    with pytest.raises(ArgumentError, match="the following arguments are required: num"):
        parser.parse_args([])


def test_unset_repr():
    assert repr(Unset) == "Unset"


def test_unset_bool():
    assert bool(Unset) is False
    assert bool(not Unset) is True


def test_unset_is_singleton():
    assert _UnsetType() is Unset


# add_function_arguments with unset_sentinel


def test_unset_sentinel_function_arguments_no_default_is_required(parser):
    """Optional param with no default in function signature should be Unset when unset_sentinel=True."""
    set_parsing_settings(unset_sentinel=True)

    def my_func(num: Optional[int], name: str = "hello"):
        pass  # pragma: no cover

    parser.add_function_arguments(my_func)

    with pytest.raises(ArgumentError, match="the following arguments are required: num"):
        parser.parse_args([])

    cfg = parser.parse_args(["--num=null"])
    assert cfg.num is None  # explicitly set to null → None
    assert cfg.name == "hello"  # has default → kept

    cfg = parser.parse_args(["--num=5"])
    assert cfg.num == 5


def test_unset_sentinel_function_arguments_explicit_none_default_stays_none(parser):
    """Optional param with explicit default=None in function signature stays None."""
    set_parsing_settings(unset_sentinel=True)

    def my_func(num: Optional[int] = None, flag: Optional[int] = 0):
        pass  # pragma: no cover

    parser.add_function_arguments(my_func)

    cfg = parser.parse_args([])
    assert cfg.num is None  # explicit default=None → None (not Unset)
    assert cfg.flag == 0  # explicit default=0 → 0


# Interaction between Unset and default SUPPRESS


def test_unset_and_suppress_default_per_argument(parser):
    """argument with default=SUPPRESS is absent from namespace even when unset_sentinel=True."""
    set_parsing_settings(unset_sentinel=True)

    # --opt has normal None default -> becomes Unset
    parser.add_argument("--opt", type=Optional[int])
    # --suppressed has default=SUPPRESS -> completely absent from namespace
    parser.add_argument("--suppressed", type=int, default=SUPPRESS)

    cfg = parser.parse_args([])
    assert cfg.opt is Unset  # Unset sentinel for unprovided optional
    assert not hasattr(cfg, "suppressed")  # SUPPRESS: key absent entirely

    cfg = parser.parse_args(["--suppressed=42"])
    assert cfg.suppressed == 42  # provided value is present normally
    assert cfg.opt is Unset


def test_unset_and_argument_default_suppress(parser):
    """argument_default=SUPPRESS on the parser excludes all unprovided args; Unset is never assigned."""
    set_parsing_settings(unset_sentinel=True)

    # Use argument_default=SUPPRESS so all arguments start with SUPPRESS default
    parser.argument_default = SUPPRESS
    parser.add_argument("--num", type=int)
    parser.add_argument("--name", type=str)

    cfg = parser.parse_args([])
    assert not hasattr(cfg, "num")  # completely absent, NOT Unset
    assert not hasattr(cfg, "name")  # completely absent, NOT Unset

    cfg = parser.parse_args(["--num=7"])
    assert cfg.num == 7
    assert not hasattr(cfg, "name")  # still absent


def test_unset_parse_and_print_config(parser):
    set_parsing_settings(unset_sentinel=True)

    parser.add_argument("--num", type=int)
    parser.add_argument("--name", type=str, default="a")
    parser.add_argument("--config", action="config")

    cfg = parser.parse_args(["--config={}"])
    assert cfg == Namespace(num=Unset, name="a", config=[None])

    out = get_parse_args_stdout(parser, ["--print_config"])
    assert json_or_yaml_load(out) == {"num": "==UNSET==", "name": "a"}


# validate_subclass_spec_in_any


class AnySubclass:
    def __init__(self, p: int = 0):
        self.p = p


def test_set_validate_subclass_spec_in_any_failure():
    with pytest.raises(ValueError, match="validate_subclass_spec_in_any must be a boolean"):
        set_parsing_settings(validate_subclass_spec_in_any="invalid")


def test_validate_subclass_spec_in_any_default_is_false():
    assert get_parsing_setting("validate_subclass_spec_in_any") is False


def test_validate_subclass_spec_in_any_enabled_fails(parser):
    set_parsing_settings(validate_subclass_spec_in_any=True)
    parser.add_argument("--any", type=Any)

    with pytest.raises(ArgumentError, match="Invalid subclass spec given as value for type Any"):
        parser.parse_args(['--any={"class_path": "nonexistent.Foo"}'])


def test_validate_subclass_spec_in_any_enabled_valid_still_works(parser):
    set_parsing_settings(validate_subclass_spec_in_any=True)
    parser.add_argument("--any", type=Any)

    cfg = parser.parse_args([f'--any={{"class_path": "{__name__}.AnySubclass", "init_args": {{"p": 3}}}}'])
    assert cfg.any == {"class_path": f"{__name__}.AnySubclass", "init_args": {"p": 3}}


def test_validate_subclass_spec_in_any_enabled_non_subclass_dict_kept(parser):
    set_parsing_settings(validate_subclass_spec_in_any=True)
    parser.add_argument("--any", type=Any)

    cfg = parser.parse_args(['--any={"a": 0, "b": 1}'])
    assert cfg.any == {"a": 0, "b": 1}


# validate_subclass_spec_in_any for object, which like Any accepts any value


def test_validate_subclass_spec_in_any_object_disabled_kept(parser):
    parser.add_argument("--obj", type=object)

    cfg = parser.parse_args(['--obj={"class_path": "nonexistent.Foo"}'])
    assert cfg.obj == {"class_path": "nonexistent.Foo"}


def test_validate_subclass_spec_in_any_object_enabled_fails(parser):
    set_parsing_settings(validate_subclass_spec_in_any=True)
    parser.add_argument("--obj", type=object)

    with pytest.raises(ArgumentError, match="Invalid subclass spec given as value for type object"):
        parser.parse_args(['--obj={"class_path": "nonexistent.Foo"}'])


def test_validate_subclass_spec_in_any_enabled_union_object_fails(parser):
    set_parsing_settings(validate_subclass_spec_in_any=True)
    parser.add_argument("--union", type=Optional[Union[AnySubclass, object]])

    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args([f'--union={{"class_path": "{__name__}.AnySubclass", "init_args": {{"nope": 1}}}}'])
    ctx.match("Subtype errors:")
    ctx.match("Invalid subclass spec given as value for type object")


# validate_subclass_spec_in_any for dict types that accept any value

unvalidated_dict_type = Dict[str, UnvalidatedType("some.SomeType")]  # type: ignore[misc,valid-type]
any_dict_types = [dict, Dict, Dict[str, Any], Dict[str, object], unvalidated_dict_type]


@pytest.mark.parametrize("dict_type", any_dict_types)
def test_validate_subclass_spec_in_any_dict_disabled_kept(parser, dict_type):
    parser.add_argument("--dict", type=dict_type)

    cfg = parser.parse_args(['--dict={"class_path": "nonexistent.Foo"}'])
    assert cfg.dict == {"class_path": "nonexistent.Foo"}


@pytest.mark.parametrize("dict_type", any_dict_types)
def test_validate_subclass_spec_in_any_dict_enabled_fails(parser, dict_type):
    set_parsing_settings(validate_subclass_spec_in_any=True)
    parser.add_argument("--dict", type=dict_type)

    with pytest.raises(ArgumentError, match="Invalid subclass spec given as value for type"):
        parser.parse_args(['--dict={"class_path": "nonexistent.Foo"}'])


@pytest.mark.parametrize("dict_type", any_dict_types)
def test_validate_subclass_spec_in_any_dict_enabled_valid_kept_as_dict(parser, dict_type):
    set_parsing_settings(validate_subclass_spec_in_any=True)
    parser.add_argument("--dict", type=dict_type)
    spec = {"class_path": f"{__name__}.AnySubclass", "init_args": {"p": 3}}

    cfg = parser.parse_args([f"--dict={json.dumps(spec)}"])
    assert cfg.dict == spec

    assert json_or_yaml_load(parser.dump(cfg)) == {"dict": spec}
    assert parser.instantiate(cfg).dict == spec


@pytest.mark.parametrize("dict_type", any_dict_types)
def test_validate_subclass_spec_in_any_dict_enabled_non_subclass_dict_kept(parser, dict_type):
    set_parsing_settings(validate_subclass_spec_in_any=True)
    parser.add_argument("--dict", type=dict_type)

    cfg = parser.parse_args(['--dict={"a": 0, "b": 1}'])
    assert cfg.dict == {"a": 0, "b": 1}


def function_unresolvable_dict_subtype(d: Dict[str, "MisspelledType"] = {}):  # type: ignore[name-defined]  # noqa: F821
    return d  # pragma: no cover


def test_validate_subclass_spec_in_any_enabled_unresolvable_dict_subtype_fails(parser):
    set_parsing_settings(validate_subclass_spec_in_any=True)
    parser.add_function_arguments(function_unresolvable_dict_subtype, "fn")

    with pytest.raises(ArgumentError, match=r"Invalid subclass spec given as value for type Dict\[str, Unvalidated<"):
        parser.parse_args(['--fn.d={"class_path": "nonexistent.Foo"}'])


def test_validate_subclass_spec_in_any_enabled_validated_dict_unaffected(parser):
    set_parsing_settings(validate_subclass_spec_in_any=True)
    parser.add_argument("--dict", type=Dict[str, str])

    cfg = parser.parse_args(['--dict={"class_path": "nonexistent.Foo"}'])
    assert cfg.dict == {"class_path": "nonexistent.Foo"}


class SpecTypedDict(TypedDict):
    class_path: str


def test_validate_subclass_spec_in_any_enabled_typed_dict_unaffected(parser):
    set_parsing_settings(validate_subclass_spec_in_any=True)
    parser.add_argument("--dict", type=SpecTypedDict)

    cfg = parser.parse_args(['--dict={"class_path": "nonexistent.Foo"}'])
    assert cfg.dict == {"class_path": "nonexistent.Foo"}


@pytest.mark.parametrize("dict_type", [Dict[str, Any], Dict[str, object]])
def test_validate_subclass_spec_in_any_disabled_union_dict_swallows(parser, dict_type):
    parser.add_argument("--union", type=Optional[Union[AnySubclass, dict_type]])

    cfg = parser.parse_args([f'--union={{"class_path": "{__name__}.AnySubclass", "init_args": {{"nope": 1}}}}'])
    assert cfg.union == {"class_path": f"{__name__}.AnySubclass", "init_args": {"nope": 1}}


@pytest.mark.parametrize("dict_type", [Dict[str, Any], Dict[str, object]])
def test_validate_subclass_spec_in_any_enabled_union_dict_fails(parser, dict_type):
    set_parsing_settings(validate_subclass_spec_in_any=True)
    parser.add_argument("--union", type=Optional[Union[AnySubclass, dict_type]])

    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args([f'--union={{"class_path": "{__name__}.AnySubclass", "init_args": {{"nope": 1}}}}'])
    ctx.match("Subtype errors:")
    ctx.match("Invalid subclass spec given as value for type Dict")


# instantiate_subclass_spec_in_any


any_subclass_spec = {"class_path": f"{__name__}.AnySubclass", "init_args": {"p": 3}}
any_subclass_namespace = Namespace(class_path=f"{__name__}.AnySubclass", init_args=Namespace(p=3))


def test_set_instantiate_subclass_spec_in_any_failure():
    with pytest.raises(ValueError, match="instantiate_subclass_spec_in_any must be a boolean"):
        set_parsing_settings(instantiate_subclass_spec_in_any="invalid")


def test_instantiate_subclass_spec_in_any_default_is_false():
    assert get_parsing_setting("instantiate_subclass_spec_in_any") is False


def test_instantiate_subclass_spec_in_any_enabled(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=True)
    parser.add_argument("--any", type=Any)

    cfg = parser.parse_args([f"--any={json.dumps(any_subclass_spec)}"])
    assert cfg.any == any_subclass_namespace

    with catch_warnings(record=True) as warns:
        init = parser.instantiate(cfg)
    assert warns == []
    assert isinstance(init.any, AnySubclass)
    assert init.any.p == 3


def test_instantiate_subclass_spec_in_any_enabled_implies_validation(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=True)
    parser.add_argument("--any", type=Any)

    with pytest.raises(ArgumentError, match="Invalid subclass spec given as value for type Any"):
        parser.parse_args(['--any={"class_path": "nonexistent.Foo"}'])
    with pytest.raises(ArgumentError, match="Invalid subclass spec given as value for type Any"):
        parser.parse_args([f'--any={{"k": [{{"class_path": "{__name__}.AnySubclass", "init_args": {{"q": 1}}}}]}}'])


def test_instantiate_subclass_spec_in_any_enabled_dict_not_validated(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=True)
    parser.add_argument("--dict", type=Dict[str, Any])

    cfg = parser.parse_args(['--dict={"class_path": "nonexistent.Foo"}'])
    assert cfg.dict == {"class_path": "nonexistent.Foo"}


class AnyInitRaises:
    def __init__(self, p: int = 0):
        raise RuntimeError("constructor failed")


def test_instantiate_subclass_spec_in_any_enabled_constructor_exception_raised_as_is(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=True)
    parser.add_argument("--any", type=Any)

    cfg = parser.parse_args([f'--any={{"class_path": "{__name__}.AnyInitRaises"}}'])
    with pytest.raises(RuntimeError, match="^constructor failed$"):
        parser.instantiate(cfg)


def test_instantiate_subclass_spec_in_any_disabled(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=False)
    parser.add_argument("--any", type=Any)

    cfg = parser.parse_args([f"--any={json.dumps(any_subclass_spec)}"])
    assert cfg.any == any_subclass_spec

    with catch_warnings(record=True) as warns:
        init = parser.instantiate(cfg)
    assert warns == []
    assert init.any == any_subclass_spec

    assert json_or_yaml_load(parser.dump(cfg)) == {"any": any_subclass_spec}


def test_instantiate_subclass_spec_in_any_object(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=True)
    parser.add_argument("--obj", type=object)

    cfg = parser.parse_args([f"--obj={json.dumps(any_subclass_spec)}"])
    assert cfg.obj == any_subclass_namespace
    init = parser.instantiate(cfg)
    assert isinstance(init.obj, AnySubclass)
    assert init.obj.p == 3


def test_instantiate_subclass_spec_in_any_object_disabled(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=False)
    parser.add_argument("--obj", type=object)

    cfg = parser.parse_args([f"--obj={json.dumps(any_subclass_spec)}"])
    init = parser.instantiate(cfg)
    assert init.obj == any_subclass_spec
    assert json_or_yaml_load(parser.dump(cfg)) == {"obj": any_subclass_spec}


class AnyInitArg:
    def __init__(self, a: Any = None):
        self.a = a


def test_instantiate_subclass_spec_in_any_disabled_as_init_arg(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=False)
    parser.add_subclass_arguments(AnyInitArg, "cls")

    spec = {"class_path": f"{__name__}.AnyInitArg", "init_args": {"a": any_subclass_spec}}
    cfg = parser.parse_args([f"--cls={json.dumps(spec)}"])
    assert cfg.cls.init_args.a == any_subclass_spec

    init = parser.instantiate(cfg)
    assert isinstance(init.cls, AnyInitArg)
    assert init.cls.a == any_subclass_spec


def test_instantiate_subclass_spec_in_any_disabled_in_class_group(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=False)
    parser.add_class_arguments(AnyInitArg, "group")

    cfg = parser.parse_args([f"--group.a={json.dumps(any_subclass_spec)}"])
    init = parser.instantiate(cfg)
    assert isinstance(init.group, AnyInitArg)
    assert init.group.a == any_subclass_spec


def test_instantiate_subclass_spec_in_any_disabled_kept_as_given(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=False)
    parser.add_argument("--any", type=Any)

    spec = {"class_path": f"{__name__}.AnySubclass"}
    cfg = parser.parse_args([f"--any={json.dumps(spec)}"])
    assert cfg.any == spec
    assert parser.instantiate(cfg).any == spec
    assert json_or_yaml_load(parser.dump(cfg)) == {"any": spec}


def test_instantiate_subclass_spec_in_any_disabled_validate_enabled(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=False, validate_subclass_spec_in_any=True)
    parser.add_argument("--any", type=Any)

    cfg = parser.parse_args([f"--any={json.dumps({'k': [any_subclass_spec]})}"])
    assert cfg.any == {"k": [any_subclass_spec]}

    with pytest.raises(ArgumentError, match="Invalid subclass spec given as value for type Any"):
        parser.parse_args(['--any={"k": [{"class_path": "nonexistent.Foo"}]}'])


def test_instantiate_subclass_spec_in_any_disabled_nested_in_list_and_dict(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=False)
    parser.add_argument("--any", type=Any)

    cfg = parser.parse_args([f"--any={json.dumps({'k': [any_subclass_spec]})}"])
    init = parser.instantiate(cfg)
    assert init.any == {"k": [any_subclass_spec]}


def test_instantiate_subclass_spec_in_any_disabled_unvalidated_type(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=False)
    parser.add_argument("--unvalidated", type=UnvalidatedType("some.SomeType"))

    cfg = parser.parse_args([f"--unvalidated={json.dumps(any_subclass_spec)}"])
    init = parser.instantiate(cfg)
    assert init.unvalidated == any_subclass_spec


def test_instantiate_subclass_spec_in_any_disabled_invalid_spec_kept(parser):
    set_parsing_settings(instantiate_subclass_spec_in_any=False)
    parser.add_argument("--any", type=Any)

    cfg = parser.parse_args(['--any={"class_path": "nonexistent.Foo"}'])
    init = parser.instantiate(cfg)
    assert init.any == {"class_path": "nonexistent.Foo"}
