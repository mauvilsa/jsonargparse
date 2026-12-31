from __future__ import annotations

import json
import os
import sys
import textwrap
import warnings
from abc import ABC, abstractmethod
from calendar import Calendar
from copy import deepcopy
from dataclasses import dataclass
from functools import partial, partialmethod
from gzip import GzipFile
from pathlib import Path
from typing import (
    Any,
    Callable,
    Dict,
    FrozenSet,
    Generic,
    Iterable,
    List,
    Mapping,
    Optional,
    Protocol,
    Set,
    Tuple,
    Type,
    TypeVar,
    Union,
)
from unittest.mock import patch
from uuid import NAMESPACE_OID

import pytest

from jsonargparse import (
    ArgumentError,
    ArgumentParser,
    Namespace,
    add_instantiator,
    lazy_instance,
    set_parsing_settings,
)
from jsonargparse._instantiation import _class_instantiators
from jsonargparse._typehints import (
    _cached_class_parsers,
    implements_protocol,
    is_instance_or_supports_protocol,
    type_to_str,
)
from jsonargparse.typing import final
from jsonargparse_tests.conftest import (
    capture_logs,
    get_parse_args_stderr,
    get_parse_args_stdout,
    get_parser_help,
    json_or_yaml_dump,
    json_or_yaml_load,
    parser_modes,
    source_unavailable,
)
from jsonargparse_tests.different_module_evaluated_annotations import (
    EvaluatedNoneImplements,
    EvaluatedNoneInterface,
    EvaluatedNoneParam,
    evaluated_none_function,
)


@pytest.fixture
def allow_gzip_import_path():
    with patch.dict("jsonargparse._common.parsing_settings"):
        set_parsing_settings(import_path_allowlist=["gzip"])
        yield


class BaseC:
    def __init__(self, p: int = 0):
        self.p = p


class SubA(BaseC):
    pass


class SubB(BaseC):
    pass


@pytest.mark.parametrize("type", [BaseC, Optional[BaseC]])
def test_subclass_basics(parser, type):
    value = {
        "class_path": f"{__name__}.BaseC",
        "init_args": {"p": 3},
    }
    parser.add_argument("--op", type=type)
    cfg = parser.parse_args([f"--op={json.dumps(value)}"])
    init = parser.instantiate(cfg)
    assert isinstance(init["op"], BaseC)
    assert init["op"].p == 3

    init = parser.instantiate(parser.parse_args([]))
    assert init["op"] is None


class BaseClassDefault:
    def __init__(self, param: str = "base_default"):
        self.param = param  # pragma: no cover


class SubClassDefault(BaseClassDefault):
    def __init__(self, param: str = "sub_default"):
        super().__init__(param=param)  # pragma: no cover


def test_subclass_defaults(parser):
    parser.add_subclass_arguments(BaseClassDefault, "cls")
    cfg = parser.parse_args(["--cls=BaseClassDefault"])
    assert cfg.cls.init_args.param == "base_default"
    cfg = parser.parse_args(["--cls=SubClassDefault"])
    assert cfg.cls.init_args.param == "sub_default"


class SubClassPartialInit(BaseClassDefault):
    __init__ = partialmethod(BaseClassDefault.__init__, param="partial_default")


def test_subclass_partialmethod_init(parser):
    parser.add_argument("--cls", type=BaseClassDefault)
    cfg = parser.parse_args(["--cls=SubClassPartialInit"])
    assert cfg.cls.init_args.param == "partial_default"
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, SubClassPartialInit)
    assert init.cls.param == "partial_default"


def test_subclass_init_args_in_subcommand(parser, subparser):
    subparser.add_subclass_arguments(BaseC, "obj", default=lazy_instance(BaseC))
    subcommands = parser.add_subcommands()
    subcommands.add_subcommand("cmd", subparser)
    cfg = parser.parse_args(["cmd", "--obj.init_args.p=4"])
    assert cfg.cmd.obj.init_args == Namespace(p=4)


def test_subclass_positional(parser):
    parser.add_argument("obj", type=BaseC)

    cfg = parser.parse_args(["SubA"])
    assert cfg.obj.class_path == f"{__name__}.SubA"

    help_str = get_parser_help(parser)
    assert "required, type: BaseC," in help_str
    assert "--obj.help" in help_str


class Instantiate1:
    def __init__(self, a1: Optional[int] = 1, a2: Optional[float] = 2.3):
        self.a1 = a1
        self.a2 = a2


class Instantiate2:
    def __init__(self, c1: Optional[Instantiate1]):
        self.c1 = c1  # pragma: no cover


def test_subclass_within_class_instantiate(parser):
    parser.add_class_arguments(Instantiate2)

    cfg = parser.parse_args(["--c1.class_path=Instantiate1", "--c1.init_args.a1=7"])
    assert cfg.c1.class_path == f"{__name__}.Instantiate1"
    assert cfg.c1.init_args == Namespace(a1=7, a2=2.3)

    init = parser.instantiate(cfg)
    assert isinstance(init.c1, Instantiate1)
    assert init.c1.a1 == 7
    assert init.c1.a2 == 2.3


class SetDefaults:
    def __init__(self, p1: int = 1, p2: str = "x", p3: bool = False):
        pass  # pragma: no cover


def test_subclass_set_defaults(parser):
    parser.add_argument("--data", type=SetDefaults)
    parser.set_defaults({"data": {"class_path": f"{__name__}.SetDefaults"}})
    cfg = parser.parse_args(
        [
            "--data.init_args.p1=2",
            "--data.init_args.p2=y",
            "--data.init_args.p3=true",
        ]
    )
    assert cfg.data.init_args == Namespace(p1=2, p2="y", p3=True)


def test_subclass_optional_list(parser, subtests):
    parser.add_argument("--op", type=Optional[List[BaseC]])
    class_path = f'"class_path": "{__name__}.BaseC"'

    with subtests.test("without init_args"):
        expected = [{"class_path": f"{__name__}.BaseC", "init_args": {"p": 0}}]
        cfg = parser.parse_args(["--op=[{" + class_path + "}]"])
        assert cfg.as_dict()["op"] == expected
        cfg = parser.parse_args([f'--op=["{__name__}.BaseC"]'])
        assert cfg.as_dict()["op"] == expected
        init = parser.instantiate(cfg)
        assert isinstance(init.op[0], BaseC)

    with subtests.test("with init_args"):
        init_args = '"init_args": {"p": 3}'
        cfg = parser.parse_args(["--op=[{" + class_path + ", " + init_args + "}]"])
        assert cfg["op"][0]["init_args"].as_dict() == {"p": 3}
        init = parser.instantiate(cfg)
        assert isinstance(init["op"][0], BaseC)
        assert init["op"][0].p == 3

    with subtests.test("error"):
        with pytest.raises(ArgumentError, match="Not a valid subclass of BaseC"):
            parser.parse_args(["--op=[1]"])


@pytest.mark.parametrize(
    ["typehint", "wrap"],
    [
        (Tuple[BaseC, ...], lambda s: [s]),
        (Optional[Tuple[BaseC, ...]], lambda s: [s]),
        (List[List[BaseC]], lambda s: [[s]]),
        (Dict[str, List[BaseC]], lambda s: {"k": [s]}),
    ],
)
def test_subclass_nested_containers_sub_defaults(parser, typehint, wrap):
    parser.add_argument("--op", type=typehint)
    cfg = parser.parse_object({"op": wrap({"class_path": f"{__name__}.BaseC"})})
    expected = wrap({"class_path": f"{__name__}.BaseC", "init_args": {"p": 0}})
    assert json_or_yaml_load(parser.dump(cfg))["op"] == expected


class NestedContainersBase:
    def __init__(self, v: int = 0):
        self.v = v


class NestedContainersNode(NestedContainersBase):
    def __init__(
        self,
        lists: Optional[List[List[NestedContainersBase]]] = None,
        dicts: Optional[Dict[str, List[NestedContainersBase]]] = None,
        v: int = 0,
    ):
        self.lists = lists
        self.dicts = dicts
        super().__init__(v)


@pytest.mark.parametrize(
    ["key", "wrap"],
    [
        ("lists", lambda s: [[s]]),
        ("dicts", lambda s: {"k": [s]}),
    ],
)
def test_subclass_nested_containers_parse_linear_in_depth(parser, key, wrap):
    def nested_spec(depth):
        spec = {"class_path": f"{__name__}.NestedContainersBase"}
        for _ in range(depth):
            spec = {"class_path": f"{__name__}.NestedContainersNode", "init_args": {key: wrap(spec)}}
        return spec

    calls = 0
    parse_object = ArgumentParser.parse_object

    def counted_parse_object(self, *args, **kwargs):
        nonlocal calls
        calls += 1
        return parse_object(self, *args, **kwargs)

    parser.add_argument("--op", type=NestedContainersBase)
    counts = {}
    with patch.object(ArgumentParser, "parse_object", counted_parse_object):
        for depth in [2, 8]:
            calls = 0
            parser.parse_object({"op": nested_spec(depth)})
            counts[depth] = calls
    assert counts[8] < 4 * counts[2]


def test_subclass_union_with_str(parser):
    parser.add_argument("--op", type=Optional[Union[str, BaseC]])
    cfg = parser.parse_args(["--op=value"])
    assert cfg.op == "value"
    cfg = parser.parse_args(
        [
            "--op=SubA",
            "--op.p=1",
            "--op.p=2",
        ]
    )
    assert cfg.op == Namespace(class_path=f"{__name__}.SubA", init_args=Namespace(p=2))


def test_subclass_union_help(parser):
    parser.add_argument("--op", type=Union[str, Mapping[str, int], BaseC])
    help_str = get_parser_help(parser)
    assert "Show the help for the given subclass of BaseC" in help_str
    help_str = get_parse_args_stdout(parser, ["--op.help", "SubA"])
    assert "--op.p" in help_str


class DefaultsDisabled:
    def __init__(self, p1: int = 1, p2: str = "2"):
        pass  # pragma: no cover


def test_subclass_parse_defaults_disabled(parser):
    parser.add_argument("--op", type=DefaultsDisabled)
    cfg = parser.parse_args(["--op.class_path=DefaultsDisabled", "--op.init_args.p1=3"], defaults=False)
    assert cfg.op == Namespace(class_path=f"{__name__}.DefaultsDisabled", init_args=Namespace(p1=3))


def test_subclass_parse_object_defaults_disabled_after_parse_args(parser):
    parser.add_argument("--op", type=DefaultsDisabled)
    parser.parse_args([])
    cfg = parser.parse_object({"op": {"init_args": {"p1": 3}}}, defaults=False)
    assert cfg.op == Namespace(class_path=f"{__name__}.DefaultsDisabled", init_args=Namespace(p1=3))


def test_subclass_known_subclasses(parser):
    parser.add_argument("--obj", type=BaseC)
    help_str = get_parser_help(parser)
    assert f"known subclasses: {__name__}.BaseC," in help_str


def test_subclass_known_subclasses_ignore_local_class(parser):
    class LocalSubC(BaseC):
        pass

    parser.add_argument("--op", type=BaseC)
    help_str = get_parser_help(parser)
    assert "LocalSubC" not in help_str


def test_subclass_known_subclasses_multiple_bases(parser, allow_gzip_import_path):
    parser.add_argument("--op", type=Union[BaseC, GzipFile, None])
    help_str = get_parser_help(parser)
    for class_path in [f"{__name__}.BaseC", f"{__name__}.SubA", f"{__name__}.SubB", "gzip.GzipFile"]:
        assert class_path in help_str


# subclasses in containers tests


container_types = [
    List[BaseC],
    Optional[List[BaseC]],
    Iterable[BaseC],
    Set[BaseC],
    FrozenSet[BaseC],
    Optional[Set[BaseC]],
    Tuple[BaseC, int],
    Tuple[BaseC, ...],
    Dict[str, BaseC],
    Optional[Dict[str, BaseC]],
    Mapping[str, BaseC],
    Optional[Union[Dict[str, BaseC], str]],
]


@pytest.mark.parametrize("container_type", container_types)
def test_subclass_in_container_help(parser, container_type):
    parser.add_argument("--op", type=container_type)
    help_str = " ".join(get_parser_help(parser).split())
    assert "Show the help for the given subclass of BaseC" in help_str
    assert f"known subclasses: {__name__}.BaseC, {__name__}.SubA, {__name__}.SubB" in help_str
    class_help_str = get_parse_args_stdout(parser, [f"--op.help={__name__}.SubA"])
    assert "--op.p P" in class_help_str


def test_subclass_in_dict_parse_and_instantiate(parser):
    parser.add_argument("--op", type=Optional[Dict[str, BaseC]])
    value = {"a": f"{__name__}.SubA", "b": {"class_path": "SubB", "init_args": {"p": 2}}}
    cfg = parser.parse_args([f"--op={json.dumps(value)}"])
    assert cfg.op["a"] == Namespace(class_path=f"{__name__}.SubA", init_args=Namespace(p=0))
    init = parser.instantiate(cfg)
    assert isinstance(init.op["a"], SubA)
    assert isinstance(init.op["b"], SubB)
    assert init.op["b"].p == 2


def test_subclass_in_set_parse_and_instantiate(parser):
    parser.add_argument("--op", type=Set[BaseC])
    cfg = parser.parse_args([f'--op=["{__name__}.SubA", "{__name__}.SubB"]'])
    # subclass specs are not hashable, so they are a list until the classes are instantiated
    assert cfg.op == [
        Namespace(class_path=f"{__name__}.SubA", init_args=Namespace(p=0)),
        Namespace(class_path=f"{__name__}.SubB", init_args=Namespace(p=0)),
    ]
    assert json_or_yaml_load(parser.dump(cfg))["op"] == [
        {"class_path": f"{__name__}.SubA", "init_args": {"p": 0}},
        {"class_path": f"{__name__}.SubB", "init_args": {"p": 0}},
    ]
    init = parser.instantiate(cfg)
    assert {type(x) for x in init.op} == {SubA, SubB}


@final
class ClosedC:
    def __init__(self, p: int = 0):
        pass  # pragma: no cover


@pytest.mark.parametrize("closed_type", [Optional[ClosedC], List[ClosedC], Dict[str, ClosedC]])
def test_closed_type_no_known_subclasses(parser, closed_type):
    parser.add_argument("--op", type=closed_type)
    help_str = get_parser_help(parser)
    assert "--op.help" in help_str
    assert "known subclasses" not in help_str


def test_subclass_as_dict_key_no_help(parser):
    parser.add_argument("--op", type=Dict[BaseC, int])
    help_str = get_parser_help(parser)
    assert "--op.help" not in help_str
    assert "known subclasses" not in help_str


# abstract class tests


class AbstractBase(ABC):
    def __init__(self, p1: int = 1):
        self.p1 = p1

    @abstractmethod
    def method(self): ...


class AbstractImpl(AbstractBase):
    def method(self):
        return "impl"  # pragma: no cover


def test_subclass_abstract_known_subclasses(parser):
    parser.add_argument("--op", type=AbstractBase)
    help_str = get_parser_help(parser)
    assert f"known subclasses: {__name__}.AbstractImpl" in help_str
    assert f"{__name__}.AbstractBase" not in help_str


def test_subclass_abstract_class_path_not_accepted(parser):
    parser.add_argument("--op", type=AbstractBase)
    with pytest.raises(ArgumentError, match=f"Expected an instantiatable class, but {__name__}.AbstractBase"):
        parser.parse_args([f"--op={__name__}.AbstractBase"])


def test_subclass_abstract_class_name_not_accepted(parser):
    parser.add_argument("--op", type=AbstractBase)
    with pytest.raises(ArgumentError, match="Expected an instantiatable class, but AbstractBase is abstract"):
        parser.parse_args(["--op=AbstractBase"])


def test_subclass_abstract_implicit_class_path_not_accepted(parser):
    parser.add_argument("--op", type=AbstractBase)
    with pytest.raises(ArgumentError, match="is abstract"):
        parser.parse_args(["--op.p1=2"])
    with pytest.raises(ArgumentError, match="is abstract"):
        parser.parse_args(['--op={"p1": 2}'])


def test_subclass_abstract_concrete_subclass_accepted(parser):
    parser.add_argument("--op", type=AbstractBase)
    cfg = parser.parse_args([f"--op={__name__}.AbstractImpl", "--op.p1=2"])
    assert cfg.op == Namespace(class_path=f"{__name__}.AbstractImpl", init_args=Namespace(p1=2))
    init = parser.instantiate(cfg)
    assert isinstance(init.op, AbstractImpl)
    assert init.op.p1 == 2


class UntypedParams:
    def __init__(self, a1, a2=None):
        self.a1 = a1  # pragma: no cover


def func_subclass_untyped(c1: Union[int, UntypedParams]):
    return c1  # pragma: no cover


def test_subclass_allow_untyped_parameters_help(parser):
    parser.add_function_arguments(func_subclass_untyped, fail_untyped=False)
    help_str = get_parse_args_stdout(parser, [f"--c1.help={__name__}.UntypedParams"])
    assert "--c1.a1 A1" in help_str
    assert "--c1.a2 A2" in help_str


class UntypedDefaultParam:
    def __init__(self, a1: int = 1, a2="x"):
        self.a1 = a1  # pragma: no cover


def func_subclass_untyped_default(c1: UntypedDefaultParam):
    return c1  # pragma: no cover


def test_subclass_fail_untyped_all_propagated_to_subclass(parser):
    parser.add_function_arguments(func_subclass_untyped_default, fail_untyped="all")
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args([f"--c1={__name__}.UntypedDefaultParam"])
    ctx.match("With fail_untyped='all', all parameters must have a supported type")
    ctx.match("Parameter 'a2' from .* does not specify a type")


def test_subclass_fail_untyped_true_default_propagated_to_subclass(parser):
    parser.add_function_arguments(func_subclass_untyped_default, fail_untyped=True)
    cfg = parser.parse_args([f"--c1={__name__}.UntypedDefaultParam", "--c1.a2=2"])
    assert cfg.c1.init_args == Namespace(a1=1, a2="2")


class MergeInitArgs(BaseC):
    def __init__(self, param_a: int = 1, param_b: str = "x", **kwargs):
        super().__init__(**kwargs)  # pragma: no cover


def test_subclass_merge_init_args_global_config(parser):
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--obj", type=BaseC)

    config1 = {
        "obj": {
            "class_path": f"{__name__}.MergeInitArgs",
            "init_args": {
                "p": 2,
                "param_b": "y",
            },
        }
    }
    config2 = deepcopy(config1)
    config2["obj"]["init_args"] = {
        "param_a": 2,
        "p": 3,
    }
    expected = deepcopy(config1["obj"])
    expected["init_args"].update(config2["obj"]["init_args"])

    cfg = parser.parse_args([f"--cfg={json.dumps(config1)}", f"--cfg={json.dumps(config2)}"])
    assert cfg.obj.as_dict() == expected


def test_subclass_init_args_without_class_path(parser):
    parser.add_subclass_arguments(BaseC, "obj2", default=lazy_instance(BaseC))
    parser.add_subclass_arguments(BaseC, "obj3", default=lazy_instance(BaseC, p=2))
    cfg = parser.parse_args(["--obj2.init_args.p=4", "--obj3.init_args.p=5"])
    assert cfg.obj2.init_args == Namespace(p=4)
    assert cfg.obj3.init_args == Namespace(p=5)


def test_subclass_init_args_without_class_path_dict(parser):
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--obj", type=BaseC)
    config = {"obj": {"class_path": f"{__name__}.SubA", "init_args": {"p": 2}}}

    cfg = parser.parse_args([f"--cfg={json.dumps(config)}", '--obj={"init_args": {"p": 3}}'])
    assert cfg.obj.init_args == Namespace(p=3)

    cfg = parser.parse_args([f"--cfg={json.dumps(config)}", '--obj={"p": 4}'])
    assert cfg.obj.init_args == Namespace(p=4)


class DefaultConfig:
    def __init__(self, obj: Optional[BaseC] = None, val: int = 2):
        self.obj = obj  # pragma: no cover


def test_subclass_with_default_config_files(parser, tmp_cwd, logger, subtests):
    config = {
        "class_path": f"{__name__}.BaseC",
        "init_args": {"p": 3},
    }
    config_path = tmp_cwd / "config.yaml"
    config_path.write_text(json.dumps({"data": {"obj": config}}))

    parser.default_config_files = [config_path]
    parser.add_argument("--op", default="from default")
    parser.add_class_arguments(DefaultConfig, "data")

    with subtests.test("get_defaults"):
        cfg = parser.get_defaults()
        assert str(config_path) == str(cfg["__default_config__"])
        assert cfg.data.obj.as_dict() == config

    with subtests.test("dump"):
        dump = json_or_yaml_load(parser.dump(cfg))
        assert dump["data"]["obj"] == {"class_path": f"{__name__}.BaseC", "init_args": {"p": 3}}

    with subtests.test("disable defaults"):
        cfg = parser.parse_args([f"--data.obj.class_path={__name__}.BaseC"], defaults=False)
        assert cfg.data.obj == Namespace(class_path=f"{__name__}.BaseC")

    with subtests.test("logging"):
        parser.logger = logger
        with capture_logs(logger) as logs:
            cfg = parser.parse_args([])
        assert str(config_path) in logs.getvalue()
        assert cfg.data.obj.as_dict() == config


class DefaultConfigSubcommands:
    def __init__(self, foo: int):
        self.foo = foo  # pragma: no cover


def test_subclass_in_subcommand_with_global_default_config_file(parser, subparser, tmp_cwd):
    default_path = Path("default.yaml")
    default_path.write_text(json_or_yaml_dump({"fit": {"model": {"foo": 123}}}))

    parser.default_config_files = [default_path]
    parser.add_argument("--config", action="config")
    subcommands = parser.add_subcommands()

    subparser.add_class_arguments(DefaultConfigSubcommands, nested_key="model")
    subcommands.add_subcommand("fit", subparser)

    subparser2 = ArgumentParser()
    subparser2.add_class_arguments(DefaultConfigSubcommands, nested_key="model")
    subcommands.add_subcommand("test", subparser2)

    cfg = parser.parse_args(["fit"])
    assert cfg.fit.model.foo == 123


# function instantiators


class ClassMethodInstantiator:
    def __init__(self, p1: int = 1, p2: bool = False):
        self.p1 = p1
        self.p2 = p2

    @classmethod
    def from_p1(cls, p1: int) -> "ClassMethodInstantiator":
        return ClassMethodInstantiator(p1)


def test_class_method_instantiator(parser):
    parser.add_argument("--cls", type=ClassMethodInstantiator)
    cfg = parser.parse_args([f"--cls={__name__}.ClassMethodInstantiator.from_p1", "--cls.p1=2"])
    assert cfg.cls.class_path == f"{__name__}.ClassMethodInstantiator.from_p1"
    assert cfg.cls.init_args == Namespace(p1=2)
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, ClassMethodInstantiator)
    assert init.cls.p1 == 2
    assert init.cls.p2 is False

    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args([f"--cls={__name__}.ClassMethodInstantiator.from_p1"])
    ctx.match('Parser key "cls"')
    ctx.match("the following arguments are required: p1")
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args([f"--cls={__name__}.ClassMethodInstantiator.from_p1", "--cls.p1=2", "--cls.p3=-"])
    ctx.match("Option 'p3' is not accepted")


class FunctionInstantiator:
    def __init__(self, p1: float = 0.0, p2: str = "-"):
        self.p1 = p1
        self.p2 = p2


def function_instantiator(p2: str) -> FunctionInstantiator:
    return FunctionInstantiator(1.0, p2)


def test_function_instantiator(parser):
    parser.add_argument("--cls", type=FunctionInstantiator)
    cfg = parser.parse_args([f"--cls={__name__}.function_instantiator", "--cls.p2=y"])
    assert cfg.cls.class_path == f"{__name__}.function_instantiator"
    assert cfg.cls.init_args == Namespace(p2="y")
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, FunctionInstantiator)
    assert init.cls.p1 == 1.0
    assert init.cls.p2 == "y"

    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args([f"--cls={__name__}.function_instantiator", "--cls.p2=y", "--cls.p3=x"])
    ctx.match("Option 'p3' is not accepted")


def function_undefined_return(p1: int) -> "Undefined":  # type: ignore[name-defined]  # noqa: F821
    return FunctionInstantiator(p1, "x")  # pragma: no cover


def test_instantiator_undefined_return(parser, logger):
    parser.logger = logger
    parser.add_argument("--cls", type=FunctionInstantiator)
    with capture_logs(logger) as logs, pytest.raises(ArgumentError) as ctx:
        parser.parse_args([f"--cls={__name__}.function_undefined_return", "--cls.p1=2"])
    ctx.match("function_undefined_return does not correspond to a subclass of")
    assert "function_undefined_return does not correspond to a subclass of" in logs.getvalue()
    assert "Unable to evaluate types for" in logs.getvalue()


# importable instances


class dtype:
    pass


float32 = dtype()


def test_importable_instances(parser):
    parser.add_argument("--dtype", type=dtype)
    cfg = parser.parse_args([f"--dtype={__name__}.float32"])
    assert cfg.dtype is float32
    dump = json_or_yaml_load(parser.dump(cfg))
    assert dump == {"dtype": f"{__name__}.float32"}


def test_importable_instance_with_init_args(parser):
    parser.add_argument("--dtype", type=dtype)
    value = {"class_path": f"{__name__}.float32", "init_args": {"a": 1}}
    arg = f"--dtype={json.dumps(value)}"
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args([arg])
    ctx.match("float32 does not correspond to a subclass of dtype")


calendar_instance = Calendar(firstweekday=3)


def test_importable_instance_class_from_another_module(parser):
    parser.add_argument("--cal", type=Calendar)
    cfg = parser.parse_args([f"--cal={__name__}.calendar_instance"])
    assert cfg.cal is calendar_instance
    dump = json_or_yaml_load(parser.dump(cfg))
    assert dump == {"cal": f"{__name__}.calendar_instance"}
    assert parser.parse_string(parser.dump(cfg)).cal is calendar_instance


def test_importable_instances_in_list(parser):
    parser.add_argument("--cals", type=Optional[List[Calendar]])
    cfg = parser.parse_args([f'--cals=["{__name__}.calendar_instance"]'])
    assert cfg.cals == [calendar_instance]
    dump = json_or_yaml_load(parser.dump(cfg))
    assert dump == {"cals": [f"{__name__}.calendar_instance"]}


callable_instance = partial(sorted, reverse=True)


def test_importable_callable_instance_dump(parser):
    parser.add_argument("--fn", type=Optional[Callable])
    cfg = parser.parse_args([f"--fn={__name__}.callable_instance"])
    assert cfg.fn is callable_instance
    dump = json_or_yaml_load(parser.dump(cfg))
    assert dump == {"fn": f"{__name__}.callable_instance"}


# custom instantiation tests


class CustomInstantiationBase:
    pass


class CustomInstantiationSub(CustomInstantiationBase):
    pass


def instantiator(value):
    def instantiate(cls, *args, **kwargs):
        instance = cls(*args, **kwargs)
        instance.call = value
        return instance

    return instantiate


def test_custom_instantiation_argument_type(parser, clear_instantiators):
    parser.add_argument("--cls", type=CustomInstantiationBase)
    add_instantiator(instantiator("argument type"), CustomInstantiationBase)
    cfg = parser.parse_args(["--cls=CustomInstantiationBase"])
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, CustomInstantiationBase)
    assert init.cls.call == "argument type"


def test_custom_instantiation_unused_for_subclass(parser, clear_instantiators):
    parser.add_argument("--cls", type=CustomInstantiationBase)
    add_instantiator(instantiator("base"), CustomInstantiationBase, subclasses=False)
    cfg = parser.parse_args(["--cls=CustomInstantiationSub"])
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, CustomInstantiationSub)
    assert not hasattr(init.cls, "call")


def test_custom_instantiation_used_for_subclass(parser, clear_instantiators):
    parser.add_argument("--cls", type=CustomInstantiationBase)
    add_instantiator(instantiator("subclass"), CustomInstantiationBase, subclasses=True)
    cfg = parser.parse_args(["--cls=CustomInstantiationSub"])
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, CustomInstantiationSub)
    assert init.cls.call == "subclass"


def test_custom_instantiation_prepend(parser, clear_instantiators):
    parser.add_argument("--cls", type=CustomInstantiationBase)
    add_instantiator(instantiator("first"), CustomInstantiationSub)
    add_instantiator(instantiator("prepended"), CustomInstantiationBase, subclasses=True, prepend=True)
    assert len(_class_instantiators) == 2
    cfg = parser.parse_args(["--cls=CustomInstantiationSub"])
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, CustomInstantiationSub)
    assert init.cls.call == "prepended"


def test_custom_instantiation_replace(parser, clear_instantiators):
    first_instantiator = instantiator("first")
    second_instantiator = instantiator("second")
    parser.add_argument("--cls", type=CustomInstantiationBase)
    add_instantiator(first_instantiator, CustomInstantiationBase)
    add_instantiator(second_instantiator, CustomInstantiationBase)
    assert len(_class_instantiators) == 1
    assert list(_class_instantiators.values())[0] is second_instantiator


class CustomInstantiationNested:
    def __init__(self, sub: CustomInstantiationBase):
        self.sub = sub


def test_custom_instantiation_nested(parser, clear_instantiators):
    parser.add_argument("--cls", type=CustomInstantiationNested)
    add_instantiator(instantiator("nested"), CustomInstantiationBase, subclasses=True)
    cfg = parser.parse_args(["--cls=CustomInstantiationNested", "--cls.sub=CustomInstantiationSub"])
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, CustomInstantiationNested)
    assert isinstance(init.cls.sub, CustomInstantiationSub)
    assert init.cls.sub.call == "nested"


def test_call_scoped_instantiators(parser):
    parser.add_argument("--cls", type=CustomInstantiationBase)
    cfg = parser.parse_args(["--cls=CustomInstantiationSub"])
    init = parser.instantiate(cfg, instantiators=[(instantiator("scoped"), CustomInstantiationBase, True)])
    assert isinstance(init.cls, CustomInstantiationSub)
    assert init.cls.call == "scoped"
    init = parser.instantiate(cfg)
    assert not hasattr(init.cls, "call")


def test_call_scoped_instantiators_subclasses_false(parser):
    parser.add_argument("--cls", type=CustomInstantiationBase)
    cfg = parser.parse_args(["--cls=CustomInstantiationSub"])
    init = parser.instantiate(cfg, instantiators=[(instantiator("base"), CustomInstantiationBase, False)])
    assert isinstance(init.cls, CustomInstantiationSub)
    assert not hasattr(init.cls, "call")


def test_call_scoped_instantiators_first_match(parser):
    parser.add_argument("--cls", type=CustomInstantiationBase)
    cfg = parser.parse_args(["--cls=CustomInstantiationSub"])
    instantiators = [
        (instantiator("base"), CustomInstantiationBase, True),
        (instantiator("sub"), CustomInstantiationSub, True),
    ]
    init = parser.instantiate(cfg, instantiators=instantiators)
    assert init.cls.call == "base"
    init = parser.instantiate(cfg, instantiators=instantiators[::-1])
    assert init.cls.call == "sub"


def test_call_scoped_instantiators_before_global(parser, clear_instantiators):
    parser.add_argument("--cls", type=CustomInstantiationBase)
    add_instantiator(instantiator("global"), CustomInstantiationSub)
    cfg = parser.parse_args(["--cls=CustomInstantiationSub"])
    init = parser.instantiate(cfg, instantiators=[(instantiator("scoped"), CustomInstantiationBase, True)])
    assert init.cls.call == "scoped"
    init = parser.instantiate(cfg, instantiators=[(instantiator("scoped"), CustomInstantiationNested, True)])
    assert init.cls.call == "global"


def test_call_scoped_instantiators_nested(parser):
    parser.add_argument("--cls", type=CustomInstantiationNested)
    cfg = parser.parse_args(["--cls=CustomInstantiationNested", "--cls.sub=CustomInstantiationSub"])
    init = parser.instantiate(cfg, instantiators=[(instantiator("nested"), CustomInstantiationBase, True)])
    assert isinstance(init.cls.sub, CustomInstantiationSub)
    assert init.cls.sub.call == "nested"


class CustomInstantiationFactory(CustomInstantiationBase):
    def __init__(self, num: int, name: str = ""):
        self.num = num
        self.name = name


def test_call_scoped_instantiators_deferred_call(parser):
    parser.add_argument("--factory", type=Callable[[int], CustomInstantiationBase])
    cfg = parser.parse_args(["--factory=CustomInstantiationFactory", "--factory.name=x"])
    init = parser.instantiate(cfg, instantiators=[(instantiator("deferred"), CustomInstantiationBase, True)])
    instance = init.factory(3)
    assert isinstance(instance, CustomInstantiationFactory)
    assert (instance.num, instance.name) == (3, "x")
    assert instance.call == "deferred"


class CustomInstantiationOwnParser:
    def __init__(self):
        parser = ArgumentParser(exit_on_error=False)
        parser.add_argument("--cls", type=CustomInstantiationBase)
        self.init = parser.instantiate(parser.parse_args(["--cls=CustomInstantiationBase"]))


def test_call_scoped_instantiators_not_used_by_other_parsers(parser):
    parser.add_argument("--own", type=CustomInstantiationOwnParser)
    cfg = parser.parse_args(["--own=CustomInstantiationOwnParser"])
    init = parser.instantiate(cfg, instantiators=[(instantiator("scoped"), CustomInstantiationBase, True)])
    assert isinstance(init.own.init.cls, CustomInstantiationBase)
    assert not hasattr(init.own.init.cls, "call")


@pytest.mark.parametrize(
    "instantiators",
    [
        [(instantiator("x"), CustomInstantiationBase)],
        [("not callable", CustomInstantiationBase, True)],
        [(instantiator("x"), "not a class", True)],
        [(instantiator("x"), CustomInstantiationBase, "not a bool")],
        (instantiator("x"), CustomInstantiationBase, True),
    ],
)
def test_call_scoped_instantiators_invalid(parser, instantiators):
    parser.add_argument("--cls", type=CustomInstantiationBase)
    cfg = parser.parse_args(["--cls=CustomInstantiationBase"])
    with pytest.raises(ValueError, match="Expected instantiators to be a list of tuples"):
        parser.instantiate(cfg, instantiators=instantiators)


# environment tests


def test_subclass_env_help(parser):
    parser.env_prefix = "APP"
    parser.default_env = True
    parser.add_argument("--obj", type=BaseC)
    help_str = get_parser_help(parser)
    assert "ARG:   --obj OBJ" in help_str
    assert "ARG:   --obj.help" in help_str
    assert "ENV:   APP_OBJ" in help_str
    assert "APP_OBJ_HELP" not in help_str


def test_subclass_env_config(parser):
    parser.env_prefix = "APP"
    parser.default_env = True
    parser.add_argument("--obj", type=BaseC)
    env = {"APP_OBJ": '{"class_path": "SubA", "init_args": {"p": 4}}'}
    with patch.dict(os.environ, env):
        cfg = parser.parse_env()
    assert cfg.obj == Namespace(class_path=f"{__name__}.SubA", init_args=Namespace(p=4))


# nested subclass tests


class Nested:
    def __init__(self, obj: BaseC, p1: int = 0):
        self.obj = obj  # pragma: no cover


@pytest.mark.parametrize("prefix", ["", ".init_args"], ids=lambda v: f"prefix={v}")
def test_subclass_nested_parse(parser, prefix):
    parser.add_argument("--op", type=Nested)
    cfg = parser.parse_args(
        [
            f"--op={__name__}.Nested",
            f"--op{prefix}.p1=1",
            f"--op{prefix}.obj={__name__}.SubA",
            f"--op{prefix}.obj{prefix}.p=2",
        ]
    )
    assert cfg.op.class_path == f"{__name__}.Nested"
    assert cfg.op.init_args.p1 == 1
    assert cfg.op.init_args.obj.class_path == f"{__name__}.SubA"
    assert cfg.op.init_args.obj.init_args == Namespace(p=2)


class NestedNullable:
    def __init__(
        self,
        name: Optional[str] = "x",
        num: Optional[int] = 1,
        items: Optional[List[Optional[str]]] = None,
        data: Optional[Dict[str, Optional[str]]] = None,
    ):
        pass  # pragma: no cover


class NestedNullableParent:
    def __init__(self, obj: NestedNullable):
        pass  # pragma: no cover


@parser_modes
@pytest.mark.parametrize(
    ["option", "key", "expected"],
    [
        ("name=null", "name", None),
        ("num=null", "num", None),
        ('items=[null, "a"]', "items", [None, "a"]),
        ('data={"k": null}', "data", {"k": None}),
        ("data.k=null", "data", {"k": None}),
    ],
)
def test_subclass_nested_parse_null(parser, option, key, expected):
    parser.add_argument("--op", type=NestedNullableParent)
    cfg = parser.parse_args(["--op.obj=NestedNullable", f"--op.obj.{option}"])
    assert cfg.op.init_args.obj.init_args[key] == expected


def test_subclass_nested_help(parser):
    parser.add_argument("--op", type=Nested)
    help_str = get_parse_args_stdout(parser, [f"--op.help={__name__}.Nested", f"--op.obj.help={__name__}.SubA"])
    assert f"Help for --op.obj.help={__name__}.SubA" in help_str
    assert "--op.obj.p" in help_str
    help_str = get_parse_args_stdout(parser, [f"--op.help={__name__}.Nested", "--op.obj.help"])
    assert f"Help for --op.obj.help={__name__}.BaseC" in help_str
    assert "--op.obj.p" in help_str

    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args([f"--op.help={__name__}.Nested", "--op.p1=1"])
    ctx.match("Expected a nested --\\*.help option")


class RequiredParamSubModule:
    def __init__(self, p1: int, p2: int = 2, p3: int = 3):
        pass  # pragma: no cover


class RequiredParamModel:
    def __init__(self, sub_module: RequiredParamSubModule):
        pass  # pragma: no cover


def test_subclass_required_parameter_with_default_config_files(parser, tmp_cwd):
    defaults = {
        "model": {
            "sub_module": {
                "class_path": f"{__name__}.RequiredParamSubModule",
                "init_args": {
                    "p1": 4,
                    "p2": 5,
                },
            },
        },
    }
    defaults_path = Path("defaults.yaml")
    defaults_path.write_text(json_or_yaml_dump(defaults))

    parser.default_config_files = [defaults_path]
    parser.add_class_arguments(RequiredParamModel, "model")

    cfg = parser.parse_args(["--model.sub_module.init_args.p2=7"])

    expected = defaults["model"]
    expected["sub_module"]["init_args"]["p2"] = 7
    expected["sub_module"]["init_args"]["p3"] = 3
    assert cfg.model.as_dict() == expected


# short notation tests


def test_subclass_class_name_parse(parser):
    parser.add_argument("--op", type=Union[BaseC, GzipFile, None])
    cfg = parser.parse_args(["--op=SubA"])
    assert cfg.op.class_path == f"{__name__}.SubA"


def test_subclass_class_name_help(parser, allow_gzip_import_path):
    parser.add_argument("--op", type=Union[BaseC, GzipFile, None])
    help_str = get_parse_args_stdout(parser, ["--op.help=GzipFile"])
    assert "Help for --op.help=gzip.GzipFile" in help_str
    assert "--op.compresslevel" in help_str


class LocaleTextCalendar(Calendar):
    pass


def test_subclass_class_name_set_defaults(parser):
    parser.add_argument("--obj", type=BaseC)
    parser.set_defaults(
        {
            "obj": {
                "class_path": "SubA",
                "init_args": {
                    "p": 1,
                },
            }
        }
    )
    obj = parser.get_default("obj").as_dict()
    assert obj == {"class_path": f"{__name__}.SubA", "init_args": {"p": 1}}


def test_subclass_short_init_args(parser):
    parser.add_argument("--op", type=BaseC)
    cfg = parser.parse_args(["--op=SubA", "--op.p=2"])
    assert cfg.op.class_path == f"{__name__}.SubA"
    assert cfg.op.init_args == Namespace(p=2)


def test_subclass_invalid_class_name(parser):
    parser.add_argument("--op", type=BaseC)
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--op=NotASubclass", "--op.p=2"])
    ctx.match("NotASubclass")


def test_subclass_class_name_then_invalid_init_args(parser, allow_gzip_import_path):
    parser.add_argument("--op", type=Union[BaseC, GzipFile])
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--op=SubA", "--op=GzipFile", "--op.p=2"])
    ctx.match("Option 'p' is not accepted")


# dict parameter tests


class DictParam:
    def __init__(self, param: Dict[str, int]):
        pass  # pragma: no cover


@pytest.mark.parametrize("prefix", ["", ".init_args"])
def test_subclass_dict_parameter_command_line_set_items(parser, prefix):
    parser.add_argument("--val", type=DictParam)
    cfg = parser.parse_args(
        [
            "--val=DictParam",
            f"--val{prefix}.param.one=1",
            f"--val{prefix}.param.two=2",
        ]
    )
    assert cfg.val.class_path == f"{__name__}.DictParam"
    assert cfg.val.init_args.param == {"one": 1, "two": 2}


class MappingParamA:
    pass


class MappingParamB:
    def __init__(
        self,
        class_map: Mapping[str, MappingParamA],
        int_list: List[int],
    ):
        self.class_map = class_map
        self.int_list = int_list


def test_subclass_mapping_parameter(parser, subtests):
    parser.add_class_arguments(MappingParamB, "b")
    config = {
        "b": {
            "class_map": {
                "one": {"class_path": f"{__name__}.MappingParamA"},
            },
            "int_list": [1],
        },
    }

    with subtests.test("parse"):
        cfg = parser.parse_object(config)
        assert cfg.b.class_map == {"one": Namespace(class_path=f"{__name__}.MappingParamA")}
        assert cfg.b.int_list == [1]

    with subtests.test("instantiate"):
        init = parser.instantiate(cfg)
        assert isinstance(init.b, MappingParamB)
        assert isinstance(init.b.class_map, dict)
        assert isinstance(init.b.class_map["one"], MappingParamA)

    with subtests.test("parse error"):
        config["b"]["int_list"] = config["b"]["class_map"]
        with pytest.raises(ArgumentError) as ctx:
            parser.parse_object(config)
        ctx.match('key "b.int_list"')


class Module:
    pass


class Network(Module):
    def __init__(self, sub_network: Module, some_dict: Dict[str, Any] = {}):
        pass  # pragma: no cover


class Model:
    def __init__(self, encoder: Module):
        pass  # pragma: no cover


def test_subclass_dict_parameter_deep(parser):
    parser.add_argument("--cfg", action="config")
    parser.add_class_arguments(Model, "model")

    config = {
        "model": {
            "encoder": {
                "class_path": f"{__name__}.Network",
                "init_args": {
                    "some_dict": {"a": 1},
                    "sub_network": {
                        "class_path": f"{__name__}.Network",
                        "init_args": {
                            "some_dict": {"b": 2},
                            "sub_network": {"class_path": f"{__name__}.Module"},
                        },
                    },
                },
            },
        },
    }

    cfg = parser.parse_args([f"--cfg={json_or_yaml_dump(config)}"])
    assert cfg.model.encoder.init_args.some_dict == {"a": 1}
    assert cfg.model.encoder.init_args.sub_network.init_args.some_dict == {"b": 2}
    assert cfg.model.as_dict() == config["model"]


# list append tests


class ListAppend:
    def __init__(self, p1: int = 0, p2: int = 0):
        pass  # pragma: no cover


@pytest.mark.parametrize("list_type", [List, Iterable])
def test_subclass_list_append_single(parser, list_type):
    parser.add_argument("--val", type=Union[ListAppend, list_type[ListAppend]])
    cfg = parser.parse_args([f"--val+={__name__}.ListAppend", "--val.p1=1", "--val.p2=2", "--val.p1=3"])
    assert cfg.val == [Namespace(class_path=f"{__name__}.ListAppend", init_args=Namespace(p1=3, p2=2))]
    cfg = parser.parse_args(["--val+=ListAppend", "--val.p2=2", "--val.p1=1"])
    assert cfg.val == [Namespace(class_path=f"{__name__}.ListAppend", init_args=Namespace(p1=1, p2=2))]
    assert " --val+ " in get_parser_help(parser)


@final
class IterableAppendObjs:
    def __init__(self, obj: Union[BaseC, Iterable[BaseC], bool] = True):
        self.obj = obj  # pragma: no cover


def test_subclass_list_append_nonclass_default(parser):
    parser.add_argument("cls", type=IterableAppendObjs)

    cfg = parser.parse_args([f"--cls.obj={__name__}.SubA", "--cls.obj.p=2"])
    assert not isinstance(cfg.cls.obj, list)
    assert cfg.cls.obj.class_path == f"{__name__}.SubA"
    assert cfg.cls.obj.init_args.p == 2

    cfg = parser.parse_args([f"--cls.obj={__name__}.SubA", f"--cls.obj+={__name__}.SubB"])
    assert isinstance(cfg.cls.obj, list)
    assert [c.class_path for c in cfg.cls.obj] == [f"{__name__}.SubA", f"{__name__}.SubB"]


class ListAppendObjs:
    def __init__(self, objs: Optional[Union[BaseC, List[BaseC]]] = None):
        self.objs = objs  # pragma: no cover


def test_subclass_list_append_multiple(parser):
    parser.add_class_arguments(ListAppendObjs, "a")
    cfg = parser.parse_args(
        [
            "--a.objs+=BaseC",
            "--a.objs.p=3",
            "--a.objs+=SubA",
            "--a.objs.p=1",
        ]
    )
    assert [x.class_path for x in cfg.a.objs] == [f"{__name__}.BaseC", f"{__name__}.SubA"]
    assert [x.init_args.p for x in cfg.a.objs] == [3, 1]
    cfg = parser.parse_args([f"--a={json.dumps(cfg.a.as_dict())}", "--a.objs.p=4"])
    assert Namespace(p=4) == cfg.a.objs[-1].init_args
    args = ["--a.objs+=Invalid", "--a.objs+=SubA"]
    with pytest.raises(ArgumentError, match="Expected a dot import path or the name of a known subclass of BaseC"):
        parser.parse_args(args)
    with pytest.raises(ArgumentError, match="Expected a dot import path or the name of a known subclass of BaseC"):
        parser.parse_args(args + ["--print_config"])


def test_subcommand_subclass_list_append_multiple(parser, subparser):
    subparser.add_class_arguments(ListAppendObjs, "a")
    subcommands = parser.add_subcommands()
    subcommands.add_subcommand("cmd", subparser)
    cfg = parser.parse_args(
        [
            "cmd",
            "--a.objs+=BaseC",
            "--a.objs.p=3",
            "--a.objs+=SubA",
            "--a.objs.p=1",
        ]
    )
    assert [x.class_path for x in cfg.cmd.a.objs] == [f"{__name__}.BaseC", f"{__name__}.SubA"]
    assert [x.init_args.p for x in cfg.cmd.a.objs] == [3, 1]
    cfg = parser.parse_args(["cmd", f"--a={json.dumps(cfg.cmd.a.as_dict())}", "--a.objs.p=4"])
    assert Namespace(p=4) == cfg.cmd.a.objs[-1].init_args
    args = ["cmd", "--a.objs+=Invalid", "--a.objs+=SubA"]
    with pytest.raises(ArgumentError, match="Expected a dot import path or the name of a known subclass of BaseC"):
        parser.parse_args(args)
    with pytest.raises(ArgumentError, match="Expected a dot import path or the name of a known subclass of BaseC"):
        parser.parse_args(args + ["--print_config"])


# type Any tests


class AnySubclasses:
    def __init__(self, obj1: BaseC, obj2: Any):
        self.obj1 = obj1
        self.obj2 = obj2


def test_type_any_subclasses(parser, parsing_settings_patch):
    set_parsing_settings(instantiate_subclass_spec_in_any=True)
    parser.add_argument("--any", type=Any)
    value = {
        "class_path": f"{__name__}.AnySubclasses",
        "init_args": {
            "obj1": {
                "class_path": f"{__name__}.SubA",
                "init_args": {"p": 1},
            },
            "obj2": {
                "class_path": f"{__name__}.SubB",
                "init_args": {"p": 2},
            },
        },
    }

    cfg = parser.parse_args([f"--any={json.dumps(value)}"])
    init = parser.instantiate(cfg)
    assert isinstance(init.any, AnySubclasses)
    assert isinstance(init.any.obj1, SubA)
    assert isinstance(init.any.obj2, SubB)
    assert init.any.obj1.p == 1
    assert init.any.obj2.p == 2

    value["init_args"]["obj2"]["class_path"] = "does.not.exist"
    args = [f"--any={json.dumps(value)}"]
    with pytest.raises(ArgumentError, match="Invalid subclass spec given as value for type Any"):
        parser.parse_args(args)


def test_type_any_list_of_subclasses(parser, parsing_settings_patch):
    set_parsing_settings(instantiate_subclass_spec_in_any=True)
    parser.add_argument("--any", type=Any)
    value = [
        {
            "class_path": f"{__name__}.SubA",
            "init_args": {"p": 1},
        },
        {
            "class_path": f"{__name__}.SubB",
            "init_args": {"p": 2},
        },
    ]

    cfg = parser.parse_args([f"--any={json.dumps(value)}"])
    init = parser.instantiate(cfg)
    assert isinstance(init.any, list)
    assert len(init.any) == 2
    assert isinstance(init.any[0], SubA)
    assert isinstance(init.any[1], SubB)
    assert init.any[0].p == 1
    assert init.any[1].p == 2


def test_type_any_dict_of_subclasses(parser, parsing_settings_patch):
    set_parsing_settings(instantiate_subclass_spec_in_any=True)
    parser.add_argument("--any", type=Any)
    value = {
        "k1": {
            "class_path": f"{__name__}.SubA",
            "init_args": {"p": 1},
        },
        "k2": {
            "class_path": f"{__name__}.SubB",
            "init_args": {"p": 2},
        },
    }

    cfg = parser.parse_args([f"--any={json.dumps(value)}"])
    init = parser.instantiate(cfg)
    assert isinstance(init.any, dict)
    assert len(init.any) == 2
    assert isinstance(init.any["k1"], SubA)
    assert isinstance(init.any["k2"], SubB)
    assert init.any["k1"].p == 1
    assert init.any["k2"].p == 2


# override tests


class OverrideA(BaseC):
    def __init__(self, pa: str = "a", pc: str = "", **kwds):
        super().__init__(**kwds)  # pragma: no cover


class OverrideB(BaseC):
    def __init__(self, pb: str = "b", pc: int = 4, **kwds):
        super().__init__(**kwds)  # pragma: no cover


def test_subclass_discard_init_args(parser, logger):
    parser.logger = logger
    parser.add_subclass_arguments(BaseC, "obj")

    with capture_logs(logger) as logs:
        cfg = parser.parse_args(
            [
                f"--obj.class_path={__name__}.OverrideA",
                "--obj.init_args.pa=A",
                "--obj.init_args.pc=X",
                "--obj.init_args.p=3",
                f"--obj.class_path={__name__}.OverrideB",
                "--obj.init_args.pb=B",
            ]
        )

    assert "discarding init_args: {'pa': 'A', 'pc': 'X', 'p': 3}" in logs.getvalue()
    assert cfg.obj.class_path == f"{__name__}.OverrideB"
    assert cfg.obj.init_args == Namespace(pb="B", pc=4, p=0)


class OverrideChildBase:
    pass


class OverrideChildA(OverrideChildBase):
    def __init__(self, a: int = 0):
        pass  # pragma: no cover


class OverrideChildB(OverrideChildBase):
    def __init__(self, b: int = 0):
        pass  # pragma: no cover


class OverrideParent:
    def __init__(self, c: OverrideChildBase):
        pass  # pragma: no cover


def test_subclass_discard_init_args_nested(parser, logger):
    parser.logger = logger
    parser.add_subclass_arguments(OverrideParent, "p")

    with capture_logs(logger) as logs:
        cfg = parser.parse_args(
            [
                "--p=OverrideParent",
                "--p.init_args.c=OverrideChildA",
                "--p.init_args.c.init_args.a=1",
                "--p.init_args.c=OverrideChildB",
                "--p.init_args.c.init_args.b=2",
            ]
        )

    assert "discarding init_args: {'a': 1}" in logs.getvalue()
    assert cfg.p.class_path == f"{__name__}.OverrideParent"
    assert cfg.p.init_args.c.class_path == f"{__name__}.OverrideChildB"
    assert cfg.p.init_args.c.init_args == Namespace(b=2)


class OverrideMixed(BaseC):
    def __init__(self, *args, param: int = 0, **kwargs):
        super().__init__(*args, **kwargs)  # pragma: no cover


class OverrideMixedMain:
    def __init__(self, obj: Union[BaseC, bool] = lazy_instance(OverrideMixed, param=1)):
        self.obj = obj  # pragma: no cover


def test_subclass_discard_init_args_mixed_type(parser, logger):
    _cached_class_parsers.clear()
    parser.logger = logger
    with capture_logs(logger) as logs:
        parser.add_class_arguments(OverrideMixedMain, "main")
    assert "Parsed object: Namespace(param=1)" in logs.getvalue()
    with capture_logs(logger) as logs:
        parser.parse_args(["--main.obj=BaseC"])
    assert "discarding init_args: {'param': 1, 'p': 0}" in logs.getvalue()


class OverrideBase:
    def __init__(self, b: int = 1):
        pass  # pragma: no cover


class OverrideSub1(OverrideBase):
    def __init__(self, s1: str = "-"):
        pass  # pragma: no cover


class OverrideSub2(OverrideBase):
    def __init__(self, s2: str = "-"):
        pass  # pragma: no cover


def test_subclass_discard_init_args_config_with_default(parser, logger):
    parser.logger = logger
    parser.add_argument("--cfg", action="config")
    with capture_logs(logger) as logs:
        parser.add_argument("--s", type=OverrideBase, default=lazy_instance(OverrideSub1, s1="v1"))
    assert "Parsed object: Namespace(s1='v1')" in logs.getvalue()

    config = {"s": {"class_path": "OverrideSub2", "init_args": {"s2": "v2"}}}
    with capture_logs(logger) as logs:
        cfg = parser.parse_args([f"--cfg={json.dumps(config)}"])

    assert "discarding init_args: {'s1': 'v1'}" in logs.getvalue()
    assert cfg.s.class_path == f"{__name__}.OverrideSub2"
    assert cfg.s.init_args == Namespace(s2="v2")


class OverrideDefaultConfig(BaseC):
    def __init__(self, *args, param: str = "0", **kwargs):
        super().__init__(*args, **kwargs)


def test_subclass_discard_init_args_with_default_config_files(parser, tmp_cwd, logger):
    _cached_class_parsers.clear()
    config = {
        "class_path": f"{__name__}.OverrideDefaultConfig",
        "init_args": {"p": 2, "param": "1"},
    }
    config_path = tmp_cwd / "config.yaml"
    config_path.write_text(json.dumps({"obj": config}))

    parser.default_config_files = [config_path]
    parser.add_argument("--obj", type=Optional[BaseC])

    init = parser.instantiate(parser.get_defaults())
    assert isinstance(init.obj, OverrideDefaultConfig)

    parser.logger = logger
    with capture_logs(logger) as logs:
        cfg = parser.parse_args([f'--obj={{"class_path": "{__name__}.BaseC", "init_args": {{"p": 3}}}}'])
    assert "discarding init_args: {'param': '1', 'p': 2}" in logs.getvalue()
    assert cfg.obj.init_args == Namespace(p=3)
    assert type(parser.instantiate(cfg).obj) is BaseC


class Arch:
    def __init__(self, a: int = 1):
        pass  # pragma: no cover


class ArchB(Arch):
    def __init__(self, a: int = 2, b: int = 3):
        pass  # pragma: no cover


class ArchC(Arch):
    def __init__(self, a: int = 4, c: int = 5):
        pass  # pragma: no cover


def test_subclass_subcommand_set_defaults_discard_init_args(parser, subparser, logger):
    subcommands = parser.add_subcommands()
    subparser.add_argument("--arch", type=Arch)

    default = {"class_path": f"{__name__}.ArchB"}
    value = {"class_path": f"{__name__}.ArchC", "init_args": {"a": 10, "c": 11}}

    subparser.set_defaults(arch=default)
    parser.logger = logger
    subcommands.add_subcommand("fit", subparser)

    with capture_logs(logger) as logs:
        cfg = parser.parse_args(["fit", f"--arch={json.dumps(value)}"])
    assert "discarding init_args: {'a': 2, 'b': 3}" in logs.getvalue()
    assert cfg.fit.arch.as_dict() == value


class ConfigDiscardBase:
    def __init__(self, b: float = 0.5):
        pass


class ConfigDiscardSub1(ConfigDiscardBase):
    def __init__(self, s1: str = "x", **kwargs):
        super().__init__(**kwargs)  # pragma: no cover


class ConfigDiscardSub2(ConfigDiscardBase):
    def __init__(self, s2: int = 3, **kwargs):
        super().__init__(**kwargs)


class ConfigDiscardMain:
    def __init__(self, sub: ConfigDiscardBase = lazy_instance(ConfigDiscardSub1)):
        self.sub = sub


@pytest.mark.parametrize("method", ["class", "subclass"])
def test_discard_init_args_config_nested(parser, logger, tmp_cwd, method):
    parser.logger = logger
    parser.add_argument("--cfg", action="config")

    subconfig = {
        "sub": {
            "class_path": f"{__name__}.ConfigDiscardSub2",
            "init_args": {"s2": 4},
        }
    }
    if method == "class":
        config = {"main": subconfig}
        with capture_logs(logger) as logs:
            parser.add_class_arguments(ConfigDiscardMain, "main")
        assert "Parsed object: Namespace()" in logs.getvalue()
    else:
        config = {
            "main": {
                "class_path": f"{__name__}.ConfigDiscardMain",
                "init_args": subconfig,
            }
        }
        parser.add_subclass_arguments(ConfigDiscardMain, "main")
        with capture_logs(logger) as logs:
            parser.set_defaults(main=lazy_instance(ConfigDiscardMain))
        assert "Parsed object: Namespace()" in logs.getvalue()

    config_path = Path("config.yaml")
    config_path.write_text(json_or_yaml_dump(config))

    with capture_logs(logger) as logs:
        cfg = parser.parse_args([f"--cfg={config_path}"])
    assert "discarding init_args: {'s1': 'x', 'b': 0.5}" in logs.getvalue()
    init = parser.instantiate(cfg)
    assert isinstance(init.main, ConfigDiscardMain)
    assert isinstance(init.main.sub, ConfigDiscardSub2)


class DictDiscardBase:
    def __init__(self, b: float = 0.5):
        pass  # pragma: no cover


class DictDiscardSub1(DictDiscardBase):
    def __init__(self, s1: int = 3, **kwargs):
        super().__init__(**kwargs)  # pragma: no cover


class DictDiscardSub2(DictDiscardBase):
    def __init__(self, s2: int = 4, **kwargs):
        super().__init__(**kwargs)  # pragma: no cover


class DictDiscardMain:
    def __init__(self, sub: Optional[dict] = None):
        self.sub = sub


class SwitchBase:
    pass


class SwitchNested:
    def __init__(self, x: int = 1, y: int = 2):
        pass  # pragma: no cover


class SwitchFrom(SwitchBase):
    def __init__(self, path: str = "from.json", size: int = 1, nested: Optional[SwitchNested] = None):
        pass  # pragma: no cover


class SwitchTo(SwitchBase):
    def __init__(self, path: str = "to.db", size: int = 2, nested: Optional[SwitchNested] = None):
        pass  # pragma: no cover


class SwitchBool(SwitchBase):
    def __init__(self, size: bool = False):
        pass  # pragma: no cover


class SwitchKwargs(SwitchBase):
    def __init__(self, size: int = 3, **kwargs):
        pass  # pragma: no cover


switch_from = f"{__name__}.SwitchFrom"
switch_to = f"{__name__}.SwitchTo"


@pytest.fixture
def switch_parser(parser):
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--data", type=SwitchBase, default=lazy_instance(SwitchFrom, path="custom.json"))
    return parser


# default: discard on class change, keep for the same class


def test_class_path_change_discards_command_line_values(switch_parser):
    cfg = switch_parser.parse_args(["--data.size=5", "--data=SwitchTo"])
    assert cfg.data.class_path == switch_to
    assert cfg.data.init_args == Namespace(path="to.db", size=2, nested=None)


def test_class_path_change_discards_parser_defaults(switch_parser):
    cfg = switch_parser.parse_args(["--data=SwitchTo"])
    assert cfg.data.init_args.path == "to.db"


def test_class_path_change_discards_config_values(switch_parser, tmp_cwd):
    Path("config.yaml").write_text(json_or_yaml_dump({"data": {"class_path": switch_from, "init_args": {"size": 5}}}))
    cfg = switch_parser.parse_args(["--cfg=config.yaml", "--data=SwitchTo"])
    assert cfg.data.init_args.size == 2


def test_class_path_change_in_config_discards_prior_values(switch_parser, tmp_cwd):
    Path("config.yaml").write_text(json_or_yaml_dump({"data": {"class_path": switch_to, "init_args": {"size": 3}}}))
    cfg = switch_parser.parse_args(["--data.size=5", "--cfg=config.yaml"])
    assert cfg.data.init_args == Namespace(path="to.db", size=3, nested=None)


def test_class_path_change_environment_discards_defaults(parser, monkeypatch):
    parser.env_prefix = "APP"
    parser.default_env = True
    parser.add_argument("--data", type=SwitchBase, default=lazy_instance(SwitchFrom, path="custom.json"))
    monkeypatch.setenv("APP_DATA", json.dumps({"class_path": switch_to, "init_args": {"size": 6}}))
    cfg = parser.parse_args([])
    assert cfg.data.init_args.path == "to.db"
    assert cfg.data.init_args.size == 6


def test_class_path_change_then_value_given(switch_parser):
    cfg = switch_parser.parse_args(["--data=SwitchTo", "--data.size=5"])
    assert cfg.data.init_args.size == 5
    assert cfg.data.init_args.path == "to.db"


def test_class_path_same_keeps_values(switch_parser):
    cfg = switch_parser.parse_args(["--data.size=5", "--data=SwitchFrom"])
    assert cfg.data.init_args.size == 5
    assert cfg.data.init_args.path == "custom.json"


def test_class_path_same_layered_configs_merged(switch_parser, tmp_cwd):
    Path("a.yaml").write_text(json_or_yaml_dump({"data": {"class_path": switch_to, "init_args": {"size": 3}}}))
    Path("b.yaml").write_text(json_or_yaml_dump({"data": {"class_path": switch_to, "init_args": {"path": "b"}}}))
    cfg = switch_parser.parse_args(["--cfg=a.yaml", "--cfg=b.yaml"])
    assert cfg.data.init_args.size == 3
    assert cfg.data.init_args.path == "b"


def test_class_path_change_list_item_discards(parser):
    parser.add_argument("--data", type=list[SwitchBase], default=[lazy_instance(SwitchFrom, size=5)])
    cfg = parser.parse_args([f"--data={json.dumps([{'class_path': switch_to}])}"])
    assert cfg.data[0].init_args.size == 2


def test_class_path_change_callable_discards(parser):
    parser.add_argument("--data", type=Callable[[], SwitchBase], default=lazy_instance(SwitchFrom, size=5))
    cfg = parser.parse_args(["--data=SwitchTo"])
    assert cfg.data.init_args.size == 2


def test_class_path_change_discards_dict_kwargs(parser, tmp_cwd):
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--data", type=SwitchBase)
    cfg = parser.parse_args(["--data=SwitchKwargs", "--data.dict_kwargs.extra=1", "--data=SwitchTo"])
    assert "dict_kwargs" not in cfg.data
    Path("a.yaml").write_text(json_or_yaml_dump({"data": {"class_path": "SwitchKwargs", "dict_kwargs": {"extra": 1}}}))
    Path("b.yaml").write_text(json_or_yaml_dump({"data": {"class_path": switch_to}}))
    cfg = parser.parse_args(["--cfg=a.yaml", "--cfg=b.yaml"])
    assert "dict_kwargs" not in cfg.data


def test_class_path_change_logs_discarded(parser, logger):
    parser.logger = logger
    with capture_logs(logger) as logs:
        parser.add_argument("--data", type=SwitchBase, default=lazy_instance(SwitchFrom, size=5))
    assert "Parsed object: Namespace(size=5)" in logs.getvalue()
    with capture_logs(logger) as logs:
        parser.parse_args(["--data=SwitchTo"])
    assert f"Due to class_path change from {switch_from!r} to {switch_to!r}, discarding init_args:" in logs.getvalue()


# keep


def test_prior_init_args_keep_command_line(switch_parser):
    cfg = switch_parser.parse_args(["--data.size=5", "--data:keep=SwitchTo"])
    assert cfg.data.class_path == switch_to
    assert cfg.data.init_args == Namespace(path="custom.json", size=5, nested=None)


def test_prior_init_args_keep_not_signature_defaults(parser):
    parser.add_argument("--data", type=SwitchBase, default=lazy_instance(SwitchFrom))
    cfg = parser.parse_args(["--data.size=5", "--data:keep=SwitchTo"])
    assert cfg.data.init_args.size == 5
    assert cfg.data.init_args.path == "to.db"


def test_prior_init_args_keep_given_value_equal_to_signature_default(parser):
    parser.add_argument("--data", type=SwitchBase, default=lazy_instance(SwitchFrom))
    cfg = parser.parse_args(["--data.size=1", "--data:keep=SwitchTo"])
    assert cfg.data.init_args.size == 1


def test_prior_init_args_keep_config(switch_parser, tmp_cwd):
    Path("a.yaml").write_text(json_or_yaml_dump({"data": {"class_path": switch_from, "init_args": {"size": 5}}}))
    Path("b.yaml").write_text(json_or_yaml_dump({"data": {"class_path": switch_to, "prior_init_args": "keep"}}))
    cfg = switch_parser.parse_args(["--cfg=a.yaml", "--cfg=b.yaml"])
    assert cfg.data.class_path == switch_to
    assert cfg.data.init_args == Namespace(path="custom.json", size=5, nested=None)


def test_prior_init_args_keep_default_config_file(parser, tmp_cwd):
    Path("defaults.yaml").write_text(json_or_yaml_dump({"data": {"class_path": switch_from, "init_args": {"size": 7}}}))
    parser.default_config_files = ["defaults.yaml"]
    parser.add_argument("--data", type=SwitchBase)
    cfg = parser.parse_args(["--data:keep=SwitchTo"])
    assert cfg.data.init_args.size == 7
    assert cfg.data.init_args.path == "to.db"


def test_prior_init_args_keep_json_value(switch_parser):
    value = json.dumps({"class_path": "SwitchTo", "init_args": {"path": "given"}})
    cfg = switch_parser.parse_args(["--data.size=5", f"--data:keep={value}"])
    assert cfg.data.init_args == Namespace(path="given", size=5, nested=None)


def test_prior_init_args_keep_nested(parser):
    parser.add_argument("--data", type=SwitchBase, default=lazy_instance(SwitchFrom))
    cfg = parser.parse_args(["--data.nested=SwitchNested", "--data.nested.x=9", "--data:keep=SwitchTo"])
    assert cfg.data.init_args.nested.init_args == Namespace(x=9, y=2)
    assert cfg.data.init_args.size == 2


def test_prior_init_args_keep_not_accepted_dropped(parser, logger):
    parser.logger = logger
    with capture_logs(logger) as logs:
        parser.add_argument("--data", type=SwitchBase, default=lazy_instance(SwitchFrom))
    assert "Parsed object: Namespace()" in logs.getvalue()
    with capture_logs(logger) as logs:
        cfg = parser.parse_args(["--data.path=given", "--data:keep=SwitchBool"])
    assert cfg.data.init_args == Namespace(size=False)
    assert "discarding init_args: {'path': 'given'}" in logs.getvalue()


def test_prior_init_args_keep_invalid_type_given_again(parser):
    parser.add_argument("--data", type=SwitchBase, default=lazy_instance(SwitchFrom))
    value = {"class_path": "SwitchBool", "init_args": {"size": True}, "prior_init_args": "keep"}
    cfg = parser.parse_args(["--data.size=5", f"--data={json.dumps(value)}"])
    assert cfg.data.init_args == Namespace(size=True)


def test_prior_init_args_keep_invalid_type(parser):
    parser.add_argument("--data", type=SwitchBase, default=lazy_instance(SwitchFrom))
    with pytest.raises(ArgumentError, match="init_args kept due to prior_init_args 'keep' not valid for"):
        parser.parse_args(["--data.size=5", "--data:keep=SwitchBool"])


def test_prior_init_args_keep_same_class(switch_parser):
    cfg = switch_parser.parse_args(["--data.size=5", "--data:keep=SwitchFrom"])
    assert cfg.data.init_args == Namespace(path="custom.json", size=5, nested=None)


def test_prior_init_args_keep_list_item(parser, tmp_cwd):
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--data", type=list[SwitchBase])
    Path("a.yaml").write_text(json_or_yaml_dump({"data": [{"class_path": switch_from, "init_args": {"size": 5}}]}))
    Path("b.yaml").write_text(json_or_yaml_dump({"data": [{"class_path": switch_to, "prior_init_args": "keep"}]}))
    cfg = parser.parse_args(["--cfg=a.yaml", "--cfg=b.yaml"])
    assert cfg.data[0].init_args == Namespace(path="to.db", size=5, nested=None)


# discard


def test_prior_init_args_discard_same_class(switch_parser):
    cfg = switch_parser.parse_args(["--data.size=5", "--data:discard=SwitchFrom"])
    assert cfg.data.class_path == switch_from
    assert cfg.data.init_args == Namespace(path="from.json", size=1, nested=None)


def test_prior_init_args_discard_logs(switch_parser, logger):
    switch_parser.logger = logger
    with capture_logs(logger) as logs:
        switch_parser.parse_args(["--data.size=5", "--data:discard=SwitchFrom"])
    assert f"Due to prior_init_args 'discard' of {switch_from!r}, discarding init_args: {{'path'" in logs.getvalue()


def test_prior_init_args_discard_null(parser):
    parser.add_argument("--data", type=Optional[SwitchBase], default=lazy_instance(SwitchFrom))
    cfg = parser.parse_args(["--data:discard=null"])
    assert cfg.data is None


def test_prior_init_args_discard_then_value_given(switch_parser):
    cfg = switch_parser.parse_args(["--data:discard=SwitchFrom", "--data.size=5"])
    assert cfg.data.init_args == Namespace(path="from.json", size=5, nested=None)


def test_prior_init_args_discard_config_same_class(switch_parser, tmp_cwd):
    Path("a.yaml").write_text(json_or_yaml_dump({"data": {"class_path": switch_from, "init_args": {"size": 5}}}))
    Path("b.yaml").write_text(json_or_yaml_dump({"data": {"prior_init_args": "discard", "init_args": {"size": 6}}}))
    cfg = switch_parser.parse_args(["--cfg=a.yaml", "--cfg=b.yaml"])
    assert cfg.data.class_path == switch_from
    assert cfg.data.init_args == Namespace(path="from.json", size=6, nested=None)


def test_prior_init_args_discard_config_without_class_path(switch_parser, tmp_cwd):
    Path("config.yaml").write_text(json_or_yaml_dump({"data": {"prior_init_args": "discard"}}))
    cfg = switch_parser.parse_args(["--data.size=5", "--cfg=config.yaml"])
    assert cfg.data.class_path == switch_from
    assert cfg.data.init_args == Namespace(path="from.json", size=1, nested=None)


def test_prior_init_args_discard_parse_object(switch_parser):
    cfg = switch_parser.parse_object({"data": {"class_path": switch_from, "prior_init_args": "discard"}})
    assert cfg.data.init_args.path == "from.json"


def test_prior_init_args_discard_dict_kwargs(parser):
    parser.add_argument("--data", type=SwitchBase)
    cfg = parser.parse_args(["--data=SwitchKwargs", "--data.dict_kwargs.extra=1", "--data:discard=SwitchKwargs"])
    assert "dict_kwargs" not in cfg.data


def test_prior_init_args_discard_nested(parser):
    parser.add_argument("--data", type=SwitchBase, default=lazy_instance(SwitchFrom))
    args = ["--data.size=5", "--data.nested=SwitchNested", "--data.nested.x=9", "--data.nested:discard=SwitchNested"]
    cfg = parser.parse_args(args)
    assert cfg.data.init_args.size == 5
    assert cfg.data.init_args.nested.init_args == Namespace(x=1, y=2)


def test_prior_init_args_discard_not_in_dump(switch_parser):
    cfg = switch_parser.parse_args(["--data:discard=SwitchFrom"])
    dump = json_or_yaml_load(switch_parser.dump(cfg))
    assert dump["data"] == {"class_path": switch_from, "init_args": {"path": "from.json", "size": 1}}


# misuse


def test_prior_init_args_invalid_value(switch_parser):
    value = json.dumps({"class_path": "SwitchTo", "prior_init_args": "maybe"})
    with pytest.raises(ArgumentError, match="Expected prior_init_args to be 'keep' or 'discard', got 'maybe'"):
        switch_parser.parse_args([f"--data={value}"])


def test_prior_init_args_invalid_type(switch_parser):
    value = json.dumps({"class_path": "SwitchTo", "prior_init_args": ["keep"]})
    with pytest.raises(ArgumentError, match=r"Expected prior_init_args to be 'keep' or 'discard', got \['keep'\]"):
        switch_parser.parse_args([f"--data={value}"])


def test_prior_init_args_suffix_requires_value(switch_parser):
    with pytest.raises(ArgumentError, match="expected one argument"):
        switch_parser.parse_args(["--data:discard"])


def test_prior_init_args_suffix_not_for_non_class_option(parser):
    parser.add_argument("--num", type=int)
    with pytest.raises(ArgumentError, match="unrecognized arguments: --num:keep"):
        parser.parse_args(["--num:keep=1"])


def test_prior_init_args_suffix_not_for_list_option(parser):
    parser.add_argument("--data", type=list[SwitchBase])
    with pytest.raises(ArgumentError, match="unrecognized arguments: --data:keep"):
        parser.parse_args(["--data:keep=SwitchTo"])


def test_prior_init_args_suffix_in_help(switch_parser):
    help_str = get_parser_help(switch_parser)
    options = [line.split()[0] for line in help_str.splitlines() if line.startswith("  -")]
    assert "--data" in options
    assert not [o for o in options if ":" in o]
    assert "keep or discard prior init_args: --data:keep, --data:discard)" in " ".join(help_str.split())


def test_subclass_discard_init_args_dict_looks_like_subclass(parser, logger, tmp_cwd):
    parser.logger = logger
    parser.add_argument("--cfg", action="config")
    parser.add_subclass_arguments(DictDiscardMain, "main")
    with capture_logs(logger) as logs:
        parser.set_defaults(main=lazy_instance(DictDiscardMain))
    assert "Parsed object: Namespace()" in logs.getvalue()

    configs, subconfigs, config_paths = {}, {}, {}
    for c in [1, 2]:
        subconfigs[c] = {
            "sub": {
                "class_path": f"{__name__}.DictDiscardSub{c}",
                "init_args": {f"s{c}": c},
            }
        }
        configs[c] = {
            "main": {
                "class_path": f"{__name__}.DictDiscardMain",
                "init_args": subconfigs[c],
            }
        }
        config_paths[c] = Path(f"config{c}.yaml")
        config_paths[c].write_text(json_or_yaml_dump(configs[c]))

    with capture_logs(logger) as logs:
        cfg = parser.parse_args([f"--cfg={config_paths[1]}", f"--cfg={config_paths[2]}"])
    assert "discarding init_args: {'s1': 1}" in logs.getvalue()
    init = parser.instantiate(cfg)
    assert isinstance(init.main, DictDiscardMain)
    assert isinstance(init.main.sub, dict)
    assert init.main.sub["init_args"]["s2"] == 2


# unresolved parameters tests


class UnresolvedParams:
    def __init__(self, p1: int = 1, p2: str = "2", **kwargs):
        self.kwargs = kwargs


def test_subclass_unresolved_parameters(parser, subtests):
    config = {
        "cls": {
            "class_path": f"{__name__}.UnresolvedParams",
            "init_args": {"p1": 5},
            "dict_kwargs": {
                "p2": "6",
                "p3": 7.0,
                "p4": "x",
            },
        }
    }
    expected = Namespace(
        class_path=f"{__name__}.UnresolvedParams",
        init_args=Namespace(p1=5, p2="6"),
        dict_kwargs={"p3": 7.0, "p4": "x"},
    )

    parser.add_argument("--cfg", action="config")
    parser.add_argument("--cls", type=UnresolvedParams)

    with subtests.test("args"):
        cfg = parser.parse_args(
            ["--cls=UnresolvedParams", "--cls.dict_kwargs.p4=-", "--cls.dict_kwargs.p3=7.0", "--cls.dict_kwargs.p4=x"]
        )
        assert cfg.cls.dict_kwargs == expected.dict_kwargs

    with subtests.test("config"):
        cfg = parser.parse_args([f"--cfg={json.dumps(config)}"])
        assert cfg.cls == expected
        init = parser.instantiate(cfg)
        assert isinstance(init.cls, UnresolvedParams)
        assert init.cls.kwargs == expected.dict_kwargs

    with subtests.test("print_config"):
        out = get_parse_args_stdout(parser, [f"--cfg={json.dumps(config)}", "--print_cfg"])
        data = json_or_yaml_load(out)["cls"]
        assert data == expected.as_dict()

    with subtests.test("help notes that dict_kwargs is accepted"):
        help_str = get_parse_args_stdout(parser, [f"--cls.help={__name__}.UnresolvedParams"])
        assert "Extra keyword arguments are accepted through dict_kwargs." in help_str

    with subtests.test("invalid dict_kwargs"):
        with pytest.raises(ArgumentError):
            parser.parse_args(["--cls=UnresolvedParams", "--cls.dict_kwargs=1"])


class UnresolvedNameClash:
    def __init__(self, dict_kwargs: int = 1, **kwargs):
        self.kwargs = kwargs  # pragma: no cover


def test_subclass_unresolved_parameters_name_clash(parser):
    parser.add_argument("--cls", type=UnresolvedNameClash)

    args = [f"--cls={__name__}.UnresolvedNameClash", "--cls.dict_kwargs=2"]
    cfg = parser.parse_args(args)
    assert cfg.cls.init_args.as_dict() == {"dict_kwargs": 2}

    args.append("--cls.dict_kwargs.p1=3")
    cfg = parser.parse_args(args)
    assert cfg.cls.init_args.as_dict() == {"dict_kwargs": 2}
    assert cfg.cls.dict_kwargs == {"p1": 3}


class ResolvedParams:
    def __init__(self, p1: int = 1, **kwargs):
        resolved_params_target(**kwargs)  # pragma: no cover


def resolved_params_target(p2: str = "2"):
    pass  # pragma: no cover


dict_kwargs_not_accepted = (
    f"{__name__}.ResolvedParams does not have an unresolved "
    r"\*\*kwargs, thus dict_kwargs only accepts keys that are parameters of its signature. Unexpected keys: "
)


def test_subclass_dict_kwargs_not_accepted(parser, subtests, tmp_cwd):
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--cls", type=ResolvedParams)

    with subtests.test("resolved kwargs given in dict_kwargs are moved to init_args"):
        cfg = parser.parse_args([f"--cls={__name__}.ResolvedParams", "--cls.dict_kwargs.p2=x"])
        assert cfg.cls.init_args == Namespace(p1=1, p2="x")
        assert "dict_kwargs" not in cfg.cls

    with subtests.test("args"):
        with pytest.raises(ArgumentError, match=dict_kwargs_not_accepted + "p9"):
            parser.parse_args([f"--cls={__name__}.ResolvedParams", "--cls.dict_kwargs.p9=1"])

    with subtests.test("config"):
        # more than one unexpected key is listed in the order given
        config = {"cls": {"class_path": f"{__name__}.ResolvedParams", "dict_kwargs": {"p9": 1, "p8": 2}}}
        Path("config.yaml").write_text(json_or_yaml_dump(config))
        with pytest.raises(ArgumentError, match=dict_kwargs_not_accepted + r"\{p9,p8\}"):
            parser.parse_args(["--cfg=config.yaml"])

    with subtests.test("help does not note that dict_kwargs is accepted"):
        help_str = get_parse_args_stdout(parser, [f"--cls.help={__name__}.ResolvedParams"])
        assert "dict_kwargs" not in help_str


def test_subclass_dict_kwargs_skipped_parameter(parser):
    parser.add_subclass_arguments(ResolvedParams, "cls", skip={"p1"})

    value = {"class_path": f"{__name__}.ResolvedParams", "dict_kwargs": {"p1": 3}}
    cfg = parser.parse_args([f"--cls={json.dumps(value)}"])
    assert cfg.cls.init_args == Namespace(p2="2")
    assert cfg.cls.dict_kwargs == {"p1": 3}

    value["dict_kwargs"]["p9"] = 4
    arg = f"--cls={json.dumps(value)}"
    with pytest.raises(ArgumentError, match=dict_kwargs_not_accepted + "p9"):
        parser.parse_args([arg])


# positional-only and var-positional parameters tests


class VarPositional:
    def __init__(self, *a: int, b: int):
        self.a = a
        self.b = b


def test_subclass_var_positional(parser, tmp_cwd):
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--a", type=VarPositional)

    config = {"a": {"class_path": f"{__name__}.VarPositional", "init_args": {"a": [1, 2], "b": 3}}}
    Path("config.yaml").write_text(json_or_yaml_dump(config))
    cfg = parser.parse_args(["--cfg=config.yaml"])
    assert cfg.a.init_args == Namespace(a=[1, 2], b=3)
    init = parser.instantiate(cfg)
    assert isinstance(init.a, VarPositional)
    assert (init.a.a, init.a.b) == ((1, 2), 3)

    cfg = parser.parse_args(["--cfg=config.yaml", "--a.a+=4"])
    assert cfg.a.init_args.a == [1, 2, 4]

    help_str = get_parse_args_stdout(parser, [f"--a.help={__name__}.VarPositional"])
    assert "--a.a [ITEM,...]" in help_str


def test_subclass_var_positional_in_dict_kwargs(parser):
    parser.add_argument("--a", type=VarPositional)
    value = {"class_path": f"{__name__}.VarPositional", "init_args": {"b": 3}, "dict_kwargs": {"a": [1]}}
    cfg = parser.parse_args([f"--a={json.dumps(value)}"])
    assert cfg.a.init_args == Namespace(a=[1], b=3)
    assert "dict_kwargs" not in cfg.a
    assert parser.instantiate(cfg).a.a == (1,)


class PositionalOnly:
    def __init__(self, x: int, /, y: int = 1):
        self.x = x
        self.y = y


def test_subclass_positional_only(parser):
    parser.add_argument("--p", type=PositionalOnly)
    cfg = parser.parse_args([f"--p={__name__}.PositionalOnly", "--p.x=2"])
    init = parser.instantiate(cfg)
    assert (init.p.x, init.p.y) == (2, 1)


class ForwardsVarPositional(PositionalOnly):
    def __init__(self, *args, z: int = 3, **kwargs):
        super().__init__(*args, **kwargs)
        self.z = z


def test_subclass_forwarded_positional_only(parser):
    parser.add_argument("--p", type=PositionalOnly)
    cfg = parser.parse_args([f"--p={__name__}.ForwardsVarPositional", "--p.x=2", "--p.y=4"])
    assert cfg.p.init_args == Namespace(x=2, z=3, y=4)
    init = parser.instantiate(cfg)
    assert (init.p.x, init.p.y, init.p.z) == (2, 4, 3)


class RejectsVarPositional:
    """Like torch.nn.Module, which accepts *args only to reject them, or to forward them in multiple inheritance."""

    call_super_init = False

    def __init__(self, *args: Any, **kwargs: Any):
        if self.call_super_init is False and bool(args):
            raise TypeError(f"{type(self).__name__}.__init__() takes 1 positional argument but {len(args) + 1} given")
        if self.call_super_init:
            super().__init__(*args, **kwargs)


class RejectsVarPositionalChild(RejectsVarPositional):
    pass


def test_subclass_var_positional_only_in_guard_clause(parser):
    parser.add_argument("--m", type=RejectsVarPositional)
    cfg = parser.parse_args([f"--m={__name__}.RejectsVarPositionalChild"])
    assert cfg.m == Namespace(class_path=f"{__name__}.RejectsVarPositionalChild")
    assert json_or_yaml_load(parser.dump(cfg)) == {"m": {"class_path": f"{__name__}.RejectsVarPositionalChild"}}
    assert isinstance(parser.instantiate(cfg).m, RejectsVarPositionalChild)


class MixinNoArgs:
    def __init__(self):
        self.mixin_called = True


class MixinVarPositional:
    def __init__(self, *items: int):
        self.items = items


class MixinPositional:
    def __init__(self, x: int = 1):
        self.x = x


class CooperativeNoArgs(RejectsVarPositional, MixinNoArgs):
    call_super_init = True


class CooperativeVarPositional(RejectsVarPositional, MixinVarPositional):
    call_super_init = True


class CooperativePositional(RejectsVarPositional, MixinPositional):
    call_super_init = True


@pytest.mark.parametrize(
    ["cls", "init_args", "expected"],
    [
        (CooperativeNoArgs, None, {"mixin_called": True}),
        (CooperativeVarPositional, {"items": [2, 3]}, {"items": (2, 3)}),
        (CooperativePositional, {"x": 5}, {"x": 5}),
    ],
)
def test_subclass_var_positional_guard_clause_forwarded_to_mixin(parser, cls, init_args, expected):
    parser.add_argument("--m", type=RejectsVarPositional)
    value = {"class_path": f"{__name__}.{cls.__name__}"}
    if init_args:
        value["init_args"] = init_args
    cfg = parser.parse_args([f"--m={json.dumps(value)}"])
    assert json_or_yaml_load(parser.dump(cfg)) == {"m": value}
    init = parser.instantiate(cfg)
    assert {k: getattr(init.m, k) for k in expected} == expected


class CallableVarPositional:
    def __init__(self, x: int, *layers: int, k: int = 0):
        self.x = x
        self.layers = layers
        self.k = k


callable_var_positional_value = {
    "class_path": f"{__name__}.CallableVarPositional",
    "init_args": {"layers": [2, 3], "k": 4},
}


@pytest.mark.skipif(sys.version_info < (3, 14), reason="functools.Placeholder introduced in python 3.14")
def test_callable_return_class_var_positional(parser):
    parser.add_argument("--fn", type=Callable[[int], CallableVarPositional])
    cfg = parser.parse_args([f"--fn={json.dumps(callable_var_positional_value)}"])
    init = parser.instantiate(cfg)
    obj = init.fn(1)
    assert isinstance(obj, CallableVarPositional)
    assert (obj.x, obj.layers, obj.k) == (1, (2, 3), 4)


@pytest.mark.skipif(sys.version_info >= (3, 14), reason="functools.Placeholder introduced in python 3.14")
def test_callable_return_class_var_positional_before_python_3_14(parser):
    parser.add_argument("--fn", type=Callable[[int], CallableVarPositional])
    cfg = parser.parse_args([f"--fn={json.dumps(callable_var_positional_value)}"])
    with pytest.raises(ValueError, match="only supported in Python 3.14 or later"):
        parser.instantiate(cfg)


def test_callable_return_class_var_positional_empty(parser):
    parser.add_argument("--fn", type=Callable[[int], CallableVarPositional])
    cfg = parser.parse_args([f"--fn={__name__}.CallableVarPositional"])
    init = parser.instantiate(cfg)
    assert isinstance(init.fn, partial)
    obj = init.fn(1)
    assert (obj.x, obj.layers, obj.k) == (1, (), 0)


# add_subclass_arguments tests


def test_add_subclass_failure_not_a_class(parser):
    with pytest.raises(ValueError) as ctx:
        parser.add_subclass_arguments(NAMESPACE_OID, "oid")
    ctx.match("Expected 'baseclass' to be a subclass type or a tuple of subclass types")


def test_add_subclass_failure_empty_tuple(parser):
    with pytest.raises(ValueError) as ctx:
        parser.add_subclass_arguments((), "cls")
    ctx.match("Expected 'baseclass' to be a subclass type or a tuple of subclass types")


def test_add_subclass_lazy_default(parser):
    parser.add_subclass_arguments(BaseC, "obj", default=lazy_instance(BaseC, p=4))
    cfg = parser.parse_string(parser.dump(parser.parse_args([])))
    assert cfg.obj.class_path == f"{__name__}.BaseC"
    assert cfg.obj.init_args.p == 4

    parser.add_argument("--config", action="config")
    parser.set_defaults({"obj": lazy_instance(BaseC, p=5)})
    out = get_parse_args_stdout(parser, ["--print_config"])
    assert json_or_yaml_load(out)["obj"] == {"class_path": f"{__name__}.BaseC", "init_args": {"p": 5}}

    help_str = get_parser_help(parser)
    assert "'init_args': {'p': 5}" in help_str


class TupleBaseA:
    def __init__(self, a1: int = 1, a2: float = 2.3):
        self.a1 = a1
        self.a2 = a2


class TupleBaseB:
    def __init__(self, b1: float = 4.5, b2: int = 6):
        self.b1 = b1
        self.b2 = b2


def test_add_subclass_tuple(parser):
    parser.add_subclass_arguments((TupleBaseA, TupleBaseB), "c")

    cfg = parser.parse_args(['--c={"class_path": "TupleBaseA", "init_args": {"a1": -1}}'])
    assert cfg.c.init_args.a1 == -1
    init = parser.instantiate(cfg)
    assert isinstance(init.c, TupleBaseA)

    cfg = parser.parse_args(['--c={"class_path": "TupleBaseB", "init_args": {"b1": -4.5}}'])
    assert cfg.c.init_args.b1 == -4.5
    init = parser.instantiate(cfg)
    assert isinstance(init.c, TupleBaseB)

    help_str = get_parse_args_stdout(parser, [f"--c.help={__name__}.TupleBaseB"])
    assert "--c.b1 B1" in help_str


def test_add_subclass_required_group(parser):
    with pytest.raises(ValueError, match="A nested_key is mandatory to make required"):
        parser.add_subclass_arguments(BaseC, None, required=True)
    parser.add_subclass_arguments(BaseC, "obj", required=True)
    with pytest.raises(ArgumentError, match="the following arguments are required: obj"):
        parser.parse_args([])
    help_str = get_parser_help(parser)
    assert "--obj.help [CLASS_PATH_OR_NAME]" in help_str
    assert "--obj CONFIG | CLASS_PATH_OR_NAME | .INIT_ARG_NAME VALUE" in help_str


def test_add_subclass_not_required_group(parser):
    parser.add_subclass_arguments(BaseC, "obj", required=False)
    cfg = parser.parse_args([])
    assert cfg == Namespace(obj=None)
    init = parser.instantiate(cfg)
    assert init == Namespace(obj=None)


class ListUnionA:
    def __init__(self, pa1: int):  # pragma: no cover
        self.pa1 = pa1


class ListUnionB:
    def __init__(self, pb1: str, pb2: float):  # pragma: no cover
        self.pb1 = pb1
        self.pb2 = pb2


def test_add_subclass_list_of_union(parser):
    parser.add_argument("--config", action="config")
    parser.add_subclass_arguments(
        baseclass=(ListUnionA, ListUnionB, List[Union[ListUnionA, ListUnionB]]),
        nested_key="subclass",
    )
    config = {
        "subclass": [
            {
                "class_path": f"{__name__}.ListUnionB",
                "init_args": {
                    "pb1": "x",
                    "pb2": 0.5,
                },
            }
        ]
    }
    cfg = parser.parse_args([f"--config={json.dumps(config)}"])
    assert cfg.as_dict()["subclass"] == config["subclass"]
    help_str = get_parser_help(parser)
    assert "Show the help for the given subclass of {ListUnionA,ListUnionB}" in help_str


# instance defaults tests


def test_add_subclass_set_defaults_instance_default(parser):
    parser.add_subclass_arguments(BaseC, "obj")
    default = BaseC(p=2)
    with pytest.raises(ValueError) as ctx:
        parser.set_defaults({"obj": default})
    ctx.match("Subclass types require as default either a dict with class_path or a lazy instance")


def test_add_argument_subclass_instance_default(parser):
    default = BaseC(p=2)
    with pytest.raises(ValueError) as ctx:
        parser.add_argument("--obj", type=BaseC, default=default)
    ctx.match("Subclass types require as default either a dict with class_path or a lazy instance")


class InstanceDefault:
    def __init__(self, cal: Calendar = Calendar(firstweekday=2)):
        pass  # pragma: no cover


def test_subclass_signature_instance_default(parser):
    with source_unavailable():
        parser.add_class_arguments(InstanceDefault)
    cfg = parser.parse_args([])
    assert isinstance(cfg["cal"], Calendar)
    init = parser.instantiate(cfg)
    assert init["cal"] is cfg["cal"]
    with warnings.catch_warnings(record=True) as w:
        dump = parser.dump(cfg)
    assert "Unable to serialize instance" in str(w[0].message)
    assert "Unable to serialize instance <calendar.Calendar " in dump


# protocol tests


class Interface(Protocol):
    def predict(self, items: List[float]) -> List[float]: ...


class ImplementsInterface:
    def __init__(self, batch_size: int):
        self.batch_size = batch_size

    def predict(self, items: List[float]) -> List[float]:
        return items


class SubclassImplementsInterface(Interface):
    def __init__(self, max_items: int):
        self.max_items = max_items  # pragma: no cover

    def predict(self, items: List[float]) -> List[float]:
        return items  # pragma: no cover


class NotImplementsInterface1:
    def predict(self, items: str) -> List[float]:
        return []  # pragma: no cover


class NotImplementsInterface2:
    def predict(self, items: List[float], extra: int) -> List[float]:
        return items  # pragma: no cover


class NotImplementsInterface3:
    def predict(self, items: List[float]) -> None:
        return  # pragma: no cover


@pytest.mark.parametrize(
    "expected, value",
    [
        (True, ImplementsInterface),
        (True, SubclassImplementsInterface),
        (False, ImplementsInterface(1)),
        (False, NotImplementsInterface1),
        (False, NotImplementsInterface2),
        (False, NotImplementsInterface3),
        (False, object),
    ],
)
def test_implements_protocol(expected, value):
    assert implements_protocol(value, Interface) is expected


# protocol method signature matching tests


class PositionalOnlyInterface(Protocol):
    def run(self, a: int, b: str, /) -> None: ...


class PositionalOnlyRenamed:
    def run(self, x: int, y: str, /) -> None: ...


class PositionalOnlyAsPositionalOrKeyword:
    def run(self, x: int, y: str) -> None: ...


class PositionalOnlyMissingOne:
    def run(self, a: int, /) -> None: ...


class PositionalOnlySwappedTypes:
    def run(self, a: str, b: int, /) -> None: ...


class PositionalOnlyExtraRequired:
    def run(self, a: int, b: str, c: float, /) -> None: ...


class PositionalOnlyExtraOptional:
    def run(self, a: int, b: str, c: float = 0.0, /) -> None: ...


class PositionalOnlyAsKeywordOnly:
    def run(self, *, a: int, b: str) -> None: ...


class PositionalOnlyAsVarPositional:
    def run(self, *args) -> None: ...


class PositionalOnlyAsVarKeyword:
    def run(self, **kwargs) -> None: ...


@pytest.mark.parametrize(
    "expected, value",
    [
        (True, PositionalOnlyRenamed),
        (True, PositionalOnlyAsPositionalOrKeyword),
        (True, PositionalOnlyExtraOptional),
        (True, PositionalOnlyAsVarPositional),
        (False, PositionalOnlyMissingOne),
        (False, PositionalOnlySwappedTypes),
        (False, PositionalOnlyExtraRequired),
        (False, PositionalOnlyAsKeywordOnly),
        (False, PositionalOnlyAsVarKeyword),
    ],
)
def test_implements_protocol_positional_only(expected, value):
    assert implements_protocol(value, PositionalOnlyInterface) is expected


class PositionalOrKeywordInterface(Protocol):
    def run(self, a: int, b: str) -> None: ...


class PositionalOrKeywordSameNames:
    def run(self, a: int, b: str) -> None: ...


class PositionalOrKeywordRenamed:
    def run(self, a: int, x: str) -> None: ...


class PositionalOrKeywordReordered:
    def run(self, b: str, a: int) -> None: ...


class PositionalOrKeywordAsPositionalOnly:
    def run(self, a: int, b: str, /) -> None: ...


class PositionalOrKeywordAsKeywordOnly:
    def run(self, *, a: int, b: str) -> None: ...


class PositionalOrKeywordAsVarPositionalAndKeyword:
    def run(self, *args, **kwargs) -> None: ...


class PositionalOrKeywordAsVarPositional:
    def run(self, *args) -> None: ...


@pytest.mark.parametrize(
    "expected, value",
    [
        (True, PositionalOrKeywordSameNames),
        (True, PositionalOrKeywordAsVarPositionalAndKeyword),
        (False, PositionalOrKeywordRenamed),
        (False, PositionalOrKeywordReordered),
        (False, PositionalOrKeywordAsPositionalOnly),
        (False, PositionalOrKeywordAsKeywordOnly),
        (False, PositionalOrKeywordAsVarPositional),
    ],
)
def test_implements_protocol_positional_or_keyword(expected, value):
    assert implements_protocol(value, PositionalOrKeywordInterface) is expected


class KeywordOnlyInterface(Protocol):
    def run(self, *, a: int, b: str) -> None: ...


class KeywordOnlySameNames:
    def run(self, *, a: int, b: str) -> None: ...


class KeywordOnlyAsPositionalOrKeyword:
    def run(self, a: int, b: str) -> None: ...


class KeywordOnlyRenamed:
    def run(self, *, a: int, x: str) -> None: ...


class KeywordOnlyWrongType:
    def run(self, *, a: int, b: int) -> None: ...


class KeywordOnlyAsPositionalOnly:
    def run(self, a: int = 0, b: str = "-", /) -> None: ...


class KeywordOnlyAsVarKeyword:
    def run(self, **kwargs) -> None: ...


class KeywordOnlyPartialVarKeyword:
    def run(self, *, a: int, **kwargs) -> None: ...


class KeywordOnlyTypedVarKeyword:
    def run(self, **kwargs: int) -> None: ...


class KeywordOnlyAnyVarKeyword:
    def run(self, **kwargs: Any) -> None: ...


@pytest.mark.parametrize(
    "expected, value",
    [
        (True, KeywordOnlySameNames),
        (True, KeywordOnlyAsPositionalOrKeyword),
        (True, KeywordOnlyAsVarKeyword),
        (True, KeywordOnlyPartialVarKeyword),
        (True, KeywordOnlyAnyVarKeyword),
        (False, KeywordOnlyRenamed),
        (False, KeywordOnlyWrongType),
        (False, KeywordOnlyAsPositionalOnly),
        (False, KeywordOnlyTypedVarKeyword),
    ],
)
def test_implements_protocol_keyword_only(expected, value):
    assert implements_protocol(value, KeywordOnlyInterface) is expected


class VarKeywordInterface(Protocol):
    def run(self, a: int, **kwargs) -> None: ...


class VarKeywordAccepted:
    def run(self, a: int, **kwargs) -> None: ...


class VarKeywordNotAccepted:
    def run(self, a: int) -> None: ...


class VarKeywordExtraOptional:
    def run(self, a: int, *, b: str = "-", **kwargs) -> None: ...


class VarPositionalInterface(Protocol):
    def run(self, *args: int) -> None: ...


class VarPositionalAccepted:
    def run(self, *args: int) -> None: ...


class VarPositionalNotAccepted:
    def run(self, a: int = 0) -> None: ...


class VarPositionalWrongType:
    def run(self, *args: str) -> None: ...


class VarPositionalExtraOptional:
    def run(self, a: int = 0, *args: int) -> None: ...


class VarPositionalExtraOptionalWrongType:
    def run(self, a: str = "-", *args: int) -> None: ...


@pytest.mark.parametrize(
    "expected, protocol, value",
    [
        (True, VarKeywordInterface, VarKeywordAccepted),
        (True, VarKeywordInterface, VarKeywordExtraOptional),
        (False, VarKeywordInterface, VarKeywordNotAccepted),
        (True, VarPositionalInterface, VarPositionalAccepted),
        (True, VarPositionalInterface, VarPositionalExtraOptional),
        (False, VarPositionalInterface, VarPositionalNotAccepted),
        (False, VarPositionalInterface, VarPositionalWrongType),
        (False, VarPositionalInterface, VarPositionalExtraOptionalWrongType),
    ],
)
def test_implements_protocol_var_parameters(expected, protocol, value):
    assert implements_protocol(value, protocol) is expected


class ExtraParamsInterface(Protocol):
    def run(self, a: int) -> None: ...


class ExtraOptionalKeywordOnly:
    def run(self, a: int, *, extra: bool = False) -> None: ...


class ExtraRequiredKeywordOnly:
    def run(self, a: int, *, extra: bool) -> None: ...


class ExtraOptionalPositional:
    def run(self, a: int, extra: bool = False) -> None: ...


class ExtraRequiredPositional:
    def run(self, a: int, extra: bool) -> None: ...


class ExtraVarParams:
    def run(self, a: int, *args, **kwargs) -> None: ...


@pytest.mark.parametrize(
    "expected, value",
    [
        (True, ExtraOptionalKeywordOnly),
        (True, ExtraOptionalPositional),
        (True, ExtraVarParams),
        (False, ExtraRequiredKeywordOnly),
        (False, ExtraRequiredPositional),
    ],
)
def test_implements_protocol_extra_parameters(expected, value):
    assert implements_protocol(value, ExtraParamsInterface) is expected


class DefaultsInterface(Protocol):
    def run(self, a: int = 0) -> None: ...


class DefaultsSameValue:
    def run(self, a: int = 0) -> None: ...


class DefaultsOtherValue:
    def run(self, a: int = 3) -> None: ...


class DefaultsRequired:
    def run(self, a: int) -> None: ...


class KeywordOnlyDefaultsInterface(Protocol):
    def run(self, *, a: int = 0) -> None: ...


class KeywordOnlyDefaultsOptional:
    def run(self, *, a: int = 3) -> None: ...


class KeywordOnlyDefaultsRequired:
    def run(self, *, a: int) -> None: ...


@pytest.mark.parametrize(
    "expected, protocol, value",
    [
        (True, DefaultsInterface, DefaultsSameValue),
        (True, DefaultsInterface, DefaultsOtherValue),
        (False, DefaultsInterface, DefaultsRequired),
        (True, KeywordOnlyDefaultsInterface, KeywordOnlyDefaultsOptional),
        (False, KeywordOnlyDefaultsInterface, KeywordOnlyDefaultsRequired),
    ],
)
def test_implements_protocol_defaults(expected, protocol, value):
    assert implements_protocol(value, protocol) is expected


class AnyTypesInterface(Protocol):
    def run(self, a: Any, b):
        """No annotation for b nor for the return."""


class AnyTypesAnnotated:
    def run(self, a: int, b: str) -> float:
        return 0.0  # pragma: no cover


class AnyTypesUnannotated:
    def run(self, a, b): ...


class ExactTypesInterface(Protocol):
    def run(self, a: List[float]) -> List[float]: ...


class ExactTypesUnannotatedParam:
    def run(self, a) -> List[float]:
        return []  # pragma: no cover


class ExactTypesSupertypeParam:
    def run(self, a: Iterable[float]) -> List[float]:
        return []  # pragma: no cover


class ExactTypesUnannotatedReturn:
    def run(self, a: List[float]):
        return []  # pragma: no cover


@pytest.mark.parametrize(
    "expected, protocol, value",
    [
        (True, AnyTypesInterface, AnyTypesAnnotated),
        (True, AnyTypesInterface, AnyTypesUnannotated),
        (False, ExactTypesInterface, ExactTypesUnannotatedParam),
        (False, ExactTypesInterface, ExactTypesSupertypeParam),
        (False, ExactTypesInterface, ExactTypesUnannotatedReturn),
    ],
)
def test_implements_protocol_type_hints(expected, protocol, value):
    assert implements_protocol(value, protocol) is expected


ProtoVar = TypeVar("ProtoVar")
ProtoVarContra = TypeVar("ProtoVarContra", contravariant=True)
ProtoVarCo = TypeVar("ProtoVarCo", covariant=True)
ImplVar = TypeVar("ImplVar")


class GenericInterface(Protocol[ProtoVar]):
    def run(self, x: Optional[ProtoVar] = None) -> List[ProtoVar]: ...


class GenericImplementsOwnTypeVar:
    def run(self, x: Optional[ImplVar] = None) -> List[ImplVar]:
        return []  # pragma: no cover


class GenericImplementsConcrete:
    def run(self, x: Optional[int] = None) -> List[int]:
        return []  # pragma: no cover


class GenericNotImplements:
    def run(self, x: Optional[int] = None) -> int:
        return 0  # pragma: no cover


class GenericNotAcceptsNone:
    def run(self, x: Union[int, str] = 0) -> List[int]:
        return []  # pragma: no cover


class GenericPairInterface(Protocol[ProtoVarContra]):
    def run(self, x: Tuple[ProtoVarContra, ProtoVarContra]) -> None: ...


class GenericPairImplements:
    def run(self, x: Tuple[str, str]) -> None: ...


class GenericPairNotImplements:
    def run(self, x: Tuple[int, int, int]) -> None: ...


@pytest.mark.parametrize(
    "expected, protocol, value",
    [
        (True, GenericInterface, GenericImplementsOwnTypeVar),
        (True, GenericInterface, GenericImplementsConcrete),
        (False, GenericInterface, GenericNotImplements),
        (False, GenericInterface, GenericNotAcceptsNone),
        (True, GenericPairInterface, GenericPairImplements),
        (False, GenericPairInterface, GenericPairNotImplements),
    ],
)
def test_implements_generic_protocol(expected, protocol, value):
    assert implements_protocol(value, protocol) is expected


def test_parse_implements_generic_protocol(parser):
    parser.add_argument("--cls", type=GenericInterface)
    cfg = parser.parse_args([f"--cls={__name__}.GenericImplementsOwnTypeVar"])
    assert cfg.cls.class_path == f"{__name__}.GenericImplementsOwnTypeVar"
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, GenericImplementsOwnTypeVar)
    with pytest.raises(ArgumentError, match="does not implement protocol"):
        parser.parse_args([f"--cls={__name__}.GenericNotImplements"])


@pytest.mark.parametrize(
    "expected, protocol, value",
    [
        (True, GenericInterface[int], GenericImplementsOwnTypeVar),
        (True, GenericInterface[str], GenericImplementsOwnTypeVar),
        (True, GenericInterface[int], GenericImplementsConcrete),
        # the type arguments are substituted, so an int implementation is not a GenericInterface[str]
        (False, GenericInterface[str], GenericImplementsConcrete),
        (False, GenericInterface[int], GenericNotImplements),
        (False, GenericInterface[str], GenericNotAcceptsNone),
        (True, GenericPairInterface[str], GenericPairImplements),
        (False, GenericPairInterface[int], GenericPairImplements),
        (False, GenericPairInterface[str], GenericPairNotImplements),
    ],
)
def test_implements_subscripted_generic_protocol(expected, protocol, value):
    assert implements_protocol(value, protocol) is expected


def test_parse_implements_subscripted_generic_protocol(parser):
    parser.add_argument("--cls", type=GenericInterface[int])
    cfg = parser.parse_args([f"--cls={__name__}.GenericImplementsOwnTypeVar"])
    assert cfg.cls.class_path == f"{__name__}.GenericImplementsOwnTypeVar"
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, GenericImplementsOwnTypeVar)
    with pytest.raises(ArgumentError, match="does not implement protocol"):
        parser.parse_args([f"--cls={__name__}.GenericNotImplements"])


def test_parse_subscripted_generic_protocol_type_argument_mismatch(parser):
    parser.add_argument("--cls", type=GenericInterface[str])
    with pytest.raises(ArgumentError, match="does not implement protocol"):
        parser.parse_args([f"--cls={__name__}.GenericImplementsConcrete"])


# annotations in this module are strings, resolved to NoneType, but in the Evaluated* ones they are None


class NoneInterface(Protocol):
    def run(self, a: int) -> None: ...


class NoneCallableInterface(Protocol):
    def __call__(self, a: int) -> None: ...


class GenericReturnInterface(Protocol[ProtoVarCo]):
    def run(self, a: int) -> ProtoVarCo: ...


class GenericParamInterface(Protocol[ProtoVarContra]):
    def run(self, a: ProtoVarContra) -> int: ...


class NoneImplements:
    def run(self, a: int) -> None: ...


class NoneNotImplements:
    def run(self, a: int) -> int:
        return a  # pragma: no cover


class NoneUnannotatedReturn:
    def run(self, a: int): ...


class NoneUnresolvableReturn:
    def run(self, a: int) -> MisspelledType: ...  # type: ignore[name-defined]  # noqa: F821


class NoneUnresolvableParam:
    def run(self, a: int, b: MisspelledType = 0) -> None: ...  # type: ignore[name-defined]  # noqa: F821


@pytest.mark.parametrize(
    "expected, protocol, value",
    [
        (True, NoneInterface, EvaluatedNoneImplements),
        (True, EvaluatedNoneInterface, NoneImplements),
        (True, EvaluatedNoneInterface, EvaluatedNoneImplements),
        (False, NoneInterface, NoneNotImplements),
        (False, EvaluatedNoneInterface, NoneNotImplements),
        (False, EvaluatedNoneInterface, NoneUnannotatedReturn),
        (False, NoneInterface, NoneUnresolvableReturn),
        (False, EvaluatedNoneInterface, NoneUnresolvableReturn),
        (True, NoneInterface, NoneUnresolvableParam),
        (True, NoneCallableInterface, evaluated_none_function),
        (True, GenericReturnInterface[None], EvaluatedNoneImplements),
        (False, GenericReturnInterface[int], EvaluatedNoneImplements),
        (True, GenericParamInterface[None], EvaluatedNoneParam),
    ],
)
def test_implements_protocol_none_annotation(expected, protocol, value):
    assert implements_protocol(value, protocol) is expected


def test_parse_implements_protocol_none_annotation(parser):
    parser.add_argument("--cls", type=NoneInterface)
    cfg = parser.parse_args([f"--cls={EvaluatedNoneImplements.__module__}.EvaluatedNoneImplements"])
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, EvaluatedNoneImplements)
    with pytest.raises(ArgumentError, match="does not implement protocol"):
        parser.parse_args([f"--cls={__name__}.NoneNotImplements"])


class MultipleMethodsInterface(Protocol):
    def one(self, a: int) -> None: ...

    def two(self, b: str) -> None: ...


class MultipleMethodsImplemented:
    def one(self, a: int) -> None: ...

    def two(self, b: str) -> None: ...


class MultipleMethodsOneMismatch:
    def one(self, a: int) -> None: ...

    def two(self, b: int) -> None: ...


class MultipleMethodsOneMissing:
    def one(self, a: int) -> None: ...


class StaticAndClassMethodsInterface(Protocol):
    def make(self, a: int) -> None: ...


class StaticMethodImplements:
    @staticmethod
    def make(a: int) -> None: ...


class ClassMethodImplements:
    @classmethod
    def make(cls, a: int) -> None: ...


class NotAMethodImplements:
    make = "not a method"


@pytest.mark.parametrize(
    "expected, protocol, value",
    [
        (True, MultipleMethodsInterface, MultipleMethodsImplemented),
        (False, MultipleMethodsInterface, MultipleMethodsOneMismatch),
        (False, MultipleMethodsInterface, MultipleMethodsOneMissing),
        (True, StaticAndClassMethodsInterface, StaticMethodImplements),
        (True, StaticAndClassMethodsInterface, ClassMethodImplements),
        (False, StaticAndClassMethodsInterface, NotAMethodImplements),
    ],
)
def test_implements_protocol_methods(expected, protocol, value):
    assert implements_protocol(value, protocol) is expected


@pytest.mark.parametrize(
    "expected, value",
    [
        (False, ImplementsInterface),
        (True, ImplementsInterface(1)),
        (False, NotImplementsInterface1()),
        (False, object),
    ],
)
def test_is_instance_or_supports_protocol(expected, value):
    assert is_instance_or_supports_protocol(value, Interface) is expected


def test_parse_implements_protocol(parser):
    parser.add_argument("--cls", type=Interface)
    cfg = parser.parse_args([f"--cls={__name__}.ImplementsInterface", "--cls.batch_size=5"])
    assert cfg.cls.class_path == f"{__name__}.ImplementsInterface"
    assert cfg.cls.init_args == Namespace(batch_size=5)
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, ImplementsInterface)
    assert init.cls.batch_size == 5
    assert init.cls.predict([1.0, 2.0]) == [1.0, 2.0]

    help_str = get_parser_help(parser)
    assert "known subclasses:" in help_str
    assert f"{__name__}.SubclassImplementsInterface" in help_str
    help_str = get_parse_args_stdout(parser, ["--cls.help=SubclassImplementsInterface"])
    assert "--cls.max_items" in help_str
    with pytest.raises(ArgumentError, match="not a subclass or implementer of protocol"):
        parser.parse_args([f"--cls.help={__name__}.NotImplementsInterface1"])

    with pytest.raises(ArgumentError, match="is a protocol"):
        parser.parse_args([f"--cls={__name__}.Interface"])
    with pytest.raises(ArgumentError, match="does not implement protocol"):
        parser.parse_args([f"--cls={__name__}.NotImplementsInterface1"])
    with pytest.raises(ArgumentError, match="Does not implement protocol Interface"):
        parser.parse_args(["--cls=[1]"])


# callable protocol tests


class CallableInterface(Protocol):
    def __call__(self, items: List[float]) -> List[float]: ...


class ImplementsCallableInterface:
    def __init__(self, batch_size: int):
        self.batch_size = batch_size

    def __call__(self, items: List[float]) -> List[float]:
        return items


class NotImplementsCallableInterface1:
    def __call__(self, items: str) -> List[float]:
        return []  # pragma: no cover


class NotImplementsCallableInterface2:
    def __call__(self, items: List[float], extra: int) -> List[float]:
        return items  # pragma: no cover


class NotImplementsCallableInterface3:
    def __call__(self, items: List[float]) -> None:
        return  # pragma: no cover


@pytest.mark.parametrize(
    "expected, value",
    [
        (True, ImplementsCallableInterface),
        (False, ImplementsCallableInterface(1)),
        (False, NotImplementsCallableInterface1),
        (False, NotImplementsCallableInterface2),
        (False, NotImplementsCallableInterface3),
        (False, object),
    ],
)
def test_implements_callable_protocol(expected, value):
    assert implements_protocol(value, CallableInterface) is expected


def test_parse_implements_callable_protocol(parser):
    parser.add_argument("--cls", type=CallableInterface)
    cfg = parser.parse_args([f"--cls={__name__}.ImplementsCallableInterface", "--cls.batch_size=7"])
    assert cfg.cls.class_path == f"{__name__}.ImplementsCallableInterface"
    assert cfg.cls.init_args == Namespace(batch_size=7)
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, ImplementsCallableInterface)
    assert init.cls([1.0, 2.0]) == [1.0, 2.0]

    assert "known subclasses:" not in get_parser_help(parser)
    help_str = get_parse_args_stdout(parser, [f"--cls.help={__name__}.ImplementsCallableInterface"])
    assert "--cls.batch_size" in help_str

    with pytest.raises(ArgumentError, match="is a protocol"):
        parser.parse_args([f"--cls={__name__}.CallableInterface"])
    with pytest.raises(ArgumentError, match="does not implement protocol"):
        parser.parse_args([f"--cls={__name__}.NotImplementsCallableInterface1"])
    with pytest.raises(ArgumentError, match="Does not implement protocol CallableInterface"):
        parser.parse_args(["--cls=[1]"])


# function implements callable protocol tests


def implements_callable_interface(items: List[float]) -> List[float]:
    return items


def not_implements_callable_interface1(items: str) -> List[float]:
    return []  # pragma: no cover


def not_implements_callable_interface2(items: List[float], extra: int) -> List[float]:
    return items  # pragma: no cover


def not_implements_callable_interface3(items: List[float]) -> None:
    return  # pragma: no cover


@pytest.mark.parametrize(
    "expected, protocol, value",
    [
        (True, CallableInterface, implements_callable_interface),
        (False, CallableInterface, not_implements_callable_interface1),
        (False, CallableInterface, not_implements_callable_interface2),
        (False, CallableInterface, not_implements_callable_interface3),
        (False, CallableInterface, len),  # not a function, so no inspectable signature
        (False, Interface, implements_callable_interface),  # a function can't have a predict method
    ],
)
def test_function_implements_protocol(expected, protocol, value):
    assert implements_protocol(value, protocol) is expected
    assert is_instance_or_supports_protocol(value, protocol) is expected


class GenericCallableInterface(Protocol[ProtoVar]):
    def __call__(self, items: List[ProtoVar]) -> List[ProtoVar]: ...


def implements_generic_callable_interface(items: List[int]) -> List[int]:
    return items  # pragma: no cover


@pytest.mark.parametrize(
    "expected, protocol",
    [
        (True, GenericCallableInterface),
        (True, GenericCallableInterface[int]),
        # the type arguments are substituted, so an int function is not a GenericCallableInterface[str]
        (False, GenericCallableInterface[str]),
    ],
)
def test_function_implements_generic_protocol(expected, protocol):
    assert implements_protocol(implements_generic_callable_interface, protocol) is expected


def test_parse_function_implements_callable_protocol(parser):
    parser.add_argument("--cls", type=CallableInterface)
    cfg = parser.parse_args([f"--cls={__name__}.implements_callable_interface"])
    assert cfg.cls is implements_callable_interface
    init = parser.instantiate(cfg)
    assert init.cls([1.0, 2.0]) == [1.0, 2.0]
    dump = parser.dump(cfg)
    assert json_or_yaml_load(dump) == {"cls": f"{__name__}.implements_callable_interface"}

    with pytest.raises(ArgumentError, match="does not implement protocol"):
        parser.parse_args([f"--cls={__name__}.not_implements_callable_interface1"])
    with pytest.raises(ArgumentError, match="is not a class, so it has no help"):
        parser.parse_args([f"--cls.help={__name__}.implements_callable_interface"])


def test_function_implements_callable_protocol_default(parser):
    parser.add_argument("--cls", type=CallableInterface, default=implements_callable_interface)
    cfg = parser.get_defaults()
    assert cfg.cls is implements_callable_interface
    cfg = parser.parse_args([])
    assert cfg.cls is implements_callable_interface
    dump = parser.dump(cfg)
    assert json_or_yaml_load(dump) == {"cls": f"{__name__}.implements_callable_interface"}


class TakesCallableInterface:
    def __init__(self, fn: CallableInterface = implements_callable_interface):
        self.fn = fn


def test_function_implements_callable_protocol_class_default(parser):
    parser.add_class_arguments(TakesCallableInterface, "takes")
    cfg = parser.parse_args([])
    assert cfg.takes.fn is implements_callable_interface
    init = parser.instantiate(cfg)
    assert init.takes.fn is implements_callable_interface


# parameter skip tests


class ParamSkipBase:
    def __init__(self, a1: int = 1, a2: float = 2.3):  # pragma: no cover
        self.a1 = a1
        self.a2 = a2


class ParamSkipSub(ParamSkipBase):
    def __init__(self, b1: float = 4.5, b2: int = 6, **kwargs):  # pragma: no cover
        super().__init__(**kwargs)
        self.b1 = b1
        self.b2 = b2


def test_add_subclass_parameter_skip(parser):
    parser.add_subclass_arguments(ParamSkipBase, "c", skip={"a1", "b2"})
    cfg = parser.parse_args([f"--c={__name__}.ParamSkipBase"])
    assert cfg.c.init_args == Namespace(a2=2.3)
    cfg = parser.parse_args([f"--c={__name__}.ParamSkipSub"])
    assert cfg.c.init_args == Namespace(a2=2.3, b1=4.5)


class ParamSkip1:
    def __init__(self, a1: int = 1, a2: float = 2.3, a3: str = "4"):  # pragma: no cover
        self.a1 = a1
        self.a2 = a2
        self.a3 = a3


class ParamSkip2:
    def __init__(self, c1: ParamSkip1, c2: int = 5, c3: float = 6.7):  # pragma: no cover
        pass


def test_add_subclass_parameter_skip_nested(parser):
    parser.add_class_arguments(ParamSkip2, skip={"c1.init_args.a2", "c2"})
    cfg = parser.parse_args([f"--c1={__name__}.ParamSkip1"])
    assert cfg.c1.init_args == Namespace(a1=1, a3="4")


# print_config/save tests


@dataclass
class PrintConfig:
    a1: BaseC
    a2: int = 7


def test_subclass_print_config(parser):
    parser.add_argument("--config", action="config")
    parser.add_class_arguments(PrintConfig, "g")

    out = get_parse_args_stdout(parser, [f"--g.a1={__name__}.BaseC", "--print_config"])
    obtained = json_or_yaml_load(out)["g"]
    assert obtained == {"a1": {"class_path": f"{__name__}.BaseC", "init_args": {"p": 0}}, "a2": 7}

    err = get_parse_args_stderr(parser, [f"--g.a1={__name__}.BaseC", "--g.a1.invalid=1", "--print_config"])
    assert "Option 'invalid' is not accepted" in err


class PrintConfigOptional:
    def __init__(self, sub: Optional[BaseC] = None):
        pass  # pragma: no cover


def test_subclass_print_config_skip_default_optional(parser):
    parser.add_argument("--config", action="config")
    parser.add_class_arguments(PrintConfigOptional, "g", sub_configs=True)

    out = get_parse_args_stdout(parser, [f"--g.sub={__name__}.BaseC", "--print_config=skip_default"])
    assert json_or_yaml_load(out) == {"g": {"sub": {"class_path": f"{__name__}.BaseC"}}}

    out = get_parse_args_stdout(parser, [f"--g.sub={__name__}.BaseC", "--g.sub.p=3", "--print_config=skip_default"])
    assert json_or_yaml_load(out) == {"g": {"sub": {"class_path": f"{__name__}.BaseC", "init_args": {"p": 3}}}}

    out = get_parse_args_stdout(parser, ["--print_config=skip_default"])
    assert json_or_yaml_load(out) in ({}, None)


class PrintConfigRequired:
    def __init__(self, arg1: float):
        pass  # pragma: no cover


class PrintConfigRequiredBase:
    def __init__(self):
        pass  # pragma: no cover


class PrintConfigRequiredSub(PrintConfigRequiredBase):
    def __init__(self, arg1: int, arg2: int = 1):
        pass  # pragma: no cover


def test_subclass_print_config_required_parameters_as_null(parser):
    parser.add_argument("--config", action="config")
    parser.add_class_arguments(PrintConfigRequired, "class")
    parser.add_subclass_arguments(PrintConfigRequiredBase, "subclass")

    out = get_parse_args_stdout(parser, [f"--subclass={__name__}.PrintConfigRequiredSub", "--print_config"])
    expected = {
        "class": {"arg1": None},
        "subclass": {"class_path": f"{__name__}.PrintConfigRequiredSub", "init_args": {"arg1": None, "arg2": 1}},
    }

    assert json_or_yaml_load(out) == expected


def test_subclass_multifile_save(parser, tmp_cwd):
    parser.add_subclass_arguments(BaseC, "obj")

    obj_cfg_path = Path("obj.yaml")
    obj_cfg_path.write_text(json_or_yaml_dump({"class_path": f"{__name__}.BaseC"}))
    out_main_cfg = Path("out", "config.yaml")
    out_main_cfg.parent.mkdir()

    cfg = parser.parse_args([f"--obj={obj_cfg_path}"])
    parser.save(cfg, out_main_cfg, multifile=True)

    assert json_or_yaml_load(out_main_cfg.read_text()) == {"obj": "obj.yaml"}
    obj = json_or_yaml_load(Path("out", "obj.yaml").read_text())
    assert obj == {"class_path": f"{__name__}.BaseC", "init_args": {"p": 0}}


# failure cases tests


def test_subclass_error_not_subclass(parser):
    parser.add_argument("--op", type=BaseC)
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(['--op={"class_path": "calendar.Calendar"}'])
    ctx.match("does not correspond to a subclass")


def test_subclass_error_undefined_attribute(parser):
    parser.add_argument("--op", type=BaseC)
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(['--op={"class_path": "calendar.DoesNotExist"}'])
    ctx.match("module 'calendar' has no attribute 'DoesNotExist'")


def test_subclass_error_undefined_module(parser):
    parser.add_argument("--op", type=BaseC)
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(['--op={"class_path": "does_not_exist_module.SomeClass"}'])
    ctx.match("No module named 'does_not_exist_module'")


class KnownBase:
    def __init__(self, p: int = 0):
        pass  # pragma: no cover


class KnownSubA(KnownBase):
    pass


class KnownAbstract(KnownBase, ABC):
    @abstractmethod
    def method(self):
        pass  # pragma: no cover


known_subclasses = f"Known subclasses: {__name__}.KnownBase, {__name__}.KnownSubA"


@pytest.mark.parametrize(
    ["value", "expected"],
    [
        ("NotAClass", "Expected a dot import path or the name of a known subclass of KnownBase. Got value: NotAClass"),
        ("calendar.Calendar", "Import path calendar.Calendar does not correspond to a subclass of KnownBase"),
        ("calendar.DoesNotExist", "module 'calendar' has no attribute 'DoesNotExist'"),
        ("KnownAbstract", "Expected an instantiatable class, but KnownAbstract is abstract"),
    ],
)
def test_subclass_error_shows_known_subclasses(parser, value, expected):
    parser.add_argument("--op", type=KnownBase)
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args([f"--op={value}"])
    assert expected in str(ctx.value)
    assert known_subclasses in str(ctx.value)


def test_subclass_error_in_optional_shows_known_subclasses(parser):
    parser.add_argument("--op", type=Optional[KnownBase])
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--op=NotAClass"])
    assert known_subclasses in str(ctx.value)


def test_subclass_error_with_sub_configs_shows_known_subclasses(parser):
    parser.add_argument("--op", type=KnownBase, sub_configs=True)
    err = get_parse_args_stderr(parser, ["--op=NotAClass"])
    expected = f"""
    error: Parser key "op":
      - Expected a path but NotAClass is either not accessible or invalid
      - Expected a dot import path or the name of a known subclass of KnownBase. Got value: NotAClass
        {known_subclasses}
      Source: command line argument --op
    """
    assert textwrap.dedent(expected).strip() in err


def test_subclass_error_invalid_init_arg_no_known_subclasses(parser):
    parser.add_argument("--op", type=KnownBase)
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--op=KnownSubA", "--op.p=x"])
    ctx.match("Expected type: int. Got value: x")
    assert "Known subclasses" not in str(ctx.value)


class InitFails(BaseC):
    exception: type[Exception] = RuntimeError

    def __init__(self, p: int = 0):
        raise self.exception("cannot init: missing GPU")


@pytest.mark.parametrize("exception", [RuntimeError, AttributeError, ImportError, AssertionError])
@pytest.mark.parametrize("typehint", [BaseC, Optional[BaseC], Union[int, BaseC]])
def test_subclass_init_exception_not_reported_as_validation_error(parser, typehint, exception):
    parser.add_argument("--op", type=typehint)
    cfg = parser.parse_args(["--op=InitFails"])
    with patch.object(InitFails, "exception", exception), pytest.raises(exception, match="^cannot init: missing GPU$"):
        parser.instantiate(cfg)


def test_subclass_error_unexpected_init_arg(parser):
    parser.add_argument("--op", type=BaseC)
    class_path = f'"class_path": "{__name__}.BaseC"'
    init_args = '"init_args": {"unexpected_arg": true}'
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--op={" + class_path + ", " + init_args + "}"])
    ctx.match("Option 'unexpected_arg' is not accepted")


def test_subclass_invalid_class_path_value(parser):
    parser.add_argument("--obj", type=BaseC, default=lazy_instance(BaseC))
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--obj.class_path.init_args.p=2"])
    ctx.match('Parser key "obj"')


def test_subclass_invalid_init_args_in_yaml(parser):
    value = json.dumps({"obj": {"class_path": f"{__name__}.BaseC", "init_args": None}})
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--obj", type=BaseC)
    with pytest.raises(ArgumentError, match="Problem with given class_path"):
        parser.parse_args([f"--cfg={value}"])


class RequiredParamsMissing:
    def __init__(self, p1: int, p2: str):
        pass  # pragma: no cover


def test_subclass_required_parameters_missing(parser):
    parser.add_argument("--op", type=RequiredParamsMissing, default=lazy_instance(RequiredParamsMissing))
    defaults = parser.get_defaults()
    assert defaults.op.class_path == f"{__name__}.RequiredParamsMissing"
    assert defaults.op.init_args == Namespace(p1=None, p2=None)
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args([f"--op={__name__}.RequiredParamsMissing"])
    ctx.match('Parser key "op"')
    ctx.match("the following arguments are required: p1, p2")


def test_subclass_help_required_parameters(parser):
    parser.add_argument("--op", type=RequiredParamsMissing)
    help_str = get_parse_args_stdout(parser, [f"--op.help={__name__}.RequiredParamsMissing"])
    assert "(required, type: int)" in help_str
    assert "(required, type: str)" in help_str


def test_subclass_get_defaults_lazy_instance(parser):
    parser.add_argument("--op", type=RequiredParamsMissing, default=lazy_instance(RequiredParamsMissing, p1=1, p2="x"))
    defaults = parser.get_defaults()
    assert defaults.op.init_args == Namespace(p1=1, p2="x")


@pytest.mark.parametrize("option", ["--op", "--op.help"])
def test_subclass_class_name_ambiguous(parser, option):
    parser.add_argument("--op", type=Union[Calendar, GzipFile, None])
    with pytest.raises(ArgumentError):
        parser.parse_args([f"{option}=LocaleTextCalendar"])


T = TypeVar("T")


class GenericStrategy(Generic[T]):
    def __init__(self, schema: Optional[Type[T]] = None):
        self.schema = schema


def test_subclass_generic_alias_in_union(parser):
    parser.add_argument("--op", type=Optional[GenericStrategy[T]])
    help_str = get_parser_help(parser)
    assert "Show the help for the given subclass of GenericStrategy" in help_str
    help_str = get_parse_args_stdout(parser, [f"--op.help={__name__}.GenericStrategy"])
    assert "--op.schema" in help_str
    cfg = parser.parse_args([f"--op={__name__}.GenericStrategy"])
    assert cfg.op.class_path == f"{__name__}.GenericStrategy"
    init = parser.instantiate(cfg)
    assert isinstance(init.op, GenericStrategy)


def test_subclass_help_not_subclass(parser):
    parser.add_argument("--op", type=BaseC)
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--op.help=uuid.UUID"])
    ctx.match("is not a subclass of")


class Implicit:
    def __init__(self, a: int = 1, b: str = ""):
        pass  # pragma: no cover


def test_subclass_implicit_class_path(parser):
    parser.add_argument("--implicit", type=Implicit)
    cfg = parser.parse_args(['--implicit={"a": 2, "b": "x"}'])
    assert cfg.implicit.class_path == f"{__name__}.Implicit"
    assert cfg.implicit.init_args == Namespace(a=2, b="x")
    cfg = parser.parse_args(["--implicit.a=3"])
    assert cfg.implicit.init_args == Namespace(a=3, b="")
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(['--implicit={"c": null}'])
    ctx.match("Option 'c' is not accepted")


def test_subclass_implicit_class_path_local_class(parser):
    class LocalImplicit:
        def __init__(self, a: int = 1):
            self.a = a

    parser.add_argument("--implicit", type=LocalImplicit)
    cfg = parser.parse_args(['--implicit={"a": 2}'])
    assert cfg.implicit.class_path.endswith("<locals>.LocalImplicit")
    assert cfg.implicit.init_args == Namespace(a=2)
    init = parser.instantiate(cfg)
    assert isinstance(init.implicit, LocalImplicit)
    assert init.implicit.a == 2


# error messages tests


def test_subclass_sub_config_path_invalid_class_path(parser, tmp_cwd):
    parser.add_argument("--cls", type=Calendar, sub_configs=True)
    Path("sub.json").write_text(json.dumps({"class_path": "not_subclass.Other"}))
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--cls=sub.json"])
    ctx.match("No module named 'not_subclass'")


def test_subclass_sub_config_path_plain_text_file(parser, tmp_cwd):
    parser.add_argument("--cls", type=Union[Calendar, str], sub_configs=True)
    parser.add_argument("--num", type=int, sub_configs=True)
    Path("plain.txt").write_text("secret text\n")
    cfg = parser.parse_args(["--cls=plain.txt"])
    assert cfg.cls == "plain.txt"
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--num=plain.txt"])
    ctx.match("Got value: plain.txt")
    assert "secret" not in str(ctx.value)


class ErrorIndentation1:
    def __init__(self, val: Optional[Union[int, dict]] = None):
        pass  # pragma: no cover


def test_subclass_error_indentation_invalid_init_arg(parser):
    parser.add_subclass_arguments(ErrorIndentation1, "cls")
    err = get_parse_args_stderr(parser, ["--cls=ErrorIndentation1", "--cls.init_args.val=abc"])
    expected = textwrap.dedent(f"""
    Parser key "val":
      Expected type: {type_to_str(Optional[Union[int, dict]])}. Got value: abc
    """).strip()
    expected = textwrap.indent(expected, "        ")
    assert "\n".join(expected.splitlines()) in "\n".join(err.splitlines())


class ErrorIndentation2:
    def __init__(self, val: int):
        pass  # pragma: no cover


def test_subclass_error_indentation_in_union_invalid_value(parser):
    parser.add_argument("--union", type=Union[str, ErrorIndentation2])
    parser.add_argument("--cfg", action="config")
    config = {"union": [{"class_path": "ErrorIndentation2", "init_args": {"val": "x"}}]}
    err = get_parse_args_stderr(parser, [f"--cfg={json.dumps(config)}"])
    expected = textwrap.dedent(f"""
    Expected type: {type_to_str(Union[str, ErrorIndentation2])}. Got value: {config["union"]}
    Subtype errors:
      - ErrorIndentation2: Not a valid subclass of ErrorIndentation2
        Subclass types expect one of:
        - a class path (str)
        - a dict with class_path entry
        - a dict without class_path but with init_args entry (class path given previously)
        - a dict with parameters accepted by the base class (implicit class_path)
    """).strip()
    expected = textwrap.indent(expected, "  ")
    assert "\n".join(expected.splitlines()) in "\n".join(err.splitlines())


def test_subclass_error_in_union_nested_arg(parser):
    parser.add_argument("--union", type=Optional[ErrorIndentation2])
    err = get_parse_args_stderr(parser, ["--union=ErrorIndentation2", "--union.val=x"])
    expected = textwrap.dedent(f"""
    Expected type: {type_to_str(Optional[ErrorIndentation2])}
    Subtype errors:
      - ErrorIndentation2: Problem with given class_path '{__name__}.ErrorIndentation2':
          Parser key "val":
            Expected type: int. Got value: x
    Source: command line argument --union.val
    """).strip()
    expected = textwrap.indent(expected, "  ")
    assert "\n".join(expected.splitlines()) in "\n".join(err.splitlines())
