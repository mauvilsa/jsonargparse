"""Code related to optional dependencies."""

import ast
import builtins
import inspect
import io
import os
import re
import sys
import textwrap
import tokenize
from contextlib import contextmanager
from copy import deepcopy
from importlib.metadata import version
from importlib.util import find_spec
from typing import Any, Union

pyyaml_available = bool(find_spec("yaml"))
toml_load_available = bool(find_spec("tomllib") or find_spec("tomli"))
toml_dump_available = bool(find_spec("tomli_w"))
typing_extensions_support = find_spec("typing_extensions") is not None
typeshed_client_support = find_spec("typeshed_client") is not None
jsonschema_support = find_spec("jsonschema") is not None
jsonnet_support = find_spec("_jsonnet") is not None
url_support = find_spec("requests") is not None
docstring_parser_support = find_spec("docstring_parser") is not None
fsspec_support = find_spec("fsspec") is not None
ruamel_support = bool(find_spec("ruamel") and find_spec("ruamel.yaml"))
omegaconf_support = find_spec("omegaconf") is not None
attrs_support = find_spec("attrs") is not None

_config_read_mode = "fr"
_docstring_parse_options = {
    "style": None,
    "attribute_docstrings": False,
}


def typing_extensions_import(name):
    if typing_extensions_support:
        return getattr(__import__("typing_extensions"), name, False)
    else:
        return getattr(__import__("typing"), name, False)


def capture_typing_extension_shadows(typehint, name: str, *collections) -> None:
    """
    Ensure different origins for types in typing_extensions are captured.
    """
    if (typehint is False or getattr(typehint, "__module__", None) == "typing_extensions") and hasattr(
        __import__("typing"), name
    ):
        for collection in collections:
            collection.add(getattr(__import__("typing"), name))


def final(cls):
    """Decorator to make a class final, i.e. it shouldn't be subclassed.

    Same as ``typing.final``, but ensures that ``__final__`` is set, which is
    what :func:`.is_final_class` checks.
    """
    setattr(cls, "__final__", True)
    return cls


def is_compatible_final(final) -> bool:
    @final
    class FinalClass:
        pass

    return getattr(FinalClass, "__final__", False)  # __final__ available in stdlib from python 3.11


fallback_final = final
stdlib_final = typing_extensions_import("final")
if stdlib_final and is_compatible_final(stdlib_final) and "SPHINX_BUILD" not in os.environ:
    final = stdlib_final


def import_typeshed_client():
    if typeshed_client_support:
        import typeshed_client

        return typeshed_client
    else:
        return __import__("argparse").Namespace(ImportedInfo=object, ModulePath=object, Resolver=object)


class UndefinedException(Exception):
    pass


def get_jsonschema_exceptions():
    from jsonschema.exceptions import ValidationError

    return (ValidationError,)


class MissingPackageError(ImportError):
    """Raised when an optional dependency is required but not installed."""


def install_extra_hint(extra: str) -> str:
    return f'install with e.g. pip install "jsonargparse[{extra}]"'


@contextmanager
def missing_package_raise(package, importer, extra):
    try:
        yield None
    except ImportError as ex:
        raise MissingPackageError(
            f"{package} package is required by {importer}, {install_extra_hint(extra)} :: {ex}"
        ) from ex


def import_pyyaml(importer):
    with missing_package_raise("PyYAML", importer, "yaml"):
        import yaml
    return yaml


def import_toml_loads(importer):
    if find_spec("tomllib"):
        import tomllib

        return tomllib.loads, tomllib.TOMLDecodeError
    else:
        with missing_package_raise("tomli", importer, "toml"):
            import tomli

        return tomli.loads, tomli.TOMLDecodeError


def import_toml_dumps(importer):
    with missing_package_raise("tomli-w", importer, "toml"):
        import tomli_w
    return tomli_w.dumps


def import_jsonschema(importer):
    with missing_package_raise("jsonschema", importer, "jsonschema"):
        import jsonschema
    return jsonschema, jsonschema.Draft7Validator


def import_jsonnet(importer):
    with missing_package_raise("jsonnet", importer, "jsonnet"):
        import _jsonnet
    return _jsonnet


def import_requests(importer):
    with missing_package_raise("requests", importer, "urls"):
        import requests
    return requests


def import_docstring_parser(importer):
    with missing_package_raise("docstring-parser", importer, "docstrings"):
        import docstring_parser
    return docstring_parser


def import_fsspec(importer):
    with missing_package_raise("fsspec", importer, "fsspec"):
        import fsspec
    return fsspec


def import_ruamel(importer):
    with missing_package_raise("ruamel.yaml", importer, "ruamel"):
        import ruamel.yaml
    return ruamel.yaml


def import_omegaconf(importer):
    with missing_package_raise("omegaconf", importer, "omegaconf"):
        import omegaconf
    return omegaconf


def _set_config_read_mode(
    urls_enabled: bool | None = None,
    fsspec_enabled: bool | None = None,
):
    """Enables/disables optional config read modes.

    Args:
        urls_enabled: Whether to read config files from URLs using requests package. ``None`` keeps it unchanged.
        fsspec_enabled: Whether to read config files from fsspec supported file systems. ``None`` keeps it unchanged.
    """
    imports = {
        "u": (import_requests, "config_read_mode_urls_enabled"),
        "s": (import_fsspec, "config_read_mode_fsspec_enabled"),
    }

    def update_mode(flag, enabled):
        global _config_read_mode
        if enabled is None:
            return
        if enabled:
            import_package, setting = imports[flag]
            import_package(setting)
            if flag not in _config_read_mode:
                _config_read_mode = _config_read_mode.replace("f", "f" + flag)
        else:
            _config_read_mode = _config_read_mode.replace(flag, "")

    update_mode("u", urls_enabled)
    update_mode("s", fsspec_enabled)


def _get_config_read_mode() -> str:
    """Returns the current config reading mode."""
    return _config_read_mode


def _set_docstring_parse_options(style=None, attribute_docstrings: bool | None = None):
    """Sets options for docstring parsing.

    Args:
        style (docstring_parser.DocstringStyle): The docstring style to expect.
        attribute_docstrings: Whether to parse attribute docstrings (slower).
    """
    global _docstring_parse_options
    dp = import_docstring_parser("the docstring parsing settings")
    if style is not None:
        if not isinstance(style, dp.DocstringStyle):
            raise ValueError(f"Expected style to be of type {dp.DocstringStyle}.")
        _docstring_parse_options["style"] = style
    if attribute_docstrings is not None:
        if not isinstance(attribute_docstrings, bool):
            raise ValueError("Expected attribute_docstrings to be boolean.")
        _docstring_parse_options["attribute_docstrings"] = attribute_docstrings


def get_docstring_parse_options():
    if _docstring_parse_options["style"] is None:
        dp = import_docstring_parser("docstring parsing")
        _docstring_parse_options["style"] = dp.DocstringStyle.AUTO
    return _docstring_parse_options


def parse_docstring(component, params=False, logger=None):
    from ._common import get_partial_method

    dp = import_docstring_parser("docstring parsing")
    options = get_docstring_parse_options()
    partial_method = get_partial_method(component)
    if partial_method:
        component = partial_method.func  # documented by the function that it binds
    attribute_docstrings = params and options["attribute_docstrings"]
    if hasattr(dp, "try_parse"):  # docstring-parser>=1, keeps what is possible to parse
        result = dp.try_parse(component.__doc__, style=options["style"])
        if result.problems and logger:
            problems = "; ".join(f"line {p.line}: {p.message}" for p in result.problems)
            logger.debug(f"Failed parsing docstring for {component}: {problems}")
        if attribute_docstrings and inspect.isclass(component):
            dp.attrdoc.add_attribute_docstrings(component, result.docstring)
        return result.docstring
    try:
        if attribute_docstrings:
            return dp.parse_from_object(component, style=options["style"])
        else:
            return dp.parse(component.__doc__, style=options["style"])
    except (ValueError, dp.ParseError) as ex:
        if logger:
            logger.debug(f"Failed parsing docstring for {component}: {ex}")
    return None


# modules of base classes that only provide machinery, e.g. object, abc.ABC,
# typing.Generic, enum.Enum, pydantic.BaseModel, whose docstrings describe
# themselves instead of the parameters of the derived classes
docstring_skip_modules = {"abc", "attr", "attrs", "builtins", "enum", "pydantic", "typing", "typing_extensions"}


def is_docstring_base_source(cls) -> bool:
    """Whether a base class can have docstrings that document the parameters of its subclasses."""
    return cls.__module__.split(".", 1)[0] not in docstring_skip_modules


def get_mro_doc_sources(cls) -> list:
    """Docstring sources for a class, from the most base class to the class itself."""
    bases = [b for b in inspect.getmro(cls)[1:] if is_docstring_base_source(b)]
    return bases[::-1] + [cls]


def get_attribute_doc_comments(cls, logger=None) -> dict[str, str]:
    """Descriptions of class attributes from Sphinx style ``#:`` comments, either
    in the lines right before the attribute or at the end of its statement."""
    comments = {}  # line number -> (comment text, whether the comment is alone in its line)
    try:
        # inside a block so that it is valid independent of how nested the class is
        source = "if True:\n" + textwrap.indent(inspect.getsource(cls), " ")
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.COMMENT and token.string.startswith("#:"):
                comments[token.start[0]] = (token.string[2:].strip(), not token.line[: token.start[1]].strip())
        body = ast.parse(source).body[0].body[0].body  # type: ignore[attr-defined]
    except (AttributeError, OSError, SyntaxError, TypeError, tokenize.TokenError) as ex:
        if logger:
            logger.debug(f"Failed getting attribute doc comments for {cls}: {ex}")
        return {}
    last_in_line = {node.end_lineno: node for node in body}
    first_in_line = {node.lineno: node for node in reversed(body)}
    docs = {}
    for node in body:
        target = node.target if isinstance(node, ast.AnnAssign) else getattr(node, "targets", [None])[0]
        if not isinstance(target, ast.Name):
            continue
        comment, alone = (
            comments.get(node.end_lineno, ("", True)) if last_in_line[node.end_lineno] is node else ("", True)
        )
        if alone and first_in_line[node.lineno] is node:  # no comment at the end, so look for comment lines before
            lines: list[str] = []
            line_num = node.lineno - 1
            while comments.get(line_num, ("", False))[1]:
                lines.insert(0, comments[line_num][0])
                line_num -= 1
            comment = "\n".join(lines)
        if comment:
            docs[target.id] = comment
    return docs


def parse_docs(component, parent, logger):
    from ._common import get_generic_origin, get_parsing_setting

    # a subscripted generic, e.g. Strategy[int], is documented by the class that it stands for
    component = get_generic_origin(component)
    parent = get_generic_origin(parent)
    if inspect.isclass(parent) and component.__name__ == "__init__":
        # base classes first, so that descriptions in derived classes take precedence
        doc_sources = get_mro_doc_sources(parent)[:-1] + [component, parent]
    elif inspect.isclass(component):
        doc_sources = get_mro_doc_sources(component)
    else:
        doc_sources = [component]
    docs = {}
    for src in doc_sources:
        if inspect.isclass(src) and get_parsing_setting("parse_attribute_doc_comments"):
            docs.update(get_attribute_doc_comments(src, logger))
        doc = parse_docstring(src, params=True, logger=logger) if docstring_parser_support else None
        if doc:
            # in docstring-parser>=1 attributes are not in params, and params take precedence
            for param in getattr(doc, "attrs", []) + doc.params:
                if param.description:
                    docs[param.arg_name] = param.description
    return docs


def get_component_docstring(function_or_class, method_name=None, logger=None):
    from ._common import get_generic_origin, get_partial_method

    function_or_class = get_generic_origin(function_or_class)  # e.g. Strategy[int] documented by Strategy
    if docstring_parser_support:
        if inspect.isclass(function_or_class) and not method_name:
            # nearest short description in the mro, since a derived class often inherits the constructor
            for cls in get_mro_doc_sources(function_or_class)[::-1]:
                docstring = parse_docstring(cls, params=False, logger=logger)
                if docstring and docstring.short_description:
                    return docstring
                init = cls.__dict__.get("__init__")
                if init is not None and not get_partial_method(init):
                    # the class defines its own constructor, so base classes don't describe it
                    docstring = parse_docstring(init, params=False, logger=logger)
                    return docstring
            return None
        component = function_or_class
        if inspect.isclass(function_or_class):
            component = getattr(function_or_class, method_name)
        return parse_docstring(component, params=False, logger=logger)
    return None


def get_doc_short_description(function_or_class, method_name=None, logger=None):
    docstring = get_component_docstring(function_or_class, method_name, logger)
    return docstring.short_description if docstring else None


def get_omegaconf_loader(mode):
    """Returns a yaml loader function based on OmegaConf which supports variable interpolation."""
    import io

    from ._loaders_dumpers import yaml_load

    OmegaConf = import_omegaconf(f"parser_mode={mode}").OmegaConf

    assert mode in {"omegaconf", "omegaconf+"}

    if mode == "omegaconf+":
        from ._common import get_parsing_setting

        def omegaconf_plus_load(value):
            value = yaml_load(value)
            if isinstance(value, dict) and get_parsing_setting("omegaconf_absolute_to_relative_paths"):
                value = omegaconf_absolute_to_relative_paths(value)
            return value

        return omegaconf_plus_load

    def omegaconf_load(value):
        value_pyyaml = yaml_load(value)
        if isinstance(value_pyyaml, (str, int, float, bool)) or value_pyyaml is None:
            return value_pyyaml
        value_omegaconf = OmegaConf.to_object(OmegaConf.load(io.StringIO(value)))
        str_ref = dict.fromkeys([value], None)
        return value_pyyaml if value_omegaconf == str_ref else value_omegaconf

    return omegaconf_load


def omegaconf_apply(parser, cfg):
    if "${" not in str(cfg):
        return cfg

    OmegaConf = import_omegaconf("parser_mode=omegaconf+").OmegaConf

    from ._common import parser_context
    from ._namespace import copy_provenance

    with parser_context(path_dump_preserve_relative=True):
        cfg_dict = parser.dump(cfg, skip_validation=True, skip_unset=False, skip_link_targets=False)
    cfg_omegaconf = OmegaConf.create(cfg_dict)
    cfg_dict = OmegaConf.to_container(cfg_omegaconf, resolve=True)
    cfg_resolved = parser._apply_actions(cfg_dict)
    copy_provenance(cfg, cfg_resolved)  # an interpolated value comes from where the interpolation is
    return cfg_resolved


def omegaconf_tokenize(path: str) -> list[str]:
    """Very small tokenizer: 'a.b[0].c' -> ['a','b','0','c']."""
    return [t for t in path.replace("]", "").replace("[", ".").split(".") if t]


def omegaconf_tokens_to_path(tokens: list[str]) -> str:
    """Render tokens back to a normalized path: ['a','0','b'] -> 'a[0].b'."""
    s = ""
    for t in tokens:
        if t.isdigit():
            s += f"[{t}]"
        else:
            s += ("" if s == "" else ".") + t
    return s


def omegaconf_absolute_to_relative_paths(data: dict) -> dict:
    """
    Return a new nested dict/list where absolute ${...} interpolations
    are rewritten to relative form from the node where they appear.
    """
    data = deepcopy(data)

    regex_absolute_path = re.compile(r"\$\{([a-zA-Z][a-zA-Z0-9[\]_.]*)\}")

    def _walk(node, current_path: list[str | int]):
        if isinstance(node, dict):
            return {k: _walk(v, current_path + [k]) for k, v in node.items()}
        if isinstance(node, list):
            return [_walk(v, current_path + [i]) for i, v in enumerate(node)]

        if isinstance(node, str):

            def _replace(m: re.Match) -> str:
                dst_tokens = omegaconf_tokenize(m.group(1))
                # compute common prefix length
                i = 0
                while i < len(current_path) and i < len(dst_tokens) and str(current_path[i]) == dst_tokens[i]:
                    i += 1
                up = max(1, len(current_path) - i)
                dots = "." * up
                down = omegaconf_tokens_to_path(dst_tokens[i:])
                return "${" + dots + down + "}"

            return regex_absolute_path.sub(_replace, node)

        return node

    return _walk(data, [])


annotated_alias = typing_extensions_import("_AnnotatedAlias")


def is_annotated(typehint: type) -> bool:
    return annotated_alias and isinstance(typehint, annotated_alias)


def get_annotated_base_type(typehint: type) -> type:
    return typehint.__origin__  # type: ignore[attr-defined]


def is_annotated_doc(meta) -> bool:
    """Whether metadata of an ``Annotated`` is a ``Doc``, e.g. ``typing_extensions.Doc``."""
    return type(meta).__name__ == "Doc" and isinstance(getattr(meta, "documentation", None), str)


def strip_annotated_doc(typehint) -> tuple[Any, str | None]:
    """Removes the ``Doc`` metadata of an ``Annotated``, returning the type and the last description."""
    metadata = typehint.__metadata__ if is_annotated(typehint) else ()
    docs = [m.documentation for m in metadata if is_annotated_doc(m)]
    if not docs:
        return typehint, None
    rest = tuple(m for m in metadata if not is_annotated_doc(m))
    base = typehint.__origin__
    return (typing_extensions_import("Annotated")[(base, *rest)] if rest else base), docs[-1]


type_alias_type = typing_extensions_import("TypeAliasType")
if sys.version_info >= (3, 12):
    from typing import TypeAliasType as typing_type_alias_type
else:
    typing_type_alias_type = None


def _is_alias_type(typehint: Any) -> bool:
    return bool(
        (type_alias_type and isinstance(typehint, type_alias_type))
        or (typing_type_alias_type and isinstance(typehint, typing_type_alias_type))  # type: ignore[truthy-function]
    )


def is_alias_type(typehint: Any) -> bool:
    """Whether a type hint is a TypeAliasType, including a subscripted generic one.

    A subscripted generic alias, e.g. ``Alias[int]`` for ``type Alias[T] = list[T]``,
    is a generic alias whose origin is the TypeAliasType.
    """
    return _is_alias_type(typehint) or _is_alias_type(getattr(typehint, "__origin__", None))


def get_alias_origin(typehint: Any) -> Any:
    """Returns the TypeAliasType of an alias, i.e. without what a generic one is subscripted with."""
    origin = getattr(typehint, "__origin__", None)
    # the origin is checked first, since in python<3.11 a subscripted alias is also an instance of TypeAliasType
    return origin if _is_alias_type(origin) else typehint


resolved_string_alias_values: dict = {}


def resolve_string_alias_value(alias: Any) -> Any:
    """Resolves the value of an alias given as a string, e.g. ``TypeAliasType("A", "int | list[A]")``.

    The string is evaluated in the namespace of the module where the alias is defined, like type checkers and
    pydantic do. When it fails to resolve, the string is returned, making the type unvalidated. Only successful
    resolutions are cached, since a name that is missing could be defined later.
    """
    if alias in resolved_string_alias_values:
        return resolved_string_alias_values[alias]
    from ._typehints import resolve_module_annotations

    type_params = {p.__name__: p for p in getattr(alias, "__type_params__", None) or ()}
    value = resolve_module_annotations(alias.__module__, {"value": alias.__value__}, type_params)["value"]
    if not isinstance(value, str):
        resolved_string_alias_values[alias] = value
    return value


def get_alias_target(typehint: Any) -> Any:
    """Returns what an alias stands for, with the type parameters of a generic alias resolved.

    A subscripted generic alias substitutes its type parameters with the types that
    it is subscripted with. An unsubscripted one replaces them by what they stand
    for, i.e. their default, constraints or bound, the same as any other TypeVar.
    """
    alias = get_alias_origin(typehint)
    target = alias.__value__
    if isinstance(target, str):
        target = resolve_string_alias_value(alias)
    type_params = getattr(alias, "__type_params__", None)
    if not type_params:
        return target
    from ._typehints import replace_type_vars, substitute_type_vars

    args = getattr(typehint, "__args__", None) or ()
    return replace_type_vars(substitute_type_vars(target, dict(zip(type_params, args))))


sentinel_types = tuple(t for t in (typing_extensions_import("Sentinel"), getattr(builtins, "sentinel", None)) if t)


def is_sentinel(value: Any) -> bool:
    """Whether a value is a PEP 661 sentinel, which can be used as a type that only accepts itself."""
    return isinstance(value, sentinel_types)


def is_new_type(typehint: Any) -> bool:
    """Whether a type hint is a ``NewType``, which stands for its supertype."""
    # NewType is a class since python 3.10, thus an instance check identifies one
    return isinstance(typehint, __import__("typing").NewType)


def get_new_type_supertype(typehint: Any) -> Any:
    """Returns the type that a ``NewType`` stands for, i.e. the second argument given to it."""
    return typehint.__supertype__


LiteralString = typing_extensions_import("LiteralString")
literal_string_types = {LiteralString}
capture_typing_extension_shadows(LiteralString, "LiteralString", literal_string_types)


def is_literal_string(typehint: Any) -> bool:
    """Whether a type hint is ``LiteralString``, which stands for ``str`` at runtime.

    Compared by identity, since a special form is not necessarily hashable.
    """
    return any(typehint is literal_string for literal_string in literal_string_types)


def get_pydantic_support() -> int:
    support = "0"
    if find_spec("pydantic"):
        support = version("pydantic")
    return int(support.split(".", 1)[0])


pydantic_support = get_pydantic_support()


def get_pydantic_supports_field_init() -> bool:
    if find_spec("pydantic"):
        support = version("pydantic")
        major, minor = tuple(int(x) for x in support.split(".")[:2])
        return major > 2 or (major == 2 and minor >= 6)
    return False


pydantic_supports_field_init = get_pydantic_supports_field_init()


def is_pydantic_model(class_type) -> int:
    if pydantic_support:
        classes = inspect.getmro(class_type) if pydantic_support and inspect.isclass(class_type) else []
        for cls in classes:
            if getattr(cls, "__module__", "").startswith("pydantic") and getattr(cls, "__name__", "") == "BaseModel":
                import pydantic

                if issubclass(cls, pydantic.BaseModel):
                    return pydantic_support
                elif pydantic_support > 1 and issubclass(cls, pydantic.v1.BaseModel):
                    return 1
    return 0


def is_attrs_class(class_type) -> bool:
    if attrs_support:
        import attrs

        if attrs.has(class_type):
            return True
    return False


def get_module(value):
    return getattr(type(value), "__module__", "").split(".", 1)[0]


def is_annotated_validator(typehint: type) -> bool:
    from ._util import get_typehint_origin

    return (
        pydantic_support > 1
        and is_annotated(typehint)
        and any(get_module(m) in {"pydantic", "annotated_types"} for m in typehint.__metadata__)  # type: ignore[attr-defined]
        and get_typehint_origin(typehint.__origin__) != Union  # type: ignore[attr-defined]
    )


def validate_annotated(value, typehint: type):
    from pydantic import TypeAdapter

    return TypeAdapter(typehint).validate_python(value)


def get_pydantic_path_type(typehint) -> str | None:
    """Returns the path type of pydantic's ``FilePath`` ("file"), ``DirectoryPath`` ("dir") and
    ``NewPath`` ("new") types, or None if the typehint is not one of them."""
    if is_annotated_validator(typehint):
        for metadata in typehint.__metadata__:
            metadata_class = type(metadata)
            if metadata_class.__module__ == "pydantic.types" and metadata_class.__name__ == "PathType":
                return metadata.path_type
    return None


def pydantic_model_accepts_extra(class_type) -> bool:
    """Whether class_type is a pydantic model with ``extra`` set to ``"allow"`` or ``"ignore"``."""
    pydantic_model = is_pydantic_model(class_type)
    if not pydantic_model:
        return False
    if pydantic_model > 1:
        extra = class_type.model_config.get("extra")
    else:  # v1 configs inherit extra=ignore, so only what the model defines counts
        configs = class_type.__config__.__mro__[:-2]  # excludes pydantic's BaseConfig and object
        extra = next((c.__dict__["extra"] for c in configs if "extra" in c.__dict__), None)
    return getattr(extra, "value", extra) in {"allow", "ignore"}


def get_pydantic_extra_fields(value) -> dict:
    """Returns the extra fields kept by a model instance, which only happens for ``extra="allow"``."""
    pydantic_model = is_pydantic_model(type(value))
    if not pydantic_model or not pydantic_model_accepts_extra(type(value)):
        return {}
    if pydantic_model > 1:
        return dict(value.__pydantic_extra__ or {})
    return {k: v for k, v in vars(value).items() if k not in value.__fields__}
