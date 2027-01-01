"""Simple creation of command line interfaces."""

import inspect
from collections.abc import Callable
from typing import Any

from ._actions import ActionConfigFile, _ActionPrintConfig, remove_actions
from ._common import parser_context
from ._core import ArgumentParser
from ._instantiation import (
    InstantiatorsType,
    bind_call,
    get_call_arguments,
    get_class_instantiator,
    validate_instantiators,
)
from ._namespace import Namespace, dict_to_namespace
from ._optionals import get_component_docstring
from ._signatures import FailUntyped
from ._util import capture_parser, default_config_option_help

__all__ = ["auto_cli", "auto_parser"]


ComponentType = Callable | type
DictComponentsType = dict[str, "ComponentType | DictComponentsType"]
ComponentsType = ComponentType | list[ComponentType] | DictComponentsType | None


def auto_cli(
    components: ComponentsType,
    args: list[str] | None = None,
    config_help: str = default_config_option_help,
    set_defaults: dict[str, Any] | None = None,
    as_positional: bool = True,
    return_instance: bool = False,
    fail_untyped: FailUntyped = True,
    parser_class: type[ArgumentParser] = ArgumentParser,
    *,
    docstring_description: Callable[[Any], str | None] | None = None,
    instantiators: InstantiatorsType | None = None,
    **kwargs,
):
    """Simple creation of command line interfaces.

    Previously named ``jsonargparse.CLI``.

    Creates an argument parser from one or more functions/classes, parses
    arguments and runs the function or class method selected by them.

    Inspired by `Fire <https://pypi.org/project/fire/>`__, though with
    fundamental differences: arguments are derived from type hints and
    validated against them, instead of being guessed from the given values; and
    return values are not printed, they are given back to the caller.

    Args:
        components: One or more functions/classes to include in the command line interface, a dict for
            subcommands with custom names, possibly nested.
        args: List of arguments to parse or ``None`` to use ``sys.argv``.
        config_help: Help of the ``--config`` option.
        set_defaults: Dictionary of values to override components defaults.
        as_positional: Whether to add required parameters as positional arguments.
        return_instance: Whether class components should be instantiated directly and returned,
            i.e. without exposing class methods as subcommands.
        fail_untyped: Whether to raise an exception for parameters that don't have a type:
            True for the required ones, "all" for all of them, False for none.
        parser_class: The :class:`ArgumentParser` subclass to use.
        docstring_description: Function receiving a parsed docstring_parser.Docstring and returning
            the component help description. Defaults to the short description. To include details, use
            lambda doc: doc.description. Subcommand listings use the short description.
        instantiators: Custom instantiators, see :meth:`.ArgumentParser.instantiate`.
        **kwargs: Used to instantiate :class:`.ArgumentParser`.

    Returns:
        The value returned by the executed function or class method.

    Raises:
        ValueError: If ``components`` is empty or includes something that is not a class or function.
    """
    if isinstance(components, list) and len(components) == 1:
        components = components[0]

    elif not components:
        raise ValueError("components parameter expected to be non-empty")

    if isinstance(components, list):
        unexpected = [c for c in components if not (inspect.isclass(c) or callable(c))]
    elif isinstance(components, dict):
        ns = dict_to_namespace(components)
        unexpected = [c for k, c in ns.items() if not k.endswith("._help") and not (inspect.isclass(c) or callable(c))]
    else:
        unexpected = [c for c in [components] if not (inspect.isclass(c) or callable(c))]
    if unexpected:
        raise ValueError(f"Unexpected components, not class or function: {unexpected}")

    # given by context, since a parser_class could override instantiate without the instantiators parameter
    scoped = None if instantiators is None else validate_instantiators(instantiators)
    parser = parser_class(**kwargs)
    if isinstance(components, (list, dict)) or not has_parameter(components, "config"):
        parser.add_argument("--config", action=ActionConfigFile, help=config_help)

    if not isinstance(components, (list, dict)):
        _add_component_to_parser(
            components, parser, as_positional, return_instance, fail_untyped, config_help, docstring_description
        )
        if set_defaults is not None:
            parser.set_defaults(set_defaults)
        cfg = parser.parse_args(args)
        with parser_context(scoped_class_instantiators=scoped):
            init = parser.instantiate(cfg)
        return _run_component(components, init, parser, scoped)

    elif isinstance(components, list):
        components = {c.__name__: c for c in components}

    _add_subcommands(
        components, parser, config_help, as_positional, return_instance, fail_untyped, docstring_description
    )

    if set_defaults is not None:
        parser.set_defaults(set_defaults)
    cfg = parser.parse_args(args)
    with parser_context(scoped_class_instantiators=scoped):
        init = parser.instantiate(cfg)
    components_ns = dict_to_namespace(components)
    subcommand = init.get("subcommand")
    while isinstance(init.get(subcommand), Namespace) and isinstance(init[subcommand].get("subcommand"), str):
        subsubcommand = subcommand + "." + init[subcommand].get("subcommand")
        if subsubcommand in components_ns:
            subcommand = subsubcommand
        else:
            break
    component = components_ns[subcommand]
    for name in subcommand.split("."):
        parser = parser._subcommands_action._name_parser_map[name]  # type: ignore[union-attr]
    return _run_component(component, init.get(subcommand), parser, scoped)


CLI = auto_cli


def auto_parser(*args, **kwargs) -> ArgumentParser:
    """Same as :func:`.auto_cli`, but returns the parser without parsing arguments or running.

    This is a shorthand for ``capture_parser(lambda: auto_cli(*args, **kwargs))``.
    """
    return capture_parser(lambda: auto_cli(*args, **kwargs))


def get_help_strings(component, logger, docstring_description):
    if isinstance(component, dict):
        help_str = component.get("_help")
        return help_str, help_str
    doc = get_component_docstring(component, logger=logger)
    summary = (doc and doc.short_description) or str(component)
    description = docstring_description(doc) if doc and docstring_description else None
    return summary, description or summary


def _add_subcommands(
    components,
    parser: ArgumentParser,
    config_help: str,
    as_positional: bool,
    return_instance: bool,
    fail_untyped: FailUntyped,
    docstring_description: Callable[[Any], str | None] | None,
) -> None:
    subcommands = parser.add_subcommands(required=True)
    for name, component in components.items():
        if name == "_help":
            continue
        summary, description = get_help_strings(component, parser.logger, docstring_description)
        subparser = type(parser)(description=description)
        if isinstance(component, dict) or not has_parameter(component, "config"):
            subparser.add_argument("--config", action=ActionConfigFile, help=config_help)
        subcommands.add_subcommand(name, subparser, help=summary)
        if isinstance(component, dict):
            _add_subcommands(
                component, subparser, config_help, as_positional, return_instance, fail_untyped, docstring_description
            )
        else:
            added_args = _add_component_to_parser(
                component, subparser, as_positional, return_instance, fail_untyped, config_help, docstring_description
            )
            if not added_args:
                remove_actions(subparser, (ActionConfigFile, _ActionPrintConfig))


def has_parameter(component, name) -> bool:
    return name in inspect.signature(component).parameters


def _add_component_to_parser(
    component,
    parser: ArgumentParser,
    as_positional: bool,
    return_instance: bool,
    fail_untyped: FailUntyped,
    config_help: str,
    docstring_description: Callable[[Any], str | None] | None,
):
    kwargs: dict = {"as_positional": as_positional, "fail_untyped": fail_untyped, "sub_configs": True}
    if inspect.isclass(component):
        class_methods = [
            k for k, v in inspect.getmembers(component) if (callable(v) or isinstance(v, property)) and k[0] != "_"
        ]
        if return_instance or not class_methods:
            added_args = parser.add_class_arguments(component, as_group=False, **kwargs)
            if not parser.description:
                _, parser.description = get_help_strings(component, parser.logger, docstring_description)
            return added_args
        if docstring_description and not parser.description:
            _, parser.description = get_help_strings(component, parser.logger, docstring_description)
        added_args = parser.add_class_arguments(component, **kwargs)
        subcommands = parser.add_subcommands(required=True)
        for method in class_methods:
            method_object = getattr(component, method)
            summary, description = get_help_strings(method_object, parser.logger, docstring_description)
            subparser = type(parser)(description=description)
            if not isinstance(method_object, property):
                if not has_parameter(method_object, "config"):
                    subparser.add_argument("--config", action=ActionConfigFile, help=config_help)
                added_subargs = subparser.add_method_arguments(component, method, as_group=False, **kwargs)
                added_args += [f"{method}.{a}" for a in added_subargs]
                if not added_subargs:
                    remove_actions(subparser, (ActionConfigFile, _ActionPrintConfig))
            subcommands.add_subcommand(method, subparser, help=summary)
    else:
        added_args = parser.add_function_arguments(component, as_group=False, **kwargs)
        if not parser.description:
            _, parser.description = get_help_strings(component, parser.logger, docstring_description)
    return added_args


def _get_call_values(cfg: Namespace) -> dict:
    return dict(cfg.items(branches=True, nested=False))


def _class_instantiator(component, scoped: tuple | None):
    with parser_context(scoped_class_instantiators=scoped):
        return get_class_instantiator(component)


def _run_component(component, cfg, parser, scoped: tuple | None):
    cfg.pop("config", None)
    subcommand = cfg.pop("subcommand")
    if inspect.isclass(component) and subcommand:
        subcommand_cfg = cfg.pop(subcommand, {})
        subcommand_cfg.pop("config", None)
        instantiator = _class_instantiator(component, scoped)
        component_obj = bind_call(instantiator, parser._call_layouts[None], _get_call_values(cfg))()
        if isinstance(getattr(component, subcommand), property):
            return getattr(component_obj, subcommand)
        component = getattr(component_obj, subcommand)
        parser = parser._subcommands_action._name_parser_map[subcommand]
        cfg = subcommand_cfg
    args, kwargs = get_call_arguments(parser._call_layouts[None], _get_call_values(cfg), component)
    if inspect.iscoroutinefunction(component):
        return __import__("asyncio").run(component(*args, **kwargs))
    if inspect.isclass(component):
        return _class_instantiator(component, scoped)(*args, **kwargs)
    return component(*args, **kwargs)
