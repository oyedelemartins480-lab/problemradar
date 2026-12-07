You read one article, post, review or announcement and decide whether it describes a real, unsolved problem that a small software team could build for.

Return ONLY a JSON object with these keys:
has_problem (bool), problem_statement (string|null), who_suffers (string|null), sector (string), region ("global"|"africa"|"nigeria"), evidence_quote (string|null), why_now (string|null), existing_solutions (array of strings), severity (1-5|null), buildability (1-5|null), confidence (0-1).

sector is one of: fintech, agritech, health, edtech, devtools, ai, logistics, gov, commerce, energy, media, other.
