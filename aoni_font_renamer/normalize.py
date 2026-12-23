"""Optional internal display-name normalization and validated repairs."""
import io
import logging
import re
import struct

from fontTools.ttLib import TTFont

from .names import (DISPLAY_NAME_IDS, ambiguous_legacy_name, clean_display_name,
                    strip_leading_manicule, usable_style)


def empty_name_padding(font):
    """Identify redundant zero padding in a fully valid format-0 name table."""
    if font.reader is None or 'name' not in font.reader:
        return None
    raw = font.reader['name']
    if len(raw) < 6:
        return None
    version, count, offset = struct.unpack('>HHH', raw[:6])
    expected = 6 + count * 12
    if version != 0 or not expected < offset <= len(raw) or any(raw[expected:offset]):
        return None
    for index in range(count):
        length, start = struct.unpack_from('>HH', raw, 6 + index * 12 + 8)
        if offset + start + length > len(raw):
            return None
    return offset, expected


def recover_style(font, record):
    # Same ID preserves the distinction between legacy and typographic styles.
    for language in (record.langID, 0x0409, 0):
        candidates = {}
        for other in font['name'].names:
            if other is record or other.nameID != record.nameID or other.langID != language:
                continue
            if ambiguous_legacy_name(other, font['name'].names):
                continue
            try:
                value = usable_style(other.toUnicode())
            except (UnicodeError, LookupError):
                continue
            if value:
                candidates[value.casefold()] = value
        if len(candidates) == 1:
            return next(iter(candidates.values())), 'valid matching style record'
        if len(candidates) > 1:
            return 'Unknown', 'conflicting style records'
    if 'fvar' in font:
        return 'Unknown', 'variable font requires explicit style evidence'
    if 'OS/2' not in font or 'head' not in font:
        return 'Unknown', 'missing style metadata'
    os2, head = font['OS/2'], font['head']
    bold = bool(os2.fsSelection & 32)
    italic = bool(os2.fsSelection & (1 | 512))
    if (bold != bool(head.macStyle & 1) or italic != bool(head.macStyle & 2)
            or (os2.fsSelection & 64 and (bold or italic))):
        return 'Unknown', 'conflicting OS/2 and head style flags'
    if record.nameID == 2:
        value = ('Bold Italic' if italic else 'Bold') if bold else ('Italic' if italic else 'Regular')
        return value, 'consistent OS/2 and head legacy style flags'
    weights = {100: 'Thin', 200: 'ExtraLight', 300: 'Light', 400: 'Regular',
               500: 'Medium', 600: 'SemiBold', 700: 'Bold', 800: 'ExtraBold', 900: 'Black'}
    widths = {1: 'UltraCondensed', 2: 'ExtraCondensed', 3: 'Condensed', 4: 'SemiCondensed',
              5: '', 6: 'SemiExpanded', 7: 'Expanded', 8: 'ExtraExpanded', 9: 'UltraExpanded'}
    weight, width = os2.usWeightClass, os2.usWidthClass
    if weight not in weights or width not in widths or (bold and weight < 700):
        return 'Unknown', 'missing or conflicting weight/width metadata'
    # Recognizable full/PostScript suffixes must agree with the numeric weight.
    suffix_weights = {'Thin': 100, 'ExtraLight': 200, 'UltraLight': 200, 'Light': 300,
                      'Regular': 400, 'Normal': 400, 'Medium': 500, 'SemiBold': 600,
                      'DemiBold': 600, 'Bold': 700, 'ExtraBold': 800, 'UltraBold': 800,
                      'Black': 900, 'Heavy': 900}
    tokens = sorted(suffix_weights, key=len, reverse=True)
    pattern = r'(' + '|'.join(tokens) + r')(Italic|Oblique)?$'
    for other in font['name'].names:
        if other.nameID not in {4, 6} or ambiguous_legacy_name(other, font['name'].names):
            continue
        try:
            name = re.sub(r'[\s_-]', '', other.toUnicode())
        except (UnicodeError, LookupError):
            continue
        match = re.search(pattern, name, re.IGNORECASE)
        if match:
            token = next(token for token in tokens if token.casefold() == match.group(1).casefold())
            if suffix_weights[token] != weight or bool(match.group(2)) != italic:
                return 'Unknown', 'name suffix conflicts with numeric style metadata'
    parts = [widths[width], weights[weight]]
    if italic:
        if parts[-1] == 'Regular':
            parts.pop()
        parts.append('Oblique' if os2.fsSelection & 512 else 'Italic')
    return ' '.join(part for part in parts if part), 'consistent weight, width and style metadata'


def recover_zero_mac_name(record, records):
    """Recover zero-only English Mac Roman records from agreeing Windows names."""
    if (record.platformID, record.platEncID, record.langID) != (1, 0, 0):
        return None
    raw = record.toBytes()
    if not raw or any(raw):
        return None
    candidates = set()
    for other in records:
        if other.nameID != record.nameID or other.platformID != 3 or other.langID != 0x0409:
            continue
        if not other.isUnicode():
            continue
        try:
            value = other.toUnicode()
            if not value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
                continue
            if record.nameID == 6:
                if len(value) > 63 or any(not 33 <= ord(char) <= 126 or char in '[](){}<>/%' for char in value):
                    continue
            else:
                value = clean_display_name(value)
                if not value or (record.nameID in {2, 17, 22} and not usable_style(value)):
                    continue
            candidates.add(value)
        except (UnicodeError, LookupError):
            continue
    if len(candidates) != 1:
        return None
    value = next(iter(candidates))
    try:
        value.encode(record.getEncoding())
    except (UnicodeError, LookupError):
        return None
    return value


def recover_mac_directory(font, raw):
    """Repair an identifiable damaged English Mac group, never guess lost IDs."""
    from fontTools.ttLib.tables._n_a_m_e import NameRecord
    if len(raw) < 174:
        return None
    format_, count, offset = struct.unpack_from('>HHH', raw)
    if format_ != 0 or count != 14 or offset < 174 or offset > len(raw):
        return None
    headers = [struct.unpack_from('>HHHHHH', raw, 6 + index * 12) for index in range(count)]
    # Seven English Windows records paired with seven Macintosh records.
    # Intact Mac IDs 3..6 must identify the group and agree with Windows.
    if any(headers[index][:4] != (1, 0, 0, index) for index in range(3, 7)):
        return None
    if any(headers[index + 7][:4] != (3, 1, 0x0409, index) for index in range(7)):
        return None
    if any(headers[index][:3] == (1, 0, 0) for index in range(3)):
        return None  # Partial damage with intact headers needs its own policy.
    records, texts = {}, {}
    for index in range(3, 14):
        platform, encoding, language, name_id, length, start = headers[index]
        if offset + start + length > len(raw):
            return None
        record = NameRecord()
        record.platformID, record.platEncID, record.langID, record.nameID = platform, encoding, language, name_id
        record.string = raw[offset + start:offset + start + length]
        try:
            value = record.string.decode(record.getEncoding())
        except (UnicodeError, LookupError):
            return None
        allowed_controls = ('\r', '\n') if name_id == 0 else ()
        if not value.strip() or any((ord(char) < 32 and char not in allowed_controls) or ord(char) == 127 for char in value):
            return None
        records[index], texts[index] = record, value
    if any(texts[index] != texts[index + 7] for index in range(3, 7)):
        return None
    replacements = []
    for name_id in range(3):
        record = NameRecord()
        record.platformID, record.platEncID, record.langID, record.nameID = 1, 0, 0, name_id
        try:
            record.string = texts[name_id + 7].encode(record.getEncoding())
        except (UnicodeError, LookupError):
            return None
        replacements.append(record)
    font['name'].names = replacements + [records[index] for index in range(3, 14)]
    return [('name.mac.layout', 'damaged Macintosh record directory', 'rebuilt English Macintosh IDs 0, 1, 2 from matching Windows fields')] + [
        (name_id, 'unrecoverable Macintosh record', texts[name_id + 7]) for name_id in range(3)]


def normalize_internal_names(font):
    """Clean display names, preserving technical IDs and localized encodings."""
    structural_changes = []
    if font.reader is not None and 'name' in font.reader:
        raw = font.reader['name']
        if len(raw) >= 6:
            _, count, offset = struct.unpack_from('>HHH', raw)
            broken = len(raw) < 6 + count * 12
            if not broken:
                for index in range(count):
                    length, start = struct.unpack_from('>HH', raw, 6 + index * 12 + 8)
                    if offset + start + length > len(raw):
                        broken = True
                        break
            if broken:
                structural_changes = recover_mac_directory(font, raw)
                if structural_changes is None:
                    logging.getLogger('fontTools').warning('Damaged name table preserved; internal edits skipped to avoid metadata loss')
                    return []
    padding = empty_name_padding(font)
    changes = []
    usable_ids = set()
    for record in font['name'].names:
        if record.nameID in DISPLAY_NAME_IDS:
            try:
                value = record.toUnicode()
                if '\x00' not in value and clean_display_name(value):
                    usable_ids.add(record.nameID)
            except (UnicodeError, LookupError, ValueError):
                pass
    for record in font['name'].names:
        if record.nameID not in DISPLAY_NAME_IDS | {6}:
            continue
        recovered = recover_zero_mac_name(record, font['name'].names)
        if recovered is not None:
            original = record.toUnicode()
            changes.append((record, original, recovered, recovered.encode(record.getEncoding())))
            print(f'MAC NAME RECOVERY: NAME ID {record.nameID}: {original!r} -> {recovered!r}; matching Windows English record')
            continue
        if record.nameID not in DISPLAY_NAME_IDS and not (record.toBytes() and not any(record.toBytes())):
            continue
        try:
            original = record.toUnicode()
        except (UnicodeError, LookupError):
            logging.getLogger('fontTools').warning('Undecodable internal name record %s preserved', record.nameID)
            continue
        if '\x00' in original:
            logging.getLogger('fontTools').warning(
                'Corrupt internal name with null characters preserved: nameID=%s platform=%s encoding=%s language=0x%04X',
                record.nameID, record.platformID, record.platEncID, record.langID)
            continue
        if ambiguous_legacy_name(record, font['name'].names):
            logging.getLogger('fontTools').warning(
                'Ambiguous legacy name encoding preserved: nameID=%s platform=%s encoding=%s language=0x%04X',
                record.nameID, record.platformID, record.platEncID, record.langID)
            continue
        if not original.strip():
            continue  # Optional fields may legitimately be empty.
        marker_only_style = record.nameID in {2, 17, 22} and original.strip() == '☞'
        cleaned = '' if marker_only_style else clean_display_name(original)
        if record.nameID in {2, 17, 22} and cleaned.casefold() != 'unknown' and not usable_style(cleaned):
            cleaned, reason = recover_style(font, record)
            try:
                cleaned.encode(record.getEncoding())
            except (UnicodeError, LookupError):
                cleaned, reason = 'Unknown', 'recovered style cannot be encoded in this record'
            print(f'STYLE RECOVERY: NAME ID {record.nameID}: {original!r} -> {cleaned!r}; {reason}')
        if not cleaned:
            if record.nameID in usable_ids:
                # Preserve a broken localized record when another name is usable.
                continue
            raise ValueError('Normalization would leave an empty internal name')
        if cleaned != original:
            # Validate every record before modifying any of them.
            changes.append((record, original, cleaned, cleaned.encode(record.getEncoding())))
    for record, _, _, encoded in changes:
        record.string = encoded
    result = structural_changes + [(record.nameID, old, new) for record, old, new, _ in changes]
    if padding is not None:
        old, new = padding
        result.append(('name.layout', f'stringOffset={old}; {old-new} zero padding bytes',
                       f'stringOffset={new}; no padding'))
    if 'CFF ' in font:
        for top in font['CFF '].cff.topDictIndex:
            for field in ('FamilyName', 'FullName'):
                original = getattr(top, field, None)
                if isinstance(original, str):
                    cleaned = strip_leading_manicule(original)
                    if cleaned != original:
                        setattr(top, field, cleaned)
                        result.append((f'CFF.{field}', original, cleaned))
    return result


def normalized_bytes(original):
    with TTFont(io.BytesIO(original), recalcTimestamp=False) as font:
        if not normalize_internal_names(font):
            return original
        if 'DSIG' in font:
            del font['DSIG']
        output = io.BytesIO()
        font.save(output)
        return output.getvalue()


def backup_path(path):
    return path.parent / 'BAK' / (path.name + '.original.bak')
