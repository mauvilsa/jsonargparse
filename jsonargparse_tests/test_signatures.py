from __future__ import annotations

import dataclasses
import functools
import json
import operator
import pickle
import sys
from pathlib import Path
from typing import Annotated, Any, Callable, Dict, Generic, List, NamedTuple, Optional, Tuple, TypedDict, TypeVar, Union

import pytest

from jsonargparse import (
    ActionParser,
    ArgumentError,
    Namespace,
    Unset,
    add_instantiator,
    lazy_instance,
)
from jsonargparse._common import _UnsetType
from jsonargparse._optionals import docstring_parser_support, typing_extensions_import
from jsonargparse._subcommands import find_action
from jsonargparse._typehints import NotRequired, ReadOnly, Untyped, type_to_str
from jsonargparse._util import NoneType
from jsonargparse_tests.conftest import (
    Doc,
    capture_logs,
    docstring_parser_v1,
    get_parse_args_stdout,
    get_parser_help,
    json_or_yaml_dump,
    json_or_yaml_load,
    skip_if_docstring_parser_unavailable,
)
from jsonargparse_tests.test_postponed_annotations import UnsetType as OtherModuleUnsetType

# add_class_arguments tests


class Class0:
    def __init__(self, c0_a0: Optional[str] = "0"):
        pass


class Class1(Class0):
    def __init__(self, c1_a1: str, c1_a2: Any = 2.0, c1_a3=None, c1_a4: int = 4, c1_a5: str = "5"):
        """Class1 short description

        Args:
            c1_a2: c1_a2 description
            c1_a3: c1_a3 description
        """
        super().__init__()
        self.c1_a1 = c1_a1

    def __call__(self):
        return self.c1_a1


class Class2(Class1):
    def __init__(self, c2_a0, c3_a4, *args, **kwargs):
        super().__init__(c3_a4, *args, **kwargs)


class Class3(Class2):
    def __init__(
        self,
        c3_a0: Any,
        c3_a1="1",
        c3_a2: float = 2.0,
        c3_a3: bool = False,
        c3_a4: Optional[str] = None,
        c3_a5: Union[int, float, str, List[int], Dict[str, float]] = 5,
        c3_a6: Optional[Class1] = None,
        c3_a7: Tuple[str, int, float] = ("7", 7, 7.0),
        c3_a8: Optional[Tuple[str, Class1]] = None,
        c1_a5: str = "five",
        **kwargs,
    ):
        """Class3 short description

        Args:
            c3_a0: c3_a0 description
            c3_a1: c3_a1 description
            c3_a2: c3_a2 description
            c3_a4: c3_a4 description
            c3_a5: c3_a5 description
        """
        super().__init__(None, c3_a4, **kwargs)


def test_add_class_failure_not_a_class(parser):
    with pytest.raises(ValueError) as ctx:
        parser.add_class_arguments("Not a class")
    ctx.match("Expected 'class_type' parameter to be a class")


def test_add_class_failure_positional_without_type(parser):
    with pytest.raises(ValueError) as ctx:
        parser.add_class_arguments(Class2)
    ctx.match(f"Parameter 'c2_a0' from '{__name__}.Class2.__init__' does not specify a type")


def test_add_class_without_nesting(parser):
    parser.add_class_arguments(Class3)

    assert "Class3" in parser.groups
    for key in "c3_a0 c3_a1 c3_a2 c3_a3 c3_a4 c3_a5 c3_a6 c3_a7 c3_a8 c1_a2 c1_a3 c1_a4 c1_a5".split():
        assert find_action(parser, key) is not None, f"{key} should be in parser but is not"
    for key in ["c2_a0", "c1_a1", "c0_a0"]:
        assert find_action(parser, key) is None, f"{key} should not be in parser but is"

    cfg = parser.parse_args(["--c3_a0=0", "--c3_a3=true", "--c3_a4=a"]).clone(with_meta=False)
    assert cfg.as_dict() == {
        "c1_a2": 2.0,
        "c1_a3": None,
        "c1_a4": 4,
        "c1_a5": "five",
        "c3_a0": 0,
        "c3_a1": "1",
        "c3_a2": 2.0,
        "c3_a3": True,
        "c3_a4": "a",
        "c3_a5": 5,
        "c3_a6": None,
        "c3_a7": ("7", 7, 7.0),
        "c3_a8": None,
    }
    assert parser.parse_args(["--c3_a0=0", "--c3_a5=[1,2]"]).c3_a5 == [1, 2]
    assert parser.parse_args(["--c3_a0=0", '--c3_a5={"k": 5.0}']).c3_a5 == {"k": 5.0}
    assert parser.parse_args(["--c3_a0=0", '--c3_a7=["3", 3, 3.0]']).c3_a7 == ("3", 3, 3.0)
    assert Class3(**cfg.as_dict())() == "a"

    with pytest.raises(ArgumentError, match="the following arguments are required: c3_a0"):
        parser.parse_args([])

    if docstring_parser_support:
        assert parser.groups["Class3"].title == "Class3 short description"
        for key in ["c3_a0", "c3_a1", "c3_a2", "c3_a4", "c3_a5", "c1_a2"]:
            assert find_action(parser, key).help == f"{key} description"
        for key in ["c3_a3", "c3_a7", "c1_a4"]:
            assert find_action(parser, key).help != f"{key} description"


def test_add_class_nested_as_group_false(parser):
    added_args = parser.add_class_arguments(Class3, "g", as_group=False)

    assert "g" not in parser.groups
    assert len(added_args) == 13
    assert all(a.startswith("g.") for a in added_args)

    for key in "c3_a0 c3_a1 c3_a2 c3_a3 c3_a4 c3_a5 c3_a6 c3_a7 c3_a8 c1_a2 c1_a3 c1_a4 c1_a5".split():
        assert find_action(parser, f"g.{key}") is not None, f"{key} should be in parser but is not"
    for key in ["c2_a0", "c1_a1", "c0_a0"]:
        assert find_action(parser, f"g.{key}") is None, f"{key} should not be in parser but is"

    defaults = parser.get_defaults()
    assert defaults == parser.instantiate(defaults)


def test_add_class_default_group_title(parser):
    parser.add_class_arguments(Class0)
    assert str(Class0) == parser.groups["Class0"].title


class WithDefault:
    def __init__(self, p1: int = 1, p2: str = "-"):
        pass  # pragma: no cover


def test_add_class_with_default(parser):
    parser.add_class_arguments(WithDefault, "cls", default=lazy_instance(WithDefault, p1=2))
    defaults = parser.get_defaults()
    assert defaults == Namespace(cls=Namespace(p1=2, p2="-"))


def test_add_class_env_help(parser):
    parser.env_prefix = "APP"
    parser.default_env = True
    parser.add_class_arguments(WithDefault, "cls")
    help_str = get_parser_help(parser)
    assert "ARG:   --cls CONFIG" in help_str
    assert "ARG:   --cls.p1 P1" in help_str
    assert "ENV:   APP_CLS\n" in help_str
    assert "ENV:   APP_CLS__P1" in help_str


class NoParams:
    pass


def test_add_class_without_parameters(parser):
    parser.add_argument("--cfg", action="config")
    parser.add_class_arguments(NoParams, "no_params")

    help_str = get_parser_help(parser)
    assert "no_params" not in help_str

    cfg = parser.parse_args([])
    assert "no_params" not in cfg
    init = parser.instantiate(cfg)
    assert isinstance(init.no_params, NoParams)

    config = {"no_params": {"class_path": f"{__name__}.NoParams"}}
    arg = f"--cfg={json.dumps(config)}"
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args([arg])
    ctx.match("Group 'no_params' does not accept option 'class_path'")


class NestedWithParams:
    def __init__(self, p1: int):
        self.p1 = p1


class NestedWithoutParams:
    pass


def test_add_class_nested_with_and_without_parameters(parser):
    parser.add_class_arguments(NestedWithParams, "group.first")
    parser.add_class_arguments(NestedWithoutParams, "group.second")

    cfg = parser.parse_args(["--group.first.p1=2"])
    assert cfg.group.first == Namespace(p1=2)
    assert "group.second" not in cfg
    init = parser.instantiate(cfg)
    assert isinstance(init.group.first, NestedWithParams)
    assert isinstance(init.group.second, NestedWithoutParams)


class SkippedUnderscoreParam:
    def __init__(self, _a0=None):
        pass  # pragma: no cover


def test_add_class_skipped_underscore_parameter(parser, logger):
    parser.logger = logger
    with capture_logs(logger) as logs:
        assert parser.add_class_arguments(SkippedUnderscoreParam) == []
    assert 'Skipping parameter "_a0"' in logs.getvalue()
    assert "because of: Name starts with '_' and the parameter is not required." in logs.getvalue()


class WithNew:
    def __new__(cls, a1: int = 1, a2: float = 2.3):  # pragma: no cover
        obj = object.__new__(cls)
        obj.a1 = a1  # type: ignore[attr-defined]
        obj.a2 = a2  # type: ignore[attr-defined]
        return obj


def test_add_class_implemented_with_new(parser):
    parser.add_class_arguments(WithNew, "a")
    cfg = parser.parse_args(["--a.a1=4"])
    assert cfg.a == Namespace(a1=4, a2=2.3)


def wrap_new(cls):
    """Decorator like the ones used to mark a class as experimental or deprecated."""
    original_new = cls.__new__

    @functools.wraps(original_new)
    def __new__(cls_, /, *args, **kwargs):  # pragma: no cover
        return original_new(cls_)

    cls.__new__ = staticmethod(__new__)
    return cls


@wrap_new
class WithWrappedNew:
    def __init__(self, w1: int = 1, w2: float = 2.3):
        pass  # pragma: no cover


@wrap_new
class WithWrappedNewSubclass(WithWrappedNew):
    def __init__(self, w3: str = "x", **kwargs):
        super().__init__(**kwargs)  # pragma: no cover


def test_add_class_decorator_wrapped_new(parser):
    parser.add_class_arguments(WithWrappedNew, "a")
    cfg = parser.parse_args(["--a.w1=4"])
    assert cfg.a == Namespace(w1=4, w2=2.3)


def test_add_class_decorator_wrapped_new_subclass(parser):
    parser.add_class_arguments(WithWrappedNewSubclass, "a")
    cfg = parser.parse_args(["--a.w3=y"])
    assert cfg.a == Namespace(w3="y", w1=1, w2=2.3)


class RequiredParams:
    def __init__(self, n: int, m: float):
        self.n = n
        self.m = m


def test_add_class_group_name_dash_required_parameters(parser):
    parser.add_class_arguments(RequiredParams, "required-params")
    assert "required-params" in parser.groups
    cfg = parser.parse_args(["--required-params.n=6", "--required-params.m=0.9"])
    init = parser.instantiate(cfg)
    assert isinstance(init.required_params, RequiredParams)
    assert init.required_params.n == 6
    assert init.required_params.m == 0.9


def test_add_class_with_required_parameters(parser):
    parser.add_class_arguments(RequiredParams, "model")
    parser.add_argument("--config", action="config")

    for args, match in [
        ([], r"required: model\.n, model\.m"),
        (["--model.n=2"], r"required: model\.m"),
        (["--model.m=0.1"], r"required: model\.n"),
        (["--model.n=x", "--model.m=0.1"], r"Expected type: int\. Got value: x"),
    ]:
        with pytest.raises(ArgumentError, match=match):
            parser.parse_args(args)

    out = get_parse_args_stdout(parser, ["--model.m=0.1", "--print_config"])
    assert json_or_yaml_load(out) == {"model": {"n": None, "m": 0.1}}

    cfg = parser.parse_args([f"--config={out}", "--model.n=3"])
    assert cfg.model == Namespace(m=0.1, n=3)


class WithPartialInit(RequiredParams):
    __init__ = functools.partialmethod(RequiredParams.__init__, 1, m=0.5)


def test_add_class_partialmethod_init(parser):
    parser.add_class_arguments(WithPartialInit, "a")
    cfg = parser.parse_args([])
    assert cfg.a == Namespace(m=0.5)
    init = parser.instantiate(parser.parse_args(["--a.m=0.7"]))
    assert (init.a.n, init.a.m) == (1, 0.7)


def test_add_class_conditional_kwargs(parser):
    from jsonargparse_tests.test_parameter_resolvers import ClassG

    parser.add_class_arguments(ClassG, "g")

    cfg = parser.get_defaults()
    assert cfg.g == Namespace(func=None, kmg1=1)

    cfg = parser.parse_args(["--g.func=1", "--g.kmg2=x"])
    assert cfg.g == Namespace(func="1", kmg1=1, kmg2="x")
    init = parser.instantiate(cfg)
    init.g._run()
    assert init.g.called == "method1"

    cfg = parser.parse_args(["--g.func=2", "--g.kmg4=5"])
    assert cfg.g == Namespace(func="2", kmg1=1, kmg4=5)
    init = parser.instantiate(cfg)
    init.g._run()
    assert init.g.called == "method2"

    help_str = get_parser_help(parser)
    module = "jsonargparse_tests.test_parameter_resolvers"
    expected = [
        f"origins: {module}.ClassG._run:3; {module}.ClassG._run:5",
        f"origins: {module}.ClassG._run:5",
    ]
    if docstring_parser_support:
        expected += [
            "help for func (required, type: str)",
            "help for kmg1 (type: int, default: 1)",
            "help for kmg3 (type: bool, default: Conditional<ast-resolver> {True, False})",
            "help for kmg4 (type: int, default: Conditional<ast-resolver> {4, NOT_ACCEPTED})",
        ]
        if sys.version_info < (3, 14):
            expected += [
                "help for kmg2 (type: Union[str, float], default: Conditional<ast-resolver> {-, 2.3})",
            ]
        else:
            expected += [
                "help for kmg2 (type: str | float, default: Conditional<ast-resolver> {-, 2.3})",
            ]
    for value in expected:
        assert value in help_str


class Debug1:
    def __init__(self, c1_a1: float, c1_a2: int = 1):
        pass  # pragma: no cover


class Debug2(Debug1):
    def __init__(self, *args, c2_a1: int = 2, c2_a2: float = 0.2, **kwargs):
        pass  # pragma: no cover


def test_add_class_skip_parameter_debug_logging(parser, logger):
    parser.logger = logger
    with capture_logs(logger) as logs:
        parser.add_class_arguments(Debug2, skip={"c2_a2"})
    assert len(logs.getvalue().strip().split("\n")) == 2
    assert "*args is not used, so its values would be discarded" in logs.getvalue()
    assert 'Skipping parameter "c2_a2"' in logs.getvalue()
    assert "because of: Parameter requested to be skipped" in logs.getvalue()


class UnusableType:
    def __init__(self, a1: int = 1, a2: Optional[Namespace] = None):
        pass  # pragma: no cover


def test_add_class_skip_parameter_with_unusable_type(parser):
    parser.add_class_arguments(UnusableType, "c", skip={"a2"})
    assert parser.parse_args([]) == Namespace(c=Namespace(a1=1))


def test_add_class_parameter_with_unusable_type_error_context(parser):
    with pytest.raises(ValueError) as ctx:
        parser.add_class_arguments(UnusableType, "c")
    ctx.match('Unable to add parameter "a2" from ".*UnusableType.__init__"')
    ctx.match("jsonargparse.Namespace is only intended for parsing results")


class UnsetAsType:
    def __init__(self, a1: Union[_UnsetType, bool] = False):
        pass  # pragma: no cover


class UnsetAsDefault:
    def __init__(self, a1: Any = Unset):
        pass  # pragma: no cover


@dataclasses.dataclass
class UnsetAsDefaultFactory:
    a1: Any = dataclasses.field(default_factory=lambda: Unset)


@pytest.mark.parametrize("cls", [UnsetAsType, UnsetAsDefault, UnsetAsDefaultFactory])
def test_add_class_parameter_with_unset_error(parser, cls):
    with pytest.raises(ValueError) as ctx:
        parser.add_class_arguments(cls)
    ctx.match(f'Unable to add parameter "a1" from ".*{cls.__name__}')
    ctx.match("jsonargparse.Unset is only intended for checking whether a parsed value was not given")


def test_add_argument_unset_type_error(parser):
    with pytest.raises(ValueError, match="jsonargparse.Unset is only intended"):
        parser.add_argument("--a1", type=Union[_UnsetType, bool])


class WithinSubcommand:
    def __init__(self, a: int = 1):
        self.a = a


def test_add_class_in_subcommand(parser, subparser):
    subcommands = parser.add_subcommands()
    subparser.add_class_arguments(WithinSubcommand, "class")
    subcommands.add_subcommand("cmd", subparser)

    cfg = parser.parse_args(["cmd"])
    assert cfg.subcommand == "cmd"
    init = parser.instantiate(cfg)
    assert isinstance(init["cmd"]["class"], WithinSubcommand)
    assert init["cmd"]["class"].a == 1


def test_add_class_group_config(parser, tmp_cwd):
    parser.add_class_arguments(Class0, "a")
    path = Path("a.yaml")
    path.write_text(json_or_yaml_dump({"c0_a0": "x"}))
    cfg = parser.parse_args(["--a=a.yaml"])
    assert str(cfg.a.pop("__path__")) == str(path)
    assert cfg.a == Namespace(c0_a0="x")


def test_add_class_group_config_not_found(parser, tmp_cwd):
    parser.add_class_arguments(Class0, "a")
    with pytest.raises(ArgumentError, match="Unable to load config .does_not_exist.yaml"):
        parser.parse_args(["--a=does_not_exist.yaml"])


class WithMalformedDocstring:
    def __init__(self, a1: int = 1, a2: int = 2):
        """Short description.

        Args:
            a1 without a colon
            a2: a2 description

        Raises:
            ValueError without a colon
            TypeError: when the type is wrong
        """


@skip_if_docstring_parser_unavailable
def test_add_class_docstring_parse_fail(parser, logger):
    parser.logger = logger
    with capture_logs(logger) as logs:
        parser.add_class_arguments(WithMalformedDocstring)

    assert "Failed parsing docstring" in logs.getvalue()
    assert "Expected a colon in 'a1 without a colon'" in logs.getvalue()
    if docstring_parser_v1:  # logs all problems, not only the first one
        assert "line 4: Expected a colon in 'a1 without a colon'" in logs.getvalue()
        assert "line 8: Expected a colon in 'ValueError without a colon'" in logs.getvalue()
    help_str = get_parser_help(parser)
    assert "--a1 A1" in help_str
    assert "a1 without a colon" not in help_str
    assert "--a2 A2" in help_str
    # docstring-parser>=1 keeps what is possible to parse
    assert ("a2 description" in help_str) is docstring_parser_v1


class WithDocstringBase:
    """WithDocstringBase short description.

    Args:
        b1: b1 description
    """

    def __init__(self, b1: int = 1):
        pass  # pragma: no cover


class WithoutOwnDocstring(WithDocstringBase):
    pass


@skip_if_docstring_parser_unavailable
def test_add_class_group_description_from_base(parser):
    parser.add_class_arguments(WithoutOwnDocstring, "w")
    help_str = get_parser_help(parser)
    assert "WithDocstringBase short description:" in help_str
    assert "b1 description" in help_str


class WithPartialInitDocstring(WithDocstringBase):
    __init__ = functools.partialmethod(WithDocstringBase.__init__, b1=2)


@skip_if_docstring_parser_unavailable
def test_add_class_group_description_partialmethod_init(parser):
    parser.add_class_arguments(WithPartialInitDocstring, "w")
    help_str = get_parser_help(parser)
    assert "WithDocstringBase short description:" in help_str
    assert "b1 description (type: int, default: 2)" in help_str


def test_add_class_custom_instantiator(parser, clear_instantiators):
    def instantiate(cls, **kwargs):
        instance = cls(**kwargs)
        instance.call = "custom"
        return instance

    parser.add_class_arguments(Class0, "a")
    add_instantiator(instantiate, Class0)
    cfg = parser.parse_args([])
    init = parser.instantiate(cfg)
    assert isinstance(init.a, Class0)
    assert init.a.call == "custom"


def test_add_class_call_scoped_instantiators(parser):
    def instantiate(cls, **kwargs):
        instance = cls(**kwargs)
        instance.call = "scoped"
        return instance

    parser.add_class_arguments(Class0, "a")
    cfg = parser.parse_args([])
    init = parser.instantiate(cfg, instantiators=[(instantiate, Class0, True)])
    assert isinstance(init.a, Class0)
    assert init.a.call == "scoped"


X = TypeVar("X")
Y = TypeVar("Y")


class WithGenerics(Generic[X, Y]):
    def __init__(self, a: X, b: Y):  # pragma: no cover
        self.a = a
        self.b = b


def test_add_class_generics(parser):
    parser.add_class_arguments(WithGenerics[int, complex], "p")
    cfg = parser.parse_args(["--p.a=5", "--p.b=(6+7j)"])
    assert cfg.p == Namespace(a=5, b=6 + 7j)
    # a subscripted generic is instantiated as the class that it stands for
    assert isinstance(parser.instantiate(cfg).p, WithGenerics)


class WithGenericsDocstring(Generic[X]):
    """Class with generics.

    Args:
        a: The a doc.
    """

    def __init__(self, a: Optional[X] = None):  # pragma: no cover
        self.a = a


@skip_if_docstring_parser_unavailable
def test_add_class_generics_docstring(parser):
    parser.add_class_arguments(WithGenericsDocstring[int], "p")
    # the docstring of a subscripted generic is the one of the class that it stands for
    help_str = get_parser_help(parser, strip=True)
    assert "Class with generics:" in help_str
    assert "--p.a A The a doc. (type:" in help_str


class WithAnnotatedDoc:
    def __init__(
        self,
        a: Annotated[int, Doc("a from Doc")] = 1,
        b: Annotated[int, "not a doc", Doc("b from Doc")] = 2,
        c: Annotated[int, "not a doc"] = 3,
        d: Annotated[int, Doc("d from Doc")] = 4,
        e: Annotated[int, Doc("")] = 5,
    ):
        """
        Args:
            c: c from docstring
            d: d from docstring
            e: e from docstring
        """


def test_add_class_annotated_doc(parser):
    parser.add_class_arguments(WithAnnotatedDoc)
    help_str = get_parser_help(parser, strip=True)
    assert "--a A a from Doc (type: int, default: 1)" in help_str
    # Doc is removed from the type, other metadata is kept
    assert "--b B b from Doc (type: Annotated[int, 'not a doc'], default: 2)" in help_str
    if docstring_parser_support:
        assert "--c C c from docstring (type: Annotated[int, 'not a doc'], default: 3)" in help_str
    # Doc is next to the parameter, so it takes precedence over the docstring
    assert "--d D d from Doc (type: int, default: 4)" in help_str
    assert "d from docstring" not in help_str
    # an empty Doc also takes precedence
    assert "e from docstring" not in help_str


class TypedDictAnnotatedDoc(TypedDict):
    a: Annotated[int, Doc("a from Doc")]


class TypedDictTotalFalseAnnotatedDoc(TypedDict, total=False):
    c: Annotated[int, Doc("c from Doc")]


class NamedTupleAnnotatedDoc(NamedTuple):
    b: Annotated[int, Doc("b from Doc")] = 1


def test_add_class_annotated_doc_typed_dict_and_named_tuple(parser):
    parser.add_class_arguments(TypedDictAnnotatedDoc, "td")
    parser.add_class_arguments(NamedTupleAnnotatedDoc, "nt")
    parser.add_class_arguments(TypedDictTotalFalseAnnotatedDoc, "tf")
    help_str = get_parser_help(parser, strip=True)
    assert "--td.a A a from Doc (required, type: int)" in help_str
    assert "--nt.b B b from Doc (type: int, default: 1)" in help_str
    assert "--tf.c C c from Doc (type: int" in help_str


@pytest.mark.skipif(not (NotRequired and ReadOnly), reason="NotRequired and ReadOnly are required")
def test_add_class_annotated_doc_typed_dict_qualifiers(parser):
    td = TypedDict("td", {"a": NotRequired[ReadOnly[Annotated[int, Doc("a from Doc")]]]})
    parser.add_class_arguments(td, "td")
    help_str = get_parser_help(parser, strip=True)
    assert "--td.a A a from Doc (type: int" in help_str


typing_extensions_doc = typing_extensions_import("Doc")

if typing_extensions_doc:

    def func_typing_extensions_doc(a: Annotated[str, typing_extensions_doc("a description")] = "x"):
        pass  # pragma: no cover


@pytest.mark.skipif(not typing_extensions_doc, reason="typing_extensions.Doc is required")
def test_add_function_typing_extensions_doc(parser):
    parser.add_function_arguments(func_typing_extensions_doc, "f")
    help_str = get_parser_help(parser, strip=True)
    assert "--f.a A a description (type: str, default: x)" in help_str


class WithGenericsPep604Union(Generic[X]):
    def __init__(self, a: X | None = None, b: int | None = None):  # pragma: no cover
        self.a = a
        self.b = b


def test_add_class_generics_pep604_union(parser):
    parser.add_class_arguments(WithGenericsPep604Union[int], "p")
    cfg = parser.parse_args(["--p.a=5", "--p.b=6"])
    assert cfg.p == Namespace(a=5, b=6)
    help_str = get_parser_help(parser)
    assert "--p.a A" in help_str
    assert "--p.b B" in help_str


class UnmatchedDefaultType:
    def __init__(self, p1: str, p2: bool = "deprecated"):  # type: ignore[assignment]
        self.p2 = p2


def test_add_class_unmatched_default_type(parser):
    parser.add_class_arguments(UnmatchedDefaultType, "cls")
    cfg = parser.parse_args(["--cls.p1=x"])
    assert cfg.cls == Namespace(p1="x", p2="deprecated")
    init = parser.instantiate(cfg)
    assert init.cls.p2 == "deprecated"
    dump = parser.dump(cfg)
    assert json_or_yaml_load(dump) == {"cls": {"p1": "x", "p2": "deprecated"}}


class LeafClass:
    def __init__(self, p1: int = 1, p2: str = "-"):
        self.p1 = p1
        self.p2 = p2


def test_add_class_and_action_parser(parser, subparser):
    subparser.add_class_arguments(LeafClass, "deep.leaf")
    parser.add_argument("--nested", action=ActionParser(parser=subparser))
    parser.add_argument("--config", action="config")

    config = {
        "nested": {
            "deep": {
                "leaf": {
                    "p1": 2,
                    "p2": "x",
                }
            }
        }
    }
    cfg = parser.parse_args([f"--config={json.dumps(config)}"])
    init = parser.instantiate(cfg)
    assert list(cfg.keys()) == ["nested.deep.leaf.p1", "nested.deep.leaf.p2", "config"]
    assert list(init.keys()) == ["nested.deep.leaf", "config"]
    assert isinstance(init.nested.deep.leaf, LeafClass)
    assert init.nested.deep.leaf.p1 == 2
    assert init.nested.deep.leaf.p2 == "x"


class DataTypedDict(TypedDict):
    """Typed dict short description.

    Args:
        p1: p1 description
        p2: p2 description
    """

    p1: int
    p2: str


class NotTotalTypedDict(TypedDict, total=False):
    p1: int


def test_add_class_typed_dict(parser):
    added = parser.add_class_arguments(DataTypedDict, "data")
    assert added == ["data.p1", "data.p2"]
    cfg = parser.parse_args(["--data.p1=1", "--data.p2=x"])
    assert cfg.data == Namespace(p1=1, p2="x")
    assert parser.instantiate(cfg).data == {"p1": 1, "p2": "x"}
    assert json_or_yaml_load(parser.dump(cfg)) == {"data": {"p1": 1, "p2": "x"}}
    with pytest.raises(ArgumentError, match="the following arguments are required: data.p1"):
        parser.parse_args([])


def test_add_class_typed_dict_not_total(parser):
    parser.add_class_arguments(NotTotalTypedDict, "data")
    cfg = parser.parse_args([])
    assert "data" not in cfg
    assert parser.instantiate(cfg).data == {}
    cfg = parser.parse_args(["--data.p1=2"])
    assert parser.instantiate(cfg).data == {"p1": 2}


@skip_if_docstring_parser_unavailable
def test_add_class_typed_dict_help(parser):
    parser.add_class_arguments(DataTypedDict, "data")
    help_str = get_parser_help(parser)
    assert "Typed dict short description" in help_str
    assert "p1 description (required, type: int)" in help_str
    assert "p2 description (required, type: str)" in help_str


# add_method_arguments tests


class WithMethods:
    def normal_method(self, a1="1", a2: float = 2.0, a3: bool = False):
        """normal_method short description

        Args:
            a1: a1 description
            a2: a2 description
        """
        return a1

    @staticmethod
    def static_method(a1: str, a2: float = 2.0, _a3=None):
        return a1


def test_add_method_failure_adding(parser):
    with pytest.raises(ValueError) as ctx:
        parser.add_method_arguments("WithMethods", "normal_method")
    ctx.match('Expected "class_type" argument to be a class')
    with pytest.raises(ValueError) as ctx:
        parser.add_method_arguments(WithMethods, "does_not_exist")
    ctx.match('Expected "method_name" argument to be a callable member')


def test_add_method_normal_and_static(parser):
    added_args1 = parser.add_method_arguments(WithMethods, "normal_method", "m")
    added_args2 = parser.add_method_arguments(WithMethods, "static_method", "s")

    assert "m" in parser.groups
    assert "s" in parser.groups
    assert added_args1 == ["m.a1", "m.a2", "m.a3"]
    assert added_args2 == ["s.a1", "s.a2"]

    for key in ["m.a1", "m.a2", "m.a3", "s.a1", "s.a2"]:
        assert find_action(parser, key) is not None, f"{key} should be in parser but is not"
    assert find_action(parser, "s._a3") is None, "s._a3 should not be in parser but is"

    cfg = parser.parse_args(["--m.a1=x", "--s.a1=y"]).clone(with_meta=False).as_dict()
    assert cfg == {"m": {"a1": "x", "a2": 2.0, "a3": False}, "s": {"a1": "y", "a2": 2.0}}
    assert WithMethods().normal_method(**cfg["m"]) == "x"
    assert WithMethods.static_method(**cfg["s"]) == "y"

    if docstring_parser_support:
        assert parser.groups["m"].title == "normal_method short description"
        assert str(WithMethods.static_method) == parser.groups["s"].title
        for key in ["m.a1", "m.a2"]:
            assert find_action(parser, key).help == f"{key.split('.')[1]} description"
        for key in ["m.a3", "s.a1", "s.a2"]:
            assert find_action(parser, key).help != f"{key.split('.')[1]} description"


class WithPartialMethod(WithMethods):
    partial_method = functools.partialmethod(WithMethods.normal_method, a2=3.0)


def test_add_method_partialmethod(parser):
    added_args = parser.add_method_arguments(WithPartialMethod, "partial_method", "m")
    assert added_args == ["m.a1", "m.a2", "m.a3"]
    assert parser.get_defaults().m == Namespace(a1="1", a2=3.0, a3=False)
    cfg = parser.parse_args(["--m.a1=x"])
    assert WithPartialMethod().partial_method(**cfg.m) == "x"
    if docstring_parser_support:
        assert parser.groups["m"].title == "normal_method short description"
        assert find_action(parser, "m.a2").help == "a2 description"


class SubWithMethod(WithMethods):
    def normal_method(self, *args, p2: int = 2, **kwargs):  # pragma: no cover
        p1 = super().normal_method(**kwargs)
        return p1, p2


def test_add_method_parent_classes(parser):
    added_args = parser.add_method_arguments(SubWithMethod, "normal_method", "m")
    assert "m" in parser.groups
    assert added_args == ["m.p2", "m.a1", "m.a2", "m.a3"]


class Model:
    pass


class TrainerLike:
    def foo(self, model: Model, x: int, y: float = 1.0):
        """Sample extra function.

        Args:
            model: A model
            x: The x
            y: The y
        """


@skip_if_docstring_parser_unavailable
def test_add_method_required_argument_in_parse_args_help(parser):
    parser.add_method_arguments(TrainerLike, "foo", skip={"model"})

    help_str = get_parse_args_stdout(parser, ["--help"])
    assert "The x (required, type: int)" in help_str
    assert "The y (type: float, default: 1.0)" in help_str


@skip_if_docstring_parser_unavailable
def test_add_method_required_argument_in_subcommand_parse_args_help(parser, subparser):
    subparser.description = "Sample extra function:"
    subparser.add_method_arguments(TrainerLike, "foo", skip={"model"})
    parser.add_subcommands().add_subcommand("foo", subparser)

    help_str = get_parse_args_stdout(parser, ["foo", "--help"])
    assert "The x (required, type: int)" in help_str
    assert "The y (type: float, default: 1.0)" in help_str


# add_function_arguments tests


def test_add_function_failure_not_callable(parser):
    with pytest.raises(ValueError) as ctx:
        parser.add_function_arguments("not callable")
    ctx.match('Expected "function" argument to be a callable')


def func(a1="1", a2: float = 2.0, a3: bool = False, a4=None):
    """func short description

    Args:
        a1: a1 description
        a2: a2 description
        a4: a4 description
    """
    return a1


def test_add_function_arguments(parser):
    parser.add_function_arguments(func)

    assert "func" in parser.groups

    for key in ["a1", "a2", "a3", "a4"]:
        assert find_action(parser, key) is not None, f"{key} should be in parser but is not"

    cfg = parser.parse_args(["--a1=x"]).clone(with_meta=False).as_dict()
    assert cfg == {"a1": "x", "a2": 2.0, "a3": False, "a4": None}
    assert func(**cfg) == "x"

    if docstring_parser_support:
        assert parser.groups["func"].title == "func short description"
        for key in ["a1", "a2", "a4"]:
            assert find_action(parser, key).help == f"{key} description"


def func_skip_params(a1="1", a2: float = 2.0, a3: bool = False, a4: int = 4):
    return a1  # pragma: no cover


def test_add_function_skip_names(parser):
    added_args = parser.add_function_arguments(func_skip_params, skip={"a2", "a4"})
    assert added_args == ["a1", "a3"]


def test_add_function_skip_positional_and_name(parser):
    added_args = parser.add_function_arguments(func_skip_params, skip={1, "a3"})
    assert added_args == ["a2", "a4"]


def test_add_function_skip_positionals_invalid(parser):
    with pytest.raises(ValueError) as ctx:
        parser.add_function_arguments(func_skip_params, skip={1, 2})
    ctx.match("Unexpected number of positionals to skip")


def func_unsupported_type(a1: None):
    return a1  # pragma: no cover


def test_add_function_unsupported_type(parser):
    # not a supported type, so added without validation
    assert parser.add_function_arguments(func_unsupported_type) == ["a1"]
    help_str = get_parser_help(parser, strip=True)
    # shown as null or None, depending on whether the annotation is postponed
    assert "--a1 A1 (required, type: Unvalidated<" in help_str


def func_implicit_optional(a1: int = None):  # type: ignore[assignment]
    return a1  # pragma: no cover


def test_add_function_implicit_optional(parser, logger):
    parser.logger = logger
    with capture_logs(logger) as logs:
        parser.add_function_arguments(func_implicit_optional)
        assert parser.parse_args(["--a1=null"]).a1 is None
    if sys.version_info >= (3, 11):  # in python<3.11 get_type_hints already makes the type optional
        assert f'"a1" from "{__name__}.func_implicit_optional" has None as default, so its type is ' in logs.getvalue()
        assert f"changed to {type_to_str(Optional[int])}." in logs.getvalue()


def func_type_as_string(a2: "int"):
    return a2  # pragma: no cover


def test_add_function_fail_untyped_true_str_type(parser):
    added_args = parser.add_function_arguments(func_type_as_string, fail_untyped=True)
    assert added_args == ["a2"]


def func_untyped_params(a1, a2=None):
    return a1  # pragma: no cover


def test_add_function_fail_untyped_true_untyped_params(parser):
    with pytest.raises(ValueError) as ctx:
        parser.add_function_arguments(func_untyped_params, fail_untyped=True)
    ctx.match("With fail_untyped=True, all mandatory parameters must have a supported type")
    ctx.match("Parameter 'a1' from .* does not specify a type")


def test_add_function_fail_untyped_false(parser, logger):
    parser.logger = logger
    with capture_logs(logger) as logs:
        added_args = parser.add_function_arguments(func_untyped_params, fail_untyped=False)
        assert Namespace(a1="x", a2=None) == parser.parse_args(["--a1=x"])
        help_str = get_parser_help(parser)
        with pytest.raises(ArgumentError, match="the following arguments are required: a1"):
            parser.parse_args([])
    assert added_args == ["a1", "a2"]
    assert f"--a1 A1     (required, type: {type_to_str(Untyped)})" in help_str
    assert f"--a2 A2     (type: {type_to_str(Union[NoneType, Untyped])}, default: null)" in help_str
    assert f'"a2" from "{__name__}.func_untyped_params" does not have a type annotation. Added as ' in logs.getvalue()
    assert f"{type_to_str(Union[NoneType, Untyped])}, thus any value is accepted" in logs.getvalue()


def func_untyped_optional(a1: int, a2=None):
    return a1  # pragma: no cover


def test_add_function_fail_untyped_true_untyped_optional(parser):
    added_args = parser.add_function_arguments(func_untyped_optional, fail_untyped=True)
    assert added_args == ["a1", "a2"]
    assert parser.parse_args(["--a1=123"]) == Namespace(a1=123, a2=None)
    with pytest.raises(ArgumentError, match="Expected type: int. Got value: x"):
        parser.parse_args(["--a1=x"])


def func_untyped_default(a1: str, a2=3):
    return a1  # pragma: no cover


@pytest.mark.parametrize("fail_untyped", [True, False])
def test_add_function_untyped_default_type_from_default(parser, logger, fail_untyped):
    parser.logger = logger
    with capture_logs(logger) as logs:
        added_args = parser.add_function_arguments(func_untyped_default, fail_untyped=fail_untyped)
        help_str = get_parser_help(parser)
        assert parser.parse_args(["--a1=x", "--a2=4"]).a2 == 4
        assert parser.parse_args(["--a1=x", "--a2=y"]).a2 == "y"
    assert added_args == ["a1", "a2"]
    assert f"--a2 A2     (type: {type_to_str(Union[int, Untyped])}, default: 3)" in help_str
    assert f'"a2" from "{__name__}.func_untyped_default" does not have a type annotation. Added as ' in logs.getvalue()
    assert f"{type_to_str(Union[int, Untyped])}, thus any value is accepted" in logs.getvalue()


def test_add_function_fail_untyped_all(parser):
    with pytest.raises(ValueError) as ctx:
        parser.add_function_arguments(func_untyped_default, fail_untyped="all")
    ctx.match("With fail_untyped='all', all parameters must have a supported type")
    ctx.match("Parameter 'a2' from .* does not specify a type")


def test_add_function_fail_untyped_all_typed(parser):
    added_args = parser.add_function_arguments(func_type_as_string, fail_untyped="all")
    assert added_args == ["a2"]


def test_add_function_fail_untyped_unexpected_value(parser):
    with pytest.raises(ValueError) as ctx:
        parser.add_function_arguments(func_untyped_default, fail_untyped="none")
    ctx.match("Expected 'fail_untyped' to be True, False or 'all', got: 'none'")


def test_add_function_group_config(parser, tmp_cwd):
    parser.add_function_arguments(func, "func")

    cfg_path = Path("config.yaml")
    cfg_path.write_text(json_or_yaml_dump({"a1": "one", "a3": True}))

    cfg = parser.parse_args([f"--func={cfg_path}"]).clone(with_meta=False)
    assert cfg.func == Namespace(a1="one", a2=2.0, a3=True, a4=None)

    cfg = parser.parse_args(['--func={"a1": "ONE"}']).clone(with_meta=False)
    assert cfg.func == Namespace(a1="ONE", a2=2.0, a3=False, a4=None)

    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(['--func="""'])
    ctx.match("Unable to load config")


def test_add_function_group_config_within_config(parser, tmp_cwd):
    parser.add_argument("--cfg", action="config")
    parser.add_function_arguments(func, "func")

    cfg_path = Path("subdir", "config.yaml")
    subcfg_path = Path("subsubdir", "func_config.yaml")
    Path("subdir", "subsubdir").mkdir(parents=True)
    cfg_path.write_text(json_or_yaml_dump({"func": str(subcfg_path)}))
    (cfg_path.parent / subcfg_path).write_text(json_or_yaml_dump({"a1": "one", "a3": True}))

    cfg = parser.parse_args([f"--cfg={cfg_path}"])
    assert str(cfg.func.__path__) == str(subcfg_path)
    assert cfg.func.clone(with_meta=False) == Namespace(a1="one", a2=2.0, a3=True, a4=None)


def func_param_conflict(p1: int, cfg: dict):
    pass  # pragma: no cover


def test_add_function_param_conflict(parser):
    parser.add_argument("--cfg", action="config")
    with pytest.raises(ValueError) as ctx:
        parser.add_function_arguments(func_param_conflict)
    ctx.match("Unable to add parameter 'cfg' from")


def func_positional_and_keyword_only(a: int, /, b: int, *, c: int, d: int = 1):
    pass  # pragma: no cover


def test_add_function_positional_and_keyword_only_parameters(parser):
    parser.add_function_arguments(func_positional_and_keyword_only, as_positional=True)

    # Test that we can parse with both parameters
    cfg = parser.parse_args(["1", "2", "--c=3", "--d=4"])
    assert cfg == Namespace(a=1, b=2, c=3, d=4)
    with pytest.raises(ArgumentError, match="unrecognized arguments: --b=2"):
        parser.parse_args(["1", "--b=2", "--c=3", "--d=4"])
    with pytest.raises(ArgumentError, match="the following arguments are required: c"):
        parser.parse_args(["1", "2", "--d=4"])


# positional-only and var-positional parameters tests


class ClassPositionalOnly:
    def __init__(self, a: int, /, b: int = 2):
        self.a = a
        self.b = b


def test_add_class_positional_only_instantiate(parser):
    parser.add_class_arguments(ClassPositionalOnly, "cls")
    cfg = parser.parse_args(["--cls.a=1"])
    init = parser.instantiate(cfg)
    assert isinstance(init.cls, ClassPositionalOnly)
    assert (init.cls.a, init.cls.b) == (1, 2)
    with pytest.raises(ArgumentError, match="the following arguments are required: cls.a"):
        parser.parse_args([])


def func_positional_only_default(a: int = 1, /, b: int = 2):
    return a, b


def test_add_function_positional_only_default_not_required(parser):
    parser.add_function_arguments(func_positional_only_default, "fn")
    cfg = parser.parse_args([])
    assert cfg.fn == Namespace(a=1, b=2)
    assert parser.instantiate(cfg).fn() == (1, 2)
    cfg = parser.parse_args(["--fn.a=3"])
    assert parser.instantiate(cfg).fn() == (3, 2)


def test_add_function_positional_only_default_as_positional(parser):
    parser.add_function_arguments(func_positional_only_default, as_positional=True)
    assert parser.parse_args([]) == Namespace(a=1, b=2)
    assert parser.parse_args(["--a=3"]) == Namespace(a=3, b=2)


class ClassVarPositional:
    def __init__(self, a: int, *args: int, b: int = 0):
        """
        Args:
            a: a description
            args: args description
        """
        self.a = a
        self.args = args
        self.b = b


def test_add_class_var_positional(parser):
    added_args = parser.add_class_arguments(ClassVarPositional, "cls")
    assert added_args == ["cls.a", "cls.args", "cls.b"]
    assert parser.get_defaults().cls == Namespace(a=None, args=[], b=0)
    assert find_action(parser, "cls.args")._typehint == list[int]

    cfg = parser.parse_args(["--cls.a=1", "--cls.args=[2, 3]", "--cls.b=4"])
    assert cfg.cls == Namespace(a=1, args=[2, 3], b=4)
    init = parser.instantiate(cfg)
    assert (init.cls.a, init.cls.args, init.cls.b) == (1, (2, 3), 4)

    cfg = parser.parse_args(["--cls.a=1", "--cls.args+=5", "--cls.args+=6"])
    assert cfg.cls.args == [5, 6]

    with pytest.raises(ArgumentError, match='Parser key "cls.args"'):
        parser.parse_args(["--cls.a=1", "--cls.args=[x]"])

    init = parser.instantiate(parser.parse_args(["--cls.a=1"]))
    assert (init.cls.a, init.cls.args, init.cls.b) == (1, (), 0)


@skip_if_docstring_parser_unavailable
def test_add_class_var_positional_help(parser):
    parser.add_class_arguments(ClassVarPositional, "cls")
    help_str = get_parser_help(parser)
    assert "--cls.args [ITEM,...]" in help_str
    assert "args description (type: list[int], default: [])" in help_str


def test_add_class_var_positional_skip(parser):
    added_args = parser.add_class_arguments(ClassVarPositional, "cls", skip={"args"})
    assert added_args == ["cls.a", "cls.b"]
    init = parser.instantiate(parser.parse_args(["--cls.a=1"]))
    assert init.cls.args == ()


class ClassPositionalDefaultThenVarPositional:
    def __init__(self, a: int = 1, *args: int):
        self.a = a
        self.args = args


def test_var_positional_skipped_preceding_positional_uses_default(parser):
    parser.add_class_arguments(ClassPositionalDefaultThenVarPositional, "cls", skip={"a"})
    init = parser.instantiate(parser.parse_args(["--cls.args=[2, 3]"]))
    assert (init.cls.a, init.cls.args) == (1, (2, 3))


def test_var_positional_skipped_preceding_required_positional(parser):
    parser.add_class_arguments(ClassVarPositional, "cls", skip={"a"})
    cfg = parser.parse_args(["--cls.args=[2, 3]"])
    with pytest.raises(ValueError, match='requires a value for parameter "a", since it precedes "args"'):
        parser.instantiate(cfg)


def func_var_positional_untyped(*args, k: int = 0):
    return args, k


def test_add_function_var_positional_untyped(parser):
    parser.add_function_arguments(func_var_positional_untyped, "fn")
    assert find_action(parser, "fn.args")._typehint == list[Untyped]
    cfg = parser.parse_args(['--fn.args=[1, "x", 2.5]'])
    assert cfg.fn.args == [1, "x", 2.5]
    init = parser.instantiate(cfg)
    assert init.fn() == ((1, "x", 2.5), 0)


def test_add_function_var_positional_untyped_fail_untyped_all(parser):
    with pytest.raises(ValueError, match="Parameter 'args' from .* does not specify a type"):
        parser.add_function_arguments(func_var_positional_untyped, "fn", fail_untyped="all")


def func_var_positional_underscore(*_rest: Any, k: int = 0):
    return _rest, k  # pragma: no cover


def test_add_function_var_positional_underscore_skipped(parser, logger):
    parser.logger = logger
    with capture_logs(logger) as logs:
        added_args = parser.add_function_arguments(func_var_positional_underscore, "fn")
    assert added_args == ["fn.k"]
    assert 'Skipping parameter "_rest"' in logs.getvalue()


def func_positional_only_and_var_positional(a: int, /, b: str, *rest: float, c: bool = False):
    return a, b, rest, c


def test_add_function_positional_only_and_var_positional(parser):
    parser.add_function_arguments(func_positional_only_and_var_positional, "fn")
    cfg = parser.parse_args(["--fn.a=1", "--fn.b=x", "--fn.rest=[0.5]"])
    assert cfg.fn == Namespace(a=1, b="x", rest=[0.5], c=False)
    init = parser.instantiate(cfg)
    assert init.fn() == (1, "x", (0.5,), False)
    cfg = parser.parse_args(["--fn.a=1", "--fn.b=x"])
    assert parser.instantiate(cfg).fn() == (1, "x", (), False)


def test_add_function_skip_positional_var_positional_empty(parser):
    parser.add_function_arguments(func_positional_only_and_var_positional, "fn", skip={1})
    init = parser.instantiate(parser.parse_args(["--fn.b=x"]))
    assert isinstance(init.fn, functools.partial)
    assert init.fn(3) == (3, "x", (), False)


@pytest.mark.skipif(sys.version_info < (3, 14), reason="functools.Placeholder introduced in python 3.14")
def test_add_function_skip_positional_var_positional_placeholder(parser):
    parser.add_function_arguments(func_positional_only_and_var_positional, "fn", skip={1})
    cfg = parser.parse_args(["--fn.b=x", "--fn.rest=[0.5, 1.5]", "--fn.c=true"])
    init = parser.instantiate(cfg)
    assert isinstance(init.fn, functools.partial)
    assert init.fn.args == (functools.Placeholder, "x", 0.5, 1.5)
    assert init.fn(3) == (3, "x", (0.5, 1.5), True)
    assert init.fn(3, 2.5) == (3, "x", (0.5, 1.5, 2.5), True)
    assert init.fn(3, c=False) == (3, "x", (0.5, 1.5), False)
    assert pickle.loads(pickle.dumps(init.fn))(4) == (4, "x", (0.5, 1.5), True)
    with pytest.raises(TypeError, match="missing positional arguments"):
        init.fn()


@pytest.mark.skipif(sys.version_info >= (3, 14), reason="functools.Placeholder introduced in python 3.14")
def test_add_function_skip_positional_var_positional_before_python_3_14(parser):
    parser.add_function_arguments(func_positional_only_and_var_positional, "fn", skip={1})
    cfg = parser.parse_args(["--fn.b=x", "--fn.rest=[0.5, 1.5]"])
    with pytest.raises(ValueError, match="only supported in Python 3.14 or later"):
        parser.instantiate(cfg)


# instantiate of function and method groups tests


def test_add_function_instantiate_partial(parser):
    parser.add_function_arguments(func, "fn")
    cfg = parser.parse_args(["--fn.a1=x"])
    init = parser.instantiate(cfg)
    assert isinstance(init.fn, functools.partial)
    assert init.fn.func is func
    assert init.fn.keywords == {"a1": "x", "a2": 2.0, "a3": False, "a4": None}
    assert init.fn() == "x"
    assert pickle.loads(pickle.dumps(init.fn))() == "x"
    assert cfg.fn == Namespace(a1="x", a2=2.0, a3=False, a4=None)


def test_add_function_instantiate_false(parser):
    parser.add_function_arguments(func, "fn", instantiate=False)
    cfg = parser.parse_args(["--fn.a1=x"])
    assert parser.instantiate(cfg) == cfg


def test_add_function_instantiate_groups_false(parser):
    parser.add_function_arguments(func, "fn")
    cfg = parser.parse_args(["--fn.a1=x"])
    assert parser.instantiate(cfg, instantiate_groups=False) == cfg


def test_add_function_without_nested_key_not_bound(parser):
    parser.add_function_arguments(func)
    cfg = parser.parse_args(["--a1=x"])
    assert parser.instantiate(cfg) == cfg


def test_add_function_callable_instance_instantiate(parser):
    instance = Class1(c1_a1="-")
    parser.add_function_arguments(instance, "fn")
    init = parser.instantiate(parser.parse_args([]))
    assert init.fn.func is instance
    assert init.fn() == "-"


class WithMethodKinds:
    def __init__(self, p: int = 0):
        self.p = p

    def normal_method(self, a: int, /, *rest: int, k: str = "-"):
        return self.p, a, rest, k

    @staticmethod
    def static_method(a: int, *rest: int):
        return a, rest

    @classmethod
    def class_method(cls, a: int):
        return cls, a


class SubWithMethodKinds(WithMethodKinds):
    def normal_method(self, a: int, /, *rest: int, k: str = "-"):
        return "sub", a, rest, k


def test_add_method_instantiate_normal_method(parser):
    parser.add_method_arguments(WithMethodKinds, "normal_method", "m")
    cfg = parser.parse_args(["--m.a=1", "--m.rest=[2, 3]"])
    init = parser.instantiate(cfg)
    assert isinstance(init.m, operator.methodcaller)
    assert init.m(WithMethodKinds(p=5)) == (5, 1, (2, 3), "-")
    assert init.m(SubWithMethodKinds()) == ("sub", 1, (2, 3), "-")
    assert pickle.loads(pickle.dumps(init.m))(WithMethodKinds()) == (0, 1, (2, 3), "-")


def test_add_method_instantiate_static_and_class_methods(parser):
    parser.add_method_arguments(WithMethodKinds, "static_method", "s")
    parser.add_method_arguments(SubWithMethodKinds, "class_method", "c")
    init = parser.instantiate(parser.parse_args(["--s.a=1", "--s.rest=[2]", "--c.a=3"]))
    assert isinstance(init.s, functools.partial)
    assert init.s() == (1, (2,))
    assert isinstance(init.c, functools.partial)
    assert init.c() == (SubWithMethodKinds, 3)


def test_add_method_instantiate_skip_positionals(parser):
    with pytest.raises(ValueError, match="Skipping positionals of a method that is called with an instance"):
        parser.add_method_arguments(WithMethodKinds, "normal_method", "m", skip={1})
    parser.add_method_arguments(WithMethodKinds, "normal_method", "m", skip={1}, instantiate=False)
    cfg = parser.parse_args(["--m.k=x"])
    assert parser.instantiate(cfg) == cfg


# sentinel defaults tests


class UnsetType:
    pass


UNSET = UnsetType()


class WithSentinelDefault:
    def __init__(self, a: int | UnsetType = UNSET):
        pass


def test_sentinel_default_help_shows_import_path(parser):
    parser.add_class_arguments(WithSentinelDefault, "c")
    assert f"default: {__name__}.UNSET," in get_parser_help(parser)


class SlotsUnsetType:
    __slots__ = ()  # no support for weak references


SLOTS_UNSET = SlotsUnsetType()


def function_sentinel_without_weakref(a: int | SlotsUnsetType = SLOTS_UNSET):
    pass  # pragma: no cover


def test_sentinel_default_without_weakref_support(parser):
    parser.add_function_arguments(function_sentinel_without_weakref, "f")
    assert f"default: {__name__}.SLOTS_UNSET," in get_parser_help(parser)


FIVE = 5


def test_builtin_value_import_path_not_remembered(parser):
    parser.add_argument("--c", type=Callable)
    parser.add_argument("--n", type=int, default=5)
    with pytest.raises(ArgumentError):
        parser.parse_args([f"--c={__name__}.FIVE"])  # the imported 5 is the same object as the default
    assert "default: 5)" in get_parser_help(parser)


OTHER_MODULE_UNSET = OtherModuleUnsetType()


def function_sentinel_from_other_module(a: int | OtherModuleUnsetType = OTHER_MODULE_UNSET):
    pass  # pragma: no cover


def test_sentinel_default_of_class_from_other_module(parser):
    parser.add_function_arguments(function_sentinel_from_other_module, "f")
    import_path = f"{__name__}.OTHER_MODULE_UNSET"
    assert f"default: {import_path}," in get_parser_help(parser)
    cfg = parser.parse_args([])
    assert json_or_yaml_load(parser.dump(cfg)) == {"f": {"a": import_path}}
    cfg = parser.parse_args([f"--f.a={import_path}"])
    assert cfg.f.a is OTHER_MODULE_UNSET
