# Subject profiles

One file per subject. The file name is the subject id used everywhere
(web form, `--subject` on the command line, the worker): `physics.yaml` is
`physics`.

To add a subject, copy one of these files, rename it, and change the
contents. Then add the same id and name to `web/lib/subjects.ts` so the
upload form offers it. Nothing else needs to change.

| Key | What it does |
|---|---|
| `name` | Shown in the web app and the reports |
| `exam` | Exam named on the concept-sheet sign-off, e.g. `NEET` |
| `whisper_prompt` | Vocabulary hint for Whisper. Subject terms here are spelled correctly far more often |
| `claim_units` | Regex fragments. A number followed by one of these is listed on the concept sheet for checking |
| `confusable` | Pairs a slip of the tongue swaps. Flagged when both are said within a minute |
| `config` | Overrides for `config.yaml`, e.g. a longer pause threshold for subjects with board work |
