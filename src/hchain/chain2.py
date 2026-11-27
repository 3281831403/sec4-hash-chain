"""Hash-chain parsing and validation helpers."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any

_HEX_DIGITS = frozenset("0123456789abcdef")


def _canonical(payload: Any) -> str:
    """Serialize a payload deterministically for hashing."""
    try:
        return json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("payload must be valid JSON data") from exc


def _digest_shape(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in _HEX_DIGITS for char in value)
    )


def _result(ok: bool, first_break: int | None, reason: str) -> dict:
    return {"ok": ok, "first_break": first_break, "reason": reason}


def parse_chain(data: dict) -> dict:
    """Parse a chain mapping into its genesis, declared length, and steps."""
    if not isinstance(data, Mapping):
        raise ValueError("chain must be a mapping")

    genesis = data.get("genesis")
    if genesis is not None and not isinstance(genesis, str):
        raise ValueError("genesis must be a string")

    declared = data.get("declared_length")
    if declared is not None:
        if isinstance(declared, bool) or not isinstance(declared, int) or declared < 0:
            raise ValueError("declared_length must be a non-negative integer")

    raw_steps = data.get("steps", [])
    if not isinstance(raw_steps, list):
        raise ValueError("steps must be a list")

    steps: list[dict] = []
    for raw in raw_steps:
        if not isinstance(raw, Mapping):
            raise ValueError("each step must be a mapping")

        index = raw.get("index")
        if index is not None and (
            isinstance(index, bool) or not isinstance(index, int)
        ):
            raise ValueError("step index must be an integer")

        prev = raw.get("prev")
        if prev is not None and not isinstance(prev, str):
            raise ValueError("step prev must be a string")

        digest = raw.get("digest")
        if digest is not None and not _digest_shape(digest):
            raise ValueError("step digest must be 64 lowercase hex characters")

        if "payload" not in raw:
            raise ValueError("step payload is required")

        steps.append(
            {
                "index": index,
                "prev": prev,
                "payload": raw["payload"],
                "digest": digest,
            }
        )

    return {"genesis": genesis, "declared_length": declared, "steps": steps}


def check_genesis(chain: dict, expected: str) -> bool:
    """Return whether the chain starts at the expected genesis value."""
    if not isinstance(chain, Mapping):
        return False
    genesis = chain.get("genesis")
    return (
        isinstance(expected, str)
        and expected != ""
        and isinstance(genesis, str)
        and genesis == expected
    )


def step_digest(prev: str, payload: Any) -> str:
    """Return the digest for one step, binding it to the previous digest."""
    if not isinstance(prev, str):
        raise ValueError("prev must be a string")
    material = f"{prev}:{_canonical(payload)}"
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def verify_chain(chain: dict) -> dict:
    """Verify a whole chain and report the first point where it breaks."""
    try:
        parsed = parse_chain(chain)
    except (TypeError, ValueError):
        return _result(False, 0, "malformed_chain")

    genesis = parsed["genesis"]
    if not isinstance(genesis, str) or genesis == "":
        return _result(False, 0, "missing_genesis")

    steps = parsed["steps"]
    expected_prev = genesis

    for position, step in enumerate(steps):
        if step["index"] != position:
            return _result(False, position, "step_sequence")
        if step["prev"] != expected_prev:
            return _result(False, position, "previous_digest_mismatch")
        if not _digest_shape(step["digest"]):
            return _result(False, position, "invalid_digest")
        if step["digest"] != step_digest(expected_prev, step["payload"]):
            return _result(False, position, "digest_mismatch")
        expected_prev = step["digest"]

    declared = parsed["declared_length"]
    if declared is None:
        return _result(False, len(steps), "missing_declared_length")
    if declared != len(steps):
        return _result(False, len(steps), "length_mismatch")

    return _result(True, None, "")


def check_length(chain: dict, declared: int) -> bool:
    """Return whether the number of steps agrees with the declared length."""
    if not isinstance(chain, Mapping):
        return False
    steps = chain.get("steps")
    if not isinstance(steps, list):
        return False
    if isinstance(declared, bool) or not isinstance(declared, int) or declared < 0:
        return False
    return len(steps) == declared


def check_truncation(chain: dict, declared: int) -> bool:
    """Return whether the chain has fewer steps than its declared length."""
    if not isinstance(chain, Mapping):
        return False
    steps = chain.get("steps")
    if not isinstance(steps, list):
        return False
    if isinstance(declared, bool) or not isinstance(declared, int) or declared < 0:
        return False
    return len(steps) < declared


def validate_chain(chain: dict) -> list[str]:
    """Return a list of structural problem codes for a chain."""
    if not isinstance(chain, Mapping):
        return ["invalid_chain"]

    issues: list[str] = []

    genesis = chain.get("genesis")
    if not isinstance(genesis, str) or genesis == "":
        issues.append("missing_genesis")

    if chain.get("declared_length") is None:
        issues.append("missing_length")

    steps = chain.get("steps")
    if not isinstance(steps, list):
        issues.append("invalid_steps")
        return issues

    seen: set[Any] = set()
    for step in steps:
        if not isinstance(step, Mapping):
            issues.append("invalid_step")
            continue
        index = step.get("index")
        if index in seen:
            if "duplicate_step" not in issues:
                issues.append("duplicate_step")
        else:
            seen.add(index)

    return issues


def chain2_batch(chains: dict) -> dict:
    """Verify a batch of chains, keeping every chain independent."""
    if isinstance(chains, Mapping):
        items = list(chains.items())
    elif isinstance(chains, list):
        items = [(str(index), chain) for index, chain in enumerate(chains)]
    else:
        raise TypeError("chains must be a mapping or a list")

    return {name: verify_chain(chain) for name, chain in items}