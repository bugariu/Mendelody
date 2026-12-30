# Prototype: breeding short melodies by ear

Throw-away Python scripts that try out the idea before anything bigger is built. The background is in the [masterplan](../plans/masterplan.md), section "Crawling".

## Requirements

- Python 3.9 or newer, no extra packages
- Linux: FluidSynth and a SoundFont, on Debian and Ubuntu `sudo apt install fluidsynth fluid-soundfont-gm`
- Windows: nothing else, the built-in MIDI synthesizer is used. **Not tested on Windows yet.**

For another SoundFont, or for FluidSynth on Windows, add `--soundfont path/to/file.sf2`.

## Breeding

```
python3 breed.py
```

On Windows: `py breed.py`

You hear six melodies per generation, about 12 seconds each, and rate each one: `g` good, `v` very good, `n` not good, `r` repeat, `q` quit. The good ones become the parents of the next generation. Every answer is saved, and the next start continues where you stopped.

The MIDI files and `state.json` are in the folder `breeding`. To start over with a new line, name another folder: `python3 breed.py --out my-line`

## Listening test

```
python3 listening_test.py
```

You hear five pairs of melodies and choose the better one of each pair. One of the two follows a plan (a motif and a line of target notes), the other one does not. Which is which is told at the end.

## Blind test

```
python3 blind_test.py
```

After ten rated generations: you hear eight pairs, each with one bred melody of generations 1 and 2 and one of generations 9 and 10, and choose the better one. Which is which is told at the end. The test runs once per breeding line; stopping early saves nothing. For another line: `--line my-line`
