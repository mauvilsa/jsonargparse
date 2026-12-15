import argparse
import json
import locale
import os
import re
import shlex
from collections import defaultdict
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from copy import copy
from enum import Enum
from importlib.util import find_spec
from subprocess import PIPE, Popen
from typing import Literal, Union

from ._actions import ActionConfigFile, _ActionConfigLoad, _ActionHelpClassPath, remove_actions
from ._common import (
    NonParsingAction,
    get_optionals_as_positionals_actions,
    get_parsing_setting,
    is_subclasses_disabled,
)
from ._optionals import get_pydantic_path_type, install_extra_hint
from ._parameter_resolvers import get_signature_parameters
from ._typehints import (
    ActionTypeHint,
    callable_origin_types,
    get_all_subclass_paths,
    get_callable_return_type,
    get_help_types,
    get_typed_dict_key_type,
    get_typehint_origin,
    is_single_subclass_or_closed_type,
    is_structured_value_type,
    is_subclass,
    type_to_str,
)
from ._util import NoneType, Path, import_object, merge_config, unique


def handle_completions(parser):
    handle_argcomplete_autocomplete(parser)
    add_print_completion_argument(parser)


def add_print_completion_argument(parser):
    if getattr(parser, "parent_parser", None):
        return
    print_completion_argument = get_parsing_setting("add_print_completion_argument")
    if print_completion_argument and "--print_completion" not in parser._option_string_actions:
        parser.add_argument("--print_completion", action=PrintCompletionAction)


# argcomplete


def handle_argcomplete_autocomplete(parser):
    if find_spec("argcomplete") and "_ARGCOMPLETE" in os.environ:
        import argcomplete

        from ._common import parser_context

        patch_argcomplete_support()
        with parser_context(load_value_mode=parser.parser_mode):
            argcomplete.autocomplete(parser)


def patch_argcomplete_support():
    import argcomplete.finders

    parse_known_args = argcomplete.finders.IntrospectiveArgumentParser.parse_known_args
    if getattr(parse_known_args, "__jsonargparse_patched__", False):
        return

    def parse_known_args(self, args=None, namespace=None):
        return self._parse_known_args_internal(args=args, namespace=namespace, argcomplete=True)

    parse_known_args.__jsonargparse_patched__ = True
    argcomplete.finders.IntrospectiveArgumentParser.parse_known_args = parse_known_args


def get_argcomplete_namespace(parser, namespace):
    namespace = __import__("jsonargparse").Namespace(namespace)
    return merge_config(parser, parser.get_defaults(skip_validation=True), namespace).as_flat()


def get_files_completer():
    from argcomplete.completers import FilesCompleter

    return FilesCompleter()


def argcomplete_warn_redraw_prompt(prefix, message):
    import argcomplete

    if prefix != "":
        argcomplete.warn(message)
        with suppress(Exception):
            proc = Popen(f"ps -p {os.getppid()} -oppid=".split(), stdout=PIPE, stderr=PIPE)
            stdout, _ = proc.communicate()
            shell_pid = int(stdout.decode().strip())
            os.kill(shell_pid, 28)
    _ = "_" if locale.getlocale()[1] != "UTF-8" else "\xa0"
    return [_ + message.replace(" ", _), ""]


# shtab

shtab_shell: ContextVar = ContextVar("shtab_shell")
shtab_prog: ContextVar = ContextVar("shtab_prog")
shtab_preambles: ContextVar = ContextVar("shtab_preambles")


class PrintCompletionAction(NonParsingAction):
    def __init__(
        self,
        option_strings,
        dest=argparse.SUPPRESS,
        default=argparse.SUPPRESS,
        **kwargs,
    ):
        choices = ["jsonschema"]
        if find_spec("shtab"):
            import shtab

            choices.extend(f"shtab-{shell}" for shell in shtab.SUPPORTED_SHELLS)
        super().__init__(
            option_strings=option_strings,
            dest=dest,
            default=default,
            choices=choices,
            help="Print completion script.",
        )

    def __call__(self, parser, namespace, completion_type, option_string=None):
        print(parser.get_completion_script(completion_type))
        argparse.ArgumentParser.exit(parser, 0)


def get_completion_script(parser, completion_type: str, **kwargs) -> str:
    if completion_type == "jsonschema":
        from ._completions_jsonschema import config_jsonschema

        return json.dumps(config_jsonschema(parser), indent=2)  # doesn't modify the parser
    if not completion_type.startswith("shtab-"):
        raise ValueError(f"Unsupported completion_type: {completion_type}.")
    if not find_spec("shtab"):
        raise ValueError(
            f"shtab package is required for completion type '{completion_type}', {install_extra_hint('shtab')}"
        )
    script = get_shtab_script(parser, completion_type[len("shtab-") :], **kwargs)
    parser._invalidate_by_completion_script()
    return script


def get_shtab_script(parser, shell: str, preambles: list[str] | None = None) -> str:
    import shtab

    if shell not in shtab.SUPPORTED_SHELLS:
        raise ValueError(f"Unsupported completion_type: shtab-{shell}.")

    prog = norm_name(parser.prog)
    assert prog
    if not preambles:
        preambles = []
    if shell in typehint_preambles:
        preambles += [typehint_preambles[shell].strip().replace("{prog}", prog)]
    with prepare_actions_context(shell, prog, preambles):
        shtab_prepare_actions(parser)
    return shtab.complete(parser, shell, preamble="\n".join(preambles))


@contextmanager
def prepare_actions_context(shell, prog, preambles):
    token_shell = shtab_shell.set(shell)
    token_prog = shtab_prog.set(prog)
    token_preambles = shtab_preambles.set(preambles)
    try:
        yield
    finally:
        shtab_shell.reset(token_shell)
        shtab_prog.reset(token_prog)
        shtab_preambles.reset(token_preambles)


def norm_name(name: str) -> str:
    return re.sub(r"\W+", "_", name)


def shtab_prepare_actions(parser) -> None:
    remove_actions(parser, (PrintCompletionAction,))
    if parser._subcommands_action:
        for subparser in parser._subcommands_action._name_parser_map.values():
            shtab_prepare_actions(subparser)
        for choice_action in parser._subcommands_action._choices_actions:
            if choice_action.help is None:
                choice_action.help = ""  # shtab zsh requires the help of subcommands to be a string
    if get_parsing_setting("parse_optionals_as_positionals"):
        for action in get_optionals_as_positionals_actions(parser):
            clone = copy(action)
            clone.option_strings = []
            clone.nargs = "?"
            parser._actions.append(clone)
    for action in parser._actions:
        shtab_prepare_action(action, parser)


def shtab_prepare_action(action, parser) -> None:
    import shtab

    if isinstance(action, ActionTypeHint):  # like in the help, the --option:mode aliases are not listed
        action.option_strings = ActionTypeHint.without_prior_init_args_aliases(action).option_strings
    if action.choices or hasattr(action, "complete"):
        return

    complete = None
    if isinstance(action, (ActionConfigFile, _ActionConfigLoad)):
        complete = shtab.FILE
    elif isinstance(action, ActionTypeHint):
        typehint = action._typehint
        if get_typehint_origin(typehint) == Union:
            assert hasattr(typehint, "__args__")
            subtypes = [s for s in typehint.__args__ if s not in {NoneType, str, dict, list, tuple, bytes}]
            if len(subtypes) == 1:
                typehint = subtypes[0]
        pydantic_path_type = get_pydantic_path_type(typehint)
        if pydantic_path_type:
            complete = shtab.DIRECTORY if pydantic_path_type == "dir" else shtab.FILE
        elif is_subclass(typehint, Path):
            assert hasattr(typehint, "_mode")
            if "f" in typehint._mode:
                complete = shtab.FILE
            elif "d" in typehint._mode:
                complete = shtab.DIRECTORY
        elif is_subclass(typehint, os.PathLike):
            complete = shtab.FILE
    if complete:
        action.complete = complete
        return

    choices = None
    if isinstance(action, ActionTypeHint):
        skip = getattr(action, "sub_add_kwargs", {}).get("skip", set())
        prefix = action.option_strings[0] if action.option_strings else None
        choices, require_prefix = get_typehint_choices(action._typehint, prefix, parser, skip)
        if shtab_shell.get() in typehint_preambles:
            message = f"Expected type: {type_to_str(action._typehint)}"
            if action.option_strings == []:
                message = f"Argument: {action.dest}; " + message
            add_typehint_completion(
                parser,
                action,
                message,
                choices,
                require_prefix=require_prefix,
            )
            choices = None
    elif isinstance(action, _ActionHelpClassPath):
        choices = get_help_class_choices(action._typehint)
    if choices:
        action.choices = choices


# "{prog}" is a placeholder replaced with the normalized prog name, see get_shtab_script.
bash_compgen_typehint_name = "_jsonargparse_{prog}_compgen_typehint"
# When there are zero completions only a message is printed, so readline doesn't redraw the
# prompt. A SIGWINCH doesn't help since readline redraws only if the terminal size changed.
# Thus, ask the terminal for a device status report (\\e[5n) and bind its reply (\\e[0n) to
# redraw-current-line, making readline itself redraw once the completion function returns.
bash_compgen_typehint = """
[[ $- == *i* ]] && bind '"\\e[0n": redraw-current-line' 2>/dev/null
# tput gives the message colors when available, ignoring its errors, e.g. not installed or
# TERM unset, which leaves the colors empty
%(b)s="$(tput setaf 5 2>/dev/null || true)"
%(n)s="$(tput sgr0 2>/dev/null || true)"
%(name)s() {
  local CHOICES="$1" WORD="$2" MESSAGE="$3" REQUIRE_PREFIX="$4" TOTAL="$5"
  local IFS=$'\\n'  # choices may contain spaces, so split matches on newline only
  local MATCH=()
  # when the choices are not all that is accepted, without a prefix a single TAB (COMP_TYPE=9)
  # must not insert a choice, but <TAB><TAB> (COMP_TYPE=63) should still list them
  local LIST_ONLY=0
  if [ "$REQUIRE_PREFIX" = 1 ] && [ -z "$WORD" ]; then
    LIST_ONLY=1
  fi
  if [ "$LIST_ONLY" = 1 ] && [ "$COMP_TYPE" != 63 ]; then
    MATCH=()
  else
    MATCH=( $(IFS=" " compgen -W "$CHOICES" "$WORD") )
  fi
  local MATCHED=""
  if [ "$TOTAL" != 0 ]; then
    MATCHED="; ${#MATCH[@]}/$TOTAL matched choices"
  fi
  if [ ${#MATCH[@]} = 0 ]; then
    if [ "$COMP_TYPE" = 63 ]; then
      printf "${%(b)s}\\n%%s%%s\\n${%(n)s}" "$MESSAGE" "$MATCHED" >&2
      printf '\\033[5n' >&2
    fi
  else
    for match in "${MATCH[@]}"; do
      echo "$match"
    done
    # bash inserts a single completion even on <TAB><TAB>, an extra empty one makes it only list
    if [ "$LIST_ONLY" = 1 ] && [ ${#MATCH[@]} = 1 ]; then
      echo ""
    fi
    if [ "$COMP_TYPE" = 63 ]; then
      printf "${%(b)s}\\n%%s%%s${%(n)s}" "$MESSAGE" "$MATCHED" >&2
    fi
  fi
}
""" % {
    "name": bash_compgen_typehint_name,
    "b": "_jsonargparse_{prog}_color_message",
    "n": "_jsonargparse_{prog}_color_reset",
}


# "{prog}" is a placeholder replaced with the normalized prog name, see get_shtab_script.
zsh_compadd_typehint_name = "_jsonargparse_{prog}_compadd_typehint"
# Called with the message, whether choices require a prefix, and the compadd options given by
# _arguments. The choices are in the "choices" array, local to the calling function.
zsh_compadd_typehint = (
    zsh_compadd_typehint_name
    + r"""() {
  local message=${1//\%/%%} require_prefix=$2 format explanation
  shift 2
  # the explanation from _arguments only names the argument, so it is replaced by the message,
  # formatted like other descriptions if the user configured a format
  zparseopts -D -E X:=explanation
  zstyle -s ":completion:${curcontext}:descriptions" format format &&
    zformat -f message "$format" "d:$message"
  # -x shows the message even when no choice matches
  compadd "$@" -x "$message" -a choices
  # when the choices are not all that is accepted, without a prefix list them but don't insert
  if [[ $require_prefix = 1 && -z $PREFIX ]]; then
    compstate[insert]=''
    compstate[list]='list force'
  fi
}
"""
)

typehint_preambles = {"bash": bash_compgen_typehint, "zsh": zsh_compadd_typehint}


def add_typehint_completion(parser, action, message, choices, require_prefix=False) -> None:
    shell = shtab_shell.get()
    fn_name = parser.prog.replace(" [options] ", "_")
    fn_name = norm_name(f"_jsonargparse_{fn_name}_{action.dest}_typehint")
    if shell == "bash":
        fn_typehint = norm_name(bash_compgen_typehint_name.replace("{prog}", shtab_prog.get()))
        # choices are quoted twice: once so that compgen -W splits them into the intended words,
        # and once so that the whole word list reaches the function as a single argument.
        wordlist = shlex.quote(" ".join(shlex.quote(c) for c in choices))
        fn = '{fn_name}(){{ {fn_typehint} {choices} "$1" {message} {require_prefix} {total}; }}'
    else:
        fn_typehint = norm_name(zsh_compadd_typehint_name.replace("{prog}", shtab_prog.get()))
        wordlist = " ".join(shlex.quote(c) for c in choices)
        fn = '{fn_name}(){{ local choices=({choices}); {fn_typehint} {message} {require_prefix} "$@"; }}'
    fn = fn.format(
        fn_name=fn_name,
        fn_typehint=fn_typehint,
        choices=wordlist,
        message=shlex.quote(message),
        require_prefix=1 if require_prefix else 0,
        total=len(choices),
    )
    shtab_preambles.get().append(fn)
    action.complete = {shell: fn_name}


def get_typehint_choices(typehint, prefix, parser, skip, added_subclasses=None) -> tuple[list[str], bool]:
    if not added_subclasses:
        added_subclasses = set()

    def get_choices_state(typehint) -> tuple[list[str], bool, bool]:
        if typehint is bool:
            return ["true", "false"], True, False
        if typehint is NoneType:
            return ["null"], True, False
        if is_subclass(typehint, Enum):
            return list(typehint.__members__), True, False

        origin = get_typehint_origin(typehint)
        if origin == Literal:
            choices = []
            for arg in typehint.__args__:
                if isinstance(arg, bool):
                    choices.append(str(arg).lower())
                elif arg is None:
                    choices.append("null")
                elif isinstance(arg, (str, int, float)):
                    choices.append(str(arg))
            return choices, True, False

        if origin == Union:
            choices = []
            has_explicit_choices = False
            has_open_values = False
            for subtype in typehint.__args__:
                if subtype in added_subclasses:
                    continue
                subchoices, subexplicit, subopen = get_choices_state(subtype)
                choices.extend(subchoices)
                has_explicit_choices = has_explicit_choices or subexplicit
                has_open_values = has_open_values or subopen
            return choices, has_explicit_choices, has_open_values

        if ActionTypeHint.is_subclass_typehint(typehint):
            added_subclasses.add(typehint)
            choices = add_subactions_and_get_subclass_choices(typehint, prefix, parser, skip, added_subclasses)
            return choices, True, False

        if is_structured_value_type(typehint) or (
            is_single_subclass_or_closed_type(typehint, origin) and is_subclasses_disabled(typehint)
        ):
            # a dataclass-like type is only inlined as a group when not in a union and a typed dict
            # or named tuple never is, so their init args, keys or fields need to be added as
            # options to complete them
            added_subclasses.add(typehint)
            add_subactions_and_get_subclass_choices(typehint, prefix, parser, skip, added_subclasses, closed_type=True)
            return [], False, True

        if origin in callable_origin_types:
            return_type = get_callable_return_type(typehint)
            if return_type and ActionTypeHint.is_subclass_typehint(return_type):
                num_args = len(typehint.__args__) - 1
                skip.add(num_args)
                choices = add_subactions_and_get_subclass_choices(return_type, prefix, parser, skip, added_subclasses)
                return choices, True, False
            return [], False, return_type is None

        return [], False, True

    choices, has_explicit_choices, has_open_values = get_choices_state(typehint)
    require_prefix = get_typehint_origin(typehint) == Union and has_explicit_choices and has_open_values
    return choices, require_prefix


def add_subactions_and_get_subclass_choices(
    typehint, prefix, parser, skip, added_subclasses, closed_type: bool = False
) -> list[str]:
    choices: list[str] = []
    init_args = defaultdict(list)
    subclasses = defaultdict(list)
    # a closed type is not a choice, since only its init args are accepted
    classes: list = [typehint] if closed_type else get_all_subclass_paths(typehint)
    for class_or_path in classes:
        name = class_or_path if isinstance(class_or_path, str) else class_or_path.__name__
        if isinstance(class_or_path, str):
            choices.append(class_or_path)
        try:
            cls = import_object(class_or_path, check_path=False) if isinstance(class_or_path, str) else class_or_path
            params = get_signature_parameters(cls, None, parser._logger)
        except Exception as ex:
            parser._logger.debug(f"Unable to get signature parameters for '{name}': {ex}")
            continue
        num_skip = next((s for s in skip if isinstance(s, int)), 0)
        if num_skip > 0:
            params = params[num_skip:]
        for param in params:
            if param.name not in skip:
                # the wrappers of typed dict keys only state requiredness, not the type to complete
                init_args[param.name].append(get_typed_dict_key_type(param.annotation))
                subclasses[param.name].append(name.rsplit(".", 1)[-1])

    if prefix is not None:
        for name, subtypes in init_args.items():
            option_string = f"{prefix}.{name}"
            if option_string not in parser._option_string_actions:
                action = parser.add_argument(option_string)
                for subtype in unique(subtypes):
                    subchoices, require_prefix = get_typehint_choices(
                        subtype, option_string, parser, skip, added_subclasses
                    )
                    if shtab_shell.get() in typehint_preambles:
                        message = f"Expected type: {type_to_str(subtype)}"
                        if not closed_type:
                            message += f"; Accepted by subclasses: {', '.join(subclasses[name])}"
                        add_typehint_completion(
                            parser,
                            action,
                            message,
                            subchoices,
                            require_prefix=require_prefix,
                        )
                    elif subchoices:
                        action.choices = subchoices

    return choices


def get_help_class_choices(typehint) -> list[str]:
    choices: list[str] = []
    for help_type in get_help_types(typehint) or []:
        if is_structured_value_type(help_type):
            # a typed dict or named tuple doesn't accept a class path, only its name
            choices.append(help_type.__name__)
        else:
            choices += [p for p in get_all_subclass_paths(help_type) if p not in choices]
    return choices
