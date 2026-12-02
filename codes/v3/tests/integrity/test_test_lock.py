"""Cryptographic test-lock integrity tests in an isolated temporary git repository (V3-P4)."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from adcs.faults import LOCKED_REGIONS, FaultSpace, TestLockError, TestLockGuard

REAL_REPO_ROOT = Path(__file__).resolve().parents[4]


def _init_temp_git_repo(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """Create a minimal clean git repository with tagged frozen protocol/config files."""
    repo = tmp_path / "lock_repo"
    (repo / "codes" / "v3").mkdir(parents=True)
    (repo / "docs" / "research").mkdir(parents=True)

    proto = repo / "codes" / "v3" / "RESEARCH_PROTOCOL_V3.md"
    proto.write_text("# Dummy protocol v3\n", encoding="utf-8")
    cfg = repo / "codes" / "v3" / "spacecraft_config.yaml"
    cfg.write_text("metadata:\n  name: dummy\n", encoding="utf-8")
    log_file = repo / "docs" / "research" / "TEST_ACCESS_LOG.md"
    log_file.write_text(
        "# Log\n\n| timestamp_utc | region | candidate_set_id | git_commit | tag_commit | "
        "n_samples | seed | unlock_sha256 |\n|---|---|---|---|---|---:|---:|---|\n",
        encoding="utf-8",
    )

    def _git(*args: str) -> None:
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)

    _git("init")
    _git("config", "user.email", "test@example.com")
    _git("config", "user.name", "Test User")
    _git("add", ".")
    _git("commit", "-m", "initial clean freeze commit")
    _git("tag", "v3-protocol-freeze")

    hashes = {
        "codes/v3/RESEARCH_PROTOCOL_V3.md": hashlib.sha256(proto.read_bytes()).hexdigest(),
        "codes/v3/spacecraft_config.yaml": hashlib.sha256(cfg.read_bytes()).hexdigest(),
    }
    return repo, hashes


def _write_unlock(
    repo: Path,
    hashes: dict[str, str],
    *,
    candidate_set_id: str = "cand_v3_001",
    allowed_regions: list[str] | None = None,
    reserve_amendment_id: str = "",
    freeze_tag: str = "v3-protocol-freeze",
) -> Path:
    unlock = repo / "docs" / "research" / "TEST_UNLOCK.json"
    payload = {
        "freeze_tag": freeze_tag,
        "candidate_set_id": candidate_set_id,
        "allowed_regions": ["test_ID", "test_OOD", "stress"]
        if allowed_regions is None
        else allowed_regions,
        "reserve_amendment_id": reserve_amendment_id,
        "candidates": {
            "A10_ccr_v3": {"config_hash": "abc123", "checkpoint_sha256": "def456"},
        },
        "freeze_manifest_hashes": hashes,
    }
    unlock.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return unlock


def test_locked_regions_raise_without_unlock(tmp_path: Path) -> None:
    real_fs = FaultSpace()
    seeds_by_region = {
        "test_ID": 10_000,
        "test_OOD": 20_000,
        "stress": 30_000,
        "test_reserve": 40_000,
    }
    assert set(seeds_by_region.keys()) == set(LOCKED_REGIONS)
    for region, seed in seeds_by_region.items():
        with pytest.raises(TestLockError):
            real_fs.sample(region, 2, seed=seed)  # type: ignore[arg-type]

    repo, _ = _init_temp_git_repo(tmp_path)
    tmp_fs = FaultSpace(lock_guard=TestLockGuard(repo_root=repo))
    for region, seed in seeds_by_region.items():
        with pytest.raises(TestLockError):
            tmp_fs.sample(region, 2, seed=seed)  # type: ignore[arg-type]


def test_unlock_requires_freeze_tag_and_matching_hashes(tmp_path: Path) -> None:
    repo, hashes = _init_temp_git_repo(tmp_path)
    # 1. Wrong freeze tag name
    _write_unlock(repo, hashes, freeze_tag="wrong-tag")
    fs = FaultSpace(lock_guard=TestLockGuard(repo_root=repo))
    with pytest.raises(TestLockError):
        fs.sample("test_ID", 2, seed=10_000)

    # 2. Deleted git freeze tag
    _write_unlock(repo, hashes, freeze_tag="v3-protocol-freeze")
    subprocess.run(
        ["git", "-C", str(repo), "tag", "-d", "v3-protocol-freeze"],
        check=True,
        capture_output=True,
    )
    with pytest.raises(TestLockError):
        fs.sample("test_ID", 2, seed=10_000)

    # Restore tag, tamper expected SHA-256 hash
    subprocess.run(
        ["git", "-C", str(repo), "tag", "v3-protocol-freeze"],
        check=True,
        capture_output=True,
    )
    bad_hashes = {**hashes, "codes/v3/RESEARCH_PROTOCOL_V3.md": "0" * 64}
    _write_unlock(repo, bad_hashes)
    with pytest.raises(TestLockError):
        fs.sample("test_ID", 2, seed=10_000)


def test_unlock_requires_clean_working_tree(tmp_path: Path) -> None:
    repo, hashes = _init_temp_git_repo(tmp_path)
    _write_unlock(repo, hashes)
    # Add an untracked stray script -> dirty tree must block unlock!
    (repo / "stray_edit.py").write_text("print('dirty')\n", encoding="utf-8")
    fs = FaultSpace(lock_guard=TestLockGuard(repo_root=repo))
    with pytest.raises(TestLockError):
        fs.sample("test_ID", 2, seed=10_000)


def test_valid_unlock_succeeds_once_logs_and_blocks_second_access(tmp_path: Path) -> None:
    repo, hashes = _init_temp_git_repo(tmp_path)
    _write_unlock(repo, hashes)
    fs = FaultSpace(lock_guard=TestLockGuard(repo_root=repo))

    samples = fs.sample("test_ID", 3, seed=10_000, stratum="partial_eff")
    assert len(samples) == 3
    # Same candidate set may still unlock another authorized region (test_OOD) once
    ood_samples = fs.sample("test_OOD", 3, seed=20_000, stratum="partial_eff")
    assert len(ood_samples) == 3

    # Second access to test_ID by same candidate_set_id MUST fail (one-shot!)
    with pytest.raises(TestLockError):
        fs.sample("test_ID", 3, seed=10_000)

    log_txt = (repo / "docs" / "research" / "TEST_ACCESS_LOG.md").read_text(encoding="utf-8")
    assert "`test_ID`" in log_txt and "`test_OOD`" in log_txt and "`cand_v3_001`" in log_txt


def test_reserve_requires_amendment_id(tmp_path: Path) -> None:
    repo, hashes = _init_temp_git_repo(tmp_path)
    _write_unlock(repo, hashes, allowed_regions=["test_reserve"], reserve_amendment_id="")
    fs = FaultSpace(lock_guard=TestLockGuard(repo_root=repo))
    with pytest.raises(TestLockError):
        fs.sample("test_reserve", 2, seed=40_000)

    _write_unlock(
        repo,
        hashes,
        allowed_regions=["test_reserve"],
        reserve_amendment_id="AMEND-99",
    )
    res = fs.sample("test_reserve", 2, seed=40_000)
    assert len(res) == 2
    with pytest.raises(TestLockError):
        fs.sample("test_reserve", 2, seed=40_000)


def test_crash_resume_same_session_logs_and_blocks_new_session(tmp_path: Path) -> None:
    from adcs.evaluation.falsification import FalsificationCache

    repo, hashes = _init_temp_git_repo(tmp_path)
    unlock = repo / "docs" / "research" / "TEST_UNLOCK.json"
    unlock.write_text(
        json.dumps(
            {
                "freeze_tag": "v3-protocol-freeze",
                "unlock_id": "unlock_p11_001",
                "candidate_set_id": "cand_v3_001",
                "allowed_regions": ["test_ID", "test_OOD", "stress"],
                "reserve_amendment_id": "",
                "candidates": {"A10_ccr_v3": {"config_hash": "abc123"}},
                "freeze_manifest_hashes": hashes,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # Session 1 starts test_ID, caches 2 of 4 episodes, then crashes/restarts
    guard1 = TestLockGuard(repo_root=repo)
    fs1 = FaultSpace(lock_guard=guard1)
    s1 = fs1.sample("test_ID", 4, seed=10_000, stratum="combined", session_id="p11_sess_1")
    assert len(s1) == 4

    cache_path = tmp_path / "p11_cache.jsonl"
    cache = FalsificationCache(cache_path)
    for sample in s1[:2]:
        cache.put(sample.fault_sample_id, {"fault_sample_id": sample.fault_sample_id, "rms": 0.1})

    # Resume by SAME session_id & SAME unlock_id reuses deterministic cache & logs RESUME
    guard2 = TestLockGuard(repo_root=repo)
    fs2 = FaultSpace(lock_guard=guard2)
    s2 = fs2.sample(
        "test_ID",
        4,
        seed=10_000,
        stratum="combined",
        session_id="p11_sess_1",
        resume=True,
    )
    assert [x.fault_sample_id for x in s2] == [x.fault_sample_id for x in s1]
    cache_reloaded = FalsificationCache(cache_path)
    assert cache_reloaded.get(s2[0].fault_sample_id) is not None
    assert cache_reloaded.get(s2[1].fault_sample_id) is not None
    assert cache_reloaded.get(s2[2].fault_sample_id) is None

    # A NEW session_id MUST fail under both resume=False and resume=True
    with pytest.raises(TestLockError, match="One-shot test lock violated"):
        fs2.sample("test_ID", 4, seed=10_000, stratum="combined", session_id="p11_sess_2")
    with pytest.raises(TestLockError, match="session/unlock identity mismatch"):
        fs2.sample(
            "test_ID",
            4,
            seed=10_000,
            stratum="combined",
            session_id="p11_sess_2",
            resume=True,
        )

    # Log has 1 ACCESS + 1 RESUME with unlock_p11_001 (NOT 2 ACCESS entries)
    records = guard2._read_access_records()
    id_recs = [r for r in records if r["region"] == "test_ID"]
    assert [r["event_type"] for r in id_recs] == ["ACCESS", "RESUME"]
    assert all(r["unlock_id"] == "unlock_p11_001" for r in id_recs)
    assert all(r["session_id"] == "p11_sess_1" for r in id_recs)

    # Finalize session -> even original session cannot resume afterwards
    guard2.mark_session_complete("test_ID", session_id="p11_sess_1")
    with pytest.raises(TestLockError, match="already logged COMPLETE"):
        fs2.sample(
            "test_ID",
            4,
            seed=10_000,
            stratum="combined",
            session_id="p11_sess_1",
            resume=True,
        )
    with pytest.raises(TestLockError, match="already logged COMPLETE"):
        fs2.sample("test_ID", 4, seed=10_000, stratum="combined", session_id="p11_sess_3")
