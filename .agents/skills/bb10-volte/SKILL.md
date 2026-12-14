---
name: bb10-volte
description: >-
  Identifies BlackBerry 10 (QNX OS 10.3.3.3216) hardware variants and operates
  unified 3-carrier VoLTE (China Mobile, Unicom, Telecom), native BB10 phone app
  installation, SSH pairing, stock 10.3.3.3216 firmware upgrade, AutoRoot v4
  preparation/flashing, and configuration rollback across all 16 supported models
  (Q10 SQN100-1..5, Classic/Q20 SQC100-1..5, Passport/Q30 SQW100-1..4, Porsche
  Design P'9983 SQK100-1..2). Use whenever the user asks to detect, root, pair,
  install, update, troubleshoot, or restore VoLTE on a BlackBerry 10 device in
  this repository.
---

# BB10 VoLTE Agent Skill (`bb10-volte`)

Operate `bb10-volte` safely and deterministically across all **16 supported BlackBerry 10 hardware variants** (`SQN100-1..5`, `SQC100-1..5`, `SQW100-1..4`, `SQK100-1..2`), **3 Mainland China carriers** (`460-00/02/04/07/08` China Mobile, `460-01/06/09` China Unicom, `460-03/05/11/12` China Telecom), and **explicit opt-in overseas / custom experimental carriers** (offline Apache-2.0 AOSP reference catalog + root-owned Schema 2 configuration + automatic P-CSCF host route sync) using the headless JSON CLI [ai_skill.py](../../../tools/ai_skill.py) (also callable via [bb10_skill.py](./scripts/bb10_skill.py)).

## 0. Scope & Non-Negotiable Safety Rules

1. **Stock BB10 (QNX `10.3.3.3216`) Only**:
   - This project targets **BlackBerry 10 OS `10.3.3.3216` (32-bit ARM QNX)** using verified `/radio/bin/ims_rrm` runtime copies and SSH/BAR provisioning.
   - If the user's BlackBerry Passport has been flashed to **Android 11 (LineageOS 18.1)**, stop immediately and direct them to the sister project: `https://github.com/Octo-o-o-o/qcom32-volte` (`https://qcom32-volte.octoooo.com/`).
2. **Use `tools/ai_skill.py`, Never Legacy `tools/bb10.py`**:
   - [ai_skill.py](../../../tools/ai_skill.py) drives the current 16-model unified 3-carrier engine (`AutoClient`), native mobile app installer (`MobileAppInstaller`), pairing helper, and firmware/Root workflows.
   - Do **not** run legacy single-carrier `tools/bb10.py` for normal user setups.
3. **Zero Credential & PII Persistence**:
   - **Never** ask for or pass the phone lock/device password in CLI flags, scripts, logs, commits, or reports. Native flashing tools prompt interactively in their own console window when needed.
   - **Never** print or commit SSH private keys, `private/` contents, IMSI, ICCID, PIN, or phone numbers.
4. **SSH Failure Never Proves "Unrooted"**:
   - `connection_refused`, `authentication_failed`, or `connection_setup_required` only means SSH is not currently connected—the phone may already be rooted (e.g. AutoRoot SSH not yet triggered after boot, or this computer not paired yet). Always ask the owner or pair before suggesting a destructive reflash.
5. **Destructive Operations Require Explicit Human Confirmation**:
   - Stock `10.3.3.3216` upgrade (`firmware flash-upgrade`) and initial AutoRoot flashing (`firmware flash-root`) **erase all user data on the phone**. Never pass `--confirm-erase-device` without explicit confirmation from the user in the current conversation.
6. **Never Force-Kill Radio Daemons & Never Fake Call Acceptance**:
   - Never run `kill`/`slay` on `ims_rrm`, `qct_rrm`, or `io-pkt`. Follow normal power-menu restart prompts.
   - IMS `200 OK` registration is necessary but **not** final acceptance: always ask the human user to verify outbound + inbound native dialer calls (`>= 00:35` connected audio), LTE retention, and SMS.
7. **License Boundary**:
   - Licensed under [PolyForm Noncommercial License 1.0.0](../../../LICENSE): free for personal/noncommercial use; paid flashing/installation services, pre-installed phone sales, or commercial redistribution require prior paid commercial licensing via `octoooo@octoooo.com`.
   - macOS desktop is frozen-updated to `v0.5.0-r66` (universal DMG, irregular follow-ups); Windows desktop (`r67`) and the native BB10 mobile app (`0.2.10.0`) remain the default maintenance targets. `r67` / `0.2.10.0` adds fail-closed orphaned `/pps/volte_probe` reclamation (`reconcile()` / idle `disable`), `ims_override_present` / `probe_override_present` diagnostics, Windows duplicate `169.254.0.2` / route / ARP `Unreachable` preflight checks, and registers `r66` (`0.2.9.0`) in `PREVIOUS_PAYLOADS`. The `r64` / `0.2.6.0` baseline preserves stock multi-RAT cellular mode by default for overseas (`operator == 'other'`) trials with opt-in Schema 2 `lte_only`, while keeping Mainland China `460-*` behavior unchanged.
   - Offline overseas carrier reference metadata (`materials/overseas-carriers.json`) is derived from AOSP (Apache-2.0); `licenses/APACHE-2.0.txt` and `NOTICE.md` ship in source and Windows EXE bundles, and `materials/APACHE-2.0.txt` and `materials/NOTICE.md` ship inside mobile BAR/update bundles. All overseas catalog entries are `untested` on BB10 hardware and never claim hardware validation.

---

## 1. Always Start Here: Identify Device & Model

Run the read-only detector first (performs zero writes to the phone):

```bash
python tools/ai_skill.py detect
```

- Prefer the workspace Python 3.14 environment when available (e.g. `.venv/Scripts/python.exe` on Windows); `detect`, `models`, `pair`, `mobile-app`, and `volte` also run on Python 3.10+, while Windows offline Root archive `.tar.zst` extraction requires **Python 3.14**.
- To inspect model support, LTE bands, required stock firmware SHA-256, and carrier notes for any variant (or family alias `q10`, `q20`, `classic`, `passport`, `q30`, `p9983`, `9983`) even without a phone attached:

```bash
python tools/ai_skill.py models
python tools/ai_skill.py models --variant SQC100-1
python tools/ai_skill.py models --variant passport
```

Read `recommended_next_step.code` from `detect` JSON output and follow the matching workflow below. For the full 16-model hardware/board/band/firmware matrix, read [models-and-carriers.md](./references/models-and-carriers.md).

---

## 2. Operate Any Supported Model by State

### Branch A — Phone Already Rooted (`ssh_root.verified_uid0 == true`)

Once Root SSH (`EUID == 0`), OS `10.3.3.3216`, and the 6 stock QNX native binary hashes are verified:

1. **Install or Update the Standalone Native BB10 Phone App (`0.2.7.0`)** *(Recommended for all rooted users so they can manage, back up, activate, configure overseas carriers, and switch SIMs directly on the phone without a computer)*:
   ```bash
   python tools/ai_skill.py mobile-app inspect
   python tools/ai_skill.py mobile-app install
   ```
2. **Install & Activate Unified 3-Carrier VoLTE Directly from Computer** *(Mainland China `460-00/02/04/07/08`, `460-01/06/09`, `460-03/05/11/12` work zero-config; for non-460 overseas SIMs, configure opt-in parameters first via `overseas`)*:
   ```bash
   python tools/ai_skill.py volte probe
   python tools/ai_skill.py volte install
   ```
   - `volte install` automatically backs up and verifies the original configuration files on both phone and computer before activating.
   - **Overseas / Non-460 Experimental Opt-In**:
     ```bash
     python tools/ai_skill.py overseas catalog --plmn 450-08
     python tools/ai_skill.py overseas set --plmn 450-08 --allow-isim   # add --lte-only only if required; default preserves stock multi-RAT
     python tools/ai_skill.py overseas get
     python tools/ai_skill.py overseas clear
     ```
     - Always stop an active VoLTE manager (`volte disable`) before modifying overseas trial config (`service_active` is enforced under `management_lock`).
     - If `probe.lte_bands_disabled == true`, cellular radio is ON, not on LTE, and the baseband reports LTE band capability mask `0` (read-only diagnostic; never rewrite baseband NV).
     - `volte status` reports `pcscf_route_status` / `pcscf_route_family` / `pcscf_route_count` when the manager executes P-CSCF host routes denied to non-root `ims_rrm` on verified active `msm*` cellular gateways (cleaned on stop/exit).
3. **Normal Reboot & Post-Boot Verification**:
   - Ask the user to **restart normally via the phone power menu**, unlock the phone, and wait **3–5 minutes**, then check:
   ```bash
   python tools/ai_skill.py volte status
   ```
   - **Passport (`SQW100-1..4`) Attach Policy Transition Rule**: When `status_view.check_code` is `unified_carrier_reboot_required` (`phase == "carrier_reboot_required"`), switching between China Unicom (`ue_usage=0`) and China Mobile or Telecom (`ue_usage=1`) has saved the new attach policy and the Passport baseband needs **one additional normal power-menu restart** (Airplane Mode does not substitute).
   - When `registration_ready == true` (`ims == "connected"`, `register_status == "200 OK"`, `ran == "LTE"`), instruct the user to unplug USB and test outbound + inbound calls (`>= 00:35` each) and SMS.

### Branch B — Phone Already Rooted, Computer Not Yet Paired (`ssh_root.verified_uid0 == false`)

Do **not** reflash an already-rooted phone! Establish SSH trust instead:

- **Case B1 (`ssh_error == "connection_refused"` on AutoRoot v4)**:
  First ask the user to unlock and wait for Root services, especially when HTTP discovery works. If needed, open **BlackBerry World** once and wait ~30 seconds, then re-run `python tools/ai_skill.py detect`. Refusal alone proves neither missing Root nor a lock-screen cause. A unique dynamic USB `/30` link can reuse existing host-key trust; old source-address restrictions may still reject authentication.
- **Case B2 (User has the previous Root kit folder on this PC)**:
  ```bash
  python tools/ai_skill.py pair import-ssh --folder <PATH_TO_KIT>
  # Verify phone_host_key_fingerprint with the user, then confirm:
  python tools/ai_skill.py pair import-ssh --folder <PATH_TO_KIT> --confirm-host-key
  ```
- **Case B3 (Authorize this computer from the phone)**:
  ```bash
  python tools/ai_skill.py pair prepare --export-dir ./private/pair-export
  ```
  1. Have the user copy `bb10-pair-<id>-request.json` (or `.py` if the BB10 VoLTE app is not installed yet) to phone `Downloads` (`/accounts/1000/shared/downloads`).
  2. Authorize via **BB10 VoLTE app → Management & Recovery → Connect Computer**, or run the guarded snippet from `-instructions.txt` in an existing `__root` / `u_root` terminal.
  3. Copy `bb10-pair-<id>-result.json` back to the computer and finish:
     ```bash
     python tools/ai_skill.py pair finish --result <PATH_TO_RESULT_JSON>
     python tools/ai_skill.py pair finish --result <PATH_TO_RESULT_JSON> --confirm-host-key
     ```

### Branch C — Unrooted Phone Already on OS `10.3.3.3216`

Supported for the **15 AutoRoot recipe variants** (`SQN100-1..5`, `SQC100-1..5`, `SQW100-1..4`, `SQK100-1`). Note: `SQK100-2` has no verified local first-flash recipe. Require at least **15 GB** free disk space and **Python 3.14** on Windows (or macOS 14+ if using a Mac source setup):

1. Check firmware cache & import user-downloaded stock archive if needed:
   ```bash
   python tools/ai_skill.py firmware status --variant <SQX100-Y>
   # Optional if downloaded via browser (ZSpace / Baidu / Archive.org):
   python tools/ai_skill.py firmware import-stock --variant <SQX100-Y> --file <ARCHIVE_PATH>
   ```
2. Prepare and hash-verify the model-bound Root kit offline (does **not** touch the phone):
   ```bash
   python tools/ai_skill.py firmware prepare-root --variant <SQX100-Y>
   ```
3. **Ask the human user for explicit data-erasure confirmation**, ensure only **1** matching phone is attached on USB, then launch native staged flashing:
   ```bash
   python tools/ai_skill.py firmware flash-root --kit <KIT_NAME> --confirm-erase-device
   ```
   - During `os` stage on AutoRoot v4, `writing 100%` followed by exit code `73` (`Failed to load images` / `Security error`) is **expected**; `flash-root` automatically verifies this and proceeds to the matching `radio` stage (exit `0`).
4. After boot: ask the user to complete initial BB10 setup (`OobeCompleted=1`), enable Development Mode, wait for the Root notification, then run `python tools/ai_skill.py detect` and proceed to **Branch A**.

### Branch D — Phone on Older OS (`< 10.3.3.3216`, e.g. `10.3.1` / `10.3.2` / `10.3.3.2xxx`)

Never flash `3216` Root partitions directly onto an older OS. Upgrade to stock `10.3.3.3216` first (requires **24 GB** free space and explicit human wipe confirmation):

```bash
python tools/ai_skill.py firmware prepare-upgrade --variant <SQX100-Y>
# After explicit human data-wipe confirmation:
python tools/ai_skill.py firmware flash-upgrade --kit <KIT_NAME> --current-os <OBSERVED_OS> --confirm-erase-device
# Wait for phone to boot, then verify discovery reads back 10.3.3.3216:
python tools/ai_skill.py firmware verify-upgrade-boot --kit <KIT_NAME>
```

Then have the user complete initial setup / enable Development Mode and run `firmware flash-root --kit <KIT_NAME> --confirm-erase-device`.

---

## 3. Lifecycle: Upgrade, SIM Swap, Disable, Rollback & Uninstall

For the r49 network-resilience changes, read [the network guide](../../../docs/NETWORK-RESILIENCE.en.md). While an enabled manager is waiting for LTE, let it continue; do not delete native-attempt receipts. `pre_native_retry_available=true` permits an explicit same-SIM `volte start` or the UI's Retry action after verified restoration. `volte lock-network` / `volte unlock-network` are optional owner-requested assistance, not automatic recovery steps; they require unused native resources and preserve an existing system MANUAL selection. Reboot requirements after native configuration or a Passport policy change still apply.

- **In-Place Payload Update (`r42`–`r64` → `r65`)**:
  - If `probe.update_available == true` and `probe.can_update == false`, stop VoLTE first (`python tools/ai_skill.py volte disable`), have the user **restart normally via power menu**, then run `python tools/ai_skill.py volte install` and restart normally once more.
- **Swapping SIM Cards**:
  - Power off before swapping SIMs (hot-swapping is not supported). Boot normally; the unified service automatically selects China Mobile / Unicom / Telecom by home PLMN (`460-00/02/04/07/08`, `460-01/06/09`, `460-03/05/11/12`). Passport switching between Unicom (`ue_usage=0`) and Mobile/Telecom (`ue_usage=1`) requires waiting ~5 minutes after boot and performing one extra normal restart.
- **Temporarily Disable / Re-enable**:
  ```bash
  python tools/ai_skill.py volte disable
  python tools/ai_skill.py volte enable
  ```
- **Full Configuration Rollback or Clean Uninstall**:
  ```bash
  python tools/ai_skill.py volte rollback
  python tools/ai_skill.py volte uninstall
  ```

For edge cases (multi-USB conflicts, `OobeCompleted=0` setup hangs, Blue-LED post-reboot data loss `KB36747` / `bb10-blue-led-recovery`, Windows USB drivers, and maintainer release checks), read [workflows-and-troubleshooting.md](./references/workflows-and-troubleshooting.md).
