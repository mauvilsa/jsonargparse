from __future__ import annotations

import sys
from unittest.mock import patch

import pytest

from jsonargparse import ArgumentError, set_parsing_settings
from jsonargparse._optionals import (
    _get_config_read_mode,
    docstring_parser_support,
    fallback_final,
    fsspec_support,
    get_docstring_parse_options,
    import_docstring_parser,
    import_fsspec,
    import_jsonnet,
    import_jsonschema,
    import_pyyaml,
    import_requests,
    import_ruamel,
    jsonnet_support,
    jsonschema_support,
    pyyaml_available,
    ruamel_support,
    url_support,
)
from jsonargparse.typing import is_final_class
from jsonargparse_tests.conftest import (
    get_parse_args_stdout,
    get_parser_help,
    skip_if_docstring_parser_unavailable,
    skip_if_fsspec_unavailable,
    skip_if_no_pyyaml,
    skip_if_requests_unavailable,
)

# pyyaml support


@skip_if_no_pyyaml
def test_pyyaml_support_true():
    import_pyyaml("test_pyyaml_support_true")


@pytest.mark.skipif(pyyaml_available, reason="PyYAML package should not be installed")
def test_pyyaml_support_false():
    with pytest.raises(ImportError) as ctx:
        import_pyyaml("test_pyyaml_support_false")
    ctx.match("test_pyyaml_support_false")
    ctx.match(r'pip install "jsonargparse\[yaml\]"')


# jsonschema support


@pytest.mark.skipif(not jsonschema_support, reason="jsonschema package is required")
def test_jsonschema_support_true():
    import_jsonschema("test_jsonschema_support_true")


@pytest.mark.skipif(jsonschema_support, reason="jsonschema package should not be installed")
def test_jsonschema_support_false():
    with pytest.raises(ImportError) as ctx:
        import_jsonschema("test_jsonschema_support_false")
    ctx.match("test_jsonschema_support_false")
    ctx.match(r'pip install "jsonargparse\[jsonschema\]"')


# jsonnet support


@pytest.mark.skipif(not jsonnet_support, reason="jsonnet package is required")
def test_jsonnet_support_true():
    import_jsonnet("test_jsonnet_support_true")


@pytest.mark.skipif(jsonnet_support, reason="jsonnet package should not be installed")
def test_jsonnet_support_false():
    with pytest.raises(ImportError) as ctx:
        import_jsonnet("test_jsonnet_support_false")
    ctx.match("test_jsonnet_support_false")
    ctx.match(r'pip install "jsonargparse\[jsonnet\]"')


# requests support


@skip_if_requests_unavailable
def test_url_support_true():
    import_requests("test_url_support_true")


@pytest.mark.skipif(url_support, reason="requests package should not be installed")
def test_url_support_false():
    with pytest.raises(ImportError) as ctx:
        import_requests("test_url_support_false")
    ctx.match("test_url_support_false")
    ctx.match(r'pip install "jsonargparse\[urls\]"')


# docstring-parser support


@skip_if_docstring_parser_unavailable
def test_docstring_parser_support_true():
    import_docstring_parser("test_docstring_parser_support_true")


@pytest.mark.skipif(docstring_parser_support, reason="docstring-parser package should not be installed")
def test_docstring_parser_support_false():
    with pytest.raises(ImportError) as ctx:
        import_docstring_parser("test_docstring_parser_support_false")
    ctx.match("test_docstring_parser_support_false")
    ctx.match(r'pip install "jsonargparse\[docstrings\]"')


@skip_if_docstring_parser_unavailable
def test_docstring_parse_options():
    from docstring_parser import DocstringStyle

    options = get_docstring_parse_options()
    options["style"] = None
    options = get_docstring_parse_options()

    for style in [DocstringStyle.NUMPYDOC, DocstringStyle.GOOGLE]:
        set_parsing_settings(docstring_parse_style=style)
        assert options["style"] == style
    with pytest.raises(ValueError):
        set_parsing_settings(docstring_parse_style="invalid")

    assert options["attribute_docstrings"] is False
    for attribute_docstrings in [True, False]:
        set_parsing_settings(docstring_parse_attribute_docstrings=attribute_docstrings)
        assert options["attribute_docstrings"] is attribute_docstrings
    with pytest.raises(ValueError):
        set_parsing_settings(docstring_parse_attribute_docstrings="invalid")


# fsspec support


@skip_if_fsspec_unavailable
def test_fsspec_support_true():
    import_fsspec("test_fsspec_support_true")


@pytest.mark.skipif(fsspec_support, reason="fsspec package should not be installed")
def test_fsspec_support_false():
    with pytest.raises(ImportError) as ctx:
        import_fsspec("test_fsspec_support_false")
    ctx.match("test_fsspec_support_false")
    ctx.match(r'pip install "jsonargparse\[fsspec\]"')


# ruamel.yaml support


@pytest.mark.skipif(not ruamel_support, reason="ruamel.yaml package is required")
def test_ruamel_support_true():
    import_ruamel("test_ruamel_support_true")


@pytest.mark.skipif(ruamel_support, reason="ruamel.yaml package should not be installed")
def test_ruamel_support_false():
    with pytest.raises(ImportError) as ctx:
        import_ruamel("test_ruamel_support_false")
    ctx.match("test_ruamel_support_false")
    ctx.match(r'pip install "jsonargparse\[ruamel\]"')


@pytest.mark.parametrize("flag", ["comments", "provenance"])
def test_print_config_flag_requires_ruamel(print_parser, flag):
    with patch("jsonargparse._actions.ruamel_support", False):
        assert f"{flag}," in get_parser_help(print_parser)
        with pytest.raises(ArgumentError, match=f'"{flag}" requires the ruamel.yaml package.*jsonargparse.ruamel'):
            get_parse_args_stdout(print_parser, [f"--print_config={flag}"])


# config read mode tests


@skip_if_requests_unavailable
def test_config_read_mode_url_support_true():
    assert _get_config_read_mode() == "fr"
    set_parsing_settings(config_read_mode_urls_enabled=True)
    assert _get_config_read_mode() == "fur"
    set_parsing_settings(config_read_mode_urls_enabled=False)
    assert _get_config_read_mode() == "fr"


@pytest.mark.skipif(url_support, reason="request package should not be installed")
def test_config_read_mode_url_support_false():
    assert _get_config_read_mode() == "fr"
    with pytest.raises(ImportError, match=r"required by config_read_mode_urls_enabled.*jsonargparse\[urls\]"):
        set_parsing_settings(config_read_mode_urls_enabled=True)
    assert _get_config_read_mode() == "fr"
    set_parsing_settings(config_read_mode_urls_enabled=False)
    assert _get_config_read_mode() == "fr"


@skip_if_fsspec_unavailable
def test_config_read_mode_fsspec_support_true():
    assert _get_config_read_mode() == "fr"
    set_parsing_settings(config_read_mode_fsspec_enabled=True)
    assert _get_config_read_mode() == "fsr"
    set_parsing_settings(config_read_mode_fsspec_enabled=False)
    assert _get_config_read_mode() == "fr"


@skip_if_requests_unavailable
@skip_if_fsspec_unavailable
def test_config_read_mode_urls_and_fsspec_independent():
    assert _get_config_read_mode() == "fr"
    set_parsing_settings(config_read_mode_urls_enabled=True)
    set_parsing_settings(config_read_mode_fsspec_enabled=True)
    assert _get_config_read_mode() == "fsur"
    set_parsing_settings(config_read_mode_urls_enabled=False)
    assert _get_config_read_mode() == "fsr"
    set_parsing_settings(config_read_mode_fsspec_enabled=False)
    assert _get_config_read_mode() == "fr"


@pytest.mark.skipif(fsspec_support, reason="fsspec package should not be installed")
def test_config_read_mode_fsspec_support_false():
    assert _get_config_read_mode() == "fr"
    with pytest.raises(ImportError, match=r"required by config_read_mode_fsspec_enabled.*jsonargparse\[fsspec\]"):
        set_parsing_settings(config_read_mode_fsspec_enabled=True)
    assert _get_config_read_mode() == "fr"
    set_parsing_settings(config_read_mode_fsspec_enabled=False)
    assert _get_config_read_mode() == "fr"


# final decorator tests


@fallback_final
class FinalClass:
    pass


@pytest.mark.skipif(sys.version_info < (3, 11), reason="final decorator __final__ introduced in python 3.11")
def test_final_decorator():
    assert is_final_class(FinalClass) is True
    assert is_final_class(test_final_decorator) is False
