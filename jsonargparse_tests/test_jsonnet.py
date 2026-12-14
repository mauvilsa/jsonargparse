from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import jsonargparse
from jsonargparse import (
    ActionJsonnet,
    ActionJsonSchema,
    ArgumentError,
    ArgumentParser,
    FromConfigMixin,
)
from jsonargparse._optionals import jsonnet_support
from jsonargparse_tests.conftest import (
    get_parser_help,
    json_or_yaml_load,
    skip_if_jsonschema_unavailable,
    skip_if_no_pyyaml,
)


@pytest.fixture(autouse=True, scope="module")
def skip_if_jsonnet_unavailable():
    if not jsonnet_support:
        pytest.skip("jsonnet package is required")


example_1_jsonnet = """
local make_record(num) = {
    'ref': '#'+(num+1),
    'val': 3*(num/2)+5,
};

{
  'param': 654,
  'records': [make_record(n) for n in std.range(0, 8)],
}
"""

example_2_jsonnet = """
local param = std.extVar('param');

local make_record(num) = {
    'ref': '#'+(num+1),
    'val': 3*(num/2)+5,
};

{
  'param': param,
  'records': [make_record(n) for n in std.range(0, 8)],
}
"""

records_schema = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "ref": {"type": "string"},
            "val": {"type": "number"},
        },
    },
}

example_schema = {
    "type": "object",
    "properties": {
        "param": {"type": "integer"},
        "records": records_schema,
    },
}


# test parser mode jsonnet


@skip_if_jsonschema_unavailable
def test_parser_mode_jsonnet(tmp_path):
    parser = ArgumentParser(parser_mode="jsonnet", exit_on_error=False)
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--param", type=int)
    parser.add_argument("--records", action=ActionJsonSchema(schema=records_schema))

    jsonnet_file = tmp_path / "example.jsonnet"
    jsonnet_file.write_text(example_1_jsonnet)

    cfg = parser.parse_args([f"--cfg={jsonnet_file}"])
    assert cfg.param == 654
    assert len(cfg.records) == 9
    assert cfg.records[-2]["ref"] == "#8"
    assert cfg.records[-2]["val"] == 15.5

    with pytest.raises(ArgumentError, match="Failed to parse as Jsonnet"):
        parser.parse_args(["--cfg", "{}}"])


@skip_if_no_pyyaml
def test_parser_mode_jsonnet_yaml_fallback(parser):
    parser.parser_mode = "jsonnet"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--list", type=list)
    assert parser.parse_args(["--cfg=list: [a, b]"]).list == ["a", "b"]


def test_parser_mode_jsonnet_runtime_error_no_yaml_fallback(parser):
    parser.parser_mode = "jsonnet"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--a", type=str)
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(['--cfg={"a": error "boom"}'])
    ctx.match("Failed to parse as Jsonnet: RUNTIME ERROR: boom")


def test_parser_mode_jsonnet_error(parser):
    parser.parser_mode = "jsonnet"
    parser.add_argument("--cfg", action="config")
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--cfg={}}"])
    ctx.match("Failed to parse as Jsonnet: STATIC ERROR")


def test_parser_mode_jsonnet_import_libsonnet(parser, tmp_cwd):
    parser.parser_mode = "jsonnet"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--name", type=str, default="Lucky")
    parser.add_argument("--prize", type=int, default=100)

    Path("conf").mkdir()
    Path("conf", "name.libsonnet").write_text('"Mike"')

    config_path = Path("conf", "test.jsonnet")
    config_path.write_text('local name = import "name.libsonnet"; {"name": name, "prize": 80}')

    cfg = parser.parse_args([f"--cfg={config_path}"])
    assert cfg.name == "Mike"
    assert cfg.prize == 80
    assert str(cfg.cfg[0]) == str(config_path)


def test_parser_mode_jsonnet_subconfigs(parser, tmp_cwd):
    class Class:
        def __init__(self, name: str = "Lucky", prize: int = 100):
            pass  # pragma: no cover

    parser.parser_mode = "jsonnet"
    parser.add_class_arguments(Class, "group", sub_configs=True)

    Path("conf").mkdir()
    Path("conf", "name.libsonnet").write_text('"Mike"')
    config_path = Path("conf", "test.jsonnet")
    config_path.write_text('local name = import "name.libsonnet"; {"name": name, "prize": 80}')

    cfg = parser.parse_args([f"--group={config_path}"])
    assert cfg.group.name == "Mike"
    assert cfg.group.prize == 80


@skip_if_no_pyyaml
def test_parser_mode_extension_or_jsonnet(parser, tmp_cwd):
    parser.parser_mode = "extension_or_jsonnet"
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--val", type=int)
    Path("config.jsonnet").write_text("local num = 1; {val: num + 1}")
    Path("config.yaml").write_text("val: 3\n")
    assert parser.parse_args(["--cfg=config.jsonnet"]).val == 2
    assert parser.parse_args(["--cfg=config.yaml"]).val == 3


def test_parser_mode_jsonnet_from_config_relative_path(tmp_cwd):
    class App(FromConfigMixin):
        __from_config_parser_kwargs__ = {"parser_mode": "jsonnet"}

        def __init__(self, name: str = "Lucky", prize: int = 100):
            self.name = name
            self.prize = prize

    Path("conf").mkdir()
    Path("conf", "name.libsonnet").write_text('"Mike"')
    Path("conf", "test.jsonnet").write_text('local name = import "name.libsonnet"; {"name": name, "prize": 80}')

    app = App.from_config(Path("conf", "test.jsonnet"))
    assert app.name == "Mike"
    assert app.prize == 80


# test action jsonnet


@skip_if_jsonschema_unavailable
def test_action_jsonnet(parser):
    parser.add_argument("--input.ext_vars", type=dict)
    parser.add_argument(
        "--input.jsonnet",
        action=ActionJsonnet(ext_vars="input.ext_vars", schema=json.dumps(example_schema)),
    )

    cfg2 = parser.parse_args(["--input.ext_vars", '{"param": 123}', "--input.jsonnet", example_2_jsonnet])
    assert cfg2.input.jsonnet["param"] == 123
    assert len(cfg2.input.jsonnet["records"]) == 9
    assert cfg2.input.jsonnet["records"][-2]["ref"] == "#8"
    assert cfg2.input.jsonnet["records"][-2]["val"] == 15.5

    cfg1 = parser.parse_args(["--input.jsonnet", example_1_jsonnet])
    assert cfg1.input.jsonnet["records"] == cfg2.input.jsonnet["records"]

    with pytest.raises(ArgumentError):
        parser.parse_args(["--input.ext_vars", '{"param": "a"}', "--input.jsonnet", example_2_jsonnet])
    with pytest.raises(ArgumentError):
        parser.parse_args(["--input.jsonnet", example_2_jsonnet])


def test_action_jsonnet_extension_or_mode(parser, tmp_cwd):
    parser.parser_mode = "extension_or_json"
    parser.add_argument("--val", action=ActionJsonnet())
    Path("val.jsonnet").write_text("local num = 1; {a: num + 1}")
    assert parser.parse_args(["--val=val.jsonnet"]).val["a"] == 2


def test_action_jsonnet_save_config_metadata(parser, tmp_path):
    parser.add_argument("--ext_vars", type=dict)
    parser.add_argument("--jsonnet", action=ActionJsonnet(ext_vars="ext_vars"))
    parser.add_argument("--cfg", action="config")

    jsonnet_file = tmp_path / "example.jsonnet"
    jsonnet_file.write_text(example_2_jsonnet)
    output_config = tmp_path / "output" / "main.yaml"
    output_jsonnet = tmp_path / "output" / "example.jsonnet"
    (tmp_path / "output").mkdir()

    # save the config with metadata and verify it is saved as two files
    cfg = parser.parse_args(["--ext_vars", '{"param": 123}', f"--jsonnet={jsonnet_file}"])
    assert str(cfg.jsonnet["__path__"]) == str(jsonnet_file)
    parser.save(cfg, output_config)
    assert output_config.is_file()
    assert output_jsonnet.is_file()

    # rewrite the config to make sure that ext_vars is after jsonnet
    main_cfg = json_or_yaml_load(output_config.read_text())
    main_cfg = {k: main_cfg[k] for k in ["jsonnet", "ext_vars"]}
    output_config.write_text(json.dumps(main_cfg))

    # parse using saved config and verify result is the same
    cfg2 = parser.parse_args([f"--cfg={output_config}"])
    cfg2.cfg = None
    assert cfg.clone(with_meta=False) == cfg2.clone(with_meta=False)

    # save the config without metadata and verify it is saved as a single file
    output_config.unlink()
    output_jsonnet.unlink()
    parser.save(cfg.clone(with_meta=False), output_config)
    assert output_config.is_file()
    assert not output_jsonnet.is_file()

    # parse using saved config and verify result is the same
    cfg3 = parser.parse_args([f"--cfg={output_config}"])
    cfg3.cfg = None
    assert cfg.clone(with_meta=False) == cfg3.clone(with_meta=False)


@skip_if_jsonschema_unavailable
def test_action_jsonnet_in_help(parser):
    parser.add_argument(
        "--jsonnet",
        action=ActionJsonnet(schema=example_schema),
        help="schema: %s",
    )
    help_str = get_parser_help(parser)
    schema = re.sub(
        "^.*schema:([^()]+)[^{}]*$",
        r"\1",
        help_str.replace("\n", " "),
    )
    assert example_schema == json.loads(schema)


def test_action_jsonnet_parse_method():
    parsed = ActionJsonnet().parse(example_2_jsonnet, ext_vars={"param": 123})
    assert parsed["param"] == 123
    assert len(parsed["records"]) == 9
    assert parsed["records"][-2]["ref"] == "#8"
    assert parsed["records"][-2]["val"] == 15.5


def test_action_jsonnet_parse_method_path(tmp_cwd):
    Path("example.jsonnet").write_text(example_2_jsonnet)
    path = jsonargparse.Path("example.jsonnet", mode="fr")
    parsed = ActionJsonnet().parse(path, ext_vars={"param": 123}, with_meta=True)
    assert parsed["param"] == 123
    assert path == parsed["__path__"]
    action = ActionJsonnet()
    with pytest.raises(ArgumentError, match="Problems evaluating Jsonnet 'example.jsonnet'"):
        action.parse(path)


def test_action_jsonnet_ext_vars_default(parser):
    parser.add_argument("--ext_vars", type=dict, default={"param": 432})
    parser.add_argument("--jsonnet", action=ActionJsonnet(ext_vars="ext_vars"))
    cfg = parser.parse_args(["--jsonnet", example_2_jsonnet])
    assert cfg.jsonnet["param"] == 432


def test_action_jsonnet_ext_vars_not_defined(parser):
    action = ActionJsonnet(ext_vars="ext_vars")
    with pytest.raises(ValueError) as ctx:
        parser.add_argument("--jsonnet", action=action)
    ctx.match("No argument found for ext_vars")


def test_action_jsonnet_ext_vars_invalid_type(parser):
    parser.add_argument("--ext_vars", type=list)
    action = ActionJsonnet(ext_vars="ext_vars")
    with pytest.raises(ValueError) as ctx:
        parser.add_argument("--jsonnet", action=action)
    ctx.match("Type for ext_vars='ext_vars' argument must be dict")


def test_action_jsonnet_ext_vars_invalid_default(parser):
    parser.add_argument("--ext_vars", type=dict, default="none")
    action = ActionJsonnet(ext_vars="ext_vars")
    with pytest.raises(ValueError) as ctx:
        parser.add_argument("--jsonnet", action=action)
    ctx.match("Default value for the ext_vars='ext_vars' argument must be dict or None")


# other tests


@skip_if_jsonschema_unavailable
def test_action_jsonnet_schema_dict_or_str():
    action1 = ActionJsonnet(schema=example_schema)
    action2 = ActionJsonnet(schema=json.dumps(example_schema))
    assert action1._validator.schema == action2._validator.schema


def test_action_jsonnet_unexpected_parameters():
    with pytest.raises(ValueError, match="does not accept the following parameters: {'unexpected'}"):
        ActionJsonnet(unexpected=True)


@skip_if_jsonschema_unavailable
def test_action_jsonnet_init_failures():
    with pytest.raises(ValueError, match="ext_vars has to be either None or a string"):
        ActionJsonnet(ext_vars=2)
    from jsonschema.exceptions import SchemaError

    schema = "." + json.dumps(example_schema)
    with pytest.raises((ValueError, SchemaError), match="Problems parsing schema"):
        ActionJsonnet(schema=schema)
    with pytest.raises((ValueError, SchemaError), match="is not of type 'object', 'boolean'"):
        ActionJsonnet(schema='"."')
