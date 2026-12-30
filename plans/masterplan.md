# Mendelody masterplan

Breeding music with genetic algorithms: a desktop app in C++/Qt, using the banny libraries.

## Requirements

- Three goals, built in this order, each using the one before:
  1. Ideas: pieces of about 8 bars for further editing, with MIDI export
  2. Songs: whole pieces that arrange several ideas
  3. Endless music: the evolution keeps running during playback
- No fixed genre: tempo, scale, swing, density and instruments are genes. The direction comes from the user's choices, later also from the playlist.
- Playlist as MIDI and as MP3/FLAC.
- Projects can be saved and loaded: settings, playlist, population, ratings, random seed.

## Design

- **Chromosome:** a recipe, not a list of notes: motifs plus transformations (repeat, transpose, vary, new pitches on the same rhythm), relative to the key. Rhythm and pitch contour are separate genes. Notes are generated from it.
- **Repetition is a gene per track:** guitars and bass repeat much more within 8 bars than vocals.
- **Two alleles per gene**, one from each parent. The dominant one is heard, the recessive one is passed on.
- **Form and line are genes:** which figure each bar uses, and on which note it starts.
- **Shared genes** (tempo, key, metre, chords) belong to the piece, all others to one track (melody, bass, chords).
- **Rating:** like or dislike per track. One click rates the whole piece, tracks are optional.
- **Music theory** works in three places, depending on how strict it should be:
  - Knowledge, fixed and the same for all pieces: scales, chords as stacked thirds, circle of fifths, what is typical for each mode. Notes are stored as scale steps on a time grid, so wrong notes and broken bars cannot arise.
  - Penalties before listening: many large leaps, a leap without a step back, an ending far from the tonic, too wide a range. They cost points but forbid nothing, because rock, metal and blues often break the classical rules.
  - Genes, where it is taste: mode, chord progression, density, leaps, amount of repetition. The rules themselves are not inherited, otherwise the piece with the laxest rules would win.
- **Modes:** the seven modes of the major scale plus harmonic minor (for the dominant seventh chord in minor). Ordered from bright to dark (Lydian to Locrian), neighbours differ in one note, so a mutation of the mode usually moves one step. Each mode has its own tension chord and characteristic note. Pentatonic and blues scales come later: stacking thirds does not work with five notes.
- **Chord mutation** prefers related chords: common notes, or neighbours on the circle of fifths.
- **Core without GUI:** evolution, theory rules and MIDI export can be tested without the app.

## Stage 0: analyse existing pieces

The chromosome is designed from what real pieces look like.

- [x] Small analysis: how motifs return, and starting values
- [ ] Postponed until after crawling: try further ways to get something useful out of MP3, measured against songs that exist as MP3 and as MIDI

### Finding: how motifs return (2026-12-23)

1,361 pieces from seven genres of [PDMX](https://zenodo.org/records/15571083), about 200 each, without license conflicts. In 8-bar passages, each melody bar was compared with the bars before it (1,127 pieces had suitable passages):

| Relation to an earlier bar | Share | By chance |
|---|---|---|
| identical | 19 % | 1 % |
| transposed, same rhythm | 5 % | 1 % |
| slightly varied | 6 % | 0.5 % |
| inverted | 0.9 % | 0.7 % |
| retrograde | 0.2 % | 0.2 % |
| same rhythm, other pitches | 17 % | - |
| new | 52 % | - |

"By chance": own rhythm, pitches from other pieces. Motifs shorter than a bar or shifted against the bar line are not counted.

Consequences for the chromosome:

- Rhythm and pitch contour are separate genes: 42 % of the bars reuse a rhythm, 24 % also the contour.
- Transformations: repeat, transpose, vary, new pitches on the same rhythm. No inversion or retrograde.
- Transpose mostly by one or two scale steps (68 % of the cases).
- Returns prefer a distance of 4 bars, then 2: the form gene works in 2- and 4-bar groups.
- The amount of repetition is a gene: identical bars range from 5 % (classical) to 30 % (electronic).
- It is a gene per track: in two metal songs, 32 to 50 % of the guitar bars repeat an earlier one within 8 bars, but only 4 % of the vocal bars.
- Whole songs need few building blocks: 215 bars of one guitar track consist of 48 different bars.

Starting values: melody steps 36 to 55 % seconds, 20 to 32 % repeated notes, 14 to 18 % thirds; middle half of the melody bars 2 to 6 notes (classical and folk 2 to 4). Tempo is not usable: a quarter to a half of the pieces say exactly 120, which is also the MIDI default.

### Finding: notes from MP3 (2026-12-23)

Trial with four songs: tracks separated with Demucs, notes read with Basic Pitch. By ear, none of the songs was recognizable in the resulting MIDI. The harmony over time matched the originals (chroma similarity 0.50 to 0.79, at most 0.44 when shifted in time). This was one combination of tools with nearly default settings, so the question stays open.

### Finding: decoding on the beat grid (2026-12-23)

Ten songs that exist as MP3 and MIDI, 60 seconds each, scored only where MIDI and recording demonstrably match. Tuned on four songs, tested on six others:

- Free note recognition is poor: 37 % of the recognized bass notes are right, 22 % of the guitar notes. Thresholds hardly matter; separating the tracks first does help.
- Asking for the strongest pitch per eighth note works better: bass 58 % right on the unseen songs (always guessing the most common tone: 34 %), guitar 62 % (50 %).
- Drums work best: kick F 0.69, snare F 0.73 on the unseen songs.
- No gain: averaging similar bars, separating into six instead of four tracks. Vocals are weak.
- By ear still poor. Next: decode the left and right guitar separately (their channels are almost independent in most songs), and a finer grid for fast playing.

### Finding: roles in metal and rock songs (2026-12-30)

272 different MIDI files, mostly metal and rock: about 30 years old transcriptions of unknown accuracy. 250 of them lie on the beat grid and were compared bar by bar, each bar with the 8 bars before it. Roles were assigned by track name and instrument, checked only in samples. Median over the songs:

| Role | Songs | identical | transposed | same rhythm only | new |
|---|---|---|---|---|---|
| Drums | 234 | 71 % | - | 2 % | 27 % |
| Bass | 230 | 61 % | 5 % | 12 % | 18 % |
| Guitar | 226 | 56 % | 2 % | 8 % | 31 % |
| Vocals | 153 | 21 % | 0 % | 13 % | 63 % |
| Lead guitar | 31 | 23 % | 0 % | 8 % | 60 % |

The medians are taken per column, so a row need not add up to 100 %.

- Repetition as a gene per track is confirmed. The 4 % for vocals in the finding above are at the low end: only 11 of 153 songs have so little.
- Vocals rarely enter on beat 1: after a rest 22 % of the entries are on it, 44 % in the second half of the bar (pickups), 35 % later in the first half.
- 53 % of the repeated vocal passages are one bar long, 34 % two or three bars.
- An eighth grid is enough for vocals from about 135 bpm. In slower songs only 47 % of the vocal bars fit (median).
- More than three equal notes in a row are normal in vocals: 12 times per song (median). The breeding script penalizes them.
- 92 % of the kick drum hits fall on a bass note (45 % by chance). Where bass and guitar strike together, the bass plays the lowest guitar note in 79 % of the cases (medians).
- Minor dominates: the minor third outweighs the major one in 206 of 248 songs. Aeolian fits best most often (117), then Phrygian (40) and Dorian (37), harmonic minor only twice. The tonic was estimated from the bass. This describes the style, not music in general, so the mode weights stay as they are.

### Finding: melodies in free music and in metal (2026-12-30)

Are the findings on vocals general, or only true for metal? Compared with PDMX pieces without license conflict that are traditional or by composers who died before 1955. **The PDMX genres pop, rock, metal and jazz were left out:** they contain well-known protected songs that uploaders marked as CC0. Same script for all groups, one melody track per piece, medians over the pieces:

| | Metal vocals | Traditional, sung | Traditional, instrumental | Classical, sung | Classical, instrumental |
|---|---|---|---|---|---|
| Pieces | 158 | 114 | 403 | 428 | 322 |
| Bar identical to one of the 8 before | 21 % | 30 % | 40 % | 6 % | 11 % |
| Bar with the same rhythm only | 13 % | 27 % | 27 % | 27 % | 31 % |
| Bars with a note on beat 1 | 57 % | 100 % | 100 % | 82 % | 92 % |
| Entries on beat 1 (*) | 20 % | 30 % | 31 % | 28 % | 31 % |
| Entries in the second half of the bar (*) | 47 % | 55 % | 57 % | 49 % | 48 % |
| Notes in runs of more than three equal ones | 19 % | 4 % | 0 % | 5 % | 0 % |
| Repeated passages of one bar (*) | 53 % | 42 % | 38 % | 62 % | 48 % |

(*) counted over all pieces of the group. Entry: first note after a rest or a long note, at least 1.5 quarters after the last one began.

- General: phrases often begin with a pickup. Between the pickups the bars still have a note on beat 1, less often in metal.
- General: repeated passages are one bar long in 38 to 62 % of the cases, so the length of a figure should vary.
- In this older music, reusing a rhythm with new pitches is about twice as common as in metal vocals.
- In metal, but rare in this older music: long runs of equal notes, and bars without a note on beat 1. That does not make them special to metal, because no other modern style was compared here. Both are taste, so they become genes.

## Crawling: one voice, four bars

Answers the core question before anything bigger is built: does breeding make music audibly better? Throw-away Python scripts, MIDI only, one voice, fixed tempo, tonic and sound. No alleles, no app, no MP3. Chords steer the melody but are not heard. Only the whole piece is rated.

- [x] Listening test 1, harmony knowledge: stopped after one round (2 of 5 liked with, 2 of 5 without). Julian: the melodies wander, the liked ones were only "less bad". Harmony gives fitting notes, but no direction.
- [x] Script for listening test 2: with and without a plan, both with harmony knowledge. The plan is a motif, a blueprint (such as A A' B A') and a line of target notes over the four bars. The halves of a pair are compared directly: which one is better, or neither, or both?
- [x] Listening test 2: stopped after two rounds, because three could no longer give a clear result. The plan won 4 of 7 decided pairs, so it is not proven to be better. One melody of 20 was worth hearing again: a four-note figure that moves down bar by bar in the same rhythm. Rare hits are what evolution is for, so breeding starts now.
- [x] Breeding script. Genes: mode with second chord, three figures (rhythm and contour separate), form, line. Founders: the four melodies of the two pairs rated "both good". Six melodies per generation: four children chosen by the penalties, each the best of 12, one wildcard that ignores the penalties, and one newcomer.
- [x] Scripts in English in `prototype/`, for Linux and Windows
- [ ] Try the scripts on a real Windows machine (so far only simulated)
- [x] 10 generations bred (60 melodies). No progress visible in the ratings: 17 of 30 liked in generations 1 to 5, 15 of 30 in 6 to 10. Bred melodies were liked as often (22 of 40) as wildcards (5 of 10) and newcomers (5 of 10). The line was inbred: 29 of 40 bred melodies start their first three bars on the same notes. The penalties hardly select: 39 of 40 bred melodies had none, and disliked melodies had no more than liked ones.
- [ ] Against inbreeding: parents that differ from each other, less weight for favourites, more newcomers
- [ ] After the blind test, from the findings on melodies: allow pickups before a figure that still starts on beat 1, make the length of a figure (1 to 3 bars) a gene, make the tolerance for repeated notes a gene instead of a fixed penalty
  - The genes must be able to reach old and modern styles. Lowest and highest median of the measured styles (from classical and traditional to pop, hip-hop and metal; statistics only): identical bars 6 to 44 %, same rhythm only 8 to 31 %, bars with a note on beat 1 57 to 100 %, notes in runs of more than three equal ones 0 to 30 %.
- [x] Script for the blind test: 8 pairs, a bred melody of generations 1 and 2 against one of 9 and 10. Measured beforehand: the late ones have 8 to 10 or 18 to 21 notes (early 11 to 18), 3 of 8 are in minor and 4 of 8 end on the high tonic (early none). Two late ones (9.6 and 10.5) are nearly the same melody.
- [ ] Blind test. Stage 1 starts only if the later melodies are clearly preferred: at least 7 of 8 decided pairs, or all of 5 to 7.

## Stage 1: ideas

- [ ] Project skeleton: C++/Qt, core library without GUI, tests
- [ ] Chromosome as a recipe per track, and the notes generated from it
- [ ] MIDI import and export
- [ ] Round-trip test: read a MIDI song, store it as recipes, write it as MIDI again. It must still sound like the song; notes that differ are counted. If not, fix the chromosome before going on.
- [ ] Two alleles per gene
- [ ] Crossover and mutation, reproducible from the random seed
- [ ] First breeding test: cross riffs of two known songs and listen
- [ ] Random first generation from the starting values of stage 0
- [ ] Theory rules as preselection
- [ ] App: listen, rate, breed the next generation
- [ ] Save and load projects
- [ ] Blind test: after about 10 generations, first against last generation, mixed and unlabelled. If the later pieces are not clearly preferred, fix chromosome or rating before going on.
- [ ] Family tree: listen to ancestors, cross any two pieces, branch off again

## Stage 2: songs

- [ ] Playlist analysis in the app: MIDI files, based on stage 0
- [ ] Playlist analysis in the app: MP3/FLAC, rough features such as tempo and key first
- [ ] Drums; starting rule: the kick drum falls on bass notes
- [ ] Song form as genes

## Stage 3: endless music

- [ ] Evolution during playback, with transitions between pieces

## Open questions

- [ ] MIDI import and export: a library or own code? (candidates and licenses not checked yet)
- [ ] Which synthesizer plays the pieces? (candidates and licenses not checked yet)
- [ ] Which library reads features from MP3/FLAC? (not checked yet)
- [ ] When does a recessive allele become audible, and can dominance itself mutate?
- [ ] What do ratings of shared genes such as chords follow from, if only single tracks are rated?

## Resolved

- Old and modern styles must both fit into the range of the genes; no style is preferred (2026-12-30)
- Music from the internet is used for analysis only if it is legal and free; a CC0 mark by an uploader is not enough for modern songs (2026-12-30)
- Crawl before walking: start with one voice and MIDI, refine when needed; the program knows chords, circle of fifths and modes from the start (2026-12-25)
- Stage 0 uses PDMX and throw-away Python scripts, reduced to motifs and starting values (2026-12-23)
- Goals and their order, no fixed genre, both playlist formats, C++/Qt, rating per track (2026-12-23)
