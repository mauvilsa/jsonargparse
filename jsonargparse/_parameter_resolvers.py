import ast
import dataclasses
import functools
import inspect
import logging
import textwrap
from collections import defaultdict
from collections.abc import Callable, Iterable
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from copy import deepcopy
from functools import partial, partialmethod
from importlib import import_module
from types import MethodType
from typing import Any, Final, Literal, NamedTuple, Union

from ._common import (
    LoggerProperty,
    get_generic_origin,
    get_unaliased_type,
    is_generic_class,
    is_subclass,
    is_unpack_typehint,
    parse_logger,
)
from ._optionals import get_annotated_base_type, is_annotated, is_pydantic_model, parse_docs, strip_annotated_doc
from ._postponed_annotations import evaluate_postponed_annotations
from ._stubs_resolver import get_arg_type, get_stub_types, get_stubs_resolver
from ._util import (
    ClassFromFunctionBase,
    get_import_path,
    get_typehint_origin,
    iter_to_set_str,
    unique,
)


@dataclasses.dataclass
class ParamData:
    name: str
    annotation: Any
    default: Any = inspect._empty
    kind: inspect._ParameterKind | None = None
    doc: str | None = None
    component: Callable | type | tuple | None = None
    parent: type | tuple | None = None
    origin: str | tuple | None = None
    # ``name`` is always the name that the component accepts, i.e. what parsing gives in the
    # namespace and what instantiation uses. ``aliases`` are additional names that the component
    # accepts for the same parameter, only used to accept more option and config keys.
    aliases: tuple[str, ...] | None = None


ParamList = list[ParamData]
parameter_attributes = [s[1:] for s in inspect.Parameter.__slots__]
kinds = inspect._ParameterKind
ast_assign_type: tuple[type[ast.AST], ...] = (ast.AnnAssign, ast.Assign)
param_kwargs_pop_or_get = "**.pop|get():"

ignore_params = {
    "transformers.BertModel.from_pretrained": {"config_file_name"},
}


class SourceNotAvailable(Exception):
    "Raised when the source code for some component is not available."


class UnknownDefault:
    def __init__(self, resolver: str, data: Any = inspect._empty) -> None:
        self.resolver = resolver
        self.data = data

    def __repr__(self) -> str:
        value = f"{type(self).__name__.replace('Default', '')}<{self.resolver}>"
        if self.data != inspect._empty:
            value = f"{value} {self.data}"
        return value


class ConditionalDefault(UnknownDefault):
    def __init__(self, resolver: str, data: Any) -> None:
        super().__init__(resolver, iter_to_set_str(data, sep=", "))


def get_parameter_origins(component, parent) -> str | None:
    from ._typehints import get_subclass_types, sequence_origin_types

    if get_typehint_origin(component) in sequence_origin_types:
        component = get_subclass_types(component, also_lists=True)
    if isinstance(component, tuple):
        assert parent is None or len(component) == len(parent)
        return iter_to_set_str(get_parameter_origins(c, parent[n] if parent else None) for n, c in enumerate(component))
    if parent:
        return f"{get_import_path(parent)}.{component.__name__}"
    return get_import_path(component)


def is_staticmethod(attr) -> bool:
    return isinstance(attr, staticmethod)


def is_method(attr) -> bool:
    return (inspect.isfunction(attr) or attr.__class__.__name__ == "cython_function_or_method") and not is_staticmethod(
        attr
    )


def is_partial_method(attr) -> bool:
    return isinstance(attr, partialmethod)


def is_property(attr) -> bool:
    return isinstance(attr, property)


def is_method_or_property(attr) -> bool:
    return is_method(attr) or is_property(attr)


def is_classmethod(parent, component) -> bool:
    if parent:
        with suppress(AttributeError):
            return isinstance(inspect.getattr_static(parent, component.__name__), classmethod)
    return False


def is_lambda(value: Any) -> bool:
    return callable(value) and getattr(value, "__name__", "") == "<lambda>"


def ast_variable_load(name):
    return ast.Name(id=name, ctx=ast.Load())


def ast_attribute_load(container, name):
    return ast.Attribute(value=ast.Name(id=container, ctx=ast.Load()), attr=name, ctx=ast.Load())


def ast_is_assign_with_value(node, value) -> bool:
    return isinstance(node, ast_assign_type) and ast.dump(node.value) == ast.dump(value)  # type: ignore[attr-defined]


def ast_get_assign_targets(node):
    return node.targets if isinstance(node, ast.Assign) else [node.target]


def ast_is_not(node) -> bool:
    return isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not)


dict_ast = ast.dump(ast_variable_load("dict"))


def ast_is_dict_assign(node):
    return isinstance(node, ast_assign_type) and (
        isinstance(node.value, ast.Dict) or (isinstance(node.value, ast.Call) and ast.dump(node.value.func) == dict_ast)
    )


def ast_is_dict_assign_with_value(node, value):
    if ast_is_dict_assign(node) and getattr(node.value, "keywords", None):
        value_dump = ast.dump(value)
        for keyword in [k.value for k in node.value.keywords]:
            if ast.dump(keyword) == value_dump:
                return True
    return False


def ast_is_call_with_value(node, value_dump) -> bool:
    for argtype in ["args", "keywords"]:
        for arg in getattr(node, argtype):
            if isinstance(getattr(arg, "value", None), ast.AST) and ast.dump(arg.value) == value_dump:
                return True
    return False


def ast_is_constant(node):
    return isinstance(node, ast.Constant)


def ast_get_constant_value(node):
    assert ast_is_constant(node)
    return node.value


def ast_get_name_and_attrs(node) -> list[str]:
    names = []
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        names.append(node.id)
    return names[::-1]


def ast_is_kwargs_pop_or_get(node, value_dump) -> bool:
    return (
        isinstance(node.func, ast.Attribute)
        and value_dump == ast.dump(node.func.value)
        and node.func.attr in {"pop", "get"}
        and len(node.args) == 2
        and isinstance(ast_get_constant_value(node.args[0]), str)
    )


def ast_get_guard_clause_rejection(node: ast.Assert | ast.If) -> list[ast.AST] | None:
    """What runs only when a guard clause raises, or None if node isn't a guard clause.

    A guard clause is an assert, or an if without else whose body can only end in a raise.
    """
    if isinstance(node, ast.Assert):
        return [node.msg] if node.msg else []
    if (
        not node.orelse
        and isinstance(node.body[-1], ast.Raise)
        and not any(isinstance(n, (ast.Return, ast.Break, ast.Continue)) for s in node.body for n in ast.walk(s))
    ):
        return [*node.body]
    return None


def ast_walk_guard_test(node):
    """Walk the test of a guard clause, skipping what could make use of a value even if nothing is raised."""
    is_check = isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {"bool", "len"}
    if isinstance(node, (ast.Call, ast.NamedExpr)) and not is_check:
        return
    yield node
    for child in ast.iter_child_nodes(node):
        yield from ast_walk_guard_test(child)


def ast_guard_clause_node_ids(body) -> set[int]:
    """Ids of the nodes in guard clauses that only check values or that only run when raising."""
    ids: set[int] = set()
    for node in (n for s in body for n in ast.walk(s) if isinstance(n, (ast.Assert, ast.If))):
        rejection = ast_get_guard_clause_rejection(node)
        if rejection is not None:
            ids.update(id(n) for n in ast_walk_guard_test(node.test))
            ids.update(id(n) for r in rejection for n in ast.walk(r))
    return ids


def ast_is_super_call(node) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Call)
        and isinstance(node.func.value.func, ast.Name)
        and node.func.value.func.id == "super"
    )


def ast_is_supported_super_call(node, self_name, log_debug) -> bool:
    supported = False
    args = node.func.value.args
    if not args and not node.func.value.keywords:
        supported = True
    elif (
        args
        and len(args) == 2
        and all(isinstance(a, ast.Name) for a in args)
        and self_name == args[1].id
        and not node.func.value.keywords
    ):
        classes, idx = current_mro.get()
        module = inspect.getmodule(classes[idx])
        for offset, cls in enumerate(classes[idx:]):
            if args[0].id == cls.__name__ and cls is getattr(module, cls.__name__, None):
                current_mro.set((classes, idx + offset))
                supported = True
                break
    if not supported:
        log_debug(f"unsupported super parameters: {ast.unparse(node)}")
    return supported


def ast_is_attr_assign(node, container):
    for target in ast_get_assign_targets(node) if isinstance(node, ast_assign_type) else []:
        if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == container:
            return target.attr
    return False


def ast_get_call_kwarg_with_value(node, value):
    value_dump = ast.dump(value)
    kwarg = None
    for arg in node.keywords:
        if isinstance(getattr(arg, "value", None), ast.AST) and ast.dump(arg.value) == value_dump:
            kwarg = arg
            break
    return kwarg


def ast_get_call_positional_indexes(node):
    return [n for n, a in enumerate(node.args) if not isinstance(a, ast.Starred)]


def ast_get_call_keyword_names(node):
    return [kw_node.arg for kw_node in node.keywords if kw_node.arg]


def remove_given_parameters(node, params, removed_params: set | None = None):
    given_args = set(ast_get_call_positional_indexes(node))
    given_kwargs = set(ast_get_call_keyword_names(node))
    input_params = params
    params = [p for n, p in enumerate(params) if n not in given_args or p.kind == kinds.VAR_KEYWORD]
    params = [p for p in params if p.name not in given_kwargs]
    if removed_params is not None and len(params) < len(input_params):
        removed_params.update(p.name for p in input_params if p.name in given_kwargs)
    return params


def get_arg_kind_index(params, kind):
    return next((n for n, p in enumerate(params) if p.kind == kind), -1)


def get_unresolved_kwargs_param(component, parent) -> ParamData:
    """Parameter that stands for a ``**kwargs`` that the resolvers were unable to resolve.

    Its presence means that keyword arguments other than the resolved ones are accepted. The name
    is not a valid identifier so that it can't collide with a real parameter.
    """
    return ParamData(name="**", annotation=inspect._empty, kind=kinds.VAR_KEYWORD, component=component, parent=parent)


def accepts_unresolved_kwargs(params: ParamList) -> bool:
    """Whether the parameters include an unresolved ``**kwargs``."""
    return any(p.kind == kinds.VAR_KEYWORD for p in params)


def remove_unresolved_kwargs(params: ParamList) -> ParamList:
    return [p for p in params if p.kind != kinds.VAR_KEYWORD]


def get_accepted_kwargs(params: ParamList) -> set[str] | Literal[True]:
    """Names of the keyword arguments accepted, or True when any name is accepted."""
    if accepts_unresolved_kwargs(params):
        return True
    return {n for p in params for n in (p.name, *(p.aliases or ()))}


def get_signature_parameters_and_indexes(component, parent, logger):
    signature_source = component
    if is_classmethod(parent, component):
        signature_source = component.__func__
    params = list(inspect.signature(signature_source).parameters.values())
    if parent:
        params = params[1:]
    args_idx = get_arg_kind_index(params, kinds.VAR_POSITIONAL)
    kwargs_idx = get_arg_kind_index(params, kinds.VAR_KEYWORD)
    doc_params = parse_docs(component, parent, logger)
    for num, param in enumerate(params):
        params[num] = ParamData(
            doc=doc_params.get(param.name),
            parent=parent,
            component=component,
            **{a: getattr(param, a) for a in parameter_attributes},
        )
    evaluate_postponed_annotations(params, signature_source, parent, logger)
    stubs = get_stub_types(params, signature_source, parent, logger)
    strip_field_qualifiers(params)
    replace_generic_type_vars(params, parent)
    return params, args_idx, kwargs_idx, doc_params, stubs


def strip_qualified_annotated_doc(annotation) -> tuple[Any, str | None]:
    """Like strip_annotated_doc, also inside TypedDict key qualifiers, e.g. ``NotRequired[Annotated[...]]``."""
    from ._typehints import typed_dict_key_qualifiers

    origin = get_typehint_origin(annotation)
    if origin in typed_dict_key_qualifiers:
        subtype, doc = strip_qualified_annotated_doc(annotation.__args__[0])
        return origin[subtype], doc
    return strip_annotated_doc(annotation)


def set_annotated_docs(params: ParamList) -> ParamList:
    """Sets descriptions from ``Annotated[..., Doc(...)]``, which take precedence over docstrings."""
    for param in params:
        param.annotation, doc = strip_qualified_annotated_doc(param.annotation)
        if doc is not None:
            param.doc = doc
    return params


def strip_field_qualifiers(params: ParamList) -> None:
    """Removes a top level Final or InitVar, which qualify a field of a dataclass-like type but not its value."""
    for param in params:
        if get_typehint_origin(param.annotation) is Final:
            param.annotation = param.annotation.__args__[0]
        elif isinstance(param.annotation, dataclasses.InitVar):
            param.annotation = param.annotation.type


def replace_generic_type_vars(params: ParamList, parent) -> None:
    if is_generic_class(parent) and parent.__args__ and getattr(parent.__origin__, "__parameters__", None):
        from ._typehints import rebuild_typehint_args

        type_vars = dict(zip(parent.__origin__.__parameters__, parent.__args__))

        def replace_type_vars(annotation):
            if annotation in type_vars:
                return type_vars[annotation]
            args = getattr(annotation, "__args__", None)
            # only a tuple, since e.g. types.UnionType has __args__ as a class level slot
            # descriptor, which is truthy but not the subtypes of an instance
            if isinstance(args, tuple) and args:
                return rebuild_typehint_args(annotation, tuple(replace_type_vars(a) for a in args))
            return annotation

        for param in params:
            param.annotation = replace_type_vars(param.annotation)


def get_typed_dict_params(typed_dict, logger=None, **param_kwargs) -> ParamList:
    """Parameters that correspond to the keys of a TypedDict."""
    from ._typehints import (
        NotRequired,
        get_typed_dict_annotations,
        get_typed_dict_required_keys,
        not_required_types,
        strip_read_only,
    )

    annotations = get_typed_dict_annotations(typed_dict, logger)
    required_keys = get_typed_dict_required_keys(typed_dict, annotations)
    doc_params = parse_docs(typed_dict, None, logger)
    params = []
    for name, annotation in annotations.items():
        if name not in required_keys and get_typehint_origin(strip_read_only(annotation)) not in not_required_types:
            # Mark optional keys (e.g. from total=False) as NotRequired so that they
            # are added as non-required arguments.
            annotation = NotRequired[annotation]
        params.append(
            ParamData(
                name=name,
                annotation=annotation,
                default=inspect._empty,
                kind=inspect._ParameterKind.KEYWORD_ONLY,
                doc=doc_params.get(name),
                **param_kwargs,
            )
        )
    return params


def get_namedtuple_params(namedtuple, logger=None, **param_kwargs) -> ParamList:
    """Parameters that correspond to the fields of a NamedTuple."""
    from ._typehints import get_namedtuple_annotations, get_namedtuple_type

    annotations = get_namedtuple_annotations(namedtuple, logger)
    namedtuple = get_namedtuple_type(namedtuple)
    defaults = namedtuple._field_defaults
    doc_params = parse_docs(namedtuple, None, logger)
    return [
        ParamData(
            name=name,
            annotation=annotation,
            default=defaults.get(name, inspect._empty),
            kind=inspect._ParameterKind.KEYWORD_ONLY,
            doc=doc_params.get(name),
            **param_kwargs,
        )
        for name, annotation in annotations.items()
    ]


def unpack_typed_dict_kwargs(params: ParamList, kwargs_idx: int, logger=None) -> int:
    kwargs = params[kwargs_idx]
    annotation = kwargs.annotation
    if is_unpack_typehint(annotation):
        params.pop(kwargs_idx)
        annotation_args: tuple = getattr(annotation, "__args__", ())
        assert len(annotation_args) == 1, "Unpack requires a single type argument"
        new_params = get_typed_dict_params(
            annotation_args[0],
            logger,
            component=kwargs.component,
            parent=kwargs.parent,
            origin=kwargs.origin,
        )
        # insert in-place
        assert kwargs_idx == len(params), "trailing params should yield a syntax error"
        params.extend(new_params)
        return -1
    return kwargs_idx


def add_stub_types(stubs: dict[str, Any] | None, params: ParamList, component) -> None:
    if not stubs:
        return
    for param in params:
        if param.annotation == inspect._empty and param.name in stubs:
            param.annotation = stubs[param.name]
    known_params = {p.name for p in params}
    for name, stub in stubs.items():
        if name not in known_params:
            params.append(
                ParamData(
                    name=name,
                    annotation=stub,
                    default=UnknownDefault("stubs-resolver"),
                    kind=kinds.KEYWORD_ONLY,
                    component=component,
                )
            )


ast_literals = {ast.dump(ast.parse(v, mode="eval").body): partial(ast.literal_eval, v) for v in ["{}", "[]"]}


def is_param_subclass_instance_default(param: ParamData) -> bool:
    from ._typehints import (
        ActionTypeHint,
        get_callable_return_type,
        get_optional_arg,
        get_subclass_types,
        is_instance_or_supports_protocol,
    )

    annotation = get_optional_arg(param.annotation)
    class_types = get_subclass_types(annotation, callable_return=True)
    return bool(
        (class_types and any(is_instance_or_supports_protocol(param.default, ct) for ct in class_types))
        or (
            is_lambda(param.default)
            and ActionTypeHint.is_subclass_typehint(get_callable_return_type(annotation), all_subtypes=False)
        )
    )


def get_callable_num_positionals(callable_type) -> int:
    """Number of parameters of a ``Callable`` or callable protocol that can be given positionally."""
    from ._typehints import is_protocol

    if is_protocol(callable_type):
        params = get_signature_parameters(callable_type, "__call__")
        return sum(p.kind in {kinds.POSITIONAL_ONLY, kinds.POSITIONAL_OR_KEYWORD} for p in params)
    return len(callable_type.__args__) - 1


kwargs_kinds = {kinds.KEYWORD_ONLY, kinds.POSITIONAL_OR_KEYWORD, kinds.VAR_KEYWORD}


def split_args_and_kwargs(params: ParamList, forwards_kwargs: bool = True) -> tuple[ParamList, ParamList]:
    """Splits the parameters of a target into the ones given through ``*args`` and through ``**kwargs``.

    The ones before a ``*args`` of the target go through ``*args``, since a non-empty ``*args``
    requires them to be given positionally. Without ``**kwargs`` forwarded, the parameters that
    can be given positionally are only accepted positionally.
    """
    args_idx = get_arg_kind_index(params, kinds.VAR_POSITIONAL)
    args = []
    kwargs = []
    for num, param in enumerate(params):
        if param.kind in {kinds.POSITIONAL_ONLY, kinds.VAR_POSITIONAL} or (
            param.kind == kinds.POSITIONAL_OR_KEYWORD and (num < args_idx or not forwards_kwargs)
        ):
            if not forwards_kwargs and param.kind == kinds.POSITIONAL_OR_KEYWORD:
                param = dataclasses.replace(param, kind=kinds.POSITIONAL_ONLY)
            args.append(param)
        elif param.kind in kwargs_kinds:
            kwargs.append(param)
    return args, kwargs


def replace_args_and_kwargs(params: ParamList, args: ParamList | None, kwargs: ParamList) -> ParamList:
    """Replaces ``*args`` and ``**kwargs`` in params. When args is None, the ``*args`` is kept."""
    args_idx = get_arg_kind_index(params, kinds.VAR_POSITIONAL)
    kwargs_idx = get_arg_kind_index(params, kinds.VAR_KEYWORD)
    if args_idx >= 0 and args is not None:
        params = params[:args_idx] + args + params[args_idx + 1 :]
        if kwargs_idx >= 0:
            kwargs_idx += len(args) - 1
    if kwargs_idx >= 0:
        existing_names = {p.name for p in params[:kwargs_idx] + params[kwargs_idx + 1 :]}
        kwargs = [p for p in kwargs if p.name not in existing_names]
        params = params[:kwargs_idx] + kwargs + params[kwargs_idx + 1 :]
    return params


def apply_partial_method(params: ParamList, partial_method: partialmethod) -> ParamList:
    """Applies to the parameters the arguments given in a partialmethod, as inspect.signature does."""
    placeholder = getattr(functools, "Placeholder", object())  # python>=3.14
    positionals = [p for p in params if p.kind in {kinds.POSITIONAL_ONLY, kinds.POSITIONAL_OR_KEYWORD}]
    given = {p.name for p, arg in zip(positionals, partial_method.args) if arg is not placeholder}
    params = [p for p in params if p.name not in given]
    to_keyword_only = False
    for param in params:
        if param.name in partial_method.keywords:
            param.default = partial_method.keywords[param.name]
            to_keyword_only = True
        if to_keyword_only and param.kind == kinds.POSITIONAL_OR_KEYWORD:
            param.kind = kinds.KEYWORD_ONLY
    return params


def group_parameters(params_list: list[ParamList]) -> ParamList:
    if len(params_list) == 1:
        for param in params_list[0]:
            if not isinstance(param.origin, tuple):
                param.origin = None
        return params_list[0]
    grouped = []
    non_get_pop_count = 0
    params_dict = defaultdict(list)
    for params in params_list:
        if not (params[0].origin or "").startswith(param_kwargs_pop_or_get):  # type: ignore[union-attr]
            non_get_pop_count += 1
        for param in params:
            if param.kind != kinds.POSITIONAL_ONLY:
                params_dict[param.name].append(param)
    for params in params_dict.values():
        gparam = params[0]
        types = unique(p.annotation for p in params if p.annotation is not inspect._empty)
        defaults = unique(p.default for p in params if p.default is not inspect._empty)
        if len(params) >= non_get_pop_count and len(types) <= 1 and len(defaults) <= 1:
            gparam.origin = None
        else:
            gparam.parent = tuple(p.parent for p in params)
            gparam.component = tuple(p.component for p in params)
            gparam.origin = tuple(p.origin for p in params)
            if len(params) < non_get_pop_count:
                defaults += ["NOT_ACCEPTED"]
            gparam.default = ConditionalDefault("ast-resolver", defaults)
            if len(types) > 1:
                gparam.annotation = Union[tuple(types)] if types else inspect._empty
        docs = [p.doc for p in params if p.doc]
        gparam.doc = docs[0] if docs else None
        grouped.append(gparam)
    return grouped


def has_dunder_new_method(cls, attr_name):
    classes = inspect.getmro(get_generic_origin(cls))[1:]
    # unwrapped, since a decorator that wraps __new__, e.g. to mark a class as
    # deprecated or experimental, doesn't change the parameters that it accepts
    dunder_new = inspect.unwrap(cls.__new__)
    return (
        attr_name == "__init__"
        and dunder_new is not object.__new__
        and not any(dunder_new is inspect.unwrap(c.__new__) for c in classes)
    )


current_mro: ContextVar = ContextVar("current_mro", default=(None, None))


@contextmanager
def mro_context(parent):
    token = None
    if parent:
        classes, idx = current_mro.get()
        if not classes or classes[idx] is not parent:
            classes = [c for c in inspect.getmro(parent) if c is not object]
            token = current_mro.set((classes, 0))
    try:
        yield
    finally:
        if token:
            current_mro.reset(token)


def get_mro_parameters(method_name, get_parameters_fn, logger):
    classes, idx = current_mro.get()
    for num, cls in enumerate(classes[idx + 1 :], start=idx + 1):
        method = getattr(cls, method_name, None)
        remainder = classes[num + 1 :] + [object]
        if method and not any(method is getattr(c, method_name, None) for c in remainder):
            current_mro.set((classes, num))
            return get_parameters_fn(cls, method_name, logger=logger)
    return []


def get_component_and_parent(
    function_or_class: Callable | type,
    method_or_property: str | None = None,
):
    if is_subclass(function_or_class, ClassFromFunctionBase) and method_or_property in {None, "__init__"}:
        function_or_class = function_or_class.wrapped_function  # type: ignore[union-attr]
        if isinstance(function_or_class, MethodType):
            method_or_property = function_or_class.__name__
            function_or_class = function_or_class.__self__
        else:
            method_or_property = None
    elif inspect.isclass(get_generic_origin(function_or_class)) and method_or_property is None:
        method_or_property = "__init__"
    parent = component = None
    if method_or_property:
        try:
            attr = inspect.getattr_static(get_generic_origin(function_or_class), method_or_property)
        except AttributeError as ex:
            raise AttributeError(f"Attribute '{method_or_property}' not found in {function_or_class}") from ex
        if is_staticmethod(attr):
            component = getattr(function_or_class, method_or_property)
            return component, parent, method_or_property
        parent = function_or_class
        if has_dunder_new_method(function_or_class, method_or_property):
            component = getattr(function_or_class, "__new__")
        elif is_method(attr):
            component = attr
        elif is_partial_method(attr) and is_method(attr.func):
            component = attr.func
        elif is_property(attr):
            component = attr.fget
        elif isinstance(attr, classmethod):
            component = getattr(function_or_class, method_or_property)
        elif attr is not object.__init__:
            raise ValueError(
                f"Invalid or unsupported input: class={function_or_class}, method_or_property={method_or_property}"
            )
    else:
        if not callable(function_or_class):
            raise ValueError(f"Non-callable input: function={function_or_class}")
        component = function_or_class
    return component, parent, method_or_property


class ParametersVisitor(LoggerProperty, ast.NodeVisitor):
    def __init__(
        self,
        function_or_class: Callable | type,
        method_or_property: str | None = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.component, self.parent, _ = get_component_and_parent(function_or_class, method_or_property)
        # keyed by id of the call node, which is kept in the value so that the id is not reused
        self.call_parameters: dict[int, tuple[ast.AST, ParamList | None]] = {}

    def log_debug(self, message) -> None:
        self.logger.debug(f"AST resolver: {message}")

    def parse_source_tree(self):
        """Parses the component's AST and sets the component and parent nodes."""
        if hasattr(self, "component_node"):
            return
        try:
            source = textwrap.dedent(inspect.getsource(self.component))
            tree = ast.parse(source)
            node = tree.body[0]
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                raise ValueError(f"Source code is not a function definition: {source}")
            self.component_node = node
            args = self.component_node.args
            # self can be positional-only, e.g. in a method with a positional-only parameter
            self.self_name = (args.posonlyargs + args.args)[0].arg if self.parent else None
        except Exception as ex:
            raise SourceNotAvailable(f"Problems getting source code for {self.component}: {ex}") from ex

    def visit_Assign(self, node):
        do_generic_visit = True
        for key, value in self.find_values.items():
            if ast_is_assign_with_value(node, value):
                self.add_value(key, node)
                do_generic_visit = False
                break
            elif ast_is_dict_assign_with_value(node, value):
                self.add_value(key, node)
                do_generic_visit = False
        if do_generic_visit:
            if ast_is_dict_assign(node):
                for target in [deepcopy(t) for t in ast_get_assign_targets(node)]:
                    target.ctx = ast.Load()
                    self.dict_assigns[ast.dump(target)] = node
            else:
                self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if node.value is not None:
            self.visit_Assign(node)

    def visit_Call(self, node):
        for key, value in self.find_values.items():
            value_dump = ast.dump(value)
            if ast_is_call_with_value(node, value_dump):
                if isinstance(node.func, ast.Attribute):
                    value_dump = ast.dump(node.func.value)
                    if value_dump in self.dict_assigns:
                        self.add_value(key, self.dict_assigns[value_dump])
                        continue
                self.add_value(key, node)
            elif ast_is_kwargs_pop_or_get(node, value_dump):
                self.add_value(key, node)
        self.generic_visit(node)

    def visit_If(self, node):
        is_test_not = ast_is_not(node.test)
        test_node = node.test.operand if is_test_not else node.test
        component_globals = self.get_component_globals()
        if isinstance(test_node, ast.Name) and test_node.id in component_globals:
            condition = bool(component_globals[test_node.id])
            if is_test_not:
                condition = not condition
            body = node.body if condition else node.orelse
            node = ast.If(test=ast.Constant(value=True), body=body, orelse=[])
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import | ast.ImportFrom) -> None:
        for alias in node.names:
            name = alias.asname or alias.name
            self.import_names[name] = node
            top_level = name.split(".")[0]
            if top_level != name:
                self.import_names[top_level] = node

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self.visit_Import(node)

    def add_value(self, key, node):
        source = None
        if isinstance(node, ast.Call):
            name = False
            if isinstance(node.func, ast.Name):
                name = node.func.id
            elif isinstance(node.func, ast.Attribute):
                names = ast_get_name_and_attrs(node.func)
                name = names[0] if names else False
            if name and name in self.import_names:
                source = self.import_names[name]
        self.values_found.append((key, node, source))

    def find_values_usage(self, values):
        self.find_values = values
        self.values_found = []
        self.dict_assigns = {}
        self.import_names = {}
        self.visit(self.component_node)
        return self.values_found

    def get_component_globals(self):
        return vars(import_module(self.component.__module__))

    def get_component_from_source(self, name, source):
        aliases = {}
        ast_exec = ast.parse("")
        ast_exec.body = [source]
        try:
            exec(compile(ast_exec, filename="<ast>", mode="exec"), aliases, aliases)
        except Exception as ex:
            if self.logger:
                self.logger.debug(f"Failed to get '{name}' from '{ast.unparse(source)}'", exc_info=ex)
        return aliases.get(name)

    def get_node_component(self, node, source) -> tuple[type, str | None] | None:
        function_or_class = method_or_property = None
        module = inspect.getmodule(self.component)
        if isinstance(node.func, ast.Name):
            if is_classmethod(self.parent, self.component) and node.func.id == self.self_name:
                function_or_class = self.parent
            elif hasattr(module, node.func.id):
                function_or_class = getattr(module, node.func.id)
            elif source:
                function_or_class = self.get_component_from_source(node.func.id, source)
        elif isinstance(node.func, ast.Attribute):
            names = ast_get_name_and_attrs(node.func)
            if len(names) == 2 and self.parent and names[0] == self.self_name:
                function_or_class = self.parent
                method_or_property = names[-1]
            elif len(names) >= 2:
                container = None
                if source:
                    container = self.get_component_from_source(names[0], source)
                if container is None and hasattr(module, names[0]):
                    container = getattr(module, names[0])
                for attr_name in names[1:-1]:
                    container = getattr(container, attr_name, None) if container is not None else None
                if inspect.isclass(container):
                    function_or_class = container
                    method_or_property = names[-1]
                elif container is not None and hasattr(container, names[-1]):
                    function_or_class = getattr(container, names[-1])
        if not function_or_class:
            self.log_debug(f"not supported: {ast.unparse(node)}")
            return None
        return function_or_class, method_or_property

    def match_call_that_uses_attr(self, node, source, attr_name):
        params = None
        if isinstance(node, ast.Call):
            params = []
            value = ast_attribute_load(self.self_name, attr_name)
            kwarg = ast_get_call_kwarg_with_value(node, value)
            if kwarg:
                if kwarg.arg:
                    self.log_debug(f"kwargs attribute given as keyword parameter not supported: {ast.unparse(node)}")
                else:
                    get_param_args = self.get_node_component(node, source)
                    if get_param_args:
                        try:
                            params = get_signature_parameters(
                                *get_param_args, logger=self.logger, include_var_keyword=True
                            )
                        except Exception:
                            self.log_debug(f"failed to get parameters for call that uses attr: {get_param_args}")
            params = remove_given_parameters(node, params)
        return params

    def replace_param_default_subclass_specs(self, params: list[ParamData]) -> None:
        params = [p for p in params if is_param_subclass_instance_default(p)]
        if params:
            self.parse_source_tree()
            default_nodes = self.get_default_nodes({p.name for p in params})
            assert len(params) == len(default_nodes)
            from ._typehints import get_optional_arg, get_subclass_types, is_subclass_or_implements_protocol

            for param, default_node in zip(params, default_nodes):
                lambda_default = is_lambda(param.default)
                node = default_node
                num_positionals = 0
                lambda_positionals: list[str] = []
                if lambda_default:
                    node = default_node.body
                    num_positionals = get_callable_num_positionals(get_optional_arg(param.annotation))
                    lambda_positionals = [a.arg for a in default_node.args.posonlyargs + default_node.args.args]
                class_type = self.get_call_class_type(node)
                subclass_types = get_subclass_types(param.annotation, callable_return=True, subscripted_protocols=True)
                if not (
                    class_type and subclass_types and is_subclass_or_implements_protocol(class_type, subclass_types)
                ):
                    continue
                default: dict = {"class_path": get_import_path(class_type), "init_args": {}}
                for kwarg in node.keywords:
                    if kwarg.arg and ast_is_constant(kwarg.value):
                        default["init_args"][kwarg.arg] = ast_get_constant_value(kwarg.value)
                    else:
                        default.clear()
                        break
                # the call must forward the lambda's positionals unchanged, as the resolved default does
                call_positionals = [a.id if isinstance(a, ast.Name) else None for a in node.args]
                if not default or call_positionals != lambda_positionals or len(call_positionals) > num_positionals:
                    self.log_debug(f"unsupported class instance default: {ast.unparse(default_node)}")
                elif default:
                    if not default["init_args"]:
                        del default["init_args"]
                    param.default = default

    def get_call_class_type(self, node) -> type | None:
        names = ast_get_name_and_attrs(getattr(node, "func", None))
        class_type = self.get_component_globals().get(names[0]) if names else None
        for name in names[1:]:
            class_type = getattr(class_type, name, None)
        return class_type if inspect.isclass(class_type) else None

    def get_default_nodes(self, param_names: set):
        node = self.component_node.args
        arg_nodes = getattr(node, "posonlyargs", []) + node.args
        default_nodes = [None] * (len(arg_nodes) - len(node.defaults)) + node.defaults
        default_nodes = [d for n, d in enumerate(default_nodes) if arg_nodes[n].arg in param_names]
        for kw_arg, kw_default in zip(node.kwonlyargs, node.kw_defaults):
            if kw_arg.arg in param_names and kw_default is not None:
                default_nodes.append(kw_default)
        return default_nodes

    def get_kwargs_pop_or_get_parameter(self, node, component, parent, doc_params):
        name = ast_get_constant_value(node.args[0])
        if ast_is_constant(node.args[1]):
            default = ast_get_constant_value(node.args[1])
        else:
            default = ast.dump(node.args[1])
            if default in ast_literals:
                default = ast_literals[default]()
            else:
                default = UnknownDefault("ast-resolver")
                self.log_debug(f"unsupported kwargs pop/get default: {ast.unparse(node)}")
        return ParamData(
            name=name,
            annotation=inspect._empty,
            default=default,
            kind=kinds.KEYWORD_ONLY,
            doc=doc_params.get(name),
            parent=parent,
            component=component,
            origin=param_kwargs_pop_or_get + self.get_node_origin(node),
        )

    def get_call_parameters(self, node, source) -> ParamList | None:
        """Parameters of the component called by node, or None if it could not be determined."""
        if id(node) not in self.call_parameters:
            self.call_parameters[id(node)] = (node, self.resolve_call_parameters(node, source))
        params = self.call_parameters[id(node)][1]
        return None if params is None else [dataclasses.replace(p) for p in params]

    def resolve_call_parameters(self, node, source) -> ParamList | None:
        params = None
        if self.parent and ast_is_super_call(node):
            if ast_is_supported_super_call(node, self.self_name, self.log_debug):
                params = get_mro_parameters(
                    node.func.attr,
                    partial(get_signature_parameters, include_var_keyword=True, include_var_positional=True),
                    self.logger,
                )
        else:
            get_param_args = self.get_node_component(node, source)
            if get_param_args:
                params = get_signature_parameters(
                    *get_param_args, logger=self.logger, include_var_keyword=True, include_var_positional=True
                )
        return params

    def get_parameters_args(self, args_name, args_uses, kwargs_calls) -> ParamList | None:
        """Parameters that ``*args`` stands for, or None when it is to be kept as a parameter."""
        # references in guard clauses, e.g. to reject values or check how many, are not uses of the values
        guard_ids = ast_guard_clause_node_ids(self.component_node.body)
        references = sum(
            isinstance(n, ast.Name) and n.id == args_name and id(n) not in guard_ids
            for s in self.component_node.body
            for n in ast.walk(s)
        )
        if not references:
            self.log_debug(f"*{args_name} is not used, so its values would be discarded")
            return []
        forward_calls = [(n, s) for n, s in args_uses if isinstance(n, ast.Call) and id(n) not in guard_ids]
        if references > len(forward_calls):
            self.log_debug(f"*{args_name} is used other than forwarded to calls")
            return None
        resolved = []
        for node, source in forward_calls:
            params = self.get_call_parameters(node, source)
            if params is None:
                self.log_debug(f"*{args_name} is forwarded to an unresolved call: {ast.unparse(node)}")
                return None
            params = remove_given_parameters(node, params)
            resolved.append(split_args_and_kwargs(params, forwards_kwargs=any(node is n for n in kwargs_calls))[0])
        signatures = [[(p.name, p.kind, p.annotation, p.default) for p in params] for params in resolved]
        if any(s != signatures[0] for s in signatures[1:]):
            self.log_debug(f"*{args_name} is forwarded to calls that differ in their positional parameters")
            return None
        return resolved[0]

    def get_parameters_args_and_kwargs(self, kwargs_idx: int) -> tuple[ParamList | None, ParamList]:
        self.parse_source_tree()
        args_name = getattr(self.component_node.args.vararg, "arg", None)
        # kwargs_idx is negative when the **kwargs was already replaced, i.e. an Unpack[TypedDict]
        kwargs_name = getattr(self.component_node.args.kwarg, "arg", None) if kwargs_idx >= 0 else None
        values_to_find = {}
        if args_name:
            values_to_find[args_name] = ast_variable_load(args_name)
        if kwargs_name:
            values_to_find[kwargs_name] = ast_variable_load(kwargs_name)

        values_found = self.find_values_usage(values_to_find)
        kwargs_uses = [(v, s) for k, v, s in values_found if k == kwargs_name] if kwargs_name else []
        args_uses = [(v, s) for k, v, s in values_found if k == args_name] if args_name else []
        args = self.get_parameters_args(args_name, args_uses, [v for v, _ in kwargs_uses]) if args_name else []
        # a **kwargs not used in the body is discarded by the component, but still accepted
        kwargs_unresolved = bool(kwargs_name) and not kwargs_uses

        params_list = []
        removed_params: set[str] = set()
        pop_or_get_params: set[str] = set()
        kwargs_value = kwargs_name and values_to_find[kwargs_name]
        kwargs_value_dump = kwargs_value and ast.dump(kwargs_value)
        for node, source in kwargs_uses:
            params = None  # None means that where the kwargs go could not be determined
            if isinstance(node, ast.Call):
                if ast_is_kwargs_pop_or_get(node, kwargs_value_dump):
                    param = self.get_kwargs_pop_or_get_parameter(node, self.component, self.parent, self.doc_params)
                    pop_or_get_params.add(param.name)
                    params_list.append([param])
                    continue
                kwarg = ast_get_call_kwarg_with_value(node, kwargs_value)
                if kwarg.arg:
                    self.log_debug(f"kwargs given as keyword parameter not supported: {ast.unparse(node)}")
                else:
                    params = self.get_call_parameters(node, source)
                if params is not None:
                    params = remove_given_parameters(node, params, removed_params)
            elif self.parent and (self_attr := ast_is_attr_assign(node, self.self_name)):
                params = self.get_parameters_attr_use_in_members(self_attr) or None
            else:
                self.log_debug(f"unsupported type of assign: {ast.unparse(node)}")
            if params is None:
                kwargs_unresolved = True
            elif params:
                self.add_node_origins(params, node)
                params_list.append(params)

        params = group_parameters(params_list)
        # a pop/get from kwargs means the parameter is accepted, even if the value is then given explicitly
        removed_params -= pop_or_get_params
        params = [p for p in params if p.name not in removed_params]
        args_names = {p.name for p in args or []}
        kwargs = [p for p in params if p.kind in kwargs_kinds and p.name not in args_names]
        if kwargs_unresolved and not accepts_unresolved_kwargs(kwargs):
            kwargs.append(get_unresolved_kwargs_param(self.component, self.parent))
        return args, kwargs

    def get_parameters_attr_use_in_members(self, attr_name) -> ParamList:
        attr_value = ast_attribute_load(self.self_name, attr_name)
        member_names = [
            name
            for name, _ in inspect.getmembers(self.parent)
            if not name.startswith("__") and is_method_or_property(inspect.getattr_static(self.parent, name))
        ]
        for member_name in member_names:
            assert self.parent is not None
            visitor = ParametersVisitor(self.parent, member_name, logger=self.logger)
            kwargs = visitor.get_parameters_call_attr(attr_name, attr_value)
            if kwargs is not None:
                return kwargs
        self.log_debug(f"did not find use of {self.self_name}.{attr_name} in members of {self.parent}")
        return []

    def get_node_origin(self, node) -> str:
        return f"{get_parameter_origins(self.component, self.parent)}:{node.lineno}"

    def add_node_origins(self, params: ParamList, node) -> None:
        origin = None
        for param in params:
            if param.origin is None:
                if not origin:
                    origin = self.get_node_origin(node)
                param.origin = origin

    def get_parameters_call_attr(self, attr_name: str, attr_value: ast.AST) -> ParamList | None:
        self.parse_source_tree()
        values_to_find = {attr_name: attr_value}
        values_found = self.find_values_usage(values_to_find)
        matched = []
        if values_found:
            for _, node, source in values_found:
                match = self.match_call_that_uses_attr(node, source, attr_name)
                if match:
                    self.add_node_origins(match, node)
                    matched.append(match)
            matched = group_parameters(matched)
        return matched or None

    def remove_ignore_parameters(self, params: ParamList) -> ParamList:
        import_path = get_import_path(self.component)
        if import_path in ignore_params:
            params = [p for p in params if p.name not in ignore_params[import_path]]
        return params

    def get_parameters(self) -> ParamList:
        if self.component is None:
            return []
        params, args_idx, kwargs_idx, doc_params, stubs = get_signature_parameters_and_indexes(
            self.component, self.parent, self.logger
        )
        self.replace_param_default_subclass_specs(params)
        if kwargs_idx >= 0:
            kwargs_idx = unpack_typed_dict_kwargs(params, kwargs_idx, self.logger)
        if args_idx >= 0 or kwargs_idx >= 0:
            self.doc_params = doc_params
            with mro_context(self.parent):
                args, kwargs = self.get_parameters_args_and_kwargs(kwargs_idx)
            params = replace_args_and_kwargs(params, args, kwargs)
        add_stub_types(stubs, params, self.component)
        params = self.remove_ignore_parameters(params)
        return params


def get_field_data_pydantic1_model(field, name, doc_params):
    default = field.default
    if field.required:
        default = inspect._empty
    elif field.default_factory:
        default = field.default_factory()

    return {
        "annotation": field.annotation,
        "default": default,
        "doc": field.field_info.description or doc_params.get(name),
    }


def get_field_data_pydantic2_dataclass(field, name, doc_params):
    from pydantic.fields import FieldInfo
    from pydantic_core import PydanticUndefined

    default = inspect._empty
    # Identify the default.
    if isinstance(field.default, FieldInfo):
        # Pydantic 2 dataclasses stuff their FieldInfo into a
        # stdlib dataclasses.field's `default`; this is where the
        # actual default and default_factory live.
        if field.default.default is not PydanticUndefined:
            default = field.default.default
        elif field.default.default_factory is not PydanticUndefined:
            default = field.default.default_factory()
    elif field.default is not dataclasses.MISSING:
        default = field.default
    elif field.default_factory is not dataclasses.MISSING:
        default = field.default_factory()

    return {
        "annotation": field.type,
        "default": default,
        "doc": doc_params.get(name),
    }


def get_field_data_pydantic2_model(field, name, doc_params):
    default = field.default
    if field.is_required():
        default = inspect._empty
    elif field.default_factory:
        default = field.default_factory()

    return {
        "annotation": field.rebuild_annotation(),
        "default": default,
        "doc": field.description or doc_params.get(name),
    }


def get_field_data_attrs(field, name, doc_params):
    import attrs

    default = field.default
    if default is attrs.NOTHING:
        default = inspect._empty
    elif isinstance(default, attrs.Factory):
        default = default.factory()

    return {
        "annotation": field.type,
        "default": default,
        "doc": doc_params.get(name),
    }


# Some frameworks accept for a field a name different from the attribute name, an alias. A
# get_field_names function receives a field and the attribute name, and returns the name that the
# component accepts, i.e. the one used in the namespace and for instantiation, and a tuple of
# additional names accepted for the same field, or None. Frameworks in which an alias replaces the
# attribute name return the alias as the name and no aliases. Frameworks in which an alias is an
# additional name return the attribute name and the aliases.


def get_field_names_default(field, name, cls) -> tuple[str, tuple[str, ...] | None]:
    return name, None


def to_field_names(name: str, aliases: list[str], name_accepted: bool) -> tuple[str, tuple[str, ...] | None]:
    aliases = unique(a for a in aliases if isinstance(a, str) and a != name)
    if not aliases:
        return name, None
    if name_accepted:
        return name, tuple(aliases)
    return aliases[0], tuple(aliases[1:]) or None


def get_field_names_pydantic2_field_info(field_info, name, config) -> tuple[str, tuple[str, ...] | None]:
    aliases: list = []
    if config.get("validate_by_alias", True):
        validation_alias = getattr(field_info, "validation_alias", None)
        if isinstance(validation_alias, str):
            aliases = [validation_alias]
        elif validation_alias is not None:
            # AliasChoices, its choices can also be AliasPath which is not supported
            aliases = list(getattr(validation_alias, "choices", []))
        else:
            aliases = [field_info.alias]
    name_accepted = bool(config.get("validate_by_name", config.get("populate_by_name", False)))
    return to_field_names(name, aliases, name_accepted)


def get_field_names_pydantic2_model(field, name, cls) -> tuple[str, tuple[str, ...] | None]:
    return get_field_names_pydantic2_field_info(field, name, cls.model_config)


def get_field_names_pydantic2_dataclass(field, name, cls) -> tuple[str, tuple[str, ...] | None]:
    return get_field_names_pydantic2_field_info(cls.__pydantic_fields__[name], name, cls.__pydantic_config__)


def get_field_names_attrs(field, name, cls) -> tuple[str, tuple[str, ...] | None]:
    # attrs' alias replaces the name of the parameter in __init__
    return field.alias or name, None


def is_init_field_pydantic2_dataclass(field) -> bool:
    from pydantic.fields import FieldInfo

    if isinstance(field.default, FieldInfo):
        # FieldInfo.init is new in pydantic 2.6
        return getattr(field.default, "init", None) is not False
    return field.init is not False


def is_init_field_attrs(field) -> bool:
    return field.init is not False


class FrameworkFields(NamedTuple):
    fields: Iterable[tuple[str, Any]]
    get_field_data: Callable
    get_field_names: Callable
    is_init_field: Callable
    strip_annotated: bool


def get_pydantic_or_attrs_fields(cls) -> FrameworkFields | None:
    """Returns the fields of a pydantic model, pydantic dataclass or attrs class, and how to interpret them."""
    from ._optionals import attrs_support, pydantic_support

    if pydantic_support:
        pydantic_model = is_pydantic_model(cls)
        if pydantic_model == 1:
            return FrameworkFields(
                cls.__fields__.items(), get_field_data_pydantic1_model, get_field_names_default, lambda _: True, False
            )
        if pydantic_model > 1:
            return FrameworkFields(
                cls.model_fields.items(),
                get_field_data_pydantic2_model,
                get_field_names_pydantic2_model,
                lambda _: True,
                False,
            )
        if dataclasses.is_dataclass(cls) and hasattr(cls, "__pydantic_fields__"):
            return FrameworkFields(
                [(f.name, f) for f in dataclasses.fields(cls)],
                get_field_data_pydantic2_dataclass,
                get_field_names_pydantic2_dataclass,
                is_init_field_pydantic2_dataclass,
                True,
            )

    if attrs_support:
        import attrs

        if attrs.has(cls):
            return FrameworkFields(
                [(f.name, f) for f in attrs.fields(cls)],
                get_field_data_attrs,
                get_field_names_attrs,
                is_init_field_attrs,
                False,
            )

    return None


def get_init_field_names(cls) -> dict[str, str] | None:
    """Maps the attribute names of the init fields of a pydantic or attrs class to the names its init accepts."""
    framework = get_pydantic_or_attrs_fields(cls)
    if framework is None:
        return None
    return {
        name: framework.get_field_names(field, name, cls)[0]
        for name, field in framework.fields
        if framework.is_init_field(field)
    }


def get_parameters_from_pydantic_or_attrs(
    function_or_class: Callable | type,
    method_or_property: str | None,
    logger: logging.Logger,
) -> ParamList | None:
    if method_or_property:
        return None

    function_or_class = get_unaliased_type(function_or_class)
    framework = get_pydantic_or_attrs_fields(function_or_class)
    if framework is None or not framework.fields:
        return None

    params = []
    field_names = []
    doc_params = parse_docs(function_or_class, None, logger)
    for name, field in framework.fields:
        if framework.is_init_field(field):
            params.append(
                ParamData(
                    name=name,
                    kind=kinds.KEYWORD_ONLY,
                    component=function_or_class,
                    **framework.get_field_data(field, name, doc_params),
                )
            )
            field_names.append(framework.get_field_names(field, name, function_or_class))
    # after the attribute names have been used to resolve the annotations
    evaluate_postponed_annotations(params, function_or_class, None, logger)
    if framework.strip_annotated:
        # like get_type_hints does, after getting the descriptions
        for param in set_annotated_docs(params):
            if is_annotated(param.annotation):
                param.annotation = get_annotated_base_type(param.annotation)
    strip_field_qualifiers(params)
    set_param_names_and_aliases(params, field_names)

    return params


def set_param_names_and_aliases(params: ParamList, field_names: list) -> None:
    names = {name for name, _ in field_names}
    for param, (name, aliases) in zip(params, field_names):
        param.name = name
        if aliases:
            # an alias that is the name of another field would be ambiguous
            param.aliases = tuple(a for a in aliases if a not in names) or None


def get_parameters_from_ast(
    function_or_class: Callable | type,
    method_or_property: str | None,
    logger: logging.Logger,
) -> ParamList | None:
    visitor = ParametersVisitor(function_or_class, method_or_property, logger=logger)
    return visitor.get_parameters()


def get_parameters_from_stubs(
    function_or_class: Callable | type,
    method_or_property: str | None,
    logger: logging.Logger,
) -> ParamList | None:
    component, parent, _ = get_component_and_parent(function_or_class, method_or_property)
    try:
        inspect.signature(component)
        return None
    except Exception:
        pass  # only from stubs if getting signature fails
    params: ParamList | None = None
    resolver = get_stubs_resolver()
    stub_import = resolver.get_component_imported_info(component, parent)
    if stub_import:
        origin = get_parameter_origins(component, parent)
        aliases = resolver.get_aliases(stub_import)
        args_ast = stub_import.info.ast.args
        arg_asts = args_ast.args + args_ast.kwonlyargs
        params = []
        for num, arg_ast in enumerate(arg_asts):
            if parent and num == 0:
                continue
            try:
                annotation = get_arg_type(arg_ast.annotation, aliases)
            except Exception:
                annotation = inspect._empty
            params.append(
                ParamData(
                    name=arg_ast.arg,
                    annotation=annotation,
                    default=UnknownDefault("stubs-resolver"),
                    kind=inspect._ParameterKind.KEYWORD_ONLY,
                    component=component,
                    parent=parent,
                    origin=origin,
                )
            )
        if args_ast.kwarg:
            params.append(get_unresolved_kwargs_param(component, parent))
    return params


def get_parameters_by_assumptions(
    function_or_class: Callable | type,
    method_name: str | None,
    logger: logging.Logger,
) -> ParamList:
    component, parent, method_name = get_component_and_parent(function_or_class, method_name)
    params, args_idx, kwargs_idx, _, stubs = get_signature_parameters_and_indexes(component, parent, logger)

    subparams = None
    if parent and (args_idx >= 0 or kwargs_idx >= 0):
        with mro_context(parent):
            subparams = get_mro_parameters(method_name, get_parameters_by_assumptions, logger)
        if subparams:
            args, kwargs = split_args_and_kwargs(subparams)
            params = replace_args_and_kwargs(params, args, kwargs)

    # a *args of a function is kept, since where it goes is unknown
    args = None if not parent or subparams else []
    params = replace_args_and_kwargs(params, args, [get_unresolved_kwargs_param(component, parent)])
    add_stub_types(stubs, params, component)
    return params


def get_signature_parameters(
    function_or_class: Callable | type,
    method_or_property: str | None = None,
    logger: bool | str | dict | logging.Logger = True,
    include_var_keyword: bool = False,
    include_var_positional: bool = False,
) -> ParamList:
    """Get parameters by inspecting ASTs, stubs or by inheritance assumptions.

    In contrast to inspect.signature, it follows the use of *args and **kwargs
    attempting to find all accepted named parameters.

    Args:
        function_or_class: The callable object from which to get the signature
            parameters.
        method_or_property: For classes, the name of the method or property from
            which to get the signature parameters. If not provided it returns
            the parameters for ``__init__``.
        logger: Useful for debugging. Only logs at ``DEBUG`` level.
        include_var_keyword: Whether to include a ``**kwargs`` that could not be resolved, see
            :func:`get_unresolved_kwargs_param`.
        include_var_positional: Whether to include a ``*args``, i.e. one that the component uses
            itself or that could not be resolved.
    """
    from ._typehints import is_namedtuple, is_typed_dict

    logger = parse_logger(logger, "get_signature_parameters")
    if method_or_property is None and is_typed_dict(function_or_class):
        # a typed dict has no signature to inspect, its parameters correspond to its keys
        return set_annotated_docs(get_typed_dict_params(function_or_class, logger, component=function_or_class))
    if method_or_property is None and is_namedtuple(function_or_class):
        # the generated __new__ of a named tuple doesn't keep the annotations as written, and a
        # subscripted generic one has no signature, so its parameters come from its fields
        return set_annotated_docs(get_namedtuple_params(function_or_class, logger, component=function_or_class))
    component, parent, method_name = get_component_and_parent(function_or_class, method_or_property)
    params = None
    for get_parameters in [
        get_parameters_from_pydantic_or_attrs,
        get_parameters_from_ast,
        get_parameters_from_stubs,
        get_parameters_by_assumptions,
    ]:
        try:
            params = get_parameters(function_or_class, method_or_property, logger)
        except Exception as ex:
            logger.debug(
                "%s failed: function_or_class=%s, method_or_property=%s: %s",
                get_parameters.__name__,
                function_or_class,
                method_or_property,
                ex,
                exc_info=ex,
            )
        if params is not None:
            break
    params = params or []
    if parent:
        attr = inspect.getattr_static(get_generic_origin(parent), method_name)
        if is_partial_method(attr) and component is attr.func:
            params = apply_partial_method(params, attr)
    if not include_var_keyword:
        params = remove_unresolved_kwargs(params)
    if not include_var_positional:
        params = [p for p in params if p.kind != kinds.VAR_POSITIONAL]
    return set_annotated_docs(params)
