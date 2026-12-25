#!/usr/bin/env python3
# SPDX-FileCopyrightText: Doru Julian Bugariu <julian@bugariu.eu>
#
# SPDX-License-Identifier: GPL-2.0-or-later
"""Blind listening test: do a motif and a goal stop melodies from wandering?

Every round has five pairs of one-voice melodies of four bars. Both halves of
a pair share scale, chords and the rhythm of the first bar, and both know
harmony. One draws bar after bar; the other develops a motif along a planned
line. The halves are played one after the other, and the better one is chosen,
or neither or both. Only pairs with a winner count in the statistics.

Needs FluidSynth and a SoundFont on Linux. On Windows the built-in synthesizer
is used unless a SoundFont is given.
"""

import argparse
import json
import math
import random
import struct
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ON_WINDOWS = sys.platform == "win32"
if ON_WINDOWS:
    import ctypes
    import msvcrt
else:
    import termios

HERE = Path(__file__).resolve().parent
# where Debian and Ubuntu install SoundFonts
SOUNDFONTS = (Path("/usr/share/sounds/sf2/FluidR3_GM.sf2"),
              Path("/usr/share/sounds/sf2/default-GM.sf2"))
GAIN = 0.8                # FluidSynth's default 0.2 is very quiet for one voice

PAIRS = 5
BARS = 4
BAR_LENGTH = 8            # grid steps per bar: eighth notes in 4/4
HALF_BAR = 4
TICKS_PER_STEP = 240
TEMPO = 110               # beats per minute
TONIC = 60                # middle C
LOWEST, HIGHEST = -3, 9   # range in scale steps around the tonic
DEGREES = 7
NEITHER, BOTH = "0", "2"  # answers for a pair without a winner
CLEAR_P = 0.05            # below this, chance is an unlikely explanation


# --- music theory: knowledge, not genes ------------------------------------

@dataclass(frozen=True)
class Mode:
    """A scale together with what is typical for it. Degrees count from 0."""
    name: str
    scale: tuple          # semitones above the tonic
    tension: int          # degree of the chord that leads back to the tonic
    seventh: bool         # whether that chord is played as a seventh chord
    colour: int           # degree that tells this mode from its neighbours
    weight: float         # how often it is drawn


MODES = (
    Mode("Lydian", (0, 2, 4, 6, 7, 9, 11), 1, False, 3, 1.0),
    Mode("Ionian (major)", (0, 2, 4, 5, 7, 9, 11), 4, True, 6, 3.0),
    Mode("Mixolydian", (0, 2, 4, 5, 7, 9, 10), 6, False, 6, 2.0),
    Mode("Dorian", (0, 2, 3, 5, 7, 9, 10), 3, False, 5, 2.0),
    Mode("Aeolian (minor)", (0, 2, 3, 5, 7, 8, 10), 6, False, 5, 3.0),
    Mode("Phrygian", (0, 1, 3, 5, 7, 8, 10), 1, False, 1, 1.0),
    Mode("Locrian", (0, 1, 3, 5, 6, 8, 10), 4, False, 4, 0.2),
    Mode("Harmonic minor", (0, 2, 3, 5, 7, 8, 11), 4, True, 6, 1.5),
)

# intervals above the root -> suffix of the chord name
CHORD_NAMES = {
    (0, 4, 7): "", (0, 3, 7): "m", (0, 3, 6): "dim", (0, 4, 8): "aug",
    (0, 4, 7, 10): "7",
}
NOTE_NAMES = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")


def chord_degrees(root, seventh=False):
    """Stack thirds on a scale degree; returns the degrees of the chord."""
    return tuple((root + 2 * i) % DEGREES for i in range(4 if seventh else 3))


def chord_name(mode, chord):
    """Name a chord by its intervals. KeyError if the theory table lacks it."""
    root = mode.scale[chord[0]]
    intervals = tuple((mode.scale[d] - root) % 12 for d in chord)
    return NOTE_NAMES[(TONIC + root) % 12] + CHORD_NAMES[intervals]


def fifths_apart(a, b):
    """Distance of two pitch classes on the circle of fifths, 0 to 6."""
    steps = (a - b) * 7 % 12
    return min(steps, 12 - steps)


def draw_progression(rng, mode):
    """One chord per bar: rest, departure, tension, rest.

    The departure prefers roots close to the tension chord on the circle of
    fifths. If the tension chord lacks the colour of the mode, the departure
    has to bring it.
    """
    home = chord_degrees(0)
    tension = chord_degrees(mode.tension, mode.seventh)
    roots = [r for r in range(1, DEGREES) if r != mode.tension]
    if mode.colour not in tension:
        roots = [r for r in roots if mode.colour in chord_degrees(r)]
    weights = [1 / fifths_apart(mode.scale[r], mode.scale[mode.tension]) ** 2
               for r in roots]
    departure = chord_degrees(rng.choices(roots, weights)[0])
    return [home, departure, tension, home]


# --- rhythm ----------------------------------------------------------------

NOTE_COUNT_WEIGHTS = {2: 1, 3: 2, 4: 3, 5: 2, 6: 2}
ONSET_WEIGHTS = (12, 1, 3, 1, 6, 1, 3, 1)     # strong beats attract notes


def draw_rhythm(rng):
    """Draw the onsets of one bar, as sorted grid positions."""
    count = rng.choices(*zip(*NOTE_COUNT_WEIGHTS.items()))[0]
    onsets = set()
    while len(onsets) < count:
        onsets.add(rng.choices(range(BAR_LENGTH), ONSET_WEIGHTS)[0])
    return sorted(onsets)


def draw_motif_rhythm(rng):
    """Draw the first bar: starts on beat 1, with a recognizable first half.

    The first half matters because it is all that the last bar can repeat.
    """
    while True:
        onsets = draw_rhythm(rng)
        first_half = [o for o in onsets if o < HALF_BAR]
        if onsets[0] == 0 and len(first_half) >= 2 and len(onsets) >= 3:
            return onsets


def come_to_rest(onsets):
    """Rhythm of the last bar: nothing starts after its middle."""
    return [o for o in onsets if o <= HALF_BAR] or [0]


# --- pitches, common to both halves ----------------------------------------

# melody steps by size in scale steps, inside the ranges found in stage 0
STEP_WEIGHTS = {0: 26, 1: 46, 2: 16, 3: 6, 4: 4, 5: 1, 7: 1}


def is_strong(onsets, index):
    """Whether a note carries weight: on beat 1 or 3, or a long note."""
    end = onsets[index + 1] if index + 1 < len(onsets) else BAR_LENGTH
    return onsets[index] % HALF_BAR == 0 or end - onsets[index] >= 3


def harmony_factor(pitch, chord, colour, strong):
    """How much a pitch is favoured over the current chord."""
    if pitch % DEGREES not in chord:
        return 0.05 if strong else 0.7
    return 1.8 if pitch % DEGREES == colour else 1.0


def draw_pitch(rng, previous, chord, colour, strong, ideal=None):
    """Draw the next pitch in scale steps.

    If ideal is given, pitches near it are favoured: that is the pull of the
    planned line.
    """
    candidates = range(LOWEST, HIGHEST + 1)
    weights = []
    for pitch in candidates:
        size = abs(pitch - previous)
        # up and down share the weight of a step size
        weight = STEP_WEIGHTS.get(size, 0) / (2 if size else 1)
        weight *= harmony_factor(pitch, chord, colour, strong)
        if ideal is not None:
            weight *= math.exp(-((pitch - ideal) / LINE_WIDTH) ** 2 / 2)
        weights.append(weight)
    return rng.choices(candidates, weights)[0]


# --- without a plan: bar after bar -----------------------------------------

# shares measured in stage 0; inversion and retrograde were chance level
FORM_WEIGHTS = {"new": 52, "repeat": 19, "rhythm": 17, "vary": 6, "transpose": 5}


def draw_form(rng, motif_rhythm):
    """Return (operation, source bar, onsets) for every bar."""
    form = [("new", None, motif_rhythm)]
    for bar in range(1, BARS):
        operation = rng.choices(*zip(*FORM_WEIGHTS.items()))[0]
        if operation == "new":
            form.append(("new", None, draw_rhythm(rng)))
            continue
        # two bars back is the natural answer inside a four-bar phrase
        source = rng.choices(range(bar), [3 if bar - s == 2 else 1
                                          for s in range(bar)])[0]
        form.append((operation, source, list(form[source][2])))
    operation, source, onsets = form[-1]
    form[-1] = (operation, source, come_to_rest(onsets))
    return form


def best_shift(pitches, onsets, operation, chord):
    """Find the shift that makes a repeated or transposed bar fit its chord.

    It puts most strong notes on chord tones; the smaller shift wins ties.
    """
    shifts = [-2, -1, 1, 2] if operation == "transpose" else [0, -1, 1, -2, 2]
    shifts = [s for s in shifts
              if all(LOWEST <= p + s <= HIGHEST for p in pitches)] or [0]

    def fit(shift):
        hits = sum((p + shift) % DEGREES in chord
                   for i, p in enumerate(pitches) if is_strong(onsets, i))
        return hits, -abs(shift)

    return max(shifts, key=fit)


def unplanned_melody(rng, motif_rhythm, chords, colour):
    """Return (onsets, pitches) per bar, knowing only the current chord."""
    bars = []
    previous = rng.choice((0, 2, 4))
    form = draw_form(rng, motif_rhythm)
    for chord, (operation, source, onsets) in zip(chords, form):
        if operation in ("new", "rhythm"):
            pitches = []
            for i in range(len(onsets)):
                previous = draw_pitch(rng, previous, chord, colour,
                                      is_strong(onsets, i))
                pitches.append(previous)
        else:
            # the last bar may have lost notes at its end
            copied = bars[source][1][:len(onsets)]
            shift = best_shift(copied, onsets, operation, chord)
            pitches = [p + shift for p in copied]
            if operation == "vary":
                i = rng.randrange(len(pitches))
                old = pitches[i]
                while pitches[i] == old:
                    pitches[i] = draw_pitch(rng, old, chord, colour,
                                            is_strong(onsets, i))
        bars.append((onsets, pitches))
        previous = pitches[-1]
    # resolve the tension: end on the tonic nearest to the note before
    before = [p for _, pitches in bars for p in pitches][-2]
    bars[-1][1][-1] = min((0, DEGREES), key=lambda t: abs(t - before))
    return bars


# --- with a plan: motif, blueprint and line --------------------------------

# what bars 2 to 4 do with the motif of bar 1:
# "same" repeats it in place, "moved" starts it on the line, "new" contrasts
BLUEPRINTS = {
    "A A B A'": ("same", "new", "moved"),
    "A A' B A'": ("moved", "new", "moved"),
    "A B A' C": ("new", "moved", "new"),
    "A A' A' B": ("moved", "moved", "new"),
}
# where each bar starts, in scale steps, and the tonic that ends the melody
LINES = {
    "arch": ((0, 2, 4, 2), 0),
    "high arch": ((2, 4, 6, 3), 0),
    "descent": ((7, 5, 4, 2), 0),
    "ascent": ((0, 2, 4, 5), DEGREES),
}
LINE_WIDTH = 1.5          # how far notes stray from the line, in scale steps
MOTIF_PITCHES = 3         # fewer different pitches are no recognizable motif


def nearest_chord_tone(pitch, chord):
    """Move a pitch to the closest tone of the chord; ties go down."""
    around = range(pitch - DEGREES, pitch + DEGREES + 1)
    return min((p for p in around if p % DEGREES in chord),
               key=lambda p: abs(p - pitch))


def follow_line(rng, onsets, start, goal, chord, colour):
    """Draw a new bar that begins on start and heads for goal."""
    pitches = [start]
    for i, onset in enumerate(onsets[1:], 1):
        ideal = start + (goal - start) * onset / BAR_LENGTH
        pitches.append(draw_pitch(rng, pitches[-1], chord, colour,
                                  is_strong(onsets, i), ideal))
    return pitches


def restate(motif, onsets, shift, chord):
    """Repeat the motif; only strong notes that clash with the chord change."""
    pitches = [p + shift for p in motif[:len(onsets)]]
    return [nearest_chord_tone(p, chord) if is_strong(onsets, i) else p
            for i, p in enumerate(pitches)]


def planned_melody(rng, motif_rhythm, chords, colour):
    """Return (onsets, pitches) per bar and a description of the plan."""
    blueprint = rng.choice(list(BLUEPRINTS))
    line = rng.choice(list(LINES))
    starts, end = LINES[line]
    starts = [nearest_chord_tone(s, c) for s, c in zip(starts, chords)]
    if BLUEPRINTS[blueprint][0] == "same":
        starts[1] = nearest_chord_tone(starts[0], chords[1])
    goals = starts[1:] + [end]

    motif = []
    while len(set(motif)) < MOTIF_PITCHES:
        motif = follow_line(rng, motif_rhythm, starts[0], goals[0], chords[0],
                            colour)
    bars = [(motif_rhythm, motif)]
    for bar, operation in enumerate(BLUEPRINTS[blueprint], 1):
        onsets = draw_rhythm(rng) if operation == "new" else motif_rhythm
        if bar == BARS - 1:
            onsets = come_to_rest(onsets)
        if operation == "new":
            pitches = follow_line(rng, onsets, starts[bar], goals[bar],
                                  chords[bar], colour)
        else:
            shift = 0 if operation == "same" else starts[bar] - motif[0]
            pitches = restate(motif, onsets, shift, chords[bar])
        bars.append((onsets, pitches))
    bars[-1][1][-1] = end
    return bars, f"{blueprint}, {line}"


# --- MIDI and playback -----------------------------------------------------

def to_notes(mode, bars):
    """Return (start, length, midi note), times in grid steps."""
    notes = []
    for index, (onsets, pitches) in enumerate(bars):
        ends = onsets[1:] + [BAR_LENGTH]
        for onset, end, pitch in zip(onsets, ends, pitches):
            octave, degree = divmod(pitch, DEGREES)
            notes.append((index * BAR_LENGTH + onset, end - onset,
                          TONIC + 12 * octave + mode.scale[degree]))
    return notes


def variable_length(value):
    """Encode a MIDI delta time."""
    data = [value & 0x7F]
    while value := value >> 7:
        data.append(value & 0x7F | 0x80)
    return bytes(reversed(data))


def write_midi(path, notes):
    """Write one piano track, with a short rest first so nothing is cut off."""
    lead_in = 2 * TICKS_PER_STEP
    events = []
    for start, length, note in notes:
        begin = lead_in + start * TICKS_PER_STEP
        velocity = 95 if start % HALF_BAR == 0 else 80
        events.append((begin, 1, bytes((0x90, note, velocity))))
        # a small gap keeps repeated notes apart
        end = begin + length * TICKS_PER_STEP - TICKS_PER_STEP // 12
        events.append((end, 0, bytes((0x80, note, 0))))
    track = b"\x00\xff\x51\x03" + (60_000_000 // TEMPO).to_bytes(3, "big")
    track += b"\x00\xc0\x00"
    now = 0
    for time, _, message in sorted(events):
        track += variable_length(time - now) + message
        now = time
    track += b"\x00\xff\x2f\x00"
    path.write_bytes(
        b"MThd" + struct.pack(">IHHH", 6, 0, 1, 2 * TICKS_PER_STEP)
        + b"MTrk" + struct.pack(">I", len(track)) + track)


def find_soundfont(wanted):
    """Return the SoundFont to use, or None for the synthesizer of Windows.

    Exits with a message if there is no SoundFont where one is needed.
    """
    if wanted:
        if wanted.is_file():
            return wanted
        sys.exit(f"SoundFont not found: {wanted}")
    if ON_WINDOWS:
        return None
    for path in SOUNDFONTS:
        if path.is_file():
            return path
    sys.exit("No SoundFont found. Install one (Debian/Ubuntu: package "
             "fluid-soundfont-gm) or name one with --soundfont.")


def mci(command):
    """Send a command string to the media interface of Windows.

    Raises OSError if Windows reports an error.
    """
    error = ctypes.windll.winmm.mciSendStringW(command, None, 0, None)
    if error:
        raise OSError(f"MCI error {error} for: {command}")


def play_on_windows(path):
    """Play a MIDI file with the built-in synthesizer and wait for its end."""
    mci(f'open "{path.resolve()}" type sequencer alias melody')
    try:
        mci("play melody wait")
    finally:
        mci("close melody")


def play(path, soundfont):
    """Play a MIDI file and wait for its end. Exits if that fails."""
    if soundfont is None:
        try:
            play_on_windows(path)
        except OSError as error:
            sys.exit(f"Windows could not play {path}: {error}")
        return
    try:
        result = subprocess.run(
            ["fluidsynth", "-ni", "-g", str(GAIN), str(soundfont), str(path)],
            stdin=subprocess.DEVNULL, capture_output=True, text=True)
    except FileNotFoundError:
        sys.exit("FluidSynth is not installed (Debian/Ubuntu: package fluidsynth).")
    if result.returncode != 0:
        sys.exit(f"FluidSynth could not play {path}:\n{result.stderr}")


# --- the test itself -------------------------------------------------------

def make_round(seed, folder):
    """Create the pairs of one round, each as {"a": ..., "b": ...}."""
    rng = random.Random(seed)
    folder.mkdir(parents=True, exist_ok=True)
    pairs = []
    for number in range(1, PAIRS + 1):
        mode = rng.choices(MODES, [m.weight for m in MODES])[0]
        chords = draw_progression(rng, mode)
        rhythm = draw_motif_rhythm(rng)
        planned, plan = planned_melody(rng, rhythm, chords, mode.colour)
        unplanned = unplanned_melody(rng, rhythm, chords, mode.colour)
        halves = [(True, planned), (False, unplanned)]
        rng.shuffle(halves)
        pair = {"mode": mode.name, "plan": plan,
                "chords": " - ".join(chord_name(mode, c) for c in chords)}
        for letter, (has_plan, bars) in zip("ab", halves):
            path = folder / f"{number}{letter}.mid"
            write_midi(path, to_notes(mode, bars))
            pair[letter] = {"planned": has_plan, "file": path}
        pairs.append(pair)
    return pairs


def read_answer(prompt):
    """Read a line, ignoring keys that were pressed during playback."""
    if sys.stdin.isatty():
        if ON_WINDOWS:
            while msvcrt.kbhit():
                msvcrt.getwch()
        else:
            termios.tcflush(sys.stdin, termios.TCIFLUSH)
    return input(prompt).strip().lower()


def ask_better(pair, title, soundfont):
    """Play both halves until rated; returns "a", "b", NEITHER or BOTH."""
    answer = "r"
    while True:
        if answer == "r":
            for letter in "ab":
                print(f"{title}, version {letter.upper()} ...", flush=True)
                play(pair[letter]["file"], soundfont)
        elif answer in ("a", "b", NEITHER, BOTH):
            return answer
        elif answer == "q":
            raise KeyboardInterrupt
        answer = read_answer(f"  Which one is better? [a], [b], [{NEITHER}] neither, "
                             f"[{BOTH}] both good, [r]epeat, [q]uit: ")


def ask_favourites():
    """Ask which melodies are worth hearing again, e.g. ["3b"]."""
    known = {f"{n}{letter}" for n in range(1, PAIRS + 1) for letter in "ab"}
    while True:
        names = read_answer(
            "\nWould you like to hear any of them again, just for fun? "
            "(e.g. 3b or 1a 4b, empty = none): ").replace(",", " ").split()
        if set(names) <= known:
            return sorted(set(names))
        print("  Please give number and letter, e.g. 3b.")


def chance(wins, total):
    """Sign test, one-sided: how often luck alone wins at least this often."""
    return sum(math.comb(total, k) for k in range(wins, total + 1)) / 2 ** total


def summary(title, rounds):
    """Print how often the plan won in these rounds and what that is worth."""
    # rounds from before the answers "neither" and "both" lack these keys
    wins, total, neither, both = (sum(r.get(key, 0) for r in rounds)
                                  for key in ("wins", "total", "neither", "both"))
    favourites = sum(len(r["favourites"]) for r in rounds)
    p = chance(wins, total)
    print(f"\n{title}: WITH motif and goal won {wins} of {total}. "
          f"Neither: {neither}, both good: {both}.")
    print(f"  Pure chance would do this well or better in {100 * p:.0f} % of "
          "all cases: "
          + ("a clear difference." if p < CLEAR_P else "no proof yet."))
    print(f"  Worth hearing again: {favourites} of "
          f"{2 * PAIRS * len(rounds)}.")


def load_results(path):
    """Read earlier rounds; an unreadable file stops the test, not loses it."""
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        sys.exit(f"{path} is damaged: {error}")


def main():
    """Run one round and add it to the results of the earlier ones."""
    parser = argparse.ArgumentParser(
        description="Blind listening test: melodies with and without motif and goal.")
    parser.add_argument("--seed", type=int,
                        help="random seed, to create the same round again")
    parser.add_argument("--soundfont", type=Path,
                        help="SoundFont for FluidSynth")
    parser.add_argument("--out", type=Path, default=HERE / "listening",
                        help="folder for MIDI files and ratings")
    parser.add_argument("--only-create", action="store_true",
                        help="only write the MIDI files, play nothing")
    args = parser.parse_args()

    seed = args.seed if args.seed is not None else random.randrange(1_000_000)
    results_file = args.out / "ratings.json"
    results = load_results(results_file)
    pairs = make_round(seed, args.out / f"round-{seed}")
    if args.only_create:
        print(f"MIDI files: {args.out / f'round-{seed}'}")
        return
    soundfont = find_soundfont(args.soundfont)
    if any(r["seed"] == seed for r in results):
        sys.exit(f"Round {seed} is already rated; its solution is known.")

    print(f"{PAIRS} pairs of short melodies, about 12 seconds per version. "
          "What is behind them is told at the end.")
    try:
        for number, pair in enumerate(pairs, 1):
            print()
            pair["better"] = ask_better(pair, f"Pair {number} of {PAIRS}",
                                        soundfont)
        favourites = ask_favourites()
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped, this round does not count.")

    print("\nSolution:")
    for number, pair in enumerate(pairs, 1):
        if pair["better"] in pair:
            planned = pair[pair["better"]]["planned"]
            verdict = (f"better: {pair['better'].upper()} = "
                       f"{'WITH   ' if planned else 'WITHOUT'} motif and goal")
        else:
            verdict = "neither" if pair["better"] == NEITHER else "both good"
            verdict += f" (WITH = {'A' if pair['a']['planned'] else 'B'})"
        print(f"  {number}  {verdict:<37}{pair['mode']}: {pair['chords']}   "
              f"(Plan: {pair['plan']})")
    for name in favourites:
        half = pairs[int(name[0]) - 1][name[1]]
        print(f"  hear again: {name} = "
              f"{'WITH' if half['planned'] else 'WITHOUT'}   {half['file']}")

    answers = [pair["better"] for pair in pairs]
    decided = [pair[pair["better"]] for pair in pairs if pair["better"] in pair]
    results.append({
        "seed": seed, "favourites": favourites,
        "wins": sum(half["planned"] for half in decided), "total": len(decided),
        "neither": answers.count(NEITHER), "both": answers.count(BOTH)})
    results_file.write_text(json.dumps(results, indent=1), encoding="utf-8")
    for title, rounds in (("This round", results[-1:]),
                          (f"All {len(results)} rounds", results)):
        if title == "This round" or len(results) > 1:
            summary(title, rounds)


if __name__ == "__main__":
    main()
