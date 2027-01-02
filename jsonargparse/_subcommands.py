"""Subcommands action and helper functions."""

from argparse import Action as ArgparseAction
from argparse import _SubParsersAction
from contextlib import contextmanager
from contextvars import ContextVar
from types import MappingProxyType
from typing import NoReturn

from ._actions import filter_non_parsing_actions
from ._common import parsing_defaults, single_subcommand
from ._namespace import Namespace, NSKeyError, get_provenance, split_key, split_key_root
from ._type_checking import ActionsContainer, ArgumentParser
from ._util import merge_config

__all__ = ["ActionSubCommands"]


parse_kwargs: ContextVar = ContextVar("parse_kwargs", default=MappingProxyType({}))


def is_branch_key(parser, key: str) -> bool:
    root_key = split_key_root(key)[0]
    for action in filter_non_parsing_actions(parser._actions):
        if isinstance(action, ActionSubCommands) and root_key in action._name_parser_map:
            subparser = action._name_parser_map[root_key]
            return is_branch_key(subparser, split_key_root(key)[1])
        elif action.dest.startswith(key + "."):
            return True
    return False


def index_actions(parser: ArgumentParser | ActionsContainer) -> tuple[list[ArgparseAction], dict]:
    """Returns the subcommands actions of a parser, and for each key the actions that accept it, in parser order."""
    actions = filter_non_parsing_actions(parser._actions)
    key_actions: dict[str, list[ArgparseAction]] = {}
    for action in actions:
        option_keys = [o[2:] for o in action.option_strings if o.startswith("--")]
        for key in {action.dest, *option_keys, *getattr(action, "config_keys", ())}:
            key_actions.setdefault(key, []).append(action)
    return [a for a in actions if isinstance(a, ActionSubCommands)], key_actions


def find_action_and_subcommand(
    parser: ArgumentParser | ActionsContainer,
    dest: str,
    exclude: type[ArgparseAction] | tuple[type[ArgparseAction], ...] | None = None,
    indexes: dict | None = None,
) -> tuple[ArgparseAction | None, str | None]:
    """Finds an action in a parser given its destination key.

    For many lookups, give in all calls the same ``indexes``, initially an empty dict, so that the actions of each
    parser are only scanned once. It is not updated if actions change, so don't keep it after the lookups.
    """
    if indexes is None:
        actions = subcommands_actions = filter_non_parsing_actions(parser._actions)
    else:
        if parser not in indexes:
            indexes[parser] = index_actions(parser)
        subcommands_actions, key_actions = indexes[parser]
        actions = key_actions.get(dest, [])
    if exclude is not None:
        actions = [a for a in actions if not isinstance(a, exclude)]
        subcommands_actions = [a for a in subcommands_actions if not isinstance(a, exclude)]

    # Subcommand names should take precedence over option-string fallback
    # (e.g. subcommand "info" vs option "--info").
    for action in subcommands_actions:
        if not isinstance(action, ActionSubCommands):
            continue
        if dest in action._name_parser_map:
            return action, None
        root_dest = split_key_root(dest)[0]
        if root_dest in action._name_parser_map:
            subcommand, subdest = split_key_root(dest)
            subparser = action._name_parser_map[subcommand]
            subaction, subsubcommand = find_action_and_subcommand(subparser, subdest, exclude=exclude, indexes=indexes)
            if subsubcommand is not None:
                subcommand += "." + subsubcommand
            return subaction, subcommand

    fallback_action = None
    for action in actions:
        if action.dest == dest or f"--{dest}" in action.option_strings or dest in getattr(action, "config_keys", ()):
            from ._actions import ActionFail, _ActionConfigLoad

            if isinstance(action, (_ActionConfigLoad, ActionFail)):
                fallback_action = action
            else:
                return action, None
    return fallback_action, None


def find_action(
    parser: ArgumentParser | ActionsContainer,
    dest: str,
    exclude: type[ArgparseAction] | tuple[type[ArgparseAction], ...] | None = None,
) -> ArgparseAction | None:
    return find_action_and_subcommand(parser, dest, exclude=exclude)[0]


def find_parent_action_and_subcommand(
    parser: ArgumentParser,
    key: str,
    exclude: type[ArgparseAction] | tuple[type[ArgparseAction], ...] | None = None,
) -> tuple[ArgparseAction | None, str | None]:
    action, subcommand = find_action_and_subcommand(parser, key, exclude=exclude)
    if action is None and "." in key:
        parts = split_key(key)
        for n in reversed(range(len(parts) - 1)):
            action, subcommand = find_action_and_subcommand(parser, ".".join(parts[: n + 1]), exclude=exclude)
            if action is not None:
                break
    return action, subcommand


def find_parent_action(
    parser: ArgumentParser,
    key: str,
    exclude: type[ArgparseAction] | tuple[type[ArgparseAction], ...] | None = None,
) -> ArgparseAction | None:
    return find_parent_action_and_subcommand(parser, key, exclude=exclude)[0]


class ActionSubCommands(_SubParsersAction):
    """Extension of ``argparse._SubParsersAction`` for jsonargparse subcommands."""

    parent_parser: ArgumentParser
    env_prefix: str

    def add_parser(self, *args, **kwargs) -> NoReturn:
        """Raises ``NotImplementedError`` since jsonargparse uses ``add_subcommand``."""
        raise NotImplementedError("In jsonargparse subcommands are added using the add_subcommand method.")

    def add_subcommand(self, name: str, parser: ArgumentParser, **kwargs) -> ArgumentParser:
        """Adds a parser as a subcommand parser.

        Unlike argparse's ``add_parser``, the parser is created beforehand and
        given as argument. Settings like ``parser_mode``, ``default_env`` and
        ``logger`` are taken from the parent parser.

        Args:
            name: The name for the subcommand.
            parser: The parser to use for the subcommand.
            **kwargs: ``aliases`` and ``help`` of the subcommand.

        Returns:
            The given parser.

        Raises:
            ValueError: If the parser has subcommands, or the name is the same as the subcommands dest.
        """
        if parser._subparsers is not None:
            raise ValueError("Multiple levels of subcommands must be added in level order.")
        if self.dest == name:
            raise ValueError(f"A subcommand name can't be the same as the subcommands dest: '{name}'.")

        parser.prog = f"{self._prog_prefix} [options] {name}"
        parser.env_prefix = f"{self.env_prefix}{name}_"
        parser.default_env = self.parent_parser.default_env
        parser.parent_parser = self.parent_parser  # type: ignore[attr-defined]
        parser.parser_mode = self.parent_parser.parser_mode
        parser.exit_on_error = self.parent_parser.exit_on_error
        parser.formatter_class = self.parent_parser.formatter_class
        parser.logger = self.parent_parser.logger
        parser.allow_abbrev = self.parent_parser._allow_abbrev
        for attr in ("suggest_on_error", "color"):  # added in python 3.14
            if hasattr(self.parent_parser, attr):
                setattr(parser, attr, getattr(self.parent_parser, attr))
        parser.subcommand = name  # type: ignore[attr-defined]

        # create a pseudo-action to hold the choice help
        aliases = kwargs.pop("aliases", ())
        help_arg = None
        if "help" in kwargs:
            help_arg = kwargs.pop("help")
        choice_action = self._ChoicesPseudoAction(name, aliases, help_arg)
        self._choices_actions.append(choice_action)

        # add the parser to the name-parser map
        self._name_parser_map[name] = parser
        for alias in aliases:
            self._name_parser_map[alias] = parser

        return parser

    def __call__(self, parser, namespace, values, option_string=None):
        """Adds subcommand dest and parses subcommand arguments."""
        subcommand = values[0]
        arg_strings = values[1:]
        subparser = self._name_parser_map.get(subcommand)
        if subparser is not None:
            subcommand = subparser.subcommand  # replace alias with name

        # set the parser name
        namespace[self.dest] = subcommand

        # parse arguments
        if subparser is not None:
            subnamespace = namespace.get(subcommand).clone() if subcommand in namespace else None
            kwargs = dict(_skip_validation=True, _namespace_as_config=True, **parse_kwargs.get())
            namespace[subcommand] = subparser.parse_args(arg_strings, namespace=subnamespace, **kwargs)


@contextmanager
def parse_kwargs_context(kwargs):
    token = parse_kwargs.set(kwargs)
    try:
        yield
    finally:
        parse_kwargs.reset(token)


def expected_subcommand_message(action: ArgparseAction, dest: str) -> str:
    """Start of an error message for a missing or invalid subcommand, which says the available ones."""
    available = list(action._name_parser_map)  # type: ignore[attr-defined]
    candidates = ",".join(available[:5]) + (", ..." if len(available) > 5 else "")
    return f'expected "{dest}" to be one of {{{candidates}}}'


def get_subcommands(
    parser: ArgumentParser,
    cfg: Namespace,
    prefix: str = "",
    fail_no_subcommand: bool = True,
) -> tuple[list[str] | None, list[ArgumentParser] | None]:
    """Returns subcommand names and corresponding subparsers."""
    if parser._subcommands_action is None:
        return None, None
    action = parser._subcommands_action

    require_single = single_subcommand.get() and not parsing_defaults.get()

    # Replace alias settings keys with subcommand names
    for key, subparser in action._name_parser_map.items():
        name = subparser.subcommand
        if key != name and isinstance(cfg.get(prefix + key), Namespace):
            if isinstance(cfg.get(prefix + name), Namespace):
                raise ValueError(
                    f"Subcommand '{name}' settings given more than once, as '{prefix + name}' and "
                    f"alias '{prefix + key}'. Only one of the subcommand name or its aliases is accepted."
                )
            cfg[prefix + name] = cfg.pop(prefix + key)

    # Get subcommand settings keys
    subcommand_keys = [k for k in action.choices if isinstance(cfg.get(prefix + k), Namespace)]

    # Get subcommand
    subcommand = None
    dest = prefix + action.dest
    if dest in cfg and cfg.get(dest) is not None:
        subcommand = cfg[dest]
        if parsing_defaults.get():
            raise NSKeyError(f"A specific subcommand can't be provided in defaults, got '{subcommand}'")
        if subcommand not in action._name_parser_map:
            if not fail_no_subcommand:  # e.g. an environment variable, which a command line argument can override
                return None, None
            ex = NSKeyError(f"{expected_subcommand_message(action, dest)}, but got {subcommand!r}.")
            source = get_provenance(cfg).get(dest)
            if source is not None:
                ex.value_source = source  # type: ignore[attr-defined]
            raise ex
        cfg[dest] = subcommand = action._name_parser_map[subcommand].subcommand
    elif len(subcommand_keys) > 0 and (fail_no_subcommand or require_single):
        cfg[dest] = subcommand = subcommand_keys[0]
        if len(subcommand_keys) > 1:
            raise ValueError(
                f"Multiple subcommand settings ({', '.join(subcommand_keys)}) without providing an "
                f"explicit '{dest}' key."
            )

    # Remove extra subcommand settings
    if subcommand and len(subcommand_keys) > 1:
        for key in [k for k in subcommand_keys if k != subcommand]:
            del cfg[prefix + key]

    if subcommand:
        subcommand_keys = [subcommand]

    if fail_no_subcommand:
        if subcommand is None and not (fail_no_subcommand and action.required):
            return None, None
        if action.required and subcommand is None:
            raise NSKeyError(f"{expected_subcommand_message(action, dest)}, but it was not provided.")

    return subcommand_keys, [action._name_parser_map.get(s) for s in subcommand_keys]  # type: ignore[misc]


def get_subcommand(
    parser: ArgumentParser,
    cfg: Namespace,
    prefix: str = "",
    fail_no_subcommand: bool = True,
) -> tuple[str | None, ArgumentParser | None]:
    """Returns a single subcommand name and corresponding subparser."""
    subcommands, subparsers = get_subcommands(
        parser,
        cfg,
        prefix=prefix,
        fail_no_subcommand=fail_no_subcommand,
    )
    return subcommands[0] if subcommands else None, subparsers[0] if subparsers else None


def handle_subcommands(
    parser: ArgumentParser,
    cfg: Namespace,
    env: bool | None,
    defaults: bool,
    prefix: str = "",
    fail_no_subcommand: bool = True,
) -> None:
    """Takes care of parsing subcommand values."""

    subcommands, subparsers = get_subcommands(parser, cfg, prefix=prefix, fail_no_subcommand=fail_no_subcommand)
    if not subcommands or not subparsers:
        return

    for subcommand, subparser in zip(subcommands, subparsers):
        # Merge environment variable values and default values
        subnamespace = None
        key = prefix + subcommand
        if env:
            # nested_parse so that the values keep the same internal representation as the ones
            # already in cfg, otherwise merging the two gives a value that is neither
            subnamespace = subparser.parse_env(defaults=defaults, _skip_validation=True, _nested_parse=True)
        elif defaults:
            subnamespace = subparser.get_defaults(skip_validation=True)

        # Update all subcommand settings
        if subnamespace is not None:
            cfg[key] = merge_config(subparser, cfg.get(key, Namespace()), subnamespace)

        # Handle inner subcommands
        if subparser._subparsers is not None:
            handle_subcommands(subparser, cfg, env, defaults, key + ".", fail_no_subcommand=fail_no_subcommand)
