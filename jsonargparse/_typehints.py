"""Action to support type hints."""

import ast
import builtins
import inspect
import os
import re
import sys
import typing
from argparse import ArgumentError
from collections import ChainMap, Counter, OrderedDict, abc, defaultdict, deque
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from copy import copy, deepcopy
from enum import Enum
from functools import partial, reduce
from importlib import import_module
from importlib.util import find_spec
from operator import or_
from types import FunctionType, GenericAlias, MappingProxyType, ModuleType, UnionType
from typing import (
    AbstractSet,
    Any,
    Callable,
    Collection,
    Container,
    Deque,
    Dict,
    ForwardRef,
    FrozenSet,
    Iterable,
    Iterator,
    List,
    Literal,
    Mapping,
    MutableMapping,
    MutableSequence,
    MutableSet,
    NamedTuple,
    NoReturn,
    Reversible,
    Sequence,
    Set,
    Tuple,
    Type,
    TypedDict,
    TypeVar,
    Union,
    get_args,
)

from ._actions import (
    Action,
    ActionConfigFile,
    ActionFail,
    _ActionHelpClassPath,
    _ActionPrintConfig,
    _is_action_value_list,
    remove_actions,
)
from ._common import (
    ImportDenied,
    _UnsetType,
    cast_int,
    check_import_path,
    command_line_source,
    config_schema_key,
    denying_import_path_entry,
    get_generic_origin,
    get_parsing_setting,
    get_unaliased_type,
    is_generic_class,
    is_instance,
    is_subclass,
    is_subclasses_disabled,
    is_unpack_typehint,
    lenient_check,
    nested_links,
    parent_parser,
    parse_logger,
    parser_context,
    validating_values,
)
from ._instantiation import bind_call, get_class_instantiator
from ._loaders_dumpers import (
    ConfigLoadError,
    base_parser_mode,
    get_loader_exceptions,
    get_parser_mode,
    load_basic_type_value,
    load_config_value,
    load_value,
)
from ._namespace import (
    Namespace,
    ValueSource,
    copy_provenance,
    fill_provenance,
    get_prior_init_args_mark,
    get_provenance,
    mark_prior_init_args,
    set_implicit_source,
    subclasses_disabled_meta_key,
    value_source_context,
)
from ._optionals import (
    capture_typing_extension_shadows,
    get_alias_origin,
    get_alias_target,
    get_new_type_supertype,
    is_alias_type,
    is_annotated,
    is_annotated_validator,
    is_literal_string,
    is_new_type,
    is_sentinel,
    typing_extensions_import,
    validate_annotated,
)
from ._paths import Path, disable_remote_relative_paths, path_dir_context
from ._required import clear_required
from ._subcommands import find_action, find_parent_action, parse_kwargs
from ._type_checking import ArgumentParser
from ._util import (
    ComposedConfig,
    NestedArg,
    NoneType,
    canonical_import_path,
    config_file_context,
    get_code_given_class_path,
    get_import_path,
    get_typehint_origin,
    import_object,
    indent_text,
    iter_to_set_str,
    load_config_path_context,
    object_path_serializer,
    parse_value_or_config,
    resolve_config_includes,
    warning,
)
from .typing import _LazyInitBaseClass, get_registered_type, is_pydantic_type, is_secret_type

NoExtraItems = typing_extensions_import("NoExtraItems")
NotRequired = typing_extensions_import("NotRequired")
ReadOnly = typing_extensions_import("ReadOnly")
Required = typing_extensions_import("Required")
_TypedDictMeta = typing_extensions_import("_TypedDictMeta")
Unpack = typing_extensions_import("Unpack")
get_type_hints = typing_extensions_import("get_type_hints")


def _capture_typing_extension_shadows(name: str, *collections) -> None:
    """
    Ensure different origins for types in typing_extensions are captured.
    """
    current_module = sys.modules[__name__]
    typehint = getattr(current_module, name)
    return capture_typing_extension_shadows(typehint, name, *collections)


root_types = {
    str,
    int,
    float,
    bool,
    Any,
    object,
    Literal,
    Type,
    type,
    Union,
    List,
    list,
    Deque,
    deque,
    Collection,
    Container,
    Iterable,
    Iterator,
    Reversible,
    Sequence,
    MutableSequence,
    abc.Collection,
    abc.Container,
    abc.Iterable,
    abc.Iterator,
    abc.Reversible,
    abc.Sequence,
    abc.MutableSequence,
    Tuple,
    tuple,
    Set,
    FrozenSet,
    set,
    frozenset,
    AbstractSet,
    MutableSet,
    abc.Set,
    abc.MutableSet,
    Dict,
    dict,
    Mapping,
    MutableMapping,
    abc.Mapping,
    abc.MutableMapping,
    MappingProxyType,
    OrderedDict,
    Counter,
    ChainMap,
    abc.Hashable,
    abc.Sized,
    Callable,
    abc.Callable,
    ModuleType,
    UnionType,
    GenericAlias,
    NotRequired,
    ReadOnly,
    Required,
}

leaf_types = {
    str,
    int,
    float,
    bool,
    NoneType,
}

leaf_or_root_types = leaf_types.union(root_types)

tuple_set_origin_types = {Tuple, tuple, Set, set, frozenset, AbstractSet, MutableSet, abc.Set, abc.MutableSet}
sequence_origin_types = {
    List,
    list,
    Deque,
    deque,
    Collection,
    Container,
    Iterable,
    Iterator,
    Reversible,
    Sequence,
    MutableSequence,
    abc.Collection,
    abc.Container,
    abc.Iterable,
    abc.Iterator,
    abc.Reversible,
    abc.Sequence,
    abc.MutableSequence,
}
mapping_origin_types = {
    Dict,
    dict,
    Mapping,
    MappingProxyType,
    MutableMapping,
    abc.Mapping,
    abc.MutableMapping,
    OrderedDict,
    Counter,
    ChainMap,
}
sequence_or_mapping_origin_types = sequence_origin_types.union(mapping_origin_types)
callable_origin_types = {Callable, abc.Callable}
structural_types = {abc.Hashable, abc.Sized}

literal_types = {Literal}
_capture_typing_extension_shadows("Literal", root_types, literal_types)

not_required_types = {NotRequired}
_capture_typing_extension_shadows("NotRequired", root_types, not_required_types)

required_types = {Required}
_capture_typing_extension_shadows("Required", root_types, required_types)
not_required_required_types = not_required_types.union(required_types)

read_only_types = {ReadOnly}
_capture_typing_extension_shadows("ReadOnly", root_types, read_only_types)
typed_dict_key_qualifiers = not_required_required_types.union(read_only_types)

typed_dict_types = {TypedDict}
_capture_typing_extension_shadows("TypedDict", typed_dict_types)

typed_dict_meta_types = {_TypedDictMeta}
_capture_typing_extension_shadows("_TypedDictMeta", typed_dict_meta_types)

no_extra_items_types = {NoExtraItems}
_capture_typing_extension_shadows("NoExtraItems", no_extra_items_types)

subclass_arg_parser: ContextVar = ContextVar("subclass_arg_parser")
allow_default_instance: ContextVar = ContextVar("allow_default_instance", default=False)
sub_defaults: ContextVar = ContextVar("sub_defaults", default=False)


def get_parse_optional_num_return() -> int:
    parser = __import__("argparse").ArgumentParser()
    parser.add_argument("--test")
    arg_parsed = parser._parse_optional("--test=x")
    return len(arg_parsed)


parse_optional_num_return = get_parse_optional_num_return()


def freeze(value):
    if isinstance(value, dict):
        return tuple(sorted(((k, freeze(v)) for k, v in value.items()), key=lambda item: repr(item[0])))
    if isinstance(value, set):
        return tuple(sorted((freeze(v) for v in value), key=repr))
    if isinstance(value, (list, tuple)):
        return tuple(freeze(v) for v in value)
    return value


_cached_class_parsers: dict[tuple, ArgumentParser] = {}


def cached_get_class_parser(*, val_class, sub_add_kwargs, skip_args, parent_parser, nested_links):
    if isinstance(val_class, str):
        val_class = import_object(val_class)
    parser_class = type(parent_parser)
    cache_key = (
        val_class,
        parser_class,
        parent_parser.parser_mode,
        freeze(sub_add_kwargs),
        freeze(skip_args),
        freeze(nested_links),
        get_parsing_setting("unset_sentinel"),
    )
    if cache_key in _cached_class_parsers:
        parser = _cached_class_parsers[cache_key]
        parser.logger = parent_parser.logger
        return parser

    kwargs = dict(sub_add_kwargs) if sub_add_kwargs else {}
    if skip_args:
        kwargs["skip"] = set(kwargs.get("skip") or ()) | set(skip_args)  # a new set, since kwargs is a shallow copy

    parser = parser_class(exit_on_error=False, logger=parent_parser.logger, parser_mode=parent_parser.parser_mode)
    remove_actions(parser, (ActionConfigFile, _ActionPrintConfig))
    if inspect.isclass(val_class) or inspect.isclass(get_typehint_origin(val_class)):
        parser.add_class_arguments(val_class, **kwargs)
    else:
        kwargs = {k: v for k, v in kwargs.items() if k != "instantiate"}
        parser.add_function_arguments(val_class, **kwargs)

    if "linked_targets" in kwargs:
        for key in kwargs["linked_targets"]:
            clear_required(parser, key)

    for link_kwargs in nested_links:
        parser.link_arguments(**link_kwargs)

    parser._inner_parser = True
    # the parser as a whole corresponds to val_class, like a group does for a nested key
    parser.group_class = val_class

    _cached_class_parsers[cache_key] = parser
    return parser


def strip_read_only(typehint):
    """Removes a top level ReadOnly wrapper, which only marks a TypedDict key as not mutable.

    Nothing is ever written back into a parsed TypedDict, so ReadOnly imposes no
    restriction and changes neither the type of a key nor its requiredness.
    """
    if get_typehint_origin(typehint) in read_only_types:
        assert len(typehint.__args__) == 1, "ReadOnly requires a single type argument"
        return typehint.__args__[0]
    return typehint


def strip_required_typehint(typehint, is_required: bool, source: str):
    """Removes top level Required/NotRequired and ReadOnly wrappers, checking the requiredness.

    The requiredness of an argument is already given by the argument itself, thus Required and
    NotRequired are only accepted as a redundant specification, failing when they disagree, and
    neither they nor ReadOnly are included in the type shown in the help.
    """
    typehint = strip_read_only(typehint)
    typehint_origin = get_typehint_origin(typehint)
    if typehint_origin not in not_required_required_types:
        return typehint
    expect_required = typehint_origin in required_types
    if is_required != expect_required:
        wrapper = "Required" if expect_required else "NotRequired"
        raise ValueError(
            f"Type {type_to_str(typehint)} given for {source}, but the argument is "
            f"{'required' if is_required else 'not required'}. {wrapper} is only accepted when the "
            f"argument is {'required' if expect_required else 'not required'}."
        )
    assert len(typehint.__args__) == 1, "(Not)Required requires a single type argument"
    return strip_read_only(typehint.__args__[0])


unset_not_supported_message = (
    "jsonargparse.Unset is only intended for checking whether a parsed value was not given, and not supported as a "
    "type or default. For a sentinel define one of your own, e.g. UNSET for x: int | UnsetType = UNSET."
)


class ActionTypeHint(Action):
    """Action to parse a type hint."""

    def __init__(self, typehint: type | None = None, enable_path: bool = False, **kwargs):
        """Initializer for ActionTypeHint instance.

        Args:
            typehint: The type hint to use for parsing.
            enable_path: Whether to try to load parsed value from path.

        Raises:
            ValueError: If a parameter is invalid.
        """
        if typehint is not None:
            typehint = replace_type_vars(typehint)
            if not self.is_supported_typehint(typehint, full=True):
                raise ValueError(f"Unsupported type hint {typehint}.")
            if get_typehint_origin(typehint) == Union:
                assert hasattr(typehint, "__args__")
                subtype_supported = [
                    subtype is NoneType or self.is_supported_typehint(subtype, full=True)
                    for subtype in typehint.__args__
                ]
                if sum(subtype_supported) < len(subtype_supported):
                    discard = {typehint.__args__[n] for n, s in enumerate(subtype_supported) if not s}
                    kwargs["logger"].debug(f"Discarding unsupported subtypes {discard} from {typehint}")
                    subtypes = tuple(t for t, s in zip(typehint.__args__, subtype_supported) if s)
                    typehint = Union[subtypes]
            self._typehint = sort_unions_in_typehint(typehint)
            self._enable_path = False if is_pathlike(typehint) or is_list_pathlike(typehint) else enable_path
        elif "_typehint" not in kwargs:
            raise ValueError("Expected typehint keyword argument.")
        else:
            self._typehint = kwargs.pop("_typehint")
            self._enable_path = kwargs.pop("_enable_path")
            self.sub_add_kwargs: dict = {}
            if "metavar" not in kwargs:
                kwargs["metavar"] = typehint_metavar(self._typehint)
            super().__init__(**kwargs)
            self._supports_append = self.supports_append(self._typehint)
            self.config_keys: tuple[str, ...] = ()
            if f"--{self.dest}" not in self.option_strings and get_path_list_type(self._typehint):
                # e.g. positional, short option or custom dest, for which config keys are not the options
                self.config_keys = (f"{self.dest}{from_file_suffix}",)

    @staticmethod
    def prepare_add_argument(args, kwargs, enable_path, container, logger, sub_add_kwargs=None):
        if kwargs.get("action") is not None:
            return args
        typehint = kwargs.pop("type")
        if args[0].startswith("--") and ActionTypeHint.supports_append(typehint):
            args = tuple(list(args) + [f"{a}+" for a in args if a.startswith("--")])
        from_file_args = [f"{a}{from_file_suffix}" for a in args if a.startswith("--") and get_path_list_type(typehint)]
        if args[0].startswith("--") and ActionTypeHint.supports_prior_init_args(typehint):
            args = tuple(list(args) + [f"{a}:{m}" for m in prior_init_args_modes for a in args if a.startswith("--")])
        args = tuple(list(args) + from_file_args)
        if get_registered_type(typehint) is None and get_help_types(typehint):
            help_option = f"--{args[0]}.help" if args[0][0] != "-" else f"{args[0]}.help"
            help_action = container.add_argument(help_option, action=_ActionHelpClassPath(typehint=typehint))
            if sub_add_kwargs:
                help_action.sub_add_kwargs = sub_add_kwargs
        kwargs["action"] = ActionTypeHint(typehint=typehint, enable_path=enable_path, logger=logger)
        if kwargs.get("choices"):
            kwargs["type"] = lambda v: adapt_typehints(v, typehint)
        return args

    @staticmethod
    def is_supported_typehint(typehint, full=False, expanding_aliases=frozenset()):
        """Whether the given type hint is supported.

        A recursive alias is considered supported where it references itself, since it is supported if the rest is.
        Aliases are compared without what they are subscripted with, since this can change in each reference.
        """
        if not isinstance(typehint, abc.Hashable) or is_unpacked(typehint):
            # unhashable, e.g. a ParamSpecArgs, can't be looked up in the sets of supported types, and
            # unpacked, e.g. *Ts, only makes sense in a variadic tuple, which is not supported either
            return False
        if get_registered_type(typehint) is not None:
            return True
        if is_alias_type(typehint):
            alias = get_alias_origin(typehint)
            if alias in expanding_aliases:
                return True
            expanding_aliases = expanding_aliases | {alias}
        typehint = get_unaliased_type(typehint)

        if is_subclass(typehint, Namespace):
            raise ValueError("jsonargparse.Namespace is only intended for parsing results and not supported as a type.")
        if is_subclass(typehint, _UnsetType):
            raise ValueError(unset_not_supported_message)

        supported = (
            typehint in root_types
            or isinstance(typehint, UnvalidatedType)
            or get_typehint_origin(typehint) in root_types
            or get_registered_type(typehint) is not None
            or is_subclass(typehint, Enum)
            or is_subclasses_disabled(typehint)
            or is_typed_dict(typehint)
            or is_namedtuple(typehint)
            or is_sentinel(typehint)
            or ActionTypeHint.is_subclass_typehint(typehint)
        )
        if full and supported:
            typehint_origin = get_typehint_origin(typehint) or typehint
            if typehint not in root_types and typehint_origin in root_types and typehint_origin not in literal_types:
                num_supported_args = 0
                subtypes = getattr(typehint, "__args__", [])
                subtypes = [s for s in subtypes if s is not NoneType]
                for subtype in subtypes:
                    if (
                        subtype == Ellipsis
                        or (typehint_origin == type and isinstance(subtype, TypeVar))
                        or subtype in leaf_types
                        or ActionTypeHint.is_supported_typehint(subtype, True, expanding_aliases)
                    ):
                        num_supported_args += 1
                    elif typehint_origin != Union:
                        return False
                if typehint_origin == Union and subtypes and num_supported_args == 0:
                    return False
        return supported

    @staticmethod
    def is_subclass_typehint(typehint, all_subtypes=True, also_lists=False, also_closed=False):
        """Whether the type expects a class. also_closed includes types that have subclasses disabled."""
        typehint = typehint_from_action(typehint)
        if typehint is None:
            return False
        typehint = get_unaliased_type(typehint)
        typehint_origin = get_typehint_origin(typehint)
        if typehint_origin == Union or (also_lists and typehint_origin in sequence_origin_types):
            subtypes = [a for a in typehint.__args__ if a != NoneType]
            test = all if all_subtypes else any
            k = {"also_lists": also_lists, "also_closed": also_closed}
            return test(ActionTypeHint.is_subclass_typehint(s, **k) for s in subtypes)
        if also_closed:
            return is_single_subclass_or_closed_type(typehint, typehint_origin)
        return is_single_subclass_type(typehint, typehint_origin)

    @staticmethod
    def is_return_subclass_typehint(typehint):
        typehint = get_unaliased_type(get_optional_arg(get_unaliased_type(typehint)))
        typehint_origin = get_typehint_origin(typehint)
        if typehint_origin in callable_origin_types or is_instance_factory_protocol(typehint):
            return_type = get_callable_return_type(typehint)
            if ActionTypeHint.is_subclass_typehint(return_type):
                return True
        return False

    @staticmethod
    def is_mapping_typehint(typehint):
        typehint = get_unaliased_type(typehint)
        typehint_origin = get_typehint_origin(typehint) or typehint
        if (
            typehint in mapping_origin_types
            or typehint_origin in mapping_origin_types
            or is_optional(typehint, tuple(mapping_origin_types))
        ):
            return True
        return False

    @staticmethod
    def is_module_typehint(typehint):
        typehint = typehint_from_action(typehint)
        return typehint is not None and is_module_type(typehint)

    def is_init_arg_mapping_typehint(self, key, cfg):
        result = False
        class_path = cfg.get(f"{self.dest}.class_path")
        if (
            isinstance(class_path, str)
            and key.startswith(f"{self.dest}.init_args.")
            and self.is_subclass_typehint(self)
        ):
            sub_add_kwargs = dict(self.sub_add_kwargs)
            sub_add_kwargs.pop("linked_targets", None)
            parser = ActionTypeHint.get_class_parser(class_path, sub_add_kwargs=sub_add_kwargs)
            key = re.sub(f"^{self.dest}.init_args.", "", key)
            typehint = getattr(find_action(parser, key), "_typehint", None)
            result = self.is_mapping_typehint(typehint)
        return result

    @staticmethod
    def parse_argv_item(arg_string):
        parser = subclass_arg_parser.get()
        action = None
        sep = None
        if arg_string.startswith("--"):
            arg_base, explicit_arg = (arg_string, None)
            if "=" in arg_string:
                arg_base, sep, explicit_arg = arg_string.partition("=")
            if "." in arg_base and arg_base not in parser._option_string_actions:
                action = find_parent_action(parser, arg_base[2:])

        typehint = typehint_from_action(action)
        if typehint or isinstance(action, ActionFail):
            if parse_optional_num_return == 4:
                return action, arg_base, sep, explicit_arg
            elif parse_optional_num_return == 1:
                return [(action, arg_base, sep, explicit_arg)]
            return action, arg_base, explicit_arg
        return None

    @staticmethod
    def discard_prior_init_args_in_config(parser_or_action, prev_cfg, cfg):
        if isinstance(prev_cfg, dict):
            return
        keys = list(prev_cfg.keys(branches=True))
        num = 0
        while num < len(keys):
            key = keys[num]
            prev_val = prev_cfg.get(key)
            val = cfg.get(key)
            if is_subclass_spec(prev_val) and is_subclass_spec(val):
                action = parser_or_action
                if not isinstance(parser_or_action, ActionTypeHint):
                    action = find_action(parser_or_action, key)
                if isinstance(action, ActionTypeHint):
                    discard_prior_init_args(action, prev_val, val, get_prior_init_args_mark(val))
                    prev_sub_cfg = prev_val.get("init_args")
                    if prev_sub_cfg:
                        sub_add_kwargs = getattr(action, "sub_add_kwargs", {})
                        subparser = ActionTypeHint.get_class_parser(val["class_path"], sub_add_kwargs)
                        sub_cfg = val.get("init_args", Namespace())
                        ActionTypeHint.discard_prior_init_args_in_config(subparser, prev_sub_cfg, sub_cfg)
                    keys = keys[: num + 1] + [k for k in keys[num + 1 :] if not k.startswith(key + ".")]
            num += 1

    @staticmethod
    @contextmanager
    def subclass_arg_context(parser):
        subclass_arg_parser.set(parser)
        yield

    @staticmethod
    @contextmanager
    def allow_default_instance_context():
        token = allow_default_instance.set(True)
        try:
            yield
        finally:
            allow_default_instance.reset(token)

    @staticmethod
    @contextmanager
    def sub_defaults_context():
        t = sub_defaults.set(True)
        try:
            yield
        finally:
            sub_defaults.reset(t)

    @staticmethod
    def add_sub_defaults(parser, cfg):
        def skip_sub_defaults_apply(v):
            return not (isinstance(v, (str, Namespace, dict)) or has_subclass_spec(v))

        with ActionTypeHint.sub_defaults_context():
            parser._apply_actions(cfg, skip_fn=skip_sub_defaults_apply, prev_cfg=cfg.clone())

    @staticmethod
    def supports_append(action):
        typehint = typehint_from_action(action)
        typehint_origin = get_typehint_origin(typehint)
        return typehint and (
            typehint_origin in sequence_origin_types
            or (
                typehint_origin == Union
                and any(get_typehint_origin(x) in sequence_origin_types for x in typehint.__args__)
            )
        )

    @staticmethod
    def supports_prior_init_args(typehint):
        """Whether the type gets the --option:keep and --option:discard aliases, i.e. a class not in a list."""
        return ActionTypeHint.is_subclass_typehint(
            typehint, all_subtypes=False
        ) or ActionTypeHint.is_return_subclass_typehint(typehint)

    @staticmethod
    def without_colon_aliases(action):
        """A copy of the action without aliases like --option:keep, for help and completions that list each option."""
        if not isinstance(action, ActionTypeHint):
            return action
        option_strings = [o for o in action.option_strings if not action.is_colon_alias(o)]
        if option_strings == action.option_strings:
            return action
        action = copy(action)
        action.option_strings = option_strings
        return action

    def get_prior_init_args_mode(self, opt_str) -> str | None:
        """The mode of an alias --option:mode, or None for other option strings."""
        if isinstance(opt_str, str) and opt_str in self.option_strings:
            option, _, mode = opt_str.rpartition(":")
            if mode in prior_init_args_modes and option in self.option_strings:
                return mode
        return None

    def is_colon_alias(self, opt_str) -> bool:
        return self.get_prior_init_args_mode(opt_str) is not None or self.is_from_file_option(opt_str)

    def is_from_file_option(self, opt_str) -> bool:
        """Whether an option string is an alias --option:from or --option+:from."""
        return (
            isinstance(opt_str, str)
            and opt_str.endswith(from_file_suffix)
            and opt_str in self.option_strings
            and opt_str[: -len(from_file_suffix)] in self.option_strings
        )

    def supports_from_file(self) -> bool:
        """Whether the type is a list of paths and reading it from a file with :from is enabled."""
        return bool(get_path_list_type(self._typehint)) and get_parsing_setting("paths_from_file_enabled")

    def serialize(self, value, dump_kwargs=None):
        sub_add_kwargs = getattr(self, "sub_add_kwargs", {})
        with dump_kwargs_context(dump_kwargs):
            if _is_action_value_list(self):
                return [
                    adapt_typehints(
                        v,
                        self._typehint,
                        default=self.default,
                        serialize=True,
                        sub_add_kwargs=sub_add_kwargs,
                        logger=self.logger,
                    )
                    for v in value
                ]
            return adapt_typehints(
                value,
                self._typehint,
                default=self.default,
                serialize=True,
                sub_add_kwargs=sub_add_kwargs,
                logger=self.logger,
            )

    def __call__(self, *args, **kwargs):
        """Parses an argument validating against the corresponding type hint.

        Raises:
            TypeError: If the argument is not valid.
        """
        if len(args) == 0:
            kwargs["_typehint"] = self._typehint
            kwargs["_enable_path"] = self._enable_path
            if "nargs" in kwargs and kwargs["nargs"] == 0:
                raise ValueError("ActionTypeHint does not allow nargs=0.")
            return ActionTypeHint(**kwargs)
        parser, cfg, val, opt_str = args
        if not self.option_strings and self.nargs == "*" and (val == [] or val is self.default) and self.dest in cfg:
            return None  # a positional not given in the command line keeps the value from defaults or configs
        source = command_line_source(self, opt_str)
        # a nested parse of the value, e.g. of an init arg of a subclass, refers to the same option
        with parser_context(command_line_option=source.origin), value_source_context(source):
            if not (self.nargs == "?" and val is None):
                # the option string can be an alias of the dest, i.e. another accepted name for it
                option = self.get_option_string_base(opt_str)
                if option:
                    if opt_str.startswith(f"{option}.init_args."):
                        sub_opt = opt_str[len(f"{option}.init_args.") :]
                    else:
                        sub_opt = opt_str[len(f"{option}.") :]
                    val = NestedArg(key=sub_opt, val=val)
                prior_init_args = self.get_prior_init_args_mode(opt_str)
                if self.is_from_file_option(opt_str):
                    val = as_path_list_file(self, val)
                    opt_str = opt_str[: -len(from_file_suffix)]
                append = isinstance(opt_str, str) and opt_str.endswith("+") and opt_str[:-1] in self.option_strings
                val = self._check_type_(
                    val, append=append, cfg=cfg, mode=parser.parser_mode, prior_init_args=prior_init_args
                )
                if is_subclass_spec(val):
                    prev_val = cfg.get(self.dest)
                    if is_subclass_spec(prev_val) and "init_args" in prev_val:
                        ActionTypeHint.discard_prior_init_args_in_config(
                            self,
                            prev_val.init_args,
                            val.get("init_args"),
                        )
            if get_prior_init_args_mark(val) == "discard":
                cfg[self.dest] = val  # replaced, keeping the mark, so that the prior is also discarded in later merges
            else:
                cfg.update(val, self.dest)
        return None

    def get_option_string_base(self, opt_str) -> str | None:
        """Returns the option string of which opt_str is a sub-option, e.g. '--x' for '--x.y'."""
        if not isinstance(opt_str, str):
            return None
        return next((o for o in self.option_strings if opt_str.startswith(f"{o}.")), None)

    def _check_type(self, value, append=False, cfg=None, mode=None, prior_init_args=None):
        islist = _is_action_value_list(self)
        if not islist:
            value = [value]
        for num, val in enumerate(value):
            load_error = file_load_error = None
            try:
                orig_val = val
                if isinstance(val, PathListFile):
                    prev_val = cfg.get(self.dest) if cfg else None
                    value[num] = adapt_path_list_file(val, self._typehint, prev_val, append, self.logger)
                    continue
                enable_path = self._enable_path and not isinstance(val, NestedArg)
                if append and get_path_list_type(self._typehint):
                    enable_path = False  # the given path is what gets appended
                try:
                    val, config_path = parse_value_or_config(val, enable_path=enable_path)
                except UnicodeDecodeError:  # a binary file, so not a config, but could be valid as a path
                    config_path = None
                except get_loader_exceptions() as ex:
                    config_path = None
                    if isinstance(val, str) and val.strip()[:1] in {"[", "{"}:
                        load_error = ex  # included in the error, since it seems intended as a list or dict
                    elif isinstance(ex, ConfigLoadError):
                        file_load_error = ex  # included in the error, since it is a file that failed to load
                val = with_prior_init_args(val, prior_init_args)
                path_meta = val.pop("__path__", None) if isinstance(val, dict) else None
                # a single sub-config appended to a list becomes one more list item
                appended_subconfig = append and config_path is not None and not isinstance(val, list)

                unset_sentinel = get_parsing_setting("unset_sentinel")
                prev_val = cfg.get(self.dest) if cfg else unset_sentinel
                if prev_val is unset_sentinel and not sub_defaults.get() and is_subclass_spec(self.default):
                    prev_val = Namespace(class_path=self.default["class_path"])
                    copy_provenance(self.default, prev_val, key="class_path")  # keeps whether it is implicit
                    fill_provenance(prev_val, ValueSource("default"))

                kwargs = {
                    "sub_add_kwargs": getattr(self, "sub_add_kwargs", {}),
                    "prev_val": prev_val,
                    "orig_val": orig_val,
                    "append": append,
                    "enable_path": enable_path,
                    "logger": self.logger,
                }
                try:
                    with load_config_path_context(config_path), path_dir_context(config_path):
                        val = adapt_typehints(val, self._typehint, **kwargs)
                except ValueError as ex:
                    if config_path is not None and not append:
                        set_config_file_error_source(ex, config_path, mode)
                    try:
                        if isinstance(orig_val, str) and not prior_init_args:
                            # without load_config_path_context, since orig_val could be the path it would load
                            with path_dir_context(config_path):
                                val = adapt_typehints(orig_val, self._typehint, default=self.default, **kwargs)
                            ex = None
                    except ValueError:
                        if (
                            lenient_check.get()
                            and base_parser_mode(mode) == "omegaconf+"
                            and isinstance(orig_val, str)
                            and "${" in orig_val
                        ):
                            ex = None
                        elif file_load_error is not None:
                            load_msg = f"Invalid content in sub-config file {orig_val}: "
                            if load_msg not in str(ex):
                                msg = f"- {load_msg}{indent_text(str(file_load_error), first_line=False)}\n- "
                                raise type(ex)(msg + indent_text(str(ex), first_line=False)) from ex
                        elif self._enable_path and config_path is None and isinstance(orig_val, str):
                            msg = f"- Expected a path but {orig_val} is either not accessible or invalid\n- "
                            raise type(ex)(msg + indent_text(str(ex), first_line=False)) from ex
                    if ex:
                        raise ex

                if config_path is not None:
                    fill_provenance(val, ValueSource("config file", config_path, mode))
                if isinstance(val, (Namespace, dict)):
                    if path_meta is not None:
                        val["__path__"] = path_meta
                    if config_path is not None:
                        val["__path__"] = config_path
                elif appended_subconfig and isinstance(val, list) and isinstance(val[-1], (Namespace, dict)):
                    val[-1]["__path__"] = config_path
                value[num] = val
            except (TypeError, ValueError) as ex:
                if self._is_valid_string(val):
                    value[num] = val
                else:
                    elem = "" if not islist else f" element {num + 1}"
                    error = str(ex) if load_error is None else f"{ex}\n{load_error}"
                    error = indent_text(error + self._get_from_file_suggestion(orig_val))
                    type_error = TypeError(f'Parser key "{self.dest}"{elem}:\n{error}')
                    type_error.value_key = self.dest  # for the source of nested errors
                    raise type_error from ex
        return value if islist else value[0]

    def _get_from_file_suggestion(self, value) -> str:
        """Text to add to an error when a file is given to a list of paths without the :from suffix."""
        if not isinstance(value, str) or not self.supports_from_file():
            return ""
        from ._optionals import _get_config_read_mode

        try:
            Path(value, mode=_get_config_read_mode())
        except TypeError:
            return ""
        keys = [o[2:] for o in self.option_strings if self.is_from_file_option(o)] or self.config_keys
        return f"\nTo read a list of paths from a file, use {keys[0]}"

    def _is_valid_string(self, value):
        typehint = self._typehint
        return isinstance(value, str) and (
            typehint is str or (get_typehint_origin(typehint) == Union and str in typehint.__args__)
        )

    def instantiate_classes(self, value):
        islist = _is_action_value_list(self)
        if not islist:
            value = [value]
        sub_add_kwargs = getattr(self, "sub_add_kwargs", {})
        for num, val in enumerate(value):
            value[num] = adapt_typehints(
                val,
                self._typehint,
                default=self.default,
                instantiate_classes=True,
                sub_add_kwargs=sub_add_kwargs,
                logger=self.logger,
            )
        return value if islist else value[0]

    @staticmethod
    def get_class_parser(val_class, sub_add_kwargs=None, skip_args=None):
        return cached_get_class_parser(
            val_class=val_class,
            sub_add_kwargs=sub_add_kwargs,
            skip_args=skip_args,
            parent_parser=parent_parser.get(),
            nested_links=nested_links.get(),
        )

    def extra_help(self):
        extra = ""
        class_paths = get_all_subclass_paths(self._typehint, closed_types=False)
        if class_paths:
            extra = ", known subclasses: " + ", ".join(class_paths)
        aliases = [o for o in self.option_strings if self.get_prior_init_args_mode(o)]
        if aliases:
            extra += ", keep or discard prior init_args: " + ", ".join(aliases)
        aliases = [o for o in self.option_strings if self.is_from_file_option(o)]
        if aliases and self.supports_from_file():
            extra += ", read a list of paths from a file or stdin: " + ", ".join(aliases)
        return extra

    def completer(self, prefix, **kwargs):
        """Used by argcomplete, validates value and shows expected type."""
        from ._completions import argcomplete_warn_redraw_prompt, get_files_completer

        if self.choices:
            return [str(c) for c in self.choices]
        elif self._typehint == bool:
            return ["true", "false"]
        elif is_optional(self._typehint, bool):
            return ["true", "false", "null"]
        elif is_subclass(self._typehint, Enum):
            enum = self._typehint
            return list(enum.__members__)
        elif is_optional(self._typehint, Enum):
            enum = get_optional_arg(self._typehint)
            return list(enum.__members__) + ["null"]
        elif is_optional(self._typehint, Path):
            files_completer = get_files_completer()
            return ["null"] + sorted(files_completer(prefix, **kwargs))
        elif chr(int(os.environ["COMP_TYPE"])) == "?":
            try:
                if prefix.strip() == "":
                    raise ValueError()
                self._check_type(prefix)
                msg = "value already valid, "
            except (TypeError, ValueError) + get_loader_exceptions():
                msg = "value not yet valid, "
            msg += "expected type " + type_to_str(self._typehint)
            return argcomplete_warn_redraw_prompt(prefix, msg)


def normalize_default_value(action, default):
    from ._signatures import convert_to_dict, is_convertible_to_dict

    is_subclass_type = action.is_subclass_typehint(action._typehint, all_subtypes=False)
    if isinstance(default, _LazyInitBaseClass):
        default = default.lazy_get_init_data().as_dict()
    elif is_convertible_to_dict(default.__class__):
        default = convert_to_dict(default)
    elif is_subclass_type and isinstance(default, dict) and "class_path" in default:
        default = subclass_spec_as_namespace(default)
        default.class_path = normalize_import_path(default.class_path, action._typehint)
    elif ActionTypeHint.is_return_subclass_typehint(action._typehint) and inspect.isclass(default):
        default = {"class_path": get_code_given_class_path(default)}
    elif is_subclass_type and not allow_default_instance.get():
        from ._parameter_resolvers import UnknownDefault

        default_type = type(default)
        if (
            not is_subclass(default_type, UnknownDefault)
            and action.is_subclass_typehint(default_type)
            and not any(implements_protocol(default, t) for t in get_subclass_types(action._typehint) or ())
        ):
            raise ValueError("Subclass types require as default either a dict with class_path or a lazy instance.")
    return default


def is_pathlike(typehint) -> bool:
    if get_typehint_origin(typehint) == Union:
        return any(is_pathlike(t) for t in typehint.__args__)
    return is_subclass(typehint, os.PathLike)


def is_list_pathlike(typehint) -> bool:
    if is_optional(typehint):
        typehint = next(a for a in typehint.__args__ if a is not NoneType)
    typehint_origin = get_typehint_origin(typehint)
    if typehint_origin in sequence_origin_types and hasattr(typehint, "__args__"):
        return is_pathlike(typehint.__args__[0])
    return False


from_file_suffix = ":from"


class PathListFile(NamedTuple):
    """The value of an option or config key with the :from suffix."""

    path: Any


def get_path_list_type(typehint):
    """The type to use for :from, i.e. the type itself or the first subtype of a union that is a list of paths."""
    typehint = get_unaliased_type(typehint)
    if get_typehint_origin(typehint) == Union:
        return next((t for t in map(get_path_list_type, typehint.__args__) if t is not None), None)
    return typehint if is_list_pathlike(typehint) else None


def as_path_list_file(action, value):
    """Marks a value as given with :from, for nargs that produce a list, each of its items."""
    if _is_action_value_list(action) and isinstance(value, list):
        return [PathListFile(v) for v in value]
    return PathListFile(value)


def adapt_path_list_file(val: PathListFile, typehint, prev_val, append: bool, logger) -> Any:
    """Reads a plain text file that has one path per line, with relative paths being relative to the file."""
    from ._optionals import _get_config_read_mode

    if not get_parsing_setting("paths_from_file_enabled"):
        raise_unexpected_value(
            "Reading a list of paths from a file with :from is disabled, see paths_from_file_enabled in "
            "set_parsing_settings"
        )
    typehint = get_path_list_type(typehint)
    paths = []
    try:
        path = Path(val.path, mode=_get_config_read_mode())
        lines = path.read_text().removeprefix("\ufeff").splitlines()
    except (TypeError, UnicodeDecodeError) as ex:
        raise_unexpected_value(f"Unable to read the list of paths from {val.path!r}: {ex}", exception=ex)
    with path_dir_context(path):
        for num, line in enumerate(lines):
            try:
                paths.append(adapt_typehints(line, typehint.__args__[0], logger=logger))
            except ValueError as ex:
                ex.value_source = ValueSource("list of paths file", path, line=num + 1)  # type: ignore[attr-defined]
                raise
    return adapt_typehints(paths, typehint, prev_val=prev_val, append=append, logger=logger)


def is_subclass_container_typehint(typehint, also_closed: bool = False) -> bool:
    """Whether a container type, e.g. list or dict, has classes as items."""
    typehint = get_unaliased_type(typehint)
    subtypehints = getattr(typehint, "__args__", None)
    if not subtypehints:
        return False
    typehint_origin = get_typehint_origin(typehint)
    if typehint_origin == Union:
        return any(is_subclass_container_typehint(s, also_closed) for s in subtypehints)
    if typehint_origin in sequence_or_mapping_origin_types:
        return any(
            ActionTypeHint.is_subclass_typehint(s, all_subtypes=False, also_closed=also_closed)
            or ActionTypeHint.is_return_subclass_typehint(s)
            or is_subclass_container_typehint(s, also_closed)
            for s in subtypehints
        )
    return False


# sentinel returned by adapt_subconfig_path when the value is not a path to a config file
not_a_subconfig_path = object()


def adapt_subconfig_path(val, typehint, adapt_kwargs):
    """Loads and adapts a sub-config when val is a path to a config file.

    Only relevant for types that expect a class, since for these a string is
    otherwise interpreted as a class path. Makes it possible for items in a
    list or dict of classes to be given as paths to sub-config files.
    """
    if not adapt_kwargs.get("enable_path") or not isinstance(val, str):
        return not_a_subconfig_path
    from ._optionals import _get_config_read_mode

    try:
        path = Path(val, mode=_get_config_read_mode())
    except TypeError:
        return not_a_subconfig_path
    try:
        with load_config_path_context(path), path.relative_path_context():
            subconfig = resolve_config_includes(load_config_value(path.read_text(), path))
    except (UnicodeDecodeError, *get_loader_exceptions()) as ex:
        raise_unexpected_value(f"Invalid content in sub-config file {val}: {ex}", exception=ex)
    try:
        with load_config_path_context(path), path_dir_context(path):
            val = adapt_typehints(subconfig, typehint, **adapt_kwargs)
    except ValueError as ex:
        set_config_file_error_source(ex, path, get_parser_mode())
        raise
    fill_provenance(val, ValueSource("config file", path, get_parser_mode()))
    if isinstance(val, (Namespace, dict)):
        val["__path__"] = path
    return val


def adapt_composed_config(val: ComposedConfig, typehint, adapt_kwargs: dict):
    """Adapts a config that has includes, merging them as if the configs had been given one after the other.

    Each included config is adapted with the previous one as prev_val, the same as for values that
    come one after the other, so merging is not implemented again, e.g. for a change of class_path.
    """
    prev_val = adapt_kwargs["prev_val"]
    for included, path in val.includes:
        kwargs = {**adapt_kwargs, "prev_val": prev_val, "orig_val": included, "append": False}
        with config_file_context(path, get_parser_mode()):
            prev_val = adapt_typehints(included, typehint, **kwargs)
    if not val.own:  # e.g. a dict would be replaced by an empty one
        return prev_val
    return adapt_typehints(val.own, typehint, **{**adapt_kwargs, "prev_val": prev_val})


def is_valid_value(val, typehint, adapt_kwargs: dict) -> bool:
    """Whether a value validates against a type, i.e. it is adapted without instantiating classes."""
    shared = {k: adapt_kwargs[k] for k in ("orig_val", "prev_val") if k in adapt_kwargs}
    kwargs = {**deepcopy({k: v for k, v in adapt_kwargs.items() if k not in shared}), **shared}
    try:
        adapt_typehints(pristine_value(val), typehint, **{**kwargs, "instantiate_classes": False})
    except Exception:
        return False
    return True


def raise_unexpected_value(message: str, val: Any = inspect._empty, exception: Exception | None = None) -> NoReturn:
    if val is not inspect._empty:
        message += f". Got value: {val}"
    raise ValueError(message) from exception


def raise_class_path_error(message: str, exception: Exception | None = None) -> NoReturn:
    """Raises an error of the class_path of a subclass spec, which in a config file is the class_path line."""
    error = ValueError(message)
    error.subkey = ".class_path"  # type: ignore[attr-defined]
    raise error from exception


def prepend_error_subkey(ex: Exception, subkey: str) -> None:
    """Prepends to the key within the value that caused an error, e.g. "[0]" when raised for a list item."""
    ex.subkey = subkey + getattr(ex, "subkey", "")  # type: ignore[attr-defined]


def set_config_file_error_source(ex: Exception, path, mode: str | None) -> None:
    """Sets as source of an error of a value loaded from a config file that file, at the key that caused it."""
    if not hasattr(ex, "value_source"):  # e.g. of a list of paths file
        key = getattr(ex, "subkey", "").lstrip(".") or None
        ex.value_source = ValueSource("config file", path, mode, key=key)  # type: ignore[attr-defined]


def raise_union_unexpected_value(typehint, subtypes, val: Any, exceptions: list[Exception]) -> NoReturn:
    """Raises the error of a value that no subtype accepts.

    Only the subtype errors that say more than the value not being of that type are listed.
    """
    got_value = f". Got value: {val}"
    errors = []
    for subtype, exception in zip(subtypes, exceptions):
        subtype_str = type_to_str(subtype)
        error = str(exception).replace(got_value, "").replace(f" {val} ", " ")
        if error != f"Expected type: {subtype_str}":
            errors.append(f"- {subtype_str}: {indent_text(error, first_line=False)}")
    message = f"Expected type: {type_to_str(typehint)}"
    if not isinstance(val, NestedArg):  # the value of a nested key is shown by the subtype errors
        message += got_value
    if errors:
        message += "\nSubtype errors:\n" + indent_text("\n".join(errors))
    raise ValueError(message) from exceptions[0]


def resolve_forward_ref(ref, global_vars=None):
    if not isinstance(ref, ForwardRef) or not ref.__forward_module__:
        return ref

    aliases = __builtins__.copy()
    aliases.update(vars(import_module(ref.__forward_module__)))
    if global_vars:
        aliases.update(global_vars)
    return aliases.get(ref.__forward_arg__, ref)


unresolved_reason = "failed to resolve, e.g. a missing import or a typo"
unsupported_reason = "not a supported type"
unrebuildable_reason = "could not be rebuilt with its unvalidatable subtypes replaced"
untyped_reason = "no type annotation"


class UnvalidatedType:
    """Type hint that stands in for one that can't be validated, accepting any value.

    A type hint can't be validated when it fails to resolve, e.g. a missing
    import or a typo in a postponed annotation, or an unsupported type.
    Instances are used as the type hint, keeping what the source code has, such
    that the help shows it as Unvalidated<...>.
    """

    def __init__(self, typehint, reason: str = unresolved_reason):
        self.reason = reason
        if isinstance(typehint, ForwardRef):
            self.name = typehint.__forward_arg__
        elif isinstance(typehint, str):
            self.name = typehint
        elif isinstance(typehint, TypeVar):
            self.name = typehint.__name__  # the str of a TypeVar has a ~ prefix
        elif inspect.isclass(typehint):
            self.name = f"{typehint.__module__}.{typehint.__qualname__}"  # the str of a class has a <class ...> wrap
        else:
            # unresolved subtypes are kept as ForwardRef or str, named here as in the source code
            name = re.sub(r"ForwardRef\('([^']*)'\)", r"\1", str(typehint))
            self.name = re.sub(r"'([^']*)'", r"\1", name)

    def __call__(self):
        """Not called, only needed because python<3.11 requires the args of e.g. Optional to be callable."""

    def __repr__(self):
        # module names stripped as done by type_to_str, which otherwise would mangle this repr
        return f"Unvalidated<{strip_module_names(self.name)}>"

    def __eq__(self, other):
        # the class is part of the comparison, since subclasses stand for a different reason
        return type(other) is type(self) and other.name == self.name

    def __hash__(self):
        return hash((type(self), self.name))


class UntypedType(UnvalidatedType):
    """Type hint that stands in for a parameter that has no type annotation, accepting any value.

    Only instantiated once, see the Untyped singleton. There is no type in the
    source code to keep, thus the help shows it as Untyped.
    """

    def __init__(self):
        super().__init__("", reason=untyped_reason)  # no type in the source code, thus an empty name

    def __repr__(self):
        return "Untyped"


Untyped = UntypedType()


def is_unpacked(typehint) -> bool:
    """Whether a type hint is unpacked, e.g. ``*Ts``, ``Unpack[Ts]`` or ``*tuple[int, ...]``."""
    return is_unpack_typehint(typehint) or getattr(typehint, "__unpacked__", False) is True


def accepts_any_value(typehint) -> bool:
    """Whether a type hint accepts any value, i.e. it does not validate."""
    return typehint is object or typehint == Any or isinstance(typehint, UnvalidatedType)


def keep_subtype_as_is(subtype, typehint_origin) -> bool:
    """Whether a subtype is never replaced, mirroring the exceptions that is_supported_typehint makes."""
    return (
        subtype is NoneType
        or subtype is Ellipsis
        or (typehint_origin is type and isinstance(subtype, TypeVar))
        or (isinstance(subtype, type) and subtype in leaf_types)
    )


def replace_unvalidatable_typehints(typehint, unvalidated: list | None = None, replace_unsupported: bool = True):
    """Replaces the parts of a type hint that can't be validated with UnvalidatedType.

    A type hint can't be validated when it fails to resolve, i.e. a postponed
    annotation that remains a string or a ForwardRef, or when it is not
    supported. Replacing only these parts with a type hint that accepts any
    value keeps the parameter usable, though without validation. What can't be
    validated is kept so that the help shows it, making it evident that the
    value is not validated as the type in the code. The instances that replace
    it are appended to the given unvalidated list.
    """

    def replaced(typehint, reason):
        unvalidatable = UnvalidatedType(typehint, reason)
        if unvalidated is not None:
            unvalidated.append(unvalidatable)
        return unvalidatable

    if isinstance(typehint, (str, ForwardRef)):
        return replaced(typehint, unresolved_reason)
    typehint_origin = get_typehint_origin(typehint)
    if typehint_origin in literal_types:
        return typehint  # the args of a Literal are values, not types
    args = getattr(typehint, "__args__", None)
    # only a tuple, since e.g. types.UnionType and types.GenericAlias have __args__ as a
    # class level slot descriptor, which is truthy but not the subtypes of an instance
    if isinstance(args, tuple) and args:
        if replace_unsupported and typehint_origin is tuple and any(is_unpacked(a) for a in args):
            # a variadic tuple, i.e. its number of elements is not fixed
            return replaced(typehint, unsupported_reason)
        # Subtypes are only validated when the origin is a supported container type. For the
        # others, e.g. a user defined generic, the subtypes are not used for validation, so
        # only the unresolved ones are replaced, keeping the type hint as in the source code.
        sub_replace_unsupported = replace_unsupported and typehint_origin in root_types
        new_args = tuple(
            a
            if keep_subtype_as_is(a, typehint_origin)
            else replace_unvalidatable_typehints(a, unvalidated, sub_replace_unsupported)
            for a in args
        )
        if new_args != args:
            rebuilt = rebuild_typehint_args(typehint, new_args)
            if rebuilt is typehint:
                return replaced(typehint, unrebuildable_reason)
            return rebuilt
    if replace_unsupported and not ActionTypeHint.is_supported_typehint(typehint, full=True):
        return replaced(typehint, unsupported_reason)
    return typehint


def resolve_module_annotations(module: str, annotations: dict, global_vars: dict, logger=None) -> dict:
    # A holder class is used so that only the given annotations are resolved, and with the
    # names of a single module, which are given as localns to take precedence over the ones
    # that get_type_hints takes from the module of each forward reference.
    holder = type("holder", (), {"__annotations__": annotations, "__module__": module})
    try:
        # Resolves forward references (e.g. from "from __future__ import annotations"),
        # while include_extras keeps the Required/NotRequired wrappers.
        return get_type_hints(holder, None, global_vars, include_extras=True)
    except Exception as ex:
        if logger:
            logger.debug(f"Failed to resolve the annotations {list(annotations)} from {module}", exc_info=ex)
    # A single annotation failing (e.g. a missing import or a typo) makes the resolution
    # of all of them fail. Thus, resolve one by one to keep the ones that do work.
    return {k: resolve_forward_ref(v, global_vars) for k, v in annotations.items()}


def is_typed_dict(typehint) -> bool:
    """Whether a type hint is a TypedDict, including a subscripted generic one."""
    return type(get_typed_dict_type(typehint)) in typed_dict_meta_types


def get_typed_dict_type(typehint):
    """Returns the TypedDict that a subscripted generic TypedDict stands for, or the type hint unchanged.

    A subscripted generic TypedDict, is a generic alias through which the keys
    can't be looked up. Its type parameters don't change the keys, only the
    types of the ones annotated with a TypeVar, see get_typed_dict_type_var_maps.
    """
    # __origin__ used directly, since get_typehint_origin is more costly and only
    # differs for types that are never a TypedDict, e.g. it maps one to dict
    origin = getattr(typehint, "__origin__", None)
    return origin if type(origin) in typed_dict_meta_types else typehint


def get_type_var_map(typehint, generic) -> dict:
    """Returns the map from the TypeVars of a generic to the types that it is subscripted with."""
    if generic is typehint:
        return {}
    parameters = getattr(generic, "__parameters__", None) or ()
    args = getattr(typehint, "__args__", None) or ()
    return dict(zip(parameters, args))


def get_typed_dict_type_var_maps(typehint) -> dict:
    """Returns the map from each key of a generic TypedDict to the TypeVar substitutions that apply to it.

    A key inherited from a base is substituted with what the base is
    subscripted with, e.g. ``class Sub(Base[int])``, composed with the
    substitutions of the subclass, e.g. ``class Sub(Base[T])`` used as
    ``Sub[int]``. Thus, the same TypeVar can stand for a different type
    depending on the key in which it is used, so a map per key is needed.
    """
    typed_dict = get_typed_dict_type(typehint)
    type_var_map = get_type_var_map(typehint, typed_dict)
    type_var_maps = {}
    for base in getattr(typed_dict, "__orig_bases__", ()):
        if is_typed_dict(base):
            for key, base_map in get_typed_dict_type_var_maps(base).items():
                base_map = {var: substitute_type_vars(sub, type_var_map) for var, sub in base_map.items()}
                type_var_maps[key] = base_map
    for key in typed_dict.__annotations__:
        type_var_maps.setdefault(key, type_var_map)
    return type_var_maps


def substitute_type_vars(typehint, type_var_map: dict):
    """Returns the type hint with the given TypeVars replaced by the types that they stand for."""
    if not type_var_map:
        return typehint
    if isinstance(typehint, TypeVar):
        return type_var_map.get(typehint, typehint)
    args = getattr(typehint, "__args__", None)
    # only a tuple, since e.g. types.UnionType and types.GenericAlias have __args__ as a
    # class level slot descriptor, which is truthy but not the subtypes of an instance
    if not isinstance(args, tuple) or not args:
        return typehint
    new_args = tuple(substitute_type_vars(a, type_var_map) for a in args)
    if all(new is old for new, old in zip(new_args, args)):
        return typehint
    return rebuild_typehint_args(typehint, new_args)


def get_typed_dict_annotations(typed_dict, logger=None) -> dict:
    from ._postponed_annotations import get_global_vars, update_module_global_vars

    type_var_maps = get_typed_dict_type_var_maps(typed_dict)
    typed_dict = get_typed_dict_type(typed_dict)

    # Keys can be inherited from bases defined in other modules, and each key must resolve
    # with the names of the module in which it was defined, including its TYPE_CHECKING
    # blocks. Thus, the keys are grouped by module and resolved one group at a time, such
    # that the names of one module never shadow the names of another. The modules are taken
    # from the forward references because a TypedDict does not keep its bases in __mro__,
    # and __orig_bases__ is not available in all supported python versions.
    keys_per_module: dict[str, dict] = {}
    for key, annotation in typed_dict.__annotations__.items():
        module = getattr(annotation, "__forward_module__", None)
        module = getattr(module, "__name__", module)
        if not isinstance(module, str):
            module = typed_dict.__module__
        keys_per_module.setdefault(module, {})[key] = annotation

    annotations: dict = {}
    for module, module_annotations in keys_per_module.items():
        if module == typed_dict.__module__:
            global_vars = get_global_vars(typed_dict, logger)
        else:
            global_vars = {}
            update_module_global_vars(module, global_vars, logger)
        annotations.update(resolve_module_annotations(module, module_annotations, global_vars, logger))
    return {k: resolve_annotation_type_vars(annotations[k], type_var_maps[k]) for k in typed_dict.__annotations__}


def resolve_annotation_type_vars(annotation, type_var_map: dict):
    """Returns the annotation of a TypedDict key or a NamedTuple field with the TypeVars in it resolved.

    First the TypeVars that the subscript binds are substituted, then the ones
    that it doesn't are replaced by what they stand for, i.e. their default,
    constraints or bound. A TypeVar that stands for nothing is left as is, so
    that it becomes an Unvalidated<...>, the same as for a signature parameter.
    """
    return replace_type_vars(substitute_type_vars(annotation, type_var_map))


def get_typed_dict_required_keys(typed_dict, annotations: dict) -> set:
    typed_dict = get_typed_dict_type(typed_dict)
    # The totality of each class (including inheritance) is reflected in __required_keys__,
    # even when the annotations are postponed. Required and NotRequired instead may not be
    # reflected there (e.g. below Python 3.11 or with postponed annotations), so they are
    # adjusted based on the resolved annotations.
    required_keys = set(getattr(typed_dict, "__required_keys__", set(annotations)))
    unqualified = {k: strip_read_only(v) for k, v in annotations.items()}
    required_keys.update({k for k, v in unqualified.items() if get_typehint_origin(v) in required_types})
    required_keys.difference_update({k for k, v in unqualified.items() if get_typehint_origin(v) in not_required_types})
    return required_keys


def get_typed_dict_extra_items(typehint):
    """Returns the type of the values of keys a TypedDict doesn't declare (PEP 728), or NoExtraItems if none.

    The TypeVars in it are resolved the same as for the keys, see get_typed_dict_annotations.
    """
    extra_items = get_typed_dict_extra_items_unresolved(typehint)
    return extra_items if is_no_extra_items(extra_items) else replace_type_vars(extra_items)


def get_typed_dict_extra_items_unresolved(typehint):
    """Returns the extra_items of a TypedDict with only the TypeVars that the subscripts bind substituted.

    Since extra_items is inherited, the bases are checked when it is not given to
    the TypedDict itself, unless it is closed.
    """
    typed_dict = get_typed_dict_type(typehint)
    extra_items = getattr(typed_dict, "__extra_items__", NoExtraItems)
    if is_no_extra_items(extra_items) and not getattr(typed_dict, "__closed__", None):
        for base in getattr(typed_dict, "__orig_bases__", ()):
            if is_typed_dict(base) and not is_no_extra_items(
                base_extra_items := get_typed_dict_extra_items_unresolved(base)
            ):
                extra_items = base_extra_items
                break
    if is_no_extra_items(extra_items):
        return extra_items
    return substitute_type_vars(extra_items, get_type_var_map(typehint, typed_dict))


def is_no_extra_items(extra_items) -> bool:
    # compared by identity since an extra_items type hint might not be hashable
    return any(extra_items is t for t in no_extra_items_types)


def get_typed_dict_key_type(annotation):
    # Required and NotRequired only change the requiredness of a key and ReadOnly only marks it as
    # not mutable, so none of them change its type. ReadOnly can wrap or be wrapped by the others.
    annotation = strip_read_only(annotation)
    if get_typehint_origin(annotation) in not_required_required_types:
        annotation = strip_read_only(annotation.__args__[0])
    return annotation


def _is_namedtuple_class(typehint) -> bool:
    return inspect.isclass(typehint) and issubclass(typehint, tuple) and hasattr(typehint, "_fields")


def get_namedtuple_type(typehint):
    """Returns the NamedTuple that a subscripted generic NamedTuple stands for, or the type hint unchanged.

    Its type parameters don't change which fields there are, only the types of
    the ones annotated with a TypeVar.
    """
    origin = getattr(typehint, "__origin__", None)
    return origin if _is_namedtuple_class(origin) else typehint


def is_namedtuple(typehint) -> bool:
    """Whether a type hint is a NamedTuple, i.e. a tuple subclass that has named fields.

    Includes a subscripted generic one, see get_namedtuple_type.
    """
    return _is_namedtuple_class(get_namedtuple_type(typehint))


def is_structured_value_type(typehint) -> bool:
    """Whether a type hint is a structure of named keys or fields, i.e. a TypedDict or a NamedTuple.

    Their value is not a class to instantiate, so it is never given as a class
    path and a ``--*.help`` option refers to them by name.
    """
    return is_typed_dict(typehint) or is_namedtuple(typehint)


def get_namedtuple_annotations(namedtuple, logger=None) -> dict:
    """Returns the resolved annotation of each field of a NamedTuple.

    A field without an annotation, i.e. from an untyped ``collections.namedtuple``,
    accepts any value, the same as an unparameterized ``dict``.
    """
    from ._postponed_annotations import get_global_vars

    typehint = namedtuple
    namedtuple = get_namedtuple_type(typehint)
    type_var_map = get_type_var_map(typehint, namedtuple)
    annotations: dict = {}
    for cls in reversed(namedtuple.__mro__):
        annotations.update(getattr(cls, "__annotations__", None) or {})
    annotations = {f: annotations[f] for f in namedtuple._fields if f in annotations}
    global_vars = get_global_vars(namedtuple, logger)
    resolved = resolve_module_annotations(namedtuple.__module__, annotations, global_vars, logger)
    return {f: resolve_annotation_type_vars(resolved.get(f, Any), type_var_map) for f in namedtuple._fields}


def get_namedtuple_value_as_dict(val, namedtuple, fields) -> dict:
    """Returns the fields given for a NamedTuple as a dict, from any of its accepted spellings."""
    if isinstance(val, namedtuple):
        return val._asdict()
    if isinstance(val, (list, tuple)):
        if len(val) > len(fields):
            raise_unexpected_value(f"Expected at most {len(fields)} values", val)
        return dict(zip(fields, val))
    if not isinstance(val, dict):
        raise_unexpected_value(f"Expected a NamedTuple {namedtuple.__name__}, given as an array or an object", val)
    return val.copy()


def is_typed_dict_subtype(subtype, typed_dict, logger=None) -> bool:
    # TypedDicts don't support issubclass, so as specified in PEP 589 the check is done
    # structurally, i.e. the subtype must have all keys of the typed dict, with the same
    # types and requiredness.
    if not is_typed_dict(subtype):
        return False
    if subtype is typed_dict:
        return True
    annotations = get_typed_dict_annotations(typed_dict, logger)
    sub_annotations = get_typed_dict_annotations(subtype, logger)
    for key, annotation in annotations.items():
        if key not in sub_annotations:
            return False
        if get_typed_dict_key_type(sub_annotations[key]) != get_typed_dict_key_type(annotation):
            return False
    required_keys = get_typed_dict_required_keys(typed_dict, annotations)
    sub_required_keys = get_typed_dict_required_keys(subtype, sub_annotations)
    return required_keys == sub_required_keys & annotations.keys()


def is_importable_module_path(val) -> bool:
    """Whether a value is the import path of a module, checked without importing it.

    Only the parent packages of the module get imported, which is unavoidable
    since they are the ones that know how to find their submodules.
    """
    if not isinstance(val, str) or not all(p.isidentifier() for p in val.split(".")):
        return False
    if val in sys.modules:
        return True
    try:
        return find_spec(val) is not None
    except (ImportError, AttributeError, TypeError, ValueError):
        return False


type_expression_types = {UnionType: "UnionType", GenericAlias: "GenericAlias"}


def resolve_type_expression_node(node):
    """Returns the type that an ast node of a type expression represents."""
    if isinstance(node, ast.Constant):
        return NoneType if node.value is None else node.value
    if isinstance(node, ast.Name):
        for namespace in (builtins, typing):
            if hasattr(namespace, node.id):
                return getattr(namespace, node.id)
        raise ValueError(f"Not a builtin or typing name: {node.id}")
    if isinstance(node, ast.Attribute):
        return import_object(ast.unparse(node))
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return resolve_type_expression_node(node.left) | resolve_type_expression_node(node.right)
    if isinstance(node, ast.Subscript):
        return resolve_type_expression_node(node.value)[resolve_type_expression_node(node.slice)]
    if isinstance(node, ast.Tuple):
        return tuple(resolve_type_expression_node(e) for e in node.elts)
    if isinstance(node, ast.List):
        return [resolve_type_expression_node(e) for e in node.elts]
    raise ValueError(f"Unsupported type expression: {ast.unparse(node)}")


def str_to_type_expression(val: str):
    """Returns the type that a string type expression represents, e.g. ``"int | str"``.

    The expression is resolved from its ast instead of being evaluated, such that only
    names, dot import paths, unions and subscripts are accepted, i.e. no arbitrary code.
    """
    if not isinstance(val, str):
        raise ValueError(f"Expected a string, got {type(val)}")
    return resolve_type_expression_node(ast.parse(val, mode="eval").body)


def adapt_typehints(
    val,
    typehint,
    serialize=False,
    instantiate_classes=False,
    prev_val=None,
    orig_val=None,
    append=False,
    enable_path=False,
    sub_add_kwargs=None,
    default=None,
    logger=None,
):
    # A module import path equal to the default still needs to be imported on instantiation
    if type(val) in {str, bool, int, float} and val == default and not (instantiate_classes and typehint is ModuleType):
        return val

    adapt_kwargs = {
        "serialize": serialize,
        "instantiate_classes": instantiate_classes,
        "prev_val": prev_val,
        "orig_val": orig_val,
        "append": append,
        "enable_path": enable_path,
        "sub_add_kwargs": sub_add_kwargs or {},
        "logger": logger,
    }
    if isinstance(val, ComposedConfig):
        return adapt_composed_config(val, typehint, adapt_kwargs)
    subtypehints = getattr(typehint, "__args__", None)
    typehint_origin = get_typehint_origin(typehint) or typehint
    if type(typehint_origin) in typed_dict_meta_types:
        # a subscripted generic TypedDict is validated as its unsubscripted form, see get_typed_dict_type
        subtypehints = None
        typehint_origin = dict
    unset_sentinel = get_parsing_setting("unset_sentinel")

    # Any, object and unvalidated, i.e. no validation
    if accepts_any_value(typehint):
        type_val = type(val)
        if get_registered_type(type_val) or is_subclass(type_val, Enum):
            if not serialize:  # when serializing this is done by serialize_unvalidated
                val = adapt_typehints(val, type_val, **adapt_kwargs)
        elif isinstance(val, str) and not serialize:
            with suppress(*get_loader_exceptions()):
                val, _ = parse_value_or_config(val, enable_path=False, simple_types=True)
        val = adapt_classes_any(val, typehint, serialize, instantiate_classes, sub_add_kwargs)
        if serialize:
            val = serialize_unvalidated(val, adapt_kwargs)

    # Literal
    elif typehint_origin in literal_types:
        if val not in subtypehints and isinstance(val, str):
            subtypes = tuple(type(v) for v in subtypehints if type(v) is not str)
            if subtypes:
                try:
                    val = adapt_typehints(val, Union[subtypes], **adapt_kwargs)
                except ValueError:
                    # the error is that of the literal
                    pass
        if val not in subtypehints:
            raise_unexpected_value(f"Expected type: {type_to_str(typehint)}", val)

    # PEP 661 sentinel, which only accepts itself, given as its import path
    elif is_sentinel(typehint):
        import_path = get_import_path(typehint)
        if isinstance(val, str) and val == import_path:
            val = typehint
        if val is not typehint:
            raise_unexpected_value(f"Expected the sentinel {import_path}", val)
        if serialize:
            val = import_path

    # Basic types
    elif typehint in leaf_types:
        if isinstance(val, str) and typehint is not str:
            val = load_basic_type_value(val)
        if typehint is float and (
            (isinstance(val, int) and not isinstance(val, bool))
            or (isinstance(val, str) and float_inf_nan_pattern.fullmatch(val))  # as argparse type=float
        ):
            val = float(val)
        if not isinstance(val, typehint) or (typehint in (int, float) and isinstance(val, bool)):
            raise_unexpected_value(f"Expected type: {type_to_str(typehint)}", val)

    # Annotated
    elif is_annotated(typehint):
        if not serialize and is_annotated_validator(typehint):
            try:
                val = validate_annotated(val, typehint)
            except Exception as ex:
                raise_unexpected_value(str(ex), val, ex)
        else:
            val = adapt_typehints(val, typehint_origin, **adapt_kwargs)

    # Registered types
    elif get_registered_type(typehint):
        registered_type = get_registered_type(typehint)
        if serialize:
            if not registered_type.is_value_of_type(val):
                val = registered_type.deserializer(val)  # serializers can accept values of other types, e.g. str
            val = registered_type.serializer(val)
        elif not serialize and not registered_type.is_value_of_type(val):
            val = registered_type.deserializer(val)

    # Enum
    elif is_subclass(typehint, Enum):
        if serialize:
            if isinstance(val, typehint):
                val = val.name
        elif not isinstance(val, typehint):
            try:
                val = typehint[val]
            except (KeyError, TypeError) as ex:  # TypeError for unhashable values, e.g. a list
                raise_unexpected_value(
                    f"Expected a member of {type_to_str(typehint)}: {iter_to_set_str(typehint.__members__)}", val, ex
                )

    # Type
    elif typehint in {Type, type} or typehint_origin in {Type, type}:
        if serialize:
            val = object_path_serializer(val)
        elif not serialize and not isinstance(val, type):
            path = val
            val = import_object(val)
            if typehint in {Type, type} or accepts_any_value(subtypehints[0]):
                valid = isinstance(val, type)
            elif is_typed_dict(subtypehints[0]):
                valid = is_typed_dict_subtype(val, subtypehints[0], logger)
            else:
                valid = is_subclass(val, subtypehints[0])
            if not valid:
                raise_unexpected_value(f"Expected type: {type_to_str(typehint)}, given as an import path", path)

    # Module
    elif typehint is ModuleType:
        if isinstance(val, ModuleType):
            if not instantiate_classes:
                val = val.__name__
        else:
            if isinstance(val, str):
                check_import_path(val)
            if not is_importable_module_path(val):
                raise_unexpected_value("Expected an import path corresponding to a module", val)
            elif instantiate_classes:
                val = import_module(val)

    # UnionType and GenericAlias
    elif typehint in type_expression_types:
        if isinstance(val, typehint):
            if serialize:
                val = str(val)
        else:
            expected = f"Expected a string with a {type_expression_types[typehint]} type expression"
            try:
                type_expression = str_to_type_expression(val)
            except ImportDenied:
                raise
            except Exception as ex:
                raise_unexpected_value(expected, val, ex)
            if not isinstance(type_expression, typehint):
                raise_unexpected_value(expected, val)
            if not serialize:
                val = type_expression

    # Union
    elif typehint_origin == Union:
        vals = []
        sorted_subtypes = sort_subtypes_for_union(subtypehints, val, prev_val, append)
        # a secret must not be sent to a remote filesystem or server just to check whether it is a path
        has_secret = any(is_secret_type(s) for s in sorted_subtypes)
        with disable_remote_relative_paths(has_secret):
            for subtype in sorted_subtypes:
                try:
                    # a pristine value, since adapting can modify it in place
                    subtype_val = adapt_typehints(pristine_value(val), subtype, **adapt_kwargs)
                except Exception as ex:
                    if instantiate_classes and is_valid_value(val, subtype, adapt_kwargs):
                        raise  # an exception of the instantiated code, not of the value being of another subtype
                    if subtype is str and not isinstance(val, str) and isinstance(orig_val, str):
                        vals.append(orig_val)
                        continue
                    vals.append(ex)
                    continue
                vals.append(subtype_val)
                if not sub_defaults_invalidate_value(subtype_val, subtype, sorted_subtypes, adapt_kwargs):
                    break
        if all(isinstance(v, Exception) for v in vals):
            raise_union_unexpected_value(typehint, sorted_subtypes, val, vals)
        val = next((v for v in reversed(vals) if not isinstance(v, Exception)))

    # Tuple or Set
    elif typehint_origin in tuple_set_origin_types:
        if not isinstance(val, (list, tuple, set, frozenset)):
            raise_unexpected_value(f"Expected type: {type_to_str(typehint)}", val)
        val = list(val)
        if subtypehints is not None:
            is_tuple = typehint_origin in {Tuple, tuple}
            is_ellipsis = is_ellipsis_tuple(typehint)
            if is_tuple and not is_ellipsis and len(val) != len(subtypehints):
                raise_unexpected_value(f"Expected a tuple with {len(subtypehints)} elements", val)
            for n, v in enumerate(val):
                subtypehint = subtypehints[0 if is_ellipsis or not is_tuple else n]
                val[n] = adapt_typehints(v, subtypehint, **adapt_kwargs)
        if not serialize:
            if typehint_origin in {Tuple, tuple}:
                val = tuple(val)
            elif all(isinstance(v, abc.Hashable) for v in val):
                val = frozenset(val) if typehint_origin is frozenset else set(val)
            # values that are not hashable, e.g. subclass specs, are kept as a
            # list and become a set once the classes are instantiated

    # List, Iterable or Sequence
    elif typehint_origin in sequence_origin_types:
        if isinstance(prev_val, deque):
            prev_val = list(prev_val)
        if append:
            adapt_kwargs.pop("prev_val")
            if prev_val is unset_sentinel:
                prev_val = []
            elif not isinstance(prev_val, list):
                try:
                    prev_val = [adapt_typehints(prev_val, subtypehints[0], **adapt_kwargs)]
                except Exception:
                    prev_val = []
            val_is_list = isinstance(val, list)
            val = prev_val + (val if val_is_list else [val])
            prev_val = prev_val + [None] * (len(val) - len(prev_val) if val_is_list else 1)
        if isinstance(val, NestedArg) and subtypehints is not None:
            val = (prev_val[:-1] if isinstance(prev_val, list) else []) + [val]
        elif isinstance(val, Iterable) and not isinstance(val, (list, str)) and type(val) not in mapping_origin_types:
            val = list(val)
        elif not isinstance(val, list):
            raise_unexpected_value(f"Expected type: {type_to_str(typehint)}", val)
        if subtypehints is not None:
            # the kwargs are not copied, since nothing modifies them, and copies per item are costly
            for n, v in enumerate(val):
                adapt_kwargs_n = adapt_kwargs
                if isinstance(prev_val, list) and len(prev_val) == len(val):
                    adapt_kwargs_n = {**adapt_kwargs, "prev_val": prev_val[n]}
                try:
                    val[n] = adapt_typehints(v, subtypehints[0], **adapt_kwargs_n)
                except ValueError as ex:
                    prepend_error_subkey(ex, f"[{n}]")
                    raise
        if typehint_origin is deque:
            val = list(val) if serialize else deque(val)
        elif typehint_origin is abc.Iterator and instantiate_classes:
            # only on instantiation, since an iterator would be exhausted by e.g. a dump
            val = iter(val)

    # Dict, Mapping
    elif typehint_origin in mapping_origin_types:
        if not serialize and not instantiate_classes:
            validate_subclass_spec_in_mapping(val, typehint, subtypehints, sub_add_kwargs)
        if isinstance(val, NestedArg):
            if isinstance(prev_val, abc.Mapping):
                prev_val = dict(prev_val)
                if isinstance(val.key, str) and "." in val.key:
                    key_prefix, key_suffix = val.key.split(".", 1)
                    val = {**prev_val, key_prefix: {key_suffix: val.val}}
                else:
                    val = {**prev_val, val.key: val.val}
            else:
                val = {val.key: val.val}
        elif isinstance(val, (MappingProxyType, ChainMap)):
            val = dict(val)
        elif not isinstance(val, dict):
            raise_unexpected_value(f"Expected type: {type_to_str(typehint)}", val)
        if typehint_origin is Counter:
            # a Counter is subscripted only with the type of its keys, and its values are always int
            subtypehints = (subtypehints[0] if subtypehints else Any, int)
        if subtypehints is not None:
            if subtypehints[0] == int:
                cast = str if serialize else cast_int
                val = {cast(k): v for k, v in val.items()}
            for k, v in val.items():
                if "linked_targets" in adapt_kwargs["sub_add_kwargs"]:
                    kwargs = deepcopy(adapt_kwargs)
                    sub_add_kwargs = kwargs["sub_add_kwargs"]
                    sub_add_kwargs["linked_targets"] = {
                        t[len(k + ".") :] for t in sub_add_kwargs["linked_targets"] if t.startswith(k + ".")
                    }
                    sub_add_kwargs["linked_targets"] = {
                        t[len("init_args.") :] if t.startswith("init_args.") else t
                        for t in sub_add_kwargs["linked_targets"]
                    }
                else:
                    kwargs = adapt_kwargs.copy()
                if kwargs.get("prev_val"):
                    if isinstance(kwargs["prev_val"], abc.Mapping):
                        kwargs["prev_val"] = kwargs["prev_val"].get(k)
                    else:
                        kwargs["prev_val"] = None
                try:
                    val[k] = adapt_typehints(v, subtypehints[1], **kwargs)
                except ValueError as ex:
                    prepend_error_subkey(ex, f".{k}")
                    raise
        if is_typed_dict(typehint):
            dict_annotations = get_typed_dict_annotations(typehint, logger)
            required_keys = get_typed_dict_required_keys(typehint, dict_annotations)
            missing_keys = required_keys - val.keys()
            if missing_keys:
                raise_unexpected_value(f"Missing required keys: {missing_keys}", val)
            extra_items = get_typed_dict_extra_items(typehint)
            extra_keys = val.keys() - dict_annotations.keys()
            if extra_keys and is_no_extra_items(extra_items):
                raise_unexpected_value(f"Unexpected keys: {extra_keys}", val)
            for k, v in val.items():
                # what can't be validated accepts any value, as the help shows it
                key_type = dict_annotations[k] if k in dict_annotations else extra_items
                val[k] = adapt_typehints(v, replace_unvalidatable_typehints(key_type), **adapt_kwargs)
        if typehint_origin is MappingProxyType and not serialize:
            val = MappingProxyType(val)
        elif typehint_origin in {OrderedDict, Counter, ChainMap}:
            val = dict(val) if serialize else typehint_origin(val)

    # TypedDict Required, NotRequired and ReadOnly
    elif typehint_origin in typed_dict_key_qualifiers:
        assert len(subtypehints) == 1, "A TypedDict key qualifier requires a single type argument"
        val = adapt_typehints(val, subtypehints[0], **adapt_kwargs)

    # NamedTuple
    elif is_namedtuple(typehint):
        annotations = get_namedtuple_annotations(typehint, logger)
        # a subscripted generic NamedTuple is built as its unsubscripted form, see get_namedtuple_type
        typehint = get_namedtuple_type(typehint)
        fields = typehint._fields
        if isinstance(val, NestedArg):
            prev = prev_val._asdict() if isinstance(prev_val, typehint) else prev_val
            field, field_val = val.key, val.val
            if isinstance(field, str) and "." in field:
                # kept as a NestedArg, so that the field merges it with its own previous value
                field, sub_key = field.split(".", 1)
                field_val = NestedArg(key=sub_key, val=field_val)
            val = {**prev, field: field_val} if isinstance(prev, dict) else {field: field_val}
        val = get_namedtuple_value_as_dict(val, typehint, fields)
        extra_fields = val.keys() - set(fields)
        if extra_fields:
            raise_unexpected_value(f"Unexpected fields: {extra_fields}", val)
        missing_fields = set(fields) - typehint._field_defaults.keys() - val.keys()
        if missing_fields:
            raise_unexpected_value(f"Missing required fields: {missing_fields}", val)
        for k, v in val.items():
            kwargs = adapt_kwargs.copy()
            if kwargs.get("prev_val"):
                prev_field = kwargs["prev_val"]
                prev_field = prev_field._asdict() if isinstance(prev_field, typehint) else prev_field
                kwargs["prev_val"] = prev_field.get(k) if isinstance(prev_field, dict) else None
            # what can't be validated accepts any value, as the help shows it
            val[k] = adapt_typehints(v, replace_unvalidatable_typehints(annotations[k]), **kwargs)
        if not serialize:
            val = typehint(**val)

    # Hashable and Sized, which accept any value that is hashable or that has a length
    elif typehint_origin in structural_types:
        if typehint_origin is abc.Hashable and not serialize:
            val = lists_to_tuples(val)  # a list is never hashable, and json and yaml have no tuples
        if typehint_origin is abc.Sized and isinstance(val, dict) and "class_path" in val:
            raise_unexpected_value("Subclass specs are not supported for Sized", val)
        if not is_structural_instance(val, typehint_origin):
            raise_unexpected_value(f"Expected type: {type_to_str(typehint)}", val)

    # Callable
    elif (
        typehint_origin in callable_origin_types
        or typehint in callable_origin_types
        or is_instance_factory_protocol(typehint, logger)
    ):
        if serialize:
            if is_subclass_spec(val):
                val, partial_skip_args = adapt_partial_callable_class(typehint, val)
                val = adapt_class_type(val, True, False, sub_add_kwargs, partial_skip_args=partial_skip_args)
            elif val is None:
                raise_unexpected_value(f"Type {type_to_str(typehint)} does not accept None", val)
            else:
                val = serialize_as_import_path(val)
        else:
            adapted = adapt_subconfig_path(val, typehint, adapt_kwargs)
            if adapted is not not_a_subconfig_path:
                return adapted
            try:
                val_input = val
                if inspect.isclass(val) and ActionTypeHint.is_return_subclass_typehint(typehint):
                    val = Namespace(class_path=get_code_given_class_path(val))
                elif isinstance(val, str):
                    class_path = val
                    return_type = get_callable_return_type(typehint)
                    if "." not in val and return_type:
                        class_path = resolve_class_path_by_name(return_type, val)
                    val_obj = import_object(class_path)
                    if inspect.isclass(val_obj):
                        val = Namespace(class_path=class_path)
                    elif callable(val_obj):
                        subclass_types = get_subclass_types(return_type, subscripted_protocols=True)
                        if subclass_types and not function_returns_subclass(val_obj, subclass_types, logger):
                            raise ImportError(
                                f"Expected '{class_path}' to be a function that returns {type_to_str(return_type)}."
                            )
                        val = val_obj
                    else:
                        raise ImportError(f"Unexpected import object {val_obj}")
                if isinstance(val, (dict, Namespace, NestedArg)):
                    if prev_val is unset_sentinel:
                        return_type = get_callable_return_type(typehint)
                        if return_type and not inspect.isabstract(return_type) and not is_protocol(return_type):
                            with suppress(ValueError):
                                prev_val = Namespace(class_path=get_import_path(return_type))
                                set_implicit_source(prev_val, "class_path")
                    val = subclass_spec_as_namespace(val, prev_val)
                    if not is_subclass_spec(val):
                        raise ImportError(
                            f"Dict must include a class_path and optionally init_args, but got {val_input}"
                        )
                    val, partial_skip_args = adapt_partial_callable_class(typehint, val)
                    val_class = import_object(val["class_path"])
                    if is_protocol(val_class) or inspect.isabstract(val_class):
                        kind = "a protocol" if is_protocol(val_class) else "abstract"
                        raise ImportError(f"Expected an instantiatable class, but {val['class_path']} is {kind}.")
                    if inspect.isclass(val_class) and partial_skip_args is None:
                        # partial_skip_args is only None when not a subclass of the return type. For a
                        # protocol, the class can instead be one whose instances implement it.
                        return_type = get_callable_return_type(typehint)
                        subclass_types = get_subclass_types(return_type)
                        if subclass_types and not implements_protocol(val_class, typehint):
                            expected = (
                                "implement" if all(is_protocol(t) for t in subclass_types) else "be a subclass of"
                            )
                            message = f"Expected '{val['class_path']}' to {expected} {type_to_str(return_type)}"
                            if is_protocol(typehint):
                                message += f", or its instances to implement {type_to_str(typehint)}"
                            raise ImportError(f"{message}.")
                        if not callable_instances(val_class):
                            raise ImportError(
                                f"Expected '{val['class_path']}' to be a class that instantiates into callable "
                                f"or a subclass of {type_to_str(return_type or typehint)}."
                            )
                    val["class_path"] = get_import_path(val_class)
                    val = adapt_class_type(
                        val,
                        False,
                        instantiate_classes,
                        sub_add_kwargs,
                        partial_skip_args=partial_skip_args,
                        prev_val=prev_val,
                        orig_val=orig_val,
                    )
                elif not callable(val):
                    # e.g. a list, which without this would be accepted unchanged, silently
                    # preventing the resolution by other subtypes when part of a union
                    raise ImportError(f"Expected an import path or a subclass spec, but got {val_input}")
            except ArgumentError as ex:  # of the init_args, which already says what the value is
                error = indent_text(str(ex))
                raise_unexpected_value(f"Problem with given class_path {val['class_path']!r}:\n{error}", exception=ex)
            except (ImportError, AttributeError) as ex:
                raise_unexpected_value(
                    f"Type {type_to_str(typehint)} expects a function or a callable class: {ex}", val, ex
                )

    # Subclass
    elif inspect.isclass(typehint_origin):
        if is_instance_or_supports_protocol(val, typehint):
            if serialize:
                val = serialize_as_import_path(val)
            return val
        if serialize and isinstance(val, str):
            return val

        adapted = adapt_subconfig_path(val, typehint, adapt_kwargs)
        if adapted is not not_a_subconfig_path:
            return adapted

        prev_implicit_defaults = False
        if prev_val is unset_sentinel and not inspect.isabstract(typehint) and not is_protocol(typehint):
            with suppress(ValueError):
                # implicit prev_val class_path
                prev_val = Namespace(class_path=get_code_given_class_path(typehint))
                set_implicit_source(prev_val, "class_path")
                if parse_kwargs.get().get("defaults") is True:
                    prev_implicit_defaults = True

        if isinstance(prev_val, (dict, Namespace)) and "class_path" not in prev_val:
            # implicit prev_val init_args
            prev_val = Namespace(class_path=None, init_args=Namespace(prev_val))

        val_input = val
        if (isinstance(prev_val, (dict, Namespace)) and prev_val["class_path"] is None) or (
            isinstance(val, NestedArg) and is_subclasses_disabled(typehint)
        ):
            class_type_path = Namespace(class_path=get_code_given_class_path(typehint))
            set_implicit_source(class_type_path, "class_path")
            val = subclass_spec_as_namespace(val, class_type_path)
        else:
            val = subclass_spec_as_namespace(val, prev_val)
        if val and not is_subclass_spec(val) and "init_args" not in val:
            # implicit val class_path
            val = Namespace(class_path=get_code_given_class_path(typehint), init_args=val)
            set_implicit_source(val, "class_path")

        if not is_subclass_spec(val):
            msg = "Does not implement protocol" if is_protocol(typehint) else "Not a valid subclass of"
            raise_unexpected_value(
                f"{msg} {typehint.__name__}. Got value: {val_input}\n"
                "Subclass types expect one of:\n"
                "- a class path (str)\n"
                "- a dict with class_path entry\n"
                "- a dict without class_path but with init_args entry (class path given previously)\n"
                "- a dict with parameters accepted by the base class (implicit class_path)"
            )

        try:
            class_path = resolve_class_path_by_name(typehint, val["class_path"])
            if "." not in class_path:  # not resolved to a subclass
                raise_class_path_error(
                    f"Expected a dot import path or the name of a known subclass of {typehint.__name__}. "
                    f"Got value: {class_path}{known_subclasses_suffix(typehint)}"
                )
            val_class = import_object(class_path)
            if not val.get("init_args") and is_instance_or_supports_protocol(val_class, typehint):
                return val_class  # importable instance
            if is_protocol(val_class) or inspect.isabstract(val_class):
                kind = "a protocol" if is_protocol(val_class) else "abstract"
                raise_class_path_error(
                    f"Expected an instantiatable class, but {val['class_path']} is {kind}"
                    f"{known_subclasses_suffix(typehint)}"
                )
            if (
                is_subclasses_disabled(typehint)
                and inspect.isclass(val_class)
                and val_class is not get_generic_origin(typehint)
            ):
                raise_class_path_error(subclasses_disabled_message(typehint, val["class_path"]))
            subclass = True
            if not is_subclass_or_implements_protocol(val_class, typehint):
                subclass = False
                if not inspect.isclass(val_class) and callable(val_class):
                    from ._postponed_annotations import get_return_type

                    return_type = get_return_type(val_class, logger)
                    if is_subclass_or_implements_protocol(return_type, typehint):
                        subclass = True
            elif prev_implicit_defaults:
                inner_parser = ActionTypeHint.get_class_parser(typehint, sub_add_kwargs)
                prev_val.init_args = inner_parser.get_defaults()
                if prev_val.class_path != class_path:
                    inner_parser = ActionTypeHint.get_class_parser(val_class, sub_add_kwargs)
                    for key in inner_parser.get_defaults().keys():
                        prev_val.init_args.pop(key, None)
            if not subclass:
                msg = "implement protocol" if is_protocol(typehint) else "correspond to a subclass of"
                raise_class_path_error(
                    f"Import path {val['class_path']} does not {msg} {typehint.__name__}"
                    f"{known_subclasses_suffix(typehint)}"
                )
            val["class_path"] = class_path
            val = adapt_class_type(
                val,
                serialize,
                instantiate_classes,
                sub_add_kwargs,
                prev_val=prev_val,
                typehint=typehint,
                orig_val=orig_val,
            )
        except (ImportError, AttributeError, AssertionError, ArgumentError) as ex:
            if instantiate_classes and is_valid_value(val_input, typehint, adapt_kwargs):
                raise  # an exception of the instantiated code, not of the given value
            class_path = val if isinstance(val, str) else val["class_path"]
            error = indent_text(str(ex))
            message = f"Problem with given class_path {class_path!r}:\n{error}"
            if isinstance(ex, ArgumentError):  # of the init_args, thus not related to which the subclasses are
                raise_unexpected_value(message, exception=ex)
            raise_class_path_error(message + known_subclasses_suffix(typehint), exception=ex)

    # TypeAliasType -- 3.12 `type x = y` or manually via typing_extensions
    elif is_alias_type(typehint):
        return adapt_typehints(val, get_alias_target(typehint), **adapt_kwargs)

    # NewType -- validated as the supertype that it stands for
    elif is_new_type(typehint):
        return adapt_typehints(val, get_new_type_supertype(typehint), **adapt_kwargs)

    # LiteralString -- at runtime there is no way to tell it apart from a str
    elif is_literal_string(typehint):
        return adapt_typehints(val, str, **adapt_kwargs)

    else:
        raise RuntimeError(f"The code should never reach here: typehint={typehint}")  # pragma: no cover

    return val


protocol_irrelevant_dunder_methods = {
    "__init__",
    "__new__",
    "__del__",
    "__getattr__",
    "__getattribute__",
    "__setattr__",
    "__delattr__",
    "__reduce__",
    "__reduce_ex__",
    "__getstate__",
    "__setstate__",
    "__subclasshook__",
}


def get_protocol_signature(function, logger, skip_self: bool = False):
    """Returns the parameters and return type of a function, with annotations resolved.

    In contrast to get_signature_parameters, the signature is taken as declared, i.e. ``*args`` and
    ``**kwargs`` are not resolved into the parameters that they might accept, since for protocols
    what matters is how the function can be called.
    """
    from jsonargparse._parameter_resolvers import ParamData, parameter_attributes
    from jsonargparse._postponed_annotations import evaluate_postponed_annotations, get_return_type

    signature = inspect.signature(function)
    params = [ParamData(**{a: getattr(p, a) for a in parameter_attributes}) for p in signature.parameters.values()]
    evaluate_postponed_annotations(params, function, None, logger)
    for param in params:
        if param.annotation is None:
            param.annotation = NoneType  # what strings and type arguments resolve to
    return (params[1:] if skip_self else params), get_return_type(function, logger)


def get_protocol_method_signature(class_type, name, logger):
    """Returns the parameters (excluding self) and return type of a method, see get_protocol_signature."""
    method = inspect.getattr_static(class_type, name)
    skip_self = not isinstance(method, staticmethod)
    if isinstance(method, (staticmethod, classmethod)):
        method = method.__func__
    if not inspect.isfunction(method):
        raise ValueError(f"Expected {class_type.__name__}.{name} to be a function, but got {method}.")
    return get_protocol_signature(method, logger, skip_self=skip_self)


def type_var_wildcard_matches(proto_annotation, value_annotation) -> bool:
    """Whether two types are equal, a TypeVar in either of them matching any type.

    A generic protocol is written in terms of its own TypeVars and an
    implementation in terms of its own or of concrete types, so a TypeVar is
    compared as a wildcard, like a static type checker does. Otherwise a generic
    protocol could never be implemented.
    """
    if isinstance(proto_annotation, TypeVar) or isinstance(value_annotation, TypeVar):
        return True
    if proto_annotation == value_annotation:
        return True
    proto_origin = get_typehint_origin(proto_annotation)
    if proto_origin is None or proto_origin != get_typehint_origin(value_annotation):
        return False
    proto_args = getattr(proto_annotation, "__args__", None)
    value_args = getattr(value_annotation, "__args__", None)
    if not isinstance(proto_args, tuple) or not isinstance(value_args, tuple) or len(proto_args) != len(value_args):
        return False
    if proto_origin is Union:
        # the subtypes of a union are unordered, so each one must match some unmatched other one
        unmatched = list(value_args)
        for proto_arg in proto_args:
            match = next((v for v in unmatched if type_var_wildcard_matches(proto_arg, v)), None)
            if match is None:
                return False
            unmatched.remove(match)
        return True
    return all(type_var_wildcard_matches(p, v) for p, v in zip(proto_args, value_args))


def protocol_type_matches(proto_annotation, value_annotation, value_any_accepted: bool = False) -> bool:
    """Whether a type in an implementation is accepted for the corresponding type in a protocol."""
    if proto_annotation is inspect.Parameter.empty or proto_annotation == Any:
        return True
    if value_any_accepted and (value_annotation is inspect.Parameter.empty or value_annotation == Any):
        return True
    return type_var_wildcard_matches(proto_annotation, value_annotation)


def protocol_var_param_matches(proto_param, value_var_param) -> bool:
    """Whether an implementation *args/**kwargs can stand in for a protocol parameter."""
    return value_var_param is not None and protocol_type_matches(
        proto_param.annotation, value_var_param.annotation, value_any_accepted=True
    )


def split_signature_params(params):
    kinds = inspect.Parameter
    positional = [p for p in params if p.kind in (kinds.POSITIONAL_ONLY, kinds.POSITIONAL_OR_KEYWORD)]
    keyword_only = {p.name: p for p in params if p.kind is kinds.KEYWORD_ONLY}
    var_positional = next((p for p in params if p.kind is kinds.VAR_POSITIONAL), None)
    var_keyword = next((p for p in params if p.kind is kinds.VAR_KEYWORD), None)
    return positional, keyword_only, var_positional, var_keyword


def protocol_params_match(proto_params, value_params) -> bool:
    """Whether a method can be called in all the ways that a protocol method can be called.

    Types are required to match exactly, except when the protocol has no annotation or ``Any``, in
    which case any type in the implementation is accepted.
    """
    proto_pos, proto_kw, proto_args, proto_kwargs = split_signature_params(proto_params)
    value_pos, value_kw, value_args, value_kwargs = split_signature_params(value_params)
    empty = inspect.Parameter.empty

    # arbitrary extra arguments accepted by the protocol must also be accepted by the implementation
    if proto_args and not protocol_var_param_matches(proto_args, value_args):
        return False
    if proto_kwargs and not protocol_var_param_matches(proto_kwargs, value_kwargs):
        return False

    matched: set = set()  # indexes of value_pos already accounted for

    # parameters that the protocol accepts positionally
    for num, proto_param in enumerate(proto_pos):
        if num >= len(value_pos):
            # only *args, or *args and **kwargs when also accepted by keyword, can stand in
            if not protocol_var_param_matches(proto_param, value_args):
                return False
            if proto_param.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD and not protocol_var_param_matches(
                proto_param, value_kwargs
            ):
                return False
            continue
        value_param = value_pos[num]
        if proto_param.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD and (
            value_param.kind is not inspect.Parameter.POSITIONAL_OR_KEYWORD or value_param.name != proto_param.name
        ):
            return False  # names only irrelevant when the protocol accepts the parameter positionally only
        if not protocol_type_matches(proto_param.annotation, value_param.annotation):
            return False
        if proto_param.default is not empty and value_param.default is empty:
            return False
        matched.add(num)

    # parameters that the protocol only accepts by keyword
    for name, proto_param in proto_kw.items():
        value_param = value_kw.get(name)
        if value_param is None:
            # a parameter accepted both positionally and by keyword also works
            num = next(
                (
                    n
                    for n, p in enumerate(value_pos)
                    if p.name == name and n not in matched and p.kind is inspect.Parameter.POSITIONAL_OR_KEYWORD
                ),
                None,
            )
            if num is None:
                if not protocol_var_param_matches(proto_param, value_kwargs):
                    return False
                continue
            value_param = value_pos[num]
            matched.add(num)
        if not protocol_type_matches(proto_param.annotation, value_param.annotation):
            return False
        if proto_param.default is not empty and value_param.default is empty:
            return False

    # parameters only in the implementation must be optional and accept what the protocol might give
    for num, value_param in enumerate(value_pos):
        if num in matched:
            continue
        if value_param.default is empty:
            return False
        if proto_args and not protocol_type_matches(proto_args.annotation, value_param.annotation):
            return False
    return all(p.default is not empty for n, p in value_kw.items() if n not in proto_kw)


def get_protocol_members(protocol) -> list[str]:
    """Returns the names of the methods that an implementation of a protocol must have."""
    members = []
    for name, _ in inspect.getmembers(protocol, predicate=inspect.isfunction):
        is_dunder = name.startswith("__") and name.endswith("__")
        if (not is_dunder and name.startswith("_")) or (is_dunder and name in protocol_irrelevant_dunder_methods):
            continue
        members.append(name)
    return members


def substitute_protocol_type_vars(proto_params, proto_return, type_var_map):
    """Substitutes in place the TypeVars in the parameters and returns the substituted return type.

    A subscripted generic protocol is implemented by what its type arguments say,
    e.g. Proto[int] by a run(self, x: int), the same as static type checkers do.
    """
    for param in proto_params:
        param.annotation = substitute_type_vars(param.annotation, type_var_map)
    return substitute_type_vars(proto_return, type_var_map)


def implements_protocol(value, protocol) -> bool:
    if not is_protocol(protocol) or value is object:
        return False
    if inspect.isfunction(value):
        return function_implements_protocol(value, protocol)
    value_origin = get_generic_origin(value)
    if not inspect.isclass(value_origin):
        return False
    value_type_var_map = get_type_var_map(value, value_origin)
    origin = get_protocol_origin(protocol)
    type_var_map = get_type_var_map(protocol, origin)
    protocol = origin

    logger = parse_logger(True, "implements_protocol")
    members = get_protocol_members(protocol)
    for name in members:
        if not hasattr(value_origin, name):
            return False
        try:
            value_params, value_return = get_protocol_method_signature(value_origin, name, logger)
        except (ValueError, TypeError):
            return False
        value_return = substitute_protocol_type_vars(value_params, value_return, value_type_var_map)
        proto_params, proto_return = get_protocol_method_signature(protocol, name, logger)
        proto_return = substitute_protocol_type_vars(proto_params, proto_return, type_var_map)
        if not protocol_params_match(proto_params, value_params):
            return False
        if not protocol_type_matches(proto_return, value_return):
            return False
    return True if members else False


def function_implements_protocol(function, protocol) -> bool:
    """Whether a function can be called in all the ways that the __call__ of a protocol can.

    Only a protocol whose single method is __call__ can be implemented by a function,
    since a function doesn't have any other method.
    """
    origin = get_protocol_origin(protocol)
    if get_protocol_members(origin) != ["__call__"]:
        return False
    logger = parse_logger(True, "implements_protocol")
    proto_params, proto_return = get_protocol_method_signature(origin, "__call__", logger)
    proto_return = substitute_protocol_type_vars(proto_params, proto_return, get_type_var_map(protocol, origin))
    value_params, value_return = get_protocol_signature(function, logger)
    return protocol_params_match(proto_params, value_params) and protocol_type_matches(proto_return, value_return)


def is_protocol(class_type) -> bool:
    return getattr(class_type, "_is_protocol", False)


def get_protocol_origin(protocol):
    """Returns the protocol that a subscripted generic protocol stands for.

    A subscripted generic protocol, e.g. ``Proto[int]``, is a generic alias
    through which the members can't be looked up. What it is subscripted with
    is given by get_type_var_map, see implements_protocol.
    """
    origin = getattr(protocol, "__origin__", None)
    return origin if is_protocol(origin) else protocol


def is_subclass_or_implements_protocol(value, class_type) -> bool:
    if isinstance(class_type, tuple):
        return any(is_subclass_or_implements_protocol(value, t) for t in class_type)
    if is_protocol(class_type):
        return implements_protocol(value, class_type)
    return is_subclass(value, class_type)


def lists_to_tuples(value):
    """Returns the value with all its lists, including nested ones, converted to tuples."""
    return tuple(lists_to_tuples(v) for v in value) if isinstance(value, list) else value


def is_structural_instance(value, class_type) -> bool:
    """Whether a value is an instance of Hashable or Sized, where a tuple is hashable only if all its items are."""
    if class_type is abc.Hashable:
        try:
            hash(value)
        except TypeError:
            return False
        return True
    return isinstance(value, class_type)


def is_instance_or_supports_protocol(value, class_type):
    if is_protocol(class_type):
        # a function implements a callable protocol by itself, any other value by its class
        return implements_protocol(value if inspect.isfunction(value) else value.__class__, class_type)
    return is_instance(value, class_type)


def get_protocol_call_return_type(protocol, logger=None):
    """Returns the return type of the ``__call__`` of a protocol, with its TypeVars substituted.

    None when the return is not annotated.
    """
    from ._postponed_annotations import get_return_type

    origin = get_protocol_origin(protocol)
    # the __call__ of the origin, since for a subscripted generic protocol the alias has its own
    return_type = get_return_type(origin.__call__, logger)
    if return_type is inspect.Signature.empty:
        return None
    return substitute_type_vars(return_type, get_type_var_map(protocol, origin))


def is_instance_factory_protocol(class_type, logger=None):
    if not is_protocol(class_type) or not callable_instances(get_protocol_origin(class_type)):
        return False
    return ActionTypeHint.is_subclass_typehint(get_protocol_call_return_type(class_type, logger))


prior_init_args_key = "prior_init_args"
prior_init_args_modes = ("keep", "discard")
_subclass_spec_keys = {
    "class_path",
    "init_args",
    "dict_kwargs",
    prior_init_args_key,
    "__path__",
    subclasses_disabled_meta_key,
}


def has_subclass_spec(val) -> bool:
    """Whether a value is a subclass spec, or a list, tuple or dict with one at any depth."""
    if is_subclass_spec(val):
        return True
    if isinstance(val, dict):
        val = val.values()
    elif not isinstance(val, (list, tuple)):
        return False
    return any(has_subclass_spec(e) for e in val)


def is_subclass_spec(val):
    if isinstance(val, Namespace):
        keys = val.__dict__.keys()  # only the top level keys of the namespace
    elif isinstance(val, dict):
        keys = val.keys()
    else:
        return False
    return "class_path" in keys and len(set(keys) - _subclass_spec_keys) == 0


def subclass_spec_as_namespace(val, prev_val=None):
    if not isinstance(val, (str, dict, Namespace, NestedArg)):
        return None
    if isinstance(val, str):
        return Namespace(class_path=val)
    if isinstance(val, NestedArg):
        key, val = val
        if "." not in key and not is_prior_init_args_option(key):
            root_key = key
        else:
            if key.startswith("dict_kwargs."):
                root_key = "dict_kwargs"
                key = key[len("dict_kwargs.") :]
                val = {key: val}
            else:
                root_key = "init_args"
                val = NestedArg(key=key, val=val)
        val = Namespace({root_key: val})
        if isinstance(prev_val, str):
            prev_val = Namespace(class_path=prev_val)
    if isinstance(val, dict):
        val = Namespace(val)
    val.pop(config_schema_key, None)  # only meant for editors, see completion type jsonschema
    if "init_args" in val and isinstance(val["init_args"], dict):
        val["init_args"] = Namespace(val["init_args"])
    if not is_subclass_spec(val) and isinstance(prev_val, (Namespace, dict)) and "class_path" in prev_val:
        if "init_args" in val or "dict_kwargs" in val or prior_init_args_key in val:
            val["class_path"] = prev_val["class_path"]
        else:
            val = Namespace(class_path=prev_val["class_path"], init_args=val)
        if isinstance(prev_val, Namespace):
            copy_provenance(prev_val, val, key="class_path")
    return val


def get_callable_return_type(typehint):
    return_type = None
    if is_instance_factory_protocol(typehint):
        return_type = get_protocol_call_return_type(typehint)
    elif get_typehint_origin(typehint) in callable_origin_types:
        args = getattr(typehint, "__args__", None)
        if isinstance(args, tuple) and len(args) > 0:
            return_type = args[-1]
    return return_type


def is_single_class_type(typehint, typehint_origin, closed_class):
    if not (
        (
            (inspect.isclass(typehint) and typehint_origin is None)
            or (is_generic_class(typehint) and inspect.isclass(typehint.__origin__))
        )
        and typehint not in leaf_or_root_types
        and not is_typed_dict(typehint)
        and not is_namedtuple(typehint)
        and not get_registered_type(typehint)
        and not is_pydantic_type(typehint)
        and not is_subclass(typehint, (Path, Enum))
        and getattr(typehint_origin, "__module__", "") != "builtins"
    ):
        return False
    if not closed_class:
        return not is_subclasses_disabled(typehint)
    return True


is_single_subclass_type = partial(is_single_class_type, closed_class=False)
is_single_subclass_or_closed_type = partial(is_single_class_type, closed_class=True)


def yield_class_types(
    typehint,
    is_single,
    also_lists=False,
    also_containers=False,
    callable_return=False,
    subscripted_protocols=False,
    expanding_aliases=frozenset(),
):
    typehint = typehint_from_action(typehint)
    if typehint is None:
        return
    optional_arg = get_optional_arg(get_unaliased_type(typehint))
    aliases = {get_alias_origin(t) for t in (typehint, optional_arg) if is_alias_type(t)}
    if aliases & expanding_aliases:
        return
    expanding_aliases = expanding_aliases | aliases
    typehint = get_unaliased_type(optional_arg)
    typehint_origin = get_typehint_origin(typehint)
    kwargs = {
        "is_single": is_single,
        "also_lists": also_lists,
        "also_containers": also_containers,
        "callable_return": callable_return,
        "subscripted_protocols": subscripted_protocols,
        "expanding_aliases": expanding_aliases,
    }
    if callable_return and (typehint_origin in callable_origin_types or is_instance_factory_protocol(typehint)):
        return_type = get_callable_return_type(typehint)
        if return_type:
            yield from yield_class_types(return_type, **kwargs)
    elif also_containers and typehint_origin in mapping_origin_types and not is_typed_dict(typehint):
        # only the value type of mappings can be a class, since keys are always simple types
        for subtype in getattr(typehint, "__args__", [])[1:]:
            yield from yield_class_types(subtype, **kwargs)
    elif (
        typehint_origin == Union
        or ((also_lists or also_containers) and typehint_origin in sequence_origin_types)
        or (also_containers and typehint_origin in tuple_set_origin_types)
    ):
        for subtype in typehint.__args__:
            if subtype is not Ellipsis:
                yield from yield_class_types(subtype, **kwargs)
    if is_single(typehint, typehint_origin):
        if is_structured_value_type(typehint) or (subscripted_protocols and is_protocol(typehint)):
            # a subscripted generic TypedDict or NamedTuple is yielded as is, since its keys or
            # fields are resolved from it, substituting what it is subscripted with. The same
            # for a protocol when requested, since what implements it depends on the subscript.
            yield typehint
        else:
            # a subscripted user defined generic, e.g. Strategy[T], is yielded as its origin
            # class, since the consumers use the class itself, e.g. to look up its subclasses
            yield get_generic_origin(typehint)


def get_subclass_types(
    typehint, also_lists=False, also_containers=False, callable_return=False, subscripted_protocols=False
):
    types = tuple(
        yield_class_types(
            typehint,
            is_single=is_single_subclass_type,
            also_lists=also_lists,
            also_containers=also_containers,
            callable_return=callable_return,
            subscripted_protocols=subscripted_protocols,
        )
    )
    return types or None


def get_subclass_or_closed_types(typehint, also_lists=False, callable_return=False):
    types = tuple(
        yield_class_types(
            typehint,
            is_single=is_single_subclass_or_closed_type,
            also_lists=also_lists,
            callable_return=callable_return,
        )
    )
    return types or None


def is_single_help_type(typehint, typehint_origin):
    return is_structured_value_type(typehint) or is_single_subclass_or_closed_type(typehint, typehint_origin)


def get_help_types(typehint):
    """Types in a type hint for which a --*.help option shows the accepted arguments."""
    types = tuple(
        yield_class_types(typehint, is_single=is_single_help_type, also_containers=True, callable_return=True)
    )
    return types or None


def get_subclass_names(typehint, callable_return=False):
    return tuple(
        t.__name__
        for t in yield_class_types(typehint, is_single=is_single_subclass_type, callable_return=callable_return)
    )


def function_returns_subclass(function, subclass_types, logger) -> bool:
    """Whether the return type of a function is a subclass of the given types."""
    from ._postponed_annotations import get_return_type
    from ._stubs_resolver import get_stub_return_type

    try:
        return_type = get_return_type(function, logger)
    except ValueError:
        return_type = None  # e.g. a builtin that doesn't have an inspectable signature
    if return_type in {None, inspect._empty}:
        return_type = get_stub_return_type(function, logger)
    return is_subclass_or_implements_protocol(return_type, subclass_types)


def adapt_partial_callable_class(callable_type, subclass_spec):
    partial_skip_args = None
    return_type = get_callable_return_type(callable_type)
    if return_type:
        subclass_types = get_subclass_types(return_type, subscripted_protocols=True)
        class_type = import_object(resolve_class_path_by_name(return_type, subclass_spec.class_path))
        if (
            subclass_types
            and inspect.isclass(class_type)
            and is_subclass_or_implements_protocol(class_type, subclass_types)
        ):
            subclass_spec = subclass_spec.clone()
            subclass_spec["class_path"] = get_import_path(class_type)
            if is_protocol(callable_type):
                from ._parameter_resolvers import get_signature_parameters

                params = get_signature_parameters(callable_type, "__call__")
                positional_only = inspect.Parameter.POSITIONAL_ONLY
                partial_skip_args = set()
                positionals = [p for p in params if p.kind is positional_only]
                if positionals:
                    partial_skip_args.add(len(positionals))
                partial_skip_args.update(p.name for p in params if p.kind is not positional_only)
            else:
                partial_skip_args = {len(callable_type.__args__) - 1}
    return subclass_spec, partial_skip_args


def get_all_subclass_paths(cls: type, include_abstract: bool = False, closed_types: bool = True) -> list[str]:
    subclass_list = []

    def is_local(cl):
        return ".<locals>." in getattr(cl, "__qualname__", ".<locals>.")

    def is_private(class_path):
        return "._" in class_path

    def add_subclasses(cl):
        try:
            class_path = get_import_path(cl)
        except (ImportError, AttributeError) as err:  # Attribute is added in case of dot notation imports
            warning(f"Hit failing import with following error: {err}")
            return
        if is_local(cl) or is_subclass(cl, _LazyInitBaseClass):
            return
        if not (
            (inspect.isabstract(cl) and not include_abstract)
            or is_private(class_path)
            or is_protocol(cl)
            or denying_import_path_entry(class_path)
            or denying_import_path_entry(canonical_import_path(cl) or class_path)
        ):
            if class_path in subclass_list:
                return
            subclass_list.append(class_path)
        for subclass in cl.__subclasses__() if hasattr(cl, "__subclasses__") else []:
            add_subclasses(subclass)

    for class_type in get_class_types(cls, closed_types=closed_types):
        add_subclasses(class_type)

    return subclass_list


def known_subclasses_suffix(typehint) -> str:
    """Line for an error, listing the class paths that could have been given, the same as the help."""
    class_paths = get_all_subclass_paths(typehint, closed_types=False)
    return "\nKnown subclasses: " + ", ".join(class_paths) if class_paths else ""


def get_class_types(typehint, closed_types: bool = True) -> tuple:
    """Classes in a type hint for which a class path is accepted as value.

    Types that have subclasses disabled only accept their own class path, so they
    are excluded when closed_types is False, e.g. to show the known subclasses.
    """
    typehint = get_unaliased_type(get_optional_arg(get_unaliased_type(typehint)))
    if get_typehint_origin(typehint) in {Type, type}:
        args = getattr(typehint, "__args__", ())
        return tuple(a for a in args if ActionTypeHint.is_subclass_typehint(a))
    if inspect.isclass(typehint) or is_generic_class(typehint):
        cls = get_generic_origin(typehint)
        is_single = is_single_subclass_or_closed_type if closed_types else is_single_subclass_type
        return (cls,) if is_single(cls, get_typehint_origin(cls)) else ()
    return get_subclass_types(typehint, also_containers=True, callable_return=True) or ()


def resolve_class_path_by_name(cls: type | tuple[type], name: str) -> str:
    class_path = name
    if "." not in class_path:
        if isinstance(cls, tuple):
            for cls_n in cls:
                class_path = resolve_class_path_by_name(cls_n, name)
                if "." in class_path:
                    break
            return class_path

        def get_subclass_dict(include_abstract: bool) -> dict:
            subclass_dict = defaultdict(list)
            for subclass in get_all_subclass_paths(cls, include_abstract=include_abstract):
                subclass_name = subclass.rsplit(".", 1)[1]
                subclass_dict[subclass_name].append(subclass)
            return subclass_dict

        subclass_dict = get_subclass_dict(include_abstract=False)
        if name not in subclass_dict:
            # abstract classes are not valid choices, but resolving them gives a more informative error
            subclass_dict = get_subclass_dict(include_abstract=True)
        if name in subclass_dict:
            name_subclasses = subclass_dict[name]
            if len(name_subclasses) > 1:
                raise ValueError(
                    f"Multiple subclasses with name {name}. Give the full class path to "
                    f"avoid ambiguity: {', '.join(name_subclasses)}."
                )
            class_path = name_subclasses[0]
    return class_path


def normalize_import_path(class_path, typehint):
    if "." not in class_path:
        class_path = resolve_class_path_by_name(typehint, class_path)
    return get_import_path(import_object(class_path))


dump_kwargs: ContextVar = ContextVar("dump_kwargs", default=MappingProxyType({}))


@contextmanager
def dump_kwargs_context(kwargs):
    dump_kwargs.set(kwargs if kwargs else {})
    yield


def with_prior_init_args(val, mode: str | None):
    """The value of an alias --option:mode, i.e. the same as giving prior_init_args in a dict."""
    if mode:
        val = {"class_path": val} if isinstance(val, str) else val
        if isinstance(val, dict):
            val[prior_init_args_key] = mode
    return val


def is_prior_init_args_option(key: str) -> bool:
    """Whether a nested key is an alias option:mode, e.g. encoder:keep from --model.encoder:keep."""
    return ":" in key and key.rpartition(":")[2] in prior_init_args_modes


def discard_prior_init_args(parser_or_action, prev_val, value, mode=None):
    """Removes from prev_val what does not carry over to value. Without a mode, it is kept only for the same class.

    Args:
        parser_or_action: The parser of the class of value, or the action from which to get it.
        prev_val: The subclass spec given before, which is modified in place.
        value: The subclass spec being given.
        mode: The prior_init_args of value, i.e. None, "keep" or "discard".
    """
    if not prev_val:
        return
    same_class = prev_val["class_path"] == value["class_path"]
    if same_class and mode != "discard":
        return
    implicit = mode is None and prev_val["class_path"] is None  # init_args given without a class, e.g. a dataclass
    prev_val = subclass_spec_as_namespace(prev_val)
    if not implicit:
        prev_val.pop("dict_kwargs", None)
    if not prev_val.get("init_args"):
        return
    parser = parser_or_action
    if isinstance(parser_or_action, ActionTypeHint):
        sub_add_kwargs = getattr(parser_or_action, "sub_add_kwargs", {})
        parser = ActionTypeHint.get_class_parser(value["class_path"], sub_add_kwargs)
    if mode == "keep":
        del_args = keep_prior_init_args(parser, prev_val, value, strict=True)
    elif implicit:
        del_args = keep_prior_init_args(parser, prev_val, value, strict=False)
    else:
        del_args = dict(prev_val.pop("init_args").items(branches=True, nested=False))
    if del_args:
        reason = f"prior_init_args 'discard' of {value['class_path']!r}"
        if not same_class:
            reason = f"class_path change from {prev_val['class_path']!r} to {value['class_path']!r}"
        parser_or_action.logger.debug(f"Due to {reason}, discarding init_args: {del_args}.")


def keep_prior_init_args(parser, prev_val, value, strict: bool) -> dict:
    """Keeps the init_args that the new class accepts, and returns the discarded ones.

    Strict is for prior_init_args 'keep', which also discards the defaults from the signature of the previous
    class, and fails for a value that is not valid for the new class instead of discarding it.
    """
    del_args = {}
    sources = get_provenance(prev_val.init_args, items=False) if strict else {}
    given = value.get("init_args")
    given = set(given.keys(branches=True, nested=False)) if isinstance(given, Namespace) else set()
    for key, val in list(prev_val.init_args.items(branches=True, nested=False)):
        if is_signature_default(sources, key):
            prev_val.init_args.pop(key)
            continue
        action = find_action(parser, key)
        if action:
            with parser_context(lenient_check=False, load_value_mode=parser.parser_mode):
                try:
                    parser._check_value_key(action, val, key, Namespace())
                except Exception as ex:
                    if strict and key not in given:  # one given again replaces it
                        raise ValueError(
                            f"The init_args kept due to prior_init_args 'keep' not valid for "
                            f"{value['class_path']!r}: {key}={val!r}\n{indent_text(str(ex))}"
                        ) from ex
                    action = None
        if not action:
            del_args[key] = prev_val.init_args.pop(key)
    return del_args


def is_signature_default(sources: dict[str, ValueSource], key: str) -> bool:
    """Whether all the leaf values of a key are defaults from a signature. Unknown sources are not."""
    key_sources = [source for k, source in sources.items() if k == key or k.startswith(f"{key}.")]
    return bool(key_sources) and all(source.signature for source in key_sources)


def add_extended_defaults(parser, prev_init_args, init_args):
    """Adds to prev_init_args the list and dict defaults that init_args appends to or sets an item of.

    Without them, e.g. right after a change of class_path, only the given items would be kept.
    """
    given = [init_args.key] if isinstance(init_args, NestedArg) else init_args.keys(branches=True, nested=False)
    extended = [
        key.removesuffix("+") if key.endswith("+") else key.split(".")[0] for key in given if "+" in key or "." in key
    ]
    for dest in extended:
        action = find_action(parser, dest)
        if action is None or action.dest != dest or (prev_init_args is not None and dest in prev_init_args):
            continue
        default = action.default
        if isinstance(default, (list, dict)) and not is_subclass_spec(default):
            prev_init_args = Namespace() if prev_init_args is None else prev_init_args.clone()
            prev_init_args[dest] = deepcopy(default)
    return prev_init_args


def adapt_class_type(
    value,
    serialize,
    instantiate_classes,
    sub_add_kwargs,
    prev_val=None,
    partial_skip_args=None,
    typehint=None,
    orig_val=None,
):
    prev_val = subclass_spec_as_namespace(prev_val)
    value = subclass_spec_as_namespace(value)
    prior_init_args = value.pop(prior_init_args_key, None)
    if prior_init_args not in (None, *prior_init_args_modes):
        raise ValueError(f"Expected prior_init_args to be 'keep' or 'discard', got {prior_init_args!r}")
    if prior_init_args == "discard":
        mark_prior_init_args(value, prior_init_args)  # so that merging it into the prior config does not keep them
    if is_generic_class(typehint) and not is_protocol(typehint):
        val_class = typehint
    else:
        val_class = import_object(value.class_path)
    parser = ActionTypeHint.get_class_parser(val_class, sub_add_kwargs, skip_args=partial_skip_args)

    # No need to re-create the linked arg but just "inform" the corresponding parser actions that it exists upstream.
    for target in sub_add_kwargs.get("linked_targets", []):
        split_index = target.find(".")
        if split_index != -1:
            split = ".init_args." if target[split_index:].startswith(".init_args.") else "."

            parent_key, key = target.split(split, maxsplit=1)

            try:
                action = next(a for a in parser._actions if a.dest == parent_key)
            except StopIteration:
                continue

            sub_add_kwargs = getattr(action, "sub_add_kwargs")
            sub_add_kwargs.setdefault("linked_targets", set())
            sub_add_kwargs["linked_targets"].add(key)

    discard_prior_init_args(parser, prev_val, value, prior_init_args)

    dict_kwargs = value.pop("dict_kwargs", {})
    init_args = value.get("init_args", Namespace())

    if instantiate_classes:
        init_args = parser.instantiate(init_args)
        if not sub_add_kwargs.get("instantiate", True):
            if init_args:
                value["init_args"] = init_args
            return value

        # only the top level keys, since a value can be a namespace, e.g. a subclass spec
        # kept as is for an Any typed parameter, which must not be expanded into kwargs
        init_kwargs = dict(init_args.items(branches=True, nested=False))
        instantiator = bind_call(
            get_class_instantiator(val_class),
            parser._call_layouts[None],
            {**init_kwargs, **dict_kwargs},
            component=val_class,
        )

        if partial_skip_args is not None:  # an empty set for a factory that takes no arguments
            return instantiator
        return instantiator()

    prev_init_args = prev_val.get("init_args") if isinstance(prev_val, Namespace) else None
    if not serialize and parse_kwargs.get().get("defaults", True):
        prev_init_args = add_extended_defaults(parser, prev_init_args, init_args)

    if isinstance(init_args, NestedArg):
        # the value as given, since the loaded one as str can be different, e.g. None instead of null
        assert isinstance(orig_val, NestedArg)
        value["init_args"] = parser.parse_args(
            [f"--{init_args.key}={orig_val.val}"],
            namespace=prev_init_args,
            defaults=sub_defaults.get(),
        )
        return _subclasses_disabled_mark(value, typehint)

    if serialize:
        if init_args:
            value["init_args"] = load_value(parser.dump(init_args, **dump_kwargs.get()))
    else:
        if isinstance(dict_kwargs, dict):
            for key in list(dict_kwargs):
                # an extra key of a pydantic model that accepts them is also given through init_args
                if find_action(parser, key) or parser._accepts_extra_key(key):
                    init_args[key] = dict_kwargs.pop(key)
            accepted_kwargs = parser._accepted_kwargs[None]
            unexpected = [] if accepted_kwargs is True else [k for k in dict_kwargs if k not in accepted_kwargs]
            if unexpected:
                raise ValueError(
                    f"{value['class_path']} does not have an unresolved **kwargs, thus dict_kwargs only "
                    f"accepts keys that are parameters of its signature. Unexpected keys: "
                    f"{iter_to_set_str(unexpected)}"
                )
        elif dict_kwargs:
            init_args["dict_kwargs"] = dict_kwargs
            dict_kwargs = None
        if validating_values.get():
            # validation discards the values it checks, so the init_args only need validating, not parsing
            try:
                parser.validate(init_args)
            except (TypeError, KeyError) as ex:
                parser.error(str(ex), ex)
        else:
            # while adding sub-defaults, the nested parse defers its subclass values, so each is parsed once
            init_args = parser.parse_object(
                init_args,
                namespace=prev_init_args,
                defaults=sub_defaults.get(),
                _defer_subclass_values=sub_defaults.get(),
            )
        if init_args:
            value["init_args"] = init_args
    if dict_kwargs:
        if prev_val and prev_val.get("class_path") == value["class_path"] and prev_val.get("dict_kwargs"):
            dict_kwargs = {**prev_val.get("dict_kwargs"), **dict_kwargs}
        value["dict_kwargs"] = {}
        for key, val in dict_kwargs.items():
            if isinstance(val, str):
                with suppress(get_loader_exceptions()):
                    val = load_value(val, simple_types=True)
            value["dict_kwargs"][key] = val

    return _subclasses_disabled_mark(value, typehint)


def subclasses_disabled_message(typehint, class_path) -> str:
    name = getattr(typehint, "__name__", str(typehint))
    return (
        f"Subclasses are disabled for {name}, thus {class_path!r} is not accepted as class_path. "
        f"Only the class_path of {name} itself is accepted, or its init args given directly. "
        f"To accept subclasses use set_parsing_settings(subclasses_enabled=[{name}])."
    )


def _subclasses_disabled_mark(value, typehint):
    if is_subclasses_disabled(typehint) and value.class_path == get_import_path(typehint):
        value[subclasses_disabled_meta_key] = True
    return value


def subclasses_disabled_remove_class_path(value):
    if not isinstance(value, (Namespace, dict)):
        return value

    items = vars(value).items() if isinstance(value, Namespace) else value.items()
    for key, val in items:
        if isinstance(val, (Namespace, dict)):
            value[key] = subclasses_disabled_remove_class_path(val)
        elif isinstance(val, list):
            value[key] = [subclasses_disabled_remove_class_path(item) for item in val]
        elif isinstance(val, tuple):
            items = [subclasses_disabled_remove_class_path(item) for item in val]
            # a NamedTuple is rebuilt as itself, since it is not constructed from an iterable
            value[key] = type(val)(*items) if is_namedtuple(type(val)) else tuple(items)

    if value.pop(subclasses_disabled_meta_key, False):
        init_args = Namespace({**value.get("init_args", {}), **value.get("dict_kwargs", {})})
        if isinstance(value.get("init_args"), Namespace):
            copy_provenance(value["init_args"], init_args)
        if "__path__" in value:  # the value came from a sub-config file
            init_args["__path__"] = value["__path__"]
        return init_args
    return value


def adapt_classes_any(val, typehint, serialize, instantiate_classes, sub_add_kwargs, keep_spec=None):
    if keep_spec is None:
        keep_spec = not get_parsing_setting("instantiate_subclass_spec_in_any")
    if is_subclass_spec(val):
        if keep_spec:  # kept as given, thus not converted, so only validated when required
            if get_parsing_setting("validate_subclass_spec_in_any"):
                adapt_classes_any(deepcopy(val), typehint, False, False, sub_add_kwargs, keep_spec=False)
            return val
        val = subclass_spec_as_namespace(val)
        init_args = val.get("init_args")
        if init_args and not instantiate_classes:
            for subkey, subval in init_args.items(branches=True, nested=False):
                init_args[subkey] = adapt_classes_any(
                    subval, typehint, serialize, instantiate_classes, sub_add_kwargs, keep_spec
                )
            val["init_args"] = init_args
        try:
            val = adapt_class_type(val, serialize, instantiate_classes, sub_add_kwargs)
        except Exception as ex:
            if instantiate_classes:
                raise  # already validated when parsed, so it comes from the class
            raise ValueError(f"Invalid subclass spec given as value for type {type_to_str(typehint)}: {ex}") from ex
    elif isinstance(val, list):
        for num, subval in enumerate(val):
            val[num] = adapt_classes_any(subval, typehint, serialize, instantiate_classes, sub_add_kwargs, keep_spec)
    elif isinstance(val, dict):
        for key, subval in val.items():
            val[key] = adapt_classes_any(subval, typehint, serialize, instantiate_classes, sub_add_kwargs, keep_spec)
    return val


def validate_subclass_spec_in_mapping(val, typehint, subtypehints, sub_add_kwargs) -> None:
    """Raises if the value of a mapping that doesn't validate its values is an invalid subclass spec.

    Only done when the ``validate_subclass_spec_in_any`` setting is enabled.
    Unlike for ``Any``, the value is only validated and kept as a mapping, since
    an instance would not correspond to the type. Building the class is the
    responsibility of a class type, e.g. a member of the union that the mapping
    is part of.
    """
    if not get_parsing_setting("validate_subclass_spec_in_any") or not is_subclass_spec(val):
        return
    if is_typed_dict(typehint):
        return
    if subtypehints is not None and not accepts_any_value(subtypehints[1]):
        return
    adapt_classes_any(deepcopy(val), typehint, False, False, sub_add_kwargs, keep_spec=False)


def union_subtype_sort_key(subtype) -> int:
    """Rank of a union subtype, sorted by which is attempted first when parsing.

    The subtypes that accept the most values get a higher rank, so that sorting
    moves them to the end and the ones that validate more strictly get a chance
    of being used. Sorting is stable, thus subtypes with the same rank keep the
    relative order in which they are given.
    """
    if accepts_any_value(subtype):
        return 2  # accept any value, so nothing after them would ever be attempted
    if subtype is NoneType:
        return 1  # only accepts null, second to last so that Optional[<type>] reads as in the source code
    return 0


def get_type_var_default(type_var):
    """Returns the PEP 696 default of a TypeVar, or None when it has none."""
    if getattr(type_var, "has_default", lambda: False)():
        default = resolve_type_var_ref(type_var, type_var.__default__)
        if default is not None:
            return default
    return None


def resolve_type_var_ref(type_var, ref):
    """Resolves a forward reference given as bound, constraint or PEP 696 default of a TypeVar.

    The reference is resolved with the names of the module in which the TypeVar
    is defined, since that is the scope in which it was written. An unresolvable
    reference becomes an ``Unvalidated<...>``, i.e. it accepts any value and the
    help shows it as in the source code.
    """
    if not isinstance(ref, (str, ForwardRef)):
        return ref
    from ._postponed_annotations import get_global_vars

    resolved = ref
    module = getattr(type_var, "__module__", None)
    if isinstance(module, str):
        name = ref.__forward_arg__ if isinstance(ref, ForwardRef) else ref
        global_vars = get_global_vars(type_var, None)
        resolved = resolve_module_annotations(module, {"ref": name}, global_vars).get("ref", ref)
    return UnvalidatedType(ref) if isinstance(resolved, (str, ForwardRef)) else resolved


def replace_type_var(type_var, in_type_subtype: bool):
    """Returns the type that a TypeVar stands for, or the TypeVar when there is none.

    What a TypeVar stands for is given by its PEP 696 default, its constraints
    or its bound. As the subtype of a ``type[...]`` it additionally stands for
    ``object``, i.e. any class, since there a TypeVar is always a class.
    """
    default = get_type_var_default(type_var)
    if default is not None:
        return default
    if type_var.__constraints__:
        return Union[tuple(resolve_type_var_ref(type_var, c) for c in type_var.__constraints__)]
    if type_var.__bound__:
        return resolve_type_var_ref(type_var, type_var.__bound__)
    return object if in_type_subtype else type_var


def replace_type_vars(typehint):
    """Returns the type hint with all its TypeVars replaced, including nested ones.

    Done when an argument is added, since a TypeVar can't be used to validate.
    The help then shows what is accepted, e.g. ``type[object]`` instead of
    ``type[~T]``. A TypeVar that stands for nothing is left as is, so that it
    becomes an ``Unvalidated<...>``.
    """
    # hasattr since in python 3.10 a TypeVarTuple and Unpack[Ts] from typing_extensions pretend to be a TypeVar
    if isinstance(typehint, TypeVar) and hasattr(typehint, "__constraints__"):
        return replace_type_var(typehint, in_type_subtype=False)
    if get_typehint_origin(typehint) in literal_types:
        return typehint  # the args of a Literal are values, not types
    args = getattr(typehint, "__args__", None)
    # only a tuple, since e.g. types.UnionType and types.GenericAlias have __args__ as a
    # class level slot descriptor, which is truthy but not the subtypes of an instance
    if not isinstance(args, tuple) or not args:
        return typehint
    if get_typehint_origin(typehint) in {Type, type} and isinstance(args[0], TypeVar):
        new_args = (replace_type_var(args[0], in_type_subtype=True),)
    else:
        new_args = tuple(replace_type_vars(a) for a in args)
        if all(new is old for new, old in zip(new_args, args)):
            return typehint
    return rebuild_typehint_args(typehint, new_args)


def sort_unions_in_typehint(typehint):
    """Returns the type hint with the subtypes of all its unions sorted, including nested ones.

    Done when an argument is added, such that the help shows the type hint with
    the subtypes of unions in the order in which they are attempted when
    parsing, see union_subtype_sort_key.
    """
    if get_typehint_origin(typehint) in literal_types:
        return typehint  # the args of a Literal are values, not types
    args = getattr(typehint, "__args__", None)
    # only a tuple, since e.g. types.UnionType and types.GenericAlias have __args__ as a
    # class level slot descriptor, which is truthy but not the subtypes of an instance
    if not isinstance(args, tuple) or not args:
        return typehint
    new_args = tuple(sort_unions_in_typehint(a) for a in args)
    if get_typehint_origin(typehint) == Union:
        new_args = tuple(sorted(new_args, key=union_subtype_sort_key))
    # compared by identity, since typing considers Union[int, str] and Union[str, int] equal
    if all(new is old for new, old in zip(new_args, args)):
        return typehint
    return rebuild_typehint_args(typehint, new_args)


def rebuild_typehint_args(typehint, new_args):
    """Returns the given type hint with its subtypes replaced, or unchanged if not possible."""
    try:
        if isinstance(typehint, UnionType):
            try:
                return reduce(or_, new_args)
            except TypeError:
                return Union[new_args]  # e.g. an UnvalidatedType subtype doesn't support |
        if get_typehint_origin(typehint) == Union:
            # neither Union[...] nor its copy_with are used because typing caches unions and
            # considers two of them equal independent of the order of the subtypes, thus a
            # previously created union with the same subtypes in a different order would be
            # returned, silently undoing the sorting
            return type(typehint)(Union, tuple(new_args), name=getattr(typehint, "_name", None))
        if hasattr(typehint, "copy_with"):
            return typehint.copy_with(new_args)
        subscript_args = get_args(typehint)
        if subscript_args and isinstance(subscript_args[0], list):
            # a Callable that has its parameters flattened in __args__, e.g. the __args__ of
            # Callable[[int], str] are (int, str), while subscripting needs them as a list
            return get_typehint_origin(typehint)[[*new_args[:-1]], new_args[-1]]
        return get_typehint_origin(typehint)[new_args]
    except Exception:
        return typehint


def pristine_value(val):
    """Copy of a value, so that adapting it against a union subtype does not affect the others."""
    return val.clone() if isinstance(val, Namespace) else val


def sub_defaults_invalidate_value(value, subtype, subtypes, adapt_kwargs) -> bool:
    """Whether the sub-defaults that a union subtype added make the value invalid for it.

    Sub-defaults are added leniently, so a class subtype can add a placeholder for a required
    parameter, e.g. the object that an instance factory receives when called. The placeholder
    then invalidates the value, both for the subtype that added it and for the subtypes that
    would have accepted the value without it, see sub_defaults_context.
    """
    if not (
        sub_defaults.get()
        and is_subclass_spec(value)
        and any(ActionTypeHint.is_return_subclass_typehint(s) for s in subtypes)
    ):
        return False
    with parser_context(lenient_check=False):
        try:
            adapt_typehints(value.clone(), subtype, **adapt_kwargs)
        except Exception:
            return True
    return False


def sort_subtypes_for_union(subtypes, val, prev_val, append):
    """Sorts the subtypes of a union for the parsing of a given value.

    The sort that does not depend on the value is applied first, which is a
    no-op for the type hint of an added argument, since it is already sorted,
    see sort_unions_in_typehint. It is still needed for type hints resolved
    while parsing, e.g. the types of the keys of a TypedDict. Then, only when
    appending to a list, the sequence subtypes are moved to the front, since
    the value must extend the previous list instead of replacing it.
    """
    if len(subtypes) > 1:
        subtypes = sorted(subtypes, key=union_subtype_sort_key)
        if append or (isinstance(prev_val, list) and isinstance(val, NestedArg)):
            subtypes = sorted(subtypes, key=lambda x: get_typehint_origin(x) not in sequence_origin_types)
    return subtypes


def is_ellipsis_tuple(typehint):
    return typehint.__origin__ in {Tuple, tuple} and len(typehint.__args__) > 1 and typehint.__args__[1] == Ellipsis


def is_optional(annotation, ref_type=None):
    """Checks whether a type annotation is an optional for one type class."""
    return (
        get_typehint_origin(annotation) == Union
        and len(annotation.__args__) == 2
        and any(NoneType == a for a in annotation.__args__)
        and (ref_type is None or all(is_subclass(a, ref_type) for a in annotation.__args__ if a != NoneType))
    )


def get_optional_arg(annotation, ref_type=None):
    if is_optional(annotation, ref_type):
        annotation = next(a for a in annotation.__args__ if a != NoneType)
    return annotation


def is_module_type(annotation):
    annotation = get_unaliased_type(annotation)
    return annotation is ModuleType or (
        get_typehint_origin(annotation) == Union and any(a is ModuleType for a in annotation.__args__)
    )


def is_callable_type(annotation):
    def is_callable(a):
        return (get_typehint_origin(a) or a) in callable_origin_types or a in callable_origin_types

    return is_callable(annotation) or (
        get_typehint_origin(annotation) == Union and any(is_callable(a) for a in annotation.__args__)
    )


def typehint_from_action(action_or_typehint):
    if isinstance(action_or_typehint, Action):
        action_or_typehint = getattr(action_or_typehint, "_typehint", None)
    return action_or_typehint


module_prefix_pattern = re.compile(r"(?<![\w.])(?:[^\W\d]\w*\.)+")
none_type_pattern = re.compile(r"\bNone(Type)?\b")
float_inf_nan_pattern = re.compile(r"\s*[+-]?(inf|infinity|nan)\s*", re.ASCII | re.IGNORECASE)
type_arg_prefix = "jsonargparseTypeArg"
type_arg_pattern = re.compile(rf"\b{type_arg_prefix}\d+\b")


def strip_module_names(string: str) -> str:
    return module_prefix_pattern.sub("", string)


def type_to_str(obj):
    if obj is ModuleType:
        return "ModuleType"
    if obj in type_expression_types:
        return type_expression_types[obj]
    return subtypehint_to_str(obj)


def typehint_to_str(typehint) -> str:
    """Type hint as a string, recreating it with subtypes replaced by their string form.

    Only the outermost level goes through ``strip_module_names``, such that literal
    values and metadata, e.g. floats and dotted strings, are never mangled by it.
    """
    if get_typehint_origin(typehint) is Literal:
        values = ", ".join(repr_to_str(v) for v in typehint.__args__)
        return f"Literal[{values}]"
    if hasattr(typehint, "__metadata__"):
        subtypes = [subtypehint_to_str(typehint.__origin__)] + [repr(m) for m in typehint.__metadata__]
        return f"Annotated[{', '.join(subtypes)}]"

    args = getattr(typehint, "__args__", None)
    if isinstance(args, tuple) and args:
        arg_subtypes = {}
        new_args = []
        for num, arg in enumerate(args):
            if arg is NoneType or arg is Ellipsis:
                new_args.append(arg)
                continue
            name = f"{type_arg_prefix}{num}"
            arg_subtypes[name] = subtypehint_to_str(arg)
            new_args.append(type(name, (), {}))
        shallow = replace_typehint_args(typehint, new_args)
        if shallow is not None:
            string = none_type_pattern.sub("null", strip_module_names(str(shallow)))
            return type_arg_pattern.sub(lambda match: arg_subtypes[match.group()], string)

    return none_type_pattern.sub("null", strip_module_names(str(typehint)))


def subtypehint_to_str(typehint) -> str:
    if typehint is NoneType:
        return "null"
    # a GenericAlias, e.g. list[int], is excluded since in python 3.10 it is considered a class
    if isinstance(typehint, type) and not isinstance(typehint, GenericAlias):
        return typehint.__name__  # the str of a class has a <class ...> wrap and the module name
    return typehint_to_str(typehint)


def replace_typehint_args(typehint, args):
    """Same type hint but with its subtypes replaced, or None if not possible."""
    if isinstance(typehint, UnionType):
        return reduce(or_, args)
    if isinstance(typehint, GenericAlias):
        origin = typehint.__origin__
        if origin in callable_origin_types:
            # the input types of a callable are given as a list, e.g. Callable[[int], str]
            return origin[args[0] if args[0] is Ellipsis else list(args[:-1]), args[-1]]
        return GenericAlias(origin, tuple(args))
    try:
        return typehint.copy_with(tuple(args))
    except Exception:
        # no copy_with, e.g. a parameterized type that is a class, or it rejects the given subtypes
        return None


def repr_to_str(val):
    if isinstance(val, Enum):
        return f"{type(val).__name__}.{val.name}"  # the repr of a member also has its value
    return "null" if val is None else repr(val)


def literal_to_str(val):
    return "null" if val is None else str(val)


def typehint_metavar(typehint):
    """Generates a metavar for some types."""
    metavar = None
    typehint_origin = get_typehint_origin(typehint) or typehint
    if typehint == bool:
        metavar = "{true,false}"
    elif is_optional(typehint, bool):
        metavar = "{true,false,null}"
    elif typehint_origin in literal_types:
        args = typehint.__args__
        metavar = iter_to_set_str(literal_to_str(a) for a in args)
    elif is_subclass(typehint, Enum):
        enum = typehint
        metavar = iter_to_set_str(enum.__members__)
    elif is_optional(typehint, Enum):
        enum = typehint.__args__[0]
        metavar = iter_to_set_str(list(enum.__members__) + ["null"])
    elif is_list_pathlike(typehint):
        metavar = "'[\"PATH1\",...]'" + (" | null" if is_optional(typehint) else "")
    elif typehint_origin in tuple_set_origin_types or typehint_origin in sequence_origin_types:
        metavar = "[ITEM,...]"
    return metavar


def serialize_as_import_path(val):
    """Serializes an object as its import path, warning when it can't be imported back."""
    try:
        return object_path_serializer(val)
    except ValueError:
        val = f"Unable to serialize instance {val}"
        warning(val)
        return val


def typehint_from_value(val):
    """Derives a type hint from a value, so that adapt_typehints is able to serialize it.

    Containers are derived as a type hint of ``Any`` items, so that the items are
    serialized the same as the value itself. ``None`` is returned for the values
    that no supported or registered type represents.
    """
    if isinstance(val, dict):
        return Dict[Any, Any]
    if isinstance(val, list):
        return List[Any]
    if isinstance(val, tuple):
        return Tuple[Any, ...]
    if isinstance(val, (set, frozenset)):
        return Set[Any]
    type_val = type(val)
    if type_val in leaf_types or get_registered_type(type_val) or is_subclass(type_val, Enum):
        return type_val
    return None


def serialize_unvalidated(val, adapt_kwargs):
    """Serializes the value of a type that is not validated.

    Values of an Any or Unvalidated type don't have a type hint to serialize
    them with, so one is derived from the value itself and the serialization is
    delegated to adapt_typehints. Values that no type represents are serialized
    the same as the instances given for a subclass type, i.e. as an import path
    when the value can be imported back, otherwise as a message that says that it
    was not serializable.

    Parsing back has no type hint either, thus a value only round-trips when the
    config format represents its type. A warning is given when it doesn't.
    """
    if isinstance(val, Namespace):
        # e.g. a subclass spec that adapt_classes_any already serialized
        for key, subval in val.items(branches=True, nested=False):
            val[key] = serialize_unvalidated(subval, adapt_kwargs)
        return val
    typehint = typehint_from_value(val)
    if typehint is None:
        return serialize_as_import_path(val)
    if isinstance(val, dict):
        adapt_val = dict(val)  # adapt_typehints serializes the items in place, so give it a copy
    elif isinstance(val, list):
        adapt_val = list(val)
    else:
        adapt_val = val
    serialized = adapt_typehints(adapt_val, typehint, **adapt_kwargs)
    if type(serialized) is not type(val):
        warning(
            f"Dump of a value that does not round-trip: a {type(val).__name__} is serialized as "
            f"{type(serialized).__name__} and, since the type is not validated, parsing it back "
            f"gives a {type(serialized).__name__}. Value: {val}"
        )
    return serialized


def callable_instances(cls: type):
    # https://stackoverflow.com/a/71568161/2732151
    return isinstance(getattr(cls, "__call__", None), FunctionType)
