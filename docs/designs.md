# Design catalogue

Every design belongs to one technique family: the way it gets material to stay where a slicer would never put it.
Slider names, ranges and defaults are defined in `fcdesigner/designs.py` and served by `/api/catalog`.

## Bridges

Straight spans between two supports.

| Design | Description |
|--------|-------------|
| **Strings** | A low ring strung like an instrument. Each string is a straight bridge between two anchors. |
| **Colonnade** | Rows of windows between pillars. The layer above each window crosses it with a straight bridge. |
| **Arcade** | Pillars joined by arches. The bridge rises over each window and the following layers flatten it. |
| **Lattice** | Diagonal strands that close into diamonds. The first pass of each strand hangs between two nodes. |

## Drooloops

Loops left in the air on purpose, shaped by gravity.

| Design | Description |
|--------|-------------|
| **Bloom** | A cup that throws loops of filament into the air. Gravity bends them into petals. |

## Free strands

Filament drawn in empty space, strand by strand. These moves use `pin_speed`, which is very slow by default so the
strand cools as it leaves the nozzle.

| Design | Description |
|--------|-------------|
| **Bristle** | A disc of loose pins. Each one is drawn upwards with nothing around it. |
| **Coil** | Springs drawn in the air. The strand cools as it leaves the nozzle and keeps its curve. |
| **Meadow** | A plate covered with springs in rings. All of them grow together, turn by turn, and their height draws the relief. |

## Flat overhangs

90-degree shelves, each line held by its neighbour.

| Design | Description |
|--------|-------------|
| **Halo** | A tube with a 90-degree shelf. The shelf is one spiral and each turn fuses to the previous one. |

## Non-planar layers

Layers that leave the horizontal plane and move in Z.

| Design | Description |
|--------|-------------|
| **Ripple** | A continuous spiral whose layers rise and fall together, so the whole wall ripples in Z. |
| **Weave** | A wall woven from a single strand that goes up and down. Each valley fuses to the crest of the row below, leaving a gap between them. |
| **Dune** | A solid relief without steps. Layers are not flat: they follow the surface and change thickness. |
| **Cenefa** | Draw how the nozzle rises and falls over one repeat; the vase repeats that Z motion around every turn. |

## Blobs

Droplets placed one by one instead of lines.

| Design | Description |
|--------|-------------|
| **Pearls** | A vessel made of droplets. The nozzle stops, extrudes a drop and moves on. |
| **Dew** | The woven mesh of Weave with a drop on every crest. Each drop joins two rows and fills the wall with beads. |

## Relief

The wall moves in and out of its outline.

| Design | Description |
|--------|-------------|
| **Basket** | A wall that weaves in and out of its outline like basket wicker. Every few layers the motion reverses. |

## Lamp designs and the LED kit

Some designs can be printed as a lampshade. A lamp has no floor: instead, its first millimetres are the neck ring of
the LED lamp kit 001, sliced from the mesh in `fcdesigner/kits/led_kit_001_neck.json` by `fcdesigner/kit.py`. The ring
locks onto the LED holder, so the shade needs no glue.
