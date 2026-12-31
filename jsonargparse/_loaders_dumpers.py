"""Code related to loading and dumping."""

import inspect
import os
import re
import textwrap
from argparse import HelpFormatter
from collections.abc import Callable
from contextlib import suppress
from typing import Any
from urllib.parse import urlsplit

from ._common import Unset, get_parsing_setting, load_value_mode, parent_parser, parser_context
from ._optionals import (
    MissingPackageError,
    import_jsonnet,
    import_pyyaml,
    import_toml_dumps,
    import_toml_loads,
    install_extra_hint,
    omegaconf_support,
    pyyaml_available,
    ruamel_support,
)
from ._paths import current_local_dir
from ._type_checking import ArgumentParser

__all__ = [
    "get_loader",
    "set_loader",
    "set_dumper",
]


not_loaded = object()
yaml_default_loader = None
yaml_default_dumper = None


class LoadError(ValueError):
    """Raised when a value fails to be parsed, saying which format was attempted."""


class ConfigLoadError(LoadError):
    """Raised when the content of an existing config file fails to be parsed."""


def get_load_value_mode_or_none() -> str | None:
    """Returns the load value mode, or ``None`` when no parser is active."""
    mode = load_value_mode.get()
    if mode is None:
        parser = parent_parser.get()
        if parser is None:
            return None
        mode = parser.parser_mode
    return base_parser_mode(mode)


def load_int_value(value: str) -> int:
    """Convert a string to an int, following ``int(x, 0)`` except in json mode.

    In json mode only decimal numbers are integers, so hexadecimal, octal, binary and
    underscores are not accepted and a leading zero is read as decimal. Without an
    active parser the non-json rule applies, since there is no mode to respect.
    """
    if get_load_value_mode_or_none() == "json":
        if value.isdigit() or (value.startswith("-") and value[1:].isdigit()):
            return int(value)
        raise ValueError(f"invalid literal for int() with base 10: {value!r}")
    return int(value, 0)


def load_basic(value):
    value = value.strip()
    if value == "true":
        return True
    if value == "false":
        return False
    if value == "null":
        return None
    try:
        if value[:1].isdigit() or (value[:1] in "+-" and value[1:2].isdigit()):
            try:
                return load_int_value(value)
            except ValueError:
                pass
        if value.replace(".", "", 1).replace("e", "", 1).replace("-", "", 2).isdigit() and (
            "e" in value or "." in value
        ):
            return float(value)
    except ValueError:
        pass  # if parsing fails, return not_loaded
    return not_loaded


def get_yaml_default_loader():
    global yaml_default_loader
    if yaml_default_loader:
        return yaml_default_loader

    yaml = import_pyyaml("the YAML loader")

    class DefaultLoader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
        pass

    # https://stackoverflow.com/a/37958106/2732151
    def remove_implicit_resolver(cls, tag_to_remove):
        if "yaml_implicit_resolvers" not in cls.__dict__:
            cls.yaml_implicit_resolvers = cls.yaml_implicit_resolvers.copy()

        for first_letter, mappings in cls.yaml_implicit_resolvers.items():
            cls.yaml_implicit_resolvers[first_letter] = [
                (tag, regexp) for tag, regexp in mappings if tag != tag_to_remove
            ]

    remove_implicit_resolver(DefaultLoader, "tag:yaml.org,2002:timestamp")
    remove_implicit_resolver(DefaultLoader, "tag:yaml.org,2002:int")
    remove_implicit_resolver(DefaultLoader, "tag:yaml.org,2002:float")

    # The int and float regexes of PyYAML's yaml/resolver.py, kept as close to them as possible, but
    # without YAML 1.1 sexagesimal (base 60) numbers, e.g. 10:30, which YAML 1.2 removed, and
    # with octal numbers as in YAML 1.2, e.g. 0o755 instead of 0755
    DefaultLoader.add_implicit_resolver(
        "tag:yaml.org,2002:int",
        re.compile(
            """^(?:
        [-+]?0b[0-1_]+
        |[-+]?0o[0-7_]+
        |[-+]?(?:0|[1-9][0-9_]*)
        |[-+]?0x[0-9a-fA-F_]+)$""",
            re.X,
        ),
        list("-+0123456789"),
    )
    DefaultLoader.add_implicit_resolver(
        "tag:yaml.org,2002:float",
        re.compile(
            """^(?:
        [-+]?(?:[0-9][0-9_]*)\\.[0-9_]*(?:[eE][-+]?[0-9]+)?
        |[-+]?(?:[0-9][0-9_]*)(?:[eE][-+]?[0-9]+)
        |\\.[0-9_]+(?:[eE][-+][0-9]+)?
        |[-+]?\\.(?:inf|Inf|INF)
        |\\.(?:nan|NaN|NAN))$""",
            re.X,
        ),
        list("-+0123456789."),
    )

    yaml_default_loader = DefaultLoader
    return yaml_default_loader


def check_yaml_aliases(value) -> None:
    """Fails if YAML aliases add more values than ``yaml_alias_max_values``, or if an alias is inside its value.

    Aliases make the loaded value share objects, so the sizes are computed once per object, without expanding.
    """
    sizes: dict[int, int] = {}  # by object id, the number of values once aliases are expanded
    written = 1  # values in the YAML, with an alias counting as one

    def expanded_size(val) -> int:
        nonlocal written
        if not isinstance(val, (dict, list)):
            return 1
        if id(val) in sizes:
            if sizes[id(val)] == 0:
                raise LoadError("YAML alias inside the value that it refers to.")
            return sizes[id(val)]
        sizes[id(val)] = 0  # in progress
        items = list(val.values() if isinstance(val, dict) else val)
        written += len(items)
        sizes[id(val)] = 1 + sum(expanded_size(v) for v in items)
        return sizes[id(val)]

    added = expanded_size(value) - written
    limit = get_parsing_setting("yaml_alias_max_values")
    if added > limit:
        raise LoadError(
            f"YAML aliases add {added} values, more than the {limit} allowed by yaml_alias_max_values. "
            "If intended, increase it with set_parsing_settings."
        )


def yaml_load(stream):
    yaml = import_pyyaml("the YAML loader")
    value = yaml.load(stream, Loader=get_yaml_default_loader())
    if "*" in stream:  # only with aliases
        check_yaml_aliases(value)
    if isinstance(value, dict) and value and all(v is None for v in value.values()):
        if len(value) == 1 and stream.strip() == next(iter(value)) + ":":
            value = stream
        else:
            keys = set(stream.strip(" {}").replace(" ", "").split(","))
            if len(keys) > 0 and keys == set(value):
                value = stream
    return value


def json_load(value):
    import json

    return json.loads(value)


def toml_load(value):
    toml_loads, _ = import_toml_loads("the TOML loader")
    return toml_loads(value)


def json_or_yaml_load(value):
    import json

    try:
        return json_load(value)
    except json.JSONDecodeError as ex:
        if not pyyaml_available:
            raise
        json_ex = ex
    try:
        return yaml_load(value)
    except get_loader_exceptions("yaml") as yaml_ex:
        raise LoadError(f"{parse_failure('as JSON', json_ex)}\n{parse_failure('as YAML', yaml_ex)}") from yaml_ex


def jsonnet_load(stream, path="", ext_vars=None):
    from ._jsonnet import ActionJsonnet

    ext_vars, ext_codes = ActionJsonnet.split_ext_vars(ext_vars)
    _jsonnet = import_jsonnet("the Jsonnet loader")
    path_dir = current_local_dir.get()
    if path_dir and not os.path.isabs(path):
        # jsonnet resolves imports relative to the given file name, which path_dir already accounts for
        path = os.path.join(path_dir, os.path.basename(path) or "snippet")
    try:
        val = _jsonnet.evaluate_snippet(path, stream, ext_vars=ext_vars, ext_codes=ext_codes)
    except RuntimeError as ex:
        if str(ex).startswith("STATIC ERROR"):  # not jsonnet syntax, so maybe json or yaml
            with suppress(*get_loader_exceptions("json_or_yaml")):
                return json_or_yaml_load(stream)
        raise ValueError(str(ex)) from ex
    return json_load(val)


loaders: dict[str, Callable] = {
    "yaml": yaml_load,
    "json": json_load,
    "json_or_yaml": json_or_yaml_load,
    "toml": toml_load,
}
loader_exceptions: dict[str, tuple[type[Exception], ...]] = {}
loader_json_superset: dict[str, bool] = {
    "yaml": True,
    "json": True,
    "json_or_yaml": True,
    "toml": False,
}
loader_params: dict[str, set[str]] = {}
format_names = {
    "yaml": "YAML",
    "json": "JSON",
    "json_or_yaml": "JSON",
    "toml": "TOML",
    "jsonnet": "Jsonnet",
    "omegaconf": "YAML with OmegaConf",
    "omegaconf+": "YAML with OmegaConf",
}


extension_mode_prefix = "extension_or_"
extension_formats = {
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
}
# not detected, since a file name must not be enough for a config to be evaluated as code
jsonnet_extensions = {".jsonnet", ".libsonnet"}
yaml_modes = {"yaml", "json_or_yaml", "omegaconf", "omegaconf+"}


def is_extension_mode(mode) -> bool:
    return isinstance(mode, str) and mode.startswith(extension_mode_prefix)


def base_parser_mode(mode):
    """Returns the mode without the ``extension_or_`` prefix, which is used for everything except config files."""
    return mode[len(extension_mode_prefix) :] if is_extension_mode(mode) else mode


def get_parser_mode() -> str:
    """Returns the current parser mode, which can have the ``extension_or_`` prefix."""
    mode = load_value_mode.get()
    if mode is None:
        parser = parent_parser.get()
        assert parser is not None
        mode = parser.parser_mode
    return mode


def get_load_value_mode() -> str:
    return base_parser_mode(get_parser_mode())


def get_config_extension(file_path: Any) -> str:
    file_path = str(file_path)
    if "://" in file_path:  # ignore URL query and fragment
        file_path = urlsplit(file_path).path
    return os.path.splitext(file_path)[1].lower()


def get_config_mode(file_path: Any, mode: str | None = None) -> str:
    """Returns the mode for loading a config, for ``extension_or_*`` modes detected from its file extension.

    The default mode is kept if the extension is unknown or if it can load the detected format, e.g.
    ``omegaconf`` for YAML.
    """
    if mode is None:
        mode = get_parser_mode()
    base = base_parser_mode(mode)
    if mode == base:
        return mode
    detected = extension_formats.get(get_config_extension(file_path))
    if (
        detected is None
        or detected == base
        or (detected == "json" and loader_json_superset.get(base, True))
        or (detected == "yaml" and base in yaml_modes)
    ):
        return base
    return detected


def get_loader_exceptions(mode: str | None = None) -> tuple[type[Exception], ...]:
    if mode is None:
        mode = get_load_value_mode()
    if mode not in loader_exceptions:
        if mode == "yaml":
            loader_exceptions[mode] = (import_pyyaml("the YAML loader").YAMLError,)
        elif mode in {"json", "json_or_yaml"}:
            loader_exceptions[mode] = (__import__("json").JSONDecodeError,)
            if mode == "json_or_yaml" and pyyaml_available:
                loader_exceptions[mode] += (import_pyyaml("the YAML loader").YAMLError,)
        elif mode == "toml":
            loader_exceptions[mode] = (import_toml_loads("the TOML loader")[1],)
        elif mode == "jsonnet":
            loader_exceptions[mode] = (ValueError,)
    return (LoadError,) + loader_exceptions[mode]


def parse_failure(name: str, ex: Exception) -> str:
    return f"Failed to parse {name}: " + textwrap.indent(str(ex), "  ").lstrip()


def load_error_message(mode: str, value: str, ex: Exception) -> str:
    """Error message for a value that failed to load, saying which format was attempted."""
    name = f"as {format_names[mode]}" if mode in format_names else f"with parser_mode={mode!r}"
    message = parse_failure(name, ex)
    if mode == "json" and pyyaml_available:
        with suppress(*get_loader_exceptions("yaml")):
            if isinstance(yaml_load(value), (dict, list)):
                message += "\nThe value parses as YAML, to accept it use parser_mode='json_or_yaml'"
    return message


def load_list_or_dict(value: str):
    strip = value.strip()
    if (strip.startswith("[") and strip.endswith("]")) or (strip.startswith("{") and strip.endswith("}")):
        import json

        with suppress(json.JSONDecodeError):
            return json.loads(strip)
    return not_loaded


def load_value(value: str, simple_types: bool = False, **kwargs):
    if value.strip() == "-":
        return value

    loaded_value = load_basic(value)

    mode = get_load_value_mode()
    if loaded_value is not_loaded and not loader_json_superset.get(mode, True):
        loaded_value = load_list_or_dict(value)

    if loaded_value is not_loaded:
        if mode not in loaders and mode in {"omegaconf", "omegaconf+"}:
            set_omegaconf_loader(mode)
        loader = loaders[mode]
        load_kwargs = {}
        if kwargs and mode in loader_params:
            params = loader_params[mode]
            load_kwargs = {k: v for k, v in kwargs.items() if k in params}
        try:
            loaded_value = loader(value, **load_kwargs)
        except LoadError:
            raise
        except get_loader_exceptions(mode) as ex:
            raise LoadError(load_error_message(mode, value, ex)) from ex

    if not simple_types and isinstance(loaded_value, (int, float, bool, str)):
        loaded_value = value

    return loaded_value


def load_config_value(content: str, file_path: Any, **kwargs):
    """Loads the content of a config file with the mode given by :func:`get_config_mode`.

    Raises:
        ConfigLoadError: If the content fails to load, or for a Jsonnet file in an ``extension_or_*`` mode other
            than ``extension_or_jsonnet``.
    """
    # A UTF-8 BOM is not part of the config content: editors on Windows add one, and the YAML loader skips it while
    # the JSON and TOML loaders reject it, so drop it here for every mode.
    content = content.removeprefix("\ufeff")
    parser_mode = get_parser_mode()
    extension = get_config_extension(file_path)
    if is_extension_mode(parser_mode) and base_parser_mode(parser_mode) != "jsonnet":
        if extension in jsonnet_extensions:
            raise ConfigLoadError(
                f"Files with extension {extension} are not loaded with parser_mode={parser_mode!r}, since Jsonnet "
                "can read files and use unlimited resources. If configs are trusted, "
                "use parser_mode='extension_or_jsonnet'."
            )
    mode = get_config_mode(file_path)
    with parser_context(load_value_mode=mode):
        try:
            return load_value(content, **kwargs)
        except (LoadError, MissingPackageError) as ex:
            message = str(ex)
            if mode == "json_or_yaml" and not pyyaml_available and extension_formats.get(extension) == "yaml":
                message += f"\nTo parse it as YAML, PyYAML is required, {install_extra_hint('yaml')}"
            raise ConfigLoadError(message) from ex


def load_basic_type_value(value: str):
    """Loads a value given for a basic type with the loader of the current mode, keeping it as is if it fails."""
    if value.strip() == "":
        return value
    try:
        return load_value(value, simple_types=True)
    except get_loader_exceptions():
        return value


dump_yaml_kwargs = {
    "default_flow_style": False,
    "allow_unicode": True,
    "sort_keys": False,
}

dump_json_kwargs = {
    "ensure_ascii": False,
    "sort_keys": False,
}


def replace_unset(data):
    """Recursively replaces Unset sentinel values with the serialized string ``"==UNSET=="``."""
    if get_parsing_setting("unset_sentinel") is None:
        return data
    if data is Unset:
        return Unset._SERIALIZED
    if isinstance(data, dict):
        return {k: replace_unset(v) for k, v in data.items()}
    return data


def get_yaml_default_dumper():
    global yaml_default_dumper
    if yaml_default_dumper:
        return yaml_default_dumper

    yaml = import_pyyaml("the YAML dumper")

    class DefaultDumper(yaml.SafeDumper):
        pass

    def represent_str(dumper, data):
        # literal block style for multiline strings, unless not representable as such
        style = "|" if "\n" in data else None
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)

    DefaultDumper.add_representer(str, represent_str)

    # quote strings that the loader would resolve as numbers, e.g. "1e2" as a float
    number_tags = {"tag:yaml.org,2002:int", "tag:yaml.org,2002:float"}
    for first, resolvers in get_yaml_default_loader().yaml_implicit_resolvers.items():
        for tag, regexp in resolvers:
            if tag in number_tags:
                DefaultDumper.add_implicit_resolver(tag, regexp, [first])

    yaml_default_dumper = DefaultDumper
    return yaml_default_dumper


def yaml_dump(data):
    yaml = import_pyyaml("the YAML dumper")
    return yaml.dump(data, Dumper=get_yaml_default_dumper(), **dump_yaml_kwargs)


def yaml_comments_dump(data, parser, with_help=True, provenance=None):
    dump = dumpers["yaml"](data)
    formatter_class = create_help_formatter_with_comments(parser.formatter_class)
    formatter = formatter_class(parser.prog)
    return formatter.add_yaml_comments(dump, with_help, provenance)


def json_compact_dump(data):
    import json

    return json.dumps(data, separators=(",", ":"), **dump_json_kwargs)


def json_indented_dump(data):
    import json

    return json.dumps(data, indent=2, **dump_json_kwargs) + "\n"


def toml_dump(data):
    toml_dumps = import_toml_dumps("the TOML dumper")
    return toml_dumps(data)


dumpers: dict[str, Callable] = {
    "yaml": yaml_dump,
    "json": json_indented_dump,
    "json_compact": json_compact_dump,
    "json_indented": json_indented_dump,
    "toml": toml_dump,
    "jsonnet": json_indented_dump,
}
if ruamel_support:
    dumpers["yaml_comments"] = yaml_comments_dump

comment_prefix: dict[str, str] = {
    "yaml": "# ",
    "yaml_comments": "# ",
    "jsonnet": "// ",
    "toml": "# ",
}


def check_valid_dump_format(dump_format: str):
    if dump_format not in {"parser_mode"}.union(set(dumpers)):
        raise ValueError(f'Unknown output format "{dump_format}".')


def dump_using_format(
    parser: ArgumentParser,
    data: dict,
    dump_format: str,
    with_comments: bool = False,
    provenance: dict | None = None,
) -> str:
    if dump_format == "parser_mode":
        mode = base_parser_mode(parser.parser_mode)
        if mode in dumpers:
            dump_format = mode
        elif mode.startswith("omegaconf") or (mode == "json_or_yaml" and pyyaml_available):
            dump_format = "yaml"
        else:
            dump_format = "json"
    if with_comments or provenance is not None:
        if f"{dump_format}_comments" not in dumpers:
            if dump_format == "yaml":
                raise ValueError(
                    f"ruamel.yaml is required for dumping YAML with comments, {install_extra_hint('ruamel')}"
                )
            raise ValueError(f"Dumping with comments is not supported for format '{dump_format}'.")
        dump_format = f"{dump_format}_comments"
    data = replace_unset(data)
    if dump_format.endswith("_comments"):
        # help comments are also added when a comments format is given directly
        dump = dumpers[dump_format](data, parser, with_comments or provenance is None, provenance)
    else:
        dump = dumpers[dump_format](data)
    if parser.dump_header and comment_prefix.get(dump_format):
        prefix = comment_prefix[dump_format]
        header = "\n".join(prefix + line for line in parser.dump_header)
        dump = f"{header}\n{dump}"
    return dump


def set_loader(
    mode: str,
    loader_fn: Callable[[str], Any],
    exceptions: tuple[type[Exception], ...] = (),
    json_superset: bool = True,
):
    """Sets the loader function used when parsing with a given mode.

    The ``loader_fn`` function must accept a single ``str`` parameter and
    return any of the basic types {str, bool, int, float, list, dict, None}.

    Args:
        mode: The parser mode for which to set the loader. Example: ``yaml``.
        loader_fn: The loader function to set. Example: ``yaml.safe_load``.
        exceptions: Exceptions that the loader raises when loading fails, so that they are reported as
            parsing errors. Example: ``(yaml.YAMLError,)``.
        json_superset: Whether the loader can load JSON data.
    """
    loaders[mode] = loader_fn
    loader_exceptions[mode] = exceptions
    loader_json_superset[mode] = json_superset
    params = set(list(inspect.signature(loader_fn).parameters)[1:])
    if params:
        loader_params[mode] = params


def get_loader(mode: str):
    """Returns the current loader function for a given mode.

    Args:
        mode: The parser mode, e.g. ``yaml``.

    Raises:
        KeyError: If there is no loader for the mode.
    """
    return loaders[mode]


def set_dumper(format_name: str, dumper_fn: Callable[[Any], str]):
    """Sets the dumping function for a given format name.

    Args:
        format_name: Name to use for dumping with this function. Example: ``yaml_custom``.
        dumper_fn: The dumper function to set. Example: ``yaml.safe_dump``.
    """
    dumpers[format_name] = dumper_fn


def set_omegaconf_loader(mode="omegaconf"):
    if omegaconf_support and mode not in loaders:
        from ._optionals import get_omegaconf_loader

        loader = get_omegaconf_loader(mode)
        set_loader(mode, loader, get_loader_exceptions("yaml"))


set_loader("jsonnet", jsonnet_load, get_loader_exceptions("jsonnet"))


def create_help_formatter_with_comments(formatter_class: type[HelpFormatter]) -> type[HelpFormatter]:
    """Creates a dynamic class that combines a formatter with YAML comment functionality.

    Args:
        formatter_class: The base formatter class to extend.

    Returns:
        A new class that inherits from both the formatter and YAMLCommentFormatter.
    """
    from ._formatters import YAMLCommentFormatter

    class DynamicHelpFormatter(formatter_class):  # type: ignore[valid-type,misc]
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._yaml_formatter = YAMLCommentFormatter(self)

        def add_yaml_comments(self, cfg: str, with_help: bool = True, provenance: dict | None = None) -> str:
            """Adds help text and/or provenance as yaml comments."""
            return self._yaml_formatter.add_yaml_comments(cfg, with_help, provenance)

    return DynamicHelpFormatter
