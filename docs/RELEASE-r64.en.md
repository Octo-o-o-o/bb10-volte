# Windows r64 and mobile 0.2.6.0

- **Preserve stock multi-RAT mode by default for overseas (`non-460`) carriers**: Following hardware evidence on Issue #10 (Verizon Classic `SQC100-5` on KT `450-08`, where unconditional `ensure_lte_mode` forced `configure_rats_state` from `31` to `LTE-only = 16` and blocked cellular registration until restored to `31`), overseas trials now skip forced `LTE-only` locking by default, preserve stock multi-RAT and CSFB, and cleanly release any prior owned LTE-only lock from earlier versions. Mainland China (`460-*`) behavior is unchanged.
- **Opt-in `lte_only` setting for overseas trials (Schema 2, off by default)**: Available in the desktop Overseas Advanced tab, the native BB10 mobile app (`OverseasCarrier.qml`), and `tools/overseas_carrier.py init --lte-only` with full original-mode backup and rollback on disable.
- **In-place upgrade from `0.2.5.0`**: Registers the `r60`–`r63` / mobile `0.2.5.0` payload digest in `PREVIOUS_PAYLOADS`, allowing stopped installations to upgrade in place while preserving the original 4-file pre-install backups.

macOS downloads remain frozen at r43. Overseas hardware verification on `SQC100-5` / KT `450-08` is pending re-test; no new call, SMS, or data acceptance is claimed in this release.
