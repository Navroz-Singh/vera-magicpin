# Language decision · 0.9.0

Use deterministic templates, approved wording variants and rule-based intent detection in the running bot. All language choices occur after eligibility and ranking. Sender, recipient, permissions, event IDs, action and cited values remain under application control. Retain supplied business names and honorifics. Never infer an honorific, gender or language from a name.

## Development comparison

The trace in tools/compare/baseline-v0.8.json records Phase 8 rules with Phase 7 wording. It includes 90 development rows plus one positive fixture per strategy. The 26 positive fixtures include test-only date or evidence corrections and overlap some development scenarios. The 116 rows are regression checks, not independent evaluation samples. Each gets a fresh store. For a send, the trace records the plan, claims by index, public action, acceptance or slot choice and STOP. Skips are explicit. No held-out variant is requested by the comparison.

Two fresh Python processes replayed the same stream. Both emitted identical canonical JSON. Of 116 rows, 56 sent and 60 skipped. Wording changed on 44 rows. There were zero changes to recipient, sender, CTA, event identity, supporting evidence, promised action, reply action or wait duration. The comparison intentionally allows language, template wording and rationales to vary against the older baseline. The two fresh candidate runs must match byte for byte, including message text. Run python -m tools.compare to repeat the check.

## Small offline experiment

A local multinomial Naive Bayes classifier learned six intent labels from short synthetic examples. A separate classifier proposed an approved wording key from three possible keys. Only a preselected language and an exact approved text for the intended action could pass the structured output guard. The trial runs under tools/compare and the server never imports it.

On 16 hand-authored development probes the rules matched 16 expected intents and the classifier matched 14. Four of six wording selections matched the requested key and language. These small probes overlap the wording of training examples. The counts do not establish real-world accuracy or language quality. No external generative model or official judge was evaluated. There was no demonstrated improvement to justify adding a runtime model.

## Failure policy

The structured comparison rejects malformed data, altered numbers, extra questions, changed language, URLs, injected instructions and extra fields. Provider errors are simulated offline. Missing or rejected variants retain local wording. A final safety or evidence failure prevents sending an unsafe message. Unsupported language combinations can retain English. Tests also cover preference changes, stale information, role mismatches, automated messages and replayed turns. The final product still needs independent evaluation in Phase 10.
