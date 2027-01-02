"""着用者名から並び用の読みを推定し、五十音順のキーを作る。"""
from __future__ import annotations

import functools
import json
import unicodedata
from pathlib import Path

_DICT_PATH = Path(__file__).with_name('name_readings.json')
_DATA = json.loads(_DICT_PATH.read_text(encoding='utf-8'))
_NAMES = _DATA.get('names') or {}
_KANJI = _DATA.get('kanji') or {}
_MAX_NAME_LEN = max((len(k) for k in _NAMES), default=1)

_SMALL_KANA = str.maketrans({
    'ぁ': 'あ', 'ぃ': 'い', 'ぅ': 'う', 'ぇ': 'え', 'ぉ': 'お',
    'っ': 'つ', 'ゃ': 'や', 'ゅ': 'ゆ', 'ょ': 'よ', 'ゎ': 'わ',
    'ゕ': 'か', 'ゖ': 'け',
    'ァ': 'あ', 'ィ': 'い', 'ゥ': 'う', 'ェ': 'え', 'ォ': 'お',
    'ッ': 'つ', 'ャ': 'や', 'ュ': 'ゆ', 'ョ': 'よ', 'ヮ': 'わ',
    'ヵ': 'か', 'ヶ': 'け',
})
_IGNORE = set(' 　・･.-‐–—_/,，、。()（）[]【】「」『』')
_KATA_TO_HIRA = str.maketrans({
    **{chr(code): chr(code - 0x60) for code in range(0x30A1, 0x30F7)},
    'ヴ': 'ゔ',
    'ヵ': 'か',
    'ヶ': 'け',
})
_VOICED = {
    'か': 'が', 'き': 'ぎ', 'く': 'ぐ', 'け': 'げ', 'こ': 'ご',
    'さ': 'ざ', 'し': 'じ', 'す': 'ず', 'せ': 'ぜ', 'そ': 'ぞ',
    'た': 'だ', 'ち': 'ぢ', 'つ': 'づ', 'て': 'で', 'と': 'ど',
    'は': 'ば', 'ひ': 'び', 'ふ': 'ぶ', 'へ': 'べ', 'ほ': 'ぼ',
}
_LONG_VOWEL = {
    'あ': 'あ', 'か': 'あ', 'さ': 'あ', 'た': 'あ', 'な': 'あ', 'は': 'あ', 'ま': 'あ', 'や': 'あ', 'ら': 'あ', 'わ': 'あ', 'が': 'あ', 'ざ': 'あ', 'だ': 'あ', 'ば': 'あ', 'ぱ': 'あ',
    'い': 'い', 'き': 'い', 'し': 'い', 'ち': 'い', 'に': 'い', 'ひ': 'い', 'み': 'い', 'り': 'い', 'ぎ': 'い', 'じ': 'い', 'ぢ': 'い', 'び': 'い', 'ぴ': 'い',
    'う': 'う', 'く': 'う', 'す': 'う', 'つ': 'う', 'ぬ': 'う', 'ふ': 'う', 'む': 'う', 'ゆ': 'う', 'る': 'う', 'ぐ': 'う', 'ず': 'う', 'づ': 'う', 'ぶ': 'う', 'ぷ': 'う', 'ゔ': 'う',
    'え': 'え', 'け': 'え', 'せ': 'え', 'て': 'え', 'ね': 'え', 'へ': 'え', 'め': 'え', 'れ': 'え', 'げ': 'え', 'ぜ': 'え', 'で': 'え', 'べ': 'え', 'ぺ': 'え',
    'お': 'お', 'こ': 'お', 'そ': 'お', 'と': 'お', 'の': 'お', 'ほ': 'お', 'も': 'お', 'よ': 'お', 'ろ': 'お', 'を': 'お', 'ご': 'お', 'ぞ': 'お', 'ど': 'お', 'ぼ': 'お', 'ぽ': 'お',
}


def _kata_to_hira_char(ch):
    code = ord(ch)
    if 0x30A1 <= code <= 0x30F6:
        return chr(code - 0x60)
    if ch == 'ヴ':
        return 'ゔ'
    if ch == 'ヵ':
        return 'か'
    if ch == 'ヶ':
        return 'け'
    return ch


def _halfwidth_katakana_to_fullwidth(text):
    return unicodedata.normalize('NFKC', text or '')


def _is_hiragana(ch):
    return 'ぁ' <= ch <= 'ゖ' or ch in 'ゔゝゞ'


def _is_katakana(ch):
    return 'ァ' <= ch <= 'ヶ' or ch in 'ヴヵヶヷヸヹヺ'


def _is_kana(ch):
    return _is_hiragana(ch) or _is_katakana(ch) or ch in 'ーｰ'


def _is_kanji(ch):
    code = ord(ch)
    return (
        0x4E00 <= code <= 0x9FFF
        or 0x3400 <= code <= 0x4DBF
        or ch in '々〆'
    )


@functools.lru_cache(maxsize=16384)
def normalize_reading(value):
    """ひらがな・カタカナを同じ読みにし、濁点・小書き・長音を五十音向けに揃える。"""
    text = _halfwidth_katakana_to_fullwidth(str(value or '')).translate(_SMALL_KANA).translate(_KATA_TO_HIRA)
    if text and all(('ぁ' <= ch <= 'ゖ') or ch == 'ゔ' for ch in text):
        return text
    out = []
    for ch in text:
        if ch in _IGNORE:
            continue
        if ch in 'ゝヽ':
            if out:
                out.append(out[-1])
            continue
        if ch in 'ゞヾ':
            if out:
                prev = out[-1]
                out.append(_VOICED.get(prev, prev))
            continue
        if ch == 'ー':
            if out:
                vowel = _LONG_VOWEL.get(out[-1])
                if vowel:
                    out.append(vowel)
            continue
        if _is_hiragana(ch) or ch == 'ゔ':
            out.append(ch)
    return ''.join(out)


def _kana_run(text, start):
    i = start
    chars = []
    while i < len(text) and _is_kana(text[i]):
        chars.append(text[i])
        i += 1
    return normalize_reading(''.join(chars)), i


def estimate_reading(name):
    """名前から読みを推定する。推定できないときは空文字。"""
    text = _halfwidth_katakana_to_fullwidth(str(name or '')).strip()
    if not text:
        return ''
    i = 0
    parts = []
    last_kanji_reading = ''
    saw_kanji = False
    while i < len(text):
        ch = text[i]
        if ch in _IGNORE:
            i += 1
            continue
        if _is_kana(ch):
            reading, i = _kana_run(text, i)
            if reading:
                parts.append(reading)
            last_kanji_reading = ''
            continue
        matched = False
        limit = min(_MAX_NAME_LEN, len(text) - i)
        for length in range(limit, 0, -1):
            piece = text[i:i + length]
            reading = _NAMES.get(piece)
            if reading:
                parts.append(normalize_reading(reading))
                i += length
                last_kanji_reading = normalize_reading(reading)
                saw_kanji = True
                matched = True
                break
        if matched:
            continue
        if ch == '々' and last_kanji_reading:
            parts.append(last_kanji_reading)
            i += 1
            saw_kanji = True
            continue
        if _is_kanji(ch):
            reading = _KANJI.get(ch) or ''
            reading = normalize_reading(reading)
            if not reading:
                return ''
            parts.append(reading)
            last_kanji_reading = reading
            saw_kanji = True
            i += 1
            continue
        # 漢字・かな以外（英数字など）は読みとして使わない。
        return ''
    reading = ''.join(parts)
    if not reading:
        return ''
    if saw_kanji or any(_is_hiragana(ch) or ch == 'ゔ' for ch in reading):
        return reading
    return reading


def effective_reading(wearer):
    """フリガナがあればそれを、なければ保存済みの推定読みを使う。"""
    kana = str((wearer or {}).get('kana') or '').strip()
    if kana:
        return kana
    stored = (wearer or {}).get('kana_reading')
    if stored is None:
        return estimate_reading((wearer or {}).get('name') or '')
    return str(stored or '')


def wearer_sort_key(wearer):
    """読みの五十音、同じなら名前、それも同じなら登録が古い順。推定できない人は後ろ。"""
    reading = normalize_reading(effective_reading(wearer))
    name = str((wearer or {}).get('name') or '')
    ident = int((wearer or {}).get('id') or 0)
    if reading:
        return (0, reading, name, ident)
    return (1, '', name, ident)


def sort_wearers(rows):
    return sorted(rows or [], key=wearer_sort_key)
