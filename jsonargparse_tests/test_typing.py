from __future__ import annotations

import inspect
import os
import pickle
import random
import re
import sys
import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from fractions import Fraction
from random import Random
from typing import List, Mapping, Optional, TypeVar, Union
from unittest.mock import patch

import pytest

from jsonargparse import ArgumentError, Namespace, set_parsing_settings
from jsonargparse._common import get_settings_logger
from jsonargparse._optionals import docstring_parser_support
from jsonargparse._util import get_import_path
from jsonargparse.typing import (
    ClosedUnitInterval,
    Email,
    NonNegativeFloat,
    NonNegativeInt,
    NotEmptyStr,
    OpenUnitInterval,
    PositiveFloat,
    PositiveInt,
    SecretStr,
    _LazyInitBaseClass,
    class_from_function,
    extend_base_type,
    get_registered_type,
    lazy_instance,
    register_type,
    register_type_on_first_use,
    registered_type_handlers,
    registered_types,
    registration_pending,
    restricted_number_type,
    restricted_string_type,
)
from jsonargparse_tests.conftest import capture_logs, get_parser_help, json_or_yaml_load, skip_if_no_pyyaml

if sys.version_info >= (3, 12):
    from typing import TypeAliasType

KeyType = TypeVar("KeyType")
ValType = TypeVar("ValType")


def test_public_api():
    import jsonargparse.typing

    names = {
        n
        for n, v in vars(jsonargparse.typing).items()
        if n[0] != "_"
        and getattr(v, "__module__", "").split(".")[0] not in {"jsonargparse", "typing", "collections", "re"}
        and (inspect.isclass(v) or inspect.isfunction(v))
    }
    assert set() == names - set(jsonargparse.typing.__all__)


# restricted number tests


def test_positive_int():
    assert PositiveInt(1) == 1
    assert PositiveInt("2") == 2
    with pytest.raises(ValueError, match="0 does not conform to restriction v>0"):
        PositiveInt(0)
    with pytest.raises(ValueError, match="-3 does not conform to restriction v>0"):
        PositiveInt("-3")
    with pytest.raises(ValueError, match=r"invalid literal for int\(\) with base 0: '4\.0'"):
        PositiveInt("4.0")
    with pytest.raises(ValueError, match=r"5\.6 not an integer"):
        PositiveInt(5.6)


def test_restricted_int_base_from_prefix():
    assert PositiveInt("0o755") == 493
    assert PositiveInt("0x1F") == 31
    for value in ["0755", "08"]:
        with pytest.raises(ValueError, match=f"invalid literal for int\\(\\) with base 0: '{value}'"):
            PositiveInt(value)


def test_non_negative_int():
    assert NonNegativeInt(0) == 0
    assert NonNegativeInt("1") == 1
    with pytest.raises(ValueError, match="-1 does not conform to restriction v>=0"):
        NonNegativeInt(-1)
    with pytest.raises(ValueError, match="-2 does not conform to restriction v>=0"):
        NonNegativeInt("-2")
    with pytest.raises(ValueError, match=r"invalid literal for int\(\) with base 0: '3\.0'"):
        NonNegativeInt("3.0")
    with pytest.raises(ValueError, match=r"4\.5 not an integer"):
        NonNegativeInt(4.5)


def test_positive_float():
    assert PositiveFloat(0.1) == 0.1
    assert PositiveFloat("0.2") == 0.2
    assert PositiveFloat(3) == 3.0
    with pytest.raises(ValueError, match="0 does not conform to restriction v>0"):
        PositiveFloat(0)
    with pytest.raises(ValueError, match=r"-0\.4 does not conform to restriction v>0"):
        PositiveFloat("-0.4")


def test_non_negative_float():
    assert NonNegativeFloat(0.0) == 0.0
    assert NonNegativeFloat("0.1") == 0.1
    assert NonNegativeFloat(2) == 2.0
    with pytest.raises(ValueError, match=r"-0\.1 does not conform to restriction v>=0"):
        NonNegativeFloat(-0.1)
    with pytest.raises(ValueError, match="-2 does not conform to restriction v>=0"):
        NonNegativeFloat("-2")


def test_closed_unit_interval():
    assert ClosedUnitInterval(0.0) == 0.0
    assert ClosedUnitInterval("1") == 1.0
    assert ClosedUnitInterval(0.5) == 0.5
    with pytest.raises(ValueError, match=r"-0\.1 does not conform to restriction v>=0 and v<=1"):
        ClosedUnitInterval(-0.1)
    with pytest.raises(ValueError, match=r"1\.1 does not conform to restriction v>=0 and v<=1"):
        ClosedUnitInterval("1.1")


def test_open_unit_interval():
    assert OpenUnitInterval(0.1) == 0.1
    assert OpenUnitInterval("0.9") == 0.9
    assert OpenUnitInterval(0.5) == 0.5
    with pytest.raises(ValueError, match="0 does not conform to restriction v>0 and v<1"):
        OpenUnitInterval(0)
    with pytest.raises(ValueError, match=r"1\.0 does not conform to restriction v>0 and v<1"):
        OpenUnitInterval("1.0")


def test_restricted_number_invalid_type():
    with pytest.raises(ValueError, match=r"Expected base_type to be one of \{int, float\}"):
        restricted_number_type("Invalid", str, ("<", 0))
    with pytest.raises(ValueError, match="Expected join to be one of"):
        restricted_number_type("Invalid", int, ("<", 0), join="xor")
    with pytest.raises(ValueError, match="Expected restrictions to be a list of tuples"):
        restricted_number_type("Invalid", int, ["<", 0])


def test_restricted_number_already_registered():
    NewClosedUnitInterval = restricted_number_type("ClosedUnitInterval", float, [("<=", 1), (">=", 0)])
    assert ClosedUnitInterval is NewClosedUnitInterval
    with pytest.raises(ValueError):
        restricted_number_type("NewName", float, [("<=", 1), (">=", 0)])


def test_restricted_number_name_from_restrictions():
    NumberType = restricted_number_type(None, float, [(">=", 0.5), ("<", 2)], join="and")
    assert NumberType.__name__ == "float_ge05_and_lt2"
    assert NumberType(1) == 1.0
    with pytest.raises(ValueError, match=r"0\.4 does not conform to restriction v>=0\.5 and v<2"):
        NumberType(0.4)


def test_restricted_number_not_equal_operator():
    NotTwoOrThree = restricted_number_type("NotTwoOrThree", float, [("!=", 2), ("!=", 3)])
    assert NotTwoOrThree(1) == 1.0
    with pytest.raises(ValueError, match="2 does not conform to restriction v!=2 and v!=3"):
        NotTwoOrThree(2)
    with pytest.raises(ValueError, match="3 does not conform to restriction v!=2 and v!=3"):
        NotTwoOrThree("3")


def test_restricted_number_operator_join():
    PositiveOrMinusOne = restricted_number_type("PositiveOrMinusOne", float, [(">", 0), ("==", -1)], join="or")
    assert PositiveOrMinusOne(1) == 1.0
    assert PositiveOrMinusOne("-1.0") == -1.0
    with pytest.raises(ValueError, match=r"-0\.5 does not conform to restriction v>0 or v==-1"):
        PositiveOrMinusOne(-0.5)
    with pytest.raises(ValueError, match="-2 does not conform to restriction v>0 or v==-1"):
        PositiveOrMinusOne("-2")


def test_non_negative_float_add_argument(parser):
    parser.add_argument("--le0", type=NonNegativeFloat)
    assert parser.parse_args(["--le0", "0"]).le0 == 0.0
    assert parser.parse_args(["--le0", "5.6"]).le0 == 5.6
    with pytest.raises(ArgumentError, match=r"NonNegativeFloat: -2\.1 does not conform to restriction v>=0"):
        parser.parse_args(["--le0", "-2.1"])


def test_restricted_number_add_argument_optional(parser):
    limit_val = random.randint(100, 10000)
    larger_than = restricted_number_type(f"larger_than_{limit_val}", int, (">", limit_val))
    parser.add_argument("--val", type=larger_than, default=limit_val + 1, help="Help")

    assert limit_val + 1 == parser.parse_args([f"--val={limit_val + 1}"]).val
    with pytest.raises(ArgumentError, match=f"{limit_val - 1} does not conform to restriction v>{limit_val}"):
        parser.parse_args([f"--val={limit_val - 1}"])

    help_str = get_parser_help(parser)
    assert f"Help (type: larger_than_{limit_val}, default: {limit_val + 1})" in help_str


def test_restricted_number_add_argument_optional_nargs_plus(parser):
    TenToTwenty = restricted_number_type("TenToTwenty", int, [(">=", 10), ("<=", 20)])
    parser.add_argument("--f10t20", type=TenToTwenty, nargs="+")
    assert parser.parse_args(["--f10t20", "11", "14", "16"]).f10t20 == [11, 14, 16]
    with pytest.raises(ArgumentError, match="Not of type TenToTwenty: 9 does not conform to restriction"):
        parser.parse_args(["--f10t20", "9"])
    with pytest.raises(ArgumentError, match="Not of type TenToTwenty: 21 does not conform to restriction"):
        parser.parse_args(["--f10t20", "21"])
    with pytest.raises(ArgumentError, match=r"TenToTwenty: invalid literal for int\(\) with base 0: '10\.5'"):
        parser.parse_args(["--f10t20", "10.5"])


def test_restricted_number_positional_nargs_questionmark(parser):
    parser.add_argument("p1")
    parser.add_argument("p2", nargs="?", type=OpenUnitInterval)
    assert parser.parse_args(["a"]).p2 is None
    assert parser.parse_args(["a", "0.5"]).p2 == 0.5
    with pytest.raises(ArgumentError, match="Not of type OpenUnitInterval: could not convert string to float: 'b'"):
        parser.parse_args(["a", "b"])


def test_restricted_number_optional_union(parser):
    parser.add_argument("--num", type=Optional[Union[PositiveInt, OpenUnitInterval]])
    assert parser.parse_args(["--num", "0.1"]).num == 0.1
    assert parser.parse_args(["--num", "0.9"]).num == 0.9
    assert parser.parse_args(["--num", "1"]).num == 1
    assert parser.parse_args(["--num", "12"]).num == 12
    assert parser.parse_args(["--num=null"]).num is None
    with pytest.raises(ArgumentError, match=r"PositiveInt.*OpenUnitInterval.*Got value: 0\.0"):
        parser.parse_args(["--num", "0.0"])
    with pytest.raises(ArgumentError, match=r"PositiveInt.*OpenUnitInterval.*Got value: 4\.5"):
        parser.parse_args(["--num", "4.5"])


def test_restricted_number_dump(parser):
    parser.add_argument("--float", type=PositiveFloat)
    assert json_or_yaml_load(parser.dump(parser.parse_args(["--float", "1.1"]))) == {"float": 1.1}


def test_type_function_parse(parser):
    def gt0_or_off(x):
        return x if x == "off" else PositiveInt(x)

    parser.add_argument("--gt0_or_off", type=gt0_or_off)
    parser.add_argument("--multi_gt0_or_off", type=gt0_or_off, nargs="+")

    assert parser.parse_args(["--gt0_or_off", "1"]).gt0_or_off == 1
    assert parser.parse_args(["--gt0_or_off", "off"]).gt0_or_off == "off"
    with pytest.raises(ArgumentError, match="invalid gt0_or_off value: '0'"):
        parser.parse_args(["--gt0_or_off", "0"])
    with pytest.raises(ArgumentError, match="invalid gt0_or_off value: 'on'"):
        parser.parse_args(["--gt0_or_off", "on"])

    assert parser.parse_args(["--multi_gt0_or_off", "1", "off"]).multi_gt0_or_off == [1, "off"]
    with pytest.raises(ArgumentError, match="argument --multi_gt0_or_off: invalid gt0_or_off value: '0'"):
        parser.parse_args(["--multi_gt0_or_off", "1", "0"])
    with pytest.raises(ArgumentError, match='Parser key "multi_gt0_or_off": 0 does not conform to restriction v>0'):
        parser.parse_object({"multi_gt0_or_off": [1, 0]})


def test_extend_base_type(parser):
    def is_even(t, v):
        if int(v) % 2 != 0:
            raise ValueError(f"{v} is not even")

    EvenInt = extend_base_type("EvenInt", int, is_even)
    parser.add_argument("--even_int", type=EvenInt)
    assert parser.parse_args(["--even_int=2"]).even_int == 2
    with pytest.raises(ArgumentError, match="Not of type EvenInt: 3 is not even"):
        parser.parse_args(["--even_int=3"])


# restricted string tests


def test_email():
    assert Email("name@eg.org") == "name@eg.org"
    with pytest.raises(ValueError, match="^ does not match regular expression"):
        Email("")
    with pytest.raises(ValueError, match=r"^name @ eg\.org does not match regular expression"):
        Email("name @ eg.org")
    with pytest.raises(ValueError, match=r"^name_at_eg\.org does not match regular expression"):
        Email("name_at_eg.org")


def test_optional_email_parse(parser):
    parser.add_argument("--email", type=Optional[Email])
    assert parser.parse_args(["--email", "a@b.c"]).email == "a@b.c"
    assert parser.parse_args(["--email=null"]).email is None
    with pytest.raises(ArgumentError, match="Not of type Email: does not match regular expression"):
        parser.parse_args(["--email", "abc"])


def test_non_empty_string():
    assert NotEmptyStr(" value ") == " value "
    with pytest.raises(ValueError, match="^ does not match regular expression"):
        NotEmptyStr("")
    with pytest.raises(ValueError, match="^  does not match regular expression"):
        NotEmptyStr(" ")


def test_restricted_string_already_registered():
    NewEmail = restricted_string_type("Email", r"^[^@ ]+@[^@ ]+\.[^@ ]+$")
    assert Email is NewEmail
    with pytest.raises(ValueError, match="Same type already registered with a different name: Email"):
        restricted_string_type("NewName", r"^[^@ ]+@[^@ ]+\.[^@ ]+$")


def test_restricted_string_parse(parser):
    FourDigits = restricted_string_type("FourDigits", "^[0-9]{4}$")
    parser.add_argument("--op", type=FourDigits)
    assert parser.parse_args(["--op", "1234"]).op == "1234"
    with pytest.raises(ArgumentError, match="Not of type FourDigits: 123 does not match regular expression"):
        parser.parse_args(["--op", "123"])
    with pytest.raises(ArgumentError, match="Not of type FourDigits: 12345 does not match regular expression"):
        parser.parse_args(["--op", "12345"])
    with pytest.raises(ArgumentError, match="Not of type FourDigits: abcd does not match regular expression"):
        parser.parse_args(["--op", "abcd"])


def test_restricted_string_dump(parser):
    ThreeChars = restricted_string_type("ThreeChars", "^[A-Z]{3}$")
    parser.add_argument("--op", type=ThreeChars)
    assert json_or_yaml_load(parser.dump(parser.parse_args(["--op", "ABC"]))) == {"op": "ABC"}


# other types


@pytest.mark.parametrize(
    ["delta_in", "delta_out"],
    [
        ("1:2:3", "1:02:03"),
        ("0:05:30", "0:05:30"),
        ("3 days, 2:0:0", "3 days, 2:00:00"),
        ("345:0:0", "14 days, 9:00:00"),
    ],
)
def test_timedelta_deserializer(delta_in, delta_out):
    delta = get_registered_type(timedelta).deserializer(delta_in)
    assert isinstance(delta, timedelta)
    assert str(delta) == delta_out


@pytest.mark.parametrize("delta_in", ["not delta", 1234])
def test_timedelta_deserializer_failure(delta_in):
    deserializer = get_registered_type(timedelta).deserializer
    with pytest.raises(ValueError):
        deserializer(delta_in)


@pytest.mark.parametrize("delta_in", ["1:2:3 trailing", "1 day, 2:03:04 trailing"])
def test_timedelta_rejects_trailing_text(parser, delta_in):
    parser.add_argument("--delta", type=timedelta)
    with pytest.raises(ArgumentError, match="--delta"):
        parser.parse_args([f"--delta={delta_in}"])


bytes_parametrize = (
    ["serialized", "deserialized"],
    [
        ("", b""),
        ("iVBORw0KGgo=", b"\x89PNG\r\n\x1a\n"),
        ("AAAAB3NzaC1yc2E=", b"\x00\x00\x00\x07ssh-rsa"),
    ],
)


@pytest.mark.parametrize(*bytes_parametrize)
def test_bytes(serialized, deserialized):
    assert deserialized == get_registered_type(bytes).deserializer(serialized)
    assert serialized == get_registered_type(bytes).serializer(deserialized)


@pytest.mark.parametrize(*bytes_parametrize)
def test_bytearray(serialized, deserialized):
    deserialized = bytearray(deserialized)
    assert deserialized == get_registered_type(bytearray).deserializer(serialized)
    assert serialized == get_registered_type(bytearray).serializer(deserialized)


@pytest.mark.parametrize(
    ["serialized", "expected", "reserialized"],
    [
        ("range(5)", [0, 1, 2, 3, 4], "="),
        ("range(-2)", [], "="),
        ("range(2, 6)", [2, 3, 4, 5], "="),
        ("range(-6, -4)", [-6, -5], "="),
        ("range(1, 7, 2)", [1, 3, 5], "="),
        ("range(-1, -7, -2)", [-1, -3, -5], "="),
        ("range(0, 4)", [0, 1, 2, 3], "range(4)"),
        ("range(1, 3, 1)", [1, 2], "range(1, 3)"),
    ],
)
def test_range(serialized, expected, reserialized):
    deserialized = get_registered_type(range).deserializer(serialized)
    assert expected == list(deserialized)
    if reserialized == "=":
        reserialized = serialized
    assert reserialized == get_registered_type(range).serializer(deserialized)


def test_range_deserialize_failure():
    deserializer = get_registered_type(range).deserializer
    with pytest.raises(ValueError) as ex:
        deserializer("not a range")
    ex.match("Expected 'range")


# other tests


@pytest.mark.parametrize("class_type", registered_types.values())
def test_pickle_module_type(class_type):
    assert class_type == pickle.loads(pickle.dumps(class_type))


def test_module_name_clash():
    with pytest.raises(ValueError, match='Type name "Callable" clashes with name already defined'):
        restricted_string_type("Callable", "^clash$")


def test_register_non_bool_cast_type(parser):
    class Elems:
        def __init__(self, *elems):
            self.elems = list(elems)

        def __bool__(self):
            raise TypeError("bool not supported")

    with pytest.raises(TypeError, match="bool not supported"):
        not Elems(1, 2)
    register_type(Elems, lambda x: x.elems, lambda x: Elems(*x))

    parser.add_argument("--elems", type=Elems)
    cfg = parser.parse_args(["--elems=[1, 2, 3]"])
    assert isinstance(cfg.elems, Elems)
    assert cfg.elems.elems == [1, 2, 3]
    assert parser.dump(cfg, format="json_compact") == '{"elems":[1,2,3]}'


def test_register_type_datetime(parser, restore_registrations):
    def serializer(v):
        return v.strftime("%d/%m/%Y %H:%M")

    def deserializer(v):
        return datetime.strptime(v, "%d/%m/%Y %H:%M")

    register_type(datetime, serializer, deserializer)

    parser.add_argument("--datetime", type=datetime)
    cfg = parser.parse_args(["--datetime=03/09/2008 20:56"])
    assert cfg.datetime == datetime(2008, 9, 3, 20, 56)
    assert json_or_yaml_load(parser.dump(cfg)) == {"datetime": "03/09/2008 20:56"}

    register_type(datetime, serializer, deserializer)  # identical re-registering is okay


@pytest.fixture
def restore_registrations():
    handlers = registered_type_handlers.copy()
    pending = registration_pending.copy()
    yield
    registered_type_handlers.clear()
    registered_type_handlers.update(handlers)
    registration_pending.clear()
    registration_pending.update(pending)


class ReRegistered:
    def __init__(self, value):
        self.value = value


def test_register_type_replaces_previous(parser, restore_registrations):
    register_type(ReRegistered, lambda v: f"first:{v.value}", lambda v: ReRegistered(v.split(":")[-1]))
    register_type(ReRegistered, lambda v: f"second:{v.value}", lambda v: ReRegistered(v.upper()))

    parser.add_argument("--item", type=ReRegistered)
    cfg = parser.parse_args(["--item=abc"])
    assert cfg.item.value == "ABC"
    assert json_or_yaml_load(parser.dump(cfg)) == {"item": "second:ABC"}


def test_register_type_replace_fail_already_registered(restore_registrations):
    register_type(ReRegistered, lambda v: v.value)
    with pytest.raises(ValueError, match="already registered with different serializer"):
        register_type(ReRegistered, lambda v: str(v.value), fail_already_registered=True)
    assert get_registered_type(ReRegistered).module == __name__


def re_registered_serializer(value):
    return value.value  # pragma: no cover


@patch.dict(os.environ, {"JSONARGPARSE_DEBUG": "true"})
def test_register_type_replace_debug_log(restore_registrations):
    with capture_logs(get_settings_logger()) as logs:
        register_type(ReRegistered, re_registered_serializer)
        register_type(ReRegistered, re_registered_serializer)  # identical, not a replacement
        register_type(ReRegistered, lambda v: str(v.value))
        register_type(complex, deserializer=lambda v: complex(v))
    logs = logs.getvalue()
    assert logs.count("replaced the previous registration") == 2
    assert f"Type 'ReRegistered' registered by module '{__name__}' replaced the previous registration" in logs
    assert f"Type 'complex' registered by module '{__name__}' replaced the previous registration" in logs
    assert "registration by module 'jsonargparse.typing'" in logs


@patch.dict(os.environ, {"JSONARGPARSE_DEBUG": "true"})
def test_register_type_replaces_registered_on_first_use(parser, restore_registrations):
    with capture_logs(get_settings_logger()) as logs:
        register_type(uuid.UUID, serializer=lambda v: f"uuid:{v}", deserializer=lambda v: uuid.UUID(v[5:]))
    assert "replaced the previous registration by module 'jsonargparse.typing'" in logs.getvalue()

    parser.add_argument("--id", type=uuid.UUID)
    cfg = parser.parse_args(["--id=uuid:12345678-1234-5678-1234-567812345678"])
    assert cfg.id == uuid.UUID("12345678-1234-5678-1234-567812345678")
    assert json_or_yaml_load(parser.dump(cfg)) == {"id": "uuid:12345678-1234-5678-1234-567812345678"}


class Constant:
    pass


def constant_deserializer(value):
    if value != "constant":
        raise ValueError(f"Expected 'constant' but got {value!r}")
    return Constant()


@pytest.fixture
def register_constant(restore_registrations):
    register_type(Constant, serializer=lambda v: "constant", deserializer=constant_deserializer)


def test_register_type_union_dump_value_of_other_subtype(parser, register_constant):
    parser.add_argument("--val", type=Union[Constant, int])
    cfg = parser.parse_args(["--val=3"])
    assert cfg.val == 3
    dump = parser.dump(cfg)
    assert json_or_yaml_load(dump) == {"val": 3}
    assert parser.parse_string(dump).val == 3
    cfg = parser.parse_args(["--val=constant"])
    assert isinstance(cfg.val, Constant)
    assert json_or_yaml_load(parser.dump(cfg)) == {"val": "constant"}


def test_register_type_optional_dump_none_with_unset_sentinel(parser, register_constant, parsing_settings_patch):
    set_parsing_settings(unset_sentinel=True)
    parser.add_argument("--val", type=Optional[Constant], default=None)
    dump = parser.dump(parser.parse_args([]))
    assert json_or_yaml_load(dump) == {"val": None}
    assert parser.parse_string(dump).val is None


def test_register_not_a_class_type_failure():
    class SomeClass:
        pass

    with pytest.raises(ValueError, match="Expected class_type to be a class"):
        register_type(Union[SomeClass, int])


class FrozenMapping(Mapping[KeyType, ValType]):
    def __init__(self, data):
        self._data = dict(data)

    def __getitem__(self, key):
        return self._data[key]

    def __iter__(self):
        return iter(self._data)

    def __len__(self):
        return len(self._data)  # pragma: no cover


def test_register_type_subscripted_generic(parser):
    register_type(
        FrozenMapping,
        serializer=dict,
        deserializer=FrozenMapping,
        type_check=lambda value, _: isinstance(value, FrozenMapping),
    )

    parser.add_argument("--map", type=FrozenMapping[str, int])
    parser.add_argument("--opt", type=Optional[FrozenMapping[str, int]])
    parser.add_argument("--list", type=List[FrozenMapping[str, int]])
    cfg = parser.parse_args(['--map={"a": 1}', '--opt={"b": 2}', '--list=[{"c": 3}]'])
    assert dict(cfg.map) == {"a": 1}
    assert dict(cfg.opt) == {"b": 2}
    assert [dict(v) for v in cfg.list] == [{"c": 3}]
    assert all(isinstance(v, FrozenMapping) for v in [cfg.map, cfg.opt, *cfg.list])
    dump = {"map": {"a": 1}, "opt": {"b": 2}, "list": [{"c": 3}]}
    assert dump == json_or_yaml_load(parser.dump(cfg))


class RegisterOnFirstUse:
    pass


def test_register_type_on_first_use():
    register_type_on_first_use(f"{__name__}.RegisterOnFirstUse")
    assert f"{__name__}.RegisterOnFirstUse" in registration_pending
    registered = get_registered_type(RegisterOnFirstUse)
    assert registered.class_type is RegisterOnFirstUse
    assert f"{__name__}.RegisterOnFirstUse" not in registration_pending


@pytest.mark.skipif(sys.version_info < (3, 12), reason="TypeAliasType only available in python>=3.12")
def test_register_type_alias_and_skip_subclass_help(parser):
    class Base:
        pass

    class Impl(Base):
        pass

    base_alias = TypeAliasType("BaseAlias", type[Base])

    register_type(
        base_alias,
        serializer=lambda value: value.__name__,
        deserializer=lambda _: Impl,
        type_check=lambda value, _: inspect.isclass(value) and issubclass(value, Base),
    )

    parser.add_argument("--item", type=base_alias)
    assert "--item.help" not in get_parser_help(parser)

    cfg = parser.parse_args(["--item=ignored"])
    assert cfg.item is Impl
    assert json_or_yaml_load(parser.dump(cfg)) == {"item": "Impl"}


def test_decimal(parser):
    parser.add_argument("--decimal", type=Decimal)
    cfg = parser.parse_args(["--decimal=0.1"])
    assert isinstance(cfg.decimal, Decimal)
    assert cfg.decimal == Decimal("0.1")
    assert json_or_yaml_load(parser.dump(cfg)) == {"decimal": "0.1"}


def test_decimal_float_in_config(parser):
    parser.add_argument("--decimal", type=Decimal)
    # a float in a config must not gain the digits of its binary representation
    assert parser.parse_string('{"decimal": 0.1}').decimal == Decimal("0.1")


def test_decimal_dump_round_trip(parser):
    parser.add_argument("--decimal", type=Decimal)
    # more digits than a float can hold, which a dump as a float would round
    precise = Decimal("0.1000000000000000055511151231257827021181583404541015625")
    cfg = parser.parse_args([f"--decimal={precise}"])
    assert parser.parse_string(parser.dump(cfg)).decimal == precise


def test_uuid(parser):
    id1 = uuid.uuid4()
    id2 = uuid.uuid4()
    parser.add_argument("--uuid", type=uuid.UUID)
    parser.add_argument("--uuids", type=List[uuid.UUID])
    cfg = parser.parse_args([f"--uuid={id1}", f'--uuids=["{id1}", "{id2}"]'])
    assert cfg.uuid == id1
    assert cfg.uuids == [id1, id2]
    assert json_or_yaml_load(parser.dump(cfg)) == {"uuid": str(id1), "uuids": [str(id1), str(id2)]}


@pytest.mark.parametrize(
    ["type_", "value", "expected"],
    [
        (datetime, "2008-09-03T20:56:35", datetime(2008, 9, 3, 20, 56, 35)),
        (date, "2008-09-03", date(2008, 9, 3)),
        (time, "20:56:35", time(20, 56, 35)),
    ],
)
def test_datetime_types(parser, type_, value, expected):
    parser.add_argument("--value", type=type_)
    cfg = parser.parse_args([f"--value={value}"])
    assert cfg.value == expected
    assert type(cfg.value) is type_
    assert json_or_yaml_load(parser.dump(cfg)) == {"value": value}
    with pytest.raises(ArgumentError, match="--value"):
        parser.parse_args(["--value=not a date"])


@skip_if_no_pyyaml
def test_time_in_list_and_config(parser):
    parser.add_argument("--times", type=List[time])
    parser.add_argument("--opt", type=Optional[time])
    cfg = parser.parse_args(["--times=[10:30, 11:00:30]"])
    assert cfg.times == [time(10, 30), time(11, 0, 30)]
    cfg = parser.parse_string("opt: 10:30")
    assert cfg.opt == time(10, 30)


def test_datetime_rejects_date(parser):
    parser.add_argument("--date", type=date)
    with pytest.raises(ArgumentError, match="--date"):
        parser.parse_args(["--date=2008-09-03T20:56:35"])


def test_re_pattern(parser):
    parser.add_argument("--pattern", type=re.Pattern)
    parser.add_argument("--patterns", type=List[re.Pattern[str]])
    cfg = parser.parse_args([r"--pattern=^\d+$", r'--patterns=["a.c", "x*"]'])
    assert cfg.pattern == re.compile(r"^\d+$")
    assert cfg.patterns == [re.compile("a.c"), re.compile("x*")]
    assert json_or_yaml_load(parser.dump(cfg)) == {"pattern": r"^\d+$", "patterns": ["a.c", "x*"]}
    with pytest.raises(ArgumentError, match="--pattern"):
        parser.parse_args(["--pattern=("])


def test_re_pattern_flags(parser):
    parser.add_argument("--pattern", type=re.Pattern, default=re.compile("(?x) a b", re.IGNORECASE | re.MULTILINE))
    cfg = parser.parse_args([])
    dump = json_or_yaml_load(parser.dump(cfg))
    assert dump == {"pattern": "(?im)(?x) a b"}
    cfg = parser.parse_args([f"--pattern={dump['pattern']}"])
    assert cfg.pattern.flags == re.compile("(?x) a b", re.IGNORECASE | re.MULTILINE).flags


def test_re_pattern_bytes_not_supported(parser):
    parser.add_argument("--pattern", type=re.Pattern)
    pattern = re.compile(b"a")
    with pytest.raises(ArgumentError, match="Expected a str pattern"):
        parser.parse_object({"pattern": pattern})


def test_fraction(parser):
    parser.add_argument("--fraction", type=Fraction)
    cfg = parser.parse_args(["--fraction=1/3"])
    assert cfg.fraction == Fraction(1, 3)
    assert json_or_yaml_load(parser.dump(cfg)) == {"fraction": "1/3"}
    assert parser.parse_args(["--fraction=0.1"]).fraction == Fraction(1, 10)
    with pytest.raises(ArgumentError, match="--fraction"):
        parser.parse_args(["--fraction=one third"])


@pytest.mark.parametrize(
    ["value_type", "value"],
    [(Decimal, "abc"), (Fraction, "1/0"), (timedelta, "9999999999999:0:0")],
)
def test_registered_type_arithmetic_error(parser, value_type, value):
    parser.add_argument("--val", type=value_type)
    with pytest.raises(ArgumentError, match=f"Not of type {value_type.__name__}"):
        parser.parse_args([f"--val={value}"])
    with pytest.raises(ArgumentError, match=f"Not of type {value_type.__name__}"):
        parser.parse_object({"val": value})


def test_secret_str_methods():
    value = SecretStr("secret")
    assert len(value) == 6
    assert value == SecretStr("secret")
    assert value != SecretStr("other secret")
    assert hash("secret") == hash(value)


def test_secret_str_parsing(parser):
    parser.add_argument("--password", type=SecretStr)
    cfg = parser.parse_args(["--password=secret"])
    assert isinstance(cfg.password, SecretStr)
    assert cfg.password.get_secret_value() == "secret"
    assert "secret" not in parser.dump(cfg)


def test_secret_str_mask_not_parsed(parser):
    parser.add_argument("--password", type=SecretStr)
    cfg = parser.parse_args(["--password=secret"])
    dumped = parser.dump(cfg)
    with pytest.raises(ArgumentError, match="Refusing to parse the mask"):
        parser.parse_string(dumped)


def test_top_level_compatibility_not_in_public_api():
    import jsonargparse as ja

    assert ja.class_from_function is class_from_function
    assert ja.lazy_instance is lazy_instance
    assert "class_from_function" not in ja.__all__
    assert "lazy_instance" not in ja.__all__


def test_lazy_init_base_class_available_from_typing():
    assert _LazyInitBaseClass.__module__ == "jsonargparse.typing"


# class_from_function tests


def get_random() -> Random:
    return Random()


class Foo:
    @classmethod
    def get_foo(cls) -> "Foo":
        return cls()


def closure_get_foo():
    def get_foo() -> Foo:
        return Foo()

    return get_foo


@pytest.mark.parametrize(
    ["function", "class_type"],
    [
        (get_random, Random),
        (Foo.get_foo, Foo),
        (closure_get_foo(), Foo),
    ],
)
def test_class_from_function(function, class_type):
    cls = class_from_function(function)
    assert issubclass(cls, class_type)
    assert isinstance(cls(), class_type)
    module_path, name = get_import_path(cls).rsplit(".", 1)
    assert module_path == __name__
    assert cls is globals()[name]
    assert cls is class_from_function(function)


def test_class_from_function_name_clash():
    with pytest.raises(ValueError) as ctx:
        class_from_function(get_random, name="get_random")
    ctx.match("already defines 'get_random', please use a different name")


def get_unknown() -> "Unknown":  # type: ignore  # noqa: F821
    return None  # pragma: no cover


def test_invalid_class_from_function():
    with pytest.raises(ValueError) as ctx:
        class_from_function(get_unknown)
    ctx.match("Unable to dereference '?Unknown'?, the return type of")


def get_random_untyped():
    return Random()


def test_class_from_function_given_return_type():
    cls = class_from_function(get_random_untyped, Random)
    assert issubclass(cls, Random)
    assert isinstance(cls(), Random)


class AnObj:
    pass


def get_obj(a1: str, a2: int = 2) -> AnObj:
    """Returns instance of AnObj"""
    obj = AnObj()
    obj.a1 = a1  # type: ignore[attr-defined]
    obj.a2 = a2  # type: ignore[attr-defined]
    return obj


def test_add_class_from_function_arguments(parser):
    get_obj_class = class_from_function(get_obj)
    parser.add_class_arguments(get_obj_class, "a")

    if docstring_parser_support:
        help_str = get_parser_help(parser)
        assert "Returns instance of AnObj" in help_str

    cfg = parser.parse_args(["--a.a1=v", "--a.a2=3"])
    assert cfg.a == Namespace(a1="v", a2=3)
    init = parser.instantiate(cfg)
    assert isinstance(init.a, AnObj)
    assert init.a.a1 == "v"
    assert init.a.a2 == 3


def without_return_type():
    pass  # pragma: no cover


def test_class_from_function_missing_return():
    with pytest.raises(ValueError) as ctx:
        class_from_function(without_return_type)
    ctx.match("does not have a return type annotation")
