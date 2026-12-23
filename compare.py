# /// script
# requires-python = ">=3.12"
# dependencies = ["uharfbuzz==0.57.0", "tree-sitter==0.27.0"]
# ///
"""Compares the font with Blood's own grammar, character by character.

    uv run compare.py path/to/blood      every .blood file in a checkout of github.com/anomalyco/blood
    uv run compare.py --line 'let a = 1' one line, with the color of each character below it

The grammar for tree-sitter comes from the same checkout and is built on first use, with bunx and a C compiler.

Both have to agree on what is a comment, a string, a number, a keyword, or none of them. Types, functions and attributes
count as none: the grammar knows them from the syntax around them, the font only from how they are written. A browser
hands the font one line at a time, so lines inside of a string over several lines are left out and counted.
"""

import ctypes
import shutil
import subprocess
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import uharfbuzz as hb

ROOT = Path(__file__).parent
BUILD = ROOT / "build"
KINDS = {
    "comment": "comment", "comment.doc": "comment",
    "string": "string", "string.escape": "string", "string.special": "string",
    "number": "number", "boolean": "number", "variable.special": "number",
    "keyword": "keyword",
}  # fmt: skip
OTHER = "type type.builtin constructor variant function function.call attribute".split()
SIGNS = {"comment": "/", "string": '"', "escape": "$", "number": "0", "type": "T", "call": "f", "attribute": "@", "operator": "-", "keyword": "K"}

shaper = hb.Font(hb.Face(hb.Blob.from_file_path(str(ROOT / "fonts/BloodMono.ttf"))))


def colors(line: str) -> list[str]:
    """What the font makes of a line, one color for each character."""
    buffer = hb.Buffer()
    buffer.add_str(line)
    buffer.guess_segment_properties()
    hb.shape(shaper, buffer)
    return [shaper.glyph_to_string(g.codepoint).partition(".")[2].rstrip("1234") for g in buffer.glyph_infos]


def build_grammar(blood: Path) -> None:
    source = BUILD / "tree-sitter"
    if (BUILD / "grammar.so").exists():
        return
    shutil.copytree(blood / "editors/tree-sitter", source, dirs_exist_ok=True)
    subprocess.run(["bunx", "tree-sitter-cli@0.25.10", "generate"], cwd=source, check=True)
    files = ["src/parser.c", "src/scanner.c"]
    subprocess.run(["/usr/bin/cc", "-O2", "-shared", "-fPIC", "-I", "src", "-o", "../grammar.so", *files], cwd=source, check=True)


def load_grammar() -> None:
    global parser, query, QueryCursor
    from tree_sitter import Language, Parser, Query, QueryCursor

    library = ctypes.CDLL(str(BUILD / "grammar.so")).tree_sitter_blood
    library.restype = ctypes.c_void_p
    capsule = ctypes.pythonapi.PyCapsule_New
    capsule.restype, capsule.argtypes = ctypes.py_object, [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p]
    language = Language(capsule(library(), b"tree_sitter.Language", None))
    parser = Parser(language)
    query = Query(language, (BUILD / "tree-sitter/queries/highlights.scm").read_text())


def compare(path: str):
    source = Path(path).read_bytes()
    tree = parser.parse(source)
    if tree.root_node.has_error:
        return None
    found = [(n.start_byte, n.end_byte, KINDS.get(name, ""), n) for name, nodes in QueryCursor(query).captures(tree.root_node).items() if name in KINDS or name in OTHER for n in nodes]
    nodes = [tree.root_node]
    while nodes:  # the grammar calls "${code}" a string, but not the code in it
        node = nodes.pop()
        nodes += node.children
        if node.type == "interpolation_expression":
            found.append((node.start_byte + 2, node.end_byte - 1, "", node))
    wanted, several_lines = [""] * len(source), bytearray(len(source))
    for start, end, kind, node in sorted(found, key=lambda f: (f[0], -f[1])):
        wanted[start:end] = [kind] * (end - start)
        if kind == "string" and node.start_point[0] != node.end_point[0]:
            several_lines[start:end] = b"\1" * (end - start)

    counts, start = Counter(), 0
    for raw in source.split(b"\n"):
        end = start + len(raw)
        counts["lines"] += 1
        if any(several_lines[start:end]) or not raw.isascii():
            counts["lines left out"] += 1
        else:
            for char, color, kind in zip(raw.decode(), colors(raw.decode()), wanted[start:end]):
                if char != " ":
                    color = {"escape": "string"}.get(color, color if color in KINDS.values() else "")
                    counts[kind or "none", color or "none"] += 1
        start = end + 1
    return counts


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--line":
        print(sys.argv[2], "".join(SIGNS.get(c, " ") for c in colors(sys.argv[2])), sep="\n")
        return
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    blood = Path(sys.argv[1])
    build_grammar(blood)
    files = sorted(str(p) for p in blood.rglob("*.blood") if p.is_file())
    counts, refused = Counter(), 0
    with ProcessPoolExecutor(initializer=load_grammar) as pool:
        for result in pool.map(compare, files, chunksize=8):
            refused += result is None
            counts += result or Counter()

    pairs = {k: n for k, n in counts.items() if isinstance(k, tuple)}
    total, equal = sum(pairs.values()), sum(n for (a, b), n in pairs.items() if a == b)
    print(f"{len(files) - refused:,} files, {refused} more that the grammar can't read")
    print(f"{counts['lines']:,} lines, {counts['lines left out']:,} left out")
    print(f"{total:,} characters, {total - equal:,} differ: {100 * equal / total:.3f} % agree")
    for kind in ("comment", "string", "number", "keyword", "none"):
        there = sum(n for (a, _), n in pairs.items() if a == kind)
        print(f"  {kind:8} {there:>11,}  {100 * pairs[kind, kind] / there:.3f} %")


if __name__ == "__main__":
    main()
