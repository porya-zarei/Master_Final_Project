# Protocol Amendments V4 (`PROTOCOL_AMENDMENTS_V4.md`)

Append-only log of pre-registered modifications to [`RESEARCH_PROTOCOL_V4.md`](RESEARCH_PROTOCOL_V4.md). All amendments require explicit rationale, unaffected-hypothesis check, and researcher sign-off prior to or alongside `v4-pil-freeze`. No relaxations of frozen margins are allowed after `v4-pil-freeze`.

| Amendment ID | Date | Phase | Summary & Justification | Approved By |
|---|---|---|---|---|
| **INIT** | `2026-12-13` | `V4-P0` | Initial draft protocol created under `D-37` (`NUCLEO-H563ZI` USB + `Raspberry Pi 5` Ethernet, `70000–79999` seeds). Zero amendments applied yet. | Pending `V4 HITL #0` |
| **V4-FREEZE** | `2026-12-13` | `V4-P4` | Protocol frozen at **`v4-pil-freeze`** after `E-44`..`E-47` verification (`D-38`, [`P4_SEALED_MANIFEST.json`](P4_SEALED_MANIFEST.json)): zero relaxation of `P-H1..P-H6` margins; locked explicit Mode RT jitter flag threshold (`5.0 ms`), `P-H6` pure-`f64` parity anchor (`<= 1.0e-09°` closed-loop / `<= 1.0e-11 N·m` open-loop, `E-46` obs. `6.835e-13 N·m`), and exact `T1`/`T2-RT` binary & weight SHA-256 digests prior to `V4-P5..P7` confirmatory execution. | Researcher autonomous V4 authorization (`D-38`) |
