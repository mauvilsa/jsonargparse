"""Methods to add arguments based on class/method/function signatures."""

import dataclasses
import inspect
import re
from argparse import SUPPRESS, ArgumentParser
from collections.abc import Callable
from operator import methodcaller
from typing import Any, Literal, Optional, Union

from ._actions import _ActionConfigLoad
from ._common import (
    LoggerProperty,
    Unset,
    get_generic_origin,
    get_unaliased_type,
    is_final_class,
    is_subclass,
    is_subclasses_disabled,
)
from ._instantiation import (
    CallLayout,
    bind_call,
    get_call_arguments,
    get_call_layout,
    get_class_instantiator,
)
from ._namespace import Namespace, get_value_and_parent
from ._optionals import (
    get_doc_short_description,
    get_pydantic_extra_fields,
    is_attrs_class,
    is_pydantic_model,
)
from ._parameter_resolvers import (
    ParamData,
    get_accepted_kwargs,
    get_init_field_names,
    get_parameter_origins,
    get_signature_parameters,
    remove_unresolved_kwargs,
)
from ._required import set_required
from ._typehints import (
    ActionTypeHint,
    Untyped,
    callable_instances,
    get_subclass_names,
    is_optional,
    is_subclass_container_typehint,
    not_required_types,
    replace_type_vars,
    replace_unvalidatable_typehints,
    sequence_origin_types,
    sort_unions_in_typehint,
    strip_required_typehint,
    type_to_str,
    unset_not_supported_message,
)
from ._util import (
    NoneType,
    get_import_path,
    get_module_var_path,
    get_private_kwargs,
    get_typehint_origin,
    iter_to_set_str,
    object_path_serializer,
    resolved_import_paths,
)
from .typing import _LazyInitBaseClass, register_pydantic_types

kinds = inspect._ParameterKind
inspect_empty = inspect._empty

FailUntyped = Union[bool, Literal["all"]]
fail_untyped_values: tuple = (True, False, "all")


def validate_fail_untyped(fail_untyped) -> None:
    if not any(fail_untyped is value for value in fail_untyped_values):
        raise ValueError(f"Expected 'fail_untyped' to be True, False or 'all', got: {fail_untyped!r}")


class SignatureArguments(LoggerProperty):
    """Methods to add arguments based on signatures to an :class:`ArgumentParser` instance."""

    # Names of the keyword arguments that a signature accepts, keyed by its nested_key. True means
    # that keyword arguments other than the resolved ones are also accepted, i.e. the signature has
    # a **kwargs that the parameter resolvers were unable to resolve.
    _accepted_kwargs: dict[str | None, set[str] | Literal[True]]
    # How the values of the parameters of a signature are given in a call, keyed by its nested_key.
    _call_layouts: dict[str | None, CallLayout]

    def add_class_arguments(
        self,
        class_type: type,
        nested_key: str | None = None,
        as_group: bool = True,
        as_positional: bool = False,
        default: dict | Namespace | type | None = None,
        skip: set[str | int] | None = None,
        instantiate: bool = True,
        fail_untyped: FailUntyped = True,
        sub_configs: bool = False,
        **kwargs,
    ) -> list[str]:
        """Adds arguments from a class based on its type hints and docstrings.

        Args:
            class_type: Class from which to add arguments.
            nested_key: Key for nested namespace.
            as_group: Whether arguments should be added to a new argument group.
            as_positional: Whether to add required parameters as positional arguments.
            default: Default value used to override parameter defaults.
            skip: Names of parameters or number of positionals that should be skipped.
            instantiate: Whether the class group should be instantiated by
                :meth:`instantiate <.ArgumentParser.instantiate>`.
            fail_untyped: Whether to raise an exception for parameters that don't have a type:
                True for the required ones, "all" for all of them, False for none.
            sub_configs: Whether parameters with a class type (also within containers or as a callable
                return) can be given as a path to a config file that holds them.

        Returns:
            The list of arguments added.

        Raises:
            ValueError: When not given a class or given an invalid default.
            ValueError: When a parameter can't be added, e.g. it has no type and ``fail_untyped`` requires one.
        """
        unaliased_class_type = get_unaliased_type(class_type)
        if not inspect.isclass(get_generic_origin(unaliased_class_type)):
            raise ValueError(f"Expected 'class_type' parameter to be a class type, got: {class_type}")
        if not (
            isinstance(default, (NoneType, dict, Namespace))
            or (isinstance(default, _LazyInitBaseClass) and isinstance(default, unaliased_class_type))
            or (
                not is_final_class(default.__class__)
                and is_subclasses_disabled(default.__class__)
                and isinstance(default, unaliased_class_type)
            )
        ):
            raise ValueError(
                f"Expected 'default' to be dict, Namespace, lazy instance or dataclass-like, got: {default}"
            )
        linked_targets, help_, _ = get_private_kwargs(
            kwargs,
            linked_targets=None,
            help=None,
            required=None,  # Ignored because provided when adding signatures, remove with dataclass inheritance support
        )

        added_args = self._add_signature_arguments(
            class_type,
            None,
            nested_key,
            as_group,
            as_positional,
            skip,
            fail_untyped,
            sub_configs=sub_configs,
            instantiate=instantiate,
            linked_targets=linked_targets,
            help=help_,
        )

        if default:
            skip = skip or set()
            prefix = nested_key + "." if nested_key else ""
            defaults = default
            extras: dict = {}
            if isinstance(default, _LazyInitBaseClass):
                defaults = default.lazy_get_init_args().as_dict()
            elif is_convertible_to_dict(default.__class__):
                defaults = convert_to_dict(default)
                extras = get_pydantic_extra_fields(default)
                args = {k[len(prefix) :] for k in added_args}
                skip_not_added = [k for k in defaults if k not in args]
                if skip_not_added:
                    skip.update(skip_not_added)  # skip init=False and pydantic extra fields
            if defaults:
                defaults = {prefix + k: v for k, v in defaults.items() if k not in skip}  # type: ignore[union-attr]
                self.set_defaults(**defaults)  # type: ignore[attr-defined]
            if extras:
                set_group_extra_defaults(self, nested_key, extras)

        return added_args

    def add_method_arguments(
        self,
        class_type: type,
        method_name: str,
        nested_key: str | None = None,
        as_group: bool = True,
        as_positional: bool = False,
        skip: set[str | int] | None = None,
        instantiate: bool = True,
        fail_untyped: FailUntyped = True,
        sub_configs: bool = False,
    ) -> list[str]:
        """Adds arguments from a method based on its type hints and docstrings.

        Args:
            class_type: Class which includes the method.
            method_name: Name of the method for which to add arguments.
            nested_key: Key for nested namespace.
            as_group: Whether arguments should be added to a new argument group.
            as_positional: Whether to add required parameters as positional arguments.
            skip: Names of parameters or number of positionals that should be skipped.
            instantiate: Whether :meth:`instantiate <.ArgumentParser.instantiate>` should replace
                the group by a callable with the arguments bound: for a static or class method a
                :func:`functools.partial`, and for other methods an :func:`operator.methodcaller`
                which is called with the instance.
            fail_untyped: Whether to raise an exception for parameters that don't have a type:
                True for the required ones, "all" for all of them, False for none.
            sub_configs: Whether parameters with a class type (also within containers or as a callable
                return) can be given as a path to a config file that holds them.

        Returns:
            The list of arguments added.

        Raises:
            ValueError: When not given a class or the name of a method of the class.
            ValueError: When a parameter can't be added, e.g. it has no type and ``fail_untyped`` requires one.
        """
        unaliased_type = get_unaliased_type(class_type)
        if not inspect.isclass(get_generic_origin(unaliased_type)):
            raise ValueError('Expected "class_type" argument to be a class object.')
        if not hasattr(unaliased_type, method_name) or not callable(getattr(unaliased_type, method_name)):
            raise ValueError('Expected "method_name" argument to be a callable member of the class.')

        call_target: Callable | str = method_name
        attr = inspect.getattr_static(get_generic_origin(unaliased_type), method_name)
        if isinstance(attr, (staticmethod, classmethod)):
            call_target = getattr(unaliased_type, method_name)
        elif instantiate and nested_key is not None and any(isinstance(s, int) for s in skip or []):
            raise ValueError(
                "Skipping positionals of a method that is called with an instance is not supported when the group "
                "is instantiated. Use instantiate=False."
            )

        return self._add_signature_arguments(
            class_type,
            method_name,
            nested_key,
            as_group,
            as_positional,
            skip,
            fail_untyped,
            sub_configs=sub_configs,
            instantiate=instantiate,
            call_target=call_target,
        )

    def add_function_arguments(
        self,
        function: Callable,
        nested_key: str | None = None,
        as_group: bool = True,
        as_positional: bool = False,
        skip: set[str | int] | None = None,
        instantiate: bool = True,
        fail_untyped: FailUntyped = True,
        sub_configs: bool = False,
    ) -> list[str]:
        """Adds arguments from a function based on its type hints and docstrings.

        Args:
            function: Function from which to add arguments.
            nested_key: Key for nested namespace.
            as_group: Whether arguments should be added to a new argument group.
            as_positional: Whether to add required parameters as positional arguments.
            skip: Names of parameters or number of positionals that should be skipped.
            instantiate: Whether :meth:`instantiate <.ArgumentParser.instantiate>` should replace
                the group by a :func:`functools.partial` of the function with the arguments bound.
            fail_untyped: Whether to raise an exception for parameters that don't have a type:
                True for the required ones, "all" for all of them, False for none.
            sub_configs: Whether parameters with a class type (also within containers or as a callable
                return) can be given as a path to a config file that holds them.

        Returns:
            The list of arguments added.

        Raises:
            ValueError: When not given a callable.
            ValueError: When a parameter can't be added, e.g. it has no type and ``fail_untyped`` requires one.
        """
        if not callable(function):
            raise ValueError('Expected "function" argument to be a callable object.')

        call_target = function
        method_name = None
        if hasattr(function, "__class__") and callable_instances(function.__class__):
            function = function.__class__
            method_name = "__call__"

        return self._add_signature_arguments(
            function,
            method_name,
            nested_key,
            as_group,
            as_positional,
            skip,
            fail_untyped,
            sub_configs=sub_configs,
            instantiate=instantiate,
            call_target=call_target,
        )

    def _add_signature_arguments(
        self,
        function_or_class,
        method_name,
        nested_key: str | None,
        as_group: bool = True,
        as_positional: bool = False,
        skip: set[str | int] | None = None,
        fail_untyped: FailUntyped = True,
        sub_configs: bool = False,
        instantiate: bool = True,
        linked_targets: set[str] | None = None,
        help: str | None = None,
        call_target: Callable | str | None = None,
    ) -> list[str]:
        """Adds arguments from parameters of objects based on signatures and docstrings.

        Args:
            function_or_class: Object from which to add arguments.
            method_name: Class method from which to add arguments.
            nested_key: Key for nested namespace.
            as_group: Whether arguments should be added to a new argument group.
            as_positional: Whether to add required parameters as positional arguments.
            skip: Names of parameters or number of positionals that should be skipped.
            fail_untyped: Whether to raise an exception for parameters that don't have a type:
                True for the required ones, "all" for all of them, False for none.
            sub_configs: Whether parameters with a class type (also within containers or as a callable
                return) can be given as a path to a config file that holds them.
            instantiate: Whether the group should be instantiated.
            call_target: For a function or method, what the group is bound to on instantiation,
                a callable or the name of a method to call on an instance.

        Returns:
            The list of arguments added.

        Raises:
            ValueError: When there are parameters without a type that fail_untyped requires to have one.
        """
        validate_fail_untyped(fail_untyped)
        params = get_signature_parameters(
            function_or_class,
            method_name,
            logger=self.logger,
            include_var_keyword=True,
            include_var_positional=True,
        )
        parser = self.parser if hasattr(self, "parser") else self
        parser._accepted_kwargs[nested_key] = get_accepted_kwargs(params)
        params = remove_unresolved_kwargs(params)

        skip_positionals = [s for s in (skip or []) if isinstance(s, int) and s != 0]
        if skip_positionals:
            if len(skip_positionals) > 1 or any(p <= 0 for p in skip_positionals):
                raise ValueError(f"Unexpected number of positionals to skip: {skip_positionals}")
            names = {p.name for p in params[: skip_positionals[0]]}
            params = params[skip_positionals[0] :]
            self.logger.debug(
                f"Skipping parameters {names} because {skip_positionals[0]} positionals requested to be skipped."
            )
        call_layout = get_call_layout(params, open_positionals=skip_positionals[0] if skip_positionals else 0)
        parser._call_layouts[nested_key] = call_layout

        prefix = "--" + (nested_key + "." if nested_key else "")
        for param in params:
            if skip and param.name in skip:
                continue
            if prefix + param.name in self._option_string_actions:  # type: ignore[attr-defined]
                raise ValueError(
                    f"Unable to add parameter '{param.name}' from {function_or_class} because "
                    f"argument '{prefix + param.name}' already exists."
                )

        ## Create group if requested ##
        if help is not None:
            doc_group = help
        else:
            doc_group = get_doc_short_description(function_or_class, method_name, logger=self.logger)
        component = getattr(function_or_class, method_name) if method_name else function_or_class
        container = self._create_group_if_requested(
            component,
            nested_key,
            as_group,
            doc_group,
            config_load=len(params) > 0,
            instantiate=instantiate,
            call_layout=call_layout,
            call_target=call_target,
        )

        ## Add parameter arguments ##
        added_args: list[str] = []
        for param in params:
            self._add_signature_parameter(
                container,
                nested_key,
                param,
                added_args,
                skip={s for s in (skip or []) if isinstance(s, str)},
                fail_untyped=fail_untyped,
                sub_configs=sub_configs,
                linked_targets=linked_targets,
                as_positional=as_positional,
            )

        return added_args

    def _add_signature_parameter(
        self,
        container,
        nested_key: str | None,
        param,
        added_args: list[str],
        skip: set[str] | None = None,
        fail_untyped: FailUntyped = True,
        as_positional: bool = False,
        sub_configs: bool = False,
        instantiate: bool = True,
        linked_targets: set[str] | None = None,
        default: Any = inspect_empty,
        **kwargs,
    ):
        name = param.name
        kind = param.kind
        annotation = param.annotation
        untyped = annotation == inspect_empty
        src = get_parameter_origins(param.component, param.parent)
        skip_message = f'Skipping parameter "{name}" from "{src}" because of: '
        # Before anything is done with the annotation, so that a type that jsonargparse
        # is unable to handle can be worked around by skipping the parameter.
        if skip and name in skip:
            self.logger.debug(skip_message + "Parameter requested to be skipped.")
            return
        unvalidated: list = []
        try:
            annotation = replace_type_vars(annotation)  # before the check of what can be validated
            register_pydantic_types(annotation)
            unvalidatable_replaced = replace_unvalidatable_typehints(annotation, unvalidated)
        except Exception as ex:
            raise ValueError(f'Unable to add parameter "{name}" from "{src}": {ex}') from ex
        if unvalidated:
            reasons = " ".join(f"{u.name}: {u.reason}." for u in unvalidated)
            self.logger.debug(
                f'Parameter "{name}" from "{src}" has a type that can\'t be fully validated: '
                f"{annotation}. {reasons} These parts are shown in the help as Unvalidated<...> "
                "and accept any value without validation."
            )
            annotation = unvalidatable_replaced
        if default == inspect_empty:
            default = param.default
            check_unset_default(default, name, src)
            remember_sentinel_import_path(default, annotation, param.component)
            if default == inspect_empty and get_typehint_origin(annotation) in not_required_types:
                default = SUPPRESS
                self.logger.debug(
                    f'Parameter "{name}" from "{src}" is NotRequired and does not have a default, '
                    "so it is not included in the parsed namespace unless given."
                )
        # Determine argument characteristics based on parameter kind and default value
        if kind == kinds.KEYWORD_ONLY:
            is_required = default == inspect_empty  # Required if no default
            is_non_positional = True  # Must use --flag style
        elif kind in {kinds.POSITIONAL_ONLY, kinds.POSITIONAL_OR_KEYWORD, None}:
            # None is for programmatically created parameters without kind
            is_required = default == inspect_empty  # Required if no default
            is_non_positional = False  # Can be positional
        elif kind == kinds.VAR_POSITIONAL:
            is_required = False  # Zero values are accepted
            is_non_positional = False  # Can be positional
            if default == inspect_empty:
                default = []
        else:
            raise RuntimeError(f"The code should never reach here: kind={kind}")  # pragma: no cover
        if annotation != inspect_empty:
            # Checked before linked_targets and fail_untyped adjust is_required, since the wrappers
            # are meant to agree with the requiredness that the signature itself defines.
            annotation = strip_required_typehint(annotation, is_required, f'parameter "{name}" from "{src}"')
        if is_required and annotation == inspect_empty and fail_untyped is False:
            annotation = Untyped
        is_required_link_target = False
        if is_required and linked_targets is not None and name in linked_targets:
            # a dataclass-like type is added as a group, which requires a default to expand
            default = None if is_subclasses_disabled(annotation) else SUPPRESS
            is_required = False
            is_required_link_target = True
            self.logger.debug(
                f'Parameter "{name}" from "{src}" is the target of a link, so it is not required '
                "and its value is not taken from the command line."
            )
        if not is_required and name[0] == "_":
            self.logger.debug(skip_message + "Name starts with '_' and the parameter is not required.")
            return
        if is_factory_class(default):
            default = param.parent.__dataclass_fields__[name].default_factory()
            check_unset_default(default, name, src)
        if annotation == inspect_empty:
            if fail_untyped == "all":
                raise ValueError(
                    "With fail_untyped='all', all parameters must have a supported type."
                    f" Parameter '{name}' from '{src}' does not specify a type."
                )
            if kind == kinds.VAR_POSITIONAL:
                annotation = Untyped
            elif not is_required:
                # The type of the default is attempted first, so that a value that it accepts is
                # converted as it would be for a parameter that has the type in its signature.
                annotation = Union[type(default), Untyped]
        is_positional = as_positional and not is_non_positional and (is_required or kind == kinds.VAR_POSITIONAL)
        if kind == kinds.VAR_POSITIONAL:
            if is_positional:
                kwargs["nargs"] = "*"  # the type is of each value
            else:
                annotation = list[annotation]  # type: ignore[valid-type]
        if "help" not in kwargs:
            kwargs["help"] = param.doc
        if not is_required:
            kwargs["default"] = default
            if default is None and not is_optional(annotation, object) and not is_required_link_target:
                annotation = Optional[annotation]
                if not untyped and param.default is None:
                    # only when the default in the signature is what makes the type optional, i.e.
                    # not when the caller gives the default, as add_subclass_arguments does
                    self.logger.debug(
                        f'Parameter "{name}" from "{src}" has None as default, so its type is '
                        f"changed to {type_to_str(sort_unions_in_typehint(annotation))}."
                    )
        elif not as_positional or is_non_positional:
            kwargs["required"] = True
        if untyped and annotation != inspect_empty:
            # only when the parameter got a type, otherwise fail_untyped raises further below
            self.logger.debug(
                f'Parameter "{name}" from "{src}" does not have a type annotation. Added as '
                f"{type_to_str(sort_unions_in_typehint(annotation))}, thus any value is accepted, "
                "without validation."
            )
        is_subclass_typehint = False
        nested_skip: set[str] = set()
        subclasses_disabled = is_subclasses_disabled(annotation)
        dest = (nested_key + "." if nested_key else "") + name
        args = [dest if is_positional else "--" + dest]
        if param.aliases and args[0].startswith("--"):
            args += self._get_alias_args(param, nested_key, container, subclasses_disabled, src)
        if param.origin:
            parser = container
            if not isinstance(container, ArgumentParser):
                parser = getattr(container, "parser")
            group_name = "; ".join(str(o) for o in param.origin)
            if group_name in parser.groups:
                container = parser.groups[group_name]
            else:
                container = parser.add_argument_group(
                    f"Conditional arguments [origins: {group_name}]",
                    name=group_name,
                )
        if annotation in {str, int, float, bool} or is_subclass(annotation, (str, int, float)) or subclasses_disabled:
            kwargs["type"] = annotation
        elif annotation != inspect_empty:
            # No need to handle unsupported types here, since replace_unvalidatable_typehints
            # already replaced them by a type that accepts any value without validation.
            is_subclass_typehint = ActionTypeHint.is_subclass_typehint(annotation, all_subtypes=False)
            is_return_subclass_typehint = ActionTypeHint.is_return_subclass_typehint(annotation)
            kwargs["type"] = annotation
            sub_add_kwargs: dict = {"fail_untyped": fail_untyped, "sub_configs": sub_configs}
            if is_subclass_typehint or is_return_subclass_typehint:
                prefix = f"{name}.init_args."
                nested_skip = {s[len(prefix) :] for s in skip or [] if s.startswith(prefix)}
                sub_add_kwargs["skip"] = nested_skip
            # also_closed since dataclass-like types accept a sub-config when not added as a group
            enable_path = sub_configs and (
                ActionTypeHint.is_subclass_typehint(annotation, all_subtypes=False, also_closed=True)
                or is_return_subclass_typehint
                or is_subclass_container_typehint(annotation, also_closed=True)
            )
            args = ActionTypeHint.prepare_add_argument(
                args=args,
                kwargs=kwargs,
                enable_path=enable_path,
                container=container,
                logger=self.logger,
                sub_add_kwargs=sub_add_kwargs,
            )
        if "type" in kwargs or "action" in kwargs:
            sub_add_kwargs = {
                "fail_untyped": fail_untyped,
                "sub_configs": sub_configs,
                "instantiate": instantiate,
            }
            if subclasses_disabled:
                kwargs.update(sub_add_kwargs)
            with ActionTypeHint.allow_default_instance_context():
                action = container.add_argument(*args, **kwargs)
            if action is not None:  # None when class without any parameters
                action.sub_add_kwargs = sub_add_kwargs
                if nested_skip:
                    action.sub_add_kwargs["skip"] = nested_skip
            added_args.append(dest)
        elif is_required and fail_untyped is True:
            raise ValueError(
                "With fail_untyped=True, all mandatory parameters must have a supported"
                f" type. Parameter '{name}' from '{src}' does not specify a type."
            )

    def _get_alias_args(self, param, nested_key, container, subclasses_disabled, src) -> list[str]:
        """Option strings for the aliases of a parameter, i.e. other names accepted for it."""
        skip_message = f'Skipping aliases of parameter "{param.name}" from "{src}" because of: '
        if subclasses_disabled:
            self.logger.debug(
                skip_message + "aliases are not supported for subclasses-disabled types added as a group of arguments."
            )
            return []
        prefix = f"--{nested_key}." if nested_key else "--"
        alias_args = []
        for alias in param.aliases:
            if f"{prefix}{alias}" in container._option_string_actions:
                self.logger.debug(skip_message + f"alias '{alias}' conflicts with an already added argument.")
            else:
                alias_args.append(f"{prefix}{alias}")
        return alias_args

    def add_subclass_arguments(
        self,
        baseclass: type | tuple[type, ...],
        nested_key: str,
        as_group: bool = True,
        skip: set[str] | None = None,
        instantiate: bool = True,
        required: bool = False,
        metavar: str = "CONFIG | CLASS_PATH_OR_NAME | .INIT_ARG_NAME VALUE",
        help: str = (
            'One or more arguments specifying "class_path" and "init_args" for any subclass of %(baseclass_name)s.'
        ),
        **kwargs,
    ):
        """Adds arguments to allow specifying any subclass of the given base class.

        The value is a dict with the import path of the class in ``class_path``
        and optionally its init arguments in ``init_args``. Since subclasses can
        have different init arguments, the help doesn't show them. Instead, a
        help argument is added that prints them for a given class path.

        Args:
            baseclass: Base class or classes to use to check subclasses.
            nested_key: Key for nested namespace.
            as_group: Whether arguments should be added to a new argument group.
            skip: Names of parameters that should be skipped.
            instantiate: Whether :meth:`instantiate <.ArgumentParser.instantiate>` should instantiate the class.
            required: Whether a value must be given.
            metavar: Variable string to show in the argument's help.
            help: Description of argument to show in the help, ``%(baseclass_name)s`` is replaced by the base
                class name.
            **kwargs: Additional parameters for :meth:`add_argument <.ArgumentParser.add_argument>`, e.g. ``default``.

        Raises:
            ValueError: When given an invalid base class.
        """
        if type(baseclass) is not tuple:
            baseclass = (baseclass,)
        assert isinstance(baseclass, tuple)
        if not baseclass or not all(ActionTypeHint.is_subclass_typehint(c, also_lists=True) for c in baseclass):
            raise ValueError(f"Expected 'baseclass' to be a subclass type or a tuple of subclass types: {baseclass}")

        doc_group = None
        if len(baseclass) == 1:
            doc_group = get_doc_short_description(baseclass[0], logger=self.logger)
        group = self._create_group_if_requested(
            baseclass,
            nested_key,
            as_group,
            doc_group,
            config_load=False,
            required=required,
            instantiate=False,
        )

        added_args: list[str] = []
        if skip is not None:
            skip = {f"{nested_key}.init_args." + s for s in skip}
        param = ParamData(name=nested_key, annotation=Union[baseclass], component=baseclass)
        str_baseclass = iter_to_set_str(get_subclass_names(param.annotation))
        kwargs.update(
            {
                "metavar": metavar,
                "help": (help % {"baseclass_name": str_baseclass}),
            }
        )
        if "default" not in kwargs:
            kwargs["default"] = None
        self._add_signature_parameter(
            group, None, param, added_args, skip, sub_configs=True, instantiate=instantiate, **kwargs
        )

    def _create_group_if_requested(
        self,
        obj,
        nested_key,
        as_group,
        doc_group,
        config_load=True,
        config_load_type=None,
        required=False,
        instantiate=True,
        call_layout=None,
        call_target=None,
    ):
        if required:
            if nested_key is None:
                raise ValueError("A nested_key is mandatory to make required.")
            set_required(self, nested_key)

        group = self
        if as_group:
            if doc_group is None:
                if isinstance(obj, tuple) and len(obj) == 1:
                    doc_group = str(obj[0])
                else:
                    doc_group = str(obj)
            name = obj.__name__ if nested_key is None else nested_key
            group = self.add_argument_group(strip_title(doc_group), name=name)
            if config_load and nested_key is not None:
                if config_load_type is None and inspect.isclass(obj):
                    config_load_type = obj
                group.add_argument("--" + nested_key, action=_ActionConfigLoad(basetype=config_load_type))
            # a subscripted generic is instantiated as its origin class, since the subscript
            # only says what its type parameters stand for
            if nested_key is not None and instantiate:
                if inspect.isclass(get_generic_origin(obj)):
                    group.dest = nested_key.replace("-", "_")
                    group.group_class = get_generic_origin(obj)
                    group.instantiate_class = group_instantiate_class
                elif call_target is not None:
                    group.dest = nested_key.replace("-", "_")
                    group.call_target = call_target
                    group.instantiate_class = group_bind_callable
                group.call_layout = call_layout
        return group


def check_unset_default(default, name: str, src) -> None:
    """Raises when a signature default is Unset, which is only intended for checking parsed values."""
    if default is Unset:
        raise ValueError(f'Unable to add parameter "{name}" from "{src}": {unset_not_supported_message}')


def remember_sentinel_import_path(default, annotation, component) -> None:
    """Remembers the import path of a default that is a sentinel, e.g. ``UNSET`` for ``x: int | UnsetType = UNSET``.

    A sentinel is an instance whose class is part of the type, and that is a variable of a module: either the one
    of its class, or the one where the default is given. Remembering the import path makes it serializable, and
    parsing the import path gives back the same instance.
    """
    types = annotation.__args__ if get_typehint_origin(annotation) == Union else (annotation,)
    if type(default) not in types or not ActionTypeHint.is_subclass_typehint(type(default)):
        return
    try:
        import_path = object_path_serializer(default)
    except ValueError:
        import_path = get_module_var_path(component.__module__, default)
    if import_path:
        resolved_import_paths.add(default, import_path)


def set_group_extra_defaults(parser, nested_key, extras: dict) -> None:
    """Sets the defaults of pydantic extra fields in the config load action of a group."""
    action = next((a for a in parser._actions if isinstance(a, _ActionConfigLoad) and a.dest == nested_key), None)
    if action:
        action.default = Namespace(**extras)


def get_group_values(group, cfg) -> tuple[dict, Namespace, str]:
    try:
        value, parent, key = get_value_and_parent(cfg, group.dest)
    except KeyError:
        return {}, cfg, group.dest
    # only the top level keys, since a value can be a namespace, e.g. a subclass spec kept as is
    return dict(value.items(branches=True, nested=False)), parent, key


def group_instantiate_class(group, cfg):
    values, parent, key = get_group_values(group, cfg)
    instantiator = get_class_instantiator(group.group_class)
    parent[key] = bind_call(instantiator, group.call_layout, values, component=group.group_class)()


def group_bind_callable(group, cfg):
    values, parent, key = get_group_values(group, cfg)
    if isinstance(group.call_target, str):
        args, kwargs = get_call_arguments(group.call_layout, values, group.call_target)
        parent[key] = methodcaller(group.call_target, *args, **kwargs)
    else:
        parent[key] = bind_call(group.call_target, group.call_layout, values)


def strip_title(value):
    if value is not None:
        value = re.sub(r"\.$", "", value.strip())
    return value


def is_factory_class(value):
    return value.__class__ == dataclasses._HAS_DEFAULT_FACTORY_CLASS


def is_convertible_to_dict(value):
    return dataclasses.is_dataclass(value) or is_attrs_class(value) or is_pydantic_model(value)


def convert_to_dict(value) -> dict:
    value_type = type(value)
    init_field_names = get_init_field_names(value_type)
    if init_field_names is None:  # a dataclass
        init_field_names = {f.name: f.name for f in dataclasses.fields(value) if f.init}
    values = {init_name: getattr(value, name) for name, init_name in init_field_names.items()}
    init_args = {}
    for name, attr in {**values, **get_pydantic_extra_fields(value)}.items():
        attr_type = type(attr)
        if is_convertible_to_dict(attr_type):
            attr = convert_to_dict(attr)
        elif attr_type in sequence_origin_types:
            attr = attr.copy()
            for num, item in enumerate(attr):
                if is_convertible_to_dict(type(item)):
                    attr[num] = convert_to_dict(item)
        elif attr_type is tuple:
            attr = tuple(convert_to_dict(i) if is_convertible_to_dict(type(i)) else i for i in attr)
        init_args[name] = attr

    if is_subclasses_disabled(value_type):
        return init_args
    return {"class_path": get_import_path(value_type), "init_args": init_args}
