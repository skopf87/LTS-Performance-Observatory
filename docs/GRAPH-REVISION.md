# Revised #311061 candidate

The complete treeless fetch is shadow-only. Keep the existing shallow graph authoritative; a distinct candidate repository has a time limit and a polled disk-size cap. Validate actual graph existence and git commit-graph verify. Candidate failure or routing disagreement blocks promotion. The cap is not a hard wire-byte cap and graph construction has its own command timeout.

The local fixture exercises actual pinned batch_heads.py describe and files, with recent and older parent commits and forced cap rejection. A wider ancestry set can change routing by design, so do not adopt complete history without a policy for preserving the bounded eligibility semantics. The next gates are merges-mode and cached-route tests, a representative real upstream history, and network cost measurement. No upstream change or production switch is authorized by this experiment.
