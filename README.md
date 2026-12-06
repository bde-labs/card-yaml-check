# card-yaml-check

Offline validator for synthetic Hugging Face model and dataset card YAML front matter and eval files.

[![Checks](https://github.com/bde-labs/card-yaml-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/card-yaml-check/actions/workflows/checks.yml) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.10+, zero dependencies):

```sh
# Run without installing on your own card directory
uvx --from git+https://github.com/bde-labs/card-yaml-check card-yaml-check path/to/card-dir

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/card-yaml-check
card-yaml-check --json path/to/card-dir

# Or clone the repository and run on the bundled sample
git clone https://github.com/bde-labs/card-yaml-check.git && cd card-yaml-check
python3 -B -m card_yaml_check samples/good-model
```

The bundled sample exits 0:

```text
Summary: 1 dir(s), 0 error(s), 0 warning(s), 0 info(s)
```

## Overview

An offline engineering demo for synthetic cards. No real model, dataset, or person appears in the samples. Python 3.10 or later is required; there are no third-party dependencies.

Run from this directory:

```sh
python3 -B -m card_yaml_check [--json] [--benchmark-id org/bench] samples/good-model
bash check
```

The optional benchmark ID enables a per-directory comparison of task IDs in `eval.yaml` and `.eval_results/*.yaml`. Exit status 0 means there are no errors; 1 means validation errors; 2 means invalid arguments or unreadable input. Warnings and informational findings do not change the exit status. The `check_virtual_dir` function accepts a directory label and a mapping of relative file paths to text or bytes for in-memory use.

The rules reflect `huggingface/hub-docs` commit `7df03c470` (2026-12-01; the checked specification files were unchanged since `8eea8c6a4`, 2026-11-27) and `huggingface_hub` v2.5.0. The eval-results documentation is work in progress and `eval.yaml` registration is beta, so Hub rules may change. External enumerations (`pipeline_tag`, `library_name`, `task_categories`, `evaluation_framework` values, and the license list) are not checked. This tool checks consistency with the cited rules; it does not perform Hub push-time server validation.

## YAML subset

The reader supports block mappings with alphanumeric, underscore, dot, or hyphen keys, and single- or double-quoted keys. A colon must be followed by an ASCII space or the end of the line. Block sequences may be indented or indentless under a mapping key; sequence items may contain mappings or nested blocks. Single-line flow lists are `[]` or comma-separated plain or quoted scalar items. Plain items cannot contain commas, brackets, braces, or backticks; empty items are invalid. Single quotes escape a quote by doubling it. Double quotes support `\"`, `\\`, `\n`, `\r`, `\t`, and `\/`. Comments start at the beginning of a line or after an ASCII space. Line endings are normalized.

Plain scalars begin with a letter, digit, underscore, dot, slash, plus, tilde, opening parenthesis, or a hyphen that is neither standalone nor followed by an ASCII space. Remaining characters are printable ASCII except braces, brackets and backticks. Plain scalars cannot contain a colon followed by a space or end in a colon. Exact lowercase `true` and `false` are booleans; `null` and empty values are null. Integers match `^[+-]?(?:0|[1-9][0-9]*)$`. Finite floats match `^[+-]?(?:(?:0|[1-9][0-9]*)\.[0-9]+(?:[eE][+-]?[0-9]+)?|(?:0|[1-9][0-9]*)[eE][+-]?[0-9]+)$`. Valid unquoted calendar dates in `YYYY-MM-DD` form are dates. Other plain scalars, including `~`, are strings. Quoted scalars are strings.

Anchors, aliases, tags, block scalar indicators, unquoted merge keys, directives, document markers within content, flow mappings, nested or multiline flow lists, compact nested sequences, unsupported keys, and characters outside the plain scalar allowlist produce an `unsupported-yaml` warning and skip checks for that file. Invalid indentation, mixed collections, unclosed quotes, unsupported escapes, empty flow items, and trailing tokens after quoted scalars or flow lists produce syntax errors. Duplicate mapping keys are errors; the first value is retained for subsequent checks.

`model-index-verify-token-placement` warns for a `verifyToken` key anywhere in a `model-index` entry or result (for example under `task`, `dataset` or `source`) except as a direct key of a metric item. `license_link` accepts `LICENSE`, `LICENSE.md`, or an `http`/`https` URL whose path, query (`?`) or fragment (`#`) may follow the host directly.

## Contributing

Bug reports and feature requests are welcome in [Issues](https://github.com/bde-labs/card-yaml-check/issues). Questions and general discussion belong in [Discussions](https://github.com/bde-labs/card-yaml-check/discussions).
