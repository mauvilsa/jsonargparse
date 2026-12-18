.. image:: https://readthedocs.org/projects/jsonargparse/badge/?version=stable
    :target: https://readthedocs.org/projects/jsonargparse/
.. image:: https://github.com/mauvilsa/jsonargparse/actions/workflows/tests.yaml/badge.svg
    :target: https://github.com/mauvilsa/jsonargparse/actions/workflows/tests.yaml
.. image:: https://codecov.io/gh/mauvilsa/jsonargparse/branch/main/graph/badge.svg
    :target: https://codecov.io/gh/mauvilsa/jsonargparse
.. image:: https://sonarcloud.io/api/project_badges/measure?project=mauvilsa_jsonargparse&metric=alert_status&token=74f3ff0af709f6caa0544dfbcf823c49fb68cb46
    :target: https://sonarcloud.io/dashboard?id=mauvilsa_jsonargparse
.. image:: https://badge.fury.io/py/jsonargparse.svg
    :target: https://badge.fury.io/py/jsonargparse


jsonargparse
============

Docs: https://jsonargparse.readthedocs.io/ | Source: https://github.com/mauvilsa/jsonargparse/

``jsonargparse`` turns type-hinted functions and classes into configurable
Python apps and command-line interfaces (CLIs), with values parsed from config
files, command line and environment variables. It is a well-maintained project
with frequent releases, adhering to high standards of development: semantic
versioning, deprecation periods, changelog, automated testing, and full test
coverage.

`Thousands of repositories
<https://github.com/mauvilsa/jsonargparse/network/dependents>`__ depend on
``jsonargparse``. Most notably, it is the framework behind PyTorch Lightning's
`LightningCLI
<https://lightning.ai/docs/pytorch/stable/cli/lightning_cli.html>`__. See `Used
by`_ for more examples, from backup tools to cosmology.

The documentation is a reference that describes each feature in isolation, which
is not always the best way to learn. If you would rather see the *why* behind
the features and complete use cases built end to end, have a look at the `talks
and articles <https://jsonargparse.readthedocs.io/en/latest/talks-and-articles.html>`__
page, which collects presentations, blog posts and example projects.

Teaser examples
---------------

CLI with minimal boilerplate:

.. code-block:: python

    from jsonargparse import auto_cli

    def main_function(...):  # your main parameters with type hints here
        ...  # your main code here

    if __name__ == "__main__":
        auto_cli(main_function)  # parses arguments and runs main_function

Minimal boilerplate but manually parsing:

.. code-block:: python

    from jsonargparse import auto_parser

    parser = auto_parser(main_function)
    cfg = parser.parse_args()
    ...

Powerful argparse-like low level parsers:

.. code-block:: python

    from jsonargparse import ArgumentParser

    parser = ArgumentParser()
    parser.add_argument("--config", action="config")  # support config files
    parser.add_argument("--opt", type=int | Literal["off"])  # complex arguments via type hints
    parser.add_function_arguments(main_function, "function")  # add function parameters
    parser.add_class_arguments(SomeClass, "class")  # add class parameters
    ...
    cfg = parser.parse_args()
    init = parser.instantiate(cfg)
    ...


Features
--------

``jsonargparse`` is user-friendly and encourages the development of **clean,
high-quality code**. The features that most set it apart are:

- **Non-intrusive:** works with existing code as is, without special base
  classes, decorators or parsing-specific type hints, see `Design principles`_.

- **Dependency injection:** support types that expect a class instance and
  callables that return a class instance.

- **Keyword arguments introspection:** resolving of parameters used via
  ``**kwargs``.

- **Argument linking:** directing parsed values to multiple parameters,
  preventing unnecessary interpolation in configs.

Other notable features include:

- **Extensive type hint support:** nested types (union, optional), containers
  (list, dict, etc.), protocols, user-defined generics, restricted types (regex,
  numbers), paths, URLs, types from stubs (``*.pyi``), future annotations (PEP
  `563 <https://peps.python.org/pep-0563/>`__), and backports (PEP `604
  <https://peps.python.org/pep-0604>`__).

- **Structured configs:** parse config files with more understandable non-flat
  hierarchies.

- **Config file formats:** `json <https://www.json.org/>`__, `yaml
  <https://yaml.org/>`__, `toml <https://toml.io/>`__, `jsonnet
  <https://jsonnet.org/>`__ and extensible to more formats.

- **Relative paths:** within config files and parsing of config paths referenced
  inside other configs.

- **Variable interpolation:** powered by `OmegaConf
  <https://omegaconf.readthedocs.io/en/latest/usage.html#variable-interpolation>`__.

- **Tab completion:** powered by `shtab
  <https://pypi.org/project/shtab/>`__ or `argcomplete
  <https://pypi.org/project/argcomplete/>`__.

It also combines advantages found in similar packages:

- **Automatic** creation of CLIs, like `Fire
  <https://pypi.org/project/fire/>`__, `Typer
  <https://pypi.org/project/typer/>`__, `Clize
  <https://pypi.org/project/clize/>`__ and `Tyro
  <https://pypi.org/project/tyro/>`__.

- Use **type hints** for argument validation, like `Typer
  <https://pypi.org/project/typer/>`__, `Tap
  <https://pypi.org/project/typed-argument-parser/>`__ and `Tyro
  <https://pypi.org/project/tyro/>`__.

- Use of **docstrings** for automatic generation of help, like `Tap
  <https://pypi.org/project/typed-argument-parser/>`__, `Tyro
  <https://pypi.org/project/tyro/>`__ and `SimpleParsing
  <https://pypi.org/project/simple-parsing/>`__.

- Parse from **configuration files** and **environment variables**, like
  `OmegaConf <https://pypi.org/project/omegaconf/>`__, `dynaconf
  <https://pypi.org/project/dynaconf/>`__, `confuse
  <https://pypi.org/project/confuse/>`__ and `configargparse
  <https://pypi.org/project/ConfigArgParse/>`__.

- **Dataclasses** support, like `SimpleParsing
  <https://pypi.org/project/simple-parsing/>`__ and `Tyro
  <https://pypi.org/project/tyro/>`__.


Design principles
-----------------

- **Non-intrusive/decoupled:**

  Making code configurable should not require unrelated modifications
  throughout a codebase, maintaining the `separation of concerns principle
  <https://en.wikipedia.org/wiki/Separation_of_concerns>`__. In simpler terms,
  the code should make sense even without jsonargparse. No need to inherit from
  a special class, add decorators, or use parsing-specific type hints.

- **Minimal boilerplate:**

  A recommended practice is to write code with function/class parameters having
  meaningful names, accurate type hints, and descriptive docstrings. Reuse these
  wherever they appear to automatically derive the configuration options, be it
  from config files, environment variables or command line, following the
  `don't repeat yourself principle
  <https://en.wikipedia.org/wiki/Don%27t_repeat_yourself>`__. A notable
  advantage is that when parameters are added or types changed, the options
  remain synchronized, without the need to update any parsing code.

- **Dependency injection:**

  Using as type hint a class or a callable that instantiates a class, a practice
  known as `dependency injection
  <https://en.wikipedia.org/wiki/Dependency_injection>`__, is a sound design
  pattern for developing loosely coupled and highly configurable software. Such
  type hints should be supported with minimal restrictions.


Used by
-------

A selection of projects that use ``jsonargparse``, across many domains:

.. list-table::
   :header-rows: 1
   :widths: 25 25 50

   * - Project
     - Domain
     - Usage
   * - `PyTorch Lightning <https://github.com/Lightning-AI/pytorch-lightning>`__
     - Deep learning framework
     - Framework behind `LightningCLI
       <https://lightning.ai/docs/pytorch/stable/cli/lightning_cli.html>`__
   * - `BorgBackup <https://github.com/borgbackup/borg>`__
     - Backup and storage
     - Command-line parsing of the ``borg`` CLI (Borg 2)
   * - `LitGPT <https://github.com/Lightning-AI/litgpt>`__
     - Large language models
     - CLI for pretraining, fine-tuning and serving LLMs
   * - `RF-DETR <https://github.com/roboflow/rf-detr>`__
     - Computer vision (object detection)
     - Training CLI
   * - `Data-Juicer <https://github.com/datajuicer/data-juicer>`__
     - Data processing for foundation models
     - Configuration system of processing recipes
   * - `ClearML <https://github.com/clearml/clearml>`__
     - MLOps platform
     - Automatic capture and override of ``jsonargparse`` arguments
   * - `Piper <https://github.com/OHF-Voice/piper1-gpl>`__
     - Speech synthesis
     - Training CLI
   * - `Anomalib <https://github.com/open-edge-platform/anomalib>`__
     - Computer vision (anomaly detection)
     - CLI and configuration
   * - `TorchGeo <https://github.com/torchgeo/torchgeo>`__
     - Geospatial deep learning
     - Training CLI via LightningCLI
   * - `COMET <https://github.com/Unbabel/COMET>`__
     - Machine translation evaluation
     - ``comet-score`` and related CLIs
   * - `netbox-agent <https://github.com/Solvik/netbox-agent>`__
     - IT infrastructure / DCIM
     - Configuration from command line, config file and environment
   * - `pyscf-ipu <https://github.com/graphcore-research/pyscf-ipu>`__
     - Quantum chemistry
     - CLI of the nanoDFT density functional theory solver
   * - `OntoWeaver <https://github.com/oncodash/ontoweaver>`__
     - Knowledge graphs
     - ``ontoweave`` command-line tool
   * - `gnssir-rt <https://github.com/purnelldj/gnssir-rt>`__
     - Geoscience / sea-level monitoring
     - CLI for GNSS interferometric reflectometry processing
   * - `dbus2mqtt <https://github.com/jwnmulder/dbus2mqtt>`__
     - Home automation
     - Configuration of the D-Bus to MQTT bridge
   * - `Smokescreen <https://github.com/LSSTDESC/Smokescreen>`__
     - Cosmology (Rubin Observatory LSST DESC)
     - CLI and config for data-vector blinding


.. _installation:

Installation
============

You can install using `pip <https://pypi.org/project/jsonargparse/>`__ as:

.. code-block:: bash

    pip install jsonargparse

``jsonargparse`` has no required dependencies. Optional features are enabled by
specifying one or more of the following extras (optional dependencies):
``signatures``, ``docstrings``, ``typeshed``, ``yaml``, ``jsonschema``,
``jsonnet``, ``urls``, ``fsspec``, ``toml``, ``ruamel``, ``omegaconf``,
``shtab``, and ``argcomplete``. The ``yaml`` extra installs `PyYAML
<https://pypi.org/project/PyYAML/>`__, without which config files are parsed
only as JSON. The ``signatures`` extra includes ``docstrings`` and
``typeshed``, which can also be installed individually. Additionally, the
``all`` extras can be used to enable all optional features (excluding tab
completion ones). To install ``jsonargparse`` with extras, use the following
syntax:

.. code-block:: bash

    pip install "jsonargparse[docstrings,yaml]"  # Enable docstrings and YAML features
    pip install "jsonargparse[all]"              # Enable all optional features

To install the latest development version, use the following command:

.. code-block:: bash

    pip install "jsonargparse[yaml] @ https://github.com/mauvilsa/jsonargparse/archive/refs/heads/main.zip"
