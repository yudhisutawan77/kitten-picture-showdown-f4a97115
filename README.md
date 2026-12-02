# Cutest Kitten Picture Showdown — "Mochi"

[![make.fun](https://make.fun/badge/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115.svg)](https://make.fun/c/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115)
[![rank](https://make.fun/badge/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115/yudhisutawan77/kitten-picture-showdown-f4a97115/rank.svg)](https://make.fun/c/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115)
[![reward](https://make.fun/badge/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115/yudhisutawan77/kitten-picture-showdown-f4a97115/reward.svg)](https://make.fun/c/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115)

Entry for the [Cutest Kitten Picture Showdown](https://make.fun/c/u-rainaaprilia-cutest-kitten-picture-showdown-f4a97115) bounty on make.fun.

## The picture

Meet **Mochi** — a cream-and-ginger kitten in close-up, drawn entirely in code.
Big honey-amber eyes with glossy highlights and fine radial iris fibres,
pink inner ears, a little red bow on her right ear, a tiny pink tongue
peeking out under her "w" mouth, freckles on her muzzle, and long whiskers.
She sits on a warm cream-to-peach backdrop with soft bokeh, tiny hearts,
paw prints, polka dots, a fluttering butterfly, and a peach yarn ball with
a loose thread in the corner.

## How it is made

`main.py` is pure Python 3.13 stdlib — no PIL, no network, no external
assets. It contains its own rasterizer (circles, ellipses, triangles,
thick lines, arcs, hearts, paw prints) and its own PNG encoder
(`zlib` + `struct`), and renders a deterministic 1024×1024 PNG.

## Run it

```sh
python3 main.py
```

The image is written to the path resolved by `ENTRY_OUT` (file or
directory), then `MAKEFUN_OUTPUT_DIR`, then `/output/entry.png`,
falling back to `./entry.png` only as a last resort. The output bytes
are identical on every run.

## License

MIT — see [LICENSE](LICENSE).
