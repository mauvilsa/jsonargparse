from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import List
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
    skip_if_no_pyyaml,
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


def test_yaml_implicit_mapping_values_disabled(parser):
    parser.add_argument("--val", type=str)
    assert "{one}" == parser.parse_args(["--val={one}"]).val
    assert "{one,two,three}" == parser.parse_args(["--val={one,two,three}"]).val


class Bar:
    def __init__(self, x: str):
        pass  # pragma: no cover


def test_yaml_implicit_null_disabled(parser):
    parser.add_argument("--bar", type=Bar)
    cfg = parser.parse_args(["--bar=Bar", "--bar.x=Foo:"])
    assert "Foo:" == cfg.bar.init_args.x


def test_invalid_parser_mode():
    pytest.raises(ValueError, lambda: ArgumentParser(parser_mode="invalid"))


def test_get_loader():
    from jsonargparse._loaders_dumpers import jsonnet_load

    assert jsonnet_load is get_loader("jsonnet")


def test_set_loader_parser_mode_subparsers(parser, subparser):
    subcommands = parser.add_subcommands()
    subcommands.add_subcommand("sub", subparser)

    with patch.dict("jsonargparse._loaders_dumpers.loaders"):
        set_loader("custom", yaml.safe_load if pyyaml_available else json.loads)
        parser.parser_mode = "custom"
        assert "custom" == parser.parser_mode
        assert "custom" == subparser.parser_mode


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
    assert dump == '{"int":1}'


def test_dump_header_invalid(parser):
    with pytest.raises(ValueError):
        parser.dump_header = True


@skip_if_no_pyyaml
def test_load_value_dash():
    with parser_context(load_value_mode="yaml"):
        assert "-" == load_value("-")
        assert " -  " == load_value(" -  ")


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
child2 = [ 3.0, 4.5,]
"""


@pytest.mark.skipif(not toml_load_available, reason="tomllib or toml package is required")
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


@pytest.mark.skipif(not toml_dump_available, reason="toml package is required")
def test_toml_print_config(parser):
    parser.parser_mode = "toml"
    parser.add_argument("--config", action="config")
    parser.add_argument("--root", type=str, default="-")
    parser.add_argument("--group.child1", type=float, default=1.2)
    parser.add_argument("--group.child2", type=List[float], default=[3.0, 4.5])
    out = get_parse_args_stdout(parser, ["--print_config"])
    assert out.strip() == toml_config.strip()
