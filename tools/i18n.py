"""Desktop presentation language, independent of phone data and locale formatting.

Supports bundled English/Chinese packs and community drop-in JSON packs under
i18n/desktop/<lang>.json. Missing or unreadable system preference uses Chinese
when no override is set; known foreign languages without a matching pack fall
back to English.
"""
import ctypes
import json
import locale
import os
from pathlib import Path
import re
import sys

from translations_en import ENGLISH

I18N_DIR = Path(__file__).resolve().parents[1] / 'i18n/desktop'
_WIN_LANGIDS = {
    0x04: 'zh',
    0x2a: 'vi',
}


def _resource_i18n_dir():
    meipass = getattr(sys, '_MEIPASS', None)
    if meipass:
        candidate = Path(meipass) / 'i18n/desktop'
        if candidate.is_dir():
            return candidate
    return I18N_DIR


def load_packs(i18n_dir=None):
    target = Path(i18n_dir) if i18n_dir else _resource_i18n_dir()
    packs = {}
    if not target.is_dir():
        return packs
    for path in sorted(target.glob('*.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except Exception:
            continue
        if not isinstance(data, dict) or not isinstance(data.get('strings'), dict):
            continue
        meta = data.get('_meta') if isinstance(data.get('_meta'), dict) else {}
        code = str(meta.get('code') or path.stem).strip().replace('_', '-').lower()
        if code:
            packs[code] = {'_meta': meta, 'strings': data['strings']}
    return packs


def available_languages(packs=None):
    loaded = packs if packs is not None else load_packs()
    codes = ['zh', 'en']
    for extra in sorted(loaded):
        if extra not in codes:
            codes.append(extra)
    return codes


def language_from_tag(tag, packs=None):
    if not isinstance(tag, str) or not tag.strip():
        return 'zh'
    tag = tag.strip().split(':', 1)[0].split('.', 1)[0].split('@', 1)[0]
    if not tag or tag.lower() in ('c', 'posix', 'und', 'unknown'):
        return 'zh'
    if re.match(r'^(?:(?:zh|zho|chi|cmn|yue)(?:[-_]|$)|chinese(?:\s|_|$))', tag, re.I):
        return 'zh'
    if not re.fullmatch(r'[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{1,8})*', tag):
        return 'zh'
    loaded = packs if packs is not None else load_packs()
    norm = tag.replace('_', '-').lower()
    if norm in loaded and norm not in ('zh', 'en'):
        return norm
    primary = norm.split('-', 1)[0]
    if primary in loaded and primary not in ('zh', 'en'):
        return primary
    return 'en'


def _windows_language(packs=None):
    # LANGID's primary language is in the low ten bits. This reads the UI
    # language rather than the user's date/number formatting locale.
    langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    if not langid:
        return None
    primary = langid & 0x3ff
    mapped = _WIN_LANGIDS.get(primary)
    if mapped == 'zh':
        return 'zh'
    if mapped:
        loaded = packs if packs is not None else load_packs()
        if mapped in loaded:
            return mapped
    return 'en'


def _mac_language():
    # The first preferred language is the system UI preference. Avoid shelling
    # out and do not confuse the separate region setting with the UI language.
    core = ctypes.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
    core.CFLocaleCopyPreferredLanguages.restype = ctypes.c_void_p
    core.CFArrayGetCount.argtypes = [ctypes.c_void_p]
    core.CFArrayGetCount.restype = ctypes.c_long
    core.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
    core.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
    core.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
    core.CFStringGetCString.restype = ctypes.c_bool
    core.CFRelease.argtypes = [ctypes.c_void_p]
    languages = core.CFLocaleCopyPreferredLanguages()
    if not languages:
        return None
    try:
        if not core.CFArrayGetCount(languages):
            return None
        value = core.CFArrayGetValueAtIndex(languages, 0)
        buffer = ctypes.create_string_buffer(1024)
        if not value or not core.CFStringGetCString(value, buffer, len(buffer), 0x08000100):
            return None
        return buffer.value.decode('utf-8')
    finally:
        core.CFRelease(languages)


def system_language(packs=None):
    override = os.environ.get('BB10_VOLTE_LANG', '').strip()
    if override:
        return language_from_tag(override, packs=packs)
    try:
        if sys.platform == 'win32':
            return language_from_tag(_windows_language(packs=packs), packs=packs)
        if sys.platform == 'darwin':
            return language_from_tag(_mac_language(), packs=packs)
        for name in ('LC_ALL', 'LC_MESSAGES', 'LANGUAGE', 'LANG'):
            if os.environ.get(name):
                return language_from_tag(os.environ[name], packs=packs)
        return language_from_tag(locale.getlocale(locale.LC_MESSAGES)[0], packs=packs)
    except Exception:
        return 'zh'


PACKS = load_packs()
LANGUAGE = system_language(PACKS)


def tr(text):
    """Translate a presentation string, keeping unknown user content intact."""
    if LANGUAGE == 'zh':
        return text
    en_text = ENGLISH.get(text, text)
    if LANGUAGE == 'en':
        en_pack = (PACKS.get('en') or {}).get('strings') or {}
        return en_pack.get(en_text, en_text)
    pack = (PACKS.get(LANGUAGE) or {}).get('strings') or {}
    translated = pack.get(en_text)
    if isinstance(translated, str) and translated:
        return translated
    return en_text


def document_path(path):
    """Use an existing translated guide without changing the underlying file data."""
    path = Path(path)
    if LANGUAGE == 'zh':
        return path
    localized = path.with_name(path.stem + '.' + LANGUAGE + path.suffix)
    if localized.is_file():
        return localized
    english = path.with_name(path.stem + '.en' + path.suffix)
    return english if english.is_file() else path
