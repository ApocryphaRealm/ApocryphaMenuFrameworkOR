#!/usr/bin/env python3
"""
glyph_coverage_check.py - the package gate's glyph row (amf-every-translation-character-has-a-glyph) for the
Oblivion Remastered framework.

    python tools/glyph_coverage_check.py        (no arguments; exit 0 = PASS, 1 = FAIL; GLYPH_CHECK_VERBOSE=1 prints every check)

Written 2026-12-05 for this repo. The Skyrim framework's check compiles include/GlyphCore.h (rules it shares with its
renderer) into real ImGui atlases; this framework has no GlyphCore.h - its rules live in src/Renderer.cpp BuildFonts -
so this check reads the faces that function loads and applies the same rules to their character maps:

  * the ranges: Default (U+0020-U+00FF), the built-in ranges of the framework's language, and EVERY character of the
    loaded translation text (strings::AllText) - so a character is in the ranges by construction, and what can fail is
    the FACE: the first of kFontCandidates that exists (Segoe UI, Calibri, Trebuchet), with, for any language but
    English, the first existing face of the language's CJK fallback list merged in (MergeMode adds what is missing);
  * for each of the eleven languages, every character of its translation file and of the English file (the fallback
    the loader fills missing keys from) must be in the primary face or the merged face;
  * the script is there: Latin Extended-A (Polish, Czech), Cyrillic (Russian), Hangul syllables (Korean), kana and a
    CJK ideograph (Japanese, Chinese);
  * the atlas can fit: at the largest size (16 px x 2 for 4K x 2.5 text scale = 80 px) the glyphs' cells, at a lower
    bound of (px + 2)^2 each, must not exceed one 16384 x 16384 texture (the D3D12 limit). This is a lower bound, not
    a packed atlas: a pass says the atlas is not provably too big, a fail says it certainly is.

The faces are read from C:\\Windows\\Fonts with fontTools; a face that is missing is skipped as BuildFonts skips it.
Keep the face lists below in step with src/Renderer.cpp (kFontCandidates and the cjk[] list in BuildFonts).
"""
import os
import sys

try:
    from fontTools.ttLib import TTFont, TTCollection
except Exception as e:  # fails closed: a check that cannot read the faces must not pass
    print("FAIL: glyph coverage: fontTools is not importable (%s) - pip install fonttools" % e)
    sys.exit(1)

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
TR_DIR = os.path.join(REPO, "dist", "OblivionRemastered", "Binaries", "Win64", "OBSE", "Plugins", "ApocryphaMenuFramework",
                      "Translations")
FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
LANGS = ["english", "chinese", "czech", "french", "german", "italian", "japanese", "korean", "polish", "russian", "spanish"]

# src/Renderer.cpp kFontCandidates
PRIMARY = ["segoeui.ttf", "calibri.ttf", "trebuc.ttf"]


def cjk_list(lang):
    # src/Renderer.cpp BuildFonts cjk[]: the language's preferred two, then every CJK/Hangul face Windows ships
    first = {"japanese": ["meiryo.ttc", "YuGothM.ttc"], "korean": ["malgun.ttf", "malgunbd.ttf"]}.get(lang, ["msyh.ttc", "simsun.ttc"])
    return first + ["msyh.ttc", "meiryo.ttc", "malgun.ttf", "YuGothM.ttc", "msgothic.ttc", "simsun.ttc"]


# Dear ImGui 1.90 built-in ranges, as glyph counts (imgui_draw.cpp GetGlyphRanges*)
BUILTIN = {
    "japanese": 256 + 16 + 240 + 2999,
    "korean": 51 + 11172,
    "chinese": 256 + 16 + 240 + 2500,
    "russian": 304 + 32 + 96,
}
SCRIPT_PROBES = {
    "polish": [0x0105, 0x0142, 0x017C], "czech": [0x010D, 0x0159, 0x016F],
    "russian": [0x0416, 0x044F, 0x0451], "korean": [0xAC00, 0xD55C, 0xD7A3],
    "japanese": [0x3042, 0x30A2, 0x6C34], "chinese": [0x6C34, 0x4E2D, 0x3002],
}
MAX_PX = 16 * 2 * 2.5
TEX_LIMIT = 16384

_cmaps = {}


def cmap_of(name):
    if name in _cmaps:
        return _cmaps[name]
    path = os.path.join(FONTS, name)
    cps = None
    if os.path.isfile(path):
        cps = set()
        if name.lower().endswith(".ttc"):
            fonts = [TTCollection(path, lazy=True).fonts[0]]   # ImGui loads face index 0 of a collection
        else:
            fonts = [TTFont(path, lazy=True)]
        for f in fonts:
            cps |= set(f.getBestCmap() or {})
    _cmaps[name] = cps
    return cps


def first_existing(names):
    for n in names:
        c = cmap_of(n)
        if c is not None:
            return n, c
    return None, None


def values(lang):
    path = os.path.join(TR_DIR, "ApocryphaMenuFramework_%s.txt" % lang)
    raw = open(path, "rb").read()
    if raw[:2] != b"\xff\xfe":
        raise SystemExit("FAIL: glyph coverage: %s is not UTF-16 LE with a BOM" % path)
    out = set()
    for line in raw[2:].decode("utf-16-le").splitlines():
        if "\t" in line:
            out |= set(line.split("\t", 1)[1])
    return out


def main():
    verbose = bool(os.environ.get("GLYPH_CHECK_VERBOSE"))
    passed = failed = 0

    def check(ok, what):
        nonlocal passed, failed
        if ok:
            passed += 1
        else:
            failed += 1
        if verbose or not ok:
            print(("PASS " if ok else "FAIL ") + what)

    pname, primary = first_existing(PRIMARY)
    check(primary is not None, "a primary face exists (%s)" % ", ".join(PRIMARY))
    if primary is None:
        print("glyph_coverage_check: %d of %d passed" % (passed, passed + failed))
        return 1
    english = values("english")
    for lang in LANGS:
        mname, merged = (None, set()) if lang == "english" else first_existing(cjk_list(lang))
        merged = merged or set()
        have = primary | merged
        text = values(lang) | english
        missing = sorted(c for c in text if ord(c) >= 0x20 and ord(c) not in have and ord(c) != 0xFEFF)
        check(not missing, "%s: every translation character has a glyph in %s%s%s" % (
            lang, pname, " + " + mname if mname else "",
            "" if not missing else " - missing " + " ".join("U+%04X" % ord(c) for c in missing[:20])))
        for cp in SCRIPT_PROBES.get(lang, []):
            check(cp in have, "%s: the script's U+%04X is drawable" % (lang, cp))
        glyphs = 224 + BUILTIN.get(lang, 0) + len([c for c in text if ord(c) > 0xFF])
        area = glyphs * (MAX_PX + 2) ** 2
        check(area <= TEX_LIMIT * TEX_LIMIT, "%s: %d glyphs at %.0f px need at least %.1f M px of atlas, under the %d^2 limit"
              % (lang, glyphs, MAX_PX, area / 1e6, TEX_LIMIT))
    print("glyph_coverage_check: %d of %d passed" % (passed, passed + failed))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
