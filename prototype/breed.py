#!/usr/bin/env python3
# SPDX-FileCopyrightText: Doru Julian Bugariu <julian@bugariu.eu>
#
# SPDX-License-Identifier: GPL-2.0-or-later
"""Breed one-voice melodies of four bars by listening to them.

Every generation has six melodies. The liked ones become parents of the next
generation. Everything is saved after each answer, so breeding can be stopped
and continued at any time.

Music theory, MIDI and playback come from listening_test.py next to this file.
"""

import argparse
import json
import os
import random
import sys
from pathlib import Path

import listening_test as music

STATE_VERSION = 2
FIGURES = "ABC"           # every genome has three figures, used or not
PARENTS_KEPT = 6          # the most recently liked melodies ...
LOVED_KEPT = 3            # ... among them always the most recently loved ones
LOVED_WEIGHT = 3          # how much more often a loved melody is a parent
GROUPS = 4                # each group sends its best child to the audience
CHILDREN_PER_GROUP = 12
MIN_DIFFERENCE = 4        # of 32 eighth notes, to count as another melody
MAX_TRIES = 1000
MAX_NOTES = 6             # per bar, as in the pieces of stage 0

LIKED, LOVED, DISLIKED = "g", "v", "n"
MODES = {mode.name: mode for mode in music.MODES}

# --- genome -----------------------------------------------------------------
#
# {"mode": name, "departure": root of the second chord,
#  "figures": three times {"onsets": [...], "contour": [...]},
#  "form": which figure each bar uses,
#  "starts": scale step on which each bar begins, "end": final tonic}
#
# The contour is relative to the first note of the figure. The chords of bars
# 1, 3 and 4 follow from the mode.


def founder(departure, figures, form, starts):
    """Build the genome of a founder; all founders are in major and end low."""
    figures = [{"onsets": o, "contour": c} for o, c in figures]
    # fill the unused figures, so that every genome has all of them
    figures += [figures[0]] * (len(FIGURES) - len(figures))
    return {"mode": "Ionian (major)", "departure": departure,
            "figures": figures, "form": form, "starts": starts, "end": 0}


# the best four melodies of a round of the listening test, chosen by ear
FOUNDERS = {
    "4a": founder(1, [([0, 3, 4, 6], [0, -1, 0, -3]), ([0, 4], [0, -2])],
                  [0, 0, 0, 1], [7, 5, 4, 2]),
    "4b": founder(1, [([0, 3, 4, 6], [0, -1, 2, 2])],
                  [0, 0, 0, 0], [0, 1, -1, 0]),
    "5a": founder(1, [([0, 1, 3, 4, 6], [0, -1, -2, 0, 0]),
                      ([0, 1, 3, 4, 6], [0, -2, -2, -2, -2]),
                      ([0, 1, 2, 4], [0, 0, 0, 3])],
                  [0, 0, 1, 2], [0, 1, 1, -3]),
    "5b": founder(1, [([0, 1, 3, 4, 6], [0, 0, -1, -2, -2]),
                      ([0, 2, 5, 6], [0, -1, -2, 0])],
                  [0, 0, 1, 0], [7, 5, 4, 2]),
}
LOVED_FOUNDERS = {"4a"}


def chords_of(genome):
    """Return the four chords of a genome as scale degrees."""
    mode = MODES[genome["mode"]]
    home = music.chord_degrees(0)
    return [home, music.chord_degrees(genome["departure"]),
            music.chord_degrees(mode.tension, mode.seventh), home]


def bars_of(genome):
    """Turn a genome into (onsets, pitches) per bar."""
    bars = []
    for index, (figure, start) in enumerate(zip(genome["form"],
                                                genome["starts"])):
        onsets = genome["figures"][figure]["onsets"]
        if index == music.BARS - 1:
            onsets = music.come_to_rest(onsets)
        contour = genome["figures"][figure]["contour"][:len(onsets)]
        bars.append((onsets, [start + step for step in contour]))
    bars[-1][1][-1] = genome["end"]
    return bars


def notes_of(genome):
    """Return (start, length, midi note) of a genome."""
    return music.to_notes(MODES[genome["mode"]], bars_of(genome))


def difference(one, other):
    """Count the eighth notes in which two genomes sound different."""
    def grid(genome):
        steps = [None] * (music.BARS * music.BAR_LENGTH)
        for start, length, note in notes_of(genome):
            steps[start:start + length] = [note] * length
        return steps
    return sum(a != b for a, b in zip(grid(one), grid(other)))


# --- new melodies, crossing, mutation ----------------------------------------

def allowed_departures(mode):
    """Roots for the second chord; it brings the colour if tension lacks it."""
    roots = [r for r in range(1, music.DEGREES) if r != mode.tension]
    if mode.colour not in music.chord_degrees(mode.tension, mode.seventh):
        roots = [r for r in roots if mode.colour in music.chord_degrees(r)]
    return roots


def random_genome(rng):
    """Draw a new melody the way the planned half of the listening test does."""
    mode = rng.choices(music.MODES, [m.weight for m in music.MODES])[0]
    chords = music.draw_progression(rng, mode)
    starts, end = music.LINES[rng.choice(list(music.LINES))]
    starts = [music.nearest_chord_tone(s, c) for s, c in zip(starts, chords)]
    goals = starts[1:] + [end]

    form = [0]
    for operation in music.BLUEPRINTS[rng.choice(list(music.BLUEPRINTS))]:
        if operation == "same":
            starts[len(form)] = starts[0]
        form.append(max(form) + 1 if operation == "new" else 0)

    figures = []
    for index in range(len(FIGURES)):
        # a figure is made for the bar that uses it first
        bar = form.index(index) if index in form else 1
        onsets = (music.draw_motif_rhythm(rng) if index == 0
                  else music.draw_rhythm(rng))
        pitches = []
        wanted = music.MOTIF_PITCHES if index == 0 else 1
        while len(set(pitches)) < wanted:
            pitches = music.follow_line(rng, onsets, starts[bar], goals[bar],
                                        chords[bar], mode.colour)
        figures.append({"onsets": onsets,
                        "contour": [p - pitches[0] for p in pitches]})
    return {"mode": mode.name, "departure": chords[1][0], "figures": figures,
            "form": form, "starts": starts, "end": end}


def fit_contour(contour, count):
    """Stretch or squeeze a contour to another number of notes."""
    if count == 1:
        return [0]
    return [contour[round(i * (len(contour) - 1) / (count - 1))]
            for i in range(count)]


def cross(rng, one, other):
    """Let a child inherit every gene from one parent or the other.

    Rhythm and contour of a figure are separate genes. Mode and chord belong
    together, and so do the starting notes and the end.
    """
    def pick():
        return rng.choice((one, other))

    tonality, line = pick(), pick()
    figures = []
    for index in range(len(FIGURES)):
        onsets = pick()["figures"][index]["onsets"]
        contour = pick()["figures"][index]["contour"]
        figures.append({"onsets": onsets,
                        "contour": fit_contour(contour, len(onsets))})
    return {"mode": tonality["mode"], "departure": tonality["departure"],
            "figures": figures, "form": pick()["form"],
            "starts": line["starts"], "end": line["end"]}


def used_figure(rng, genome):
    """Pick one of the figures that can be heard."""
    return genome["figures"][rng.choice(sorted(set(genome["form"])))]


def mutate_contour(rng, genome):
    """Move one note of a figure by one or two scale steps."""
    contour = used_figure(rng, genome)["contour"]
    if len(contour) > 1:
        contour[rng.randrange(1, len(contour))] += rng.choice((-2, -1, 1, 2))


def mutate_rhythm(rng, genome):
    """Add, remove or move one note of a figure."""
    figure = used_figure(rng, genome)
    onsets, contour = figure["onsets"], figure["contour"]
    free = [o for o in range(music.BAR_LENGTH) if o not in onsets]
    action = rng.choice(("add", "remove", "move"))
    if action == "add" and len(onsets) < MAX_NOTES:
        notes = list(zip(onsets, contour))
        onset = rng.choice(free)
        # the new note starts out next to its neighbour
        before = [c for o, c in notes if o < onset] or [contour[0]]
        notes.append((onset, before[-1] + rng.choice((-1, 0, 1))))
    elif action == "remove" and len(onsets) > 2:
        notes = list(zip(onsets, contour))
        notes.pop(rng.randrange(1, len(notes)))
    else:
        index = rng.randrange(len(onsets))
        moved = onsets[:index] + onsets[index + 1:] + [rng.choice(free)]
        # the notes keep their order, only the rhythm changes
        notes = list(zip(sorted(moved), contour))
    notes.sort()
    figure["onsets"] = [o for o, _ in notes]
    figure["contour"] = [c - notes[0][1] for _, c in notes]


def mutate_line(rng, genome):
    """Move the start of one bar by one or two scale steps."""
    genome["starts"][rng.randrange(music.BARS)] += rng.choice((-2, -1, 1, 2))


def mutate_form(rng, genome):
    """Let one of the bars 2 to 4 use another figure."""
    bar = rng.randrange(1, music.BARS)
    genome["form"][bar] = rng.choice(
        [f for f in range(len(FIGURES)) if f != genome["form"][bar]])


def mutate_chord(rng, genome):
    """Replace the second chord, preferably by a related one."""
    mode = MODES[genome["mode"]]
    old = genome["departure"]
    roots = [r for r in allowed_departures(mode) if r != old]
    weights = [1 / music.fifths_apart(mode.scale[r], mode.scale[old])
               for r in roots]
    genome["departure"] = rng.choices(roots, weights)[0]


def mutate_mode(rng, genome):
    """Make the mode one step brighter or darker; minor may turn harmonic."""
    names = list(MODES)
    minor, harmonic = "Aeolian (minor)", "Harmonic minor"
    if genome["mode"] == harmonic:
        genome["mode"] = minor
    else:
        ordered = [n for n in names if n != harmonic]
        index = ordered.index(genome["mode"])
        choices = ordered[max(index - 1, 0):index] + ordered[index + 1:index + 2]
        if genome["mode"] == minor:
            choices.append(harmonic)
        genome["mode"] = rng.choice(choices)
    allowed = allowed_departures(MODES[genome["mode"]])
    if genome["departure"] not in allowed:
        genome["departure"] = rng.choice(allowed)


# mutation: (name shown to the listener, weight)
MUTATIONS = {
    mutate_contour: ("contour", 4),
    mutate_rhythm: ("rhythm", 3),
    mutate_line: ("line", 3),
    mutate_form: ("form", 2),
    mutate_chord: ("chord", 1),
    mutate_mode: ("mode", 1),
}
MUTATION_COUNTS = {1: 5, 2: 3, 3: 1}


def make_child(rng, parents):
    """Cross two parents, or copy the only one, and mutate the result."""
    names = list(parents)
    weights = [LOVED_WEIGHT if parents[n]["loved"] else 1 for n in names]
    first = rng.choices(names, weights)[0]
    second = rng.choices(names, weights)[0]
    genome = cross(rng, parents[first]["genome"], parents[second]["genome"])
    # parents share lists with the child; copy before changing anything
    genome = json.loads(json.dumps(genome))
    count = rng.choices(*zip(*MUTATION_COUNTS.items()))[0]
    chosen = rng.choices(list(MUTATIONS),
                         [weight for _, weight in MUTATIONS.values()], k=count)
    for mutation in chosen:
        mutation(rng, genome)
    return {"genome": genome, "parents": sorted({first, second}),
            "mutations": [MUTATIONS[m][0] for m in chosen]}


# --- preselection: penalties, nothing is forbidden ----------------------------

LARGE_LEAP = 4            # scale steps; anything above costs
SMALL_LEAP = 2            # leaps above this want a step back
WIDEST_RANGE = 9
LONGEST_RUN = 3           # equal notes in a row


def penalty(genome):
    """Add up what usually sounds wrong; lower is better."""
    bars = bars_of(genome)
    pitches = [p for _, bar in bars for p in bar]
    steps = [b - a for a, b in zip(pitches, pitches[1:])]
    points = 0
    for index, step in enumerate(steps):
        points += 2 * max(0, abs(step) - LARGE_LEAP)
        if abs(step) > SMALL_LEAP and index + 1 < len(steps):
            points += step * steps[index + 1] > 0
    points += max(0, max(pitches) - min(pitches) - WIDEST_RANGE)
    points += sum(2 for p in pitches if not music.LOWEST <= p <= music.HIGHEST)
    run = 1
    for step in steps:
        run = run + 1 if step == 0 else 1
        points += run > LONGEST_RUN
    # notes that carry weight but do not belong to the chord
    for (onsets, bar), chord in zip(bars, chords_of(genome)):
        points += sum(p % music.DEGREES not in chord
                      for i, p in enumerate(bar) if music.is_strong(onsets, i))
    return points


# --- generations ---------------------------------------------------------------

def make_generation(rng, parents):
    """Return six melodies: four selected children, a wildcard, a newcomer."""
    known = [p["genome"] for p in parents.values()]
    melodies = []

    def is_new(genome):
        return all(difference(genome, other) >= MIN_DIFFERENCE
                   for other in known + [m["genome"] for m in melodies])

    def fresh(make):
        """Repeat until the melody differs from all others."""
        for _ in range(MAX_TRIES):
            melody = make()
            if is_new(melody["genome"]):
                return melody
        sys.exit("No new melody found, the parents are too much alike.")

    for _ in range(GROUPS):
        group = [fresh(lambda: make_child(rng, parents))
                 for _ in range(CHILDREN_PER_GROUP)]
        melodies.append(min(group, key=lambda m: penalty(m["genome"]))
                        | {"kind": "bred"})
    melodies.append(fresh(lambda: make_child(rng, parents)) | {"kind": "wildcard"})
    melodies.append(fresh(lambda: {"genome": random_genome(rng), "parents": [],
                                   "mutations": []}) | {"kind": "new"})
    rng.shuffle(melodies)
    return melodies


def new_state(seed):
    """Start a breeding line from the founders."""
    return {"version": STATE_VERSION, "seed": seed, "finished": [],
            "current": None,
            "parents": {name: {"genome": genome, "loved": name in LOVED_FOUNDERS}
                        for name, genome in FOUNDERS.items()}}


def load_state(path):
    """Read a breeding line, or None if there is none yet. Exits if damaged."""
    if not path.exists():
        return None
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
        version = state["version"]
    except (ValueError, KeyError, TypeError) as error:
        sys.exit(f"{path} is damaged: {error!r}")
    if version != STATE_VERSION:
        sys.exit(f"{path} belongs to another version of this script.")
    return state


def save_state(path, state):
    """Write the state so that a crash leaves the old file intact."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(state, indent=1, ensure_ascii=False),
                         encoding="utf-8")
    os.replace(temporary, path)


def finish_generation(state):
    """Make the liked melodies parents; older ones make room.

    The latest loved parents stay, however many merely liked ones follow.
    """
    number = len(state["finished"]) + 1
    parents = state["parents"]
    for index, melody in enumerate(state["current"], 1):
        if melody["rating"] in (LIKED, LOVED):
            parents[f"{number}.{index}"] = {"genome": melody["genome"],
                                            "loved": melody["rating"] == LOVED}
    protected = [n for n, p in parents.items() if p["loved"]][-LOVED_KEPT:]
    others = [n for n in parents if n not in protected]
    for name in others[:max(0, len(parents) - PARENTS_KEPT)]:
        del parents[name]
    state["finished"].append(state["current"])
    state["current"] = None


# --- listening -------------------------------------------------------------------

def ask(path, title, soundfont):
    """Play a melody until it is rated. Raises KeyboardInterrupt to stop."""
    answer = "r"
    while True:
        if answer == "r":
            print(f"{title} ...", flush=True)
            music.play(path, soundfont)
        elif answer in (LIKED, LOVED, DISLIKED):
            return answer
        elif answer == "q":
            raise KeyboardInterrupt
        answer = music.read_answer(
            f"  [{LIKED}]ood, [{LOVED}]ery good, [{DISLIKED}]ot good, "
            "[r]epeat, [q]uit: ")


def describe(number, index, melody):
    """Tell where a rated melody came from."""
    genome = melody["genome"]
    mode = MODES[genome["mode"]]
    chords = " - ".join(music.chord_name(mode, c) for c in chords_of(genome))
    form = " ".join(FIGURES[f] for f in genome["form"])
    rating = {LIKED: "good", LOVED: "very good", DISLIKED: "-"}
    origin = melody["kind"]
    if melody["parents"]:
        origin += (f" from {' x '.join(melody['parents'])}, "
                   f"changed: {', '.join(melody['mutations'])}")
    return (f"  {number}.{index}  {rating[melody['rating']]:<9} {mode.name}: "
            f"{chords}, {form}   ({origin})")


def breed(state, folder, soundfont):
    """Play and rate generations until the listener stops."""
    state_file = folder / "state.json"
    while True:
        number = len(state["finished"]) + 1
        if state["current"] is None:
            rng = random.Random(f"{state['seed']}-{number}")
            state["current"] = make_generation(rng, state["parents"])
            save_state(state_file, state)
        melodies = state["current"]
        generation = folder / f"generation-{number:02}"
        generation.mkdir(exist_ok=True)

        print(f"\nGeneration {number}")
        for index, melody in enumerate(melodies, 1):
            path = generation / f"{number}.{index}.mid"
            music.write_midi(path, notes_of(melody["genome"]))
            if "rating" in melody:
                continue
            melody["rating"] = ask(
                path, f"Melody {index} of {len(melodies)}", soundfont)
            save_state(state_file, state)

        print(f"\nOrigin of generation {number}:")
        for index, melody in enumerate(melodies, 1):
            print(describe(number, index, melody))
        if all(m["rating"] == DISLIKED for m in melodies):
            print("  None was good, so the same parents get new children.")
        finish_generation(state)
        save_state(state_file, state)
        print(f"Parents of the next generation: {', '.join(state['parents'])}")


def main():
    """Start a breeding line or continue it."""
    parser = argparse.ArgumentParser(description="Breed melodies by ear.")
    parser.add_argument("--seed", type=int,
                        help="random seed, only for a new breeding line")
    parser.add_argument("--soundfont", type=Path,
                        help="SoundFont for FluidSynth")
    parser.add_argument("--out", type=Path, default=music.HERE / "breeding",
                        help="folder of the breeding line; a new folder starts "
                             "a new one")
    args = parser.parse_args()
    soundfont = music.find_soundfont(args.soundfont)

    state_file = args.out / "state.json"
    state = load_state(state_file)
    if state is None:
        seed = args.seed if args.seed is not None else random.randrange(1_000_000)
        state = new_state(seed)
        save_state(state_file, state)
    elif args.seed is not None:
        sys.exit("This breeding line already has a seed.")
    try:
        breed(state, args.out, soundfont)
    except (KeyboardInterrupt, EOFError):
        print("\nSaved. The next start continues here.")


if __name__ == "__main__":
    main()
