# r66

For Mainland China SIMs registered on home LTE while still showing emergency-only service on a confirmed home-carrier serving cell, desktop r66 configures IMS and starts registration instead of waiting indefinitely for normal LTE data. Pre-install compatibility checks still treat the emergency-only state as not ready.

- This path runs only when the SIM is `460`, the radio is on LTE, and the serving cell is confirmed to belong to the same carrier. When roaming on another `460` carrier, it reports the mismatch and attempts one home-network selection when scan mode is automatic and the phone is idle.
- Mainland configurations write `enableImsSwitch` / `enableVolteSwitch`. China Unicom `ims` bearer uses `ProtectRouting=false`, and carrier XML `AllowVoLteProvisioning` disabled is updated to enabled (and restored on cleanup/restore).
- While emergency-only remains active, even `200 OK` from IMS is not displayed as connected.
- Does not patch `ims_rrm` `isRouteable` or freeze `wireless_manager`.
- **Community-extensible multi-language (JSON i18n)**: Both mobile (`mobile/native/assets/i18n/`) and desktop (`i18n/desktop/`) now dynamically load JSON packs (`Follow System`, `English`, `简体中文`, plus zero-code community packs such as Vietnamese `vi.json`), with English fallback and [TRANSLATING.md](../TRANSLATING.md).

Mobile `0.2.9.0` includes the exact same device-side fixes as desktop `r66` plus community JSON i18n and the `unified_service.py` status attribute fix. Install via the updated desktop helper, mobile app, or OctoBBTools and reboot normally via the power menu. Do not downgrade with `r65` or mobile `0.2.8.0`.

## macOS universal build (added 2026-12-09)

`r66` ships a macOS universal DMG (Apple Silicon and Intel), built from the same source on a MacBook Pro (macOS 27.3, Xcode 27.2). macOS receives irregular follow-ups; the phone app and Windows remain the default maintenance targets:

- `bb10-volte-0.5.0-r66-macos-universal.dmg` plus its `.dmg.sha256`, signed with Developer ID `Yixiao Wang (5CS6HUB4P2)`, notarized by Apple and stapled.
- The build ran the packaged offline sandbox self-test from the app inside the mounted DMG and passed. Gatekeeper was already off on the build machine and was not changed, so `spctl` there is not evidence of forced-interception behaviour.
- To match macOS/Tk 9 font metrics and the longer English copy, the Automatic carrier setup window now grows to the height its content needs so the details pane is not squeezed; the Mac packaged self-test exposed and verified this fix.
- No phone was connected or changed in this round, and no new Mac phone call, SMS or data acceptance was added; earlier Mac device records keep their original version scope.
- Source reference: `85047a7` (the macOS catch-up commit after the r66 tag).
