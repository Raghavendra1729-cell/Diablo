### what I tried (2026-12-14, tune questions only, n=48, collection diablo_cards2)

I compared one search over everything against two searches (profile files first, then everything else). Hit rate with Wilson 95% interval:

| lanes | hit rate | MRR |
|---|---|---|
| one lane, top 4 | 0.62 (0.48 to 0.75) | 0.50 |
| one lane, top 6 | 0.71 (0.57 to 0.82) | 0.52 |
| two lanes, 2 profile + 4 other | 0.65 (0.50 to 0.77) | 0.31 |
| two lanes, 2 profile + 6 other | 0.73 (0.59 to 0.83) | 0.32 |

With the same 6 chunks, one lane did better than two lanes. Two lanes found one more profile question out of 9, which is within noise, and put the profile chunks first, which lowers MRR. A candidate pool of 2x or 5x gave the same numbers. I kept one lane with the top 6 and 2x. The code for the two lanes is not kept.

### what I tried second (2026-12-14, tune questions only)

READMEs and docs often fill the top 6, so for code questions no file card came back. I tried keeping the top 4 of the normal search and adding the top 2 (or top 3 of 3+3) hits of a second search that only looks at file cards. Hit rate by what the question needs, tune, n=9 profile, 11 docs, 28 code, 48 overall:

| search | overall | profile | docs | code |
|---|---|---|---|---|
| one lane, top 6 | 0.71 | 0.89 | 0.91 | 0.57 |
| top 4 + 2 file cards | 0.75 | 0.89 | 0.82 | 0.68 |
| top 3 + 3 file cards | 0.73 | 0.78 | 0.82 | 0.68 |

Code gained 3 questions out of 28 and docs lost 1, which is inside the noise. Search then read on the 11 tune code questions with a fact stayed at 2 of 11 (0.18, interval 0.05 to 0.48) for every variant.

I also tried reading a card only when the question shares an identifier term with the card path or symbol names. With the extra cards it still read code for 64% of docs questions and 56% of profile questions (and for 93% of code questions), so it does not separate them. I kept the one lane with the top 6 and always the same read rule. The extra search is not in the code.

### code read after search (2026-12-15, tune only for the choice)

I checked why search then read found the fact in only 6 of 20 questions. In 13 of the 14 misses the right file card was not in the top 6 at all (README chunks filled it), so there was nothing to read. None of the 20 had a profile chunk first, so that skip was not the cause. One miss (q039) had the card but the window missed, and reading the card directly misses it too.

Reading the right card from the top 6 instead of the first two would not help. What I changed: when fewer than two file cards are in the results, I add file cards from the repo most of the results come from, ranked by the words of the question only (sparse, not meaning), and read up to two cards in total. The ranking gets this wrong often, but meaning-and-words together did worse in my try (tune 2 of 11, same as before).

Search then read with the fact in the window, end to end: tune 2 of 11 before, 3 of 11 after; holdout 4 of 9 before, 6 of 9 after (20 of 20 questions: 6 before, 9 after). The gain is small and the tune side moved by one question. The search ranking is not changed by this, the cards are only added for reading. The retrieval run still came out a little different (holdout 0.66, MRR 0.50) because I had added two knowledge files the same day (the collection grew from 1,124 to 1,131 points): contact details moved out of highlights.md into contact.md, and two profile questions lost their expected file. After I let the contact questions accept contact.md, the next run had holdout 0.69 and MRR 0.53. That run's result file was overwritten by later runs; the current [latest.md](results/latest.md) was a later run (holdout 0.72, MRR 0.51 at the time). The added cards only come from his own work, never from third-party files.

### a place for my notes (2026-12-15)

"what's his email?" got six repo docs (one with a `NOTIFY_EMAIL` setting) and no note, though contact.md answers it; contact.md was 8th by meaning and not in the top 8 by words. Before, my notes were only added when the question named a repo (the best two, in the last places). I compared rules on the same collection ([notes-slot.json](results/notes-slot.json)):

| rule | tune hit rate, MRR | holdout hit rate, MRR |
|---|---|---|
| before | 0.69, 0.48 | 0.72, 0.50 |
| notes only when a note ranks first and no repo is named | 0.62, 0.46 | 0.69, 0.48 |
| at least one note, in the last place | 0.71, 0.49 | 0.72, 0.50 |
| at least two notes, in the last places | 0.65, 0.47 | 0.69, 0.49 |

Keeping only notes when a note ranks first dropped docs questions on tune from 0.91 to 0.64, so I did not keep it. One note in the last place found every profile question on tune (9 of 9, before 8 of 9) and lost one docs question; holdout did not change. I kept that one. The same day I added a list of my other public repos with their GitHub descriptions to project_index.md, so a question about a repo that is not indexed finds a line about it; the run after that is in [latest.md](results/latest.md) (holdout 0.72, MRR 0.50).

### which sources to show under an answer (2026-12-15)

The list under an answer showed every chunk that went into the prompt, so "what's his email?" listed contact.md and seven repo docs that have nothing to do with it. I tried showing only my notes plus the chunks of repos the answer names by name, or only my notes when it names no repo, and everything when that would leave nothing. I asked 15 questions (facts, projects, the gateway and Sasta Ollama, email, TA work, RAG) and judged each source by hand against the answer.

| | sources shown | do not back the answer | backing sources dropped |
|---|---|---|---|
| every chunk | 99 | 25 | |
| notes + repos the answer names | 78 | 4 | 0 |

I judged "before" and "after" on two separate runs of the same questions against the hosted model (the answers were close but not word for word), and also applied the new rule to the "before" answers: it dropped the same 21 and nothing that backed an answer. What is left: config and HTML file cards of a repo the answer does name, and a repo whose name is a common word ("portfolio assistant" keeps the Portfolio README). Kept.

### headings in prose chunks (2026-12-15)

Each prose chunk now starts with the headings it sits under, so a chunk from the middle of a section still says which section it is from. I rebuilt the eval collection's doc and profile chunks from the pinned corpus and ran the eval again. Holdout hit rate stayed 0.72 and MRR went from 0.50 to 0.505 (one question moved up a place). Tune hit rate went from 0.71 to 0.67, MRR stayed 0.49. The groups are small and one question is about 0.02 of tune hit rate, so I read this as no clear change and kept the headings, because they help a reader of the sources. The corpus did not change; the five repos added to the live index are not in it.

### which sources to show, second try (2026-12-15)

Two answers showed too little under the first rule. "How does the HTTP server pick a worker thread?" used the README and `server.py` but listed only one notes file, because the answer says "the server" and never the repo's full name. A FastAPI answer was reported to name four repos and show one. The new rule keeps, besides my notes, every chunk of a repo the answer names in any case or by a shorter form (the last two or more words of the name, "and" for a lone "n": "HTTP server", "Lost and Found", "notebook LM"), or whose file it names (`server.py`; not README, index, main or `__init__`). Search still uses only full names, so ranking does not change.

The earlier 15 questions were not written down, so I wrote 15 of the same kinds (email; study and CGPA; LeetCode; skills; SastaNotebookLm; the web automation agent; the HTTP server and its tests; Lost-n-Found; the gateway; Sasta Ollama; how the three connect; TA work; RAG projects; Persona-Ai; payments and Razorpay) plus the two above ("How does the HTTP server pick a worker thread?", "which of his projects use FastAPI?"). I asked each once against the hosted model on `diablo_v3`, kept the answer and every chunk that went into the prompt, and applied both rules to the same answers. I judged each chip against the answer by hand: it backs the answer when it holds a fact the answer states.

| rule | chips shown | do not back the answer | backing chips dropped |
|---|---|---|---|
| notes + repos named in full | 93 | 34 | 5 |
| notes + repos named in any form or by a file | 100 | 36 | 0 |

The only answer that changed is the HTTP-server one: it now shows the README chunks, the repo card and `server.py` (5 back it) and also `testing/client.py` and the security part of the README (2 do not). The FastAPI answer named six repos this time, and the context held chunks of only two of them (the Diablo repo card and the razor_pay-hackathon README) plus notes; both rules showed all six of its chips, so I could not reproduce "four named, one shown". Most chips that do not back an answer are notes chunks, which both rules always keep (for example the resume's header under the CGPA answer). Kept the new rule.

### which sources to show, third try (2026-12-15)

Three kinds of answer still lost their repo rows. A follow-up ("Does it support keep-alive connections?" after an HTTP-server turn) answered from the README and said "the README", so no repo was named and only notes were listed. An answer about a repo the question names in full ("How does his Typeahead-System rank suggestions?") said "the system" and listed one notes chunk. And a notes chunk was always listed, also under an answer that used none of it. The new rule: a repo counts as named when the answer or the question names it, and for a follow-up the two questions before it count as part of the question, the same way the search query is built. A notes chunk is listed when no repo is, or when the answer has at least three words that are in that chunk and in none of the listed repo chunks.

I asked 12 questions once before and once after against the hosted model on `diablo_v3`: the HTTP-server starter, the keep-alive follow-up, a six-part question about ExpenseTracker and HostelHub, email, CGPA, SastaNotebookLm, Lost-n-Found against SmartMenuApp, kyrosaga and Typeahead-System (both indexed today), a "what database does it use?" follow-up, the FastAPI list, and the TA work. The answers of the two runs were close but not word for word. I judged each row by its file and lines against what the answer states, without opening every chunk, so the middle column is rough.

| rule | rows shown | do not back the answer | backing rows missing |
|---|---|---|---|
| notes + repos the answer names | 66 | 21 | 7 |
| repos the answer or question names, notes only when used | 72 | 19 | 0 |

The 7 missing rows were the README chunks under the keep-alive answer and the README chunks and `routes.py` under the Typeahead answer; both answers now list them. The rows that still do not back an answer are mostly the two files read for code when the question is not about code (`index.html`, `tsconfig.json`, a Dockerfile, two uploaded JSON files) and notes chunks under an answer that is all notes (the CGPA and TA answers list five or six notes chunks and use two or three). The six-part question kept its ExpenseTracker and HostelHub rows in both runs, so I could not reproduce it showing only notes.

The starter "How does his HTTP server limit how many requests it handles at once?" got `server.py` in both runs, read from line 1, and both answers took the 10 worker threads from the README; the second also cited `server.py`. So the file is found and read, but the lines read are the top of the file, not always the ones with the pool size, and the model leans on the README. Code is not read at all when the first search result is one of my notes, which may be what happened in the run that showed no code row. I would not promise a code row for this starter.
