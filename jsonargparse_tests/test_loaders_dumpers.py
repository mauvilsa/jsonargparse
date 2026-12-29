from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from unittest.mock import patch

import pytest

from jsonargparse import ArgumentError, ArgumentParser, get_loader, set_dumper, set_loader, set_parsing_settings
from jsonargparse._common import parser_context
from jsonargparse._loaders_dumpers import load_value
from jsonargparse._optionals import pyyaml_available, toml_dump_available, toml_load_available
from jsonargparse_tests.conftest import (
    get_parse_args_stdout,
    json_or_yaml_dump,
    json_or_yaml_load,
    patch_parsing_settings,
    responses_activate,
    skip_if_no_pyyaml,
    skip_if_omegaconf_unavailable,
    skip_if_responses_unavailable,
)

if pyyaml_available:
    import yaml


@skip_if_no_pyyaml
def test_set_dumper_custom_yaml(parser):
    parser.add_argument("--list", type=List[int])

    def custom_yaml_dump(data) -> str:
        return yaml.safe_dump(data, default_flow_style=True)

    with patch.dict("jsonargparse._loaders_dumpers.dumpers"):
        set_dumper("yaml_custom", custom_yaml_dump)
        cfg = parser.parse_args(["--list=[1,2,3]"])
        dump = parser.dump(cfg, format="yaml_custom")
        assert dump == "{list: [1, 2, 3]}\n"


def test_yaml_implicit_mapping_values_disabled(parser):
    parser.add_argument("--val", type=str)
    assert parser.parse_args(["--val={one}"]).val == "{one}"
    assert parser.parse_args(["--val={one,two,three}"]).val == "{one,two,three}"


class Bar:
    def __init__(self, x: str):
        pass  # pragma: no cover


def test_yaml_implicit_null_disabled(parser):
    parser.add_argument("--bar", type=Bar)
    cfg = parser.parse_args(["--bar=Bar", "--bar.x=Foo:"])
    assert cfg.bar.init_args.x == "Foo:"


@skip_if_no_pyyaml
@pytest.mark.parametrize(
    ["value", "expected"],
    [
        ("1: null", {1: None}),
        ("1:", {1: None}),
        ("true: null", {True: None}),
        ("false:", {False: None}),
        ("null: null", {None: None}),
        ("1.5: null", {1.5: None}),
        ("{1}", {1: None}),
    ],
)
def test_yaml_single_non_string_key_with_null_value(parser, value, expected):
    parser.add_argument("--val", type=dict)
    val = parser.parse_args([f"--val={value}"]).val
    assert val == expected
    assert type(next(iter(val))) is type(next(iter(expected)))


@skip_if_no_pyyaml
@pytest.mark.parametrize("value", ["10:30", "-1:30:00", "10:30:00.5"])
def test_yaml_implicit_sexagesimal_disabled(parser, value):
    parser.add_argument("--val", type=Union[int, float, str])
    assert value == parser.parse_args([f"--val={value}"]).val


@skip_if_no_pyyaml
@pytest.mark.parametrize(
    ["value", "expected"], [("0o755", 493), ("-0o17", -15), ("0o7_55", 493), ("0b11", 3), ("0x1F", 31), ("00", 0)]
)
def test_yaml_int_base_from_prefix(parser, value, expected):
    parser.add_argument("--val", type=int)
    parser.add_argument("--any", type=Any)
    assert parser.parse_args([f"--val={value}"]).val == expected
    assert parser.parse_string(f"val: {value}").val == expected
    assert parser.parse_args([f"--any={value}"]).any == expected
    assert parser.parse_string(f"any: {value}").any == expected


@skip_if_no_pyyaml
@pytest.mark.parametrize("value", ["0o_", "0x_", "-0b__"])
def test_yaml_int_prefix_without_digits_is_string(parser, value):
    parser.add_argument("--val", type=str)
    assert parser.parse_string(f"val: {value}").val == value


@skip_if_no_pyyaml
@pytest.mark.parametrize("value", ["0755", "-010", "+0755", "0_755", "08"])
def test_yaml_leading_zeros_not_a_number(parser, value):
    parser.add_argument("--val", type=int)
    parser.add_argument("--any", type=Any)
    parser.add_argument("--union", type=Union[int, str])
    for name in ["any", "union"]:
        cfg = parser.parse_args([f"--{name}={value}"])
        assert cfg[name] == value
        assert parser.parse_string(f"{name}: {value}")[name] == value
        assert parser.parse_string(parser.dump(cfg))[name] == value
    with pytest.raises(ArgumentError, match="Expected type: int. Got value: "):
        parser.parse_args([f"--val={value}"])
    with pytest.raises(ArgumentError, match="Expected type: int. Got value: "):
        parser.parse_string(f"val: {value}")


@skip_if_no_pyyaml
@pytest.mark.parametrize(["value", "expected"], [("-1_000", -1000), ("0x1f", 31), ("1.5e3", 1500.0), (".5", 0.5)])
def test_yaml_implicit_numbers(parser, value, expected):
    parser.add_argument("--val", type=Union[int, float, str])
    assert expected == parser.parse_args([f"--val={value}"]).val


yaml_alias_config = """
model_a:
  optimizer: &opt
    lr: 0.01
    momentum: 0.9
model_b:
  optimizer: *opt
"""


@skip_if_no_pyyaml
@patch_parsing_settings
def test_yaml_aliases_within_limit(parser):
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--model_a", type=dict)
    parser.add_argument("--model_b", type=dict)
    set_parsing_settings(yaml_alias_max_values=2)
    cfg = parser.parse_args([f"--cfg={yaml_alias_config}"])
    assert cfg.model_a == cfg.model_b == {"optimizer": {"lr": 0.01, "momentum": 0.9}}
    assert cfg.model_a["optimizer"] is not cfg.model_b["optimizer"]


@skip_if_no_pyyaml
@patch_parsing_settings
def test_yaml_aliases_over_limit(parser):
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--model_a", type=dict)
    parser.add_argument("--model_b", type=dict)
    set_parsing_settings(yaml_alias_max_values=1)
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args([f"--cfg={yaml_alias_config}"])
    ctx.match("YAML aliases add 2 values, more than the 1 allowed by yaml_alias_max_values")


@skip_if_no_pyyaml
@patch_parsing_settings
def test_yaml_aliases_limit_ignores_values_without_aliases(parser):
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--model_a", type=dict)
    set_parsing_settings(yaml_alias_max_values=0)
    cfg = parser.parse_args(["--cfg=model_a: {optimizer: {lr: 0.01, momentum: 0.9}}"])
    assert cfg.model_a == {"optimizer": {"lr": 0.01, "momentum": 0.9}}


@skip_if_no_pyyaml
def test_yaml_aliases_exponential_expansion(parser):
    lines = ["obj:", '  v0: &v0 ["lol", "lol", "lol"]']
    lines += [f"  v{n}: &v{n} [" + ", ".join([f"*v{n - 1}"] * 9) + "]" for n in range(1, 5)]
    lines.append("  top: *v4")
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--obj", type=dict)
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--cfg=" + "\n".join(lines)])
    ctx.match("YAML aliases add 57465 values, more than the 10000 allowed by yaml_alias_max_values")


@skip_if_no_pyyaml
def test_yaml_alias_recursive(parser):
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--obj", type=list)
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--cfg=obj: &x [1, *x]"])
    ctx.match("YAML alias inside the value that it refers to")


def test_invalid_parser_mode():
    with pytest.raises(ValueError, match="The only accepted values for parser_mode are"):
        ArgumentParser(parser_mode="invalid")


def test_parser_mode_none():
    with pytest.raises(ValueError, match="accepted values for parser_mode"):
        ArgumentParser(parser_mode=None)


def test_default_parser_mode_json_or_yaml():
    code = "from jsonargparse import ArgumentParser; print(ArgumentParser().parser_mode)"
    out = subprocess.check_output([sys.executable, "-c", code], text=True)
    assert out == "json_or_yaml\n"


# json_or_yaml parser mode


def test_json_or_yaml_loads_json(parser):
    parser.parser_mode = "json_or_yaml"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--list", type=List[str])
    parser.add_argument("--flag", type=bool)
    cfg = parser.parse_args(['--cfg={"list": ["a", "b"], "flag": true}'])
    assert cfg.list == ["a", "b"]
    assert cfg.flag is True


@skip_if_no_pyyaml
def test_json_or_yaml_loads_yaml(parser, tmp_cwd):
    parser.parser_mode = "json_or_yaml"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--list", type=List[str])
    parser.add_argument("--flag", type=bool)
    Path("cfg.yaml").write_text("list: [a, b]\n")
    cfg = parser.parse_args(["--cfg=cfg.yaml", "--flag=yes"])
    assert cfg.list == ["a", "b"]
    assert cfg.flag is True


@skip_if_no_pyyaml
def test_json_or_yaml_both_fail_error(parser):
    parser.parser_mode = "json_or_yaml"
    parser.add_argument("--cfg", action="config")
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(['--cfg={"a": [1}'])
    ctx.match("Failed to parse as JSON: Expecting ',' delimiter")
    ctx.match("Failed to parse as YAML: while parsing a flow sequence")


@pytest.mark.skipif(pyyaml_available, reason="PyYAML package should not be installed")
def test_json_or_yaml_without_pyyaml_error(parser):
    parser.parser_mode = "json_or_yaml"
    parser.add_argument("--cfg", action="config")
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--cfg=a: 1"])
    ctx.match("Failed to parse as JSON: Expecting value")
    assert "jsonargparse[yaml]" not in str(ctx.value)


@dataclass
class SubConfigData:
    a: int = 1


class SubConfigClass:
    def __init__(self, a: int = 1):
        pass


@pytest.mark.skipif(pyyaml_available, reason="PyYAML package should not be installed")
@pytest.mark.parametrize("name", ["cfg.yaml", "cfg.YML"])
def test_json_or_yaml_without_pyyaml_yaml_file_error(parser, tmp_cwd, name):
    parser.parser_mode = "json_or_yaml"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--data", type=SubConfigData)
    Path(name).write_text("a: 1\n")
    for option in ["--cfg", "--data"]:
        with pytest.raises(ArgumentError) as ctx:
            parser.parse_args([f"{option}={name}"])
        ctx.match("Failed to parse as JSON: Expecting value")
        ctx.match(r'To parse it as YAML, PyYAML is required, install with e.g. pip install "jsonargparse\[yaml\]"')


@pytest.mark.skipif(pyyaml_available, reason="PyYAML package should not be installed")
def test_json_or_yaml_without_pyyaml_other_file_error(parser, tmp_cwd):
    parser.parser_mode = "json_or_yaml"
    parser.add_argument("--cfg", action="config")
    Path("cfg.json").write_text("a: 1\n")
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--cfg=cfg.json"])
    ctx.match("Failed to parse as JSON: Expecting value")
    assert "jsonargparse[yaml]" not in str(ctx.value)


def test_json_or_yaml_dump(parser):
    parser.parser_mode = "json_or_yaml"
    parser.add_argument("--int", type=int, default=1)
    expected = "int: 1\n" if pyyaml_available else '{\n  "int": 1\n}\n'
    assert parser.dump(parser.get_defaults()) == expected


# load error messages


@skip_if_no_pyyaml
def test_json_mode_config_file_yaml_error(parser, tmp_cwd):
    parser.parser_mode = "json"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--a", type=int)
    Path("cfg.yaml").write_text("a: 1\n")
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--cfg=cfg.yaml"])
    ctx.match("Failed to parse as JSON: Expecting value")
    ctx.match("parses as YAML, to accept it use parser_mode='json_or_yaml'")


@skip_if_no_pyyaml
def test_json_mode_list_yaml_error(parser):
    parser.parser_mode = "json"
    parser.add_argument("--list", type=List[str])
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--list=[a, b]"])
    ctx.match("Failed to parse as JSON: Expecting value")
    ctx.match("parses as YAML")


def test_json_mode_invalid_error_no_yaml_hint(parser):
    parser.parser_mode = "json"
    parser.add_argument("--cfg", action="config")
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(['--cfg={"a": [1}'])
    ctx.match("Failed to parse as JSON: Expecting ',' delimiter")
    assert "YAML" not in str(ctx.value)


def test_config_path_not_found_error(parser, tmp_cwd):
    parser.parser_mode = "json"
    parser.add_argument("--cfg", action="config")
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--cfg=missing.json"])
    ctx.match("Not a valid path nor a config string")
    ctx.match("missing.json")
    ctx.match("Failed to parse as JSON")


@skip_if_no_pyyaml
def test_yaml_mode_error(parser):
    parser.parser_mode = "yaml"
    parser.add_argument("--list", type=List[int])
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--list=[1, 2"])
    ctx.match("Failed to parse as YAML: while parsing a flow sequence")


@pytest.mark.parametrize("value_type", [Dict[str, int], Optional[SubConfigData], SubConfigClass])
def test_sub_config_file_load_error(parser, tmp_cwd, value_type):
    parser.add_argument("--sub", type=value_type, sub_configs=True)
    Path("sub.json").write_text('{"a": [1}')
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--sub=sub.json"])
    message = str(ctx.value)
    assert message.count("Failed to parse as JSON: Expecting ',' delimiter") == 1
    assert "Invalid content in sub-config file sub.json" in message
    assert "not accessible" not in message


def test_sub_config_list_file_load_error(parser, tmp_cwd):
    parser.add_argument("--sub", type=List[SubConfigClass], sub_configs=True)
    Path("sub.json").write_text('{"a": [1}')
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--sub=sub.json"])
    ctx.match("Invalid content in sub-config file sub.json: Failed to parse as JSON")


def test_sub_config_str_accepts_unparsable_file_path(parser, tmp_cwd):
    parser.add_argument("--sub", type=Union[Dict[str, int], str], sub_configs=True)
    Path("sub.json").write_text('{"a": [1}')
    assert parser.parse_args(["--sub=sub.json"]).sub == "sub.json"


def test_custom_mode_error(parser):
    parser.add_argument("--cfg", action="config")
    with patch.dict("jsonargparse._loaders_dumpers.loaders"):
        set_loader("custom", json.loads, (json.JSONDecodeError,))
        parser.parser_mode = "custom"
        with pytest.raises(ArgumentError) as ctx:
            parser.parse_args(["--cfg={x"])
    ctx.match("Failed to parse with parser_mode='custom': Expecting property name")


@pytest.mark.skipif(pyyaml_available, reason="PyYAML package should not be installed")
def test_without_pyyaml_parser_mode_yaml_error():
    with pytest.raises(ImportError) as ctx:
        ArgumentParser(parser_mode="yaml")
    ctx.match("PyYAML package is required by parser_mode=yaml")


@pytest.mark.skipif(pyyaml_available, reason="PyYAML package should not be installed")
def test_without_pyyaml_dump_yaml_error(parser):
    parser.add_argument("--int", type=int, default=1)
    cfg = parser.get_defaults()
    with pytest.raises(ImportError) as ctx:
        parser.dump(cfg, format="yaml")
    ctx.match("PyYAML package is required by the YAML dumper")


def test_get_loader():
    from jsonargparse._loaders_dumpers import jsonnet_load

    assert jsonnet_load is get_loader("jsonnet")


def test_set_loader_parser_mode_subparsers(parser, subparser):
    subcommands = parser.add_subcommands()
    subcommands.add_subcommand("sub", subparser)

    with patch.dict("jsonargparse._loaders_dumpers.loaders"):
        set_loader("custom", yaml.safe_load if pyyaml_available else json.loads)
        parser.parser_mode = "custom"
        assert parser.parser_mode == "custom"
        assert subparser.parser_mode == "custom"


def test_dump_parser_mode_without_dumper(parser):
    parser.add_argument("--val", type=int, default=1)
    with patch.dict("jsonargparse._loaders_dumpers.loaders"):
        set_loader("custom", json.loads)
        parser.parser_mode = "custom"
        assert parser.dump(parser.get_defaults()) == '{\n  "val": 1\n}\n'


@skip_if_no_pyyaml
def test_dump_yaml_multiline_string(parser):
    parser.add_argument("--text", type=str)
    cfg = parser.parse_args(["--text=first line\nsecond line\n"])
    dump = parser.dump(cfg)
    assert dump == "text: |\n  first line\n  second line\n"
    assert json_or_yaml_load(dump) == {"text": "first line\nsecond line\n"}


@skip_if_no_pyyaml
def test_dump_yaml_multiline_string_no_trailing_newline(parser):
    parser.add_argument("--text", type=str)
    cfg = parser.parse_args(["--text=first line\nsecond line"])
    dump = parser.dump(cfg)
    assert dump == "text: |-\n  first line\n  second line\n"
    assert json_or_yaml_load(dump) == {"text": "first line\nsecond line"}


@skip_if_no_pyyaml
def test_dump_yaml_multiline_string_block_not_possible(parser):
    parser.add_argument("--text", type=str)
    cfg = parser.parse_args(["--text=trailing space \nsecond line\n"])
    dump = parser.dump(cfg)
    assert dump == 'text: "trailing space \\nsecond line\\n"\n'
    assert json_or_yaml_load(dump) == {"text": "trailing space \nsecond line\n"}


@skip_if_no_pyyaml
@pytest.mark.parametrize("value", ["1e2", "1e-2", "1.5e2", "1E9"])
def test_dump_yaml_string_loaded_as_number(parser, value):
    parser.add_argument("--value", type=str)
    parser.add_argument("--dict", type=dict)
    cfg = parser.parse_args(["--value", value, "--dict", f'{{"{value}": 1}}'])
    dump = parser.dump(cfg)
    assert dump == f"value: '{value}'\ndict:\n  '{value}': 1\n"
    assert parser.parse_string(dump) == cfg


@skip_if_no_pyyaml
def test_dump_header_yaml(parser):
    parser.add_argument("--int", type=int, default=1)
    parser.dump_header = ["line 1", "line 2"]
    dump = parser.dump(parser.get_defaults())
    assert dump == "# line 1\n# line 2\nint: 1\n"


def test_dump_header_json(parser):
    parser.add_argument("--int", type=int, default=1)
    parser.dump_header = ["line 1", "line 2"]
    dump = parser.dump(parser.get_defaults(), format="json")
    assert dump == '{\n  "int": 1\n}\n'


def test_dump_header_invalid(parser):
    with pytest.raises(ValueError):
        parser.dump_header = True


@skip_if_no_pyyaml
def test_load_value_dash():
    with parser_context(load_value_mode="yaml"):
        assert load_value("-") == "-"
        assert load_value(" -  ") == " -  "


@dataclass
class CustomData:
    fn: dict


class CustomContainer:
    def __init__(self, data: CustomData):
        self.data = data  # pragma: no cover


def custom_loader(data):
    if pyyaml_available:
        data = yaml.safe_load(data)
    else:
        data = json.loads(data)
    if isinstance(data, dict) and "fn" in data:
        data["fn"] = {k: f"custom loaded {v}" for k, v in data["fn"].items()}
    return data


def custom_dumper(data):
    if "data" in data and "fn" in data["data"]:
        data["data"]["fn"] = {k: "dumped" for k in data["data"]["fn"]}
    return json_or_yaml_dump(data)


def test_nested_parser_mode(parser):
    set_loader("custom", custom_loader)
    set_dumper("custom", custom_dumper)
    parser.parser_mode = "custom"
    parser.add_argument("--custom", type=CustomContainer)
    cfg = parser.parse_args(['--custom.data={"fn": {"key": "value"}}'])
    assert cfg.custom.init_args.data["fn"]["key"] == "custom loaded value"
    dump = json_or_yaml_load(parser.dump(cfg))
    assert dump["custom"]["init_args"]["data"] == {"fn": {"key": "dumped"}}


# toml tests


toml_config = """
root = "-"

[group]
child1 = 1.2
child2 = [
    3.0,
    4.5,
]
"""


@pytest.mark.skipif(not toml_load_available, reason="tomllib or tomli package is required")
def test_toml_parse_args_config(parser, tmp_cwd):
    parser.parser_mode = "toml"
    config_path = Path("config.toml")
    config_path.write_text(toml_config)
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--root", type=str)
    parser.add_argument("--group.child1", type=float)
    parser.add_argument("--group.child2", type=List[float])
    cfg = parser.parse_args([f"--cfg={config_path}"])
    assert cfg.root == "-"
    assert cfg.group.as_dict() == {"child1": 1.2, "child2": [3.0, 4.5]}


@pytest.mark.skipif(not toml_dump_available, reason="tomli-w package is required")
def test_toml_print_config(parser):
    parser.parser_mode = "toml"
    parser.add_argument("--config", action="config")
    parser.add_argument("--root", type=str, default="-")
    parser.add_argument("--group.child1", type=float, default=1.2)
    parser.add_argument("--group.child2", type=List[float], default=[3.0, 4.5])
    out = get_parse_args_stdout(parser, ["--print_config"])
    assert out.strip() == toml_config.strip()


@pytest.mark.skipif(not toml_load_available, reason="tomllib or tomli package is required")
def test_toml_parse_error(parser):
    parser.parser_mode = "toml"
    parser.add_argument("--cfg", action="config")
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--cfg=a = "])
    ctx.match("Failed to parse as TOML")


# extension_or_* parser modes


@skip_if_no_pyyaml
def test_extension_or_mode_detects_extension(parser, tmp_cwd):
    parser.parser_mode = "extension_or_json"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--list", type=List[int])
    Path("config.yaml").write_text("list:\n  - 1\n  - 2\n")
    assert parser.parse_args(["--cfg=config.yaml"]).list == [1, 2]
    assert parser.parse_string("list: [3]", path="other.yml").list == [3]


@pytest.mark.skipif(not toml_load_available, reason="tomllib or tomli package is required")
def test_extension_or_mode_falls_back_to_default(parser, tmp_cwd):
    parser.parser_mode = "extension_or_toml"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--list", type=List[int])
    Path("config.cfg").write_text("list = [1, 2]\n")
    Path("config.json").write_text('{"list": [3]}')
    assert parser.parse_args(["--cfg=config.cfg"]).list == [1, 2]
    assert parser.parse_args(["--cfg=config.json"]).list == [3]


@skip_if_no_pyyaml
def test_extension_or_mode_only_for_config_files(parser):
    parser.parser_mode = "extension_or_json"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--list", type=List[int])
    assert parser.parse_args(["--list=[1, 2]"]).list == [1, 2]
    assert parser.dump(parser.parse_args(["--list=[1]"])) == '{\n  "list": [\n    1\n  ]\n}\n'
    with pytest.raises(ArgumentError, match="Failed to parse as JSON"):
        parser.parse_args(["--cfg=list: [1]"])


@skip_if_no_pyyaml
def test_extension_or_mode_default_config_files(tmp_cwd):
    Path("defaults.yaml").write_text("val: 1\n")
    parser = ArgumentParser(
        exit_on_error=False, parser_mode="extension_or_json", default_config_files=["defaults.yaml"]
    )
    parser.add_argument("--val", type=int, default=0)
    assert parser.parse_args([]).val == 1


@dataclass
class SubconfData:
    val: int = 0


class SubconfBase:
    def __init__(self, val: int = 0):
        pass  # pragma: no cover


@skip_if_no_pyyaml
def test_extension_or_mode_sub_configs(parser, tmp_cwd):
    parser.parser_mode = "extension_or_json"
    parser.add_argument("--data", type=SubconfData)
    parser.add_argument("--objects", type=List[SubconfBase], sub_configs=True)
    Path("data.yaml").write_text("val: 1\n")
    Path("item.yaml").write_text(f"class_path: {__name__}.SubconfBase\ninit_args:\n  val: 2\n")
    cfg = parser.parse_args(["--data=data.yaml", '--objects=["item.yaml"]'])
    assert cfg.data.val == 1
    assert cfg.objects[0].init_args.val == 2


@skip_if_no_pyyaml
@skip_if_responses_unavailable
@responses_activate
@patch_parsing_settings
def test_extension_or_mode_url_with_query(parser):
    import responses

    set_parsing_settings(config_read_mode_urls_enabled=True)
    parser.parser_mode = "extension_or_json"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--data", type=SubconfData)
    for name in ["config", "data"]:
        url = f"http://example.com/{name}.yaml?download=1#top"
        body = "data:\n  val: 1\n" if name == "config" else "val: 2\n"
        responses.add(responses.GET, url, status=200, body=body)
        responses.add(responses.HEAD, url, status=200)
    assert parser.parse_args(["--cfg=http://example.com/config.yaml?download=1#top"]).data.val == 1
    assert parser.parse_args(["--data=http://example.com/data.yaml?download=1#top"]).data.val == 2


@skip_if_omegaconf_unavailable
def test_extension_or_mode_keeps_default_variant(parser, tmp_cwd):
    parser.parser_mode = "extension_or_omegaconf"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--a", type=int)
    parser.add_argument("--b", type=int)
    Path("config.yaml").write_text("a: 1\nb: ${a}\n")
    Path("config.json").write_text('{"a": 2, "b": "${a}"}')
    assert parser.parse_args(["--cfg=config.yaml"]).b == 1
    assert parser.parse_args(["--cfg=config.json"]).b == 2


@skip_if_omegaconf_unavailable
def test_extension_or_mode_omegaconf_plus(parser, tmp_cwd):
    parser.parser_mode = "extension_or_omegaconf+"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--a", type=int)
    parser.add_argument("--b", type=int)
    Path("config.yaml").write_text("b: ${a}\n")
    assert parser.parse_args(["--a=3", "--cfg=config.yaml"]).b == 3


@pytest.mark.parametrize("parser_mode", ["extension_or_json", "extension_or_json_or_yaml"])
@pytest.mark.parametrize("name", ["config.jsonnet", "config.JSONNET", "config.libsonnet"])
def test_extension_or_mode_jsonnet_not_detected(parser, tmp_cwd, parser_mode, name):
    parser.parser_mode = parser_mode
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--val", type=str)
    Path("secret.txt").write_text("secret")
    Path(name).write_text('{val: importstr "secret.txt"}')
    with pytest.raises(ArgumentError, match="parser_mode='extension_or_jsonnet'"):
        parser.parse_args([f"--cfg={name}"])
    with pytest.raises(ArgumentError, match="parser_mode='extension_or_jsonnet'"):
        parser.parse_path(name)


def test_extension_or_mode_jsonnet_not_detected_default_config_files(tmp_cwd):
    Path("defaults.jsonnet").write_text('{"val": 1}')
    parser = ArgumentParser(
        exit_on_error=False, parser_mode="extension_or_json", default_config_files=["defaults.jsonnet"]
    )
    parser.add_argument("--val", type=int, default=0)
    with pytest.raises(ArgumentError, match="parser_mode='extension_or_jsonnet'"):
        parser.parse_args([])


def test_extension_or_mode_jsonnet_not_detected_sub_configs(parser, tmp_cwd):
    parser.parser_mode = "extension_or_json"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--data", type=SubconfData)
    parser.add_argument("--objects", type=List[SubconfBase], sub_configs=True)
    Path("data.jsonnet").write_text('{"val": 1}')
    Path("config.json").write_text('{"data": "data.jsonnet"}')
    for arg in ["--data=data.jsonnet", "--cfg=config.json", '--objects=["data.jsonnet"]']:
        with pytest.raises(ArgumentError, match="parser_mode='extension_or_jsonnet'"):
            parser.parse_args([arg])
    parser.add_argument("--dict", type=Dict[str, int], sub_configs=True)
    with pytest.raises(ArgumentError, match="parser_mode='extension_or_jsonnet'"):
        parser.parse_args(["--dict=data.jsonnet"])


@pytest.mark.skipif(pyyaml_available, reason="PyYAML package should not be installed")
def test_extension_or_mode_without_pyyaml_error(parser, tmp_cwd):
    parser.parser_mode = "extension_or_json"
    parser.add_argument("--cfg", action="config")
    Path("cfg.yaml").write_text("a: 1\n")
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--cfg=cfg.yaml"])
    ctx.match("PyYAML package is required by the YAML loader")
    ctx.match(r"jsonargparse\[yaml\]")
    ctx.match("Source: config file cfg.yaml")


def test_extension_or_mode_invalid():
    with pytest.raises(ValueError, match="accepted values for parser_mode"):
        ArgumentParser(parser_mode="extension_or_invalid")
    with pytest.raises(ValueError, match="accepted values for parser_mode"):
        ArgumentParser(parser_mode="extension_or_extension_or_json")


@pytest.mark.parametrize(
    ["mode", "extension", "content"],
    [
        ("yaml", ".yaml", "foo: bar\n"),
        ("json", ".json", '{"foo": "bar"}'),
        ("toml", ".toml", 'foo = "bar"\n'),
    ],
)
def test_config_file_with_utf8_bom(tmp_cwd, mode, extension, content):
    if mode == "yaml" and not pyyaml_available:
        pytest.skip("PyYAML package is required")
    if mode == "toml" and not toml_load_available:
        pytest.skip("toml package is required")
    config_path = Path("config" + extension)
    config_path.write_bytes(b"\xef\xbb\xbf" + content.encode())
    parser = ArgumentParser(exit_on_error=False, parser_mode=mode)
    parser.add_argument("--config", action="config")
    parser.add_argument("--foo")
    cfg = parser.parse_args([f"--config={config_path}"])
    assert cfg.foo == "bar"
