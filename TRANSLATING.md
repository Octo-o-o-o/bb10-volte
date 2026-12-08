# Translating BB10 VoLTE (`q10-unicom-volte`)

Both the native BB10 Cascades app and the desktop tool auto-discover JSON language packs at runtime with zero code changes.

## Directories

- **Mobile Cascades UI**: `mobile/native/assets/i18n/<lang>.json` (generated baseline via `python tools/mobile_i18n.py --write`)
- **Desktop GUI / CLI**: `i18n/desktop/<lang>.json`

## Example: Contributing Vietnamese (`vi.json`)

1. Copy `en.json` to `vi.json` in each directory above.
2. Update `_meta`:
   ```json
   "_meta": {
     "code": "vi",
     "name": "Vietnamese",
     "native_name": "Tiếng Việt",
     "direction": "ltr"
   }
   ```
3. Translate all string values under `"strings"`, preserving format placeholders (`{}`, `{0}`, `{name}`) intact and keeping mobile button/tab labels brief for 720×720 screens.
4. You can also add a translated README guide `<doc>.<lang>.md` alongside `.md` / `.en.md` files.
5. Run checks before opening a PR:
   ```bash
   python tools/mobile_i18n.py --write
   python tools/check_i18n.py
   python -m unittest discover -s tests -v
   ```
