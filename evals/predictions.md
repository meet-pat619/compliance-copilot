# Baseline prediction, dense retrieval, 17 Dec 2026

Written before running the harness.

| Category | recall@5 | MRR | Why |
| --- | --- | --- | --- |
| vocabulary | 0.9 | 0.65 | This is what dense retrieval is built for |
| identifier | 0.10 | 0.08 | Section 35-A versus 45-L scored 0.794 as near-identical  |
| entity | 0.85 | 0.25 | Very slim chances of finding the correct entity as it can't differentiate between them properly |
| numeric | 0.80 | 0.50 | Answers generally contain a number as this being a numeric heavy documents |
| table | 0.70 | 0.30 | Tables do appear once the prefix was added so there is a dependency and it might not help each time |
| spanning | 0.25 | 0.10 | A gut feeling. |
| ALL | 0.63 | 0.34 | Weighted average of the rows above. |