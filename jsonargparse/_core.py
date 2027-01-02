"""Extensions of core argparse classes."""

import argparse
import glob
import inspect
import logging
import os
import sys
from collections.abc import Callable, Sequence
from contextlib import suppress
from contextvars import ContextVar
from typing import (
    Any,
    NoReturn,
)
from urllib.parse import urlsplit

from ._actions import (
    ActionConfigFile,
    ActionParser,
    _ActionConfigLoad,
    _ActionPrintConfig,
    _is_action_value_list,
    filter_non_parsing_actions,
    previous_config,
)
from ._common import (
    LoggerProperty,
    command_line_source,
    config_schema_key,
    debug_mode_active,
    deferring_sub_defaults,
    get_env_var_bool,
    get_optionals_as_positionals_actions,
    get_parsing_setting,
    invalid_env_var_bool_message,
    is_subclasses_disabled,
    lenient_check,
    parent_parser,
    parser_context,
    parsing_defaults,
    supports_optionals_as_positionals,
    validate_default,
)
from ._completions import get_argcomplete_namespace, handle_completions
from ._completions import (
    get_completion_script as get_completion_script_internal,
)
from ._formatters import DefaultHelpFormatter, describe_source, get_env_var, get_source_snippet
from ._instantiation import InstantiateMethod
from ._jsonnet import ActionJsonnet
from ._jsonschema import ActionJsonSchema
from ._link_arguments import ActionLink, ArgumentLinking
from ._loaders_dumpers import (
    base_parser_mode,
    check_valid_dump_format,
    dump_using_format,
    get_loader_exceptions,
    load_config_value,
    load_value,
    loaders,
)
from ._namespace import (
    Namespace,
    NSKeyError,
    ValueSource,
    child_source,
    copy_provenance,
    get_non_meta_sorted_keys,
    get_provenance,
    is_meta_key,
    recreate_branches,
    remove_meta,
    split_key_leaf,
    split_key_root,
    value_source,
    value_source_context,
)
from ._optionals import (
    _get_config_read_mode,
    fsspec_support,
    import_fsspec,
    import_jsonnet,
    import_omegaconf,
    import_pyyaml,
    omegaconf_apply,
    pydantic_model_accepts_extra,
    pydantic_support,
)
from ._parameter_resolvers import UnknownDefault
from ._paths import cwd_relative_path, path_dir_context
from ._required import (
    iter_required_keys,
    restore_suppressed_required,
    set_required,
    suppress_required_actions,
)
from ._signatures import SignatureArguments
from ._subcommands import (
    ActionSubCommands,
    find_action,
    find_action_and_subcommand,
    find_parent_action_and_subcommand,
    get_subcommand,
    handle_subcommands,
    is_branch_key,
    parse_kwargs_context,
)
from ._typehints import (
    ActionTypeHint,
    as_path_list_file,
    from_file_suffix,
    has_subclass_spec,
    is_subclass_spec,
    replace_type_vars,
    strip_required_typehint,
    subclasses_disabled_remove_class_path,
)
from ._util import (
    ComposedConfig,
    ConfigKeyNotFoundError,
    Path,
    argument_error,
    check_no_composed_config,
    config_file_context,
    get_argument_group_class,
    get_config_path,
    get_private_kwargs,
    identity,
    indent_text,
    load_config_path_context,
    merge_config,
    resolve_config_includes,
    return_parser_if_captured,
    select_config_key,
)

__all__ = ["ArgumentParser"]


_parse_known_has_intermixed = "intermixed" in inspect.signature(argparse.ArgumentParser._parse_known_args).parameters

# dests of the options given by name in the current parse_args call, with the option used
_given_options: ContextVar[dict[str, str] | None] = ContextVar("_given_options", default=None)


class _AfterSeparator(str):
    """A command line argument given after ``--``, so a positional even if it looks like an option."""


def _appends_last(keys: list[str]) -> list[str]:
    """Sorts config keys so that appends, e.g. ``key+``, come after setting ``key`` in the same config."""
    return sorted(keys, key=lambda k: k.removesuffix(from_file_suffix).endswith("+"))


def _get_error_source(ex: BaseException | None) -> ValueSource | None:
    """Returns where the value that caused an error came from, the innermost one when nested."""
    source = None
    nested_key = ""  # the key within the source's value, from errors of nested parsers that have no source
    while ex is not None:
        if getattr(ex, "value_source_reported", False):  # already in the message of a nested error
            return None
        if hasattr(ex, "value_source"):  # which already includes the error's own value_key and subkey
            source = ex.value_source
            nested_key = ""
        else:
            if hasattr(ex, "value_key"):
                nested_key += f".init_args.{ex.value_key}"
            nested_key += getattr(ex, "subkey", "")
        ex = ex.__cause__ or ex.__context__
    return child_source(source, nested_key) if source is not None and nested_key else source


class ActionsContainer(ArgumentLinking, InstantiateMethod, SignatureArguments, argparse._ActionsContainer):
    """Extension of ``argparse._ActionsContainer`` to support additional functionalities."""

    _action_groups: Sequence["ArgumentGroup"]  # type: ignore[assignment]

    def __init__(self, *args, **kwargs) -> None:
        """Initializer for ActionsContainer instance."""
        super().__init__(*args, **kwargs)
        self._accepted_kwargs = {}
        self._call_layouts = {}
        self.register("type", None, identity)
        self.register("action", "parsers", ActionSubCommands)
        self.register("action", "config", ActionConfigFile)

    def add_argument(self, *args, sub_configs: bool = False, **kwargs):
        """Adds an argument to the parser or argument group.

        All the arguments from `argparse.ArgumentParser.add_argument
        <https://docs.python.org/3/library/argparse.html#argparse.ArgumentParser.add_argument>`_
        are supported. Additionally it accepts:

        Args:
            sub_configs: Whether a value can be given as a path to a config file that holds it.

        Raises:
            ValueError: If the destination is a reserved key or a positional is given a default.
        """
        parser = self.parser if hasattr(self, "parser") else self
        if kwargs.get("action") is not None:
            if ActionParser._is_valid_action_parser(parser, kwargs["action"]):
                return ActionParser._move_parser_actions(parser, args, kwargs)
            ActionConfigFile._ensure_single_config_argument(self, kwargs["action"])
        if "type" in kwargs:
            arg_name = args[0] if args else kwargs.get("dest", "")
            if not arg_name.startswith("-"):
                is_required = kwargs.get("nargs") not in {"?", "*"}
            else:
                is_required = bool(kwargs.get("required", False))
            kwargs["type"] = strip_required_typehint(kwargs["type"], is_required, f'"{arg_name}"')
            kwargs["type"] = replace_type_vars(kwargs["type"])
            if is_subclasses_disabled(kwargs["type"]):
                nested_key = args[0].lstrip("-")
                self.add_class_arguments(kwargs.pop("type"), nested_key, sub_configs=sub_configs, **kwargs)
                return find_action(parser, nested_key)
            if ActionTypeHint.is_supported_typehint(kwargs["type"]):
                args = ActionTypeHint.prepare_add_argument(
                    args=args,
                    kwargs=kwargs,
                    enable_path=sub_configs,
                    container=super(),
                    logger=self._logger,
                )
        if "choices" in kwargs and not isinstance(kwargs["choices"], (list, tuple)):
            kwargs["choices"] = tuple(kwargs["choices"])
        action = super().add_argument(*args, **kwargs)
        action.logger = self._logger  # type: ignore[attr-defined]
        if sub_configs and isinstance(action, ActionTypeHint):
            action.sub_add_kwargs = {"sub_configs": True}  # also for nested classes
        ActionConfigFile._add_print_config_argument(self, action)
        ActionJsonnet._check_ext_vars_action(parser, action)
        if is_meta_key(action.dest):
            raise ValueError(f'Argument with destination name "{action.dest}" not allowed.')
        if (
            action.option_strings == []
            and "default" in kwargs
            and kwargs["default"] is not argparse.SUPPRESS
            and action.nargs not in ("*", "?")
        ):
            raise ValueError("Positional arguments not allowed to have a default value.")
        unset_sentinel = get_parsing_setting("unset_sentinel")
        if unset_sentinel is not None and "default" not in kwargs and action.default is None:
            action.default = unset_sentinel
        validate_default(self, action, self._logger)
        return action

    def add_argument_group(self, *args, name: str | None = None, **kwargs) -> "ArgumentGroup":
        """Adds a group to the parser.

        All the arguments from `argparse.ArgumentParser.add_argument_group
        <https://docs.python.org/3/library/argparse.html#argparse.ArgumentParser.add_argument_group>`_
        are supported. Additionally it accepts:

        Args:
            name: Name of the group. If set, the group object will be included in the ``parser.groups`` dict.

        Returns:
            The group object.

        Raises:
            ValueError: If a group with the same name already exists.
        """
        parser = self.parser if hasattr(self, "parser") else self
        if name is not None and name in parser.groups:  # type: ignore[union-attr]
            raise ValueError(f"Group with name {name} already exists.")
        group_class = getattr(parser, "_group_class", ArgumentGroup)
        group = group_class(parser, *args, logger=parser._logger, **kwargs)
        group.parser = parser
        parser._action_groups.append(group)  # type: ignore[union-attr]
        if name is not None:
            parser.groups[name] = group  # type: ignore[union-attr]
        return group

    def set_defaults(self, *args: dict[str, Any], **kwargs: Any) -> None:
        """Sets default values from dictionary or keyword arguments.

        Args:
            *args: Dictionary defining the default values to set.
            **kwargs: Sets default values based on keyword arguments.

        Raises:
            KeyError: If a key is not defined in the parser.
        """
        for arg in args:
            for dest, default in arg.items():
                dest = dest.replace("-", "_")
                action = find_action(self, dest)
                if action is None:
                    raise NSKeyError(f'No action for key "{dest}" to set its default.')
                elif isinstance(action, ActionConfigFile):
                    ActionConfigFile.set_default_error()
                elif isinstance(action, _ActionConfigLoad):
                    default = {f"{dest}.{k}": v for k, v in default.items()}
                    self.set_defaults(default)
                    continue
                self._defaults[dest] = action.default = default
                validate_default(self, action, self._logger)
                self._defaults[dest] = action.default
        if kwargs:
            self.set_defaults(kwargs)


class ArgumentGroup(ActionsContainer, argparse._ArgumentGroup):
    """Extension of argparse._ArgumentGroup to support additional functionalities."""

    dest: str | None = None
    group_class: type | None = None
    parser: "ArgumentParser | ActionsContainer | None" = None


def subcommands_propagated_property(name: str) -> property:
    """Property for an argparse attribute that when set also applies to the subcommand parsers."""

    def fget(self):
        return getattr(self, f"_{name}")

    def fset(self, value):
        setattr(self, f"_{name}", value)
        if self._subcommands_action:
            for subparser in self._subcommands_action._name_parser_map.values():
                setattr(subparser, name, value)

    return property(fget, fset)


class ArgumentParser(ActionsContainer, argparse.ArgumentParser):
    """Parser for command line, configuration files and environment variables."""

    formatter_class: type[argparse.HelpFormatter]
    groups: dict[str, ArgumentGroup] | None = None
    _group_class: type[ArgumentGroup]
    _subcommands_action: ActionSubCommands | None = None

    def __init__(
        self,
        *args,
        env_prefix: bool | str = True,
        formatter_class: type[argparse.HelpFormatter] = DefaultHelpFormatter,
        logger: logging.Logger | bool | str | dict = False,
        version: str | None = None,
        print_config: str | None = "--print_%s",
        parser_mode: str = "json_or_yaml",
        dump_header: list[str] | None = None,
        default_config_files: list[str | os.PathLike] | None = None,
        default_env: bool = False,
        allow_abbrev: bool | None = None,
        **kwargs,
    ) -> None:
        """Initializer for ArgumentParser instance.

        All the arguments from the initializer of `argparse.ArgumentParser
        <https://docs.python.org/3/library/argparse.html#argparse.ArgumentParser>`_
        are supported. Additionally it accepts:

        Args:
            env_prefix: Prefix for environment variables. ``True`` to derive from ``prog``.
            formatter_class: Class for printing help messages.
            logger: Logger or its configuration, see the ``logger`` property.
            version: Program version printed by a ``--version`` argument.
            print_config: Name of the print config argument, ``%s`` is replaced by the config dest, ``None`` to
                not add it.
            parser_mode: Mode for loading config files and values, e.g. ``json_or_yaml``, ``yaml``, ``toml``,
                ``jsonnet``, ``omegaconf`` or one added via :func:`.set_loader`. With an ``extension_or_``
                prefix, config files are loaded in the format given by their extension.
            dump_header: Header to include as comment when dumping a config object.
            default_config_files: Default config file locations, e.g. ``['~/.config/myapp/*.yaml']``, optionally
                with a ``#key.path`` to parse only that part, e.g. ``pyproject.toml#tool.myapp``.
            default_env: Whether to parse environment variables by default.
            allow_abbrev: Whether to accept abbreviated long options, ``None`` to use the global setting.
        """
        super().__init__(*args, formatter_class=formatter_class, logger=logger, allow_abbrev=allow_abbrev, **kwargs)
        self._group_class = get_argument_group_class(self)
        if self.groups is None:
            self.groups = {}
        self._extra_required_keys: set[str] = set()
        self.save_path_content: set[str] = set()
        self.default_config_files = default_config_files
        self.default_env = default_env
        self.env_prefix = env_prefix
        self.parser_mode = parser_mode
        self.dump_header = dump_header
        self._print_config = print_config
        if version is not None:
            self.add_argument(
                "--version", action="version", version="%(prog)s " + version, help="Print version and exit."
            )

    ## Parsing methods ##

    def _parse_known_args_internal(self, args=None, namespace=None, *, argcomplete: bool = False):
        if argcomplete:
            namespace = get_argcomplete_namespace(self, namespace)
        try:
            with (
                parser_context(parent_parser=self, lenient_check=True),
                ActionTypeHint.subclass_arg_context(self),
                suppress_required_actions(self),
            ):
                kwargs = {}
                if _parse_known_has_intermixed:
                    kwargs["intermixed"] = False
                # not a value_source_context, since its errors would get the source of the previous argument
                token = value_source.set(None)
                try:
                    namespace, args = self._parse_known_args(args, namespace, **kwargs)
                finally:
                    value_source.reset(token)
        except argparse.ArgumentError as ex:
            self.error(str(ex), ex)

        return namespace, args

    def _mark_after_separator(self, args):
        if "--" not in args or not supports_optionals_as_positionals(self):
            return args
        index = args.index("--") + 1
        return args[:index] + [_AfterSeparator(a) for a in args[index:]]

    def _positional_optionals(self, cfg, unk):
        if len(unk) == 0 or not supports_optionals_as_positionals(self):
            return cfg, unk

        # unk has the separator only sometimes, and arguments after it that look like options are values
        for num, arg in enumerate(unk):
            if not isinstance(arg, _AfterSeparator) and arg != "--" and super()._parse_optional(arg) is not None:
                return cfg, unk[num:]  # from the first unrecognized option
        values = [str(a) for a in unk if a != "--" or isinstance(a, _AfterSeparator)]

        given = _given_options.get() or {}
        for action in get_optionals_as_positionals_actions(self):
            if not values:
                break
            value = values.pop(0)
            # also given by name if a parent was, e.g. --encoder for encoder.layers
            option = next((o for d, o in given.items() if action.dest == d or action.dest.startswith(d + ".")), None)
            if option:
                raise argument_error(f'"{action.dest}" given both as {option} and as positional value "{value}"')
            # named like in the usage, as for positionals
            with value_source_context(ValueSource("command line argument", action.dest)):
                cfg[action.dest] = self._check_value_key(action, value, action.dest, cfg)

        return cfg, values

    def _parse_optional(self, arg_string):
        subclass_arg = ActionTypeHint.parse_argv_item(arg_string)
        if subclass_arg:
            return subclass_arg
        if arg_string == self._print_config:
            arg_string += "="
        return super()._parse_optional(arg_string)

    def _get_values(self, action, arg_strings):
        arg_strings = [str(a) for a in arg_strings]  # without the _AfterSeparator type
        values = super()._get_values(action, arg_strings)
        # the source of what the action sets right after this, none for a positional that was left out
        source = command_line_source(action) if arg_strings or action.option_strings else None
        value_source.set(source)
        given = _given_options.get()
        if given is not None and source and action.option_strings:
            given[action.dest] = source.origin
        return values

    def _get_value(self, action, arg_string):
        value_source.set(None)  # also used by argparse after the arguments, to convert string defaults
        return super()._get_value(action, arg_string)

    def _parse_common(
        self,
        cfg: Namespace,
        env: bool | None,
        defaults: bool,
        skip_validation: bool,
        skip_required: bool = False,
        skip_subcommands: bool = False,
        fail_no_subcommand: bool = True,
        nested_parse: bool = False,
    ) -> Namespace:
        """Common parsing code used by other parse methods.

        Args:
            cfg: The configuration object.
            env: Whether to merge with the parsed environment, ``None`` to use the parser's default.
            defaults: Whether to merge with the parser's defaults.
            skip_validation: Whether to skip validation of configuration.
            skip_required: Whether to skip check of required arguments.
            skip_subcommands: Whether to skip subcommand processing.
            fail_no_subcommand: Whether to fail if no subcommand given.
            nested_parse: Whether the result is to be merged into an ongoing parse of another parser,
                in which case the internal representation of values must be preserved.

        Returns:
            A config object with all parsed values.
        """
        if env is None and self._default_env:
            env = True
        check_no_composed_config(cfg)

        with value_source_context(None):
            if not skip_subcommands:
                if _ActionPrintConfig.is_print_config_requested(self):
                    fail_no_subcommand = False
                handle_subcommands(self, cfg, env=env, defaults=defaults, fail_no_subcommand=fail_no_subcommand)

            if defaults:
                with parser_context(lenient_check=True):
                    ActionTypeHint.add_sub_defaults(self, cfg)

            with parser_context(parent_parser=self):
                if not lenient_check.get() and base_parser_mode(self.parser_mode) == "omegaconf+":
                    cfg = omegaconf_apply(self, cfg)

                _ActionPrintConfig.print_config_if_requested(self, cfg)

                try:
                    ActionLink.apply_parsing_links(self, cfg)
                except Exception as ex:
                    self.error(str(ex), ex)

                if not skip_validation:
                    self.validate(cfg, skip_required=skip_required)

            if not lenient_check.get() and not nested_parse:
                cfg = subclasses_disabled_remove_class_path(cfg)

        return cfg

    def _parse_defaults_and_environ(
        self,
        defaults: bool = True,
        env: bool | None = None,
        environ: dict[str, str] | os._Environ | None = None,
        defer_sub_defaults: bool = False,
    ):
        cfg = Namespace()
        if defaults:
            # lenient_check required for omegaconf+
            with parser_context(lenient_check=True, deferring_sub_defaults=defer_sub_defaults):
                cfg = self.get_defaults(skip_validation=True)

        if env or (env is None and self._default_env):
            if environ is None:
                environ = os.environ
            with parser_context(load_value_mode=self.parser_mode):
                cfg_env = self._load_env_vars(env=environ, defaults=defaults)
            cfg = merge_config(self, cfg_env, cfg)

        return cfg

    def parse_args(  # type: ignore[override]
        self,
        args: Sequence[str] | None = None,
        namespace: Namespace | None = None,
        env: bool | None = None,
        defaults: bool = True,
        **kwargs,
    ) -> Namespace:
        """Parses command line argument strings.

        All the arguments from `argparse.ArgumentParser.parse_args
        <https://docs.python.org/3/library/argparse.html#argparse.ArgumentParser.parse_args>`_
        are supported. Additionally it accepts:

        Args:
            args: List of arguments to parse or ``None`` to use ``sys.argv``.
            env: Whether to merge with the parsed environment, ``None`` to use the parser's default.
            defaults: Whether to merge with the parser's defaults.

        Returns:
            A config object with all parsed values.

        Raises:
            ArgumentError: If the parsing fails and ``exit_on_error=False``.
        """
        skip_validation, namespace_as_config = get_private_kwargs(
            kwargs, _skip_validation=False, _namespace_as_config=False
        )
        return_parser_if_captured(self)
        handle_completions(self)

        if args is None:
            args = sys.argv[1:]
        else:
            args = list(args)
            if not all(isinstance(a, str) for a in args):
                self.error(f"All arguments are expected to be strings: {args}")
        self.args = args

        try:
            cfg = self._parse_defaults_and_environ(defaults, env)
            if namespace:
                if namespace_as_config:
                    cfg = self._parse_defaults_and_environ(defaults, env=False)
                    cfg = merge_config(self, namespace, cfg)
                    if env or (env is None and self._default_env):
                        with parser_context(load_value_mode=self.parser_mode):
                            cfg_env = self._load_env_vars(env=os.environ, defaults=defaults)
                        cfg = merge_config(self, cfg_env, cfg)
                else:
                    cfg = merge_config(self, namespace, cfg)

            token = _given_options.set({})  # own for each call, also for nested and subcommand ones
            try:
                with parse_kwargs_context({"env": env, "defaults": defaults}):
                    cfg, unk = self._parse_known_args_internal(args=self._mark_after_separator(args), namespace=cfg)
                    cfg, unk = self._positional_optionals(cfg, unk)
            finally:
                _given_options.reset(token)
            if unk:
                self.error(f"unrecognized arguments: {' '.join(unk)}")

            parsed_cfg = self._parse_common(
                cfg=cfg,
                env=env,
                defaults=defaults,
                skip_validation=skip_validation,
            )

        except (TypeError, KeyError, argparse.ArgumentError) as ex:
            self.error(str(ex), ex)

        self._logger.debug("Parsed command line arguments: %s", args)
        return parsed_cfg

    def parse_object(
        self,
        obj: Namespace | dict[str, Any],
        namespace: Namespace | None = None,
        env: bool | None = None,
        defaults: bool = True,
        **kwargs,
    ) -> Namespace:
        """Parses configuration given as an object.

        Args:
            obj: The configuration object.
            env: Whether to merge with the parsed environment, ``None`` to use the parser's default.
            defaults: Whether to merge with the parser's defaults.

        Returns:
            A config object with all parsed values.

        Raises:
            ArgumentError: If the parsing fails and ``exit_on_error=False``.
        """
        skip_validation, skip_required, defer_subclass_values = get_private_kwargs(
            kwargs, _skip_validation=False, _skip_required=False, _defer_subclass_values=False
        )
        defaults = defaults or defer_subclass_values  # add_sub_defaults, which parses deferred values, needs defaults
        skip_fn = has_subclass_spec if defer_subclass_values else None

        try:
            cfg = self._parse_defaults_and_environ(defaults, env, defer_sub_defaults=defer_subclass_values)
            if namespace:
                cfg = merge_config(self, namespace, cfg)

            cfg = self._apply_actions(cfg, skip_fn=skip_fn)
            with parser_context(load_value_mode=self.parser_mode):
                cfg_apply = self._apply_actions(resolve_config_includes(obj), prev_cfg=cfg, skip_fn=skip_fn)
            cfg = merge_config(self, cfg_apply, cfg)

            parsed_cfg = self._parse_common(
                cfg=cfg,
                env=env,
                defaults=defaults,
                skip_validation=skip_validation,
                skip_required=skip_required,
            )

        except (TypeError, KeyError) as ex:
            self.error(str(ex), ex)

        self._logger.debug("Parsed object: %s", obj)
        return parsed_cfg

    def _load_env_vars(self, env: dict[str, str] | os._Environ, defaults: bool) -> Namespace:
        cfg = Namespace()
        # actions are applied in three rounds, since config files are the base on which the rest
        # is applied, and subcommands must be parsed before the values of their inner parsers
        given = [(a, get_env_var(self, a)) for a in filter_non_parsing_actions(self._actions)]
        given = [(a, v) for a, v in given if v in env]
        for action, env_var in given:
            if isinstance(action, ActionConfigFile):
                ActionConfigFile.apply_config(self, cfg, action.dest, env[env_var])
        for action, env_var in given:
            if isinstance(action, ActionSubCommands):
                env_val = env[env_var]
                if env_val in action.choices:
                    with value_source_context(ValueSource("environment variable", env_var)):
                        cfg[action.dest] = subcommand = self._check_value_key(action, env_val, action.dest, cfg)
                    pcfg = action._name_parser_map[env_val].parse_env(env=env, defaults=defaults, _skip_validation=True)
                    for k, v in vars(pcfg).items():
                        cfg[subcommand + "." + k] = v
                    copy_provenance(pcfg, cfg[subcommand])
                else:  # fails later, unless overridden by a valid subcommand
                    with value_source_context(ValueSource("environment variable", env_var)):
                        cfg[action.dest] = env_val
        for action, env_var in given:
            if not isinstance(action, (ActionConfigFile, ActionSubCommands)):
                env_val = env[env_var]
                if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction)):
                    env_val_lower = env_val.lower()
                    if env_val_lower == "true":
                        env_val = True
                    elif env_val_lower == "false":
                        env_val = False
                    else:
                        raise argparse.ArgumentError(action, invalid_env_var_bool_message(env_var, env_val))
                elif isinstance(action, argparse._CountAction):
                    try:
                        env_val = int(env_val)
                    except ValueError as ex:
                        message = f"{env_var} environment variable expects an integer, got: {env_val!r}"
                        raise argparse.ArgumentError(action, message) from ex
                elif _is_action_value_list(action):
                    try:
                        list_env_val = load_value(env_val)
                        env_val = list_env_val if isinstance(list_env_val, list) else [env_val]
                    except get_loader_exceptions():
                        env_val = [env_val]
                with value_source_context(ValueSource("environment variable", env_var)):
                    cfg[action.dest] = self._check_value_key(action, env_val, action.dest, cfg)
        self._apply_actions(cfg)
        return cfg

    def parse_env(
        self,
        env: dict[str, str] | None = None,
        defaults: bool = True,
        **kwargs,
    ) -> Namespace:
        """Parses environment variables.

        Args:
            env: The environment object to use, if ``None`` then ``os.environ`` is used.
            defaults: Whether to merge with the parser's defaults.

        Returns:
            A config object with all parsed values.

        Raises:
            ArgumentError: If the parsing fails and ``exit_on_error=False``.
        """
        skip_validation, skip_subcommands, nested_parse = get_private_kwargs(
            kwargs, _skip_validation=False, _skip_subcommands=False, _nested_parse=False
        )

        try:
            cfg = self._parse_defaults_and_environ(defaults, env=True, environ=env)

            kwargs = {
                "env": True,
                "defaults": defaults,
                "skip_validation": skip_validation,
                "skip_subcommands": skip_subcommands,
                "nested_parse": nested_parse,
            }
            if skip_validation:
                kwargs["fail_no_subcommand"] = False

            parsed_cfg = self._parse_common(cfg=cfg, **kwargs)

        except (TypeError, KeyError) as ex:
            self.error(str(ex), ex)

        self._logger.debug("Parsed environment variables")
        return parsed_cfg

    def parse_path(
        self,
        path: str | os.PathLike,
        ext_vars: dict | None = None,
        env: bool | None = None,
        defaults: bool = True,
        **kwargs,
    ) -> Namespace:
        """Parses a configuration file given its path.

        Args:
            path: Path to the configuration file to parse, optionally with a ``#key.path`` to parse only that
                part, e.g. ``pyproject.toml#tool.myapp``.
            ext_vars: External variables for parsing Jsonnet.
            env: Whether to merge with the parsed environment, ``None`` to use the parser's default.
            defaults: Whether to merge with the parser's defaults.

        Returns:
            A config object with all parsed values.

        Raises:
            ArgumentError: If the parsing fails and ``exit_on_error=False``.
            TypeError: If the path does not exist or is not readable.
        """
        fpath, selector = get_config_path(path)
        with load_config_path_context(fpath, selector), path_dir_context(fpath):
            content = fpath.read_text()
            parsed_cfg = self.parse_string(
                content=content,
                path=os.path.basename(urlsplit(fpath.absolute).path if fpath.is_url else fpath.relative),
                ext_vars=ext_vars,
                env=env,
                defaults=defaults,
                _source=ValueSource("config file", fpath, self.parser_mode, selector=selector),
                **kwargs,
            )

        self._logger.debug("Parsed configuration from path: %s", path)
        return parsed_cfg

    def parse_string(
        self,
        content: str,
        path: str | os.PathLike = "",
        ext_vars: dict | None = None,
        env: bool | None = None,
        defaults: bool = True,
        **kwargs,
    ) -> Namespace:
        """Parses configuration given as a string.

        Args:
            content: The configuration content.
            path: Path the content was read from, only used in error messages.
            ext_vars: External variables for parsing Jsonnet.
            env: Whether to merge with the parsed environment, ``None`` to use the parser's default.
            defaults: Whether to merge with the parser's defaults.

        Returns:
            A config object with all parsed values.

        Raises:
            ArgumentError: If the parsing fails and ``exit_on_error=False``.
        """
        skip_validation, fail_no_subcommand, source = get_private_kwargs(
            kwargs, _skip_validation=False, _fail_no_subcommand=True, _source=ValueSource("config string")
        )

        try:
            with parser_context(load_value_mode=self.parser_mode), value_source_context(source):
                cfg = self._load_config_parser_mode(
                    content, path, ext_vars, previous_config.get(), selector=source.selector
                )

            if defaults or env:
                cfg_base = self._parse_defaults_and_environ(defaults, env)
                cfg = merge_config(self, cfg, cfg_base)

            parsed_cfg = self._parse_common(
                cfg=cfg,
                env=env,
                defaults=defaults,
                skip_validation=skip_validation,
                fail_no_subcommand=fail_no_subcommand,
            )

        except (TypeError, KeyError) as ex:
            self.error(str(ex), ex)

        if source.origin is None:  # content of files is not logged, parse_path logs the path
            self._logger.debug("Parsed %s string: %s", self.parser_mode, content)
        return parsed_cfg

    def _load_config_parser_mode(
        self,
        content: str,
        path: str | os.PathLike = "",
        ext_vars: dict | None = None,
        prev_cfg: Namespace | None = None,
        selector: str | None = None,
    ) -> Namespace:
        """Loads a configuration string into a namespace.

        Args:
            content: The configuration content.
            path: Optional path to original config path, just for error printing.
            ext_vars: Optional external variables used for parsing jsonnet.
            selector: Optional ``key.path`` of the part of the config to load.

        Raises:
            TypeError: If there is an invalid value according to the parser.
            ConfigKeyNotFoundError: If the selected key is not in the config.
        """
        try:
            cfg_dict = load_config_value(content, path, path=path, ext_vars=ext_vars)
        except get_loader_exceptions() as ex:
            raise TypeError(f"Problems parsing config:\n{indent_text(str(ex))}") from ex
        if cfg_dict is None and parsing_defaults.get():
            cfg_dict = {}  # only comments
        if not isinstance(cfg_dict, dict):
            raise TypeError(f"Expected config to be a mapping, but got a value of type {type(cfg_dict).__name__}")
        if selector is not None:
            cfg_dict = select_config_key(cfg_dict, selector)
        return self._apply_actions(resolve_config_includes(cfg_dict), prev_cfg=prev_cfg)

    ## Methods for adding to the parser ##

    add_argument = ActionsContainer.add_argument
    add_argument_group = ActionsContainer.add_argument_group
    add_function_arguments = SignatureArguments.add_function_arguments
    add_method_arguments = SignatureArguments.add_method_arguments
    add_class_arguments = SignatureArguments.add_class_arguments
    add_subclass_arguments = SignatureArguments.add_subclass_arguments

    def add_subcommands(self, required: bool = True, dest: str = "subcommand", **kwargs) -> ActionSubCommands:
        """Adds subcommand parsers to the ArgumentParser.

        Like `argparse.ArgumentParser.add_subparsers
        <https://docs.python.org/3/library/argparse.html#argparse.ArgumentParser.add_subparsers>`_,
        but ``dest`` defaults to ``subcommand`` and the values of a subcommand
        are stored in a nested namespace with the subcommand's name as key.

        Args:
            required: Whether the subcommand must be provided.
            dest: Destination key where the chosen subcommand name is stored.
            **kwargs: Other options accepted by ``argparse.ArgumentParser.add_subparsers``.

        Returns:
            The action to which subcommands are added with :meth:`.ActionSubCommands.add_subcommand`.

        Raises:
            ValueError: If the parser has a positional that accepts a variable number of values.
        """
        for action in self._actions:
            if not action.option_strings and action.nargs in {"*", "+", argparse.REMAINDER}:
                raise ValueError(
                    f"Positional '{action.dest}' accepts a variable number of values, which argparse is unable to "
                    "combine with subcommands. It must be an optional argument, in auto_cli by setting "
                    "as_positional=False."
                )
        if "description" not in kwargs:
            kwargs["description"] = "For more details of each subcommand, add it as an argument followed by --help."
        default_config_files = self.default_config_files
        self.default_config_files = []
        subcommands: ActionSubCommands = super().add_subparsers(dest=dest, **kwargs)  # type: ignore[assignment]
        self.default_config_files = default_config_files
        if required:
            set_required(self, subcommands)
        subcommands.parent_parser = self
        subcommands.env_prefix = get_env_var(self)
        self._subcommands_action = subcommands
        return subcommands

    link_arguments = ArgumentLinking.link_arguments

    ## Methods for serializing config objects ##

    def dump(
        self,
        namespace: Namespace,
        format: str = "parser_mode",
        skip_unset: bool = True,
        skip_default: bool = False,
        skip_validation: bool = False,
        with_comments: bool = False,
        skip_link_targets: bool = True,
        **kwargs,
    ) -> str:
        """Generates a serialized string for the given configuration object.

        Args:
            namespace: The configuration object to dump.
            format: The output format: ``yaml``, ``json``, ``json_compact``, ``toml``, ``parser_mode`` or ones
                added via :func:`.set_dumper`.
            skip_unset: Whether to exclude entries whose value is the configured None/Unset value.
            skip_default: Whether to exclude entries whose value is the same as the default.
            skip_validation: Whether to skip validating the namespace.
            with_comments: Whether to add the help as comments. Only supported for ``format="yaml"``.
            skip_link_targets: Whether to exclude link targets.

        Returns:
            The configuration in the chosen format.

        Raises:
            ValueError: If the format is unknown.
            TypeError: If any of the values of namespace is invalid according to the parser.
        """
        with_provenance = get_private_kwargs(kwargs, _with_provenance=False)
        check_valid_dump_format(format)

        provenance = None
        if with_provenance:
            provenance = get_provenance(subclasses_disabled_remove_class_path(namespace.clone()))

        cfg = namespace.clone(with_meta=False)

        with parser_context(load_value_mode=self.parser_mode):
            if not skip_validation:
                self.validate(cfg)

            if skip_link_targets:
                ActionLink.strip_link_target_keys(self, cfg)

            dump_kwargs = {"skip_validation": skip_validation, "skip_unset": skip_unset}
            self._dump_cleanup_actions(cfg, self._actions, dump_kwargs)
            cfg = subclasses_disabled_remove_class_path(cfg)

            cfg_dict = cfg.as_dict()

            if skip_default:
                defaults = self.get_defaults(skip_validation=True)
                ActionLink.strip_link_target_keys(self, defaults)
                self._dump_cleanup_actions(defaults, self._actions, {"skip_validation": True, "skip_unset": skip_unset})
                self._dump_delete_default_entries(cfg_dict, defaults.as_dict())

        with parser_context(parent_parser=self):
            return dump_using_format(
                self, cfg_dict, dump_format=format, with_comments=with_comments, provenance=provenance
            )

    def _dump_cleanup_actions(self, cfg, actions, dump_kwargs, prefix=""):
        skip_unset = dump_kwargs["skip_unset"]
        unset_sentinel = get_parsing_setting("unset_sentinel")
        for action in filter_non_parsing_actions(actions):
            action_dest = prefix + action.dest
            if (
                (action.help == argparse.SUPPRESS and not isinstance(action, _ActionConfigLoad))
                or isinstance(action, ActionConfigFile)
                or (skip_unset and action_dest in cfg and cfg[action_dest] is unset_sentinel)
            ):
                cfg.pop(action_dest, None)
            elif isinstance(action, ActionSubCommands):
                cfg.pop(action_dest, None)
                for key, subparser in action.choices.items():
                    self._dump_cleanup_actions(cfg, subparser._actions, dump_kwargs, prefix=prefix + key + ".")
            elif isinstance(action, ActionLink):
                action = action.target[1]
            if isinstance(action, ActionTypeHint):
                value = cfg.get(action_dest)
                if action_dest in cfg and value is not unset_sentinel:
                    with parser_context(parent_parser=self, lenient_check=True):
                        if dump_kwargs.get("skip_validation"):
                            with suppress(ValueError):
                                value = action.serialize(value, dump_kwargs=dump_kwargs)
                        else:
                            value = action.serialize(value, dump_kwargs=dump_kwargs)
                    cfg.update(value, action_dest)

    def _dump_delete_default_entries(self, subcfg, subdefaults):
        for key in list(subcfg.keys()):
            if key in subdefaults:
                val = subcfg[key]
                default = subdefaults[key]
                class_object_val = None
                same_class_path = True
                if is_subclass_spec(val):
                    if not isinstance(default, dict):
                        default = {}
                    if val["class_path"] != default.get("class_path"):
                        same_class_path = False
                        with parser_context(parent_parser=self):
                            parser = ActionTypeHint.get_class_parser(val["class_path"])
                        default = {"init_args": parser.get_defaults().as_dict()}
                    class_object_val = val
                    val = val.get("init_args")
                    default = default.get("init_args")
                if val == default:
                    if same_class_path:
                        del subcfg[key]
                    else:
                        # only the init_args are defaults, so the class_path is kept
                        class_object_val.pop("init_args", None)
                elif isinstance(val, dict) and isinstance(default, dict):
                    self._dump_delete_default_entries(val, default)
                    if class_object_val and class_object_val.get("init_args") == {}:
                        del class_object_val["init_args"]

    def save(
        self,
        namespace: Namespace,
        path: str | os.PathLike,
        format: str = "parser_mode",
        skip_unset: bool = True,
        skip_validation: bool = False,
        overwrite: bool = False,
        multifile: bool = True,
        branch: str | None = None,
    ) -> None:
        """Writes to file(s) the given configuration object using the chosen format.

        Args:
            namespace: The configuration object to save.
            path: Path of the file to write.
            format: The output format: ``yaml``, ``json``, ``json_compact``, ``toml``, ``parser_mode`` or ones
                added via :func:`.set_dumper`.
            skip_unset: Whether to exclude entries whose value is the configured None/Unset value.
            skip_validation: Whether to skip validating the namespace.
            overwrite: Whether to overwrite existing files.
            multifile: Whether to save multiple config files by using the ``__path__`` metas.
            branch: Base key in case namespace corresponds only to a branch.

        Raises:
            ValueError: If the format is unknown or a file exists and ``overwrite=False``.
            TypeError: If any of the values of namespace is invalid according to the parser.
            NotImplementedError: If ``multifile=True`` for an fsspec path.
        """
        check_valid_dump_format(format)

        def check_overwrite(path):
            if not overwrite and os.path.isfile(path.absolute):
                raise ValueError(f"Refusing to overwrite existing file: {path.absolute}")

        dump_kwargs: dict = {"format": format, "skip_unset": skip_unset, "skip_validation": skip_validation}

        if fsspec_support:
            try:
                path_sw = Path(path, mode="sw")
            except TypeError:
                pass
            else:
                if path_sw.is_fsspec:
                    if multifile:
                        raise NotImplementedError(f"multifile=True not supported for fsspec paths: {path}")
                    fsspec = import_fsspec("ArgumentParser.save")
                    with fsspec.open(path, "w", encoding="utf-8") as f:
                        f.write(self.dump(namespace, **dump_kwargs))
                    return

        path_fc = Path(path, mode="fc")
        check_overwrite(path_fc)

        if not multifile:
            with open(path_fc.absolute, "w", encoding="utf-8") as f:
                f.write(self.dump(namespace, **dump_kwargs))

        else:
            cfg = namespace.clone()

            if not skip_validation:
                with parser_context(load_value_mode=self.parser_mode):
                    self.validate(cfg.clone(with_meta=False), branch=branch)

            ActionLink.strip_link_target_keys(self, cfg)

            def is_path_action(key):
                action = find_action(self, key)
                return isinstance(action, (ActionJsonSchema, ActionJsonnet, ActionTypeHint, _ActionConfigLoad))

            def save_path(val):
                val_path = Path(os.path.basename(val["__path__"].absolute), mode="fc")
                check_overwrite(val_path)
                val_out = remove_meta(val)
                if isinstance(val, Namespace):
                    val_out = val_out.as_dict()
                if "__orig__" in val:
                    val_str = val["__orig__"]
                else:
                    is_json = str(val_path).lower().endswith(".json")
                    val_str = dump_using_format(self, val_out, "json_indented" if is_json else format)
                with open(val_path.absolute, "w", encoding="utf-8") as f:
                    f.write(val_str)
                return os.path.basename(val_path)

            def save_paths(cfg):
                for key in get_non_meta_sorted_keys(cfg):
                    val = cfg[key]
                    if isinstance(val, (Namespace, dict)) and "__path__" in val:
                        if is_path_action(key):
                            cfg[key] = save_path(val)
                    elif isinstance(val, list):
                        if is_path_action(key):
                            for num, item in enumerate(val):
                                if isinstance(item, (Namespace, dict)) and "__path__" in item:
                                    val[num] = save_path(item)
                    elif isinstance(val, Path) and key in self.save_path_content and "r" in val.mode:
                        val_path = Path(os.path.basename(val.absolute), mode="fc")
                        check_overwrite(val_path)
                        with open(val_path.absolute, "w", encoding="utf-8") as f:
                            f.write(val.read_text())
                        cfg[key] = type(val)(str(val_path))

            with path_dir_context(path_fc), parser_context(parent_parser=self):
                save_paths(cfg)
            dump_kwargs["skip_validation"] = True
            with open(path_fc.absolute, "w", encoding="utf-8") as f:
                f.write(self.dump(cfg, **dump_kwargs))

    ## Methods related to defaults ##

    def _get_default_config_files(self) -> list[tuple[Path, str | None]]:
        """Returns the existing default config files, each with the key selected in it with ``path#key``."""
        if getattr(self, "_inner_parser", False):
            return []

        default_config_files: list[tuple[str, str | None]] = []

        for pattern in self.default_config_files:
            matches = sorted(glob.glob(os.path.expanduser(pattern)))
            file_pattern, _, selector = pattern.rpartition("#")
            if matches or not (file_pattern and selector):
                default_config_files += [(m, None) for m in matches]
            else:
                default_config_files += [(m, selector) for m in sorted(glob.glob(os.path.expanduser(file_pattern)))]

        if len(default_config_files) > 0:
            with suppress(TypeError):
                return [(Path(v, mode=_get_config_read_mode()), s) for v, s in default_config_files]
        return []

    def get_default(self, dest: str) -> Any:
        """Gets a single default value for the given destination key.

        Args:
            dest: Destination key from which to get the default.

        Raises:
            KeyError: If the key or its default is not defined in the parser.
        """
        action, _ = find_parent_action_and_subcommand(self, dest)
        if action is None or dest != action.dest:
            raise NSKeyError(f'No action for key "{dest}" to get its default.')

        def check_suppressed_default():
            if action.default == argparse.SUPPRESS:
                raise NSKeyError(f'Action for key "{dest}" does not specify a default.')

        if not self._get_default_config_files():
            check_suppressed_default()
            return action.default

        defaults = self.get_defaults()
        if action.dest not in defaults:
            check_suppressed_default()
        return defaults.get(action.dest)

    def get_defaults(self, skip_validation: bool = False) -> Namespace:
        """Returns a namespace with all default values.

        Args:
            skip_validation: Whether to skip validation of defaults.

        Returns:
            An object with all default values as attributes.
        """
        # a deferring parse adds the sub-defaults after merging the given values, so only its call skips them
        defer_sub_defaults = deferring_sub_defaults.get()
        with parser_context(deferring_sub_defaults=False):
            cfg = Namespace()
            # the defaults of the parser of a class come from its signature
            with value_source_context(ValueSource("default", signature=getattr(self, "group_class", None) is not None)):
                for action in filter_non_parsing_actions(self._actions):
                    if (
                        action.default != argparse.SUPPRESS
                        and action.dest != argparse.SUPPRESS
                        and not isinstance(action.default, UnknownDefault)
                    ):
                        default = recreate_branches(action.default)
                        cfg[action.dest] = default

            self._logger.debug("Loaded parser defaults: %s", cfg)

            default_config_files = self._get_default_config_files()
            for default_config_file, selector in default_config_files:
                name = cwd_relative_path(default_config_file) + (f"#{selector}" if selector else "")
                with (
                    load_config_path_context(default_config_file, selector),
                    path_dir_context(default_config_file),
                    parser_context(parent_parser=self, parsing_defaults=True),
                ):
                    default_config_file_content = default_config_file.read_text()
                    if not default_config_file_content.strip():
                        continue
                    source = ValueSource(
                        "default config file", default_config_file, self.parser_mode, selector=selector
                    )
                    with value_source_context(source):
                        try:
                            cfg_file = self._load_config_parser_mode(
                                default_config_file_content,
                                os.path.basename(default_config_file),
                                prev_cfg=cfg,
                                selector=selector,
                            )
                        except ConfigKeyNotFoundError as ex:
                            self._logger.debug("Skipped default config file %s: %s", name, ex)
                            continue
                    cfg = merge_config(self, cfg_file, cfg)
                    try:
                        with _ActionPrintConfig.skip_print_config():
                            cfg = self._parse_common(
                                cfg=cfg,
                                env=False,
                                defaults=False,
                                skip_validation=skip_validation,
                                skip_required=True,
                                fail_no_subcommand=False,
                            )
                    except (TypeError, KeyError, argparse.ArgumentError) as ex:
                        raise argument_error(
                            f"Problem in default config file '{name}': {ex.args[0]}",
                            default_config_file=str(name),
                        ) from ex
                meta = cfg.get("__default_config__")
                if isinstance(meta, list):
                    meta.append(name)
                elif isinstance(meta, str):
                    cfg["__default_config__"] = [meta, name]
                else:
                    cfg["__default_config__"] = name
                self._logger.debug("Parsed default configuration from path: %s", name)

            if not defer_sub_defaults:
                ActionTypeHint.add_sub_defaults(self, cfg)

        return cfg

    set_defaults = ActionsContainer.set_defaults

    ## Completion script methods ##

    def _raise_invalidated_by_completion_script(self, *args, **kwargs) -> NoReturn:
        raise ValueError(
            "Parser instance was invalidated by get_completion_script() and cannot be reused. "
            "Create a new parser instance."
        )

    def _invalidate_by_completion_script(self) -> None:
        for name in dir(self):
            if name.startswith("_"):
                continue
            static_attr = inspect.getattr_static(self, name, None)
            if inspect.isroutine(static_attr):
                attr = getattr(self, name, None)
                if inspect.ismethod(attr):
                    setattr(self, name, self._raise_invalidated_by_completion_script)

    def get_completion_script(self, completion_type: str, **kwargs) -> str:
        """Returns a shell completion script or a JSON Schema for a completion type.

        After generating an ``shtab-*`` script, the parser can't be used anymore.

        Args:
            completion_type: ``jsonschema`` or ``shtab-<shell>``, e.g. ``shtab-bash``.
            **kwargs: Options for ``shtab-*`` types, i.e. ``preambles``.

        Raises:
            ValueError: If the completion type is unsupported or requires shtab and it isn't installed.
        """
        return get_completion_script_internal(self, completion_type, **kwargs)

    ## Other methods ##

    def error(self, message: str, ex: Exception | None = None) -> NoReturn:
        """Logs the error message and exits, or raises an :class:`ArgumentError` if ``exit_on_error=False``.

        Args:
            message: The error message.
            ex: The exception that caused the error, if any.
        """
        # the error of a nested parse, e.g. of init args, is part of the error of the parent, which gives the source
        nested = not self.exit_on_error and parent_parser.get() not in {None, self}
        source = None if nested else _get_error_source(ex)
        if source is not None:
            cache: dict = {}
            message += f"\n  Source: {describe_source(source, cache)}"
            snippet = get_source_snippet(source, cache)
            if snippet is not None:
                message += f"\n    {snippet}"
        error = argument_error(message)
        if source is not None:
            error.value_source_reported = True  # type: ignore[attr-defined]  # so that it is not added again
        if not getattr(ex, "error_logged", False):  # a nested error was already logged
            self._logger.error(message)
        error.error_logged = True  # type: ignore[attr-defined]
        if not self.exit_on_error:
            raise error from ex
        elif debug_mode_active():
            self._logger.debug("Debug enabled, thus raising exception instead of exit.")
            raise error from ex

        parser = getattr(ex, "subcommand_parser", None) or self
        if getattr(ex, "default_config_file", None):
            parser.default_config_files = []
        parser.print_usage(sys.stderr)

        help_action = next((a for a in parser._actions if isinstance(a, argparse._HelpAction)), None)
        if help_action:
            prog = parser.prog.replace(" [options]", "")
            sys.stderr.write(f"tip: For details of accepted options run: {prog} {help_action.option_strings[-1]}\n")

        if sys.version_info >= (3, 15):
            theme = parser._get_theme(file=sys.stderr)
            sys.stderr.write(f"{theme.error}error:{theme.reset} {theme.message}{message}{theme.reset}\n")
        else:
            sys.stderr.write(f"error: {message}\n")
        self.exit(2)

    def validate(
        self,
        namespace: Namespace,
        skip_unset: bool = True,
        skip_required: bool = False,
        branch: str | None = None,
        **kwargs,
    ) -> None:
        """Checks that the content of a given configuration object conforms with the parser.

        Args:
            namespace: The configuration object to check.
            skip_unset: Whether to skip checking of values that are the configured None/Unset value.
            skip_required: Whether to skip checking required arguments.
            branch: Base key in case namespace corresponds only to a branch.

        Raises:
            TypeError: If any of the values are not valid.
            KeyError: If a key in namespace is not defined in the parser.
        """
        prefix = get_private_kwargs(kwargs, _prefix="")
        cfg = ccfg = namespace.clone()
        if isinstance(branch, str):
            branch_cfg = cfg
            cfg = Namespace()
            cfg[branch] = branch_cfg

        def check_required(cfg, parser, prefix):
            missing = []
            for reqkey in iter_required_keys(parser):
                try:
                    val = cfg[reqkey]
                    if val is get_parsing_setting("unset_sentinel"):
                        raise TypeError
                except (KeyError, TypeError):
                    missing.append(f"{prefix}{reqkey}")
            subcommand, subparser = get_subcommand(parser, cfg, fail_no_subcommand=False)
            if subcommand is not None and subparser is not None:
                missing.extend(check_required(cfg.get(subcommand), subparser, prefix + subcommand + "."))
            if prefix == "" and missing:
                raise TypeError(f"the following arguments are required: {', '.join(missing)}")
            return missing

        def check_values(cfg):
            sorted_keys = {k: find_action(self, k) for k in get_non_meta_sorted_keys(cfg)}
            for key, action in sorted_keys.items():
                try:
                    parent_action = None
                    if action is None:
                        if is_branch_key(self, key) or (key in self.groups and isinstance(cfg[key], Namespace)):
                            continue
                        parent_action, subcommand = find_parent_action_and_subcommand(
                            self, key, exclude=_ActionConfigLoad
                        )
                        if parent_action:
                            parent_key = subcommand + "." + parent_action.dest if subcommand else parent_action.dest
                            if key.startswith(parent_key + ".") and sorted_keys.get(parent_key) is parent_action:
                                # only check action once with entire value
                                continue
                    val = cfg[key]
                    if action is not None:
                        if (val is get_parsing_setting("unset_sentinel") and skip_unset) or lenient_check.get():
                            continue
                        try:
                            self._check_value_key(action, val, key, ccfg)
                        except TypeError as ex:
                            if not (val == {} and ActionTypeHint.is_subclass_typehint(action)):
                                raise ex
                    else:
                        if self._accepts_extra_key(key):
                            continue
                        if isinstance(parent_action, ActionSubCommands) and "." in key:
                            subcommand, subkey = split_key_root(key)
                            ex = NSKeyError(f"Subcommand '{subcommand}' does not accept option '{subkey}'")
                            ex.subcommand_parser = parent_action._name_parser_map[subcommand]
                            raise ex
                        group_key = next((g for g in self.groups if key.startswith(g + ".")), None)
                        if group_key:
                            subkey = key[len(group_key) + 1 :]
                            raise NSKeyError(f"Group '{group_key}' does not accept option '{subkey}'")
                        if self._subcommands_action:
                            if cfg.get(self._subcommands_action.dest):
                                subcommand = f"'{cfg[self._subcommands_action.dest]}'"
                            else:
                                subcommand = f"{{{next(iter(self._subcommands_action.choices))},...}}"
                            raise NSKeyError(f"Option '{key}' is not accepted before subcommand {subcommand}")
                        raise NSKeyError(f"Option '{key}' is not accepted")
                except (TypeError, KeyError) as ex:
                    provenance = get_provenance(cfg)
                    # a subclass spec has the source of its class_path, e.g. for a missing required init arg
                    source = provenance.get(key) or provenance.get(f"{key}.class_path")
                    if source is not None and not hasattr(ex, "value_source"):
                        ex.value_source = source.implied_by or source
                    if not hasattr(ex, "value_key"):
                        ex.value_key = key  # for the source of errors of nested parsers, relative to the parser
                    raise

        with parser_context(load_value_mode=self.parser_mode, validating_values=True):
            check_values(cfg)
        if not skip_required and not lenient_check.get():
            check_required(cfg, self, prefix)

    instantiate = InstantiateMethod.instantiate

    def strip_unknown(self, namespace: Namespace) -> Namespace:
        """Removes all unknown keys from a configuration object.

        Args:
            namespace: The configuration object to strip.

        Returns:
            The stripped configuration object.
        """
        cfg = namespace.clone()

        del_keys = []
        for key in cfg.keys():
            if find_action(self, key) is None and not is_meta_key(key):
                del_keys.append(key)

        for key in del_keys:
            del cfg[key]

        return cfg

    def get_config_files(self, namespace: Namespace) -> list[str]:
        """Returns a list of loaded config file paths.

        Args:
            namespace: The configuration object.

        Returns:
            Paths to loaded config files, relative to the working directory if given relative.
        """
        cfg_files = []
        if "__default_config__" in namespace:
            default_config = namespace["__default_config__"]
            cfg_files.extend(default_config if isinstance(default_config, list) else [default_config])
        unset_sentinel = get_parsing_setting("unset_sentinel")
        for action in filter_non_parsing_actions(self._actions):
            if (
                isinstance(action, ActionConfigFile)
                and action.dest in namespace
                and namespace[action.dest] is not unset_sentinel
            ):
                cfg_files.extend(p for p in namespace[action.dest] if p is not None)
        return cfg_files

    def format_help(self, formatter: argparse.HelpFormatter | None = None) -> str:
        defaults = None
        if len(self._default_config_files) > 0:
            note = "no existing default config file found."
            try:
                defaults = self.get_defaults()
                if "__default_config__" in defaults:
                    config_files = defaults["__default_config__"]
                    if isinstance(config_files, list):
                        config_files = [str(x) for x in config_files]
                    note = f"default values below are the ones overridden by the contents of: {config_files}"
            except argparse.ArgumentError as ex:
                note = f"tried getting defaults considering default_config_files but failed due to: {ex}"
            group = self._default_config_files_group
            group.description = f"{self._default_config_files}, Note: {note}"
        with restore_suppressed_required(), parser_context(parent_parser=self, defaults_cache=defaults):
            # formatter is given by print_help since python 3.15
            help_str = super().format_help() if formatter is None else super().format_help(formatter)  # type: ignore[call-arg]
        return help_str

    def print_usage(self, *args, **kwargs) -> None:
        with parser_context(parent_parser=self):
            return super().print_usage(*args, **kwargs)

    def _accepts_extra_key(self, key: str) -> bool:
        """Whether a key that has no action is accepted as an unknown key of a pydantic model."""
        if not pydantic_support or find_action(self, key):
            return False
        if self._subcommands_action:
            for name, subparser in self._subcommands_action._name_parser_map.items():
                if key.startswith(name + "."):
                    return subparser._accepts_extra_key(key[len(name) + 1 :])
        groups = self.groups or {}
        group_key = max((g for g in groups if key.startswith(g + ".")), key=len, default=None)
        subkey = key if group_key is None else key[len(group_key) + 1 :]
        if "." in subkey:
            return False
        container = self if group_key is None else groups[group_key]
        return pydantic_model_accepts_extra(getattr(container, "group_class", None))

    def _apply_actions(
        self,
        cfg: Namespace | dict[str, Any],
        parent_key: str = "",
        prev_cfg: Namespace | None = None,
        skip_fn: Callable[[Any], bool] | None = None,
    ) -> Namespace:
        """Runs _check_value_key on actions present in config."""
        # Included configs are applied first, and what they set is merged below what the config sets
        included_configs: list[Namespace] = []
        if isinstance(cfg, ComposedConfig):
            prev_cfg = self._apply_included_configs(cfg, parent_key, prev_cfg, included_configs)
            cfg = cfg.own
        # A source being applied is only set to raw values, i.e. the ones given in dicts. Values
        # already in namespaces were parsed before, so processing them keeps their sources.
        source = value_source.get()
        is_raw = source is not None and isinstance(cfg, dict)
        if isinstance(cfg, dict):
            cfg = Namespace(cfg)
        if parent_key:
            cfg_branch = cfg
            cfg = Namespace()
            cfg[parent_key] = cfg_branch
            keys = _appends_last([parent_key + "." + k for k in cfg_branch.keys(branches=True, nested=False)])
        else:
            keys = _appends_last(list(cfg.keys(branches=True, nested=False)))
        raw_keys = set(keys) if is_raw else set()

        if prev_cfg:
            prev_cfg = prev_cfg.clone()
        else:
            prev_cfg = Namespace()

        config_keys: set[str] = set()
        num = 0
        with value_source_context(source):
            while num < len(keys):
                key = keys[num]
                exclude = _ActionConfigLoad if key in config_keys else None
                action, subcommand = find_action_and_subcommand(self, key, exclude=exclude)

                if isinstance(action, ActionJsonnet):
                    ext_vars_key = action._ext_vars
                    if ext_vars_key and ext_vars_key not in keys[:num]:
                        keys = keys[:num] + [ext_vars_key] + [k for k in keys[num:] if k != ext_vars_key]
                        continue

                num += 1
                if source is not None:
                    config_key = key[len(parent_key) + 1 :] if parent_key else key
                    raw_source = source if source.mode is None else source._replace(key=config_key)
                    value_source.set(raw_source if key in raw_keys else None)

                if action is None and key.rsplit(".", 1)[-1] == config_schema_key:
                    cfg.pop(key)  # only meant for editors, see completion type jsonschema
                    continue

                if action is None or isinstance(action, ActionSubCommands):
                    value = cfg[key]
                    if action is None and self._accepts_extra_key(key):
                        continue  # unknown key of a pydantic model, its value is given as is to the model
                    if isinstance(value, ComposedConfig):
                        prev_cfg = self._apply_included_configs(value, key, prev_cfg, included_configs)
                        value = value.own
                    if isinstance(value, dict):
                        value = Namespace(value)
                        if key in raw_keys:
                            raw_keys.update(f"{key}.{k}" for k in value.keys(branches=True, nested=False))
                    if isinstance(value, Namespace):
                        new_keys = value.keys(branches=True, nested=False)
                        keys += [key + "." + k for k in new_keys if key + "." + k not in keys]
                    cfg[key] = value
                    continue

                action_dest = action.dest if subcommand is None else subcommand + "." + action.dest
                append = False
                if action_dest != key and key in cfg:
                    # the key is an alias of the action's dest, i.e. another accepted name for it
                    value = cfg.pop(key)
                    append = key.removesuffix(from_file_suffix).endswith("+")
                    if key.endswith(from_file_suffix):
                        value = as_path_list_file(action, value)
                    if append and action_dest in cfg:
                        prev_cfg[action_dest] = cfg[action_dest]  # append to what this config already set
                    cfg[action_dest] = value
                value = cfg[action_dest]
                if skip_fn and skip_fn(value):
                    # subclass values deferred by parse_object are parsed later, once, by add_sub_defaults in
                    # _parse_common, so defaults must be True
                    continue
                with parser_context(parent_parser=self, lenient_check=True):
                    value = self._check_value_key(action, value, action_dest, prev_cfg, append=append)
                if isinstance(action, _ActionConfigLoad):
                    value = action.resolve_subclass_spec(value)
                    config_keys.add(action_dest)
                    keys.append(action_dest)
                elif isinstance(action, ActionConfigFile):
                    if isinstance(value, str):
                        cfg.pop(action_dest)
                        preserve = Namespace({k: cfg[k] for k in keys[num:]})
                        ActionConfigFile.apply_config(self, cfg, action_dest, value)
                        cfg.update(preserve)
                        continue
                elif getattr(action, "jsonnet_ext_vars", False):
                    prev_cfg[action_dest] = value
                cfg[action_dest] = value
        if included_configs:
            base = Namespace()
            for included in included_configs:
                base = merge_config(self, included, base)
            cfg = merge_config(self, cfg, base)
        return cfg[parent_key] if parent_key else cfg

    def _apply_included_configs(
        self, composed: ComposedConfig, key: str, prev_cfg: Namespace | None, included_configs: list
    ) -> Namespace:
        """Applies the configs included at a key, each over the previous one as when given one after the other.

        Returns the previous config for what the config sets itself, i.e. including what was included.
        """
        prev_cfg = prev_cfg if prev_cfg is not None else Namespace()
        included = Namespace()  # from the parser's root, like the configs it is merged with
        for layer, path in composed.includes:
            with config_file_context(path, self.parser_mode):
                applied = self._apply_actions(layer, parent_key=key, prev_cfg=merge_config(self, included, prev_cfg))
            included = merge_config(self, Namespace({key: applied}) if key else applied, included)
        included_configs.append(included)
        return merge_config(self, included, prev_cfg)

    def _check_value_key(
        self, action: argparse.Action, value: Any, key: str, cfg: Namespace | None, append: bool = False
    ) -> Any:
        """Checks the value for a given action.

        Args:
            action: The action used for parsing.
            value: The value to parse.
            key: The configuration key.

        Raises:
            TypeError: If the value is not valid.
        """
        unset_sentinel = get_parsing_setting("unset_sentinel")
        if value is unset_sentinel and lenient_check.get():
            return value
        is_subcommand = isinstance(action, ActionSubCommands)
        if is_subcommand and action.choices:
            leaf_key = split_key_leaf(key)[-1]
            if leaf_key == action.dest:
                return value
            subparser = action._name_parser_map[leaf_key]  # type: ignore[attr-defined]
            subparser.validate(value, _prefix=key + ".")
        elif isinstance(action, _ActionConfigLoad):
            if isinstance(value, str):
                value = action.check_type(value, self)
        elif hasattr(action, "_check_type"):
            with parser_context(parent_parser=self):
                value = action._check_type_(value, cfg=cfg, append=append, mode=self.parser_mode)  # type: ignore[attr-defined]
        elif action.type is not None:
            try:
                if action.nargs in {None, "?"} or action.nargs == 0:
                    value = action.type(value)  # type: ignore[operator]
                elif value is not None:
                    for k, v in enumerate(value):
                        value[k] = action.type(v)  # type: ignore[operator]
            except (TypeError, ValueError) as ex:
                raise TypeError(f'Parser key "{key}": {ex}') from ex
        if not is_subcommand and action.choices:
            vals = value if _is_action_value_list(action) else [value]
            assert isinstance(vals, list)
            for val in vals:
                if val not in action.choices:
                    raise TypeError(f'Parser key "{key}": {val!r} not among choices {action.choices}')
        return value

    ## Properties ##

    @property
    def default_config_files(self) -> list[str]:
        """Default config file locations.

        :getter: Returns the current default config file locations.
        :setter: Sets new default config file locations, e.g. ``['~/.config/myapp/*.yaml']``.

        Raises:
            ValueError: If an invalid value is given.
        """
        return self._default_config_files

    @default_config_files.setter
    def default_config_files(self, default_config_files: Sequence[str | os.PathLike] | None):
        if default_config_files is None:
            self._default_config_files = []
        elif isinstance(default_config_files, list) and all(
            isinstance(x, (str, os.PathLike)) for x in default_config_files
        ):
            self._default_config_files = [os.fspath(d) for d in default_config_files]
        else:
            raise ValueError("default_config_files expects None or List[str | os.PathLike].")

        if len(self._default_config_files) > 0:
            if not hasattr(self, "_default_config_files_group"):
                group_title = "default config file locations"
                group_class = getattr(self, "_group_class", ArgumentGroup)
                group = group_class(self, title=group_title)
                self._action_groups = [group] + self._action_groups  # type: ignore[operator]
                self._default_config_files_group = group
        elif hasattr(self, "_default_config_files_group"):
            self._action_groups = [g for g in self._action_groups if g != self._default_config_files_group]
            delattr(self, "_default_config_files_group")

    @property
    def allow_abbrev(self) -> bool:
        """Whether abbreviated long options are accepted, e.g. ``--max`` for ``--max_epochs``.

        When set to ``None``, the ``allow_abbrev`` setting of :func:`.set_parsing_settings` is used.

        :getter: Returns whether abbreviations are accepted.
        :setter: Sets ``True``, ``False`` or ``None``.

        Raises:
            ValueError: If an invalid value is given.
        """
        if self._allow_abbrev is None:
            return get_parsing_setting("allow_abbrev")
        return self._allow_abbrev

    @allow_abbrev.setter
    def allow_abbrev(self, allow_abbrev: bool | None):
        if allow_abbrev is not None and not isinstance(allow_abbrev, bool):
            raise ValueError("allow_abbrev expects a boolean or None.")
        self._allow_abbrev = allow_abbrev
        if self._subcommands_action:
            for subparser in self._subcommands_action._name_parser_map.values():
                subparser.allow_abbrev = allow_abbrev

    # added in python 3.14
    suggest_on_error = subcommands_propagated_property("suggest_on_error")
    color = subcommands_propagated_property("color")

    @property
    def default_env(self) -> bool:
        """Whether environment variables are parsed by default.

        The ``JSONARGPARSE_DEFAULT_ENV`` environment variable, if set to true or
        false, takes precedence.

        :getter: Returns whether environment variables are parsed by default.
        :setter: Sets whether environment variables are parsed by default.

        Raises:
            ValueError: If an invalid value is given.
        """
        return self._default_env

    @default_env.setter
    def default_env(self, default_env: bool):
        if os.getenv("JSONARGPARSE_DEFAULT_ENV"):
            self._default_env = get_env_var_bool("JSONARGPARSE_DEFAULT_ENV")
        elif isinstance(default_env, bool):
            self._default_env = default_env
        else:
            raise ValueError("default_env expects a boolean.")
        if self._subcommands_action:
            for subparser in self._subcommands_action._name_parser_map.values():
                subparser.default_env = self._default_env

    @property
    def env_prefix(self) -> bool | str:
        """Prefix for environment variable names.

        :getter: Returns the current environment variables prefix.
        :setter: Sets the prefix, ``True`` to derive it from ``prog``.

        Raises:
            ValueError: If an invalid value is given.
        """
        return self._env_prefix

    @env_prefix.setter
    def env_prefix(self, env_prefix: bool | str):
        if env_prefix is True:
            env_prefix = os.path.splitext(self.prog)[0]
        elif not isinstance(env_prefix, (bool, str)):
            raise ValueError("env_prefix expects a string or a boolean.")
        self._env_prefix = env_prefix

    @property
    def parser_mode(self) -> str:
        """Mode for loading config files and values, see ``parser_mode`` of :meth:`.ArgumentParser.__init__`.

        :getter: Returns the current parser mode.
        :setter: Sets the parser mode.

        Raises:
            ValueError: If an invalid value is given.
        """
        return self._parser_mode

    @parser_mode.setter
    def parser_mode(self, parser_mode: str):
        accepted = set(loaders).union({"omegaconf", "omegaconf+"})
        base_mode = base_parser_mode(parser_mode)
        if base_mode not in accepted:
            raise ValueError(
                f"The only accepted values for parser_mode are {accepted}, optionally with an 'extension_or_' prefix."
            )
        if base_mode == "jsonnet":
            import_jsonnet("parser_mode=jsonnet")
        elif base_mode == "yaml":
            import_pyyaml("parser_mode=yaml")
        elif base_mode not in loaders:
            import_omegaconf(f"parser_mode={base_mode}")
        self._parser_mode = parser_mode
        if self._subcommands_action:
            for subparser in self._subcommands_action._name_parser_map.values():
                subparser.parser_mode = parser_mode

    @property
    def dump_header(self) -> list[str] | None:
        """Header to include as comment when dumping a config object.

        :getter: Returns the current dump header.
        :setter: Sets the dump header.

        Raises:
            ValueError: If an invalid value is given.
        """
        return self._dump_header

    @dump_header.setter
    def dump_header(self, dump_header: list[str] | None):
        if not (
            dump_header is None or (isinstance(dump_header, list) and all(isinstance(x, str) for x in dump_header))
        ):
            raise ValueError("Expected dump_header to be None or a list of strings.")
        self._dump_header = dump_header

    @LoggerProperty.logger.setter  # type: ignore[attr-defined]
    def logger(self, logger: bool | str | dict | logging.Logger):
        LoggerProperty.logger.fset(self, logger)  # type: ignore[attr-defined]
        if self._subcommands_action:
            for subparser in self._subcommands_action._name_parser_map.values():
                subparser.logger = self._logger

    # Not supported methods

    def parse_known_args(self, *args, **kwargs) -> NoReturn:
        """Raises ``NotImplementedError`` since typos in configs would go unnoticed."""
        raise NotImplementedError("parse_known_args not supported because typos in configs would go unnoticed.")

    def add_subparsers(self, *args, **kwargs) -> NoReturn:
        """Raises ``NotImplementedError`` since jsonargparse uses ``add_subcommands``."""
        raise NotImplementedError("In jsonargparse subcommands are added using the add_subcommands method.")
