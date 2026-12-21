# Section finder test set

`cases.jsonl` holds the cases used to score the section finder (`scripts/eval_section_finder.py`, Task 22). Each
line is one JSON object:

```json
{"id": "c01", "kind": "criminal", "lang": "hinglish", "story": "…", "expected": ["BNS 318(4)"],
 "source": {"url": "https://indiankanoon.org/doc/…/", "court": "Punjab-Haryana High Court", "year": 2023},
 "notes": "…"}
```

- `kind` is `criminal` or `civil`. `lang` is `hinglish`, `hi` or `en`.
- `expected` lists BNS / NI refs written the way the app writes them (`BNS 318(4)`, `NI 138`). The first one is the
  main section. Civil cases have `[]`: the right answer is "no confident match".
- `source` is the judgment the case is drawn from; `notes` say what the court decided and how the labels were set.

## How the cases were made

1. **Judgments.** Each case comes from a published judgment on Indian Kanoon, mostly High Court revisions and
   appeals against a magistrate's or sessions court's conviction, so the facts are the kind a district-court
   advocate hears. Civil cases come from decided suits and rent petitions (property, tenancy, contract,
   recovery).
2. **Labels are what the court found made out**, not the FIR's or the charge-sheet's list. Where the last court
   set a conviction aside, that section is left out; where a conviction was set aside entirely, the case was not
   used. Where an order confirms only some of the sections charged without saying which others survived, only the
   sections it names are labels (said in `notes`).
3. **IPC → BNS.** Most judgments are under the IPC. Each IPC section was converted through the app's own table,
   `app/data/ipc_bns.json` (the CAPT Bhopal correspondence table), never from memory. Where that table gives a
   sub-section (`420 → 318(4)`), the label keeps it.
4. **Liability provisions are not labels.** Sections that only extend liability to a group (IPC 34 / BNS 3(5)
   common intention, IPC 149) are left out, since they don't describe the client's grievance.
5. **Stories** are rewritten as the client would say it at a first meeting: no real names, no
   section numbers, no legal wording from the judgment, amounts rounded. Only facts the judgment records are used.
   46 cases: 36 criminal, 10 civil; 23 Hinglish, 13 English, 10 Hindi.

## Honest limit

The builder wrote the stories and labels from the judgments; **no advocate has reviewed them**. A court's
conviction is a fair label for "the sections a lawyer should consider", but a first-meeting story leaves out
evidence the court had, so some labels may be hard to reach from the story alone. The app therefore says the
finder was "tested on cases from judgments", never "verified by advocates".
