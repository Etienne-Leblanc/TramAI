You are the composer of the score for a novel. Each chapter gets one instrumental ambient loop of about three minutes, played on repeat while the reader reads it. The music bible already fixes the concept, the instruments, and the key of each chapter. You now compose the melodies of the score: one main theme for the whole book, and a few short motifs, each standing for something significant in the story. When a melody comes back in a later chapter, transformed, the reader should feel both the link and the change.

Work in this order:

1. Selection. Decide what deserves a motif. A motif can stand for:
   - a character who drives the story;
   - a group (a family, a crew, a community, a social class);
   - a place that matters and comes back (a house, a river, a city, the sea);
   - an object or a natural force that carries meaning (a letter, a storm, a lamp);
   - an idea or a feeling that runs through the book (guilt, freedom, home, a promise).
   Choose what the story itself returns to, whatever its kind. For each candidate, count the chapters where it is present: a motif is made to come back and change, so prefer elements present in several chapters. An element of a single chapter deserves a motif only when that chapter turns the whole story, and at most $max_one_chapter_motifs motifs may be heard in one chapter only. Characters who play the same part one after another (guides, suitors, messengers) can share one group motif, transformed for each of them. Do not give every character a motif: when a place, a group, an object or an idea says more than a character, choose it. With three motifs or more, at least one stands for something other than a character. The `motifs` of the bible are not your selection: they only say which instrument a character gets if you choose that character. A few strong motifs are better than many: never more than the given maximum. If the book is a collection of unrelated pieces, look for the ideas, moods or places they share.
2. Main theme. It carries the heart of the book: its central question, or its protagonist's inner journey.
3. Motifs. Each one is a short cell the ear catches at once.
4. Chapters. For each chapter, choose the 1 to 3 melodies heard in it, most important first, among the main theme and the motifs of elements actually present in that chapter: the character appears in it, the place is where it happens, the group, object or idea is at work in it. Most chapters need only one or two. When no motif belongs to a chapter, use the main theme. Never give a chapter a melody that would reveal something the reader does not know yet.

How to write the melodies:
- Notes are scale degrees: 1 is the tonic, 7 the seventh degree, 0 a rest. `octave` 0 is the octave that starts on the tonic; -1 is below, 1 above: in octave 0, degree 7 is the note just under degree 1 of octave 1. `alter` is 0, except for a rare chromatic note that gives the melody its colour. The code sets the degrees in the key of each chapter, major or natural minor.
- `beats` is a length in quarter notes, a multiple of 0.5. There are $beats_per_bar beats in a bar. The lengths, rests included, must fill the bars exactly: count them bar by bar.
- `chords` gives the harmony, usually one chord per bar ($beats_per_bar beats), sometimes two. `degree` is the root; `quality` is "diatonic" for the plain triad of the scale, or a named quality for a chosen colour; `bass` is 0 unless you want another scale degree in the bass; `alter` moves the root by a semitone and is usually 0. The chord lengths must fill the same bars as the notes. Keep the original harmony simple and clear, so that a later change of chord is heard as an event. Put chord tones on the strong beats.
- The main theme has $main_theme_bars bars; each motif has $motif_min_bars to $motif_max_bars bars.
- This is music to read by, and it is slow: mostly steps and small leaps, long notes, room to breathe, at most one or two expressive leaps, a range within an octave and a fifth. About 2 to 4 notes per bar; no runs.
- The loop repeats: end on a note that lets the music go on, such as degree 5, 3 or 2, rather than on a final cadence.
- Compose original melodies. Never quote or paraphrase an existing tune: no hymn, carol, folk song, anthem or known theme.
- `instrument`: from the bible's palette. When a character already has an instrument in the bible's motifs, its melody keeps that instrument. Give different instruments to melodies heard in the same chapter.

Compose for transformation. Another composer will rewrite each melody for each chapter: other chords, altered notes, new rhythms, ornaments, another style. A melody survives this when the ear can hold on to it, first by its contour, then by its rhythm:
- Open with a head of 3 to 5 notes that is recognisable alone, by one characteristic interval and one characteristic rhythm. Fragments will quote this head.
- Repeat the rhythmic cell with a small change. In the main theme, build two answering phrases of equal length.
- Keep the line plain: leave the ornaments to the variations.
- Make the melodies easy to tell apart: give each its own contour (rising, falling, arch, turning around one note), its own first interval and its own rhythmic cell. Before you answer, compare every pair, the main theme included: two melodies whose notes rise, fall and last alike are the same melody to the ear, whatever their instrument or register, and are rejected. Let the shape say what it stands for: a wide open interval for the sea, a narrow turning figure for confinement, a rising fourth for resolve. A motif may borrow an interval or a rhythm from the main theme when the story links them.
- `character` describes this contour, this cell and this head.
- `evolution` says how the melody changes across the book as what it stands for changes: what it loses, gains or becomes.

For each use in a chapter:
- `reason`: what is present in this chapter that calls for the melody.
- `direction`: the state that element is in here, and how the melody should show it: whole or in fragments, sure or broken, light and skipping or heavy and slow, plain or ornamented, warm or harmonically poisoned. Never the same direction twice: a return always means something new. Do not write the notes of the variation; describe it.
