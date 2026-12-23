# Blood Mono

**A font that highlights [Blood](https://github.com/anomalyco/blood) code. It also bleeds.**

[![Code is typed into a textarea and gets its colors as it is typed. Keywords start to bleed, and the camera follows one drop until it lands](media/blood-mono.gif)](https://robinbraemer.github.io/blood-mono/)

**[Type in it yourself](https://robinbraemer.github.io/blood-mono/)** · [WOFF2, 236 KB](https://github.com/robinbraemer/blood-mono/raw/main/fonts/BloodMono.woff2) · [TTF](https://github.com/robinbraemer/blood-mono/raw/main/fonts/BloodMono.ttf)

**Turn the sound on:**

https://github.com/user-attachments/assets/a1ac62d3-c645-4732-81d9-22350db0137c

- **It is only a font.** No JavaScript, no extra markup. The lexer is inside the file, so it works where no highlighter can reach: in a plain `<textarea>`, while you type.
- **It is right.** On the source code of Blood itself it agrees with Blood's own grammar on **99.99 % of 139 million characters**.
- **The blood is real physics.** Each drop is a simulation of blood: it gathers, tears off, wobbles, and lands on the next line.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="media/code-dark.png">
  <img src="media/code-light.png" alt="A function in Blood in a textarea, with colors for comments, types, numbers and strings, and bleeding keywords">
</picture>

## Use it

```css
@font-face {
  font-family: "Blood Mono";
  src: url("BloodMono.woff2") format("woff2");
}

pre, code, textarea {
  font-family: "Blood Mono", monospace;
  font-palette: dark; /* or light */
}
```

That is dry code. For blood, there are two axes:

| Axis | From 0 to 100 |
|---|---|
| `DRIP` | How far the blood runs down |
| `FALL` | The time from one drop to the next. At 100 everything is back where it was at 0, so it can loop |

```css
@property --fall { syntax: "<number>"; inherits: true; initial-value: 0 }
@keyframes fall { to { --fall: 100 } }

pre {
  line-height: 1.75; /* drops land on the next line */
  font-variation-settings: "DRIP" 100, "FALL" var(--fall);
  animation: fall 4.6s linear infinite;
}
```

`font-feature-settings: "ss01"` lets every lowercase letter bleed, for headlines. `"calt" 0` turns the highlighting off. The colors can be changed with [`@font-palette-values`](https://developer.mozilla.org/docs/Web/CSS/@font-palette-values).

Tested in Chrome and WebKit on macOS, where the page runs at 60 frames per second.

## How a font can bleed

![A drop hangs from a thread, its neck gets thin, it tears off, wobbles, falls and lands](media/drop.png)

A variable font can move the points of a letter along an axis. That is meant for weight. Here the axis is time.

[`physics.py`](physics.py) simulates a drop: the liquid is cut into thin slices that are pulled by gravity, held together by surface tension and slowed down by viscosity, with the values of blood. It is the model of a dripping faucet by Fuchikami, Ishioka and Kiyono (1999). Nobody tells the drop when to fall. It tears off when its neck gets too thin, every 658 ms, with 26.3 mm³.

![The camera follows one drop from the thread to the next line](media/drop.gif)

To check it: a free drop wobbles, and Rayleigh worked out in 1879 how fast. For this one he gets 22.2 ms, and so does the simulation.

[`drips.py`](drips.py) turns the result into outlines. The font stores about 75 moments for each of twelve drops, more where the shape changes fast, and the browser moves the points between them. The letters share the drops. At 4.6 seconds a loop, you see blood about seven times slower than it is.

What is not simulated: the threads and how they grow are drawn, and a drop that has landed follows a formula for how far it spreads (Pasandideh-Fard, 1996).

## How a font can read code

A font can replace a letter depending on the letters around it. That is meant for ligatures. But a letter that was replaced already counts as its replacement, so what is known about one letter can travel to the next:

1. `"` becomes a quote that knows it opens a string. The letter after it sees that and becomes a letter inside a string, and so on until the closing quote. This is a state machine, and it knows `\u{1f}`, `r#"raw"#` and code in `"${...}"`, with strings in it.
2. In what is left, whole words become keywords, numbers, types and calls.
3. Each kind of letter is a glyph with its own color. Keywords have more layers: the blood, its shaded side, and the light on it.

This is what the font sees, printed by `uv run compare.py --line '...'`:

```
let s = "hi ${name.trim("x")} $n\n" // not "this"
KKK   - """"$$     ffff """ $"$$$$" /////////////
```

The table of the state machine is in [`rules.py`](rules.py), and [`build.py`](build.py) puts everything together.

## How exact it is

`compare.py` colors every `.blood` file of a Blood checkout with the font and compares each character with Blood's [grammar for tree-sitter](https://github.com/anomalyco/blood/tree/dev/editors/tree-sitter):

```
5,761 files, 7 more that the grammar can't read
3,663,732 lines, 40,796 left out
138,551,938 characters, 7,415 differ: 99.995 % agree
  comment   17,103,650  100.000 %
  string    16,156,696  99.988 %
  number     5,823,474  99.999 %
  keyword   10,240,587  100.000 %
  none      89,227,531  99.994 %
```

(Blood at [`b834134`](https://github.com/anomalyco/blood/commit/b834134105379987514955195bc19143b2fcd19a). The percentages are rounded.)

What it can't do:

- **Strings over several lines.** A browser hands the font one line at a time, so the lines inside are colored as code. They are most of the lines left out above, the others have characters outside of ASCII.
- **Types and calls by meaning.** A type is a word with a capital letter, a call a word before `(`. The comparison counts both as `none`.
- **New keywords.** It knows Blood 0.0.19. Later versions need a new build.
- **Editors that color code themselves.** They cut a line into pieces, and the font needs all of it.

## Build it

You need [uv](https://docs.astral.sh/uv/).

```sh
uv run build.py                  # fonts/BloodMono.ttf and .woff2, the same bytes every time
uv run physics.py                # drop.json, the simulation, takes about 90 seconds
uv run compare.py path/to/blood  # needs a checkout of Blood, Bun and a C compiler
bun video/film.ts                # everything in media/, needs Bun 1.5, Chrome and ffmpeg
```

The film is made by the font too: [`film.html`](video/film.html) is a textarea and a camera. [`sound.ts`](video/sound.ts) asks the font when each drop lands and makes its sound from sine waves and noise. The keys are real: single strokes from a [recording by grcekh](https://freesound.org/people/grcekh/sounds/546167/). The page is [`index.html`](index.html), and the code on it is a real program in [`example/`](example/).

## Thanks

- [Geist Mono Highlight](https://geist-mono-highlight.vercel.app/) by Shu Ding is where the idea of a highlighting font comes from. It uses a small model that guesses the colors for any language.
- The letters are [Geist Mono](https://vercel.com/font) by Vercel and basement.studio.

This is a fan project, not made by the people behind Blood. The fonts are under the [SIL Open Font License](fonts/OFL.txt), the code under the [MIT License](LICENSE).
