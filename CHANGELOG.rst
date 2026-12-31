Changelog
=========

All notable changes to this project will be documented in this file. Versions
follow `Semantic Versioning <https://semver.org/>`__
(``<major>.<minor>.<patch>``). Backward incompatible (breaking) changes will
only be introduced in major versions with advance notice in the **Deprecated**
section of releases.

The semantic versioning only considers the public API as described in
:ref:`api-ref`. Components not mentioned in :ref:`api-ref` or different import
paths are considered internals and can change in minor and patch releases.


v5.0.0 (unreleased)
-------------------

Added
^^^^^
- Pydantic models configured with ``extra`` as ``"allow"`` or ``"ignore"`` now
  accept keys that are not in their signature, which are forwarded to the model
  on instantiation (`#732
  <https://github.com/mauvilsa/jsonargparse/pull/732>`__).
- Support for methods and ``__init__`` defined with ``functools.partialmethod``,
  both for adding their parameters and as import paths of callables (`#665
  <https://github.com/mauvilsa/jsonargparse/pull/665>`__).
- Parsing now keeps track of where each value came from. Errors due to a given
  value say so, e.g. ``Source: config file config.yaml:3`` followed by that line
  of the file, and the new ``provenance`` flag of the print config argument adds
  it as comments (`#975 <https://github.com/mauvilsa/jsonargparse/pull/975>`__,
  `#1001 <https://github.com/mauvilsa/jsonargparse/pull/1001>`__, `#1025
  <https://github.com/mauvilsa/jsonargparse/pull/1025>`__).
- New ``docstrings`` and ``typeshed`` extras, which install individually the
  respective optional dependencies of the ``signatures`` extra (`#988
  <https://github.com/mauvilsa/jsonargparse/pull/988>`__).
- Support for ``*args`` in signatures, added as a list argument named like the
  parameter, or a positional with ``as_positional=True``. The AST resolver now
  also follows a ``*args`` forwarded without ``**kwargs`` or to a callable that
  has its own ``*args``, ignoring uses in guard clauses, i.e. ones that reject
  values (`#986 <https://github.com/mauvilsa/jsonargparse/pull/986>`__, `#1055
  <https://github.com/mauvilsa/jsonargparse/pull/1055>`__).
- New ``instantiate`` parameter of ``add_function_arguments`` and
  ``add_method_arguments``, and links applied on instantiate can target the
  parameters of these groups (`#986
  <https://github.com/mauvilsa/jsonargparse/pull/986>`__).
- New ``__include__`` key accepted at any level of a config, which merges into
  it the configs that it gives, so that a config can be composed from others.
  Enabled with the new ``config_include_enabled`` of ``set_parsing_settings``
  (`#990 <https://github.com/mauvilsa/jsonargparse/pull/990>`__).
- Support for ``TypeAliasType`` aliases whose value is a string, e.g.
  ``TypeAliasType("Json", "str | list[Json]")``, evaluated in the module that
  defines the alias (`#991
  <https://github.com/mauvilsa/jsonargparse/pull/991>`__).
- Support for PEP 661 sentinels as types, e.g. ``x: int | MISSING = MISSING``,
  which only accept the sentinel given as its import path (`#991
  <https://github.com/mauvilsa/jsonargparse/pull/991>`__).
- New ``allow_abbrev`` setting in ``set_parsing_settings`` and
  ``JSONARGPARSE_ALLOW_ABBREV`` environment variable, to accept abbreviated
  options in parsers not given ``allow_abbrev`` (`#993
  <https://github.com/mauvilsa/jsonargparse/pull/993>`__).
- Support for ``datetime``, ``date`` and ``time`` (ISO 8601), ``re.Pattern``
  (str only) and ``Fraction`` types (`#1002
  <https://github.com/mauvilsa/jsonargparse/pull/1002>`__).
- New ``json_or_yaml`` parser mode, which parses as JSON and if that fails as
  YAML (`#1004 <https://github.com/mauvilsa/jsonargparse/pull/1004>`__).
- Support for ``Counter``, ``ChainMap`` and ``Iterator`` (a list until
  instantiation) types, and for fields of dataclass-like types typed
  ``Final[X]`` or ``InitVar[X]``, parsed as ``X``. Previously these were not
  validated (`#1007 <https://github.com/mauvilsa/jsonargparse/pull/1007>`__).
- New ``extension_or_*`` parser modes, e.g. ``extension_or_yaml``, which load
  each config file in the format given by its extension, and otherwise as the
  given mode. Jsonnet files are only accepted with ``extension_or_jsonnet``
  (`#1021 <https://github.com/mauvilsa/jsonargparse/pull/1021>`__, `#1056
  <https://github.com/mauvilsa/jsonargparse/pull/1056>`__).
- Config file paths accept a ``#key.path`` suffix to parse only that part of the
  file, e.g. ``pyproject.toml#tool.myapp``, in default config files, the config
  argument and ``parse_path``. Default config files without the key are skipped
  (`#1022 <https://github.com/mauvilsa/jsonargparse/pull/1022>`__).
- ``shtab`` zsh completion scripts now show the expected type of values, like
  the bash scripts do, and list without inserting the choices of types that
  accept other values, e.g. ``null`` for ``int | None`` (`#1024
  <https://github.com/mauvilsa/jsonargparse/pull/1024>`__).
- Parameter descriptions from ``Annotated[..., Doc("...")]``, e.g.
  ``typing_extensions.Doc`` or any compatible ``Doc``, which take precedence
  over docstrings (`#1030
  <https://github.com/mauvilsa/jsonargparse/pull/1030>`__).
- New ``parse_attribute_doc_comments`` parsing setting, to get descriptions of
  class attributes from Sphinx style ``#:`` comments, which doesn't require
  ``docstring-parser`` (`#1032
  <https://github.com/mauvilsa/jsonargparse/pull/1032>`__).
- Support for ``docstring-parser`` 1.0, with which a malformed part of a
  docstring no longer discards the descriptions in the rest of it (`#1090
  <https://github.com/mauvilsa/jsonargparse/pull/1090>`__).

Fixed
^^^^^
- Parsing a list took time quadratic in its number of items (`#975
  <https://github.com/mauvilsa/jsonargparse/pull/975>`__).
- ``shtab`` bash completions not listing the choices on ``<TAB><TAB>`` when
  nothing has been typed and the type accepts values other than the choices,
  e.g. ``int | SomeEnum`` (`#976
  <https://github.com/mauvilsa/jsonargparse/pull/976>`__).
- Secrets in a config read from a URL or fsspec being requested as relative path
  from the remote, leaking the secret. Types that include ``SecretStr`` in a
  union now only resolve relative paths locally (`#977
  <https://github.com/mauvilsa/jsonargparse/pull/977>`__).
- Subcommand aliases, given in command line or config, were set in the namespace
  instead of the subcommand name, and were accepted by the ``jsonschema``
  completion. A config that has settings for both a subcommand name and one of
  its aliases now fails, instead of one of them being silently discarded (`#978
  <https://github.com/mauvilsa/jsonargparse/pull/978>`__).
- Loading a config file failed if its directory was removed while loading, and
  loading config files concurrently in threads resolved relative paths against
  the wrong directory (`#979
  <https://github.com/mauvilsa/jsonargparse/pull/979>`__).
- Relative paths in a config file reached through a symlinked directory got the
  symlink resolved (`#979
  <https://github.com/mauvilsa/jsonargparse/pull/979>`__).
- A parse error was masked by a ``FileNotFoundError`` when the working directory
  had been removed while parsing (`#979
  <https://github.com/mauvilsa/jsonargparse/pull/979>`__).
- ``from_config`` failed to resolve ``import`` statements in a jsonnet config
  given as a relative path with a directory, e.g. ``sub/config.jsonnet`` (`#979
  <https://github.com/mauvilsa/jsonargparse/pull/979>`__).
- Links applied on instantiate not validating the type of the value set on the
  target (`#982 <https://github.com/mauvilsa/jsonargparse/pull/982>`__).
- Type errors for values set by links not identifying the link (`#982
  <https://github.com/mauvilsa/jsonargparse/pull/982>`__).
- ``link_arguments`` raising ``AttributeError`` when the target is a class group
  added with ``instantiate=False`` (`#982
  <https://github.com/mauvilsa/jsonargparse/pull/982>`__).
- Required ``init_args`` parameters that are the target of a link included in
  the parsed namespace with a ``None`` value (`#982
  <https://github.com/mauvilsa/jsonargparse/pull/982>`__).
- Value of a link target not removed from a given default (`#982
  <https://github.com/mauvilsa/jsonargparse/pull/982>`__).
- Instantiate links failing when the value set on a subclass target is a class
  path dict (`#982 <https://github.com/mauvilsa/jsonargparse/pull/982>`__).
- After a ``parse_args`` call, ``parse_object`` and ``parse_string`` with
  ``defaults=False`` incorrectly adding the defaults of subclass ``init_args``
  (`#983 <https://github.com/mauvilsa/jsonargparse/pull/983>`__).
- ``--print_config`` failing when a required subcommand is not given, unlike
  other required arguments (`#984
  <https://github.com/mauvilsa/jsonargparse/pull/984>`__).
- ``instantiate``, ``auto_cli`` and ``from_config`` failing when a signature has
  positional-only parameters (`#986
  <https://github.com/mauvilsa/jsonargparse/pull/986>`__).
- AST resolver failing for a method whose ``self`` is positional-only (`#986
  <https://github.com/mauvilsa/jsonargparse/pull/986>`__).
- A typed positional with ``nargs="*"`` set in a config file being reset to
  empty when no values for it are given in the command line (`#986
  <https://github.com/mauvilsa/jsonargparse/pull/986>`__).
- A positional-only parameter that has a default being required, even though the
  call can omit it (`#986
  <https://github.com/mauvilsa/jsonargparse/pull/986>`__).
- Parse errors logged multiple times when raised from a nested parse, e.g. an
  invalid value in a config given as argument (`#989
  <https://github.com/mauvilsa/jsonargparse/pull/989>`__).
- Subcommand parsers not logging when the logger of the parent parser is set
  after adding the subcommands (`#989
  <https://github.com/mauvilsa/jsonargparse/pull/989>`__).
- The ``jsonschema`` completion described the init parameters of a class as
  accepted by the first argument that has it, e.g. for other arguments that
  ``skip`` different parameters of the class (`#990
  <https://github.com/mauvilsa/jsonargparse/pull/990>`__).
- A config file given as value of a subclass type failing with ``Config file
  loop detected`` instead of the actual error, e.g. an invalid ``class_path``
  (`#990 <https://github.com/mauvilsa/jsonargparse/pull/990>`__).
- Dataclasses with ``init=False`` and a hand-written ``__init__`` getting the
  parameter types from the fields instead of from ``__init__``, so parameters
  that are not fields stayed unresolved and valid defaults were rejected (`#991
  <https://github.com/mauvilsa/jsonargparse/pull/991>`__).
- Recursive type aliases, e.g. ``type Json = int | list[Json]``, failing with
  ``RecursionError`` (`#991
  <https://github.com/mauvilsa/jsonargparse/pull/991>`__).
- Sentinel defaults, e.g. ``UNSET`` for ``x: int | UnsetType = UNSET``, shown in
  the help as ``<UnsetType object at 0x...>``, and failing to serialize when the
  sentinel is not defined in the module of its class (`#991
  <https://github.com/mauvilsa/jsonargparse/pull/991>`__).
- ``TypedDict`` with ``extra_items`` (PEP 728) rejecting the keys it doesn't
  declare, failing with ``Unexpected keys`` instead of validating them against
  the ``extra_items`` type (`#1000
  <https://github.com/mauvilsa/jsonargparse/pull/1000>`__).
- ``jsonnet`` parser mode hiding Jsonnet evaluation errors when the config also
  parses as YAML, e.g. ``{"a": error "boom"}`` giving ``a`` the string ``error
  "boom"`` (`#1004 <https://github.com/mauvilsa/jsonargparse/pull/1004>`__).
- Variadic tuples, e.g. ``tuple[int, *Ts]`` or ``tuple[int, *tuple[str, ...]]``,
  and ``*args: *Ts`` failing with ``The code should never reach here`` (python
  3.10: ``Unable to add parameter``) or validated as having a fixed number of
  elements. Now they are unvalidated (`#1007
  <https://github.com/mauvilsa/jsonargparse/pull/1007>`__).
- Signature parameters with an unhashable type, e.g. ``P.args`` of a
  ``ParamSpec``, failing with ``unhashable type`` instead of being unvalidated
  (`#1007 <https://github.com/mauvilsa/jsonargparse/pull/1007>`__).
- A subclass spec with ``init_args`` whose ``class_path`` is the import path of
  an instance of the type giving that instance and silently ignoring the
  ``init_args`` (`#1007
  <https://github.com/mauvilsa/jsonargparse/pull/1007>`__).
- ``dict`` arguments with a ``Counter`` default parsed as an empty ``Counter``
  (`#1007 <https://github.com/mauvilsa/jsonargparse/pull/1007>`__).
- With ``parse_optionals_as_positionals=True``, an unrecognized option, e.g.
  ``--mistake value``, either silently set as the value of an optional or
  failing with a type error of that optional, and values after ``--`` that
  look like options rejected as unrecognized (`#1009
  <https://github.com/mauvilsa/jsonargparse/pull/1009>`__).
- An exception raised by the ``__init__`` of a class, reported on
  instantiation as the value not validating against any of the union subtypes,
  e.g. of a parameter ``opt: Base = None``, or if an ``ImportError``,
  ``AttributeError`` or ``AssertionError``, as a problem with the given
  class_path, instead of being raised as is (`#1015
  <https://github.com/mauvilsa/jsonargparse/pull/1015>`__).
- ``Enum`` types given a list value failing with ``unhashable type`` instead of
  saying which are the members (`#1015
  <https://github.com/mauvilsa/jsonargparse/pull/1015>`__).
- ``set_parsing_settings`` with only one of ``config_read_mode_urls_enabled`` or
  ``config_read_mode_fsspec_enabled`` silently disabling the other mode if
  enabled earlier (`#1017
  <https://github.com/mauvilsa/jsonargparse/pull/1017>`__).
- ``ActionJsonnet.parse`` given a ``Path`` failing with ``TypeError: 'Path'
  object is not callable`` (`#1017
  <https://github.com/mauvilsa/jsonargparse/pull/1017>`__).
- Denied import path errors for objects defined elsewhere, e.g. ``io.StringIO``
  defined in ``_io``, only showing the defining path, as if it was the one
  imported, and not saying which path to allow (`#1020
  <https://github.com/mauvilsa/jsonargparse/pull/1020>`__).
- Plain text files listing paths failing with an unclear ``Expected type ... Got
  value`` error when the file is not in the working directory or a listed path
  does not exist. Also, a file listing a single existing file giving the lines
  of that file instead (`#1023
  <https://github.com/mauvilsa/jsonargparse/pull/1023>`__).
- ``add_argument`` with ``sub_configs=True`` and a class type not accepting
  sub-config files for the parameters of nested classes, failing with
  ``Unexpected import path format`` (`#1023
  <https://github.com/mauvilsa/jsonargparse/pull/1023>`__).
- ``shtab`` zsh completion script generation failing with ``TypeError: vars()
  argument must have __dict__ attribute`` for parsers with subcommands added
  without ``help`` (`#1024
  <https://github.com/mauvilsa/jsonargparse/pull/1024>`__).
- Subclasses denied by ``import_path_denylist`` were listed as known subclasses
  in the help, in parse errors and in shell completions, and made the
  ``jsonschema`` completion fail with ``ImportDenied`` (`#1026
  <https://github.com/mauvilsa/jsonargparse/pull/1026>`__).
- Unknown keys with an empty mapping as value, e.g. a misspelled ``key: {}`` in
  a config file or in the fields of a dataclass, silently ignored instead of
  failing with ``Option ... is not accepted`` (`#1029
  <https://github.com/mauvilsa/jsonargparse/pull/1029>`__).
- ``Callable`` and callable ``Protocol`` types that return a ``Protocol`` failed
  with ``Expected 'X' to be a subclass of ...`` for classes that implement the
  protocol, and with ``Expected 'X' to be a function that returns ...`` for
  functions that return it. Also, a default like ``lambda p: Impl(p, lr=0.5)``
  or ``Impl(lr=0.5)`` for such a type or a plain ``Protocol`` stayed unresolved,
  rather than becoming a ``class_path`` with ``init_args`` (`#1033
  <https://github.com/mauvilsa/jsonargparse/pull/1033>`__).
- ``Callable`` and callable ``Protocol`` types accepted an abstract class when
  parsing, which then failed with a ``TypeError`` on instantiation or when
  calling the factory, instead of failing with a parse error (`#1033
  <https://github.com/mauvilsa/jsonargparse/pull/1033>`__).
- A default like ``lambda p: Impl(p, lr=0.5)`` for a callable ``Protocol`` type,
  or like ``lambda p, lr: Impl(p, lr)`` for an ``Optional[Callable]`` with more
  than one parameter, stayed unresolved. Dumping the config showed ``Unable to
  serialize instance`` and overriding its ``init_args`` failed (`#1034
  <https://github.com/mauvilsa/jsonargparse/pull/1034>`__).
- A ``Callable`` default like ``lambda p: Impl(p[::-1], lr=0.5)``, whose call
  changes, drops or reorders the lambda's arguments, was resolved to a
  ``class_path`` with ``init_args``. The factory then called ``Impl`` with the
  arguments as given, e.g. not reversed, or failed for a dropped one (`#1034
  <https://github.com/mauvilsa/jsonargparse/pull/1034>`__).
- Config files were saved and read with the locale encoding instead of UTF-8, so
  on Windows ``save`` failed for characters outside the code page and UTF-8
  config files were misread (`#1035
  <https://github.com/mauvilsa/jsonargparse/pull/1035>`__).
- Parsing nested subclass values, of classes and of dataclasses with subclasses
  enabled, took time exponential in the depth of nesting, so that a few levels
  could take minutes (`#1036
  <https://github.com/mauvilsa/jsonargparse/pull/1036>`__, `#1040
  <https://github.com/mauvilsa/jsonargparse/pull/1040>`__).
- ``timedelta`` values with trailing text after a valid duration, e.g. ``1:2:3
  trailing``, being accepted with the trailing text silently ignored (`#1039
  <https://github.com/mauvilsa/jsonargparse/pull/1039>`__).
- Subclass values inside tuples, or inside lists of lists, were missing the
  defaults of their ``init_args`` in ``--print_config`` and ``dump`` output
  (`#1040 <https://github.com/mauvilsa/jsonargparse/pull/1040>`__).
- Parsing lists with many items was slow, e.g. a list of 200k integers took
  about 12 seconds (`#1041
  <https://github.com/mauvilsa/jsonargparse/pull/1041>`__).
- Since v4.52.0, a class whose instances implement a protocol with a
  ``__call__`` that returns a class was rejected, and a protocol whose
  ``__call__`` has no return annotation rejected all classes and functions
  (`#1043 <https://github.com/mauvilsa/jsonargparse/pull/1043>`__).
- With ``instantiate_subclass_spec_in_any=True``, when the constructor of a
  class given as a subclass spec for ``Any`` raised an exception,
  ``instantiate`` didn't fail and the code got a ``Namespace`` (`#1047
  <https://github.com/mauvilsa/jsonargparse/pull/1047>`__).
- In a union, a value could be dumped by a subtype that it is not of, so the
  dump loaded back as a different value. With ``unset_sentinel=True``, ``None``
  in e.g. ``Optional[Path]``, ``Optional[timedelta]`` or ``Optional[Callable]``
  was dumped as text instead of ``null``. In ``Union[MyType, int]`` with
  ``MyType`` registered with ``register_type``, an ``int`` was dumped by the
  serializer of ``MyType`` (`#1044
  <https://github.com/mauvilsa/jsonargparse/pull/1044>`__).
- ``null`` in the command line for ``Optional[os.PathLike]`` gave the string
  ``"None"`` instead of ``None`` (`#1044
  <https://github.com/mauvilsa/jsonargparse/pull/1044>`__).
- A class given as default of a callable type that returns a class, e.g.
  ``Callable[..., Base]``, was dumped as an import path without its
  ``init_args`` when in a union or in a dataclass default, and was rejected
  when defined in a function (`#1045
  <https://github.com/mauvilsa/jsonargparse/pull/1045>`__).
- Strings that the yaml loader reads as numbers, e.g. ``1e2`` or ``1.5e2``,
  were dumped without quotes, so loading the dump back, e.g. a
  ``--print_config`` output, gave a float or failed for a ``str`` type (`#1049
  <https://github.com/mauvilsa/jsonargparse/pull/1049>`__).
- Types from modules with non-ASCII names were shown in help with part of the
  module path, e.g. ``módulo.Genérico[int]`` instead of ``Genérico[int]``
  (`#1050 <https://github.com/mauvilsa/jsonargparse/pull/1050>`__).
- ``Decimal`` values given as a float in a config, e.g. ``decimal: 0.1``, got
  the digits of the float's binary representation,
  ``0.1000000000000000055511151231257827021181583404541015625``, instead of the
  number as written, as when given in the command line (`#1053
  <https://github.com/mauvilsa/jsonargparse/pull/1053>`__).
- Setting a ``Namespace`` key inside a dict value, e.g. ``cfg["d.items"] = 1``,
  stored the key with an invisible ``\u200b`` prefix when its name matched a
  ``Namespace`` method, and replaced the dict with a ``Namespace`` when such a
  key was an existing branch, e.g. ``cfg["d.get.x"] = 1`` (`#1054
  <https://github.com/mauvilsa/jsonargparse/pull/1054>`__).
- Sub-config files that fail to parse, for types like ``dict[str, int]``,
  reported as ``Expected a path but ... is either not accessible or invalid``,
  without the syntax error (`#1057
  <https://github.com/mauvilsa/jsonargparse/pull/1057>`__).
- ``parser_mode="omegaconf"`` without ``omegaconf`` installed only failing when
  parsing, with just ``'omegaconf'`` as error message (`#1057
  <https://github.com/mauvilsa/jsonargparse/pull/1057>`__).
- An invalid subcommand name in a config failing with ``AttributeError:
  'NoneType' object has no attribute ...``, and in an environment variable
  reported as not provided, or ignored if the subcommand is not required
  (`#1057 <https://github.com/mauvilsa/jsonargparse/pull/1057>`__).
- For ``list[<path_type>]`` with ``sub_configs=True``, appending the path of a
  file, e.g. ``--files+ image.png``, failed with ``'utf-8' codec can't decode
  byte`` for a binary file, and for a config file containing a list of paths,
  appended these instead of the given path (`#1059
  <https://github.com/mauvilsa/jsonargparse/pull/1059>`__).
- A binary file given where a sub-config is expected failed with ``'utf-8' codec
  can't decode byte`` without saying which file, or with ``function takes
  exactly 5 arguments (1 given)`` (`#1059
  <https://github.com/mauvilsa/jsonargparse/pull/1059>`__).
- A config with both ``list`` and ``list+`` ignored ``list``, e.g. ``{"list":
  [1], "list+": [2]}`` gave ``[2]`` instead of ``[1, 2]`` (`#1059
  <https://github.com/mauvilsa/jsonargparse/pull/1059>`__).
- A dataclass instance given as default failed parsing with ``Option '...' is
  not accepted`` when it has attributes that are not init fields, e.g. a
  ``flax.linen.Module``, or with a ``TypeError`` when it uses ``slots=True``
  (`#1062 <https://github.com/mauvilsa/jsonargparse/pull/1062>`__).
- A pydantic or attrs instance given as default lost, without any error, the
  values of fields that ``__init__`` accepts under another name, i.e. an
  ``alias`` or an attrs private ``_name`` field, getting the class defaults
  instead (`#1062 <https://github.com/mauvilsa/jsonargparse/pull/1062>`__).
- A dataclass or pydantic instance given as default with a tuple or dict of
  instances in a field was dumped as ``Unable to serialize instance`` (`#1062
  <https://github.com/mauvilsa/jsonargparse/pull/1062>`__).
- A value given to a type that accepts sub-configs and strings, e.g.
  ``Union[MyClass, str]``, became the content of the file it named when this
  was a plain text file, instead of keeping the path (`#1064
  <https://github.com/mauvilsa/jsonargparse/pull/1064>`__).
- Errors about a config that is not a mapping, e.g. a plain text file named by
  a config, showed the content of the file, and debug logs included the full
  content of each config file parsed (`#1064
  <https://github.com/mauvilsa/jsonargparse/pull/1064>`__).
- A subscripted ``MappingProxyType``, e.g. ``MappingProxyType[str, int]``, gave
  the unparsed string as value when used as an argument type, was rejected as
  unsupported in e.g. ``Optional``, and in signatures accepted any value.
  Without subscript, a ``MappingProxyType`` instance as default was rejected
  (`#1065 <https://github.com/mauvilsa/jsonargparse/pull/1065>`__).
- Files saved as UTF-8 with a byte order mark, as some Windows editors do,
  failed to parse for configs with ``parser_mode`` ``"json"`` or ``"toml"``, and
  for lists of paths (`#1066
  <https://github.com/mauvilsa/jsonargparse/pull/1066>`__, `#1068
  <https://github.com/mauvilsa/jsonargparse/pull/1068>`__).
- Options with type ``float`` rejected ``inf``, ``infinity`` and ``nan``, which
  argparse accepts. As a consequence, ``Union[float, str]`` now gives a float
  for these values (`#1067
  <https://github.com/mauvilsa/jsonargparse/pull/1067>`__).
- Options of type ``Decimal``, ``Fraction`` or ``timedelta`` failed with a
  traceback instead of a parsing error for values like ``abc``, ``1/0`` or a too
  large ``timedelta``. The default ``deserializer_exceptions`` of
  ``register_type`` now includes ``ArithmeticError`` (`#1073
  <https://github.com/mauvilsa/jsonargparse/pull/1073>`__).
- ``null`` in command line options nested in more than one class, e.g.
  ``--model.encoder.name=null``, parsed as the string ``"None"`` or rejected,
  e.g. for ``Optional[int]``. Also ``null`` inside a list or dict given to such
  options (`#1071 <https://github.com/mauvilsa/jsonargparse/pull/1071>`__).
- Strings nested in a list or dict given to type ``Any``, e.g. ``"off"``,
  ``"null"`` or ``"1e2"``, were parsed as other types when printing or saving a
  config (`#1082 <https://github.com/mauvilsa/jsonargparse/pull/1082>`__).
- Options of type ``Deque`` lost their previous items when appending, e.g.
  ``--deque+=3``, or when setting a parameter of the last item, e.g.
  ``--deque.param=3`` (`#1080
  <https://github.com/mauvilsa/jsonargparse/pull/1080>`__).
- Adding a subscripted generic dataclass, e.g. ``Data[int]``, to a parser failed
  with ``AttributeError: __dataclass_fields__`` when one of its fields had a
  ``default_factory`` (`#1078
  <https://github.com/mauvilsa/jsonargparse/pull/1078>`__).
- ``FromConfigMixin`` classes with ``__from_config_init_defaults__`` getting
  wrong ``__init__`` defaults, or parameters with a default becoming required,
  when ``__init__`` had required keyword-only or positional-only parameters
  (`#1085
  <https://github.com/mauvilsa/jsonargparse/pull/1085>`__).
- Parsing failed with ``Expected config to be a mapping`` when a default config
  file had only comments or ``---`` (`#1069
  <https://github.com/mauvilsa/jsonargparse/pull/1069>`__).
- Classes and functions rejected as not implementing a protocol when a method
  returned ``None`` and only one of the two had string annotations, e.g. due to
  ``from __future__ import annotations``, or when the protocol was subscripted
  with ``None`` (`#1092
  <https://github.com/mauvilsa/jsonargparse/pull/1092>`__).
- ``ActionJsonSchema`` rejected valid values that are not objects, e.g. ``null``
  for type ``["object", "null"]``, when the schema had property defaults. Invalid
  values could also fail with an unclear ``AttributeError`` (`#1077
  <https://github.com/mauvilsa/jsonargparse/pull/1077>`__).

Changed
^^^^^^^
- Integers follow ``int(x, 0)``: the base is taken from the prefix, so ``0o755``
  is the octal spelling, and a leading zero is an error, for ``int``, for
  restricted number types and for ``dict`` keys typed as ``int``. In
  ``parser_mode="json"`` numbers remain decimal only, so a leading zero is read
  as decimal there. Untyped ``0o755`` now loads as the number 493 instead of the
  string (`#1088 <https://github.com/mauvilsa/jsonargparse/pull/1088>`__).
- The print config argument now defaults to ``--print_<config_arg_name>``,
  instead of always being ``--print_config`` (`#969
  <https://github.com/mauvilsa/jsonargparse/pull/969>`__).
- ``instantiate_subclass_spec_in_any`` now defaults to ``False``, so a subclass
  spec given for a type that accepts any value is kept as is, instead of being
  imported and instantiated (`#969
  <https://github.com/mauvilsa/jsonargparse/pull/969>`__, `#1047
  <https://github.com/mauvilsa/jsonargparse/pull/1047>`__).
- Import paths denied by ``import_path_denylist`` now always fail, instead of
  only failing when ``import_path_denylist`` or ``import_path_allowlist`` is
  given a value (`#969 <https://github.com/mauvilsa/jsonargparse/pull/969>`__).
- In the add signature methods, a parameter with an ``Optional`` type and no
  default is now required, and with ``fail_untyped=False`` a required parameter
  without a type annotation now gets type ``Untyped`` and stays required,
  instead of both becoming optional with default ``None`` (`#969
  <https://github.com/mauvilsa/jsonargparse/pull/969>`__).
- A config that has multiple subcommand settings now requires the subcommand to
  be given explicitly, instead of taking the first one (`#969
  <https://github.com/mauvilsa/jsonargparse/pull/969>`__).
- Config objects always include metadata, i.e. ``clone(with_meta=False)`` is now
  the only way to strip it (`#969
  <https://github.com/mauvilsa/jsonargparse/pull/969>`__).
- ``pyyaml`` is no longer a required dependency, install the ``yaml`` extra to
  have it. Without it, using ``yaml`` raises an informative ``ImportError``
  (`#970 <https://github.com/mauvilsa/jsonargparse/pull/970>`__).
- The ``json`` dump format is now indented, so that the print config argument
  gives a more readable output. Use the new ``json_compact`` format for the
  previous single line output (`#970
  <https://github.com/mauvilsa/jsonargparse/pull/970>`__).
- The ``yaml`` dump format now writes multi-line strings as literal blocks, i.e.
  ``|``, instead of escaping the line breaks (`#972
  <https://github.com/mauvilsa/jsonargparse/pull/972>`__).
- The ``toml`` extra now installs the maintained ``tomli-w`` for writing and
  ``tomli`` for reading in python 3.10, instead of the unmaintained ``toml``
  package. Dumped toml arrays are now multi-line (`#973
  <https://github.com/mauvilsa/jsonargparse/pull/973>`__).
- The ``comments`` flag of the print config argument is now always accepted and
  listed in the help, and fails with an informative error when ``ruamel.yaml``
  is not installed (`#975
  <https://github.com/mauvilsa/jsonargparse/pull/975>`__).
- Relative paths in config files are now resolved without changing the process
  working directory (`#979
  <https://github.com/mauvilsa/jsonargparse/pull/979>`__).
- ``dict_kwargs`` in a subclass spec is now restricted to classes that have a
  ``**kwargs`` the parameter resolvers are unable to resolve, which is noted in
  the class help. For other classes, a ``dict_kwargs`` key that is not a
  parameter of the class fails, instead of being silently ignored or only
  noticed as a ``TypeError`` when the class is instantiated. Resolved parameters
  are meant to be given in ``init_args``, and the ``jsonschema`` completion type
  only describes them there, see :ref:`unresolved-parameters` (`#981
  <https://github.com/mauvilsa/jsonargparse/pull/981>`__).
- Defaults are now always normalized. Invalid defaults still only fail when
  ``validate_defaults`` is enabled (`#983
  <https://github.com/mauvilsa/jsonargparse/pull/983>`__).
- A ``types.ModuleType`` value given as a module object is now normalized to its
  import path, instead of only being normalized when given as a default (`#983
  <https://github.com/mauvilsa/jsonargparse/pull/983>`__).
- ``instantiate`` now replaces a group added by ``add_function_arguments`` or
  ``add_method_arguments`` by a ``functools.partial`` with the arguments bound,
  or by an ``operator.methodcaller`` for a method that is called with an
  instance, instead of keeping the parsed namespace (`#986
  <https://github.com/mauvilsa/jsonargparse/pull/986>`__).
- ``add_subcommands`` now raises an error when the parser already has a
  positional that accepts a variable number of values, since argparse parses
  this combination incorrectly, e.g. taking the subcommand name as one of the
  values (`#986 <https://github.com/mauvilsa/jsonargparse/pull/986>`__).
- The ``jsonschema`` completion now has in ``$defs`` the schema of the
  ``$schema`` key and one definition per known subclass, named by its import
  path, so that parts of the schema can be referenced from other schemas (`#990
  <https://github.com/mauvilsa/jsonargparse/pull/990>`__).
- ``from_config`` now fails with ``ArgumentError`` for an invalid config,
  including a missing required parameter, instead of ``TypeError`` or
  ``ImportDenied`` (`#990
  <https://github.com/mauvilsa/jsonargparse/pull/990>`__).
- ``allow_abbrev`` now defaults to ``False``, so abbreviated options, e.g.
  ``--max`` for ``--max_epochs``, fail instead of being expanded (`#993
  <https://github.com/mauvilsa/jsonargparse/pull/993>`__).
- ``parser_mode`` now defaults to the new ``json_or_yaml`` mode instead of
  ``yaml``, so values are parsed as JSON and only if that fails as YAML, which
  without the ``yaml`` extra makes YAML configs fail. Load errors now say which
  format failed to parse, and for YAML files without the extra, how to install
  it (`#1004 <https://github.com/mauvilsa/jsonargparse/pull/1004>`__, `#1057
  <https://github.com/mauvilsa/jsonargparse/pull/1057>`__).
- ``Hashable`` and ``Sized`` are now value types instead of subclass types: a
  value is accepted if it is hashable or has a length, the config schema
  describes the accepted values, a list given for ``Hashable`` becomes a tuple,
  and ``Sized`` rejects subclass specs (`#1007
  <https://github.com/mauvilsa/jsonargparse/pull/1007>`__).
- YAML values that look like base 60 numbers, e.g. ``10:30``, are now loaded as
  strings, as in YAML 1.2, instead of as numbers, which prevented parsing them
  as ``datetime.time`` (`#1008
  <https://github.com/mauvilsa/jsonargparse/pull/1008>`__).
- With ``parse_optionals_as_positionals=True``, giving a value both by name and
  as positional now fails, instead of the positional taking precedence (`#1009
  <https://github.com/mauvilsa/jsonargparse/pull/1009>`__).
- ``ActionJsonSchema`` and ``ActionJsonnet`` now fail when given unexpected
  parameters, instead of silently ignoring them (`#1014
  <https://github.com/mauvilsa/jsonargparse/pull/1014>`__).
- Type errors now name the declared type, e.g. ``Expected type: List[int]``
  instead of ``Expected a <class 'list'>``, and the help shows classes without
  the ``<class '...'>`` wrap. Union errors start with the expected type and only
  list the subtype errors that say more than that, each with its subtype.
  Errors of invalid class paths for subclass types list the known subclasses
  (`#1015 <https://github.com/mauvilsa/jsonargparse/pull/1015>`__).
- Config file paths in the config argument and ``get_config_files`` are now
  strings instead of ``Path`` objects, relative to the working directory if
  given relative, otherwise with ``~`` if inside the home directory, and
  ``get_config_files`` gives a flat list. Config file paths in value sources
  follow the same rule, instead of being relative only when inside the working
  directory (`#1019 <https://github.com/mauvilsa/jsonargparse/pull/1019>`__).
- The minimum supported ``omegaconf`` version is now 2.4.0 (`#1028
  <https://github.com/mauvilsa/jsonargparse/pull/1028>`__).
- Changing the ``class_path`` of a subclass type now discards the ``init_args``
  given before, instead of keeping the ones that the new class accepts. To keep
  them, use ``prior_init_args: keep``, which no longer carries over defaults
  from the signature of the previous class (`#1038
  <https://github.com/mauvilsa/jsonargparse/pull/1038>`__).
- ``instantiate_subclass_spec_in_any=True`` now implies
  ``validate_subclass_spec_in_any=True``, so an invalid subclass spec, e.g. with
  a misspelled ``class_path``, fails the parsing instead of reaching the code as
  a dict (`#1047 <https://github.com/mauvilsa/jsonargparse/pull/1047>`__).
- Using ``Unset`` as a type or default, e.g. ``x: Union[type(Unset), bool] =
  Unset`` in a signature, now fails, since it is only for checking parsed values
  (`#1052 <https://github.com/mauvilsa/jsonargparse/pull/1052>`__).
- ``Decimal`` values are dumped as a string, e.g. ``"0.1"``, instead of a float,
  so that a dump keeps the digits a ``Decimal`` can hold (`#1053
  <https://github.com/mauvilsa/jsonargparse/pull/1053>`__).
- Errors for environment variables with an invalid boolean value, e.g.
  ``JSONARGPARSE_DEBUG=1``, now say that ``true`` or ``false`` is expected.
  ``JSONARGPARSE_DEFAULT_ENV`` also fails, instead of ignoring an invalid value
  (`#1057 <https://github.com/mauvilsa/jsonargparse/pull/1057>`__).
- Errors for optional packages that are not installed now say which extra to
  install, e.g. ``pip install "jsonargparse[urls]"`` (`#1057
  <https://github.com/mauvilsa/jsonargparse/pull/1057>`__).
- ``list[<path_type>]`` with ``sub_configs=True`` no longer reads the paths from
  a file given without the ``:from`` suffix, e.g. ``--files paths.lst`` is now
  ``--files:from paths.lst``. Neither are the lines of a text file read as the
  items of other list types, see :ref:`migrate-v5`. The new
  ``paths_from_file_enabled`` parsing setting disables ``:from``, e.g. for
  untrusted configs, see :ref:`security` (`#1059
  <https://github.com/mauvilsa/jsonargparse/pull/1059>`__, `#1064
  <https://github.com/mauvilsa/jsonargparse/pull/1064>`__).
- Numbers with leading zeros, e.g. ``0755`` or ``08``, are no longer accepted
  for ``int`` and ``float``, and are kept as strings for types like ``Any``.
  Previously ``0755`` was ``755`` on the command line but ``493`` in a YAML
  config. Octals are now written as ``0o755``, which requires YAML or TOML
  support, the same as ``0x1F``. Types such as ``PositiveInt`` and ``int``
  dictionary keys follow the same rule (`#1088
  <https://github.com/mauvilsa/jsonargparse/pull/1088>`__).

Removed
^^^^^^^
- All features deprecated in v4 are now removed, see :ref:`migrate-v5` for the
  complete list and how to update code (`#969
  <https://github.com/mauvilsa/jsonargparse/pull/969>`__).
- ``ruyaml`` extras require, superseded by ``ruamel`` (`#969
  <https://github.com/mauvilsa/jsonargparse/pull/969>`__).
- The ``yaml.SafeDumper`` representer for ``Namespace``, which was only added
  for backward compatibility in pytorch-lightning (`#969
  <https://github.com/mauvilsa/jsonargparse/pull/969>`__).


v4.55.0 (unreleased)
--------------------

Added
^^^^^
- Types that include a list of paths, e.g. ``list[<path_type>]``, get a
  ``:from`` suffix to read the paths from a plain text file or stdin, both in
  the command line and in configs, e.g. ``--files:from paths.lst``, or
  ``--files+:from`` to append them. Doesn't require ``sub_configs=True`` (`#1058
  <https://github.com/mauvilsa/jsonargparse/pull/1058>`__).

Deprecated
^^^^^^^^^^
- With ``sub_configs=True``, reading the items of a list from a file given
  without the new ``:from`` suffix, e.g. ``--files paths.lst``. From v5.0.0 it
  fails. For ``list[<path_type>]`` use ``--files:from paths.lst``, for other
  list types give the items directly (`#1058
  <https://github.com/mauvilsa/jsonargparse/pull/1058>`__).


v4.54.0 (2026-12-09)
--------------------

Added
^^^^^
- New ``prior_init_args`` key next to a ``class_path``, and ``--option:keep``
  and ``--option:discard`` in the command line, to choose whether the
  ``init_args`` given before are kept or discarded (`#1037
  <https://github.com/mauvilsa/jsonargparse/pull/1037>`__).
- New ``yaml_alias_max_values`` setting in ``set_parsing_settings``, how many
  values YAML aliases may add to a loaded config, by default 10,000
  (`GHSA-559v-pg5m-mfhp
  <https://github.com/mauvilsa/jsonargparse/security/advisories/GHSA-559v-pg5m-mfhp>`__).

Fixed
^^^^^
- With ``instantiate_subclass_spec_in_any=False``, a subclass spec given for a
  type that accepts any value, e.g. ``Any``, reaching the code as a
  ``Namespace`` with defaults filled in instead of as the given dict, and making
  ``instantiate`` fail with an unexpected keyword argument for a class added
  with ``add_class_arguments`` (`#1046
  <https://github.com/mauvilsa/jsonargparse/pull/1046>`__).
- With ``instantiate_subclass_spec_in_any=True``, when the constructor of a
  class given as a subclass spec for ``Any`` raised an exception,
  ``instantiate`` didn't fail and the code got a ``Namespace`` (`#1046
  <https://github.com/mauvilsa/jsonargparse/pull/1046>`__).
- A YAML config of a few hundred bytes using aliases of aliases could make
  parsing take minutes and gigabytes of memory, which for configs from untrusted
  sources was a denial of service. A YAML alias inside the value that it refers
  to failed with ``RecursionError`` (`GHSA-559v-pg5m-mfhp
  <https://github.com/mauvilsa/jsonargparse/security/advisories/GHSA-559v-pg5m-mfhp>`__).

Changed
^^^^^^^
- ``instantiate_subclass_spec_in_any=True`` now implies
  ``validate_subclass_spec_in_any=True``, so an invalid subclass spec, e.g. with
  a misspelled ``class_path``, fails the parsing instead of reaching the code as
  a dict (`#1046 <https://github.com/mauvilsa/jsonargparse/pull/1046>`__).

Deprecated
^^^^^^^^^^
- Changing the ``class_path`` keeps the ``init_args`` given before that the new
  class accepts. From v5.0.0 they are discarded. Warns when a kept value differs
  from the default of the new class. To keep them, give ``prior_init_args:
  keep`` (`#1037 <https://github.com/mauvilsa/jsonargparse/pull/1037>`__).
- The ``ArgumentParser.merge_config`` deprecation now gives ``parse_object(a,
  namespace=b, defaults=False, env=False)`` as the replacement, instead of
  saying there is none (`#1046
  <https://github.com/mauvilsa/jsonargparse/pull/1046>`__).
- Using ``Unset`` as a type or default, e.g. ``x: Union[type(Unset), bool] =
  Unset`` in a signature, and loading the ``jsonargparse._common.Unset`` config
  values that such signatures dump. From v5.0.0 they fail (`#1051
  <https://github.com/mauvilsa/jsonargparse/pull/1051>`__).


v4.53.0 (2026-10-23)
--------------------

Added
^^^^^
- New keyword-only ``instantiators`` parameter of
  ``ArgumentParser.instantiate``, ``auto_cli`` and
  ``FromConfigMixin.from_config``, to use custom instantiators only in that
  call. Recommended over the global ``add_instantiator`` (`#994
  <https://github.com/mauvilsa/jsonargparse/pull/994>`__).
- Support for Python 3.15 (`#1011
  <https://github.com/mauvilsa/jsonargparse/pull/1011>`__, `#1012
  <https://github.com/mauvilsa/jsonargparse/pull/1012>`__).

Fixed
^^^^^
- Subcommand parsers ignoring the ``allow_abbrev``, ``suggest_on_error`` and
  ``color`` given to the parent parser or to ``auto_cli``, e.g. abbreviations
  still accepted after a subcommand with ``allow_abbrev=False`` (`#992
  <https://github.com/mauvilsa/jsonargparse/pull/992>`__).
- Custom instantiators with an ``applied_instantiation_links`` parameter
  missing links for classes nested in the ``init_args`` of another class, and
  for the partials that ``instantiate`` gives for callables that return a class
  (`#994 <https://github.com/mauvilsa/jsonargparse/pull/994>`__).
- Custom instantiators not applied to a class given as component to
  ``auto_cli``, which was instantiated directly (`#996
  <https://github.com/mauvilsa/jsonargparse/pull/996>`__).

Deprecated
^^^^^^^^^^
- Groups added by ``add_function_arguments`` or ``add_method_arguments`` with a
  ``nested_key`` are kept as parsed by ``instantiate``. From v5.0.0 they will be
  replaced by a ``functools.partial`` with the arguments bound, or by an
  ``operator.methodcaller`` for a method that is called with an instance. Warns
  only with ``JSONARGPARSE_DEPRECATION_WARNINGS=all`` (`#985
  <https://github.com/mauvilsa/jsonargparse/pull/985>`__).
- Abbreviated command line options, e.g. ``--max`` for ``--max_epochs``. From
  v5.0.0 ``allow_abbrev`` defaults to ``False``. Warns when an abbreviation is
  used and the parser was not given ``allow_abbrev=True`` (`#992
  <https://github.com/mauvilsa/jsonargparse/pull/992>`__).
- ``with_meta`` parameter of ``ActionJsonSchema``, will be removed in v5.0.0.
  Instead use ``.clone(with_meta=False)`` (`#1013
  <https://github.com/mauvilsa/jsonargparse/pull/1013>`__).
- Config file paths as ``Path`` objects in ``get_config_files`` and the config
  argument. From v5.0.0 they are strings, relative to the working directory if
  given relative. Warns when ``get_config_files`` is used (`#1018
  <https://github.com/mauvilsa/jsonargparse/pull/1018>`__).


v4.52.0 (2026-09-01)
--------------------

Added
^^^^^
- New ``import_path_denylist`` and ``import_path_allowlist`` settings in
  ``set_parsing_settings`` that limit which import paths a value is allowed to
  name, so that configs from an untrusted source can't reach arbitrary code. A
  set of standard library paths that give code execution, e.g. ``os``,
  ``subprocess`` and ``pickle``, is denied by default, see
  :ref:`untrusted-configs` (`#959
  <https://github.com/mauvilsa/jsonargparse/pull/959>`__, `#960
  <https://github.com/mauvilsa/jsonargparse/pull/960>`__).
- Class types nested in a ``tuple``, ``set``, ``frozenset`` or mapping, e.g.
  ``dict[str, SomeBaseClass]``, now have a ``--*.help`` option, and subclasses
  in any container are now included in the known subclasses shown in the help
  (`#960 <https://github.com/mauvilsa/jsonargparse/pull/960>`__).
- New ``jsonschema`` completion type, i.e. ``--print_completion=jsonschema`` and
  ``parser.get_completion_script("jsonschema")``, which generates a JSON Schema
  (draft 2020-12) that describes the config files accepted by the parser,
  including descriptions from docstrings, defaults, required keys, type
  restrictions, the types that the plain argparse actions give and one entry per
  known subclass of subclass types. Configs can point to a schema with a
  ``$schema`` key, which is ignored when parsing. This feature is
  experimental, so the details of the generated schema might change in non-major
  releases (`#961 <https://github.com/mauvilsa/jsonargparse/pull/961>`__).
- A protocol whose single method is ``__call__`` is now also implemented by a
  function with a compatible signature, so the import path of a function is
  accepted as value, see :ref:`type-hints` (`#963
  <https://github.com/mauvilsa/jsonargparse/pull/963>`__).
- New ``fail_untyped="all"`` for the add signature methods and ``auto_cli``,
  which raises an exception for all parameters that don't have a type
  annotation, not only the required ones (`#965
  <https://github.com/mauvilsa/jsonargparse/pull/965>`__).
- Support for ``NamedTuple`` as a type. The value is an object with the fields
  as keys or an array of positional values, parsing gives an instance of the
  named tuple and dumping gives an object. It has a ``--*.help`` option that
  shows the accepted fields, is accepted by ``add_class_arguments`` and works
  subscripted when generic, see :ref:`type-hints` (`#967
  <https://github.com/mauvilsa/jsonargparse/pull/967>`__).
- ``TypedDict`` now accepts ``ReadOnly`` for its keys (`#967
  <https://github.com/mauvilsa/jsonargparse/pull/967>`__).
- Support for ``NewType`` and ``LiteralString`` as types. Previously they were
  not validated, i.e. any value was accepted. Now a ``NewType`` is validated as
  the supertype it stands for and a ``LiteralString`` as a ``str``, in both
  cases the help showing the name as in the source code, see :ref:`type-hints`
  (`#967 <https://github.com/mauvilsa/jsonargparse/pull/967>`__).

Fixed
^^^^^
- ``Callable`` types that have a class as return type, e.g. ``Callable[...,
  Model]``, and instance factory protocols, accepted any class whose instances
  are callable and any function, instead of only subclasses of the return type
  and functions that return it (`#959
  <https://github.com/mauvilsa/jsonargparse/pull/959>`__).
- Instance factory protocols with a ``__call__`` that takes no parameters
  instantiated the class instead of giving a factory (`#959
  <https://github.com/mauvilsa/jsonargparse/pull/959>`__).
- ``Literal`` with arguments that are attributes of the class in whose body the
  method is defined failed to resolve when annotations are postponed (`#960
  <https://github.com/mauvilsa/jsonargparse/pull/960>`__).
- ``set`` and ``frozenset`` of a class type failed to parse because subclass
  specs are not hashable (`#960
  <https://github.com/mauvilsa/jsonargparse/pull/960>`__).
- Shell completion of a ``--*.help`` option gave wrong choices when the class
  type is nested in a container or optional, e.g. ``builtins.NoneType`` for
  ``Optional[list[SomeBaseClass]]`` (`#960
  <https://github.com/mauvilsa/jsonargparse/pull/960>`__).
- Functions without a return annotation at runtime, e.g. C-implemented ones like
  ``time.localtime``, were rejected for ``Callable`` types with a class return
  type, even when a stub file gives the return type. Now with the stubs resolver
  the return type from the ``.pyi`` is used (`#963
  <https://github.com/mauvilsa/jsonargparse/pull/963>`__).
- Unsubscripted ``typing`` sequence aliases, i.e. ``List``, ``Sequence``,
  ``MutableSequence``, ``Iterable``, ``Collection``, ``Container``,
  ``Reversible`` and ``Deque``, raised ``AttributeError: __args__``, which made
  classes that have one in their signature, e.g.
  ``torch.utils.data.DataLoader``, impossible to add (`#963
  <https://github.com/mauvilsa/jsonargparse/pull/963>`__).
- ``typing.Hashable`` and ``typing.Sized`` were not supported, while the
  ``collections.abc`` spelling of the same types was. A bare one didn't validate
  and a composed one, e.g. ``Optional[Hashable]``, raised ``Unsupported type
  hint`` (`#963 <https://github.com/mauvilsa/jsonargparse/pull/963>`__).
- A ``Callable`` default that can't be imported back, was silently dumped as a
  non-importable ``<locals>`` import path. Now the default is kept as the object
  and dumping it gives the not serializable message and a warning (`#966
  <https://github.com/mauvilsa/jsonargparse/pull/966>`__).
- Types registered with ``register_type`` were ignored when the type is
  subscripted, e.g. ``os.PathLike[str]`` for a registered ``PathLike``. Now the
  registration of the unsubscripted type is used (`#966
  <https://github.com/mauvilsa/jsonargparse/pull/966>`__).
- A subscripted generic ``TypeAliasType``, e.g. ``Alias[int]`` for ``type
  Alias[T] = list[T]``, raised ``Unsupported type hint``. Unsubscripted, its
  type parameters now also stand for their default, constraints or bound, the
  same as any other ``TypeVar`` (`#967
  <https://github.com/mauvilsa/jsonargparse/pull/967>`__).
- ``Namespace.as_dict`` did not convert the namespaces nested in a ``dict`` or
  ``list`` that also holds values which are not namespaces, e.g. a ``TypedDict``
  with one key of a class type and another of a simple type. Dumping such a
  config as json failed with ``Object of type Namespace is not JSON
  serializable`` (`#967 <https://github.com/mauvilsa/jsonargparse/pull/967>`__).
- ``add_class_arguments`` given a subscripted generic class, e.g.
  ``SomeClass[int]``, did not instantiate it, giving a ``Namespace`` instead of
  an instance (`#967 <https://github.com/mauvilsa/jsonargparse/pull/967>`__).
- A ``Union`` of a class type and an instance factory for it, e.g.
  ``Union[Optimizer, Callable[[Iterable], Optimizer]]``, accepted no value at
  all. The class subtype added as sub-default a placeholder for the parameter
  that the factory receives when called, which made the value invalid for itself
  and for the factory subtype (`#968
  <https://github.com/mauvilsa/jsonargparse/pull/968>`__).
- The ``shtab-bash`` completion script printed ``tput: command not found`` on
  every completion in environments that don't have ``tput``, e.g. some
  containers. Now the colors of the completion messages are resolved once when
  the script is sourced and errors from ``tput`` are ignored, giving uncolored
  messages when it is not available (`#968
  <https://github.com/mauvilsa/jsonargparse/pull/968>`__).

Changed
^^^^^^^
- The documentation has been reworded throughout to be shorter and easier to
  read, and corrected in the places where it did not describe what the code does
  (`#964 <https://github.com/mauvilsa/jsonargparse/pull/964>`__).
- New :ref:`migrate-v5` guide that describes what needs to be changed to migrate
  from v4 to v5 (`#964 <https://github.com/mauvilsa/jsonargparse/pull/964>`__).
- Signature parameters without a type annotation now get type ``Untyped``
  instead of ``Any``, so that the help makes evident that the value is not
  validated. A parameter that has a default gets ``Union[<type of the default>,
  Untyped]`` as before, now also with ``fail_untyped=False``, which previously
  gave ``Any`` (`#965 <https://github.com/mauvilsa/jsonargparse/pull/965>`__).
- New debug logs for the cases in which the type or the requiredness of a
  signature parameter is not what the signature says: no type annotation, a
  parameter skipped because its name starts with ``_``, a ``None`` default that
  makes the type optional, a ``NotRequired`` parameter without a default and a
  parameter that is the target of a link (`#965
  <https://github.com/mauvilsa/jsonargparse/pull/965>`__).
- ``register_type`` no longer fails when the type is already registered. The new
  registration now replaces the previous one and a debug log informs about it,
  naming the module of each registration. This way a new type registered by
  jsonargparse doesn't break code that already registers it. The previous
  behavior is available with ``fail_already_registered=True`` (`#966
  <https://github.com/mauvilsa/jsonargparse/pull/966>`__).

Deprecated
^^^^^^^^^^
- Values that name a denied import path, e.g. a ``class_path`` of
  ``subprocess.Popen``, currently only emit a deprecation warning and the import
  proceeds. From v5.0.0 they will fail. Give a value to ``import_path_denylist``
  or ``import_path_allowlist`` in ``set_parsing_settings``, an empty list
  included, to get the future behavior now and silence the warning (`#959
  <https://github.com/mauvilsa/jsonargparse/pull/959>`__).


v4.51.0 (2026-08-20)
--------------------

Added
^^^^^
- ``validate_subclass_spec_in_any`` setting in ``set_parsing_settings`` so that
  when a value looks like a subclass spec but is not a valid one, the parsing
  fails instead of silently ignoring it. Applies to types that accept any value,
  i.e. ``Any``, ``object``, ``Unvalidated<...>`` and dicts that don't validate
  their values, e.g. ``dict[str, Any]``. For dicts the spec is only validated,
  since the value is kept as a dict. When disabled (the default), a debug log
  now informs about the ignored invalid subclass spec (`#938
  <https://github.com/mauvilsa/jsonargparse/pull/938>`__, `#953
  <https://github.com/mauvilsa/jsonargparse/pull/953>`__, `#958
  <https://github.com/mauvilsa/jsonargparse/pull/958>`__).
- Items of a list of classes and values of a dict of classes can now be given as
  paths to sub-config files, instead of this only being supported for the value
  of an entire argument (`#940
  <https://github.com/mauvilsa/jsonargparse/pull/940>`__).
- ``shtab`` completion scripts now include file and directory completions for
  arguments typed as pydantic's ``FilePath`` and ``DirectoryPath`` (`#943
  <https://github.com/mauvilsa/jsonargparse/pull/943>`__).
- Support ``type[SomeTypedDict]`` such that the given class is accepted when it
  is structurally compatible, i.e. it has all the keys of the expected
  ``TypedDict``, with the same types and requiredness (`#945
  <https://github.com/mauvilsa/jsonargparse/pull/945>`__).
- Support ``types.ModuleType`` as a type. The value is the import path of a
  module, which on parse is validated to be importable, and on ``instantiate``
  is replaced by the imported module object (`#945
  <https://github.com/mauvilsa/jsonargparse/pull/945>`__).
- Support ``types.UnionType`` and ``types.GenericAlias`` as types, often seen in
  third party libraries in unions such as ``type | UnionType | dict``. The value
  is a string with a type expression, e.g. ``"int | str"`` and ``"list[int]"``
  (`#945 <https://github.com/mauvilsa/jsonargparse/pull/945>`__).
- Support ``Collection``, ``Container`` and ``Reversible``, validated as a list,
  and ``AbstractSet``, validated as a set (`#950
  <https://github.com/mauvilsa/jsonargparse/pull/950>`__).
- ``shtab`` completion scripts now include the fields of a dataclass-like type
  that is not added as a group, e.g. ``Optional[SomeDataclass]`` (`#952
  <https://github.com/mauvilsa/jsonargparse/pull/952>`__).
- A ``TypeVar`` used as the type itself, i.e. not only as the subtype of a
  ``type[...]``, is now replaced by what it stands for: its PEP 696 ``default``,
  its constraints or its bound, also when given as a forward reference.
  Previously the value was accepted without any validation, see
  :ref:`generic-types` (`#953
  <https://github.com/mauvilsa/jsonargparse/pull/953>`__, `#958
  <https://github.com/mauvilsa/jsonargparse/pull/958>`__).
- Arguments typed as a ``TypedDict`` now have a ``--*.help`` option that shows
  the keys that are accepted, their types and their descriptions. It receives no
  value, unless the ``TypedDict`` is in a union with other types that have a
  help, in which case the value is the name of the typed dict (`#956
  <https://github.com/mauvilsa/jsonargparse/pull/956>`__).
- ``add_class_arguments`` now accepts a ``TypedDict``, adding one argument per
  key, analogous to a dataclass. ``instantiate`` gives the corresponding dict
  (`#956 <https://github.com/mauvilsa/jsonargparse/pull/956>`__).
- Descriptions of ``TypedDict`` keys taken from its docstring are now shown in
  the help of ``**kwargs: Unpack[SomeTypedDict]`` parameters (`#956
  <https://github.com/mauvilsa/jsonargparse/pull/956>`__).
- ``shtab`` completion scripts now include the keys of a ``TypedDict``
  argument, e.g. ``--data.key``, and the values that these keys accept (`#956
  <https://github.com/mauvilsa/jsonargparse/pull/956>`__).
- Pydantic's ``alias`` and ``validation_alias`` and attrs' ``alias`` are now
  accepted as option and config keys, so that a parser accepts the same names as
  the class itself. The parsed namespace and dumps use the name that the class
  accepts, see :ref:`parameter-aliases` (`#956
  <https://github.com/mauvilsa/jsonargparse/pull/956>`__).
- Support a subscripted generic ``TypedDict``, e.g. ``SomeDict[int]``, and a
  ``TypedDict`` that inherits from one, e.g. ``class SubDict(SomeDict[int])``,
  previously unsupported types. The type arguments are substituted into the keys
  annotated with a ``TypeVar``, see :ref:`type-hints` (`#958
  <https://github.com/mauvilsa/jsonargparse/pull/958>`__).

Fixed
^^^^^
- ``TypeError`` when adding arguments for a class that has a parameter that has
  a default and is annotated with a non-``@runtime_checkable`` ``Protocol`` type
  (`#935 <https://github.com/mauvilsa/jsonargparse/pull/935>`__).
- ``TypedDict`` keys inherited from a base defined in a different module not
  resolving the types only imported in the ``TYPE_CHECKING`` block of that
  module (`#936 <https://github.com/mauvilsa/jsonargparse/pull/936>`__).
- ``dump`` with ``with_comments=True``, i.e. ``--print_config=comments``, not
  adding any comment for the ``init_args`` of subclasses and for the fields of
  dataclass-like types that are not added as a group, including when nested in
  lists and dicts (`#939
  <https://github.com/mauvilsa/jsonargparse/pull/939>`__).
- ``shtab`` bash completion scripts not escaping choices and type messages, such
  that a value containing a single quote, e.g. a ``Literal`` type, produced a
  script with invalid syntax (`#947
  <https://github.com/mauvilsa/jsonargparse/pull/947>`__).
- Tests for ``shtab`` completions failing with ``shtab>=1.9.1`` due to a change
  in how it quotes the elements of the generated bash arrays. The completion
  scripts themselves were not affected (`#947
  <https://github.com/mauvilsa/jsonargparse/pull/947>`__).
- ``fail_untyped=True`` failing for mandatory parameters that do have a type,
  with an error that says the parameter "does not specify a type". Now it only
  fails for parameters that have no type at all (`#948
  <https://github.com/mauvilsa/jsonargparse/pull/948>`__).
- Signature parameters with a pydantic type nested in a container, e.g.
  ``list[HttpUrl]``, being skipped (`#948
  <https://github.com/mauvilsa/jsonargparse/pull/948>`__).
- ``dump``, and thus ``--print_config``, failing when the value of an ``Any`` or
  ``Unvalidated<...>`` typed argument is of a type that the config format does
  not represent, e.g. a class instance, or a ``set`` when the format is json.
  Now a type is derived from the value and used to serialize it, class instances
  are serialized as an import path or as a message that says that it was not
  serializable, and a warning is raised when the dumped value does not
  round-trip, see :ref:`unvalidated-types` (`#948
  <https://github.com/mauvilsa/jsonargparse/pull/948>`__, `#956
  <https://github.com/mauvilsa/jsonargparse/pull/956>`__).
- ``AssertionError`` without a message when adding an argument typed as a
  subscripted user defined generic class, e.g. ``Optional[Strategy[T]]`` (`#950
  <https://github.com/mauvilsa/jsonargparse/pull/950>`__).
- A ``Callable`` type accepting values that are neither callable nor an import
  path, e.g. a list, which in a union such as ``Union[Callable,
  list[Callable]]`` prevented the list items from being resolved (`#950
  <https://github.com/mauvilsa/jsonargparse/pull/950>`__).
- ``type[T]`` never validating. Now the ``TypeVar`` is replaced by its bound,
  its constraints, or ``object`` when it has neither, so that the help shows
  what is accepted, e.g. ``type[object]`` (`#950
  <https://github.com/mauvilsa/jsonargparse/pull/950>`__).
- Parameters of a subscripted generic class being dropped when their type is a
  PEP 604 union, e.g. ``p: int | None`` in a ``Generic[T]`` class added as
  ``MyClass[int]`` (`#950
  <https://github.com/mauvilsa/jsonargparse/pull/950>`__).
- Docstrings of base classes not being used to document inherited parameters and
  attributes, e.g. the attribute docstrings of a pydantic model declared in a
  base model not being shown in the help. Now the entire method resolution order
  is searched (`#951 <https://github.com/mauvilsa/jsonargparse/pull/951>`__).
- The description of a group being taken from an inherited ``__init__``
  docstring of a base class from another package, most notably pydantic models
  without a docstring getting ``Create a new model by parsing and validating
  input data from keyword arguments``. Now the nearest class docstring in the
  method resolution order is used, skipping base classes that only provide
  machinery (`#951 <https://github.com/mauvilsa/jsonargparse/pull/951>`__).
- A dataclass-like type accepting the ``class_path`` of a subclass when it is
  not added as a group, e.g. ``Optional[SomeDataclass]``, even though subclasses
  are disabled for these types by default. The error now says how to enable
  subclass support for the type, see :ref:`subclasses-disabled` (`#952
  <https://github.com/mauvilsa/jsonargparse/pull/952>`__).
- Signature parameters typed as a dataclass-like type that is not added as a
  group, e.g. ``Optional[SomeDataclass]``, ``list[SomeDataclass]`` and
  ``dict[str, SomeDataclass]``, not accepting a path to a sub-config file even
  when added with ``sub_configs=True``, failing with e.g. ``No module named
  'data'``. Also, the path of a loaded sub-config was not kept, so ``save`` with
  ``multifile=True`` did not write it back to its own file. See
  :ref:`sub-config-files` (`#952
  <https://github.com/mauvilsa/jsonargparse/pull/952>`__).
- The value of an environment variable not validating for a dataclass-like typed
  argument of a subcommand, e.g. ``APP_SUB__DATA='{"p1": 2}'`` failing with
  ``Not a valid subclass of ...`` (`#952
  <https://github.com/mauvilsa/jsonargparse/pull/952>`__).
- ``dump``, and thus ``--print_config``, not being able to serialize a value
  that was given as an import path to an instance, unless the instance happened
  to be defined in the module of its class. Instead of the import path it wrote
  a message saying that the instance was not serializable, making the dump not
  round-trippable. Now the import path that a value was resolved from is
  remembered and dumped back (`#953
  <https://github.com/mauvilsa/jsonargparse/pull/953>`__).
- Secrets round-tripping through ``--print_config`` as the mask ``**********``,
  silently making the mask the actual secret. Now parsing the mask as a
  ``SecretStr``, both jsonargparse's and pydantic's, fails (`#953
  <https://github.com/mauvilsa/jsonargparse/pull/953>`__).
- A generic ``Protocol`` never being implementable, both unsubscripted and
  subscripted, e.g. ``Proto`` and ``Proto[int]``. Now the type arguments are
  substituted and a ``TypeVar`` that remains matches any type, as static type
  checkers do, see :ref:`type-hints` (`#953
  <https://github.com/mauvilsa/jsonargparse/pull/953>`__, `#958
  <https://github.com/mauvilsa/jsonargparse/pull/958>`__).
- Classes having no parameters at all when a decorator wraps ``__new__``, e.g.
  decorators that mark a class as deprecated or experimental. The parameters
  were resolved from the wrapper instead of from ``__init__`` (`#953
  <https://github.com/mauvilsa/jsonargparse/pull/953>`__).
- Types shown in the help being mangled when they contain a dot, since the
  stripping of module names was done with a regex over the entire type string.
  Affected floats, literals and ellipsis (`#954
  <https://github.com/mauvilsa/jsonargparse/pull/954>`__).
- ``None`` in a PEP 604 union shown as is in the help, e.g. ``date | None``,
  instead of as ``date | null``, which is what parsing requires (`#954
  <https://github.com/mauvilsa/jsonargparse/pull/954>`__).
- ``dump`` with ``skip_default=True``, i.e. ``--print_config=skip_default``,
  failing with ``AttributeError: 'NoneType' object has no attribute 'get'`` when
  a subclass spec is given for an argument whose default is ``None``, e.g. an
  ``Optional[SomeClass]`` parameter. Now the ``class_path`` is kept in the dump
  and only the ``init_args`` that are defaults are removed (`#954
  <https://github.com/mauvilsa/jsonargparse/pull/954>`__).
- Parameters popped or gotten from ``**kwargs`` disappearing when the value is
  then forwarded explicitly as a keyword, e.g. ``x = kwargs.pop("x", None)``
  followed by ``super().__init__(x=x, **kwargs)`` (`#954
  <https://github.com/mauvilsa/jsonargparse/pull/954>`__).
- ``shtab`` bash completion not redrawing the prompt after printing the type
  guidance message when there are zero completions, leaving the cursor on an
  empty line, observed since bash 5.3 (`#954
  <https://github.com/mauvilsa/jsonargparse/pull/954>`__).
- Missing deprecation warning for the ``--print_config`` to ``--print_%s``
  change (`#955 <https://github.com/mauvilsa/jsonargparse/pull/955>`__).
- ``shtab`` completions of ``**kwargs: Unpack[SomeTypedDict]`` parameters
  showing ``NotRequired[...]`` as the expected type and not completing the
  values of the keys that are not required (`#956
  <https://github.com/mauvilsa/jsonargparse/pull/956>`__).
- Postponed annotations of a method not resolving names that are defined in the
  body of its class. Now the namespace of the class that defines the method is
  used as locals (`#956 <https://github.com/mauvilsa/jsonargparse/pull/956>`__).
- The ``class_path`` of an abstract class being accepted for a class typed
  argument, only to fail on ``instantiate`` with ``TypeError: Can't instantiate
  abstract class``. Now the parsing fails with ``Expected an instantiatable
  class, but ... is abstract``, also when the ``class_path`` is implicit, i.e.
  only init args given, and when the class is given by name (`#956
  <https://github.com/mauvilsa/jsonargparse/pull/956>`__).
- Values silently discarded on instantiation for pydantic fields that have an
  alias and don't accept the attribute name, i.e. models and dataclasses without
  ``populate_by_name``. Now the alias is the accepted name, see
  :ref:`parameter-aliases` (`#956
  <https://github.com/mauvilsa/jsonargparse/pull/956>`__).
- attrs fields whose ``__init__`` parameter name differs from the attribute
  name, i.e. an explicit ``alias`` or a private attribute, failing to
  instantiate with ``TypeError: got an unexpected keyword argument`` or not
  being configurable at all (`#956
  <https://github.com/mauvilsa/jsonargparse/pull/956>`__).
- Internal ``RuntimeError`` when giving a value for a ``TypedDict`` key
  annotated with a ``TypeVar``, e.g. a generic ``TypedDict``, see
  :ref:`generic-types` (`#958
  <https://github.com/mauvilsa/jsonargparse/pull/958>`__).
- ``type[Any]`` rejecting every value, instead of accepting any class as
  ``type`` without an argument does (`#958
  <https://github.com/mauvilsa/jsonargparse/pull/958>`__).
- The docstring of a subscripted generic class not being used, so the group
  description and the parameter descriptions were missing in the help (`#958
  <https://github.com/mauvilsa/jsonargparse/pull/958>`__).

Changed
^^^^^^^
- Signature parameters with a type that jsonargparse can't validate are now
  accepted, instead of the parameter being skipped and the key failing to parse.
  Only the parts of the type that can't be validated accept any value, e.g. a
  ``list[SomeType]`` still requires a list. These parts are shown in the help as
  ``Unvalidated<...>`` and a debug log states the reason. See the new
  documentation section :ref:`unvalidated-types` (`#936
  <https://github.com/mauvilsa/jsonargparse/pull/936>`__, `#944
  <https://github.com/mauvilsa/jsonargparse/pull/944>`__, `#948
  <https://github.com/mauvilsa/jsonargparse/pull/948>`__, `#958
  <https://github.com/mauvilsa/jsonargparse/pull/958>`__).
- ``Required`` and ``NotRequired`` given as the type of an argument are no
  longer shown in the help. Now they must agree with whether the argument is
  required, otherwise adding the argument fails (`#937
  <https://github.com/mauvilsa/jsonargparse/pull/937>`__).
- Whether a class implements a ``Protocol`` is now decided by checking that its
  methods can be called in all the ways that the protocol methods can be called,
  similar to what static type checkers do, instead of requiring the parameter
  lists to be identical. This accepts more implementations than before.
  Parameter and return types must still match exactly, except when the protocol
  has no annotation or ``Any`` (`#941
  <https://github.com/mauvilsa/jsonargparse/pull/941>`__).
- A signature parameter typed as ``jsonargparse.Namespace`` now raises a
  ``ValueError`` when adding the arguments, instead of the parameter being
  silently skipped. ``Namespace`` is only intended for parsing results (`#948
  <https://github.com/mauvilsa/jsonargparse/pull/948>`__).
- The subtypes of a ``Union`` are now sorted when the argument is added, instead
  of only while parsing, so the type shown in the help tells the order in which
  the subtypes are attempted. The subtypes that accept any value, i.e. ``Any``,
  ``object`` and the ones that can't be validated, are now moved to the end, so
  that they no longer prevent the remaining subtypes from being attempted. See
  the new documentation section :ref:`union-types` (`#949
  <https://github.com/mauvilsa/jsonargparse/pull/949>`__).
- A dataclass-like type added as a group now accepts a subclass spec that has
  the ``class_path`` of the type itself, e.g. ``{"class_path": "Data",
  "init_args": {...}}``, instead of failing with ``Group 'data' does not accept
  option 'init_args....'``. Dataclass-like types now accept the same values
  whether or not they are added as a group, see :ref:`subclasses-disabled`
  (`#952 <https://github.com/mauvilsa/jsonargparse/pull/952>`__).
- Dataclass-like types that are abstract, i.e. that have abstract methods or
  inherit from ``abc.ABC``, now have subclass support enabled by default.
  Previously such a type was unusable, since the ``class_path`` of an
  implementation was rejected and giving its fields directly failed on
  ``instantiate``. See :ref:`subclasses-disabled` (`#956
  <https://github.com/mauvilsa/jsonargparse/pull/956>`__).
- ``object`` as a type is now handled exactly like ``Any``, since in standard
  typing every value is an instance of it (`#958
  <https://github.com/mauvilsa/jsonargparse/pull/958>`__).

Deprecated
^^^^^^^^^^
- Instantiating a subclass spec given as value for a type that accepts any
  value, i.e. ``Any``, ``object`` or ``Unvalidated<...>``, is deprecated. From
  v5.0.0 the subclass spec will be kept as is, so that the code that receives it
  decides whether to instantiate it. The new
  ``instantiate_subclass_spec_in_any`` setting in ``set_parsing_settings``
  allows getting the future behavior now, ``False``, or keeping the current one,
  ``True``. Enabling it is discouraged since it means that a config is able to
  instantiate any class, which can be a security risk (`#955
  <https://github.com/mauvilsa/jsonargparse/pull/955>`__).


v4.50.0 (2026-07-22)
--------------------

Added
^^^^^
- ``FromConfigMixin.from_config`` with ``config_read_mode_fsspec_enabled=True``
  now supports fsspec config loading including the resolving of relative paths
  (`#918 <https://github.com/mauvilsa/jsonargparse/pull/918>`__).
- Add ``.Unset`` sentinel and ``unset_sentinel`` setting in
  ``set_parsing_settings`` to distinguish between arguments not provided and
  those explicitly set to ``null`` (`#909
  <https://github.com/mauvilsa/jsonargparse/pull/909>`__).

Fixed
^^^^^
- While parsing, internally preserve ``class_path`` for subclass disabled types
  to correctly support defaults from union of dataclasses (`#921
  <https://github.com/mauvilsa/jsonargparse/pull/921>`__).
- Misleading error message for ``parse_optionals_as_positionals=True`` and
  unrecognized non-positional arguments (`#922
  <https://github.com/mauvilsa/jsonargparse/pull/922>`__).
- Fix subclass instance defaults not being converted to dict format when the
  parameter is keyword-only (declared after ``*``) (`#933
  <https://github.com/mauvilsa/jsonargparse/pull/933>`__).
- Signature ``**kwargs: Unpack[TypedDict]`` where the ``TypedDict`` has
  ``total=False`` incorrectly made the non-``Required`` keys required (`#934
  <https://github.com/mauvilsa/jsonargparse/pull/934>`__).
- ``TypedDict`` requiredness of keys not correctly resolved when using
  postponed annotations (``from __future__ import annotations``) together with
  ``Required``/``NotRequired`` or totality-flipping inheritance, affecting both
  ``Unpack`` and ``type=`` cases (`#934
  <https://github.com/mauvilsa/jsonargparse/pull/934>`__).
- ``TypedDict`` keys annotated with types only imported in ``TYPE_CHECKING``
  blocks not being resolved (`#934
  <https://github.com/mauvilsa/jsonargparse/pull/934>`__).

Changed
^^^^^^^
- Drop support for Python 3.9. The minimum supported Python version is now
  3.10 (`#916 <https://github.com/mauvilsa/jsonargparse/pull/916>`__).
- Renamed some parameters in the public API to improve consistency and clarity
  (`#926 <https://github.com/mauvilsa/jsonargparse/pull/926>`__).

Deprecated
^^^^^^^^^^
- ``skip_none`` parameter of ``ArgumentParser``'s ``dump``, ``save``, and
  ``validate`` was deprecated and will be removed in v5.0.0. Use ``skip_unset``
  instead (`#909 <https://github.com/mauvilsa/jsonargparse/pull/909>`__).
- ``skip_null`` flag for ``--print_config`` was deprecated and will be removed
  in v5.0.0. Use ``skip_unset`` instead (`#909
  <https://github.com/mauvilsa/jsonargparse/pull/909>`__).
- Implicit selection of subcommand when multiple subcommand settings available
  is deprecated and will be removed in v5.0.0. Provide an explicit subcommand
  instead (`#923 <https://github.com/mauvilsa/jsonargparse/pull/923>`__).
- ``ArgumentParser.merge_config`` is deprecated and will be removed in v5.0.0.
  There is no replacement since it is considered internal (`#925
  <https://github.com/mauvilsa/jsonargparse/pull/925>`__).
- ``Optional`` type parameters without a default and required parameters
  without a type annotation when using ``fail_untyped=False`` are currently set
  to optional with default ``None``. In v5.0.0 they will be required. Warnings
  visible with ``JSONARGPARSE_DEPRECATION_WARNINGS=all`` (`#930
  <https://github.com/mauvilsa/jsonargparse/pull/930>`__).


v4.49.0 (2026-05-15)
--------------------

Added
^^^^^
- Support ``Deque`` and ``FrozenSet`` in type hints (`#905
  <https://github.com/mauvilsa/jsonargparse/pull/905>`__).

Fixed
^^^^^
- Detect loops in config files that recursively load subconfig files and raise
  an error showing the config chain instead of recursing indefinitely (`#910
  <https://github.com/mauvilsa/jsonargparse/pull/910>`__).

Changed
^^^^^^^
- Docs now reference methods via the public ``ArgumentParser`` class instead of
  internal mixin classes (`#901
  <https://github.com/mauvilsa/jsonargparse/pull/901>`__).
- Cache class parsers to improve performance and reduce test suite runtime
  (`#903 <https://github.com/mauvilsa/jsonargparse/pull/903>`__).

Deprecated
^^^^^^^^^^
- Implicit component discovery in ``auto_cli`` (calling without a ``components``
  argument) was deprecated and will be removed in v5.0.0. Pass components
  explicitly; explicit is better than implicit (`#895
  <https://github.com/mauvilsa/jsonargparse/pull/895>`__).
- ``instantiate_classes`` is deprecated and will be removed in v5.0.0. Instead
  use ``instantiate`` (`#896
  <https://github.com/mauvilsa/jsonargparse/pull/896>`__).
- ``ArgumentParser.add_instantiator`` is deprecated and will be removed in
  v5.0.0. Use the global function ``jsonargparse.add_instantiator`` instead
  (`#899 <https://github.com/mauvilsa/jsonargparse/pull/899>`__).
- ``Namespace.get_sorted_keys`` and ``Namespace.get_value_and_parent`` are
  deprecated and will be removed in v5.0.0. Instead run ``.keys()`` and then
  sort or get the parent and leaf separately. (`#900
  <https://github.com/mauvilsa/jsonargparse/pull/900>`__).
- ``Path.get_content`` is deprecated and will be removed in v5.0.0. Instead use
  ``Path.read_text`` for text and ``Path.open`` for binary content (`#906
  <https://github.com/mauvilsa/jsonargparse/pull/906>`__).
- ``enable_path`` parameter of ``ArgumentParser.add_argument`` was deprecated
  and will be removed in v5.0.0. Use ``sub_configs`` instead, which is
  consistent with the ``sub_configs`` parameter of the signature methods,
  ``ArgumentParser.add_class_arguments`` etc. (`#907
  <https://github.com/mauvilsa/jsonargparse/pull/907>`__).
- ``enable_path`` parameter of ``ActionJsonSchema`` was deprecated and will be
  removed in v5.0.0. Use ``sub_config`` instead (`#907
  <https://github.com/mauvilsa/jsonargparse/pull/907>`__).


v4.48.0 (2026-04-10)
--------------------

Added
^^^^^
- AST resolver now supports nested attribute calls like
  ``module.submodule.function(**kwargs)`` (`#878
  <https://github.com/mauvilsa/jsonargparse/pull/878>`__).
- ``register_type`` now supports ``TypeAliasType`` (python 3.12+) in addition
  to classes, and registered aliases no longer add subclass help actions
  (`#875 <https://github.com/mauvilsa/jsonargparse/pull/875>`__).
- ``add_class_arguments`` skip support for callable return class parameters
  (`#882 <https://github.com/mauvilsa/jsonargparse/pull/882>`__).
- ``FromConfigMixin`` is now an official public API feature
  (`#884 <https://github.com/mauvilsa/jsonargparse/pull/884>`__).

Fixed
^^^^^
- Fix resolving forward references in generic aliases (e.g.
  ``list["ForwardReferenced"]``) when the forward-referenced type is not
  imported in the using module (`#871
  <https://github.com/mauvilsa/jsonargparse/pull/871>`__).
- ``auto_cli`` no longer fails when a single function, a class ``__init__``, or
  a function/class in a list/dict of components has a parameter named
  ``config`` (`#873 <https://github.com/mauvilsa/jsonargparse/pull/873>`__).

Changed
^^^^^^^
- Now all missing required options are listed in the error message (`#876
  <https://github.com/mauvilsa/jsonargparse/pull/876>`__).
- ``class_from_function`` and ``lazy_instance`` are now located in
  ``jsonargparse.typing`` while the previous import locations are kept for
  compatibility (`#877 <https://github.com/mauvilsa/jsonargparse/pull/877>`__).
- Most argparse tests from the Python standard library are run against
  jsonargparse. Also the explicit deviations from argparse are documented (`#881
  <https://github.com/mauvilsa/jsonargparse/pull/881>`__).
- Replace black and yesqa with ruff in pre-commit (`#883
  <https://github.com/mauvilsa/jsonargparse/pull/883>`__).
- Removed ``reconplogger`` integration (`#886
  <https://github.com/mauvilsa/jsonargparse/pull/886>`__).
- Avoid expensive inspect.stack in parse_args path and other optimizations to
  speed up test suite (`#887
  <https://github.com/mauvilsa/jsonargparse/pull/887>`__).
- Rely on ``required`` attributes to improve compatibility with third-party
  argparse extensions (`#890
  <https://github.com/mauvilsa/jsonargparse/pull/890>`__, `#893
  <https://github.com/mauvilsa/jsonargparse/pull/893>`__).


v4.47.0 (2026-03-13)
--------------------

Added
^^^^^
- Improved ``shtab`` bash typehint completions for ``Union`` and ``Literal``:
  choices for unions that also accept open values now require a prefix to be
  completed, and literal booleans/``None`` now complete as ``false``/``true``
  and ``null`` (`#851 <https://github.com/mauvilsa/jsonargparse/pull/851>`__).
- ``auto_cli`` now supports a ``return_instance`` parameter to instantiate class
  components directly instead of exposing methods as subcommands (`#855
  <https://github.com/mauvilsa/jsonargparse/pull/855>`__).
- New ``ArgumentParser.get_completion_script(completion_type)`` public method
  to generate completion scripts programmatically, and new
  ``set_parsing_settings(add_print_completion_argument=...)`` setting and
  ``JSONARGPARSE_ADD_PRINT_COMPLETION_ARGUMENT`` environment variable to opt-in
  automatic addition of ``--print_completion`` when ``shtab`` is installed
  (`#859 <https://github.com/mauvilsa/jsonargparse/pull/859>`__).

Fixed
^^^^^
- Positional arguments with ``nargs="*"`` or ``nargs="?"`` now correctly allow
  default values, matching standard argparse behavior (`#846
  <https://github.com/mauvilsa/jsonargparse/pull/846>`__).
- Parsing of floats with implicit leading zero (e.g. ``-.5``) not working (`#847
  <https://github.com/mauvilsa/jsonargparse/pull/847>`__).
- Subcommand names now correctly take precedence over top-level option strings
  with the same name, fixing a failure during typed sub-default processing
  (`#853 <https://github.com/mauvilsa/jsonargparse/pull/853>`__).
- ``--help`` no longer fails with ``IndexError`` for options without explicit
  help text while keeping ``argparse`` compatibility for ``help=None`` (`#854
  <https://github.com/mauvilsa/jsonargparse/pull/854>`__).
- ``store_true`` and ``store_false`` arguments now parse boolean environment
  variable values as ``true``/``false`` and raise a clear error for invalid
  values (`#858 <https://github.com/mauvilsa/jsonargparse/pull/858>`__).
- Environment variable overrides now correctly take precedence over
  ``default_config_files`` values for subcommands and nested subsubcommands
  (`#862 <https://github.com/mauvilsa/jsonargparse/pull/862>`__).
- ``omegaconf+`` incorrectly applied for ``default_config_files`` (`#865
  <https://github.com/mauvilsa/jsonargparse/pull/865>`__).
- ``ActionSubCommands.add_subcommand()`` missing from API reference
  (`#863 <https://github.com/mauvilsa/jsonargparse/pull/863>`__).

Changed
^^^^^^^
- Tests are no longer installed by default, there is a separate
  ``jsonargparse_tests`` wheel file for that (`#843
  <https://github.com/mauvilsa/jsonargparse/pull/843>`__).
- Adding argument giving both ``type`` and ``action`` is now allowed
  (`#845 <https://github.com/mauvilsa/jsonargparse/pull/845>`__).
- Parsers no longer auto-add ``--print_shtab`` by default. Completion script
  generation now uses ``shtab-*`` completion types, and when
  ``get_completion_script`` is used the parser instance is invalidated for
  further use. A hidden ``--print_shtab`` argument remains to guide users to
  the new opt-in completion setting (`#859
  <https://github.com/mauvilsa/jsonargparse/pull/859>`__).
- ``JSONARGPARSE_DEBUG`` can only be enabled with ``true`` (case-insensitive)
  (`867 <https://github.com/mauvilsa/jsonargparse/pull/867>`__).


v4.46.0 (2026-02-02)
--------------------

Added
^^^^^
- Public interface for enabling/disabling support of type subclasses (`#817
  <https://github.com/mauvilsa/jsonargparse/pull/817>`__).

Fixed
^^^^^
- Choices with an int type not working correctly (`#827
  <https://github.com/mauvilsa/jsonargparse/pull/827>`__).
- Union of dataclasses not discarding parameters on class change (`#833
  <https://github.com/mauvilsa/jsonargparse/pull/833>`__).
- Targets of links applied on parse not being instantiated (`#834
  <https://github.com/mauvilsa/jsonargparse/pull/834>`__).
- Validation of defaults getting stuck for path with ``-`` (stdin) default
  (`#837 <https://github.com/mauvilsa/jsonargparse/pull/837>`__).
- Failure when parsing deeply nested dataclass with a union parent (`#839
  <https://github.com/mauvilsa/jsonargparse/pull/839>`__).


v4.45.0 (2025-12-26)
--------------------

Added
^^^^^
- Signature methods now when given ``sub_configs=True``, list of paths types can
  now receive a file containing a list of paths (`#816
  <https://github.com/mauvilsa/jsonargparse/pull/816>`__).
- ``FromConfigMixin.from_config`` now supports subclasses (`#822
  <https://github.com/mauvilsa/jsonargparse/pull/822>`__).

Fixed
^^^^^
- Dict override syntax to allow standard form: --cfg.dict.key val (`#824
  <https://github.com/mauvilsa/jsonargparse/pull/824>`__).
- Evaluation of postponed annotations for dataclass inheritance across modules
  not working correctly (`#814
  <https://github.com/mauvilsa/jsonargparse/pull/814>`__).
- Getting parameter descriptions from docstrings not working for dataclass
  inheritance (`#815 <https://github.com/mauvilsa/jsonargparse/pull/815>`__).
- ``default_env=True`` conflicting with ``default_config_files`` (`#818
  <https://github.com/mauvilsa/jsonargparse/pull/818>`__).
- ``default_config_files`` with settings for multiple subcommands not working
  correctly (`#819 <https://github.com/mauvilsa/jsonargparse/pull/819>`__).
- ``register_type`` not checking that the given type is a class (`#820
  <https://github.com/mauvilsa/jsonargparse/pull/820>`__).

Changed
^^^^^^^
- List of paths types now show in the help the supported options for providing
  paths like ``'["PATH1",...]' | LIST_OF_PATHS_FILE | -`` (`#816
  <https://github.com/mauvilsa/jsonargparse/pull/816>`__).
- Providing a choice of subcommand in ``default_config_files`` is now an error
  (`#819 <https://github.com/mauvilsa/jsonargparse/pull/819>`__).


v4.44.0 (2025-11-25)
--------------------

Fixed
^^^^^
- Union types with str and default comment-like string incorrectly parsed as a
  stringified exception of an other subtype (`#812
  <https://github.com/mauvilsa/jsonargparse/pull/812>`__).
- ``FromConfigMixin`` not handling correctly required parameters (`#813
  <https://github.com/mauvilsa/jsonargparse/pull/813>`__).

Changed
^^^^^^^
- Improved error messages when not accepted options are given, referencing which
  parser/subcommand the option was given to. Also suggests running ``--help``
  for the corresponding parser/subcommand (`#809
  <https://github.com/mauvilsa/jsonargparse/pull/809>`__).
- The ``yaml_comments`` parameter of ``ArgumentParser.dump`` has been renamed to
  ``with_comments`` to allow future comments support of other formats (`#811
  <https://github.com/mauvilsa/jsonargparse/pull/811>`__).

Deprecated
^^^^^^^^^^
- ``ArgumentParser.default_meta`` property and ``with_meta`` parameter of
  ``ArgumentParser.parse_*`` are deprecated and will be removed in v5.0.0.
  Instead use ``.clone(with_meta=...)`` (`#810
  <https://github.com/mauvilsa/jsonargparse/pull/810>`__).
- The ``yaml_comments`` parameter of ``ArgumentParser.dump`` is deprecated and
  will be removed in v5.0.0. Use ``with_comments`` instead (`#811
  <https://github.com/mauvilsa/jsonargparse/pull/811>`__).


v4.43.0 (2025-11-11)
--------------------

Added
^^^^^
- Non-public experimental mixin class to override init defaults and instantiate
  from config (`#800 <https://github.com/mauvilsa/jsonargparse/pull/800>`__).

Fixed
^^^^^
- Prevent extra environment variables in helptext when default_env=True, for
  version actions and subcommands (`#787
  <https://github.com/mauvilsa/jsonargparse/pull/787>`__).
- ``Union`` with path type and non-path value incorrectly dumped as string
  (`#789 <https://github.com/mauvilsa/jsonargparse/pull/789>`__).
- Misleading error message for invalid value for ``Literal`` strings (`#790
  <https://github.com/mauvilsa/jsonargparse/pull/790>`__).
- Changing ``omegaconf_absolute_to_relative_paths`` not taking effect after
  parsing once (`#805 <https://github.com/mauvilsa/jsonargparse/pull/805>`__).

Changed
^^^^^^^
- ``parse_optionals_as_positionals`` and ``applied_instantiation_links`` no
  longer marked as experimental (`#788
  <https://github.com/mauvilsa/jsonargparse/pull/788>`__).
- Moved location of ``Path`` class from ``jsonargparse`` to
  ``jsonargparse.typing`` (`#792
  <https://github.com/mauvilsa/jsonargparse/pull/792>`__).
- Non-parsing actions now have a common base class to ease identification
  (`#793 <https://github.com/mauvilsa/jsonargparse/pull/793>`__).
- ``jsonargparse.*`` modules now use Python 3.9+ syntax (`#798
  <https://github.com/mauvilsa/jsonargparse/pull/798>`__).

Deprecated
^^^^^^^^^^
- ``Path.__call__`` is deprecated and will be removed in v5.0.0. Use the
  ``absolute`` or ``relative`` properties instead (`#794
  <https://github.com/mauvilsa/jsonargparse/pull/794>`__).
- ``strip_meta`` is deprecated and will be removed in v5.0.0. Instead use
  ``.clone(with_meta=False)`` (`#795
  <https://github.com/mauvilsa/jsonargparse/pull/795>`__).
- ``compose_dataclasses`` is deprecated and will be removed in v5.0.0. There is
  no direct replacement, whoever is interested can copy the code (`#796
  <https://github.com/mauvilsa/jsonargparse/pull/796>`__).
- ``dict_to_namespace`` is deprecated and will be removed in v5.0.0. No
  replacement is provided because blindly converting a dictionary to a namespace
  may not yield the same results as using a parser, which could lead to
  confusion (`#797 <https://github.com/mauvilsa/jsonargparse/pull/797>`__).


v4.42.0 (2025-10-14)
--------------------

Added
^^^^^
- ``set_parsing_settings`` now supports setting ``allow_py_files`` to enable
  stubs resolver searching in ``.py`` files in addition to ``.pyi`` (`#770
  <https://github.com/mauvilsa/jsonargparse/pull/770>`__).
- Experimental support for dataclass inheritance (`#775
  <https://github.com/mauvilsa/jsonargparse/pull/775>`__).
- Experimental support for pydantic ``BaseModel`` subclasses (`#781
  <https://github.com/mauvilsa/jsonargparse/pull/781>`__).
- Argument to print help for dataclasses nested in types, e.g.
  ``Optional[Data]``, ``Union[Data1, Data2]`` (`#783
  <https://github.com/mauvilsa/jsonargparse/pull/783>`__).
- ``set_parsing_settings`` now supports ``omegaconf_absolute_to_relative_paths``
  to enable backward compatibility of ``omegaconf+`` parser mode by converting
  absolute paths to relative in interpolations (`#774
  <https://github.com/mauvilsa/jsonargparse/pull/774>`__).

Fixed
^^^^^
- Stubs resolver in some cases failing with maximum recursion error (`#770
  <https://github.com/mauvilsa/jsonargparse/pull/770>`__).
- ``dataclass`` with default failing when ``validate_defaults=True`` (`#771
  <https://github.com/mauvilsa/jsonargparse/pull/771>`__).
- Misleading error message when a namespace is used in a list comprehension
  (`#772 <https://github.com/mauvilsa/jsonargparse/pull/772>`__).
- ``omegaconf+`` parser mode failing when there are ``inf``, ``-inf`` or ``nan``
  values (`#773 <https://github.com/mauvilsa/jsonargparse/pull/773>`__).
- ``save`` with ``multifile=True`` not saving separate subconfigs for items in a
  list (`#779 <https://github.com/mauvilsa/jsonargparse/pull/779>`__).
- ``omegaconf`` parser mode failing on spawned processes (`#784
  <https://github.com/mauvilsa/jsonargparse/pull/784>`__).


v4.41.0 (2025-09-04)
--------------------

Added
^^^^^
- Support for Python 3.14 (`#753
  <https://github.com/mauvilsa/jsonargparse/pull/753>`__).
- Support callable protocols for instance factory dependency injection (`#758
  <https://github.com/mauvilsa/jsonargparse/pull/758>`__).
- New ``ActionFail`` for arguments that should fail parsing with a given error
  message (`#759 <https://github.com/mauvilsa/jsonargparse/pull/759>`__).
- Experimental ``omegaconf+`` parser mode that supports variable interpolation
  and resolving across configs and command line arguments. Depending on
  community feedback, in v5.0.0 this new mode could replace the current
  ``omegaconf`` mode, introducing a breaking change (`#765
  <https://github.com/mauvilsa/jsonargparse/pull/765>`__).

Fixed
^^^^^
- Improved parameter kind handling for argument requirement determination.
  ``KEYWORD_ONLY`` parameters now correctly use ``--flag`` style (`#756
  <https://github.com/mauvilsa/jsonargparse/pull/756>`__).
- Some deprecations not shown in the API documentation (`#760
  <https://github.com/mauvilsa/jsonargparse/pull/760>`__).
- Environment variable names not shown in help for positional arguments when
  ``default_env`` is true (`#763
  <https://github.com/mauvilsa/jsonargparse/pull/763>`__).
- ``parse_object`` not parsing correctly configs (`#765
  <https://github.com/mauvilsa/jsonargparse/pull/765>`__).

Changed
^^^^^^^
- Removed support for python 3.8 (`#752
  <https://github.com/mauvilsa/jsonargparse/pull/752>`__).
- ``YAML`` comments feature is now implemented in a separate class to allow
  better support for custom help formatters without breaking the comments (`#754
  <https://github.com/mauvilsa/jsonargparse/pull/754>`__).
- Replaced unmaintained optional dependency ``ruyaml`` with ``ruamel.yaml``
  (`#768 <https://github.com/mauvilsa/jsonargparse/pull/768>`__).

Deprecated
^^^^^^^^^^
- ``DefaultHelpFormatter.*_yaml*_comment*`` methods are deprecated and will be
  removed in v5.0.0. This logic has been moved to a new private class
  ``YAMLCommentFormatter``. If deemed necessary, this class might be made public
  in the future (`#754 <https://github.com/mauvilsa/jsonargparse/pull/754>`__).
- The ``ruyaml`` optional dependency is deprecated and will be removed in
  v5.0.0. Instead use the ``ruamel`` optional dependency (`#768
  <https://github.com/mauvilsa/jsonargparse/pull/768>`__).


v4.40.2 (2025-08-06)
--------------------

Fixed
^^^^^
- Subclass defaults incorrectly taken from base class (`#743
  <https://github.com/mauvilsa/jsonargparse/pull/743>`__).
- Linking entire dataclasses on instantiation not working (`#746
  <https://github.com/mauvilsa/jsonargparse/pull/746>`__).
- Introspection of postponed annotations from jax not working (`#749
  <https://github.com/mauvilsa/jsonargparse/pull/749>`__).
- ``without-future-annotations`` test not included in local coverage (`#751
  <https://github.com/mauvilsa/jsonargparse/pull/751>`__).


v4.40.1 (2025-07-24)
--------------------

Fixed
^^^^^
- ``print_shtab`` incorrectly parsed from environment variable (`#726
  <https://github.com/mauvilsa/jsonargparse/pull/726>`__).
- ``adapt_class_type`` used a locally defined `partial_instance` wrapper
  function that is not pickleable (`#728
  <https://github.com/mauvilsa/jsonargparse/pull/728>`__).
- ArgumentParser with dashes incorrectly resolves paths to default values (`#736
  <https://github.com/mauvilsa/jsonargparse/pull/736>`__).
- Fix failing tests due to new version of ``typeshed-client`` (`#740
  <https://github.com/mauvilsa/jsonargparse/pull/740>`__).
- Require new version of ``docstring-parser`` to avoid deprecation warnings
  (`#741 <https://github.com/mauvilsa/jsonargparse/pull/741>`__).


v4.40.0 (2025-05-16)
--------------------

Added
^^^^^
- New ``auto_parser`` function for convenience and more visibility of the
  ``capture_parser`` feature (`#721
  <https://github.com/mauvilsa/jsonargparse/pull/721>`__).

Fixed
^^^^^
- ``set_parsing_settings(validate_defaults=True)`` fails when the parser has a
  config action (`#718 <https://github.com/mauvilsa/jsonargparse/pull/718>`__).
- Regression causing dump/save to fail when ``skip_link_targets=True`` and
  target being an entire required dataclass (`#717
  <https://github.com/mauvilsa/jsonargparse/pull/717>`__).
- ``TypedDict`` values not validated when types are forward references (`#722
  <https://github.com/mauvilsa/jsonargparse/pull/722>`__).
- Stubs-only resolver incorrectly triggered when ``inspect.signature`` available
  leading to missing parameter defaults (`#724
  <https://github.com/mauvilsa/jsonargparse/pull/724>`__).

Changed
^^^^^^^
- Use latest jsonnet release that works on all platforms and python versions
  (`#682 <https://github.com/mauvilsa/jsonargparse/pull/682>`__).

Deprecated
^^^^^^^^^^
- ``LoggerProperty`` is deprecated and will be removed in v5.0.0. There is no
  replacement since jsonargparse is not a logging library. A similar class can
  be found in ``reconplogger`` (`#719
  <https://github.com/mauvilsa/jsonargparse/pull/719>`__).
- ``namespace_to_dict`` is deprecated and will be removed in v5.0.0. Instead use
  ``.clone().as_dict()`` or ``.as_dict()`` (`#720
  <https://github.com/mauvilsa/jsonargparse/pull/720>`__).


v4.39.0 (2025-04-29)
--------------------

Added
^^^^^
- ``shtab`` hint for positionals in bash now includes the argument name (`#699
  <https://github.com/mauvilsa/jsonargparse/pull/699>`__).
- ``shtab`` support for optionals parsed as positionals (`#700
  <https://github.com/mauvilsa/jsonargparse/pull/700>`__).
- ``auto_cli`` now supports class ``@property`` (`#701
  <https://github.com/mauvilsa/jsonargparse/pull/701>`__).
- Resolve parameters completely from stubs when ``inspect.signature`` fails
  (`#698 <https://github.com/mauvilsa/jsonargparse/pull/698>`__).
- Option to enable validation of default values (`#711
  <https://github.com/mauvilsa/jsonargparse/pull/711>`__).
- Experimental support for custom instantiators receiving values applied by
  instantiation links (`#716
  <https://github.com/mauvilsa/jsonargparse/pull/716>`__).

Changed
^^^^^^^
- Untyped parameters with ``None`` default no longer skipped when
  ``fail_untyped=True`` (`#697
  <https://github.com/mauvilsa/jsonargparse/pull/697>`__).
- ``config_read_mode`` and ``docstring_parse`` options can now be set using
  ``set_parsing_settings`` (`#712
  <https://github.com/mauvilsa/jsonargparse/pull/712>`__).

Fixed
^^^^^
- ``ActionParser`` not updating ``dest`` of groups for instantiation (`#707
  <https://github.com/mauvilsa/jsonargparse/pull/707>`__).
- Nested generic dataclasses not working correctly (`#709
  <https://github.com/mauvilsa/jsonargparse/pull/709>`__).
- List append nested in subclass not working (`#710
  <https://github.com/mauvilsa/jsonargparse/pull/710>`__).

Deprecated
^^^^^^^^^^
- ``get_config_read_mode``, ``set_config_read_mode`` and
  ``set_docstring_parse_options`` are deprecated and will be removed in v5.0.0.
  Instead of ``set_config_read_mode`` and ``set_docstring_parse_options`` use
  ``set_parsing_settings``. There will be no replacement for
  ``get_config_read_mode`` since this is considered internal (`#712
  <https://github.com/mauvilsa/jsonargparse/pull/712>`__).


v4.38.0 (2025-03-26)
--------------------

Added
^^^^^
- Support ``shtab`` completion of ``Literal`` types (`#693
  <https://github.com/mauvilsa/jsonargparse/pull/693>`__).
- Support for parsing optionals as positionals (`#692
  <https://github.com/mauvilsa/jsonargparse/pull/692>`__).

Changed
^^^^^^^
- ``validate`` now checks values before required so that errors related to wrong
  level in a config are easier to understand (`#681
  <https://github.com/mauvilsa/jsonargparse/pull/681>`__).
- ``add_argument`` of a positional and providing ``default`` now raises an error
  (`#694 <https://github.com/mauvilsa/jsonargparse/pull/694>`__).

Fixed
^^^^^
- ``add_class_arguments`` with dashes in the ``nested_key`` fail to instantiate
  (`#679 <https://github.com/mauvilsa/jsonargparse/pull/679>`__).
- Regression parsing strings with omegaconf as the parser mode (`#686
  <https://github.com/mauvilsa/jsonargparse/pull/686>`__).
- Help incorrectly showing environment variable name for ``--print_shtab``.
- ``add_argument`` raises error when type is assigned with ``action=None``
  (`#687 <https://github.com/mauvilsa/jsonargparse/pull/687>`__).
- ``shtab`` failing when parser has positional arguments (`#693
  <https://github.com/mauvilsa/jsonargparse/pull/693>`__).


v4.37.0 (2025-02-14)
--------------------

Added
^^^^^
- Experimental support for sub-classing ``ArgumentParser`` to customize
  ``add_argument`` (`#661
  <https://github.com/mauvilsa/jsonargparse/pull/661>`__).

Fixed
^^^^^
- Incorrect instantiation order when instantiation targets share a parent (`#662
  <https://github.com/mauvilsa/jsonargparse/pull/662>`__).
- Pydantic discriminated unions handled incorrectly (`#667
  <https://github.com/mauvilsa/jsonargparse/pull/667>`__).
- Failure when a link target has an undefined parent (`#668
  <https://github.com/mauvilsa/jsonargparse/pull/668>`__).
- Functions that create types now have ``TypeAlias`` return type to avoid mypy
  errors (`#671 <https://github.com/mauvilsa/jsonargparse/pull/671>`__).
- String parsing regressions (`#673
  <https://github.com/mauvilsa/jsonargparse/pull/673>`__, `#674
  <https://github.com/mauvilsa/jsonargparse/pull/674>`__).
- Regression when using old ``CLI`` and inferring components from the local
  context (`#676 <https://github.com/mauvilsa/jsonargparse/pull/676>`__).


v4.36.0 (2025-01-17)
--------------------

Added
^^^^^
- Support without ``pyyaml``, though only an internal refactor prior to eventual
  removal of ``pyyaml`` as a required dependency in v5.0.0 (`#652
  <https://github.com/mauvilsa/jsonargparse/pull/652>`__).
- Support for ``toml`` as config file format (`#660
  <https://github.com/mauvilsa/jsonargparse/pull/660>`__).

Changed
^^^^^^^
- ``jsonargparse.CLI`` renamed to ``jsonargparse.auto_cli`` to follow `PEP 8
  <https://peps.python.org/pep-0008/#function-and-variable-names>`__ functions
  naming convention (`#640
  <https://github.com/mauvilsa/jsonargparse/pull/640>`__).
- ``ArgumentParser.check_config`` renamed to ``validate`` and ``skip_check``
  parameter of ``ArgumentParser.{dump, save, get_defaults}`` renamed to
  ``skip_validation`` (`#639
  <https://github.com/mauvilsa/jsonargparse/pull/639>`__).
- Fail when ``Namespace`` is used as a type to make it clear about being
  unsupported (`#656 <https://github.com/mauvilsa/jsonargparse/pull/656>`__).

Fixed
^^^^^
- Help for ``Protocol`` types not working correctly (`#645
  <https://github.com/mauvilsa/jsonargparse/pull/645>`__).
- Adding ``attrs.define`` dataclasses with nested dataclasses that are marked
  with ``attrs.field`` (such as for a default factory) are not parsed correctly
  (`#643 <https://github.com/mauvilsa/jsonargparse/pull/643>`__).
- Nested dataclass with ``init=False`` not working correctly (`#650
  <https://github.com/mauvilsa/jsonargparse/pull/650>`__).

Deprecated
^^^^^^^^^^
- ``ArgumentParser.check_config`` and ``skip_check`` parameter of
  ``ArgumentParser.{dump, save, get_defaults}`` are deprecated and will be
  removed in v5.0.0, instead use ``validate`` and ``skip_validation`` (`#639
  <https://github.com/mauvilsa/jsonargparse/pull/639>`__).


v4.35.0 (2024-12-16)
--------------------

Added
^^^^^
- Support for ``print config`` argument to reuse the name of the config argument
  by using ``%s`` (`#630 <https://github.com/mauvilsa/jsonargparse/pull/630>`__).

Changed
^^^^^^^
- Argument groups created from dataclass-like that have zero configurable
  arguments no longer adds a config loader (`#634
  <https://github.com/mauvilsa/jsonargparse/pull/634>`__).
- The ``CLASS_PATH_OR_NAME`` for subclass help is now optional and if not given
  the help of the base class is printed (`#628
  <https://github.com/mauvilsa/jsonargparse/pull/628>`__).

Fixed
^^^^^
- Account for change in ``ArgumentParser._parse_known_args`` since Python 3.12.8
  and 3.13.1 (`#644 <https://github.com/mauvilsa/jsonargparse/pull/644>`__).

Deprecated
^^^^^^^^^^
- ``add_dataclass_arguments`` is deprecated and will be removed in v5.0.0.
  Instead use ``add_class_arguments`` (`#634
  <https://github.com/mauvilsa/jsonargparse/pull/634>`__).
- From v5.0.0 the print config argument will by default reuse the name of the
  config argument as ``--print_%s`` instead of being always ``--print_config``
  (`#630 <https://github.com/mauvilsa/jsonargparse/pull/630>`__).


v4.34.1 (2024-12-02)
--------------------

Fixed
^^^^^
- List of dataclass with nested dataclass attribute fails to parse (`#625
  <https://github.com/mauvilsa/jsonargparse/pull/625>`__).
- ``NotRequired`` incorrectly having ``inspect._empty`` as default (`#625
  <https://github.com/mauvilsa/jsonargparse/pull/625>`__).
- Callable protocols failing to parse (`#637
  <https://github.com/mauvilsa/jsonargparse/pull/637>`__).
- Help incorrectly showing protocols in known subclasses (`#638
  <https://github.com/mauvilsa/jsonargparse/pull/638>`__).


v4.34.0 (2024-11-08)
--------------------

Added
^^^^^
- Support for PEP 692, i.e., ``Unpack[TypedDict]`` annotations for ``**kwargs``
  (`#586 <https://github.com/mauvilsa/jsonargparse/pull/586>`__).

Fixed
^^^^^
- Empty tuples are now parsed correctly instead of raising an error (`#592
  <https://github.com/mauvilsa/jsonargparse/pull/592>`__).
- Required and optional ``TypedDict`` keys are now correctly inferred when one
  inherits one ``TypedDict`` from another with different totality (`#597
  <https://github.com/mauvilsa/jsonargparse/pull/597>`__).
- Callables that return class not considering previous values (`#603
  <https://github.com/mauvilsa/jsonargparse/pull/603>`__).
- Custom instantiators not working for nested dependency injection (`#608
  <https://github.com/mauvilsa/jsonargparse/pull/608>`__).
- Failure when resolving forward references from dataclass parameter types
  (`#611 <https://github.com/mauvilsa/jsonargparse/pull/611>`__).
- Fix callable protocol inheritance.
  (`#599 <https://github.com/mauvilsa/jsonargparse/pull/599>`__).

Changed
^^^^^^^
- Callables that return class with class default now normalizes the default to
  a subclass spec with ``class_path`` (`#603
  <https://github.com/mauvilsa/jsonargparse/pull/603>`__).


v4.33.2 (2024-10-07)
--------------------

Fixed
^^^^^
- Fix `parse_argv_item` to address the behavior change in `argparse` since
  Python 3.12.7 (`#591 <https://github.com/mauvilsa/jsonargparse/pull/591>`__).


v4.33.1 (2024-09-26)
--------------------

Fixed
^^^^^
- Use ``jsonnet-sdist`` for python 3.13 to be allowed to push package to pypi
  (`#584 <https://github.com/mauvilsa/jsonargparse/pull/584>`__).


v4.33.0 (2024-09-25)
--------------------

Added
^^^^^
- Support for Python 3.13 (`#554
  <https://github.com/mauvilsa/jsonargparse/pull/554>`__).
- Support for ``NotRequired`` and ``Required`` annotations for ``TypedDict``
  keys (`#571 <https://github.com/mauvilsa/jsonargparse/pull/571>`__).
- ``dataclass`` types now accept ``class_path`` and ``init_args`` as value
  (`#581 <https://github.com/mauvilsa/jsonargparse/pull/581>`__).

Fixed
^^^^^
- Callable type with subclass return not showing the ``--*.help`` option (`#567
  <https://github.com/mauvilsa/jsonargparse/pull/567>`__).
- Forward referenced types not compatible with ``Type`` typehint (`#576
  <https://github.com/mauvilsa/jsonargparse/pull/576>`__).
- Subclass nested in ``Iterable`` makes help fail (`#578
  <https://github.com/mauvilsa/jsonargparse/pull/578>`__).
- ``Literal`` mixing enum values and strings failing to parse (`#580
  <https://github.com/mauvilsa/jsonargparse/pull/580>`__).

Changed
^^^^^^^
- Removed shtab experimental warning (`#561
  <https://github.com/mauvilsa/jsonargparse/pull/561>`__).
- For consistency ``add_subclass_arguments`` now sets default ``None`` instead
  of ``SUPPRESS`` (`#568 <https://github.com/mauvilsa/jsonargparse/pull/568>`__).
- Removed support for python 3.7 (`#583
  <https://github.com/mauvilsa/jsonargparse/pull/583>`__).


v4.32.1 (2024-08-23)
--------------------

Fixed
^^^^^
- ``dict`` types not correctly forwarding previous nested values when parsing
  (`#559 <https://github.com/mauvilsa/jsonargparse/pull/559>`__).
- ``List`` type incorrectly using defaults from previous item (`#560
  <https://github.com/mauvilsa/jsonargparse/pull/560>`__).
- ``--print_shtab`` not adding file completer for ``_ActionConfigLoad`` (`#562
  <https://github.com/mauvilsa/jsonargparse/pull/562>`__).
- ``parser_mode`` not inherited by nested parsers (`#564
  <https://github.com/mauvilsa/jsonargparse/pull/564>`__).


v4.32.0 (2024-07-19)
--------------------

Added
^^^^^
- Support for ``MappingProxyType`` as a type and as default for mapping types
  (`#540 <https://github.com/mauvilsa/jsonargparse/pull/540>`__).
- Support for ``OrderedDict`` as a type (`#545
  <https://github.com/mauvilsa/jsonargparse/pull/545>`__).
- New function ``get_loader`` to get the current loader for a given parser mode
  (`#543 <https://github.com/mauvilsa/jsonargparse/pull/543>`__).

Fixed
^^^^^
- ``dump`` failing when a link target requires serialization and
  ``skip_link_targets=False`` (`#542
  <https://github.com/mauvilsa/jsonargparse/pull/542>`__).
- ``default_config_files`` making parse fail for subcommands and nested subclass
  types (`#549 <https://github.com/mauvilsa/jsonargparse/pull/549>`__).
- Fixes related to transformers ``PreTrainedModel.from_pretrained`` (`#551
  <https://github.com/mauvilsa/jsonargparse/pull/551>`__):

    - Import path of inherited classmethod not resolving correctly (`#548
      <https://github.com/mauvilsa/jsonargparse/pull/548>`__).
    - Resolved parameters leading to multiple values for keyword argument (`#551
      <https://github.com/mauvilsa/jsonargparse/pull/551>`__).
    - Function with return type a class in ``class_path`` in some cases fails
      with unexpected ``instantiate`` parameter error (`#551
      <https://github.com/mauvilsa/jsonargparse/pull/551>`__).
    - Ignore incorrectly resolved ``config_file_name`` parameter for
      transformers model ``from_pretrained`` (`#551
      <https://github.com/mauvilsa/jsonargparse/pull/551>`__).


v4.31.0 (2024-06-27)
--------------------

Added
^^^^^
- Support async functions and methods in ``CLI`` (`#531
  <https://github.com/mauvilsa/jsonargparse/pull/531>`__).
- Support for ``Protocol`` types only accepting exact matching signature of
  public methods (`#526
  <https://github.com/mauvilsa/jsonargparse/pull/526>`__).

Fixed
^^^^^
- Resolving of import paths for some ``torch`` functions not working (`#535
  <https://github.com/mauvilsa/jsonargparse/pull/535>`__).
- ``--print_shtab`` crashing on failure to get signature parameters from one
  class (`#537 <https://github.com/mauvilsa/jsonargparse/pull/537>`__).

Changed
^^^^^^^
- Now ``--*.help`` output shows options without ``init_args`` (`#533
  <https://github.com/mauvilsa/jsonargparse/pull/533>`__).


v4.30.0 (2024-06-18)
--------------------

Added
^^^^^
- Allow adding config argument with ``action="config"`` avoiding need to import
  action class (`#512
  <https://github.com/mauvilsa/jsonargparse/pull/512>`__).
- Allow providing a function with return type a class in ``class_path`` (`#513
  <https://github.com/mauvilsa/jsonargparse/pull/513>`__).
- Automatic ``--print_shtab`` option when ``shtab`` is installed, providing
  completions for many type hints without the need to modify code (`#528
  <https://github.com/mauvilsa/jsonargparse/pull/528>`__).

Fixed
^^^^^
- Parsing incorrectly provides file content when type is a union with a
  subclass, PathLike and string (`#518
  <https://github.com/mauvilsa/jsonargparse/pull/518>`__).
- ``--print_config`` failing in some cases (`#531
  <https://github.com/mauvilsa/jsonargparse/pull/531>`__).
- Callable that returns class not using required parameter default from lambda
  (`#523 <https://github.com/mauvilsa/jsonargparse/pull/523>`__).
- Failing to parse list of dataclasses with nested optional dataclass (`#527
  <https://github.com/mauvilsa/jsonargparse/pull/527>`__).
- List of union of classes not accepted by ``add_subclass_arguments`` in
  ``python>=3.11`` (`#522
  <https://github.com/mauvilsa/jsonargparse/pull/522>`__).
- Optional pydantic model failing to parse with `__pydantic_private__` error
  (`#530 <https://github.com/mauvilsa/jsonargparse/pull/530>`__).


v4.29.0 (2024-05-24)
--------------------

Added
^^^^^
- Support for ``TypedDict`` (`#494
  <https://github.com/mauvilsa/jsonargparse/pull/494>`__).
- Directly providing a dict with parameters or a single parameter to a subclass
  or callable with class return now implicitly tries using the base class as
  ``class_path`` if not abstract (`#505
  <https://github.com/mauvilsa/jsonargparse/pull/505>`__).

Fixed
^^^^^
- Parameter resolving falling back to assumptions resolver for optional
  ``Union`` types (`#498
  <https://github.com/mauvilsa/jsonargparse/pull/498>`__).
- Nested parameters failing to parse from command line when value includes space
  (`#499 <https://github.com/mauvilsa/jsonargparse/pull/499>`__).
- ``format_usage()`` not working (`#502
  <https://github.com/mauvilsa/jsonargparse/pull/502>`__).
- Not able to modify init args for callable with class return and default class
  (`#504 <https://github.com/mauvilsa/jsonargparse/pull/504>`__).
- Nested values not validated when type not subclass and nested keys for
  subclass (`#506 <https://github.com/mauvilsa/jsonargparse/pull/506>`__).
- Dataclass with nested optional dataclass and default field factory failing to
  parse (`#508 <https://github.com/mauvilsa/jsonargparse/pull/508>`__).

Changed
^^^^^^^
- When parsing fails due to unexpected key, now there are specific error
  messages for the cases of groups and subcommands (`#506
  <https://github.com/mauvilsa/jsonargparse/pull/506>`__).


v4.28.0 (2024-04-17)
--------------------

Added
^^^^^
- Support for "-" as value for Path class initialization so that user can ask to
  use standard input/output instead of file (`#475
  <https://github.com/mauvilsa/jsonargparse/pull/475>`__).
- Option in ``CLI`` to provide subcommands help when components given in a dict
  (`#485 <https://github.com/mauvilsa/jsonargparse/pull/485>`__).
- `TypeAliasType` support added (`#480
  <https://github.com/mauvilsa/jsonargparse/pull/480>`__).

Fixed
^^^^^
- Account for breaking change in ``argparse.ArgumentParser._parse_optional``
  affecting python ``>=3.11.9`` and ``>=3.12.3`` (`#486
  <https://github.com/mauvilsa/jsonargparse/pull/486>`__).
- ``lazy_instance`` not working for callable classes (`#487
  <https://github.com/mauvilsa/jsonargparse/pull/487>`__).
- ``Callable`` type with class return and zero arguments not working (`#483
  <https://github.com/mauvilsa/jsonargparse/pull/483>`__).
- Attrs and Pydantic 2 dataclasses with non-init fields fail to instantiate
  (`#480 <https://github.com/mauvilsa/jsonargparse/pull/480>`__).
- Default values/factories for Pydantic 2 dataclasses with `Field` initializers
  are not right (`#480 <https://github.com/mauvilsa/jsonargparse/pull/480>`__).
- `Annotated` fields in dataclass-likes (eg FastAPI types) resolve incorrectly
  (`#480 <https://github.com/mauvilsa/jsonargparse/pull/480>`__).


v4.27.7 (2024-03-21)
--------------------

Fixed
^^^^^
- Regression from `14456c2
  <https://github.com/mauvilsa/jsonargparse/commit/14456c21ff7a11ba420f010d2b21bcfdb14977a2>`__
  that prevented ``**kwargs`` parameter resolving when an ``Optional[Callable]``
  type is used (`#476 <https://github.com/mauvilsa/jsonargparse/pull/476>`__).


v4.27.6 (2024-03-15)
--------------------

Fixed
^^^^^
- Failure when getting parameters from a class created with
  ``class_from_function`` from a ``classmethod`` without parameter types (`#458
  <https://github.com/mauvilsa/jsonargparse/pull/458>`__).
- Subsubcommand parse failing when ``default_env=True`` (`#466
  <https://github.com/mauvilsa/jsonargparse/pull/466>`__).
- Optional callable that returns a class instance with a lambda default,
  produces an invalid string default (`#469
  <https://github.com/mauvilsa/jsonargparse/pull/469>`__).
- dataclass single parameter change incorrectly resetting previous values (`#471
  <https://github.com/mauvilsa/jsonargparse/pull/471>`__).
- Add function signature failing when conditionally calling different functions
  (`#468 <https://github.com/mauvilsa/jsonargparse/pull/468>`__).


v4.27.5 (2024-02-12)
--------------------

Fixed
^^^^^
- Importable class instances fail to parse and serialize (`#448
  <https://github.com/mauvilsa/jsonargparse/pull/448>`__).
- Failure when trying to pickle instances created with ``lazy_instance`` (`#450
  <https://github.com/mauvilsa/jsonargparse/pull/450>`__).
- Confusing error message when creating a link with a target that is already a
  target of another link (`#451
  <https://github.com/mauvilsa/jsonargparse/pull/451>`__).


v4.27.4 (2024-02-01)
--------------------

Fixed
^^^^^
- ``argcomplete`` not working when type and choices given (`#443
  <https://github.com/mauvilsa/jsonargparse/pull/443>`__).
- Confusing error message when ``CLI`` is used with a class that defines a
  ``subcommand`` method (`#444
  <https://github.com/mauvilsa/jsonargparse/pull/444>`__).
- ``CLI`` crashes when a method has a ``config`` parameter. Due to redundancy,
  ``--config`` argument should not be added (`#445
  <https://github.com/mauvilsa/jsonargparse/pull/445>`__).


v4.27.3 (2024-01-26)
--------------------

Fixed
^^^^^
- Argument links not working for target ``init_args`` in an optional list (`#434
  <https://github.com/mauvilsa/jsonargparse/pull/434>`__).
- Signature parameter default that doesn't match its type failing on
  instantiation and serialization (`#435
  <https://github.com/mauvilsa/jsonargparse/pull/435>`__).


v4.27.2 (2024-01-18)
--------------------

Fixed
^^^^^
- reconplogger's logger level being unexpectedly overwritten (`#431
  <https://github.com/mauvilsa/jsonargparse/pull/431>`__).
- Signature parameter default value that doesn't match its type considered
  invalid (`#432 <https://github.com/mauvilsa/jsonargparse/pull/432>`__).


v4.27.1 (2023-11-23)
--------------------

Fixed
^^^^^
- Confusing error message when adding signature parameters that conflict with
  existing arguments (`#420
  <https://github.com/mauvilsa/jsonargparse/pull/420>`__).
- Deprecation warnings not printing the correct file and line of code (`#422
  <https://github.com/mauvilsa/jsonargparse/pull/422>`__).
- ``sub_configs=True`` not working for callable types that return a class (`#424
  <https://github.com/mauvilsa/jsonargparse/pull/424>`__).


v4.27.0 (2023-11-02)
--------------------

Added
^^^^^
- Support for pydantic's ``SecretStr`` type (`#416
  <https://github.com/mauvilsa/jsonargparse/pull/416>`__).
- New ``SecretStr`` type in ``jsonargparse.typing`` to provide secret support
  without additional dependency (`#416
  <https://github.com/mauvilsa/jsonargparse/pull/416>`__).

Fixed
^^^^^
- Links applied on parse failing when source is a class with a nested callable
  (`#417 <https://github.com/mauvilsa/jsonargparse/pull/417>`__).


v4.26.2 (2023-10-26)
--------------------

Fixed
^^^^^
- Failure to parse subclass added via add_argument and required arg as link
  target (`#409 <https://github.com/mauvilsa/jsonargparse/pull/409>`__).
- ``choices`` working incorrectly when ``nargs`` is ``+``, ``*`` or number
  (`#410 <https://github.com/mauvilsa/jsonargparse/pull/410>`__).
- Unable link two deep level arguments sharing the same root class (`#412
  <https://github.com/mauvilsa/jsonargparse/pull/412>`__).


v4.26.1 (2023-10-23)
--------------------

Fixed
^^^^^
- Failures when choices is a ``dict_keys`` object and value non-hashable (`#406
  <https://github.com/mauvilsa/jsonargparse/pull/406>`__).
- AST resolver not using the correct component globals in some cases (`#408
  <https://github.com/mauvilsa/jsonargparse/pull/408>`__).


v4.26.0 (2023-10-19)
--------------------

Added
^^^^^
- Support for on parse argument links with target subclasses in a list (`#399
  <https://github.com/mauvilsa/jsonargparse/pull/399>`__).
- AST resolver now supports some local import cases (`#403
  <https://github.com/mauvilsa/jsonargparse/pull/403>`__).

Fixed
^^^^^
- Failures with subcommands and default_config_files when keys are repeated
  (`#397 <https://github.com/mauvilsa/jsonargparse/pull/397>`__).
- Key related errors printing messages within single quotes (`#401
  <https://github.com/mauvilsa/jsonargparse/pull/401>`__).
- Choices not validated when value comes from config file (`#405
  <https://github.com/mauvilsa/jsonargparse/pull/405>`__).

Changed
^^^^^^^
- Subclass types no longer allow class instance to be set as default (`#400
  <https://github.com/mauvilsa/jsonargparse/pull/400>`__).
- ``JSONARGPARSE_DEBUG`` must now have a non-empty value to enable debug mode
  (`#402 <https://github.com/mauvilsa/jsonargparse/pull/402>`__).


v4.25.0 (2023-09-25)
--------------------

Added
^^^^^
- Support for user-defined generic types (`#378
  <https://github.com/mauvilsa/jsonargparse/pull/378>`__).
- New function ``extend_base_type`` for easy creation and registering of custom
  types that extend a base type (`#380
  <https://github.com/mauvilsa/jsonargparse/pull/380>`__).
- Support for ``Annotated`` types either ignoring the metadata or using it for
  validation in case of `pydantic types
  <https://docs.pydantic.dev/latest/api/types/>`__ (`#389
  <https://github.com/mauvilsa/jsonargparse/pull/389>`__).
- Support for Python 3.12 (`#376
  <https://github.com/mauvilsa/jsonargparse/pull/376>`__).

Fixed
^^^^^
- ``--print_config`` fails when parser has shallow links (`#381
  <https://github.com/mauvilsa/jsonargparse/pull/381>`__).
- Argument links unnecessarily applied when ``--print_config`` used and parser
  has subcommands (`#381
  <https://github.com/mauvilsa/jsonargparse/pull/381>`__).
- Parsing fails when data type is a ``Callable`` with multiple input arguments
  (`#383 <https://github.com/mauvilsa/jsonargparse/pull/383>`__).
- Postponed annotations not working for dataclasses (`#386
  <https://github.com/mauvilsa/jsonargparse/pull/386>`__).
- Unsupported pop/get default incorrectly sets default as ``None`` (`#390
  <https://github.com/mauvilsa/jsonargparse/pull/390>`__).
- Pydantic models and dataclasses not working for ``pydantic>=2.0.0`` (`#389
  <https://github.com/mauvilsa/jsonargparse/pull/389>`__).

Changed
^^^^^^^
- Provide a more informative error message to remind user to select and provide
  a subcommand when a subcommand is required but not given (`#371
  <https://github.com/mauvilsa/jsonargparse/pull/371>`__).
- Now when an argument link ``compute_fn`` fails, the error message will say
  this (`#381 <https://github.com/mauvilsa/jsonargparse/pull/381>`__).
- ``add_subclass_arguments`` now shows a better error message when an empty
  tuple is given (`lightning#18546
  <https://github.com/Lightning-AI/lightning/issues/18546>`__).
- Document the requirements for creating and using custom types (`#380
  <https://github.com/mauvilsa/jsonargparse/pull/380>`__).
- Parameters with default and without type, now get as type
  ``Union[type(default), Any]`` (`#390
  <https://github.com/mauvilsa/jsonargparse/pull/390>`__).
- Removed support for python 3.6 (`#373
  <https://github.com/mauvilsa/jsonargparse/pull/373>`__).


v4.24.1 (2023-09-06)
--------------------

Fixed
^^^^^
- Remove private ``linked_targets`` parameter from API Reference (`#365
  <https://github.com/mauvilsa/jsonargparse/pull/365>`__).
- Dataclass nested in list not setting defaults (`#363
  <https://github.com/mauvilsa/jsonargparse/pull/363>`__).
- AST resolver ``kwargs.pop()`` with conflicting defaults not setting the
  conditional default (`#364
  <https://github.com/mauvilsa/jsonargparse/pull/364>`__).
- ``ActionJsonSchema`` not setting correctly defaults when schema uses ``oneOf``
  (`#369 <https://github.com/mauvilsa/jsonargparse/pull/369>`__).
- Recommended ``print_config`` steps not working when ``default_config_files``
  used due to the config file initially being empty (`#370
  <https://github.com/mauvilsa/jsonargparse/pull/370>`__).


v4.24.0 (2023-08-23)
--------------------

Added
^^^^^
- New option in ``dump`` for including link targets (`#351
  <https://github.com/mauvilsa/jsonargparse/pull/351>`__).
- Support ``decimal.Decimal`` as a type (`#352
  <https://github.com/mauvilsa/jsonargparse/pull/352>`__).
- ``CLI`` now accepts components as a dict, such that the keys define names of
  the subcommands (`#346
  <https://github.com/mauvilsa/jsonargparse/pull/346>`__).
- Resolve types that use ``TYPE_CHECKING`` blocks (`#344
  <https://github.com/mauvilsa/jsonargparse/pull/344>`__).
- Improved resolving of nested forward references in types (`#344
  <https://github.com/mauvilsa/jsonargparse/pull/344>`__).
- The ``ext_vars`` for an ``ActionJsonnet`` argument can now have a default
  (`#358 <https://github.com/mauvilsa/jsonargparse/pull/358>`__).
- New method ``ArgumentParser.add_instantiator`` that enables developers to
  implement custom instantiation (`#326
  <https://github.com/mauvilsa/jsonargparse/pull/326>`__).

Deprecated
^^^^^^^^^^
- ``ActionJsonnetExtVars`` is deprecated and will be removed in v5.0.0. Instead
  use ``type=dict`` (`#358
  <https://github.com/mauvilsa/jsonargparse/pull/358>`__).


v4.23.1 (2023-08-04)
--------------------

Fixed
^^^^^
- ``save`` fails when a link target is a required parameter nested in a subclass
  (`#333 <https://github.com/mauvilsa/jsonargparse/pull/333>`__).
- ``typing.Literal`` types skipped when typing_extensions is installed (`#338
  <https://github.com/mauvilsa/jsonargparse/pull/338>`__).
- ``class_from_function`` failing when called on the same function multiple
  times (`#339 <https://github.com/mauvilsa/jsonargparse/pull/339>`__).
- Prevent showing errors when running ``ps`` on windows (`#340
  <https://github.com/mauvilsa/jsonargparse/pull/340>`__).


v4.23.0 (2023-07-27)
--------------------

Added
^^^^^
- Classes created with ``class_from_function`` now have a valid import path
  (`#315 <https://github.com/mauvilsa/jsonargparse/pull/315>`__).

Fixed
^^^^^
- Invalid environment variable names when ``env_prefix`` is derived from a
  ``prog`` containing dashes (`#323
  <https://github.com/mauvilsa/jsonargparse/pull/323>`__).
- Pylance unable to resolve types from ``jsonargparse.typing`` (`#325
  <https://github.com/mauvilsa/jsonargparse/pull/325>`__).
- Inconsistent ``ARG:`` and missing ``ENV:`` in help when ``default_env=True``
  (`#327 <https://github.com/mauvilsa/jsonargparse/pull/327>`__).
- ``typing.Literal`` types skipped on python 3.9 when typing_extensions is
  installed (`#328 <https://github.com/mauvilsa/jsonargparse/pull/328>`__).

Changed
^^^^^^^
- Subcommands main parser help changes (`#324 <https://github.com/mauvilsa/jsonargparse/pull/324>`__):
    - Set notation of subcommands choices now only included in usage.
    - In subcommands section, now each subcommand is always shown separately,
      including the name, and if available aliases and help.
    - When ``default_env=True`` include subcommand environment variable name.


v4.22.1 (2023-07-07)
--------------------

Fixed
^^^^^
- Parameter without default and type optional incorrectly added as a required
  argument (`#313 <https://github.com/mauvilsa/jsonargparse/pull/313>`__).
- ``class_from_function`` not failing when return annotation is missing (`#314
  <https://github.com/mauvilsa/jsonargparse/pull/314>`__).
- ``add_subclass_arguments`` with single base class and no docstring,
  incorrectly shown as tuple in help (`#318
  <https://github.com/mauvilsa/jsonargparse/pull/318>`__).
- When all arguments of a group are derived from links, a config load option is
  incorrectly shown in help (`#318
  <https://github.com/mauvilsa/jsonargparse/pull/318>`__).
- Printing help fails for parsers that have a link whose target is an argument
  lacking type and help (`#319
  <https://github.com/mauvilsa/jsonargparse/pull/319>`__).


v4.22.0 (2023-06-23)
--------------------

Added
^^^^^
- Parameters that receive a path now also accept ``os.PathLike`` type (`#298
  <https://github.com/mauvilsa/jsonargparse/pull/298>`__).
- ``class_from_function`` now supports ``func_return`` parameter to specify the
  return type of the function (`#307
  <https://github.com/mauvilsa/jsonargparse/pull/307>`__).
- Support for postponed evaluation of annotations PEP `563
  <https://peps.python.org/pep-0563/>`__ ``from __future__ import annotations``
  (`#294 <https://github.com/mauvilsa/jsonargparse/pull/294>`__).
- Backport types in python<=3.9 to support PEP `585
  <https://peps.python.org/pep-0585/>`__ and `604
  <https://peps.python.org/pep-0604/>`__ for postponed evaluation of annotations
  (`#294 <https://github.com/mauvilsa/jsonargparse/pull/294>`__).
- Support for ``range`` as a type (`#310
  <https://github.com/mauvilsa/jsonargparse/pull/310>`__).

Fixed
^^^^^
- Regular expressions vulnerable to polynomial runtime due to backtracking
  (`#300 <https://github.com/mauvilsa/jsonargparse/pull/300>`__).
- ``attrs`` fields with factory default causes parse to fail (`#303
  <https://github.com/mauvilsa/jsonargparse/pull/303>`__).
- Stop subclass dive if you hit bad import (`#304
  <https://github.com/mauvilsa/jsonargparse/pull/304>`__).

Changed
^^^^^^^
- Added ``_`` prefix to module names to be explicit about non-public API (`#302
  <https://github.com/mauvilsa/jsonargparse/pull/302>`__).

Deprecated
^^^^^^^^^^
- Importing from original non-public module paths (without ``_`` prefix) now
  gives a ``DeprecationWarning``. From v5.0.0 these imports will fail (`#302
  <https://github.com/mauvilsa/jsonargparse/pull/302>`__).


v4.21.2 (2023-06-08)
--------------------

Fixed
^^^^^
- Failure for nested argument in optional dataclass type (`#290
  <https://github.com/mauvilsa/jsonargparse/pull/290>`__).
- Argument links applied on parse silently ignored when the source validation
  fails (`#296 <https://github.com/mauvilsa/jsonargparse/pull/296>`__).


v4.21.1 (2023-05-09)
--------------------

Fixed
^^^^^
- AST resolver not working for dict used in a method when the dict is created
  using the curly braces syntax (`#273
  <https://github.com/mauvilsa/jsonargparse/pull/273>`__).
- Failure on multiple deep arguments linked on instantiation (`#282
  <https://github.com/mauvilsa/jsonargparse/pull/282>`__).


v4.21.0 (2023-04-21)
--------------------

Added
^^^^^
- Support for dataclasses nested in a type (`#267
  <https://github.com/mauvilsa/jsonargparse/pull/267>`__).
- Support for pydantic `models <https://docs.pydantic.dev/usage/models/>`__ and
  attrs `define <https://www.attrs.org/en/stable/examples.html>`__ similar to
  dataclasses (`#266 <https://github.com/mauvilsa/jsonargparse/pull/266>`__).
- Support for `pydantic types
  <https://docs.pydantic.dev/usage/types/#pydantic-types>`__ (`#268
  <https://github.com/mauvilsa/jsonargparse/pull/268>`__).
- Backport type stubs in python<=3.9 to support PEP `585
  <https://peps.python.org/pep-0585/>`__ and `604
  <https://peps.python.org/pep-0604/>`__ syntax (`#269
  <https://github.com/mauvilsa/jsonargparse/pull/269>`__).

Fixed
^^^^^
- `str` parameter in subclass incorrectly parsed as dict with implicit `null`
  value (`#263 <https://github.com/mauvilsa/jsonargparse/pull/263>`__).
- Wrong error indentation for subclass in union (`#264
  <https://github.com/mauvilsa/jsonargparse/pull/264>`__).
- ``dataclass`` from pydantic not working (`#266
  <https://github.com/mauvilsa/jsonargparse/pull/266>`__).
- ``add_dataclass_arguments`` not forwarding ``sub_configs`` parameter (`#267
  <https://github.com/mauvilsa/jsonargparse/pull/267>`__).
- Failure to instantiate nested class group without arguments (`#272
  <https://github.com/mauvilsa/jsonargparse/pull/272>`__).

Changed
^^^^^^^
- Switched from ``setup.cfg`` to ``pyproject.toml`` for configuration (`#260
  <https://github.com/mauvilsa/jsonargparse/pull/260>`__).
- Removed ``build_sphinx`` from ``setup.py`` and documented how to build (`#260
  <https://github.com/mauvilsa/jsonargparse/pull/260>`__).
- Include enum members in error when invalid value is given (`#261
  <https://github.com/mauvilsa/jsonargparse/pull/261>`__).
- The ``signatures`` extras now installs the ``typing-extensions`` package on
  python<=3.9 (`#269 <https://github.com/mauvilsa/jsonargparse/pull/269>`__).
- ``CLI`` now when given a class without methods, the class instance is returned
  (`#270 <https://github.com/mauvilsa/jsonargparse/pull/270>`__).

Deprecated
^^^^^^^^^^
- Support for python 3.6 will be removed in v5.0.0. New features added in
  >=4.21.0 releases are not guaranteed to work in python 3.6 (`#266
  <https://github.com/mauvilsa/jsonargparse/pull/266>`__).


v4.20.1 (2023-03-30)
--------------------

Fixed
^^^^^
- Dump not working for partial callable with return instance (`#246
  <https://github.com/mauvilsa/jsonargparse/pull/246>`__).
- Allow ``discard_init_args_on_class_path_change`` to handle more nested
  contexts (`#248 <https://github.com/mauvilsa/jsonargparse/pull/248>`__).
- Failure with dataclasses that have field with ``init=False`` (`#253
  <https://github.com/mauvilsa/jsonargparse/pull/253>`__).
- Failure when setting individual dict key values for subclasses and
  ``.init_args.`` is included in argument (`#254
  <https://github.com/mauvilsa/jsonargparse/pull/254>`__).


v4.20.0 (2023-02-20)
--------------------

Added
^^^^^
- ``CLI`` support for callable class instances (`#239
  <https://github.com/mauvilsa/jsonargparse/pull/239>`__).
- ``add_dataclass_arguments`` now supports the ``fail_untyped`` parameter (`#242
  <https://github.com/mauvilsa/jsonargparse/pull/242>`__).

Fixed
^^^^^
- ``add_subcommands`` fails when parser has required argument and default config
  available (`#233 <https://github.com/mauvilsa/jsonargparse/pull/233>`__).

Changed
^^^^^^^
- When parsing fails, now ``argparse.ArgumentError`` is raised instead of
  ``ParserError`` (`#231
  <https://github.com/mauvilsa/jsonargparse/pull/231>`__).
- Improved error messages when ``fail_untyped=True`` (`#240
  <https://github.com/mauvilsa/jsonargparse/pull/240>`__).
- ``CLI`` no longer uses the module's docstring as main parser description
  (`#245 <https://github.com/mauvilsa/jsonargparse/issues/245>`__).

Deprecated
^^^^^^^^^^
- Path ``skip_check`` parameter is deprecated and will be removed in v5.0.0.
  Instead use as type ``str`` or ``os.PathLike`` (`#228
  <https://github.com/mauvilsa/jsonargparse/pull/228>`__).
- Modifying Path attributes is deprecated. In v5.0.0 they will be properties
  without a setter and two renamed: ``rel_path -> relative`` and ``abs_path ->
  absolute`` (`#228 <https://github.com/mauvilsa/jsonargparse/pull/228>`__).
- ``ActionPathList`` is deprecated and will be removed in v5.0.0. Instead use as
  type ``List[<path_type>]`` with ``enable_path=True`` (`#228
  <https://github.com/mauvilsa/jsonargparse/pull/228>`__).
- ``ArgumentParser.error_handler`` is deprecated and will be removed in v5.0.0.
  Instead use the new exit_on_error parameter from argparse (`#231
  <https://github.com/mauvilsa/jsonargparse/pull/231>`__).


v4.19.0 (2022-12-27)
--------------------

Added
^^^^^
- ``CLI`` now supports the ``fail_untyped`` and ``parser_class`` parameters
  (`#210 <https://github.com/mauvilsa/jsonargparse/pull/210>`__, `#225
  <https://github.com/mauvilsa/jsonargparse/pull/225>`__).
- ``bytes`` and ``bytearray`` registered on first use and decodes from standard
  Base64 (`#215 <https://github.com/mauvilsa/jsonargparse/pull/215>`__).
- Support getting the import path of variables in modules, e.g.
  ``random.randint`` (`#216
  <https://github.com/mauvilsa/jsonargparse/pull/216>`__).
- Specific error messages for when an argument link uses as source the target of
  a previous parse link and vice versa (`#218
  <https://github.com/mauvilsa/jsonargparse/pull/218>`__).
- New resolver that identifies parameter types from stub files ``*.pyi`` (`#220
  <https://github.com/mauvilsa/jsonargparse/pull/220>`__).
- Support for relative paths within remote fsspec/url config files (`#222
  <https://github.com/mauvilsa/jsonargparse/pull/222>`__).
- New context manager methods for path types: ``open`` and
  ``relative_path_context`` (`#222
  <https://github.com/mauvilsa/jsonargparse/pull/222>`__).
- Path types now implement the ``os.PathLike`` protocol (`#222
  <https://github.com/mauvilsa/jsonargparse/pull/222>`__).
- New path mode ``cc`` to not require the parent directory to exists but that it
  can be created (`#222 <https://github.com/mauvilsa/jsonargparse/pull/222>`__).
- The parent parser class is now used to create internal parsers (`#225
  <https://github.com/mauvilsa/jsonargparse/pull/225>`__).

Fixed
^^^^^
- List type with empty list default causes failure (`#211
  <https://github.com/mauvilsa/jsonargparse/pull/211>`__).
- Pure dataclass instance default being considered as a subclass type (`#214
  <https://github.com/mauvilsa/jsonargparse/pull/214>`__).
- Discard ``init_args`` after ``class_path`` change causes error (`#212
  <https://github.com/mauvilsa/jsonargparse/pull/212>`__).
- ``fail_untyped=False`` not propagated to subclass ``--*.help`` actions (`#220
  <https://github.com/mauvilsa/jsonargparse/pull/220>`__).
- Issues reported by CodeQL (`#217
  <https://github.com/mauvilsa/jsonargparse/pull/217>`__).
- Incorrect value when ``Path`` is cast to ``str`` and ``rel_path`` was changed
  (`#222 <https://github.com/mauvilsa/jsonargparse/pull/222>`__).
- Argument links with target a subclass mixed with other types not working
  (`#223 <https://github.com/mauvilsa/jsonargparse/pull/223>`__).
- Failures when using a sequence type and the default is a tuple (`#224
  <https://github.com/mauvilsa/jsonargparse/pull/224>`__).
- Parent parser logger not being forwarded to subcommand and internal parsers
  (`#225 <https://github.com/mauvilsa/jsonargparse/pull/225>`__).

Changed
^^^^^^^
- Clearer error message for when an argument link targets a subclass and the
  target key does not have ``init_args`` (`#218
  <https://github.com/mauvilsa/jsonargparse/pull/218>`__).
- The ``signatures`` extras now installs the ``typeshed-client`` package (`#220
  <https://github.com/mauvilsa/jsonargparse/pull/220>`__).
- ``validators`` package is no longer a dependency (`#222
  <https://github.com/mauvilsa/jsonargparse/pull/222>`__).
- Path types are no longer a subclass of ``str`` (`#222
  <https://github.com/mauvilsa/jsonargparse/pull/222>`__).
- Parsing steps logging now at debug level (`#225
  <https://github.com/mauvilsa/jsonargparse/pull/225>`__).
- Discarding ``init_args`` warning changed to log at debug level (`#225
  <https://github.com/mauvilsa/jsonargparse/pull/225>`__).
- Removed replacing list instead of append warning (`#225
  <https://github.com/mauvilsa/jsonargparse/pull/225>`__).


v4.18.0 (2022-11-29)
--------------------

Added
^^^^^
- AST resolving for defaults with a class instance or a lambda that returns a
  class instance (`#198 <https://github.com/mauvilsa/jsonargparse/pull/198>`__).

Fixed
^^^^^
- ``bool`` values should not be accepted by ``int`` or ``float`` types.
- ``parse_string`` raises ``AttributeError`` when given a simple string.
- Added missing ``return_parser`` deprecation warning when ``CLI`` has
  subcommands.
- Parsing fails for registered types that can't be cast to boolean (`#197
  <https://github.com/mauvilsa/jsonargparse/pull/197>`__).
- List append not working for ``default_config_files`` set in a subcommand
  subparser (`#194 <https://github.com/mauvilsa/jsonargparse/pull/194>`__).
- Specifying only the class name through command line not working for
  ``Callable`` with class return type (`#198
  <https://github.com/mauvilsa/jsonargparse/pull/198>`__).
- ``init_args`` not discarded for nested subclasses provided through command
  line (`#199 <https://github.com/mauvilsa/jsonargparse/pull/199>`__).
- Unable to set/get values in ``Namespace`` when key is the same as a method
  name (`#201 <https://github.com/mauvilsa/jsonargparse/pull/201>`__).

Changed
^^^^^^^
- ``CLI`` no longer adds ``--config`` and ``--print_config`` if no arguments
  added to subcommand.
- ``CLI`` now uses the component's docstring short description for subparser
  descriptions.
- Slightly nicer type hint unexpected value error messages, in particular less
  redundancy for ``Union`` types.


v4.17.0 (2022-11-11)
--------------------

Added
^^^^^
- AST resolver now ignores if/elif/else code when condition is a global constant
  (`#190 <https://github.com/mauvilsa/jsonargparse/pull/190>`__).
- AST resolver support for conditional ``**kwargs`` use in multiple calls (`#190
  <https://github.com/mauvilsa/jsonargparse/pull/190>`__).

Fixed
^^^^^
- ``str`` type fails to parse value when pyyaml raises ``ConstructorError``
  (`#189 <https://github.com/mauvilsa/jsonargparse/issues/189>`__).
- ``Namespace`` clone should not deepcopy leaf values (`#190
  <https://github.com/mauvilsa/jsonargparse/pull/190>`__).
- ``_ActionHelpClassPath`` actions fail to instantiate when base class uses new
  union type syntax (`#191
  <https://github.com/mauvilsa/jsonargparse/pull/191>`__).

Changed
^^^^^^^
- Improved help usage and description for ``--print_config``.
- Registering ``pathlib.Path`` types so that they are not shown as subclass
  types.


v4.16.0 (2022-10-28)
--------------------

Added
^^^^^
- Type ``Any`` now parses and instantiates classes when given dict that follows
  subclass specification (`#182
  <https://github.com/mauvilsa/jsonargparse/pull/182>`__).
- Signature methods now accept skipping a number of positionals (`#186
  <https://github.com/mauvilsa/jsonargparse/pull/186>`__).
- Callable type hint with return type a class can now be given a subclass which
  produces a callable that returns an instance of the class (`#186
  <https://github.com/mauvilsa/jsonargparse/pull/186>`__).
- Support for Python 3.11 (`#184
  <https://github.com/mauvilsa/jsonargparse/pull/184>`__).

Fixed
^^^^^
- Fail to import on Python 3.7 when typing_extensions not installed (`#178
  <https://github.com/mauvilsa/jsonargparse/issues/178>`__).
- Crashing when using set typehint with specified dtype (`#183
  <https://github.com/mauvilsa/jsonargparse/issues/183>`__).

Changed
^^^^^^^
- Using ``set_defaults`` on a config argument raises error and suggests to use
  ``default_config_files`` (`lightning#15174
  <https://github.com/Lightning-AI/lightning/issues/15174>`__).
- Trying to add a second config argument to a single parser raises an exception
  (`#169 <https://github.com/mauvilsa/jsonargparse/issues/169>`__).


v4.15.2 (2022-10-20)
--------------------

Fixed
^^^^^
- Regression introduced in `6e7ae6d
  <https://github.com/mauvilsa/jsonargparse/commit/6e7ae6dca41d2bdf081731c042bba9d08b6f228f>`__
  that produced cryptic error message when an invalid argument given (`#172
  <https://github.com/mauvilsa/jsonargparse/issues/172>`__).
- ``default_env`` not forwarded to subcommand parsers, causing environment
  variable names to not be shown in subcommand help (`lightning#12790
  <https://github.com/Lightning-AI/lightning/issues/12790>`__).
- Cannot override Callable ``init_args`` without passing the ``class_path``
  (`#175 <https://github.com/mauvilsa/jsonargparse/pull/175>`__, `#176
  <https://github.com/mauvilsa/jsonargparse/pull/176>`__).
- Positional subclass type incorrectly adds subclass help as positional.
- Order of types in ``Union`` not being considered (`#177
  <https://github.com/mauvilsa/jsonargparse/pull/177>`__).
- ``str`` type fails to parse values of the form ``^\w+: *`` (`#177
  <https://github.com/mauvilsa/jsonargparse/pull/177>`__).
- ``parse_object`` does not consider given namespace for previous ``class_path``
  values (`#177 <https://github.com/mauvilsa/jsonargparse/pull/177>`__).


v4.15.1 (2022-10-07)
--------------------

Fixed
^^^^^
- ``compute_fn`` of an argument link applied on parse not given subclass default
  ``init_args`` when loading from config (`#166
  <https://github.com/mauvilsa/jsonargparse/pull/166>`__).
- Subclass ``--*.help`` option not available when type is a ``Union`` mixed with
  not subclass types (`#167
  <https://github.com/mauvilsa/jsonargparse/pull/167>`__).
- Override of ``dict_kwargs`` items from command line not working.
- Multiple subclass ``init_args`` given through command line not being
  considered (`lightning#15007
  <https://github.com/Lightning-AI/lightning/pull/15007>`__).
- ``Union`` types required all subtypes to be supported when expected to be at
  least one subtype supported (`#168
  <https://github.com/mauvilsa/jsonargparse/issues/168>`__).


v4.15.0 (2022-09-27)
--------------------

Added
^^^^^
- ``set_defaults`` now supports subclass by name and normalization of import
  path (`#162 <https://github.com/mauvilsa/jsonargparse/pull/162>`__).

Fixed
^^^^^
- Loop variable capture bug pointed out by lgtm.com (`#164
  <https://github.com/mauvilsa/jsonargparse/pull/164>`__).
- Issue with discard ``init_args`` when ``class_path`` not a subclass (`#162
  <https://github.com/mauvilsa/jsonargparse/pull/162>`__).
- No error shown when arguments given to class group that does not accept
  arguments (`#162 <https://github.com/mauvilsa/jsonargparse/pull/162>`__).
- Incorrect replacement of ``**kwargs`` when ``*args`` present in parameter
  resolver (`#162 <https://github.com/mauvilsa/jsonargparse/pull/162>`__).
- Override of ``class_path`` not discarding ``init_args`` when loading from
  config file (`#162 <https://github.com/mauvilsa/jsonargparse/pull/162>`__).
- Invalid values given to the ``compute_fn`` of a argument link applied on parse
  without showing an understandable error message (`#162
  <https://github.com/mauvilsa/jsonargparse/pull/162>`__).

Changed
^^^^^^^
- Now ``UUID`` and ``timedelta`` types are registered on first use to avoid
  possibly unused imports (`#163
  <https://github.com/mauvilsa/jsonargparse/pull/163>`__).
- json/yaml dump sort now defaults to false for all python implementations
  (`#163 <https://github.com/mauvilsa/jsonargparse/pull/163>`__).
- ``add_class_arguments`` will not add config load option if no added arguments
  (`#162 <https://github.com/mauvilsa/jsonargparse/pull/162>`__).


v4.14.1 (2022-09-26)
--------------------

Fixed
^^^^^
- Making ``import_docstring_parse`` a deprecated function only for
  pytorch-lightning backward compatibility.


v4.14.0 (2022-09-14)
--------------------

Added
^^^^^
- Support for ``os.PathLike`` as typehint (`#159
  <https://github.com/mauvilsa/jsonargparse/issues/159>`__).
- Also show known subclasses in help for ``Type[<type>]``.
- Support for attribute docstrings (`#150
  <https://github.com/mauvilsa/jsonargparse/issues/150>`__).
- Way to configure parsing docstrings with a single style.

Fixed
^^^^^
- Subclass nested argument incorrectly loaded as subclass config (`#159
  <https://github.com/mauvilsa/jsonargparse/issues/159>`__).
- Append to list not working for ``default_config_files`` in subcommands (`#157
  <https://github.com/mauvilsa/jsonargparse/issues/157>`__).


v4.13.3 (2022-09-06)
--------------------

Fixed
^^^^^
- Failure to parse when subcommand has no options (`#158
  <https://github.com/mauvilsa/jsonargparse/issues/158>`__).
- Optional packages being imported even though not used.
- Append to list not working for ``default_config_files`` (`#157
  <https://github.com/mauvilsa/jsonargparse/issues/157>`__).


v4.13.2 (2022-08-31)
--------------------

Fixed
^^^^^
- Failure to print help when ``object`` used as type hint.
- Failure to parse init args when type hint is union of str and class.
- Handle change of non-existent file exception type in latest fsspec version.


v4.13.1 (2022-08-05)
--------------------

Fixed
^^^^^
- Regression that caused parse to fail when providing ``init_args`` from command
  line and the subclass default set as a dict.


v4.13.0 (2022-08-03)
--------------------

Added
^^^^^
- Support setting through command line individual dict items without replacing
  (`#133 comment
  <https://github.com/mauvilsa/jsonargparse/issues/133#issuecomment-1194305222>`__).
- Support ``super()`` with non-immediate method resolution order parameter (`#153
  <https://github.com/mauvilsa/jsonargparse/issues/153>`__).

Fixed
^^^^^
- Mypy fails to find jsonargparse type hints (`#152
  <https://github.com/mauvilsa/jsonargparse/pull/152>`__).
- For multiple ``dict_kwargs`` command line arguments only the last one was
  kept.
- Positional ``list`` with subtype causing crash (`#154
  <https://github.com/mauvilsa/jsonargparse/issues/154>`__).


v4.12.0 (2022-07-22)
--------------------

Added
^^^^^
- Instantiation links now support multiple sources.
- AST resolver now supports ``cls()`` class instantiation in ``classmethod``
  (`#146 <https://github.com/mauvilsa/jsonargparse/issues/146>`__).
- AST resolver now supports ``pop`` and ``get`` from ``**kwargs``.

Fixed
^^^^^
- `file:///` scheme not working in windows (`#144
  <https://github.com/mauvilsa/jsonargparse/issues/144>`__).
- Instantiation links with source an entire subclass incorrectly showed
  ``--*.help``.
- Ensure AST-based parameter resolver handles value-less type annotations
  without error (`#148 <https://github.com/mauvilsa/jsonargparse/pull/148>`__).
- Discarding ``init_args`` on ``class_path`` change not working for ``Union``
  with mixed non-subclass types.
- In some cases debug logs not shown even though ``JSONARGPARSE_DEBUG`` set.

Changed
^^^^^^^
- Instantiation links with source an entire class no longer requires to have a
  compute function.
- Instantiation links no longer restricted to first nesting level.
- AST parameter resolver now only logs debug messages instead of failing (`#146
  <https://github.com/mauvilsa/jsonargparse/issues/146>`__).
- Documented AST resolver support for ``**kwargs`` use in property.


v4.11.0 (2022-07-12)
--------------------

Added
^^^^^
- ``env_prefix`` property now also accepts boolean. If set to False, no prefix
  is used for environment variable names (`#145
  <https://github.com/mauvilsa/jsonargparse/pull/145>`__).
- ``link_arguments`` support target being an entire subclass object
  (`lightning#13539
  <https://github.com/Lightning-AI/lightning/discussions/13539>`__).

Fixed
^^^^^
- Method resolution order not working correctly in parameter resolvers (`#143
  <https://github.com/mauvilsa/jsonargparse/issues/143>`__).

Deprecated
^^^^^^^^^^
- ``env_prefix`` property will no longer accept ``None`` in v5.0.0 (`#145
  <https://github.com/mauvilsa/jsonargparse/pull/145>`__).


v4.10.2 (2022-07-01)
--------------------

Fixed
^^^^^
- AST resolver fails for ``self._kwargs`` assign when a type hint is added.


v4.10.1 (2022-06-29)
--------------------

Fixed
^^^^^
- "Component not supported" crash instead of no parameters (`#141
  <https://github.com/mauvilsa/jsonargparse/issues/141>`__).
- Default from ``default_config_files`` not shown in help when argument has no
  default.
- Only ``init_args`` in later config overwrites instead of updates (`#142
  <https://github.com/mauvilsa/jsonargparse/issues/142>`__).


v4.10.0 (2022-06-21)
--------------------

Added
^^^^^
- Signature parameters resolved by inspecting the source code with ASTs
  (`lightning#11653
  <https://github.com/Lightning-AI/lightning/issues/11653>`__).
- Support init args for unresolved parameters in subclasses (`#114
  <https://github.com/mauvilsa/jsonargparse/issues/114>`__).
- Allow providing a config with ``init_args`` but no ``class_path`` (`#113
  <https://github.com/mauvilsa/jsonargparse/issues/113>`__).

Fixed
^^^^^
- ``dump`` with ``skip_default=True`` not working for subclasses without
  ``init_args`` and when a default value requires serializing.
- ``JSONARGPARSE_DEFAULT_ENV`` should have precedence over given value.
- Giving an invalid class path and then init args would print a misleading error
  message about the init arg instead of the class.
- In some cases ``print_config`` could output invalid values. Now a lenient
  check is done while dumping.
- Resolved some issues related to the logger property and reconplogger.
- Single dash ``'-'`` incorrectly parsed as ``[None]``.

Changed
^^^^^^^
- ``dataclasses`` no longer an optional, now an install require on python 3.6.
- Parameters of type ``POSITIONAL_OR_KEYWORD`` now considered ``KEYWORD`` (`#98
  <https://github.com/mauvilsa/jsonargparse/issues/98>`__).
- Some refactoring mostly related but not limited to the new AST support.
- ``JSONARGPARSE_DEBUG`` now also sets the reconplogger level to ``DEBUG``.
- Renamed the test files to follow the more standard ``test_*.py`` pattern.
- Now ``bool(Namespace())`` evaluates to ``False``.
- When a ``class_path`` is overridden, now only the config values that the new
  subclass doesn't accept are discarded.

Deprecated
^^^^^^^^^^
- ``logger`` property will no longer accept ``None`` in v5.0.0.


v4.9.0 (2022-06-01)
-------------------

Fixed
^^^^^
- ActionsContainer not calling ``LoggerProperty.__init__``.
- For type ``Union[type, List[type]`` when previous value is ``None`` then
  ``--arg+=elem`` should result in a list with single element.

Changed
^^^^^^^
- ``Literal`` options now shown in metavar like choices (`#106
  <https://github.com/mauvilsa/jsonargparse/issues/106>`__).
- ``tuple`` metavar now shown as ``[ITEM,...]``.
- Required arguments with ``None`` default now shown without brackets in usage.
- Improved description of ``--print_config`` in help.


v4.8.0 (2022-05-26)
-------------------

Added
^^^^^
- Support append to lists both from command line and config file (`#138
  <https://github.com/mauvilsa/jsonargparse/pull/138>`__).
- New ``register_unresolvable_import_paths`` function to allow getting the
  import paths of objects that don't have a proper ``__module__`` attribute
  (`lightning#13092
  <https://github.com/Lightning-AI/lightning/issues/13092>`__).
- New unit test for merge of config file ``init_args`` when ``class_path`` does
  not change (`#89 <https://github.com/mauvilsa/jsonargparse/issues/89>`__).

Changed
^^^^^^^
- Replaced custom pre-commit script with a .pre-commit-config.yaml file.
- All warnings are now caught in unit tests.
- Moved ``return_parser`` tests to deprecated tests module.


v4.7.3 (2022-05-10)
-------------------

Fixed
^^^^^
- ``sub_add_kwargs`` not propagated for parameters of final classes.
- New union syntax not working (`#136
  <https://github.com/mauvilsa/jsonargparse/issues/136>`__).


v4.7.2 (2022-04-29)
-------------------

Fixed
^^^^^
- Make ``import_docstring_parse`` backward compatible to support released
  versions of ``LightningCLI`` (`lightning#12918
  <https://github.com/Lightning-AI/lightning/pull/12918>`__).


v4.7.1 (2022-04-26)
-------------------

Fixed
^^^^^
- Properly catch exceptions when parsing docstrings (`lightning#12883
  <https://github.com/Lightning-AI/lightning/issues/12883>`__).


v4.7.0 (2022-04-20)
-------------------

Fixed
^^^^^
- Failing to parse strings that look like timestamps (`#135
  <https://github.com/mauvilsa/jsonargparse/issues/135>`__).
- Correctly consider nested mapping type without args as supported.
- New registered types incorrectly considered as class type.

Changed
^^^^^^^
- Final classes now added as group of actions instead of one typehint action.
- ``@final`` decorator now an import from typing_extensions if available.
- Exporting ``ActionsContainer`` to show respective methods in documentation.
- Raise ValueError when logger property given dict with unexpected key.


v4.6.0 (2022-04-11)
-------------------

Added
^^^^^
- Dump option to exclude entries whose value is the same as the default (`#132
  <https://github.com/mauvilsa/jsonargparse/pull/132>`__).
- Support specifying ``class_path`` only by name for known subclasses (`#84
  <https://github.com/mauvilsa/jsonargparse/issues/84>`__).
- ``add_argument`` with subclass type now also adds ``--*.help`` option.
- Support shorter subclass command line arguments by not requiring to have
  ``.init_args.``.
- Support for ``Literal`` backport from typing_extensions on python 3.7.
- Support nested subclass ``--*.help CLASS`` options.

Changed
^^^^^^^
- ``class_path``'s on parse are now normalized to shortest form.


v4.5.0 (2022-03-29)
-------------------

Added
^^^^^
- ``capture_parser`` function to get the parser object from a cli function.
- ``dump_header`` property to set header for yaml/jsonnet dumpers (`#79
  <https://github.com/mauvilsa/jsonargparse/issues/79>`__).
- ``Callable`` type now supports callable classes (`#110
  <https://github.com/mauvilsa/jsonargparse/issues/110>`__).

Fixed
^^^^^
- Bug in check for ``class_path``, ``init_args`` dicts.
- Module mocks in cli_tests.py.

Changed
^^^^^^^
- Moved argcomplete code from core to optionals module.
- ``Callable`` no longer a simple registered type.
- Import paths are now serialized as its shortest form.
- ``Callable`` default now shown in help as full import path.
- Moved typehint code from core to typehint module.
- Ignore argument links when source/target subclass does not have parameter
  (`#129 <https://github.com/mauvilsa/jsonargparse/issues/129>`__).
- Swapped order of argument links in help to ``source --> target``.

Deprecated
^^^^^^^^^^
- ``CLI``'s ``return_parser`` parameter will be removed in v5.0.0.


v4.4.0 (2022-03-18)
-------------------

Added
^^^^^
- Environment variables to enable features without code change:
    - ``JSONARGPARSE_DEFAULT_ENV`` to enable environment variable parsing.
    - ``JSONARGPARSE_DEBUG`` to print of stack trace on parse failure.

Fixed
^^^^^
- No error message for unrecognized arguments (`lightning#12303
  <https://github.com/Lightning-AI/lightning/issues/12303>`__).

Changed
^^^^^^^
- Use yaml.CSafeLoader for yaml loading if available.


v4.3.1 (2022-03-01)
-------------------

Fixed
^^^^^
- Incorrect use of ``yaml_load`` with jsonnet parser mode (`#125
  <https://github.com/mauvilsa/jsonargparse/issues/125>`__).
- Load of subconfigs not correctly changing working directory (`#125
  <https://github.com/mauvilsa/jsonargparse/issues/125>`__).
- Regression introduced in commit 97e4567 fixed and updated unit test to prevent
  it (`#128 <https://github.com/mauvilsa/jsonargparse/issues/128>`__).
- ``--print_config`` fails for subcommands when ``default_env=True`` (`#126
  <https://github.com/mauvilsa/jsonargparse/issues/126>`__).


v4.3.0 (2022-02-22)
-------------------

Added
^^^^^
- Subcommands now also consider parent parser's ``default_config_files``
  (`lightning#11622
  <https://github.com/Lightning-AI/lightning/pull/11622>`__).
- Automatically added group config load options are now shown in the help #121.

Fixed
^^^^^
- Dumper for ``jsonnet`` should be json instead of yaml (`#123
  <https://github.com/mauvilsa/jsonargparse/issues/123>`__).
- ``jsonnet`` import path not working correctly (`#122
  <https://github.com/mauvilsa/jsonargparse/issues/122>`__).

Changed
^^^^^^^
- ``ArgumentParser`` objects are now pickleable (`lightning#12011
  <https://github.com/Lightning-AI/lightning/pull/12011>`__).


v4.2.0 (2022-02-09)
-------------------

Added
^^^^^
- ``object_path_serializer`` and ``import_object`` support class methods #99.
- ``parser_mode`` is now a property that when set, propagates to subparsers.
- ``add_method_arguments`` also add parameters from same method of parent
  classes when ``*args`` or ``**kwargs`` present.

Fixed
^^^^^
- Optional Enum types incorrectly adding a ``--*.help`` argument.
- Specific errors for invalid value for ``--*.help class_path``.


v4.1.4 (2022-01-26)
-------------------

Fixed
^^^^^
- Subcommand parsers not using the parent's ``parser_mode``.
- Namespace ``__setitem__`` failing when key corresponds to a nested dict.


v4.1.3 (2022-01-24)
-------------------

Fixed
^^^^^
- String within curly braces parsed as dict due to yaml spec implicit values.


v4.1.2 (2022-01-20)
-------------------

Fixed
^^^^^
- Namespace TypeError with non-str inputs (`#116
  <https://github.com/mauvilsa/jsonargparse/issues/116>`__).
- ``print_config`` failing on subclass with required arguments (`#115
  <https://github.com/mauvilsa/jsonargparse/issues/115>`__).


v4.1.1 (2022-01-13)
-------------------

Fixed
^^^^^
- Bad config merging in ``handle_subcommands`` (`lightning#10859
  <https://github.com/Lightning-AI/lightning/issues/10859>`__).
- Unit tests failing with argcomplete>=2.0.0.


v4.1.0 (2021-12-06)
-------------------

Added
^^^^^
- ``set_loader`` function to allow replacing default yaml loader or adding a
  new parser mode.
- ``set_dumper`` function to allow changing default dump formats or adding new
  named dump formats.
- ``parser_mode='omegaconf'`` option to use OmegaConf as a loader, adding
  variable interpolation support.

Fixed
^^^^^
- ``class_from_function`` missing dereference of string return type (`#105
  <https://github.com/mauvilsa/jsonargparse/issues/105>`__).


v4.0.4 (2021-11-29)
-------------------

Fixed
^^^^^
- Linking of attributes applied on instantiation ignoring compute_fn.
- Show full class paths in ``--*.help`` description to avoid misinterpretation.
- ``--*.help`` action failing when fail_untyped and/or skip is required. (`#101
  <https://github.com/mauvilsa/jsonargparse/issues/101>`__).
- Raise exception if lazy_instance called with invalid lazy_kwargs.
- Only add subclass defaults on defaults merging (`#103
  <https://github.com/mauvilsa/jsonargparse/issues/103>`__).
- Strict type and required only on final config check (`#31
  <https://github.com/mauvilsa/jsonargparse/issues/31>`__).
- instantiate_classes failing for type hints with ``nargs='+'``.
- Useful error message when init_args value invalid.
- Specific error message when subclass dict has unexpected keys.
- Removed unnecessary recursive calls causing slow parsing.


v4.0.3 (2021-11-23)
-------------------

Fixed
^^^^^
- Command line parsing of init_args failing with subclasses without a default.
- get_default failing when destination key does not exist in default config file.
- Fixed issue with empty help string caused by a change in argparse python 3.9.


v4.0.2 (2021-11-22)
-------------------

Fixed
^^^^^
- Specifying init_args from the command line resulting in empty namespace when
  no prior class_path given.
- Fixed command line parsing of class_path and init_args options within
  subcommand.
- lazy_instance of final class leading to incorrect default that includes
  class_path and init_args.
- add_subclass_arguments not accepting a default keyword parameter.
- Make it possible to disable deprecation warnings.


v4.0.0 (2021-11-16)
-------------------

Added
^^^^^
- New Namespace class that natively supports nesting and avoids flat/dict
  conversions.
- python 3.10 is now supported and included in circleci tests.
- Readme changed to use doctest and tests are run in github workflow.
- More type hints throughout the code base (`#97
  <https://github.com/mauvilsa/jsonargparse/pull/97>`__).
- New unit tests to increase coverage (`#97
  <https://github.com/mauvilsa/jsonargparse/pull/97>`__).
- Include dataclasses extras require for tox testing (`#97
  <https://github.com/mauvilsa/jsonargparse/pull/97>`__).
- Automatic namespace to dict for link based on target or compute_fn type.

Fixed
^^^^^
- Fixed issues related to conflict namespace base (`#97
  <https://github.com/mauvilsa/jsonargparse/pull/97>`__).
- Fixed the parsing of ``Dict[int, str]`` type (`#97
  <https://github.com/mauvilsa/jsonargparse/pull/97>`__).
- Fixed inner relative config with for commented tests for parse_env and CLI
  (`#97 <https://github.com/mauvilsa/jsonargparse/pull/97>`__).
- init_args from default_config_files not discarded when class_path is
  overridden (`#97 <https://github.com/mauvilsa/jsonargparse/pull/97>`__).
- Problems with class instantiation for parameters of final classes.
- dump/save not removing linked target keys.
- lazy_instance not working with torch.nn.Module (`#96
  <https://github.com/mauvilsa/jsonargparse/issues/96>`__).

Changed
^^^^^^^
- General refactoring and cleanup related to new Namespace class (`#97
  <https://github.com/mauvilsa/jsonargparse/pull/97>`__).
- Parsed values from ActionJsonSchema/ActionJsonnet are now dict instead of
  Namespace (`#97 <https://github.com/mauvilsa/jsonargparse/pull/97>`__).
- Removed support for python 3.5 and related code cleanup (`#97
  <https://github.com/mauvilsa/jsonargparse/pull/97>`__).
- contextvars package is now an install require for python 3.6 (`#97
  <https://github.com/mauvilsa/jsonargparse/pull/97>`__).
- Deprecations are now shown as JsonargparseDeprecationWarning.

Deprecated
^^^^^^^^^^
- ArgumentParser's ``parse_as_dict`` option will be removed in v5.0.0.
- ArgumentParser's ``instantiate_subclasses`` method will be removed in v5.0.0.

Removed
^^^^^^^
- python 3.5 is no longer supported.


v3.19.4 (2021-10-04)
--------------------

Fixed
^^^^^
- self.logger undefined on SignatureArguments (`#92
  <https://github.com/mauvilsa/jsonargparse/issues/92>`__).
- Fix linking for deep targets (`#75
  <https://github.com/mauvilsa/jsonargparse/pull/75>`__).
- Fix import_object failing with "not enough values to unpack" (`#94
  <https://github.com/mauvilsa/jsonargparse/issues/94>`__).
- Yaml representer error when dumping unregistered default path type.


v3.19.3 (2021-09-16)
--------------------

Fixed
^^^^^
- add_subclass_arguments with required=False failing on instantiation (`#90
  <https://github.com/mauvilsa/jsonargparse/pull/90>`__).


v3.19.2 (2021-09-09)
--------------------

Fixed
^^^^^
- add_subclass_arguments with required=False failing when not given (`#83
  <https://github.com/mauvilsa/jsonargparse/issues/83>`__).


v3.19.1 (2021-09-03)
--------------------

Fixed
^^^^^
- Repeated instantiation of dataclasses (`lightning#9207
  <https://github.com/Lightning-AI/lightning/issues/9207>`__).


v3.19.0 (2021-08-27)
--------------------

Added
^^^^^
- ``save`` now supports saving to an fsspec path (`#86
  <https://github.com/mauvilsa/jsonargparse/issues/86>`__).

Fixed
^^^^^
- Multifile save not working correctly for subclasses (`#63
  <https://github.com/mauvilsa/jsonargparse/issues/63>`__).
- ``link_arguments`` not working for subcommands (`#82
  <https://github.com/mauvilsa/jsonargparse/issues/82>`__).

Changed
^^^^^^^
- Multiple subcommand settings without explicit subcommand is now a warning
  instead of exception.


v3.18.0 (2021-08-18)
--------------------

Added
^^^^^
- Support for parsing ``Mapping`` and ``MutableMapping`` types (`#66
  <https://github.com/mauvilsa/jsonargparse/pull/66>`__).
- Support for parsing ``frozenset``, ``MutableSequence`` and ``MutableSet``
  types (`#71 <https://github.com/mauvilsa/jsonargparse/pull/71>`__).

Fixed
^^^^^
- Don't discard ``init_args`` with non-changing ``--*.class_path`` argument.
- Don't ignore ``KeyError`` in call to instantiate_classes (`#81
  <https://github.com/mauvilsa/jsonargparse/issues/81>`__).
- Optional subcommands fail with a KeyError (`#68
  <https://github.com/mauvilsa/jsonargparse/issues/68>`__).
- Conflicting namespace for subclass key in subcommand.
- ``instantiate_classes`` not working for subcommand keys (`#78
  <https://github.com/mauvilsa/jsonargparse/pull/78>`__).
- Proper file not found message from _ActionConfigLoad (`#64
  <https://github.com/mauvilsa/jsonargparse/issues/64>`__).
- ``parse_path`` not parsing inner config files.

Changed
^^^^^^^
- Docstrings no longer supported for python 3.5.
- Show warning when ``--*.class_path`` discards previous ``init_args``.
- Trigger error when ``parse_args`` called with non-string value.
- ActionParser accepts both title and help, title having preference.
- Multiple subcommand settings allowed if explicit subcommand given.


v3.17.0 (2021-07-19)
--------------------

Added
^^^^^
- ``datetime.timedelta`` now supported as a type.
- New function ``class_from_function`` to add signature of functions that
  return an instantiated class.

Fixed
^^^^^
- ``--*.init_args.*`` causing crash when overriding value from config file.


v3.16.1 (2021-07-13)
--------------------

Fixed
^^^^^
- Signature functions not working for classes implemented with ``__new__``.
- ``instantiate_classes`` failing when keys not present in config object.


v3.16.0 (2021-07-05)
--------------------

Added
^^^^^
- ``lazy_instance`` function for serializable class type defaults.
- Support for parsing multiple matched default config files (`#58
  <https://github.com/mauvilsa/jsonargparse/issues/58>`__).

Fixed
^^^^^
- ``--*.class_path`` and ``--*.init_args.*`` arguments not being parsed.
- ``--help`` broken when default_config_files fail to parse (`#60
  <https://github.com/mauvilsa/jsonargparse/issues/60>`__).
- Pattern in default_config_files not using sort.


v3.15.0 (2021-06-22)
--------------------

Added
^^^^^
- Decorator for final classes and an is_final_class function to test it.
- Support for final classes as type hint.
- ``add_subclass_arguments`` now supports multiple classes given as tuple.
- ``add_subclass_arguments`` now supports the instantiate parameter.

Fixed
^^^^^
- Parsing of relative paths inside inner configs for type hint actions.


v3.14.0 (2021-06-08)
--------------------

Added
^^^^^
- Method ``instantiate_classes`` that instantiates subclasses and class groups.
- Support for ``link_arguments`` that are applied on instantiation.
- Method ``add_subclass_arguments`` now supports skipping of arguments.
- Added support for Type in type hints (`#59
  <https://github.com/mauvilsa/jsonargparse/issues/59>`__).

Fixed
^^^^^
- Custom string template to avoid problems with percent symbols in docstrings.


v3.13.1 (2021-06-03)
--------------------

Fixed
^^^^^
- Type hint Any not correctly serializing Enum and registered type values.


v3.13.0 (2021-06-02)
--------------------

Added
^^^^^
- Inner config file support for subclass type hints in signatures and CLI (`#57
  <https://github.com/mauvilsa/jsonargparse/issues/57>`__).
- Forward fail_untyped setting to nested subclass type hints.

Fixed
^^^^^
- With fail_untyped=True use type from default value instead of Any.
- Registered types and typing types incorrectly considered subclass types.

Changed
^^^^^^^
- Better structure of type hint error messages to ease understanding.


v3.12.1 (2021-05-19)
--------------------

Fixed
^^^^^
- ``--print_config`` can now be given before other arguments without value.
- Fixed conversion of flat namespace to dict when there is a nested empty namespace.
- Fixed issue with get_defaults with default config file and parse_as_dict=False.
- Fixed bug in save which failed when there was an int key.

Changed
^^^^^^^
- ``--print_config`` now only receives a value with ``=`` syntax.
- ``add_{class,method,function,dataclass}_arguments`` now return a list of
  added arguments.


v3.12.0 (2021-05-13)
--------------------

Added
^^^^^
- Path support for fsspec file systems using the 's' mode flag (`#55
  <https://github.com/mauvilsa/jsonargparse/pull/55>`__).
- set_config_read_mode function that can enable fsspec for config reading (`#55
  <https://github.com/mauvilsa/jsonargparse/pull/55>`__).
- Option for print_config and dump with help as yaml comments (`#56
  <https://github.com/mauvilsa/jsonargparse/pull/56>`__).

Changed
^^^^^^^
- print_config only added to parsers when ActionConfigFile is added.

Deprecated
^^^^^^^^^^
- set_url_support functionality now should be done with set_config_read_mode
  (`#55 <https://github.com/mauvilsa/jsonargparse/pull/55>`__).


v3.11.2 (2021-05-03)
--------------------

Fixed
^^^^^
- Link argument arrow ``<=`` can be confused as less or equal, changed to
  ``<--``.


v3.11.1 (2021-04-30)
--------------------

Fixed
^^^^^
- add_dataclass_arguments not making parameters without default as required (`#54
  <https://github.com/mauvilsa/jsonargparse/issues/54>`__).
- Removed from signature add methods required option included by mistake.


v3.11.0 (2021-04-27)
--------------------

Added
^^^^^
- CLI now has ``--config`` options at subcommand and subsubcommand levels.
- CLI now adds subcommands with help string taken from docstrings.
- print_config at subcommand level for global config with implicit subcommands.
- New Path_drw predefined type.
- Type hint arguments now support ``nargs='?'``.
- Signature methods can now skip arguments within init_args of subclasses.

Changed
^^^^^^^
- Removed skip_check from ActionPathList which was never implemented.

Deprecated
^^^^^^^^^^
- ActionPath should no longer be used, instead paths are given as type.

Fixed
^^^^^
- Actions not being applied for subsubcommand values.
- handle_subcommands not correctly inferring subsubcommand.


v3.10.1 (2021-04-24)
--------------------

Changed
^^^^^^^
- fail_untyped now adds untyped parameters as type Any and if no default
  then default set to None.

Fixed
^^^^^
- ``--*.help`` option being added for non-subclass types.
- Iterable and Sequence types not working for python>=3.7 (`#53
  <https://github.com/mauvilsa/jsonargparse/issues/53>`__).


v3.10.0 (2021-04-19)
--------------------

Added
^^^^^
- set_defaults method now works for arguments within subcommands.
- CLI set_defaults option to allow overriding of defaults.
- CLI return_parser option to ease inclusion in documentation.
- save_path_content attribute to save paths content on config save.
- New ``link_arguments`` method to derive an argument value from others.
- print_config now includes subclass init_args if class_path given.
- Subclass type hints now also have a ``--*.help`` option.

Changed
^^^^^^^
- Signature parameters whose name starts with "_" are skipped.
- The repr of Path now has the form ``Path_{mode}(``.

Fixed
^^^^^
- CLI now does instantiate_subclasses before running.


v3.9.0 (2021-04-09)
-------------------

Added
^^^^^
- New method add_dataclass_arguments.
- Dataclasses are now supported as a type.
- New predefined type Path_dc.
- Experimental Callable type support.
- Signature methods with nested key can be made required (`#51
  <https://github.com/mauvilsa/jsonargparse/pull/51>`__).
- Support for Literal types.
- New option in signatures methods to not fail for untyped required.

Changed
^^^^^^^
- Generation of yaml now uses internally pyyaml's safe_dump.
- New cleaner implementation for type hints support (`#51
  <https://github.com/mauvilsa/jsonargparse/pull/51>`__).
- Moved deprecated code to a module specific for this (`#51
  <https://github.com/mauvilsa/jsonargparse/pull/51>`__).
- Path types repr now has format Path(rel[, cwd=dir]).
- instantiate_subclasses now always returns a dict.

Deprecated
^^^^^^^^^^
- ActionEnum should no longer be used, instead enums are given as type (`#51
  <https://github.com/mauvilsa/jsonargparse/pull/51>`__).

Fixed
^^^^^
- Deserialization of types not being done for nested config files.


v3.8.1 (2021-03-22)
-------------------

Fixed
^^^^^
- Help fails saying required args missing if default config file exists (`#48
  <https://github.com/mauvilsa/jsonargparse/issues/48>`__).
- ActionYesNo arguments failing when parsing from environment variable (`#49
  <https://github.com/mauvilsa/jsonargparse/issues/49>`__).


v3.8.0 (2021-03-22)
-------------------

Added
^^^^^
- Path class now supports home prefix '~' (`#45
  <https://github.com/mauvilsa/jsonargparse/issues/45>`__).
- yaml/json dump kwargs can now be changed via attributes dump_yaml_kwargs and
  dump_json_kwargs.

Changed
^^^^^^^
- Now by default dump/save/print_config preserve the add arguments and argument
  groups order (only CPython>=3.6) (`#46
  <https://github.com/mauvilsa/jsonargparse/issues/46>`__).
- ActionParser group title now defaults to None if not given (`#47
  <https://github.com/mauvilsa/jsonargparse/issues/47>`__).
- Add argument with type Enum or type hint giving an action now raises error
  (`#45 <https://github.com/mauvilsa/jsonargparse/issues/45>`__).
- Parser help now also considers default_config_files and shows which config file
  was loaded (`#47 <https://github.com/mauvilsa/jsonargparse/issues/47>`__).
- get_default method now also considers default_config_files.
- get_defaults now raises ParserError if default config file not valid.

Fixed
^^^^^
- default_config_files property not removing help group when setting None.


v3.7.0 (2021-03-17)
-------------------

Changed
^^^^^^^
- ActionParser now moves all actions to the parent parser.
- The help of ActionParser arguments is now shown in the main help (`#41
  <https://github.com/mauvilsa/jsonargparse/issues/41>`__).

Fixed
^^^^^
- Use of required in ActionParser parsers not working (`#43
  <https://github.com/mauvilsa/jsonargparse/issues/43>`__).
- Nested options with names including dashes not working (`#42
  <https://github.com/mauvilsa/jsonargparse/issues/42>`__).
- DefaultHelpFormatter not properly using env_prefix to show var names.


v3.6.0 (2021-03-08)
-------------------

Added
^^^^^
- Function to register additional types for use in parsers.
- Type hint support for complex and UUID classes.

Changed
^^^^^^^
- PositiveInt and NonNegativeInt now gives error instead of silently truncating
  when given float.
- Types created with restricted_number_type and restricted_string_type now share
  a common TypeCore base class.

Fixed
^^^^^
- ActionOperators not give error if type already registered.
- List[Tuple] types not working correctly.
- Some nested dicts kept as Namespace by dump.


v3.5.1 (2021-02-26)
-------------------

Fixed
^^^^^
- Parsing of relative paths in default_config_files not working.
- Description of tuple type in the readme.


v3.5.0 (2021-02-12)
-------------------

Added
^^^^^
- Tuples with ellipsis are now supported (`#40
  <https://github.com/mauvilsa/jsonargparse/issues/40>`__).

Fixed
^^^^^
- Using dict as type incorrectly considered as class requiring class_path.
- Nested tuples were not working correctly (`#40
  <https://github.com/mauvilsa/jsonargparse/issues/40>`__).


v3.4.1 (2021-02-03)
-------------------

Fixed
^^^^^
- CLI crashed for class method when zero args given after subcommand.
- Options before subcommand provided in config file gave subcommand not given.
- Arguments in groups without help not showing required, type and default.
- Required arguments help incorrectly showed null default value.
- Various improvements and fixes to the readme.


v3.4.0 (2021-02-01)
-------------------

Added
^^^^^
- Save with multifile=True now creates original jsonnet file for ActionJsonnet.
- default_config_files is now a property of parser objects.
- Table in readme to ease understanding of extras requires for optional features
  (`#38 <https://github.com/mauvilsa/jsonargparse/issues/38>`__).

Changed
^^^^^^^
- Save with multifile=True uses file extension to choose json or yaml format.

Fixed
^^^^^
- Better exception message when using ActionJsonSchema and jsonschema not
  installed (`#38 <https://github.com/mauvilsa/jsonargparse/issues/38>`__).


v3.3.2 (2021-01-22)
-------------------

Fixed
^^^^^
- Changed actions so that keyword arguments are visible in API.
- Fixed save method short description which was copy paste of dump.
- Added missing docstring in instantiate_subclasses method.
- Fixed crash when using ``--help`` and ActionConfigFile not given help string.
- Standardized capitalization and punctuation of: help, config, version.


v3.3.1 (2021-01-08)
-------------------

Fixed
^^^^^
- instantiate_subclasses work properly when init_args not present.
- Addressed a couple of issues pointed out by sonarcloud.


v3.3.0 (2021-01-08)
-------------------

Added
^^^^^
- New add_subclass_arguments method to add as type with a specific help option.


v3.2.1 (2020-12-30)
-------------------

Added
^^^^^
- Automatic Optional for arguments with default None (`#30
  <https://github.com/mauvilsa/jsonargparse/issues/30>`__).
- CLI now supports running methods from classes.
- Signature arguments can now be loaded from independent config files (`#32
  <https://github.com/mauvilsa/jsonargparse/issues/32>`__).
- add_argument now supports enable_path for type based on jsonschema.
- print_config can now be given as value skip_null to exclude null entries.

Changed
^^^^^^^
- Improved description of parser used as standalone and for ActionParser (`#34
  <https://github.com/mauvilsa/jsonargparse/issues/34>`__).
- Removed ``__cwd__`` and top level ``__path__`` that were not needed.

Fixed
^^^^^
- ActionYesNo argument in help the type is now bool.
- Correctly skip self in add_method_arguments for inherited methods.
- Prevent failure of dump in cleanup_actions due to new _ActionConfigLoad.
- Prevent failure in save_paths for dict with int keys.
- Avoid duplicate config check failure message with subcommands.


v3.1.0 (2020-12-09)
-------------------

Added
^^^^^
- Support for multiple levels of subcommands (`#29
  <https://github.com/mauvilsa/jsonargparse/issues/29>`__).
- Default description of subcommands explaining use of ``--help``.


v3.0.1 (2020-12-02)
-------------------

Fixed
^^^^^
- add_class_arguments incorrectly added arguments from ``__call__`` instead
  of ``__init__`` for callable classes.


v3.0.0 (2020-12-01)
-------------------

Added
^^^^^
- Functions to add arguments from classes, methods and functions.
- CLI function that allows creating a line command line interface with a single
  line of code inspired by Fire.
- Typing module that includes predefined types and type generator functions
  for paths and restricted numbers/strings.
- Extended support to add_argument type to allow complex type hints.
- Parsers now include ``--print_config`` option to dump defaults.
- Support argcomplete for tab completion of arguments.

Changed
^^^^^^^
- ArgumentParsers by default now use as error_handler the
  usage_and_exit_error_handler.
- error_handler and formatter_class no longer accept as value a string.
- Changed SimpleNamespace to Namespace to avoid unnecessary differences with
  argparse.

Deprecated
^^^^^^^^^^
- ActionOperators should no longer be used, the new alternative is
  restricted number types.


v2.X.X
------

The change log was introduced in v3.0.0. For details of the changes for previous
versions take a look at the git log. It more or less reads like a change log.
