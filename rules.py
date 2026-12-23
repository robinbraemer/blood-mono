"""The syntax of Blood as OpenType substitutions.

A font can replace a letter depending on the letters around it. A letter that was replaced already counts as its
replacement, so state can travel along a line: `"` becomes `quote.text`, and whatever follows a `.text` letter becomes
`.text` too, until the closing quote. That is a state machine, and MACHINE below is its table.

Glyphs are named after their character and what is known about it: `g0061` is a plain `a`, `g0061.text` an `a` inside a
string, `g0061.string` one that is colored as a string.
"""


from string import ascii_lowercase, ascii_uppercase, digits, hexdigits

LETTERS = ascii_lowercase + ascii_uppercase + "_"
WORD = LETTERS + digits
OPERATORS = "+-*/%&|^!~=<>?"
BLEEDING = ascii_lowercase + "_"
VARIANTS = 4  # sets of drops for each letter

# The state a character can be in while a line is read, and the color it gets in the end. None is code, which is
# colored word by word afterwards.
STATES = {
    "text": "string", "closed": "string",
    "backslash": "escape", "escaped": "escape", "unicode": "escape", "hex1": "escape", "hex2": "escape", "dollar": "escape",
    "name": "escape",  # "$name"
    "open": "escape", "hole_start": "escape", "hole": None, "hole_end": "escape",  # "${hole}"
    "hole_text": "string", "hole_backslash": "escape", "hole_escaped": "escape", "hole_closed": "string",  # "${"text"}"
    "brace": None, "brace_end": None,  # "${ { brace } }"
    "brace_text": "string", "brace_backslash": "escape", "brace_escaped": "escape", "brace_closed": "string",
    "bytes_prefix": "string", "bytes": "string", "bytes_backslash": "escape",  # b"bytes"
    "raw_prefix": "string", "raw": "string",  # r"raw"
    "hashed_prefix": "string", "hashed": "string", "hashed_quote": "string",  # r#"hashed"#
}

ANY = None
IN_STRING = "text escaped name hole_end"
IN_HOLE = "hole hole_start hole_closed brace_end"

# After a character in one of these states, this character, if these follow, gets this state. The first match wins.
MACHINE = [
    ("comment", ANY, [], "comment"),
    ("backslash", "u", ["{"], "unicode"), ("unicode", "}", [], "escaped"), ("unicode", ANY, [], "unicode"),
    ("backslash", "x", [hexdigits, hexdigits], "hex1"), ("hex1", hexdigits, [], "hex2"), ("hex2", hexdigits, [], "escaped"),
    ("backslash", ANY, [], "escaped"),
    ("dollar", "$", [], "escaped"),
    ("open", "{", [], "hole_start"),
    ("name", WORD, [], "name"),
    (IN_STRING, '"', [], "closed"), (IN_STRING, "\\", [], "backslash"),
    (IN_STRING, "$", ["$"], "dollar"), (IN_STRING, "$", ["{"], "open"), (IN_STRING, "$", [LETTERS], "name"),
    (IN_STRING, ANY, [], "text"),

    ("bytes_backslash", ANY, [], "bytes"),
    ("bytes", '"', [], "closed"), ("bytes", "\\", [], "bytes_backslash"), ("bytes", ANY, [], "bytes"),

    ("hole_backslash", ANY, [], "hole_escaped"),
    ("hole_text hole_escaped", '"', [], "hole_closed"), ("hole_text hole_escaped", "\\", [], "hole_backslash"),
    ("hole_text hole_escaped", ANY, [], "hole_text"),
    ("brace_backslash", ANY, [], "brace_escaped"),
    ("brace_text brace_escaped", '"', [], "brace_closed"), ("brace_text brace_escaped", "\\", [], "brace_backslash"),
    ("brace_text brace_escaped", ANY, [], "brace_text"),
    ("brace brace_closed", "}", [], "brace_end"), ("brace brace_closed", '"', [], "brace_text"), ("brace brace_closed", ANY, [], "brace"),
    (IN_HOLE, "}", [], "hole_end"), (IN_HOLE, "{", [], "brace"), (IN_HOLE, '"', [], "hole_text"), (IN_HOLE, ANY, [], "hole"),

    ("hashed_quote", "#", [], "closed"), ("hashed", '"', ["#"], "hashed_quote"), ("hashed", ANY, [], "hashed"),
    ("hashed_prefix", "#", [], "hashed_prefix"), ("hashed_prefix", '"', [], "hashed"),
    ("raw_prefix", '"', [], "raw"), ("raw", '"', [], "closed"), ("raw", ANY, [], "raw"),
    ("bytes_prefix", '"', [], "bytes"),
]  # fmt: skip

# The same from plain code, where nothing came before.
START = [("r", ['"'], "raw_prefix"), ("r", ["#", '"'], "hashed_prefix"), ("bc", ['"'], "bytes_prefix"), ('"', [], "text")]

KEYWORDS = """fn struct enum trait impl const pub priv mut move linear shareable extern dyn if else match loop while for in
    continue return break try catch defer errdefer provide let requires ensures needs fails where is assert fail quote
    namespace service layer bundle type test prop view default from fork all race race_ok scope with_timeout""".split()
CONSTANTS = "true false self".split()
SCALARS = "bool str u8 u16 u32 u64 i8 i16 i32 i64 f16 f32 f64 simd buf".split()

# Words that are ordinary names unless one of these follows.
ONLY_BEFORE = {
    **dict.fromkeys("service layer bundle type default".split(), [[" ", WORD + "@"]]),
    **dict.fromkeys("fork all race race_ok".split(), [[" ", "{"]]),
    "view": [[" ", WORD + "@"], [" ", "["]],
    "from": [[" ", WORD + "@"], [" ", "{"]],
    "test": [[" ", '"']],
    "prop": [[" ", '"']],
    "scope": [[" ", "{"], ["(", "m", "a", "x"]],
    "with_timeout": [["("]],
}
# Words that are also used as names of fields and variables: `needs: []`, `quote.len()`.
ALSO_NAMES = "needs fails linear shareable requires ensures where quote assert layer service type from default".split()


def glyph(char: str, state: str = "") -> str:
    return f"g{ord(char):04x}" + (f".{state}" if state else "")


def group(names) -> str:
    return f"[{' '.join(names)}]"


def one_of(chars: str, *states: str) -> str:
    return group(glyph(c, s) for s in states or [""] for c in chars)


def lookup(name: str, rules: list[str]) -> str:
    return f"lookup {name} {{\n" + "".join(f"  {r};\n" for r in rules) + f"}} {name};\n"


def recolor(chars: str, color: str, before: str = "", after: str = "", state: str = "") -> str:
    """One of these characters gets this color, if the characters before and after it fit."""
    return f"sub {before} {one_of(chars, state)}' {after} by {one_of(chars, color)}"


def spread(chars: str, color: str) -> str:
    """The color of a letter goes on to the rest of its word."""
    return recolor(WORD, color, before=one_of(chars, color))


def machine_glyphs(charset: str) -> list[tuple[str, str]]:
    """Every character in every state the machine can bring it into."""
    reached = [(c, state) for _, chars, _, state in MACHINE if state != "comment" for c in chars or charset]
    return sorted({*reached, *((c, state) for chars, _, state in START for c in chars)})


def read_line(charset: str) -> list[str]:
    reached = machine_glyphs(charset) + [(c, "comment") for c in charset]
    rules = []
    for before, chars, after, state in MACHINE:
        chars, before = chars or charset, before.split()
        context = group(glyph(c, s) for c, s in reached if s in before)
        rules.append(recolor(chars, state, context, " ".join(one_of(c) for c in after)))

    def literal(*parts: str) -> str:
        return "sub " + " ".join(f"{one_of(p)}' lookup TO_STRING" for p in parts)

    rules.append(recolor("/", "comment", after=glyph("/")))
    rules.append(" ".join(["sub", *[f"{glyph(chr(34))}' lookup TO_CLOSED"] * 3]))  # """ begins or ends a block of lines
    rules += [literal("'", "\\", "u", "{", *[hexdigits] * n, "}", "'") for n in range(1, 7)]
    rules += [literal("'", "\\", "x", hexdigits, hexdigits, "'"), literal("'", "\\", charset, "'"), literal("'", charset, "'")]
    rules.append(f"ignore sub {one_of(WORD)} {one_of('rbc')}'")
    rules += [recolor(chars, state, after=" ".join(one_of(c) for c in after)) for chars, after, state in START]
    return rules


def words() -> list[str]:
    """Whole words, the longest first, so that `in` never wins against `inline`."""

    def paint(word: str, color: str) -> str:
        return " ".join(f"{glyph(c)}' lookup TO_{color.upper()}" for c in word)

    colors = [(w, "keyword") for w in KEYWORDS] + [(w, "number") for w in CONSTANTS] + [(w, "type") for w in SCALARS]
    rules = [f"ignore sub {one_of(WORD + '#')} {one_of(ascii_lowercase)}'"]
    for word, color in sorted(colors, key=lambda w: -len(w[0])):
        marked = " ".join(glyph(c) + "'" for c in word)
        rules.append(f"ignore sub {marked} {one_of(WORD)}")
        if color == "keyword":
            rules.append(f"ignore sub {marked} {one_of(':,.)' if word in ALSO_NAMES else ':')}")
        if word not in ONLY_BEFORE:
            rules.append(f"sub {glyph('.')} {glyph('.')} {paint(word, color)}")  # a range: `0..self`
        rules.append(f"ignore sub {glyph('.')} {marked}")  # a field: `a.type`
        for after in ONLY_BEFORE.get(word, [[]]):
            follows = [glyph(c, "string") if c == '"' else one_of(c) for c in after]
            rules.append(f"sub {paint(word, color)} {' '.join(follows)}")
    return rules


def feature_code(charset: str, glyphs: list[str]) -> str:
    """Everything above as OpenType feature code. The lookups run in this order, each over the whole line."""
    number_before = one_of(WORD + ".+-", "number")
    exponent = f"{one_of(digits, 'number')} {one_of('eE', 'number')}"
    fn = f"{glyph('f', 'keyword')} {glyph('n', 'keyword')} {glyph(' ')}"
    helpers = [
        lookup("TO_CLOSED", [f"sub {glyph(chr(34))} by {glyph(chr(34), 'closed')}"]),
        lookup("TO_STRING", [f"sub {one_of(charset)} by {one_of(charset, 'string')}"]),
        lookup("TO_KEYWORD", [f"sub {one_of(BLEEDING)} by {one_of(BLEEDING, 'keyword')}"]),
        lookup("TO_NUMBER", [f"sub {one_of(WORD)} by {one_of(WORD, 'number')}"]),
        lookup("TO_TYPE", [f"sub {one_of(WORD)} by {one_of(WORD, 'type')}"]),
    ]
    steps = {
        "READ_LINE": read_line(charset),
        "SETTLE": [f"sub {glyph(c, s)} by {glyph(c, STATES[s] or '')}" for c, s in machine_glyphs(charset)],
        "ATTRIBUTES": [
            recolor("@", "attribute", after=one_of("#" + LETTERS)),
            recolor("#", "attribute", before=glyph("@", "attribute")),
            spread("@#." + WORD, "attribute"),
            recolor(".", "attribute", before=one_of(WORD, "attribute"), after=one_of(LETTERS)),
        ],
        "NUMBERS": [
            recolor(WORD, "number", before=number_before),
            f"ignore sub {one_of(WORD)} {one_of(digits)}'",
            recolor(digits, "number", before=f"{glyph('.')} {glyph('.')}"),  # a range: `0..10`
            f"ignore sub {glyph('.')} {one_of(digits)}'",  # a tuple: `pair.0`
            recolor(".", "number", before=one_of(digits, "number"), after=one_of(digits)),
            recolor("+-", "number", before=exponent, after=one_of(digits)),
            recolor(digits, "number"),
        ],
        "WORDS": words(),
        "TYPES": [spread(WORD, "type"), f"ignore sub {one_of(WORD)} {one_of(ascii_uppercase)}'", recolor(ascii_uppercase, "type")],
        "DECLARATIONS": [recolor(WORD, "call", before=fn), spread(WORD, "call")],
        "CALLS": [f"rsub {one_of(WORD)}' {after} by {one_of(WORD, 'call')}" for after in (glyph("("), one_of(WORD, "call"))],
        "OPERATORS": [f"sub {one_of(OPERATORS)} by {one_of(OPERATORS, 'operator')}"],
    }
    # Which set of drops a keyword gets depends on the letter after it, so that equal words don't bleed the same way.
    # The last letter chooses, the letters before it take the next set.
    keyword = one_of(BLEEDING, "keyword")
    bleed = [f"rsub {keyword}' {one_of(BLEEDING, f'keyword{n}')} by {one_of(BLEEDING, f'keyword{n % VARIANTS + 1}')}" for n in range(1, VARIANTS + 1)]
    for n, nearby in enumerate(("abcdefghi{", "jklmnopqr_@", "stuvwxyzABCDEFGHIJ"), 1):
        next_word = group(g for g in glyphs if g.split(".")[0] in {glyph(c) for c in nearby})
        bleed.append(f"rsub {keyword}' {glyph(' ')} {next_word} by {one_of(BLEEDING, f'keyword{n}')}")
    bleed.append(f"rsub {keyword}' by {one_of(BLEEDING, f'keyword{VARIANTS}')}")
    last = {"EVERY_LETTER": [f"sub {one_of(BLEEDING)} by {keyword}"], "BLEED": bleed}

    features = {"calt": [*steps, "BLEED"], "ss01": ["EVERY_LETTER", "BLEED"]}
    return (
        "languagesystem DFLT dflt;\nlanguagesystem latn dflt;\n"
        + "".join(helpers)
        + "".join(lookup(name, rules) for name, rules in {**steps, **last}.items())
        + "".join(f"feature {tag} {{\n" + "".join(f"  lookup {n};\n" for n in names) + f"}} {tag};\n" for tag, names in features.items())
    )
