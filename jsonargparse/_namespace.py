"""Classes and functions related to namespace objects."""

import argparse
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, NamedTuple

__all__ = ["Namespace"]


subclasses_disabled_meta_key = "__subclasses_disabled__"
provenance_key = "__provenance__"
prior_init_args_mark_key = "__prior_init_args__"
meta_keys = {"__default_config__", "__path__", "__orig__", subclasses_disabled_meta_key, provenance_key}


class ValueSource(NamedTuple):
    """Where a parsed value came from."""

    description: str
    origin: Any = None  # the path of a config file or the name of an environment variable
    mode: str | None = None  # the parser mode of a config file, required to find line numbers
    key: str | None = None  # the key in a config file that the value corresponds to
    implied_by: "ValueSource | None" = None  # e.g. for an implicit class_path or a link, the source it comes from
    selector: str | None = None  # the key selected in a config file with path#key, of which key is relative
    line: int | None = None  # the line number in a plain text file, e.g. a list of paths, which has no keys
    signature: bool = False  # a default from the signature of a class, i.e. not one that was chosen

    def __deepcopy__(self, memo):
        return self  # immutable, so copies of namespaces can share it, which is much faster, e.g. for list items


# Marks a value that was not given, like a class_path derived from a type, until the source that implied it is known
implicit_source = ValueSource("implicit")


# The source of the values being parsed, which is set to the values written to namespaces. Code that
# processes values that were already parsed must run with None, so that they keep their sources.
value_source: ContextVar[ValueSource | None] = ContextVar("value_source", default=None)


@contextmanager
def value_source_context(source: ValueSource | None) -> Iterator[None]:
    token = value_source.set(source)
    try:
        yield
    except Exception as ex:
        current = value_source.get()
        if current is not None and not hasattr(ex, "value_source"):
            ex.value_source = current  # type: ignore[attr-defined]  # for error messages to say where a value came from
        raise
    finally:
        value_source.reset(token)


class NSKeyError(KeyError):
    def __str__(self):
        return str(self.args[0])


def split_key(key: str) -> list[str]:
    return key.split(".")


def split_key_root(key: str) -> list[str]:
    return key.split(".", 1)


def split_key_leaf(key: str) -> list[str]:
    return key.rsplit(".", 1)


def is_meta_key(key: str) -> bool:
    leaf_key = split_key_leaf(key)[-1]
    return leaf_key in meta_keys


def recreate_branches(data, skip_keys=None):
    token = value_source.set(None)  # copying does not change where the values came from
    try:
        return _recreate_branches(data, skip_keys)
    finally:
        value_source.reset(token)


def _recreate_branches(data, skip_keys):
    new_data = data
    if isinstance(data, (Namespace, dict)) and not isinstance(data, OrderedDict):
        new_data = type(data)()
        for key, val in (data.__dict__ if isinstance(data, Namespace) else data).items():
            if skip_keys is None or key not in skip_keys:
                new_data[key] = _recreate_branches(val, skip_keys)
        provenance = getattr(data, provenance_key, None)
        if provenance and skip_keys is None:
            object.__setattr__(new_data, provenance_key, dict(provenance))
        mark_prior_init_args(new_data, get_prior_init_args_mark(data))
    elif isinstance(data, list):
        new_data = [_recreate_branches(v, skip_keys) for v in data]
    return new_data


class Namespace(argparse.Namespace):
    """Extension of argparse's Namespace to support nesting and subscript access."""

    __slots__ = (provenance_key, prior_init_args_mark_key)  # outside __dict__, so that they are not seen as values

    def __init__(self, *args, **kwargs):
        """Initializer for Namespace instance.

        Initial values are given as keyword arguments, e.g.
        ``Namespace(name1=value1, name2=value2)``, or as a single positional
        ``Namespace`` or ``dict``.

        Raises:
            ValueError: If given positionals other than a single ``Namespace`` or ``dict``.
        """
        if len(args) == 0:
            super().__init__(**kwargs)
        else:
            if len(kwargs) != 0 or len(args) != 1 or not isinstance(args[0], (argparse.Namespace, dict)):
                raise ValueError("Expected a single positional parameter of type Namespace or dict.")
            for key, val in args[0].items() if isinstance(args[0], dict) else vars(args[0]).items():
                self[key] = val

    def _parse_key(self, key: str) -> tuple[str, "Namespace | None", str]:
        """Parses a key for the nested namespace.

        Args:
            key: The key that is being parsed.

        Returns:
            Tuple with three elements corresponding to:
            - The leaf key.
            - The parent namespace object.
            - The parent namespace key.

        Raises:
            KeyError: When given invalid key.
        """
        if not isinstance(key, str):
            raise NSKeyError(f"Key must be a string, got: {key!r}.")
        if " " in key:
            raise NSKeyError(f'Spaces not allowed in keys: "{key}".')
        key_split = split_key(key)
        if any(k == "" for k in key_split):
            raise NSKeyError(f'Empty nested key: "{key}".')
        leaf_key = add_clash_mark(key_split[-1])
        parent_ns: Namespace = self
        parent_key = ""
        if len(key_split) > 1:
            parent_key = ".".join(add_clash_mark(k) for k in key_split[:-1])
            for subkey in key_split[:-1]:
                if isinstance(parent_ns, dict):
                    # keys of a dict are its own, so they don't get a clash mark
                    if subkey not in parent_ns:
                        return leaf_key, None, parent_key
                    parent_ns = parent_ns[subkey]
                else:
                    subkey = add_clash_mark(subkey)
                    if not hasattr(parent_ns, subkey):
                        return leaf_key, None, parent_key
                    parent_ns = getattr(parent_ns, subkey)
                if parent_ns is not None and not isinstance(parent_ns, (Namespace, dict)):
                    return leaf_key, None, parent_key
            if isinstance(parent_ns, dict):
                leaf_key = key_split[-1]
        return leaf_key, parent_ns, parent_key

    def _parse_required_key(self, key: str) -> tuple[str, "Namespace", str]:
        """Same as _parse_key but raises KeyError if key not found."""
        leaf_key, parent_ns, parent_key = self._parse_key(key)
        if parent_ns is None or not _has_key(parent_ns, leaf_key):
            raise NSKeyError(f'Key "{key}" not found in namespace.')
        return leaf_key, parent_ns, parent_key

    def _create_nested_namespace(self, key: str) -> "Namespace":
        """Creates a nested namespace object.

        Args:
            key: The key where the nested namespace is created.

        Returns:
            The created nested namespace.
        """
        parent_ns = self
        for key in split_key(key):
            if not isinstance(getattr(parent_ns, key, None), Namespace):
                setattr(parent_ns, key, Namespace())
            parent_ns = getattr(parent_ns, key)

        return parent_ns

    def __setattr__(self, name: str, value: Any) -> None:
        """Sets an attribute to a possibly nested namespace."""
        if "." in name:
            self.__setitem__(name, value)
        else:
            name = add_clash_mark(name)
            super().__setattr__(name, value)
            source = value_source.get()
            if source is not None and name not in meta_keys:
                if not isinstance(value, Namespace):
                    _get_provenance_dict(self)[name] = source
                fill_provenance(value, source)

    def __setitem__(self, key: str, item: Any) -> None:
        """Sets an item to a possibly nested namespace."""
        leaf_key, parent_ns, parent_key = self._parse_key(key)
        if parent_ns is None:
            parent_ns = self._create_nested_namespace(parent_key)
        if isinstance(parent_ns, dict):
            parent_ns[leaf_key] = item
        else:
            setattr(parent_ns, leaf_key, item)

    def __getitem__(self, key: str) -> Any:
        """Gets an item from a possibly nested namespace."""
        leaf_key, parent_ns, _ = self._parse_required_key(key)
        if isinstance(parent_ns, dict):
            return parent_ns[leaf_key]
        return getattr(parent_ns, leaf_key)

    def __delitem__(self, key: str) -> None:
        """Deletes an item from a possibly nested namespace."""
        leaf_key, parent_ns, _ = self._parse_key(key)
        del parent_ns.__dict__[leaf_key]

    def __contains__(self, key: str) -> bool:
        """Checks if an item is set possibly in a nested namespace."""
        if not isinstance(key, str):
            return False
        try:
            leaf_key, parent_ns, _ = self._parse_required_key(key)
        except KeyError:
            return False
        if isinstance(parent_ns, dict):
            return leaf_key in parent_ns
        return leaf_key in parent_ns.__dict__

    def __bool__(self) -> bool:
        """Returns False if namespace is empty, otherwise True."""
        return bool(self.__dict__)

    def as_dict(self) -> dict[str, Any]:
        """Converts the nested namespaces into nested dictionaries."""
        return {del_clash_mark(key): _value_as_dict(val) for key, val in vars(self).items()}

    def as_flat(self) -> argparse.Namespace:
        """Converts the nested namespaces into a flat ``argparse.Namespace`` with dot-separated keys."""
        flat = argparse.Namespace()
        for key, val in self.items():
            setattr(flat, key, val)
        return flat

    def items(self, branches: bool = False, nested: bool = True) -> Iterator[tuple[str, Any]]:
        """Returns a generator of all leaf (key, value) items, optionally including branches.

        Args:
            branches: Whether to also include the nested namespaces.
            nested: Whether to include the items inside nested namespaces.
        """
        for key, val in vars(self).items():
            key = del_clash_mark(key)
            if isinstance(val, Namespace):
                if branches:
                    yield key, val
                if not nested:
                    continue
                for subkey, subval in val.items(branches):
                    yield key + "." + del_clash_mark(subkey), subval
            else:
                yield key, val

    def keys(self, branches: bool = False, nested: bool = True) -> Iterator[str]:
        """Returns a generator of all leaf keys, optionally including branches.

        Args:
            branches: Whether to also include the keys of nested namespaces.
            nested: Whether to include the keys inside nested namespaces.
        """
        for key, _ in self.items(branches=branches, nested=nested):
            yield key

    def values(self, branches: bool = False) -> Iterator[Any]:
        """Returns a generator of all leaf values, optionally including branches.

        Args:
            branches: Whether to also include the nested namespaces.
        """
        for _, val in self.items(branches):
            yield val

    def clone(self, with_meta: bool = True) -> "Namespace":
        """Creates a new copy of the nested namespace.

        Args:
            with_meta: Whether to include metadata keys in the copy.
        """
        return recreate_branches(self, skip_keys=None if with_meta else meta_keys)

    def update(self, value: "Namespace | Any", key: str | None = None, only_unset: bool = False) -> "Namespace":
        """Sets or replaces the items of a given namespace, or a single value in a given key.

        Args:
            value: A namespace to update multiple values or other type to set in a single key.
            key: Branch key where to set the value. Required if value is not a namespace.
            only_unset: Whether to only set values for keys not already in the namespace.

        Returns:
            The same namespace, updated.

        Raises:
            KeyError: If value is not a namespace and no key is given.
        """
        if not isinstance(value, Namespace):
            if not key:
                raise NSKeyError("Key is required if value not a Namespace.")
            if not only_unset or key not in self:
                self[key] = value
        else:
            if key and not isinstance(self.get(key), Namespace):
                self[key] = Namespace()
            prefix = key + "." if key else ""
            provenance = get_provenance(value, items=False)  # items in lists keep their own sources
            for subkey, subval in value.items(branches=True):
                if isinstance(subval, Namespace) and (subval or isinstance(self.get(prefix + subkey), Namespace)):
                    continue  # set via its leaves, or an empty branch where one already exists
                if not only_unset or prefix + subkey not in self:
                    self[prefix + subkey] = subval
                    _set_source(self, prefix + subkey, _resolve_implicit(provenance.get(subkey, value_source.get())))
        return self

    def get(self, key: str, default: Any = None) -> Any:
        """Returns the value for the given key if it exists, otherwise the default."""
        try:
            return self[key]
        except (KeyError, TypeError):
            return default

    def pop(self, key: str, default: Any = None) -> Any:
        """Removes the given key and returns its value if it exists, otherwise the default."""
        leaf_key, parent_ns, _ = self._parse_key(key)
        if not parent_ns:
            return default
        return parent_ns.__dict__.pop(leaf_key, default)


clash_names: set[str] = set(dir(Namespace)) - {provenance_key, prior_init_args_mark_key}
clash_mark = "\u200b"


def _value_as_dict(val):
    """Converts the namespaces nested in a value into dictionaries, including in containers."""
    if isinstance(val, Namespace):
        return val.as_dict()
    if isinstance(val, dict):
        return {k: _value_as_dict(v) for k, v in val.items()}
    if isinstance(val, list):
        return [_value_as_dict(v) for v in val]
    return val


def add_clash_mark(key: str) -> str:
    if key in clash_names:
        key = clash_mark + key
    return key


def del_clash_mark(key: str) -> str:
    if key[0] == clash_mark:
        key = key[1:]
    return key


def expand_dict(data: dict) -> Namespace:
    for key, val in data.items():
        if isinstance(val, dict) and all(isinstance(k, str) for k in val):
            data[key] = expand_dict(val)
    return Namespace(**data)


def dict_to_namespace(data: dict[str, Any]) -> Namespace:
    data = recreate_branches(data)
    return expand_dict(data)


def remove_meta(cfg: Namespace | dict):
    if cfg:
        cfg = recreate_branches(cfg, skip_keys=meta_keys)
    return cfg


def get_non_meta_sorted_keys(namespace: Namespace) -> list[str]:
    keys = [k for k in namespace.keys(branches=True) if not is_meta_key(k)]
    keys.sort(key=lambda x: -len(split_key(x)))
    return keys


def get_value_and_parent(namespace: Namespace, key: str) -> tuple[Any, Namespace, str]:
    leaf_key, parent_ns, _ = namespace._parse_required_key(key)
    return parent_ns[leaf_key], parent_ns, leaf_key


def _has_key(parent: Any, key: str) -> bool:
    if isinstance(parent, dict):
        return key in parent
    return hasattr(parent, key)


def _get_provenance_dict(namespace: Namespace) -> dict[str, ValueSource]:
    provenance = getattr(namespace, provenance_key, None)
    if provenance is None:
        provenance = {}
        object.__setattr__(namespace, provenance_key, provenance)
    return provenance


def mark_prior_init_args(namespace: Namespace, mode: str | None) -> None:
    """Marks a subclass spec with its prior_init_args, so that merging it treats the prior init_args the same."""
    if mode:
        object.__setattr__(namespace, prior_init_args_mark_key, mode)


def get_prior_init_args_mark(namespace: Any) -> str | None:
    return getattr(namespace, prior_init_args_mark_key, None)


def set_implicit_source(namespace: Namespace, key: str) -> None:
    """Marks a key as implicit, so that later it gets as source the one of the value that implied it."""
    _get_provenance_dict(namespace)[key] = implicit_source


def _resolve_implicit(source: ValueSource | None) -> ValueSource | None:
    """For an implicit source, the same with the source of the values being parsed as what implied it."""
    implied_by = value_source.get()
    if source is not implicit_source or implied_by is None:
        return source
    return source._replace(implied_by=implied_by)


def _set_source(namespace: Namespace, key: str, source: ValueSource | None) -> None:
    leaf_key, parent_ns, _ = namespace._parse_key(key)
    if source is None:
        (getattr(parent_ns, provenance_key, None) or {}).pop(leaf_key, None)
    elif isinstance(parent_ns, Namespace):
        _get_provenance_dict(parent_ns)[leaf_key] = source


def get_provenance(namespace: Namespace, items: bool = True) -> dict[str, ValueSource]:
    """Returns the sources of the leaf values of a namespace, as a flat dict.

    Args:
        namespace: The namespace from which to get the sources.
        items: Whether to include the namespaces in lists and dicts, e.g. ``opts[0].class_path``, instead of the
            source of the list or dict as a whole.
    """
    provenance: dict[str, ValueSource] = {}
    _collect_provenance(namespace, "", provenance, items)
    return provenance


def _collect_provenance(value: Any, key: str, provenance: dict[str, ValueSource], items: bool) -> None:
    if isinstance(value, Namespace):
        own = getattr(value, provenance_key, None) or {}
        for name, item in vars(value).items():
            if name in meta_keys:
                continue
            item_key = f"{key}.{del_clash_mark(name)}" if key else del_clash_mark(name)
            count = len(provenance)
            _collect_provenance(item, item_key, provenance, items)
            if name in own and not isinstance(item, Namespace) and len(provenance) == count:
                provenance[item_key] = own[name]
    elif items and isinstance(value, list):
        for num, item in enumerate(value):
            _collect_provenance(item, f"{key}[{num}]", provenance, items)
    elif items and isinstance(value, dict):
        for name, item in value.items():
            _collect_provenance(item, f"{key}.{name}", provenance, items)


def fill_provenance(value: Any, source: ValueSource) -> None:
    """Sets a source to the leaf values that don't have one yet, of a namespace or of namespaces in lists and dicts."""
    if isinstance(value, Namespace):
        provenance = _get_provenance_dict(value)
        for name, item in vars(value).items():
            if name in meta_keys:
                continue
            item_source = child_source(source, "." + del_clash_mark(name))
            if not isinstance(item, Namespace) and name not in provenance:
                provenance[name] = item_source
            elif provenance.get(name) is implicit_source:
                provenance[name] = implicit_source._replace(implied_by=item_source)
            fill_provenance(item, item_source)
    elif isinstance(value, (list, dict)):
        for name, item in enumerate(value) if isinstance(value, list) else value.items():
            if isinstance(item, (Namespace, list, dict)):
                fill_provenance(item, child_source(source, f"[{name}]" if isinstance(value, list) else f".{name}"))


def replace_provenance(value: Any, source: ValueSource) -> None:
    """Sets a source to all leaf values of a namespace, e.g. of a link, with each previous source as what implied it."""
    if isinstance(value, Namespace):
        provenance = _get_provenance_dict(value)
        for name, item in vars(value).items():
            if name in meta_keys:
                continue
            if not isinstance(item, Namespace):
                provenance[name] = source._replace(implied_by=provenance.get(name, source.implied_by))
            replace_provenance(item, source)
    elif isinstance(value, (list, dict)):
        for item in value if isinstance(value, list) else value.values():
            replace_provenance(item, source)


def copy_provenance(source: Namespace, target: Namespace, key: str | None = None) -> None:
    """Copies the sources of the leaf values of a namespace to the same leaves of another one."""
    source_provenance = getattr(source, provenance_key, None) or {}
    target_provenance = _get_provenance_dict(target)
    for name, value in vars(source).items():
        if key is not None and name != key:
            continue
        target_value = target.__dict__.get(name)
        if isinstance(value, Namespace):
            if isinstance(target_value, Namespace) and target_value is not value:
                copy_provenance(value, target_value)
        elif name in source_provenance and name in target.__dict__:
            target_provenance[name] = source_provenance[name]


def child_source(source: ValueSource, suffix: str) -> ValueSource:
    """The source narrowed to a child key, e.g. suffix ".name" or "[0]", only needed for config file line numbers."""
    if source.mode is None:
        return source
    return source._replace(key=((source.key or "") + suffix).lstrip("."))
