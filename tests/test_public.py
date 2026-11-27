"""Public tests for the hash-chain helpers."""

from __future__ import annotations

import hashlib
import json

import pytest

from hchain import (
    chain2_batch,
    check_genesis,
    parse_chain,
    step_digest,
    verify_chain,
)

GENESIS = "public-genesis"


def _digest(prev: str, payload: object) -> str:
    body = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(f"{prev}:{body}".encode("utf-8")).hexdigest()


def _chain(
    payloads: tuple[object, ...] = ("open", "seal"),
    *,
    genesis: str = GENESIS,
    declared: int | None = None,
) -> dict:
    steps = []
    prev = genesis
    for index, payload in enumerate(payloads):
        digest = step_digest(prev, payload)
        steps.append(
            {
                "index": index,
                "prev": prev,
                "payload": payload,
                "digest": digest,
            }
        )
        prev = digest
    return {
        "genesis": genesis,
        "declared_length": len(steps) if declared is None else declared,
        "steps": steps,
    }


def test_public_parse_chain_checks_digest_shape():
    chain = _chain()
    parsed = parse_chain(chain)
    assert parsed["genesis"] == GENESIS
    assert parsed["declared_length"] == 2
    assert [step["index"] for step in parsed["steps"]] == [0, 1]

    chain["steps"][1]["digest"] = "0" * 63
    with pytest.raises(ValueError):
        parse_chain(chain)


def test_public_check_genesis_rejects_mismatch():
    chain = _chain()
    assert check_genesis(chain, GENESIS) is True
    assert check_genesis(chain, "another-genesis") is False


def test_public_step_digest_includes_previous():
    payload = {"operation": "seal"}
    assert step_digest("first", payload) == _digest("first", payload)
    assert step_digest("first", payload) != step_digest("second", payload)


def test_public_verify_chain_rejects_length_mismatch():
    assert verify_chain(_chain())["ok"] is True

    report = verify_chain(_chain(declared=5))
    assert report["ok"] is False
    assert report["first_break"] == 2
    assert report["reason"] == "length_mismatch"


def test_public_batch_keeps_chains_independent():
    first = _chain(("alpha", "beta"), genesis="batch-one")
    second = _chain(("gamma", "delta"), genesis="batch-two")
    report = chain2_batch({"first": first, "second": second})
    assert report["first"]["ok"] is True
    assert report["second"]["ok"] is True