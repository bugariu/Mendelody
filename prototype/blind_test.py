#!/usr/bin/env python3
# SPDX-FileCopyrightText: Doru Julian Bugariu <julian@bugariu.eu>
#
# SPDX-License-Identifier: GPL-2.0-or-later
"""Blind test: did breeding make the melodies better?

Every pair has one bred melody of the first generations and one of the last
ones. Wildcards and newcomers do not take part, because they show little of
what breeding did. Which melody is which is told at the end.

The breeding line is only read. The result is saved next to it, once: after
that the solution is known, so the test cannot be repeated with this line.
"""

import argparse
import json
import random
import sys
from pathlib import Path

import breed
import listening_test as music

EARLY = (1, 2)            # generations compared with each other
LATE = (9, 10)


def bred_melodies(state, generations):
    """Return {name: genome} of the bred melodies in these generations."""
    return {f"{number}.{index}": melody["genome"]
            for number in generations
            for index, melody in enumerate(state["finished"][number - 1], 1)
            if melody["kind"] == "bred"}


def make_pairs(rng, state, folder):
    """Pair early with late melodies at random, each melody used once.

    Returns pairs as {"a": ..., "b": ...}. The late melody comes first in half
    of the pairs, so that a habit of preferring A or B cannot decide the test.
    """
    folder.mkdir(exist_ok=True)
    groups = []
    for is_late, generations in ((False, EARLY), (True, LATE)):
        melodies = list(bred_melodies(state, generations).items())
        rng.shuffle(melodies)
        groups.append([{"name": name, "late": is_late, "genome": genome}
                       for name, genome in melodies])
    pairs = []
    for index, (early, late) in enumerate(zip(*groups)):
        first, second = (late, early) if index % 2 else (early, late)
        pairs.append({"a": first, "b": second})
    rng.shuffle(pairs)
    for number, pair in enumerate(pairs, 1):
        for letter, half in pair.items():
            # the file name must not give the origin away
            half["file"] = folder / f"{number}{letter}.mid"
            music.write_midi(half["file"], breed.notes_of(half["genome"]))
    return pairs


def report(pairs):
    """Print the origin of every melody and what the answers are worth."""
    print("\nSolution:")
    wins = total = 0
    for number, pair in enumerate(pairs, 1):
        better = pair["better"]
        if better in ("a", "b"):
            total += 1
            wins += pair[better]["late"]
            verdict = (f"better: {better.upper()} = "
                       f"{'LATE' if pair[better]['late'] else 'EARLY'}")
        else:
            verdict = "neither" if better == music.NEITHER else "both good"
        print(f"  {number}  {verdict:<19}A = {pair['a']['name']:<5} "
              f"B = {pair['b']['name']}")
    answers = [pair["better"] for pair in pairs]
    print(f"\nThe LATE melodies won {wins} of {total} decided pairs. "
          f"Neither: {answers.count(music.NEITHER)}, "
          f"both good: {answers.count(music.BOTH)}.")
    p = music.chance(wins, total)
    print(f"  Pure chance would do this well or better in {100 * p:.1f} % of "
          "all cases: "
          + ("a clear difference." if p < music.CLEAR_P else "no proof."))


def main():
    """Run the test once and save the answers."""
    parser = argparse.ArgumentParser(
        description="Blind test: first against last generations.")
    parser.add_argument("--soundfont", type=Path,
                        help="SoundFont for FluidSynth")
    parser.add_argument("--line", type=Path, default=music.HERE / "breeding",
                        help="folder of the breeding line")
    args = parser.parse_args()

    result_file = args.line / "blind-test.json"
    if result_file.exists():
        sys.exit(f"This line is already tested, see {result_file}.")
    state = breed.load_state(args.line / "state.json")
    if state is None:
        sys.exit(f"No breeding line in {args.line}.")
    if len(state["finished"]) < max(LATE):
        sys.exit(f"The test needs {max(LATE)} rated generations, "
                 f"this line has {len(state['finished'])}.")
    soundfont = music.find_soundfont(args.soundfont)
    pairs = make_pairs(random.Random(), state, args.line / "blind-test")

    print(f"{len(pairs)} pairs of short melodies, about 12 seconds per melody. "
          "What is behind them is told at the end.")
    try:
        for number, pair in enumerate(pairs, 1):
            print()
            pair["better"] = music.ask_better(
                pair, f"Pair {number} of {len(pairs)}", soundfont)
    except (KeyboardInterrupt, EOFError):
        sys.exit("\nStopped, nothing is saved. The next start mixes new pairs.")

    # report first: a full disk must not cost the listener the result
    report(pairs)
    result = [{"a": pair["a"]["name"], "b": pair["b"]["name"],
               "better": pair["better"]} for pair in pairs]
    result_file.write_text(json.dumps(result, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
