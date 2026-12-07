#!/usr/bin/env python3
"""
demo_depin_telemetry_trade.py — paired clean/corrupted telemetry demo
for the A2A physical-validity extension proposal (a2aproject/A2A #2439).

Scenario (matches an x402 pay-per-record rail):
  A seller agent on a micropayment rail sells DePIN drone-telemetry
  records ($1/record). Before purchasing, a buyer agent runs a
  discovery-time physics check on the sample payload. This script is the
  buyer-side check, using the open reference kernel phm-lite-check.

What it shows:
  1. A clean payload  -> kernel PASS  (maps to proposal state PASS)
  2. A corrupted payload -> kernel FAIL (maps to proposal state VETO,
     i.e. the buyer walks away: the rail's NO SALE path)
  3. Each verdict record is bound to (a) the exact rule-table/kernel
     version, (b) the payload content hash (SHA-256), (c) the verdict —
     the audit-binding semantics proposed in the ADR discussion.

The three corruption patterns are NOT invented: each reproduces a defect
class publicly documented in open-source dataset reviews:
  - non-normalized quaternion (|q| = 1.395)      — AgiBot-World issue #164
  - non-monotonic timestamps (0.0, 0.1, 0.05 ..) — DJI log-parsing reviews
  - NaN inside a numeric array                   — NaN-through-clip pattern,
                                                   Isaac-GR00T issue #807

Reproduction:
  git clone https://github.com/PHM-Audit/phm-lite-check
  cd phm-lite-check
  python3 outreach/demo_depin_telemetry_trade.py
  # (no dependencies beyond Python >= 3.8 standard library)

Deterministic: same inputs -> same verdicts, byte-identical JSON.
"""

import hashlib
import json
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from phm_lite_check import check_robotics_record, __version__  # noqa: E402

# ---------------------------------------------------------------- payloads

# Quaternions must be unit-norm (|q| within 1% of 1.0).
_UNIT_Q = [0.7071067811865476, 0.0, 0.0, 0.7071067811865476]

CLEAN_PAYLOAD = {
    "asset": "depin-drone-telemetry/sample-0001",
    "units": {"position": "m", "velocity": "m/s", "acceleration": "m/s^2"},
    "quaternions": [_UNIT_Q for _ in range(5)],
    "timestamps": [0.0, 0.1, 0.2, 0.3, 0.4],           # monotonic, uniform
    "position":   [0.0, 0.5, 1.0, 1.5, 2.0],           # consistent with 5 m/s
    "velocity":   [5.0, 5.0, 5.0, 5.0, 5.0],           # constant cruise
    "acceleration": [0.0, 0.0, 0.0, 0.0, 0.0],
}

CORRUPTED_PAYLOAD = {
    "asset": "depin-drone-telemetry/sample-0002",
    "units": {"position": "m", "velocity": "m/s", "acceleration": "m/s^2"},
    "quaternions": [
        _UNIT_Q,
        _UNIT_Q,
        [1.395, 0.0, 0.0, 0.0],                        # |q| >> 1 (issue #164 class)
        _UNIT_Q,
        _UNIT_Q,
    ],
    "timestamps": [0.0, 0.1, 0.05, 0.3, 0.4],          # non-monotonic (DJI-log class)
    "position":   [0.0, 0.5, 1.0, 1.5, 2.0],
    "velocity":   [5.0, float("nan"), 5.0, 5.0, 5.0],  # NaN through clip (#807 class)
    "acceleration": [0.0, 0.0, 0.0, 0.0, 0.0],
}

# Kernel verdict -> proposal extension state (a2aproject/A2A #2439)
PROPOSAL_STATE = {"PASS": "PASS", "WARN": "DEGRADE", "FAIL": "VETO"}


def payload_sha256(payload: dict) -> str:
    """Content hash of the payload (canonical JSON, sort_keys)."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def audit_record(payload: dict, kernel_result: dict) -> dict:
    """Verdict record with the three-way binding proposed in the ADR:
    (a) exact rule-table/kernel version, (b) payload content hash,
    (c) the verdict. Republishing this JSON lets any buyer verify the
    check was actually run against this exact payload."""
    return {
        "asset": payload["asset"],
        "binding": {
            "rule_table_version": "phm-lite-check@" + __version__,
            "payload_sha256": payload_sha256(payload),
            "verdict": kernel_result["verdict"],
        },
        "proposal_state": PROPOSAL_STATE[kernel_result["verdict"]],
        "kernel_result": kernel_result,
    }


def main() -> int:
    print("=" * 64)
    print("A2A physical-validity extension — paired demo (buyer-side check)")
    print("kernel:", "phm-lite-check@" + __version__, "| deterministic, zero-dep")
    print("=" * 64)

    records = []
    for label, payload in (("CLEAN", CLEAN_PAYLOAD), ("CORRUPTED", CORRUPTED_PAYLOAD)):
        result = check_robotics_record(payload)
        rec = audit_record(payload, result)
        records.append(rec)

        print(f"\n[{label}] asset={payload['asset']}")
        print(f"  payload_sha256      : {rec['binding']['payload_sha256']}")
        print(f"  kernel verdict      : {result['verdict']}")
        print(f"  proposal state      : {rec['proposal_state']}")
        for v in result["violations"]:
            print(f"    - {v['rule']} [{v['severity']}] {v['detail']}")

    # Buyer policy: VETO -> do not purchase (rail NO SALE path)
    clean_state = records[0]["proposal_state"]
    corrupt_state = records[1]["proposal_state"]
    print("\n" + "-" * 64)
    print(f"buyer policy: {clean_state} -> proceed to purchase; "
          f"{corrupt_state} -> NO SALE")

    out = {
        "demo": "a2a-physical-validity-paired-telemetry-demo",
        "kernel": "phm-lite-check@" + __version__,
        "deterministic": True,
        "verdicts": records,
    }
    here = os.path.dirname(os.path.abspath(__file__))
    out_path = os.path.join(here, "demo_depin_telemetry_verdicts.json")
    with open(out_path, "w") as f:
        json.dump(out, f, indent=1)
    print("\n[verdict JSON written]", out_path)

    # Sanity: the demo asserts the expected mapping.
    assert clean_state == "PASS", "clean payload must PASS"
    assert corrupt_state == "VETO", "corrupted payload must map to VETO"
    print("[self-check] PASS/VETO mapping verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
