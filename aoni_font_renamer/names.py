"""Font name selection, decoding, transliteration and portable filename rules."""
import io
import re
import unicodedata

from anyascii import anyascii
import cchardet as chardet
from fontTools.ttLib import TTFont

PREFERRED_IDS = ((3, 10, 0x0409), (3, 1, 0x0409), (3, 0, 0x0409),
                 (3, 1, 0x0C04), (3, 1, 0x0804), (3, 1, 0x0404),
                 (3, 1, 0x0411), (1, 0, 0))
PREFERRED_NAME_IDS = (4, 6, 16, 1)
SINGLE_FONT_SUFFIXES = {'.ttf', '.otf', '.woff', '.woff2'}
FONT_SUFFIXES = SINGLE_FONT_SUFFIXES | {'.ttc', '.otc'}
DISPLAY_NAME_IDS = {1, 2, 4, 16, 17, 18, 21, 22}


def strip_leading_manicule(name):
    stripped = name.lstrip()
    # CFF strings can expose UTF-8 bytes through a Latin-1 representation.
    markers = ('☞', '\u00e2\u0098\u009e', '\u00e2\u02dc\u017e')
    changed = False
    while True:
        marker = next((m for m in markers if stripped.startswith(m)), None)
        if marker is None:
            break
        changed = True
        stripped = stripped[len(marker):].lstrip()
    return stripped if changed and stripped else name


def ambiguous_legacy_name(record, records):
    """Do not edit mislabeled Mac Roman bytes alongside native Unicode names."""
    if record.platformID != 1 or record.platEncID != 0 or not any(byte >= 128 for byte in record.toBytes()):
        return False
    for other in records:
        if other.platformID == 1 or other.nameID != record.nameID:
            continue
        try:
            text = other.toUnicode()
        except (UnicodeError, LookupError):
            continue
        if any(ord(char) > 0x02FF for char in text):
            return True
    return False


def clean_display_name(value):
    """Normalize display text without applying filesystem punctuation rules."""
    value = strip_leading_manicule(value)
    value = re.sub(r'\s+', ' ', value)
    return re.sub(r'[\x00-\x1f\x7f]', '', value).strip()


def usable_style(value):
    if '\x00' in value:
        return None
    value = clean_display_name(value)
    return value if any(char.isalnum() for char in value) and value.casefold() != 'unknown' else None


def decoded_name_with_quality(record):
    """Declared-encoding names outrank guesses, including longer guesses."""
    try:
        value = record.toUnicode().strip()
        if '\x00' in value:
            raise ValueError('Corrupt name contains null characters')
        return value, True
    except (UnicodeError, LookupError):
        raw = record.toBytes()
        encoding = chardet.detect(raw)['encoding']
        if not encoding:
            raise ValueError('Cannot decode font name')
        return raw.decode(encoding).strip(), False


def decode_name(record):
    return decoded_name_with_quality(record)[0]


def get_current_family_name(table):
    for name_id in PREFERRED_NAME_IDS:
        records = []
        for record in table.names:
            if record.nameID == name_id:
                try:
                    value, reliable = decoded_name_with_quality(record)
                    clean_name(value)  # Ignore placeholder records such as "????".
                    records.append((record, value, reliable))
                except (UnicodeError, LookupError, ValueError):
                    continue
        # An encoding guess can produce plausible-looking Latin symbols and
        # win the old longest-name heuristic over a valid localized record.
        reliable_records = [(record, value) for record, value, reliable in records if reliable]
        records = reliable_records or [(record, value) for record, value, _ in records]
        names = [name for _, name in records]
        latin_names = {name for name in names if not has_non_latin_letters(name)}
        native_names = []
        for record, name in records:
            if not has_non_latin_letters(name):
                continue
            # Some old fonts put ASCII bytes in a Unicode record. They decode
            # into spurious CJK characters. Trust the matching valid Latin record.
            raw_latin = record.toBytes().decode('ascii', errors='replace').strip()
            if record.isUnicode() and raw_latin in latin_names:
                continue
            native_names.append(name)
        if native_names:
            return sorted(native_names, key=lambda value: (len(value), value))[-1]
        for platform, encoding, language in PREFERRED_IDS:
            for record, value in records:
                if (record.platformID, record.platEncID, record.langID) == (platform, encoding, language) and value:
                    return value
        names = [name for name in names if name]
        if names:
            return sorted(names, key=len)[-1]
    raise ValueError('No usable internal font name')


def get_font_name(font):
    return get_current_family_name(font['name'])


def clean_name(name):
    name = strip_leading_manicule(name)
    # Reject placeholder-only records before generating a portable filename.
    if not re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', name).strip(' .'):
        raise ValueError('Internal name is empty after filename cleanup')
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '-', name)
    name = re.sub(r'\s+', ' ', name).strip(' .')
    if not name:
        raise ValueError('Internal name is empty after filename cleanup')
    if re.match(r'^(CON|PRN|AUX|NUL|COM[1-9¹²³]|LPT[1-9¹²³])(?:\.|$)', name, re.I):
        name = '_' + name
    return name


def has_non_latin_letters(name):
    return any(c.isalpha() and 'LATIN' not in unicodedata.name(c, '') for c in name)


def filename_stem(name, transliterate=True):
    original = clean_name(name)
    if transliterate and has_non_latin_letters(original):
        try:
            latin = clean_name(anyascii(original))
        except ValueError:
            latin = original
        if latin != original:
            native = truncate_name(original, 86)
            latin = truncate_name(latin, 180 - len(native.encode('utf-16-le')) // 2 - 3)
            stem = f'{latin} [{native}]'
        else:
            stem = original
    else:
        stem = original
    while len(stem.encode('utf-16-le')) // 2 > 180:
        stem = stem[:-1]
    return portable_stem(stem.rstrip(' .'), 180, 235)


def truncate_name(value, limit):
    while len(value.encode('utf-16-le')) // 2 > limit:
        value = value[:-1]
    return value.rstrip(' .')


def fit_stem(value, limit):
    """Shorten a bilingual stem without cutting its native-name brackets."""
    if value.endswith(']') and ' [' in value:
        latin, native = value.rsplit(' [', 1)
        native = truncate_name(native[:-1], max(1, (limit - 3) // 2))
        latin = truncate_name(latin, limit - len(native.encode('utf-16-le')) // 2 - 3)
        return f'{latin} [{native}]'
    return truncate_name(value, limit)


def portable_stem(value, utf16_limit, utf8_limit):
    """Respect Windows UTF-16 and POSIX byte limits, reserving backup space."""
    limit = utf16_limit
    result = fit_stem(value, limit)
    while len(result.encode('utf-8')) > utf8_limit:
        limit -= 1
        if limit < 4:
            raise ValueError('Not enough filename space for this collision suffix')
        result = fit_stem(value, limit)
    return result


def identification_metadata(data, transliterate=True):
    """Optional descriptive fields; missing or damaged metadata is harmless."""
    result = {}
    try:
        with TTFont(io.BytesIO(data), lazy=True) as font:
            for key, ids in (('style', (17, 2)), ('version', (5,)),
                             ('maker', (8,)), ('postscript', (6,)), ('id', (3,))):
                for name_id in ids:
                    records = [r for r in font['name'].names if r.nameID == name_id]
                    records.sort(key=lambda r: (r.langID != 0x0409, r.platformID != 3,
                                               r.platformID, r.platEncID, r.langID))
                    for record in records:
                        try:
                            value = decode_name(record)
                            if key == 'version':
                                match = re.search(r'(?i)\b(?:version\s*)?(\d+(?:\.\d+)+)', value)
                                value = 'v' + match.group(1) if match else value
                            result[key] = portable_stem(filename_stem(value, transliterate), 70, 70)
                            break
                        except (UnicodeError, LookupError, ValueError):
                            continue
                    if key in result:
                        break
            if 'OS/2' in font:
                result['weight'] = f'weight {font["OS/2"].usWeightClass}'
                result['width'] = f'width {font["OS/2"].usWidthClass}'
    except Exception:
        pass
    return result
