from __future__ import annotations

import dataclasses
import json
import os
import pathlib
import shutil
import stat
import threading
import zipfile
from io import StringIO
from typing import Any, Callable, Dict, List, Optional, Union
from unittest.mock import patch

import pytest

from jsonargparse import ArgumentError, ArgumentParser, Namespace, set_parsing_settings
from jsonargparse._common import parser_context
from jsonargparse._optionals import fsspec_support, url_support
from jsonargparse._paths import _current_path_dir, _parse_url
from jsonargparse.typing import Path, Path_drw, Path_fc, Path_fr, SecretStr, path_type
from jsonargparse_tests.conftest import (
    capture_logs,
    get_parser_help,
    is_posix,
    json_or_yaml_dump,
    json_or_yaml_load,
    patch_parsing_settings,
    responses_activate,
    responses_available,
    skip_if_fsspec_unavailable,
    skip_if_no_pyyaml,
    skip_if_requests_unavailable,
    skip_if_responses_unavailable,
    skip_if_running_as_root,
)

if responses_available:
    import responses
if fsspec_support:
    import fsspec


# stdlib path types tests


def test_pathlib_path(parser, file_r):
    parser.add_argument("--path", type=pathlib.Path)
    cfg = parser.parse_args([f"--path={file_r}"])
    assert isinstance(cfg.path, pathlib.Path)
    assert str(cfg.path) == file_r
    assert json_or_yaml_load(parser.dump(cfg)) == {"path": "file_r"}


def test_os_pathlike(parser, file_r):
    parser.add_argument("--path", type=os.PathLike)
    assert file_r == parser.parse_args([f"--path={file_r}"]).path


def test_os_pathlike_subscripted(parser, file_r):
    parser.add_argument("--path", type=os.PathLike[str])
    assert file_r == parser.parse_args([f"--path={file_r}"]).path


@pytest.mark.parametrize("typehint", [Optional[os.PathLike], Optional[Union[os.PathLike, str]]])
def test_optional_os_pathlike_null(parser, typehint):
    parser.add_argument("--path", type=typehint)
    assert parser.parse_args(["--path=null"]).path is None
    assert parser.parse_string(json_or_yaml_dump({"path": None})).path is None
    assert parser.parse_args(["--path=dir/file"]).path == "dir/file"


def test_os_pathlike_null_is_path(parser):
    parser.add_argument("--path", type=os.PathLike)
    assert parser.parse_args(["--path=null"]).path == "null"


# base path tests


@pytest.fixture(scope="module")
def paths(tmp_path_factory):
    cwd = os.getcwd()
    tmp_path = tmp_path_factory.mktemp("paths_fixture")
    os.chdir(tmp_path)

    try:
        paths = Namespace()
        paths.tmp_path = tmp_path
        paths.file_rw = file_rw = pathlib.Path("file_rw")
        paths.file_r = file_r = pathlib.Path("file_r")
        paths.file_ = file_ = pathlib.Path("file_")
        paths.dir_rwx = dir_rwx = pathlib.Path("dir_rwx")
        paths.dir_rx = dir_rx = pathlib.Path("dir_rx")
        paths.dir_x = dir_x = pathlib.Path("dir_x")
        paths.dir_file_rx = dir_file_rx = dir_x / "file_rx"

        file_r.write_text("file contents")
        file_rw.touch()
        file_.touch()
        dir_rwx.mkdir()
        dir_rx.mkdir()
        dir_x.mkdir()
        dir_file_rx.touch()

        file_rw.chmod(stat.S_IREAD | stat.S_IWRITE)
        file_r.chmod(stat.S_IREAD)
        file_.chmod(0)
        dir_file_rx.chmod(stat.S_IREAD | stat.S_IEXEC)
        dir_rwx.chmod(stat.S_IREAD | stat.S_IWRITE | stat.S_IEXEC)
        dir_rx.chmod(stat.S_IREAD | stat.S_IEXEC)
        dir_x.chmod(stat.S_IEXEC)

        yield paths
    finally:
        dir_x.chmod(stat.S_IREAD | stat.S_IWRITE | stat.S_IEXEC)
        os.chdir(cwd)


def test_path_init(paths):
    path1 = Path(paths.file_rw, "frw")
    path2 = Path(path1)
    assert path1.cwd == path2.cwd
    assert path1.absolute == path2.absolute
    assert path1.relative == path2.relative
    assert path1.is_url == path2.is_url


def test_path_init_failures(paths):
    with pytest.raises(TypeError, match="Expected path to be a string, os.PathLike or a Path object"):
        Path(True)
    with pytest.raises(ValueError, match=r"Expected mode to only include \[fdrwxcusFDRWX\] flags"):
        Path(paths.file_rw, "-")
    with pytest.raises(ValueError, match=r'Too many occurrences \(2\) for flag "r"'):
        Path(paths.file_rw, "frr")


def test_path_cwd(paths):
    path = Path("file_rx", mode="fr", cwd=(paths.tmp_path / paths.dir_x))
    assert path.cwd == Path("file_rx", mode="fr", cwd=path.cwd).cwd


def test_path_empty_mode(paths):
    path = Path("does_not_exist", "")
    assert path.absolute == str(paths.tmp_path / "does_not_exist")


def test_path_pathlike(paths):
    path = Path(paths.file_rw)
    assert isinstance(path, os.PathLike)
    assert os.fspath(path) == str(paths.tmp_path / paths.file_rw)
    assert os.path.dirname(path) == str(paths.tmp_path)


def test_path_equality_operator(paths):
    path1 = Path(paths.file_rw)
    path2 = Path(paths.tmp_path / paths.file_rw)
    assert path1 == path2
    assert Path("123", "fc") != 123


@skip_if_running_as_root
def test_path_file_access_mode(paths):
    Path(paths.file_rw, "frw")
    Path(paths.file_r, "fr")
    Path(paths.file_, "f")
    Path(paths.dir_file_rx, "fr")
    if is_posix:
        with pytest.raises(TypeError, match="File is not executable"):
            Path(paths.file_rw, "fx")
        with pytest.raises(TypeError, match="File is not readable"):
            Path(paths.file_, "fr")
    with pytest.raises(TypeError, match="File is not writable"):
        Path(paths.file_r, "fw")
    with pytest.raises(TypeError, match="File is not writable"):
        Path(paths.dir_file_rx, "fw")
    with pytest.raises(TypeError, match="Path is not a file"):
        Path(paths.dir_rx, "fr")
    with pytest.raises(TypeError, match="File does not exist"):
        Path("file_ne", "fr")


@skip_if_running_as_root
def test_path_dir_access_mode(paths):
    Path(paths.dir_rwx, "drwx")
    Path(paths.dir_rx, "drx")
    Path(paths.dir_x, "dx")
    if is_posix:
        with pytest.raises(TypeError, match="Directory is not writable"):
            Path(paths.dir_rx, "dw")
        with pytest.raises(TypeError, match="Directory is not readable"):
            Path(paths.dir_x, "dr")
    with pytest.raises(TypeError, match="Path is not a directory"):
        Path(paths.file_r, "dr")


def test_path_read_text(paths):
    assert Path(paths.file_r, "fr").read_text() == "file contents"
    assert Path(f"file://{paths.tmp_path}/{paths.file_r}", "fr").read_text() == "file contents"
    assert Path(f"file://{paths.tmp_path}/{paths.file_r}", "ur").read_text() == "file contents"


@skip_if_running_as_root
def test_path_create_mode(paths):
    Path(paths.file_rw, "fcrw")
    Path(paths.tmp_path / "file_c", "fc")
    Path(paths.tmp_path / "not_existing_dir" / "file_c", "fcc")
    Path(paths.dir_rwx, "dcrwx")
    Path(paths.tmp_path / "dir_c", "dc")
    if is_posix:
        with pytest.raises(TypeError, match="File is not creatable since parent directory not writable"):
            Path(paths.dir_rx / "file_c", "fc")
        with pytest.raises(TypeError, match="Directory is not creatable since parent directory not writable"):
            Path(paths.dir_rx / "dir_c", "dc")
        with pytest.raises(TypeError, match="File is not creatable since parent directory not writable"):
            Path(paths.dir_rx / "not_existing_dir" / "file_c", "fcc")
    with pytest.raises(TypeError, match="Directory is not creatable since path already exists"):
        Path(paths.file_rw, "dc")
    with pytest.raises(TypeError, match="File is not creatable since path already exists"):
        Path(paths.dir_rwx, "fc")
    with pytest.raises(TypeError, match="File is not creatable since parent directory does not exist"):
        Path(paths.dir_rwx / "ne" / "file_c", "fc")


@pytest.mark.parametrize(
    ("path_attr", "mode"),
    [
        ("file_rw", "fW"),
        ("file_rw", "fR"),
        ("dir_rwx", "dX"),
        ("file_rw", "F"),
        ("dir_rwx", "D"),
    ],
)
def test_path_complement_modes(paths, path_attr, mode):
    path = getattr(paths, path_attr)
    with pytest.raises(TypeError):
        Path(path, mode)


@pytest.mark.parametrize(
    "mode",
    [
        True,
        "≠",
        "fd",
        pytest.param("du", marks=pytest.mark.skipif(not url_support, reason="requests package is required")),
    ],
)
def test_path_invalid_modes(paths, mode):
    with pytest.raises(ValueError):
        Path(paths.file_rw, mode)


def test_path_class_hidden_methods(paths):
    path = Path(paths.file_rw, "frw")
    assert str(path) == str(paths.file_rw)
    assert path.__repr__().startswith("Path_frw(")


def test_path_tilde_home(paths):
    home_env = "USERPROFILE" if os.name == "nt" else "HOME"
    with patch.dict(os.environ, {home_env: str(paths.tmp_path)}):
        home = Path("~", "dr")
        path = Path(os.path.join("~", paths.file_rw), "frw")
        assert str(home) == "~"
        assert str(path) == os.path.join("~", paths.file_rw)
        assert home.absolute == str(paths.tmp_path)
        assert path.absolute == os.path.join(paths.tmp_path, paths.file_rw)


def test_std_input_path_read_text():
    input_text_to_test = "a text here\n"

    with patch("sys.stdin", StringIO(input_text_to_test)):
        path = Path("-", mode="fr")
        assert path == "-"
        assert path.read_text() == input_text_to_test


def test_std_input_path_open():
    input_text_to_test = "a text here\n"

    with patch("sys.stdin", StringIO(input_text_to_test)):
        path = Path("-", mode="fr")
        assert path == "-"
        with path.open("r") as std_input:
            assert "".join([line for line in std_input]) == input_text_to_test


def test_std_output_path():
    path = Path("-", mode="fw")
    assert path == "-"
    output = StringIO("")
    with patch("sys.stdout", output):
        with path.open("w") as std_output:
            std_output.write("test\n")
    assert output.getvalue() == "test\n"


# url tests


@pytest.mark.parametrize(
    ["url", "scheme", "path"],
    [
        ("https://eg.com:8080/eg", "https://", "eg.com:8080/eg"),
        ("dask::s3://bucket/key", "dask::s3://", "bucket/key"),
        ("filecache::s3://bucket/key", "filecache::s3://", "bucket/key"),
        (
            "zip://*.csv::simplecache::gcs://bucket/file.zip",
            "zip://*.csv::simplecache::gcs://",
            "bucket/file.zip",
        ),
        (
            "simplecache::zip://*.csv::gcs://bucket/file.zip",
            "simplecache::zip://*.csv::gcs://",
            "bucket/file.zip",
        ),
        (
            "zip://existing.txt::file://file1.zip",
            "zip://existing.txt::file://",
            "file1.zip",
        ),
        ("file.txt", None, None),
        ("../../file.txt", None, None),
        ("/tmp/file.txt", None, None),
    ],
)
def test_parse_url(url, scheme, path):
    url_data = _parse_url(url)
    if scheme is None:
        assert url_data is None
    else:
        assert url_data.scheme == scheme
        assert url_data.url_path == path


@skip_if_responses_unavailable
@responses_activate
def test_path_url_200():
    existing = "http://example.com/existing-url"
    existing_body = "url contents"
    responses.add(responses.GET, existing, status=200, body=existing_body)
    responses.add(responses.HEAD, existing, status=200)
    path = Path(existing, mode="ur")
    assert path.read_text() == existing_body


@skip_if_responses_unavailable
@responses_activate
def test_path_url_404():
    nonexisting = "http://example.com/non-existing-url"
    responses.add(responses.HEAD, nonexisting, status=404)
    with pytest.raises(TypeError) as ctx:
        Path(nonexisting, mode="ur")
    ctx.match("404")


# fsspec tests


def create_zip(zip_path, file_path):
    ziph = zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED)
    ziph.write(file_path)
    ziph.close()


@skip_if_fsspec_unavailable
def test_path_fsspec_zipfile(tmp_cwd):
    existing = pathlib.Path("existing.txt")
    existing_body = "existing content"
    existing.write_text(existing_body)
    nonexisting = "non-existing.txt"
    zip1_path = "file1.zip"
    zip2_path = pathlib.Path("file2.zip")
    create_zip(zip1_path, existing)
    create_zip(zip2_path, existing)
    zip2_path.chmod(0)

    path = Path(f"zip://{existing}::file://{zip1_path}", mode="sr")
    assert path.read_text() == existing_body

    with pytest.raises(TypeError) as ctx:
        Path(f"zip://{nonexisting}::file://{zip1_path}", mode="sr")
    ctx.match("does not exist")

    if is_posix:
        with pytest.raises(TypeError) as ctx:
            Path(f"zip://{existing}::file://{zip2_path}", mode="sr")
        ctx.match("exists but no permission to access")


@skip_if_fsspec_unavailable
def test_path_fsspec_memory():
    file_content = "content in memory"
    memfile = "memfile.txt"
    path = Path(f"memory://{memfile}", mode="sw")
    with fsspec.open(path, "w") as f:
        f.write(file_content)
    assert path.read_text() == file_content


def test_path_fsspec_invalid_mode():
    with pytest.raises(ValueError) as ctx:
        Path("memory://file.txt", mode="ds")
    ctx.match('Both modes "d" and "s" not possible')


@skip_if_fsspec_unavailable
def test_path_fsspec_invalid_scheme():
    with pytest.raises(TypeError) as ctx:
        Path("unsupported://file.txt", mode="sr")
    ctx.match("not readable")


# path open tests


def test_path_open_local(tmp_cwd):
    pathlib.Path("file.txt").write_text("content")
    path = Path("file.txt", mode="fr")
    with path.open() as f:
        assert f.read() == "content"


@skip_if_responses_unavailable
@responses_activate
def test_path_open_url():
    url = "http://example.com/file.txt"
    responses.add(responses.GET, url, status=200, body="content")
    responses.add(responses.HEAD, url, status=200)
    path = Path(url, mode="ur")
    with path.open() as f:
        assert f.read() == "content"


@skip_if_fsspec_unavailable
def test_path_open_fsspec():
    path = Path("memory://nested/file.txt", mode="sc")
    with fsspec.open(path, "w") as f:
        f.write("content")
    path = Path("memory://nested/file.txt", mode="sr")
    with path.open() as f:
        assert f.read() == "content"


# path relative path context tests


@skip_if_requests_unavailable
def test_path_relative_path_context_url():
    path1 = Path("http://example.com/nested/path/file1.txt", mode="u")
    with path1.relative_path_context() as dir:
        assert dir == "http://example.com/nested/path"
        path2 = Path("../file2.txt", mode="u")
        assert path2.absolute == "http://example.com/nested/file2.txt"


@skip_if_fsspec_unavailable
def test_relative_path_context_fsspec(tmp_cwd, subtests):
    local_path = tmp_cwd / "file0.txt"
    local_path.write_text("zero")

    mem_path = Path("memory://one/two/file1.txt", mode="sc")
    with fsspec.open(mem_path, "w") as f:
        f.write("one")

    with Path("memory://one/two/three/file1.txt", mode="sc").relative_path_context() as dir1:
        with subtests.test("get current path dir"):
            assert dir1 == "memory://one/two/three"
            assert _current_path_dir.get() == "memory://one/two/three"

        with subtests.test("absolute local path"):
            path0 = Path(local_path, mode="fr")
            assert path0.read_text() == "zero"

        with subtests.test("relative fsspec path"):
            path1 = Path("../file1.txt", mode="fsr")
            assert path1.read_text() == "one"
            assert str(path1) == "../file1.txt"
            assert path1.absolute == "memory://one/two/file1.txt"
            assert path1._url_data is not None

        with subtests.test("nested fsspec dir"):
            with path1.relative_path_context() as dir2:
                assert dir2 == "memory://one/two"
                path2 = Path("four/five/six/../file2.txt", mode="fsc")
                assert path2.absolute == "memory://one/two/four/five/file2.txt"

        with subtests.test("non-fsspec path"):
            path3 = Path("file3.txt", mode="fc")
            assert path3.absolute == str(tmp_cwd / "file3.txt")

    with subtests.test("current path dir unset"):
        assert _current_path_dir.get() is None


# secret types in union tests


Path_fsr = path_type("fsr")


def secrets_config_parser(password_type):
    parser = ArgumentParser(exit_on_error=False)
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--password", type=password_type)
    return parser


@pytest.fixture
def fsspec_secrets_config():
    """A remote config whose password value collides with the name of a sibling remote file."""
    set_parsing_settings(config_read_mode_fsspec_enabled=True)
    with fsspec.open("memory://secrets/item/PASSWORD", "w") as f:
        f.write("sibling file content")
    config_path = "memory://secrets/item/config.yaml"
    with fsspec.open(config_path, "w") as f:
        f.write(json_or_yaml_dump({"password": "PASSWORD"}))
    yield config_path
    set_parsing_settings(config_read_mode_fsspec_enabled=False)


@skip_if_fsspec_unavailable
@patch_parsing_settings
def test_secret_in_union_relative_path_not_resolved_as_remote(fsspec_secrets_config):
    parser = secrets_config_parser(Union[Path_fsr, SecretStr])
    cfg = parser.parse_args([f"--cfg={fsspec_secrets_config}"])
    assert isinstance(cfg.password, SecretStr)
    assert cfg.password.get_secret_value() == "PASSWORD"
    assert cfg.cfg == [fsspec_secrets_config]


@skip_if_fsspec_unavailable
@patch_parsing_settings
def test_secret_in_union_relative_path_skip_logged(fsspec_secrets_config, logger):
    with fsspec.open(fsspec_secrets_config, "w") as f:
        f.write(json_or_yaml_dump({"password": "SECRET_VALUE"}))

    parser = secrets_config_parser(Union[Path_fsr, SecretStr])
    parser.logger = logger
    with capture_logs(logger) as logs:
        cfg = parser.parse_args([f"--cfg={fsspec_secrets_config}"])

    assert isinstance(cfg.password, SecretStr)
    skip_logs = [x for x in logs.getvalue().split("\n") if "not resolved against remote parent" in x]
    assert len(skip_logs) == 1
    assert "Relative path not resolved against remote parent 'memory://secrets/item'" in skip_logs[0]
    assert "SECRET_VALUE" not in skip_logs[0]


@skip_if_fsspec_unavailable
@patch_parsing_settings
def test_no_secret_in_union_relative_path_skip_not_logged(fsspec_secrets_config, logger):
    parser = secrets_config_parser(Union[Path_fsr, str])
    parser.logger = logger
    with capture_logs(logger) as logs:
        parser.parse_args([f"--cfg={fsspec_secrets_config}"])
    assert "not resolved against remote parent" not in logs.getvalue()


@skip_if_fsspec_unavailable
@patch_parsing_settings
def test_secret_in_union_absolute_remote_path_resolved(fsspec_secrets_config):
    with fsspec.open(fsspec_secrets_config, "w") as f:
        f.write(json_or_yaml_dump({"password": "memory://secrets/item/PASSWORD"}))

    parser = secrets_config_parser(Union[Path_fsr, SecretStr])
    cfg = parser.parse_args([f"--cfg={fsspec_secrets_config}"])
    assert isinstance(cfg.password, Path_fsr)
    assert cfg.password.read_text() == "sibling file content"


@skip_if_fsspec_unavailable
@patch_parsing_settings
def test_secret_in_union_local_relative_path_unaffected(fsspec_secrets_config, tmp_cwd):
    (tmp_cwd / "PASSWORD").write_text("local file content")

    parser = secrets_config_parser(Union[Path_fsr, SecretStr])
    cfg = parser.parse_args([f"--cfg={fsspec_secrets_config}"])
    assert isinstance(cfg.password, Path_fsr)
    assert cfg.password.read_text() == "local file content"


@skip_if_fsspec_unavailable
@patch_parsing_settings
def test_no_secret_in_union_relative_path_resolved_as_remote(fsspec_secrets_config):
    parser = secrets_config_parser(Union[Path_fsr, str])
    cfg = parser.parse_args([f"--cfg={fsspec_secrets_config}"])
    assert isinstance(cfg.password, Path_fsr)
    assert cfg.password.absolute == "memory://secrets/item/PASSWORD"


@skip_if_fsspec_unavailable
@patch_parsing_settings
def test_secret_in_nested_union_relative_path_not_resolved_as_remote(fsspec_secrets_config):
    with fsspec.open(fsspec_secrets_config, "w") as f:
        f.write(json_or_yaml_dump({"password": ["PASSWORD"]}))

    parser = secrets_config_parser(List[Union[Path_fsr, SecretStr]])
    cfg = parser.parse_args([f"--cfg={fsspec_secrets_config}"])
    assert isinstance(cfg.password[0], SecretStr)
    assert cfg.password[0].get_secret_value() == "PASSWORD"


@skip_if_responses_unavailable
@responses_activate
@patch_parsing_settings
def test_secret_in_union_relative_url_not_resolved_as_remote():
    set_parsing_settings(config_read_mode_urls_enabled=True)
    config_url = "http://example.com/item/config.yaml"
    body = json_or_yaml_dump({"password": "PASSWORD"})
    responses.add(responses.GET, config_url, status=200, body=body)
    responses.add(responses.HEAD, config_url, status=200)
    responses.add(responses.HEAD, "http://example.com/item/PASSWORD", status=200)

    parser = secrets_config_parser(Union[path_type("fur"), SecretStr])
    cfg = parser.parse_args([f"--cfg={config_url}"])
    assert isinstance(cfg.password, SecretStr)
    assert cfg.password.get_secret_value() == "PASSWORD"


# relative path context and working directory tests


@pytest.mark.skipif(not is_posix, reason="symlinks not supported")
def test_relative_path_context_keeps_symlinked_dir(tmp_cwd):
    real_dir = tmp_cwd / "real"
    real_dir.mkdir()
    (real_dir / "file.txt").touch()
    link_dir = tmp_cwd / "link"
    link_dir.symlink_to(real_dir)

    with Path_drw(link_dir).relative_path_context():
        path = Path_fr("file.txt")

    assert path.cwd == str(link_dir)
    assert path.absolute == str(link_dir / "file.txt")


@pytest.mark.skipif(not is_posix, reason="the working directory can't be removed in windows")
def test_relative_path_context_cwd_removed(tmp_cwd):
    removed_dir = tmp_cwd / "removed"
    removed_dir.mkdir()
    other_dir = tmp_cwd / "other"
    other_dir.mkdir()
    (other_dir / "file.txt").touch()
    other_path = Path_drw(other_dir)

    os.chdir(removed_dir)
    try:
        with other_path.relative_path_context():
            shutil.rmtree(removed_dir)
            path = Path_fr("file.txt")
    finally:
        os.chdir(tmp_cwd)

    assert path.absolute == str(other_dir / "file.txt")


def test_relative_path_context_threads(tmp_cwd):
    subdirs = []
    for name in ["one", "two"]:
        subdir = tmp_cwd / name
        subdir.mkdir()
        (subdir / "file.txt").touch()
        subdirs.append(subdir)

    barrier = threading.Barrier(len(subdirs))
    resolved = {}

    def resolve(subdir):
        with Path_drw(subdir).relative_path_context():
            barrier.wait(timeout=10)
            resolved[subdir.name] = Path_fr("file.txt").absolute

    threads = [threading.Thread(target=resolve, args=(s,)) for s in subdirs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert resolved == {s.name: str(s / "file.txt") for s in subdirs}


@skip_if_fsspec_unavailable
@patch_parsing_settings
def test_relative_path_context_local_dir_kept_inside_remote(tmp_cwd):
    """A path not resolved against the remote parent uses the closest local directory."""
    set_parsing_settings(config_read_mode_fsspec_enabled=True)
    subdir = tmp_cwd / "sub"
    subdir.mkdir()
    (subdir / "file.txt").touch()
    with fsspec.open("memory://outer/inner/config.yaml", "w") as f:
        f.write("data")

    with Path_drw(subdir).relative_path_context():
        with Path("memory://outer/inner/config.yaml", mode="fsr").relative_path_context():
            path = Path_fr("file.txt")

    assert path.cwd == str(subdir)
    assert path.absolute == str(subdir / "file.txt")


# path types tests


def test_path_fr(file_r):
    path = Path_fr(file_r)
    assert path == file_r
    assert path.absolute == os.path.realpath(file_r)
    with pytest.raises(TypeError, match="File does not exist"):
        Path_fr("does_not_exist")


def test_path_fc_with_kwargs(tmpdir):
    path = Path_fc("some-file.txt", cwd=tmpdir)
    assert path.absolute == os.path.join(tmpdir, "some-file.txt")


def test_path_fr_already_registered():
    assert Path_fr is path_type("fr")


def test_paths_config_relative_absolute(parser, tmp_cwd):
    parser.add_argument("--cfg", action="config")
    parser.add_argument("--file", type=Path_fr)
    parser.add_argument("--dir", type=Path_drw)

    (tmp_cwd / "example").mkdir()
    rel_yaml_file = pathlib.Path("..", "example", "example.yaml")
    abs_yaml_file = (tmp_cwd / "example" / rel_yaml_file).resolve()
    abs_yaml_file.write_text(json_or_yaml_dump({"file": str(rel_yaml_file), "dir": str(tmp_cwd)}))

    cfg = parser.parse_args([f"--cfg={abs_yaml_file}"])
    assert os.path.realpath(tmp_cwd) == os.path.realpath(cfg.dir)
    assert str(rel_yaml_file) == str(cfg.file)
    assert str(abs_yaml_file) == os.path.realpath(cfg.file)

    cfg = parser.parse_args([f"--file={abs_yaml_file}", f"--dir={tmp_cwd}"])
    assert str(abs_yaml_file) == os.path.realpath(cfg.file)
    assert str(tmp_cwd) == os.path.realpath(cfg.dir)

    with pytest.raises(ArgumentError, match="Not of type Path_drw: Path is not a directory"):
        parser.parse_args([f"--dir={abs_yaml_file}"])
    with pytest.raises(ArgumentError, match="Not of type Path_fr: Path is not a file"):
        parser.parse_args([f"--file={tmp_cwd}"])


def test_path_fc_nargs_plus(parser, tmp_cwd):
    parser.add_argument("--files", nargs="+", type=Path_fc)
    (tmp_cwd / "subdir").mkdir()
    cfg = parser.parse_args(["--files", "file1", "subdir/file2"])
    assert isinstance(cfg.files, list)
    assert len(cfg.files) == 2
    assert str(tmp_cwd / "subdir" / "file2") == os.path.realpath(cfg.files[1])


def test_list_path_fc(parser, tmp_cwd):
    parser.add_argument("--paths", type=List[Path_fc])
    cfg = parser.parse_args(['--paths=["file1", "file2"]'])
    assert cfg.paths == ["file1", "file2"]
    assert isinstance(cfg.paths[0], Path_fc)
    assert isinstance(cfg.paths[1], Path_fc)


def test_optional_path_fr(parser, file_r):
    parser.add_argument("--path", type=Optional[Path_fr])
    assert parser.parse_args(["--path=null"]).path is None
    cfg = parser.parse_args([f"--path={file_r}"])
    assert file_r == cfg.path
    assert isinstance(cfg.path, Path_fr)
    with pytest.raises(ArgumentError, match="Path_fr: Not of type Path_fr: File does not exist"):
        parser.parse_args(["--path=not_exist"])


def test_register_path_dcc_default_path(parser, tmp_cwd):
    path_dcc = path_type("dcc")
    parser.add_argument("--path", type=path_dcc, default=path_dcc("test"))
    cfg = parser.parse_args([])
    assert json_or_yaml_load(parser.dump(cfg)) == {"path": "test"}
    help_str = get_parser_help(parser)
    assert "(type: Path_dcc, default: test)" in help_str


def test_path_dump(parser, tmp_cwd):
    parser.add_argument("--path", type=Path_fc)
    cfg = parser.parse_string(json_or_yaml_dump({"path": "path"}))
    assert json_or_yaml_load(parser.dump(cfg)) == {"path": "path"}


def test_path_dump_preserve_relative_round_trip(parser, tmp_cwd):
    subdir = tmp_cwd / "sub"
    subdir.mkdir()
    (subdir / "file.txt").touch()
    (subdir / "config.yaml").write_text(json_or_yaml_dump({"path": "file.txt"}))

    parser.add_argument("--cfg", action="config")
    parser.add_argument("--path", type=Path_fr)
    cfg = parser.parse_args([f"--cfg={subdir / 'config.yaml'}"])
    assert cfg.path.relative == "file.txt"

    with parser_context(path_dump_preserve_relative=True):
        dump = json_or_yaml_load(parser.dump(cfg))
    assert dump["path"] == {"relative": "file.txt", "cwd": str(subdir)}

    assert parser.parse_object(dump).path.absolute == str(subdir / "file.txt")


def test_path_dump_preserve_relative_load_cwd_removed(tmp_cwd):
    removed_dir = tmp_cwd / "removed"
    serialized = {"relative": "out.txt", "cwd": str(removed_dir)}

    path = path_type("fcc")(serialized)
    assert path.relative == "out.txt"
    assert path.cwd == str(removed_dir)
    assert path.absolute == str(removed_dir / "out.txt")


@skip_if_fsspec_unavailable
def test_path_dump_preserve_relative_load_fsspec_cwd():
    with fsspec.open("memory://preserve/relative/file.txt", "w") as f:
        f.write("content")

    path = path_type("fsr")({"relative": "file.txt", "cwd": "memory://preserve/relative"})
    assert path.relative == "file.txt"
    assert path.absolute == "memory://preserve/relative/file.txt"
    assert path.read_text() == "content"


def test_paths_dump(parser, tmp_cwd):
    parser.add_argument("--paths", nargs="+", type=Path_fc)
    cfg = parser.parse_args(["--paths", "path1", "path2"])
    assert json_or_yaml_load(parser.dump(cfg)) == {"paths": ["path1", "path2"]}


def test_path_fr_default_stdin(parser):
    parser.add_argument("--path", type=Path_fr, default="-")

    defaults = parser.get_defaults()
    assert defaults.path == Path_fr("-")

    defaults = parser.parse_args([])
    assert defaults.path == Path_fr("-")


# sub_configs tests


def test_sub_configs_dict(parser, tmp_cwd):
    data = {"a": 1, "b": 2, "c": [3, 4]}
    pathlib.Path("data.yaml").write_text(json.dumps(data))

    parser.add_argument("--data", type=Dict[str, Any], sub_configs=True)
    cfg = parser.parse_args(["--data=data.yaml"])
    path_value = cfg["data"].pop("__path__")
    assert str(path_value) == "data.yaml"
    assert data == cfg["data"]
    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--data=does-not-exist.yaml"])
    ctx.match("Expected a path but does-not-exist.yaml is either not accessible or invalid")


def test_sub_configs_subclass(parser, tmp_cwd):
    obj = {"class_path": f"{__name__}.Base"}
    pathlib.Path("obj.yaml").write_text(json.dumps(obj))

    parser.add_argument("--cls", type=Base, sub_configs=True)
    cfg = parser.parse_args(["--cls=obj.yaml"])
    init = parser.instantiate(cfg)
    assert isinstance(init["cls"], Base)


# sub_configs for items in a list of subclasses tests


class ItemBase:
    def __init__(self, x: int = 1):
        self.x = x


class ItemSub(ItemBase):
    def __init__(self, y: str = "-", **kwargs):
        super().__init__(**kwargs)
        self.y = y


class ItemNested(ItemBase):
    def __init__(self, sub: Optional[ItemBase] = None, **kwargs):
        super().__init__(**kwargs)
        self.sub = sub


class ItemPath(ItemBase):
    def __init__(self, file: Optional[Path_fr] = None, **kwargs):
        super().__init__(**kwargs)
        self.file = file


class ItemsMain:
    def __init__(self, objects: List[ItemBase] = []):
        self.objects = objects


class ItemsDictMain:
    def __init__(self, objects: Optional[Dict[str, ItemBase]] = None):
        self.objects = objects  # pragma: no cover


item1_spec = {"class_path": f"{__name__}.ItemSub", "init_args": {"x": 2, "y": "a"}}
item2_spec = {"class_path": f"{__name__}.ItemBase", "init_args": {"x": 3}}


@pytest.fixture
def item_subconfigs(tmp_cwd):
    pathlib.Path("item1.yaml").write_text(json_or_yaml_dump(item1_spec))
    pathlib.Path("item2.yaml").write_text(json_or_yaml_dump(item2_spec))
    return tmp_cwd


def assert_items(items):
    assert len(items) == 2
    assert items[0].class_path == f"{__name__}.ItemSub"
    assert items[0].init_args == Namespace(x=2, y="a")
    assert items[1].class_path == f"{__name__}.ItemBase"
    assert items[1].init_args == Namespace(x=3)
    assert [str(item["__path__"]) for item in items] == ["item1.yaml", "item2.yaml"]


def test_sub_configs_list_subclass_in_config(parser, item_subconfigs):
    pathlib.Path("config.yaml").write_text(json_or_yaml_dump({"objects": ["item1.yaml", "item2.yaml"]}))

    parser.add_argument("--cfg", action="config")
    parser.add_argument("--objects", type=List[ItemBase], sub_configs=True)

    cfg = parser.parse_args(["--cfg=config.yaml"])
    assert_items(cfg.objects)
    init = parser.instantiate(cfg)
    assert isinstance(init.objects[0], ItemSub)
    assert isinstance(init.objects[1], ItemBase)
    assert (init.objects[0].x, init.objects[0].y) == (2, "a")
    assert init.objects[1].x == 3


def test_sub_configs_list_subclass_command_line(parser, item_subconfigs):
    parser.add_argument("--objects", type=List[ItemBase], sub_configs=True)

    cfg = parser.parse_args(['--objects=["item1.yaml", "item2.yaml"]'])
    assert_items(cfg.objects)


def test_sub_configs_list_subclass_append(parser, item_subconfigs):
    parser.add_argument("--objects", type=List[ItemBase], sub_configs=True)

    cfg = parser.parse_args(["--objects+=item1.yaml", "--objects+=item2.yaml"])
    assert_items(cfg.objects)


def test_sub_configs_list_subclass_mixed_with_specs(parser, item_subconfigs):
    parser.add_argument("--objects", type=List[ItemBase], sub_configs=True)

    cfg = parser.parse_args([f'--objects=["item1.yaml", {json.dumps(item2_spec)}]'])
    assert len(cfg.objects) == 2
    assert str(cfg.objects[0]["__path__"]) == "item1.yaml"
    assert "__path__" not in cfg.objects[1]
    assert cfg.objects[1].init_args == Namespace(x=3)


def test_sub_configs_list_subclass_from_signature(parser, item_subconfigs):
    parser.add_class_arguments(ItemsMain, "main", sub_configs=True)

    cfg = parser.parse_args(['--main.objects=["item1.yaml", "item2.yaml"]'])
    assert_items(cfg.main.objects)


def test_sub_configs_list_subclass_paths_relative_to_subconfig(parser, tmp_cwd):
    subdir = tmp_cwd / "subdir"
    subdir.mkdir()
    (subdir / "data.txt").touch()
    item = {"class_path": f"{__name__}.ItemPath", "init_args": {"file": "data.txt"}}
    (subdir / "item.yaml").write_text(json_or_yaml_dump(item))

    parser.add_argument("--objects", type=List[ItemBase], sub_configs=True)

    cfg = parser.parse_args(['--objects=["subdir/item.yaml"]'])
    assert str(cfg.objects[0]["__path__"]) == "subdir/item.yaml"
    assert str(cfg.objects[0].init_args.file) == "data.txt"
    init = parser.instantiate(cfg)
    assert init.objects[0].file.absolute == str(subdir / "data.txt")


def test_sub_configs_list_subclass_nested_subconfig(parser, tmp_cwd):
    subdir = tmp_cwd / "subdir"
    subdir.mkdir()
    outer = {"class_path": f"{__name__}.ItemNested", "init_args": {"sub": "inner.yaml"}}
    inner = {"class_path": f"{__name__}.ItemSub", "init_args": {"y": "n"}}
    (subdir / "outer.yaml").write_text(json_or_yaml_dump(outer))
    (subdir / "inner.yaml").write_text(json_or_yaml_dump(inner))

    parser.add_class_arguments(ItemsMain, "main", sub_configs=True)

    cfg = parser.parse_args(['--main.objects=["subdir/outer.yaml"]'])
    assert str(cfg.main.objects[0]["__path__"]) == "subdir/outer.yaml"
    assert cfg.main.objects[0].class_path == f"{__name__}.ItemNested"
    assert cfg.main.objects[0].init_args.sub.class_path == f"{__name__}.ItemSub"
    assert cfg.main.objects[0].init_args.sub.init_args.y == "n"
    init = parser.instantiate(cfg)
    assert isinstance(init.main.objects[0].sub, ItemSub)


def test_sub_configs_add_argument_nested_subconfig(parser, tmp_cwd):
    subdir = tmp_cwd / "subdir"
    subdir.mkdir()
    outer = {"class_path": f"{__name__}.ItemNested", "init_args": {"sub": "inner.yaml"}}
    inner = {"class_path": f"{__name__}.ItemSub", "init_args": {"y": "n"}}
    (subdir / "outer.yaml").write_text(json_or_yaml_dump(outer))
    (subdir / "inner.yaml").write_text(json_or_yaml_dump(inner))

    parser.add_argument("--object", type=ItemBase, sub_configs=True)
    parser.add_argument("--objects", type=List[ItemBase], sub_configs=True)

    cfg = parser.parse_args(["--object=subdir/outer.yaml", '--objects=["subdir/outer.yaml"]'])
    for obj in [cfg.object, cfg.objects[0]]:
        assert obj.init_args.sub.class_path == f"{__name__}.ItemSub"
        assert obj.init_args.sub.init_args.y == "n"
    init = parser.instantiate(cfg)
    assert isinstance(init.object.sub, ItemSub)
    assert isinstance(init.objects[0].sub, ItemSub)


def test_sub_configs_list_subclass_loop_detected(parser, tmp_cwd):
    pathlib.Path("objects.yaml").write_text(json_or_yaml_dump(["objects.yaml"]))

    parser.add_argument("--objects", type=List[ItemBase], sub_configs=True)

    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--objects=objects.yaml"])
    ctx.match("Config file loop detected")


def test_sub_configs_dict_subclass_values(parser, item_subconfigs):
    parser.add_argument("--objects", type=Dict[str, ItemBase], sub_configs=True)

    cfg = parser.parse_args(['--objects={"a": "item1.yaml", "b": "item2.yaml"}'])
    assert_items([cfg.objects["a"], cfg.objects["b"]])


def test_sub_configs_dict_subclass_values_from_signature(parser, item_subconfigs):
    parser.add_class_arguments(ItemsDictMain, "main", sub_configs=True)

    cfg = parser.parse_args(['--main.objects={"a": "item1.yaml", "b": "item2.yaml"}'])
    assert_items([cfg.main.objects["a"], cfg.main.objects["b"]])


# sub_configs for dataclass-like types, i.e. subclasses disabled


@dataclasses.dataclass
class ItemData:
    x: int = 1
    y: str = "-"


class ItemDataMain:
    def __init__(
        self,
        single: Optional[ItemData] = None,
        objects: Optional[List[ItemData]] = None,
        mapping: Optional[Dict[str, ItemData]] = None,
    ):
        self.single = single  # pragma: no cover


@pytest.fixture
def data_subconfig(tmp_cwd):
    pathlib.Path("data.yaml").write_text(json_or_yaml_dump({"x": 2, "y": "a"}))
    return tmp_cwd


def assert_data_item(item):
    assert item == Namespace(x=2, y="a", __path__=item["__path__"])
    assert str(item["__path__"]) == "data.yaml"


def test_sub_configs_optional_dataclass(parser, data_subconfig):
    parser.add_argument("--data", type=Optional[ItemData], sub_configs=True)

    cfg = parser.parse_args(["--data=data.yaml"])
    assert_data_item(cfg.data)


def test_sub_configs_optional_dataclass_from_signature(parser, data_subconfig):
    parser.add_class_arguments(ItemDataMain, "main", sub_configs=True)

    cfg = parser.parse_args(["--main.single=data.yaml"])
    assert_data_item(cfg.main.single)
    init = parser.instantiate(cfg)
    assert init.main.single == ItemData(x=2, y="a")


def test_sub_configs_list_dataclass_from_signature(parser, data_subconfig):
    parser.add_class_arguments(ItemDataMain, "main", sub_configs=True)

    cfg = parser.parse_args(['--main.objects=["data.yaml"]'])
    assert_data_item(cfg.main.objects[0])


def test_sub_configs_dict_dataclass_from_signature(parser, data_subconfig):
    parser.add_class_arguments(ItemDataMain, "main", sub_configs=True)

    cfg = parser.parse_args(['--main.mapping={"a": "data.yaml"}'])
    assert_data_item(cfg.main.mapping["a"])


def test_sub_configs_optional_dataclass_save_multifile(parser, data_subconfig):
    main = {"main": {"single": "data.yaml"}}
    pathlib.Path("config.yaml").write_text(json_or_yaml_dump(main))
    out_dir = data_subconfig / "out"
    out_dir.mkdir()

    parser.add_argument("--cfg", action="config")
    parser.add_class_arguments(ItemDataMain, "main", sub_configs=True)

    cfg = parser.parse_args(["--cfg=config.yaml"])
    parser.save(cfg, out_dir / "config.yaml", multifile=True)

    assert json_or_yaml_load((out_dir / "config.yaml").read_text())["main"] == main["main"]
    assert json_or_yaml_load((out_dir / "data.yaml").read_text()) == {"x": 2, "y": "a"}


def test_sub_configs_optional_dataclass_path_not_exist(parser, data_subconfig):
    parser.add_class_arguments(ItemDataMain, "main", sub_configs=True)

    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--main.single=does-not-exist.yaml"])
    ctx.match("Unexpected import path format: does-not-exist.yaml")


def test_sub_configs_list_subclass_path_not_exist(parser, item_subconfigs):
    parser.add_argument("--objects", type=List[ItemBase], sub_configs=True)

    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(['--objects=["does-not-exist.yaml"]'])
    ctx.match("Unexpected import path format: does-not-exist.yaml")


def test_sub_configs_list_subclass_invalid_class_path(parser, tmp_cwd):
    pathlib.Path("item.yaml").write_text('{"class_path": "not.a.class"}')

    parser.add_argument("--objects", type=List[ItemBase], sub_configs=True)

    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(['--objects=["item.yaml"]'])
    ctx.match("Problem with given class_path 'not.a.class'")


def test_sub_configs_list_subclass_unparsable_content(parser, tmp_cwd):
    pathlib.Path("item.yaml").write_text("class_path: [not: valid")

    parser.add_argument("--objects", type=List[ItemBase], sub_configs=True)

    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(['--objects=["item.yaml"]'])
    ctx.match("Invalid content in sub-config file item.yaml")


def test_sub_configs_list_callable_return_subclass(parser, item_subconfigs):
    parser.add_argument("--objects", type=List[Callable[[], ItemBase]], sub_configs=True)

    cfg = parser.parse_args(['--objects=["item1.yaml", "item2.yaml"]'])
    assert_items(cfg.objects)


def test_sub_configs_list_subclass_save_multifile(parser, item_subconfigs):
    main = {"objects": ["item1.yaml", "item2.yaml"]}
    pathlib.Path("config.yaml").write_text(json_or_yaml_dump(main))
    out_dir = item_subconfigs / "out"
    out_dir.mkdir()

    parser.add_argument("--cfg", action="config")
    parser.add_argument("--objects", type=List[ItemBase], sub_configs=True)

    cfg = parser.parse_args(["--cfg=config.yaml"])
    parser.save(cfg, out_dir / "config.yaml", multifile=True)

    assert json_or_yaml_load((out_dir / "config.yaml").read_text()) == main
    assert json_or_yaml_load((out_dir / "item1.yaml").read_text()) == item1_spec
    assert json_or_yaml_load((out_dir / "item2.yaml").read_text()) == item2_spec


def test_sub_configs_list_path_fr(parser, tmp_cwd, mock_stdin, subtests):
    tmpdir = tmp_cwd / "subdir"
    tmpdir.mkdir()
    (tmpdir / "file1").touch()
    (tmpdir / "file2").touch()
    (tmpdir / "file3").touch()
    (tmpdir / "file4").touch()
    (tmpdir / "file5").touch()
    list_file1 = tmpdir / "files1.lst"
    list_file2 = tmpdir / "files2.lst"
    list_file3 = tmpdir / "files3.lst"
    list_file4 = tmpdir / "files4.lst"
    list_file1.write_text("file1\nfile2\nfile3\nfile4\n")
    list_file2.write_text("file5\n")
    list_file3.touch()
    list_file4.write_text("file1\nfile2\nfile6\n")

    parser.add_argument(
        "--list",
        type=List[Path_fr],
        sub_configs=True,
    )
    parser.add_argument(
        "--lists",
        nargs="+",
        type=List[Path_fr],
        sub_configs=True,
    )

    with subtests.test("paths list from file"):
        cfg = parser.parse_args([f"--list={list_file1}"])
        assert all(isinstance(x, Path_fr) for x in cfg.list)
        assert [str(x) for x in cfg.list] == ["file1", "file2", "file3", "file4"]

    with subtests.test("paths list from stdin"):
        with mock_stdin("file1\nfile2\n"):
            with Path_drw("subdir").relative_path_context():
                cfg = parser.parse_args(["--list", "-"])
        assert all(isinstance(x, Path_fr) for x in cfg.list)
        assert [str(x) for x in cfg.list] == ["file1", "file2"]

    with subtests.test("paths list from stdin path not exist"):
        with mock_stdin("file1\nfile2\n"):
            with pytest.raises(ArgumentError) as ctx:
                parser.parse_args(["--list", "-"])
            ctx.match("File does not exist")

    with subtests.test("paths list nargs='+' single"):
        cfg = parser.parse_args(["--lists", str(list_file1)])
        assert len(cfg.lists) == 1
        assert [str(x) for x in cfg.lists[0]] == ["file1", "file2", "file3", "file4"]
        assert all(isinstance(x, Path_fr) for x in cfg.lists[0])

    with subtests.test("paths list nargs='+' multiple"):
        cfg = parser.parse_args(["--lists", str(list_file1), str(list_file2)])
        assert len(cfg.lists) == 2
        assert [str(x) for x in cfg.lists[0]] == ["file1", "file2", "file3", "file4"]
        assert [str(x) for x in cfg.lists[1]] == ["file5"]

    with subtests.test("paths list nargs='+' empty"):
        cfg = parser.parse_args(["--lists", str(list_file3)])
        assert cfg.lists == [[]]

    with subtests.test("paths list nargs='+' path not exist"):
        arg = str(list_file4)
        with pytest.raises(ArgumentError, match=r'(?s)"lists" element 1:.*Not of type Path_fr: File does not exist'):
            parser.parse_args(["--lists", arg])

    with subtests.test("paths list nargs='+' list not exist"):
        with pytest.raises(ArgumentError) as ctx:
            parser.parse_args(["--lists", "no-such-file"])
        ctx.match("Expected a path but no-such-file is either not accessible or invalid")


def test_sub_configs_list_path_fr_relative_to_list_file(parser, tmp_cwd, subtests):
    subdir = tmp_cwd / "subdir"
    subdir.mkdir()
    (subdir / "file1").touch()
    (subdir / "file2").write_text("file1\n")  # an existing path, which must not be read as a list
    (subdir / "files.lst").write_text("file1\nfile2\n")
    (subdir / "single.lst").write_text("file2\n")
    (subdir / "missing.lst").write_text("file1\nfile3\n")
    pathlib.Path("config.yaml").write_text(json_or_yaml_dump({"list": "subdir/files.lst"}))
    pathlib.Path("config_missing.yaml").write_text(json_or_yaml_dump({"list": "subdir/missing.lst"}))

    parser.add_argument("--cfg", action="config")
    parser.add_argument("--list", type=List[Path_fr], sub_configs=True)

    def resolved(paths):
        return [pathlib.Path(os.fspath(p)).resolve() for p in paths]

    with subtests.test("list file from command line"):
        cfg = parser.parse_args(["--list=subdir/files.lst"])
        assert resolved(cfg.list) == resolved([subdir / "file1", subdir / "file2"])

    with subtests.test("list file from config file"):
        cfg = parser.parse_args(["--cfg=config.yaml"])
        assert resolved(cfg.list) == resolved([subdir / "file1", subdir / "file2"])

    with subtests.test("list file with a single path"):
        cfg = parser.parse_args(["--list=subdir/single.lst"])
        assert resolved(cfg.list) == resolved([subdir / "file2"])

    list_source = "Source: list of paths file subdir/missing.lst:2\n    2 | file3"

    with subtests.test("path not exist from command line"):
        with pytest.raises(ArgumentError) as ctx:
            parser.parse_args(["--list=subdir/missing.lst"])
        ctx.match("File does not exist")
        assert list_source in str(ctx.value)

    with subtests.test("path not exist from config file"):
        with pytest.raises(ArgumentError) as ctx:
            parser.parse_args(["--cfg=config_missing.yaml"])
        ctx.match("File does not exist")
        assert list_source in str(ctx.value)


@skip_if_no_pyyaml
def test_sub_configs_list_path_fr_yaml_list_path_not_exist(parser, tmp_cwd):
    subdir = tmp_cwd / "subdir"
    subdir.mkdir()
    (subdir / "file1").touch()
    (subdir / "missing.yaml").write_text("- file1\n- file3\n")
    parser.add_argument("--list", type=List[Path_fr], sub_configs=True)
    parser.add_argument("--optional", type=Optional[List[Path_fr]], sub_configs=True)

    for arg in ["--list", "--optional"]:
        with pytest.raises(ArgumentError) as ctx:
            parser.parse_args([f"{arg}=subdir/missing.yaml"])
        ctx.match("File does not exist")
        assert "Source: config file subdir/missing.yaml:2\n    2 | - file3" in str(ctx.value)


@pytest.mark.parametrize("validate_defaults", [False, True])
@patch_parsing_settings
def test_sub_configs_list_path_fr_default_stdin(parser, tmp_cwd, validate_defaults, mock_stdin, subtests):
    set_parsing_settings(validate_defaults=validate_defaults)
    (tmp_cwd / "file1").touch()
    (tmp_cwd / "file2").touch()

    parser.add_argument(
        "--list",
        type=List[Path_fr],
        sub_configs=True,
        default="-",
    )

    with subtests.test("defaults"):
        defaults = parser.get_defaults()
        assert defaults.list == "-"

    with subtests.test("without args"):
        with mock_stdin("file1\nfile2\n"):
            cfg = parser.parse_args([])
        assert all(isinstance(x, Path_fr) for x in cfg.list)
        assert [str(x) for x in cfg.list] == ["file1", "file2"]

    with subtests.test("stdin arg"):
        with mock_stdin("file1\nfile2\n"):
            cfg = parser.parse_args(["--list=-"])
        assert all(isinstance(x, Path_fr) for x in cfg.list)
        assert [str(x) for x in cfg.list] == ["file1", "file2"]

    with subtests.test("help"):
        help_str = get_parser_help(parser)
        assert "'[\"PATH1\",...]' | LIST_OF_PATHS_FILE | -" in help_str


class ClassListPath:
    def __init__(self, files: list[Path_fr]):
        self.files = files  # pragma: no cover


def test_add_class_list_path(parser, tmp_cwd):
    (tmp_cwd / "file1").touch()
    (tmp_cwd / "file2").touch()
    list_file1 = tmp_cwd / "files.lst"
    list_file1.write_text("file1\nfile2\n")

    parser.add_class_arguments(ClassListPath, "cls", sub_configs=True)

    cfg = parser.parse_args([f"--cls.files={list_file1}"])
    assert all(isinstance(x, Path_fr) for x in cfg.cls.files)
    assert [str(x) for x in cfg.cls.files] == ["file1", "file2"]

    help_str = get_parser_help(parser)
    assert "'[\"PATH1\",...]' | LIST_OF_PATHS_FILE | -" in help_str


class ClassOptionalListPath:
    def __init__(self, files: Optional[list[Path_fr]] = None):
        self.files = files  # pragma: no cover


def test_add_class_optional_list_path(parser, tmp_cwd):
    subdir = tmp_cwd / "subdir"
    subdir.mkdir()
    (subdir / "file1").touch()
    (subdir / "files.lst").write_text("file1\n")
    (subdir / "missing.lst").write_text("file1\nfile2\n")
    (subdir / "null").touch()
    (subdir / "null.lst").write_text("null\n")  # loads as None, but is a path

    parser.add_class_arguments(ClassOptionalListPath, "cls", sub_configs=True)

    cfg = parser.parse_args(["--cls.files=subdir/files.lst"])
    assert [pathlib.Path(os.fspath(p)).resolve() for p in cfg.cls.files] == [(subdir / "file1").resolve()]
    assert cfg.cls.files[0].relative == "file1"
    assert parser.parse_args(["--cls.files=null"]).cls.files is None
    cfg = parser.parse_args(["--cls.files=subdir/null.lst"])
    assert [pathlib.Path(os.fspath(p)).resolve() for p in cfg.cls.files] == [(subdir / "null").resolve()]

    with pytest.raises(ArgumentError) as ctx:
        parser.parse_args(["--cls.files=subdir/missing.lst"])
    ctx.match("File does not exist")
    assert "Source: list of paths file subdir/missing.lst:2\n    2 | file2" in str(ctx.value)

    help_str = get_parser_help(parser)
    assert "'[\"PATH1\",...]' | LIST_OF_PATHS_FILE | - | null" in help_str


class DataOptionalPath:
    def __init__(self, path: Optional[os.PathLike] = None):
        pass  # pragma: no cover


def test_sub_configs_optional_pathlike_subclass_parameter(parser, tmp_cwd):
    data_path = pathlib.Path("data.json")
    data_path.write_text('{"a": 1}')

    parser.add_argument("--data", type=DataOptionalPath, sub_configs=True)

    cfg = parser.parse_args([f"--data={__name__}.DataOptionalPath", f"--data.path={data_path}"])
    assert cfg.data.class_path == f"{__name__}.DataOptionalPath"
    assert cfg.data.init_args == Namespace(path=str(data_path))


class Base:
    pass


class DataUnionPath:
    def __init__(self, path: Union[Base, os.PathLike, str] = ""):
        pass  # pragma: no cover


def test_sub_configs_union_subclass_and_pathlike(parser, tmp_cwd):
    data_path = pathlib.Path("data.csv")
    data_path.write_text("x\ny\n")
    config = {
        "data": {
            "path": "data.csv",
        }
    }
    config_path = pathlib.Path("config.json")
    config_path.write_text(json.dumps(config))

    parser.add_class_arguments(DataUnionPath, "data", sub_configs=True)
    parser.add_argument("--cfg", action="config")

    cfg = parser.parse_args([f"--cfg={config_path}"])
    assert cfg.data.path == str(data_path)


def test_union_path_or_dict(parser, tmp_cwd):
    arg_path = pathlib.Path("arg.json")
    arg_path.touch()

    parser.add_argument("--arg", type=Union[Path_fr, dict])

    cfg = parser.parse_args([f"--arg={arg_path}"])
    assert isinstance(cfg.arg, Path_fr)
    assert str(arg_path) == str(cfg.arg)

    cfg = parser.parse_args(['--arg={"key": "value"}'])
    assert cfg.arg == {"key": "value"}


def test_import_old_path_location():
    from jsonargparse import Path as path_old

    assert path_old is Path
