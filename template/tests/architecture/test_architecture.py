"""Architecture rules applied to this repository. Each test names the invariant it enforces."""

from __future__ import annotations

from pathlib import Path

import rules

ROOT = Path(__file__).resolve().parents[2]


def test_inv008_clock_and_randomness_only_through_ports() -> None:
    assert rules.clock_and_randomness(ROOT) == []


def test_inv007_processes_and_network_only_in_adapters() -> None:
    assert rules.io_only_in_adapters(ROOT) == []


def test_inv009_llm_sdks_only_in_adapters() -> None:
    assert rules.llm_sdks_only_in_adapters(ROOT) == []


def test_inv007_domain_is_stdlib_only() -> None:
    assert rules.domain_is_stdlib_only(ROOT) == []


def test_inv013_prompts_only_in_prompts_dir() -> None:
    assert rules.prompts_only_in_prompts_dir(ROOT) == []


def test_acceptance_tests_use_only_the_test_facing_interface() -> None:
    assert rules.acceptance_tests_use_public_interface(ROOT) == []


def test_copy_catalogue_no_literals_in_code() -> None:
    assert rules.no_copy_literals_outside_copy(ROOT) == []


def test_modules_stay_small() -> None:
    assert rules.module_size_limit(ROOT) == []
