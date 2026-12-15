# Vera | Build and release plan

Build a stateful WhatsApp message engine for magicpin’s simulated judge. The finished product is one reachable HTTPS base URL that can accept fresh context, choose useful messages, handle replies and stay available through evaluation.

Work in order. Complete the five tasks within each phase from top to bottom. Run that phase’s tests and every earlier gate before moving on. Scope each phase’s exact counts to its own fixtures. Keep all completed features active in integrated tests. Only Phase 12 releases the product.

**12 phases · 60 ordered tasks · 26 trigger kinds · 30 mapped test pairs**

## Delivery sequence

| Phase | Entry requirement | Deliverable |
|---|---|---|
| 01 · Prepare the project and data | Supplied challenge pack | Reproducible dataset and test manifest |
| 02 · Freeze the interfaces | Phase 01 passed | Frozen HTTP and component contracts |
| 03 · Build state and the HTTP service | Phase 02 passed | Versioned store and warmup service |
| 04 · Resolve facts and permissions | Phase 03 passed | Verified facts, timing and permission checks |
| 05 · Ship one complete conversation | Phase 04 passed | Working merchant opener and reply |
| 06 · Complete merchant coverage | Phase 05 passed | All 19 merchant strategies |
| 07 · Complete customer coverage | Phase 06 passed | All 7 customer strategies |
| 08 · Handle full conversations | Phase 07 passed | Multi-turn behavior and recovery |
| 09 · Improve language and consistency | Phase 08 passed | One selected language strategy |
| 10 · Run the full evaluation | Phase 09 passed | Coverage and quality report |
| 11 · Prove release reliability | Phase 10 passed | Tested release image and rollback procedure |
| 12 · Deploy and verify the final product | Phase 11 passed | Live bot, submission and monitoring |

## Phase 01 · Prepare the project and data

Make the same tests reproducible on a clean checkout, including on a Windows laptop.

**Input** — Supplied challenge pack

**Owns** — Project configuration, tools/data, tests/p01, docs/decisions and the read-only challenge pack.

- [ ] **01.1 · Set up one Python project** — Pin Python 3.12 and lock FastAPI, Pydantic, Uvicorn, pytest and HTTPX. Add a virtual environment, example settings, linting and a clean-install CI job. Ignore keys, local outputs and test logs.
- [ ] **01.2 · Restore the supplied layout** — Keep the simulator beside dataset/. Put the five category files in dataset/categories/ and the three seeds plus generator in dataset/. Keep both briefs, examples, design notes and PDF unchanged. Record source checksums.
- [ ] **01.3 · Rebuild the test corpus** — Run python dataset/generate_dataset.py --seed-dir dataset --out expanded in a fresh output folder. Verify 5 categories, 50 merchants, 200 customers, 100 triggers and 30 pairs. Check every reference, including merchant ownership of customers.
- [ ] **01.4 · Separate rehearsal from live data** — Build a fixture loader for tests only. Tag the 75 placeholder events and the 13 affected canonical pairs. Store per-scenario test times separately. Include an empty store case. Production starts empty and never imports expanded data.
- [ ] **01.5 · Record the rules and baseline** — Write the source precedence and ambiguities from Appendix A into decision notes. Create a test manifest for all 26 kinds, map the 30 pairs, reserve separate development and unseen examples, and add a command to run each phase’s tests.

**Acceptance tests** — Generate twice in clean directories. Parsed records, pair ordering and ID sets must match. Assert 70 merchant and 30 customer triggers, 18 kinds in the canonical pairs, and no broken references. CI must work without model credentials.

**Handoff** — A reproducible project and fixture manifest. Phase 02 consumes examples and test data without importing the judge into the bot.

## Phase 02 · Freeze the interfaces

Agree on the exact data that crosses each boundary before implementing the components.

**Input** — Phase 01 passed · Reproducible dataset and test manifest

**Owns** — vera/contracts, tests/p02, docs/api and the versioned interface definitions in Appendix B.

- [ ] **02.1 · Define the five HTTP contracts** — Use UTF-8 JSON. Define health, metadata, context, tick and reply requests and responses. Include the optional teardown operation. Validate every outbound variant. Override default validation errors for malformed requests to match the documented 400 shape.
- [ ] **02.2 · Support real input variation** — Require routing fields and preserve unknown payload keys. Permit omitted merchant/customer IDs on replies to known conversations. Accept documented voice aliases and trigger reference locations. Reject conflicting identifiers. Avoid requiring optional fields that only rich seeds contain.
- [ ] **02.3 · Define immutable internal types** — Specify Recipient, Snapshot, Evidence, Candidate, Plan, Draft, TurnResult and Commit. Carry the context versions, recipient revision and run generation. Keep send, skip, wait and end distinct. Do not add internal fields to judge responses.
- [ ] **02.4 · Publish component interfaces** — Write protocols for the store, resolver, policy, strategy registry, ranker, renderer, validator and reply router. Define injected clock and runtime configuration. Bind one active implementation per interface. Reject duplicate strategy keys at startup.
- [ ] **02.5 · Lock the contract with examples** — Convert representative API examples into executable request/response tests. Correct abbreviated examples only in separate fixtures. Include optional IDs, bad JSON, unknown fields, empty action lists, wrong senders, repeated versions and each reply variant.

**Acceptance tests** — Round-trip each documented payload and reject empty sends or missing required fields. Check new fields survive parsing. Save the expected public schema and a test that flags breaking changes. No running server is needed yet.

**Handoff** — Typed contracts, example fixtures and a schema snapshot. Phase 03 implements storage and HTTP adapters against these types.

## Phase 03 · Build state and the HTTP service

Make warmup, versioning and cleanup work independently of message quality.

**Input** — Phase 02 passed · Frozen HTTP and component contracts

**Owns** — vera/store, vera/http, vera/bootstrap, tests/p03. The store is the only component permitted to mutate runtime state.

- [ ] **03.1 · Create a single state owner** — Run one replica with one worker and one in-memory store. Key full context records by scope and ID. Separate conversation records, recipient history, suppression, turn receipts and run generation. Expose immutable reads and atomic writes only.
- [ ] **03.2 · Implement context updates** — Validate the full envelope. On a new or higher version, replace the whole object and return a 200 acknowledgement. Equal and older versions leave state untouched and use the Appendix A status policy. Do not partially merge absent fields or delete local conversation history.
- [ ] **03.3 · Serve warmup and metadata** — Return unique counts for all four scopes including zeros, monotonic uptime and configured bot details. Keep GETs independent of model calls. Register tick and reply via injected handlers. Use test doubles only in HTTP tests until Phase 05 wires the complete application.
- [ ] **03.4 · Protect concurrent operations** — Implement a short lock around snapshots and atomic commits. Compare versions, recipient revision and run generation. Keep rendering outside the lock. Reject stale commits, duplicate reservations and mismatched turn receipts. Test two writers competing for one send.
- [ ] **03.5 · Implement lifecycle cleanup** — On teardown, increment the generation and wipe records, conversations, cooldowns, receipts and caches. Discard any prior in-flight result. Provide an operator cleanup command or controlled process replacement for a confirmed end without teardown. Never reset on an ordinary health check.

**Acceptance tests** — Warm up through HTTP from 0/0/0/0 to 5/50/200/0. Push v1, v1, v3, v2 and expect 200, 409, 200, 409 with v3 retained. Recheck counts after a race and teardown. Run the same API tests as Phase 02.

**Handoff** — A tested application factory and a working store. Phase 04 reads snapshots. The production launcher must fail closed if any required handler is missing.

## Phase 04 · Resolve facts and permissions

Return a trustworthy set of facts for one recipient, or an explicit reason to skip.

**Input** — Phase 03 passed · Versioned store and warmup service

**Owns** — vera/resolve, vera/policy, tests/p04. This phase owns shared eligibility rules for all present and future strategies.

- [ ] **04.1 · Resolve one recipient** — Join the listed trigger to the exact merchant and category. For customer scope, require the correct customer and matching merchant. Resolve digest references by ID or a supplied inline item. Unknown IDs can wait for a later push. Never guess by name or use local seed data.
- [ ] **04.2 · Normalize time and evidence** — Use tick.now for proactive decisions and received_at for replies. Compare timezone-aware instants. Use local time for schedules, defaulting to Asia/Kolkata for this Indian dataset. Prefer ISO values over inconsistent labels. Attach source path, version, unit and time window to every claim.
- [ ] **04.3 · Control what may be asserted** — Treat a placeholder kind as a clue only. Check the latest matching metric and direction, eligible active offers, date restrictions, audience and source. Distinguish a market trend from store performance. Drop contradictory facts and skip when the essential event can no longer be supported.
- [ ] **04.4 · Enforce consent and contact limits** — Check authorized channel, consent date and purpose, explicit preference flags, caregiver routing, STOP, topic declines and wait timers. Count unanswered proactive messages across conversations. After three, stop proactive contact until genuine engagement. Never let urgency override consent.
- [ ] **04.5 · Separate openers from answers** — Use different entry points for proactive eligibility and inbound reply safety. Apply trigger expiry and opener deduplication only to new outreach. A solicited answer can address a past event accurately but cannot reuse an expired offer. Deduplicate history by stable event fingerprint in a read-only view.

**Acceptance tests** — Test missing, wrong-owner and revoked-consent cases, same-day boundaries, equal expiry, three ignored nudges and conflicting slot labels. Make an unrelated data update and verify the selected facts remain semantically identical. No state mutations are allowed during resolution.

**Handoff** — A pure resolver and eligibility result with reasons and cited evidence. Phase 05 ranks only permitted candidates and rechecks safety on replies.

## Phase 05 · Ship one complete conversation

Connect all five routes to real code using two competing dental triggers and a real follow-up.

**Input** — Phase 04 passed · Verified facts, timing and permission checks

**Owns** — vera/engine, vera/rank, vera/render, vera/validate, vera/dialogue/core, vera/strategies/base, bot.py and tests/p05.

- [ ] **05.1 · Create two working strategies** — Implement perf_dip and renewal_due generically. Each declares evidence requirements, permitted action, wording, fallback and follow-up. Load registered strategies through one deterministic loader. Unsupported kinds safely skip until registered. Never branch on a fixture ID.
- [ ] **05.2 · Choose a winner** — Build candidates only from eligible listed triggers. Apply the ordering in Appendix C. Prefer a useful response over an ignored pitch. Group by recipient, backfill invalid candidates, then cap valid openings at 20. Never mark unseen, rejected or overflow triggers as sent.
- [ ] **05.3 · Render and verify the opener** — Implement the shared template renderer, action serializer, evidence checks and short rationale. Use a registered first-touch template with reconstructible parameters. Expose a pure four-input compose wrapper for offline drafts. Time and delivery decisions belong to the runtime pipeline.
- [ ] **05.4 · Finish the reply path** — Use the saved proposal on YES, give the requested checklist or renewal details, wait on LATER and end on STOP. Persist the state transition only after validation. Give each new action a stable unique conversation ID. Reuse the ID only through reply. Bind the real services in bot.py.
- [ ] **05.5 · Run the first complete test** — On 26 April 2026, push Bharat’s clinic and both triggers. Prefer the 50% weekly call decline over the ignored renewal topic. Mention verification as a check, never as the proven cause. Ask to share a checklist and deliver it on acceptance. Test renewal separately.

**Acceptance tests** — Run through HTTP with no test doubles. Reverse trigger order, repeat the tick, retry the same reply, and repeat the complete run from empty state. Verify one opener, one transition per turn, a useful YES response and no outreach after STOP.

**Handoff** — A runnable bot with two working merchant strategies, proactive messages and replies. Later strategies plug into this path without copying the engine.

## Phase 06 · Complete merchant coverage

Extend the first flow to all 19 merchant trigger kinds across five categories.

**Input** — Phase 05 passed · Working merchant opener and reply

**Owns** — vera/strategies/merchant, vera/content/merchant, tests/p06. Register 17 new kinds. Phase 05 retains the original two.

- [ ] **06.1 · Add seven operational strategies** — Support spikes, seasonal dips, review patterns, near or achieved milestones, unverified listings, dormancy and win-back. Validate units and windows. Suggest a practical response to reviews. Never infer a performance loss from an expired subscription alone.
- [ ] **06.2 · Add five knowledge strategies** — Resolve research, regulations, education events, supply alerts and category seasonality. Cite the actual supplied source for research and compliance. Check membership or fee conditions. Suppress disputed details such as conflicting manufacturers and unverified customer impact.
- [ ] **06.3 · Add five commercial strategies** — Handle planning requests, nearby competition, curiosity questions, match events and festivals. Give an actual draft when someone already requested one. Check geographic scope, timing and active offer restrictions. Distinguish proposals from confirmed prices and availability.
- [ ] **06.4 · Define the five business voices** — Use category-provided vocabulary and taboos. Write respectful clinical language, practical salon guidance, concise restaurant operations, encouraging gym coaching and precise pharmacy notices. Give each strategy a useful response to acceptance and a safe no-offer variant.
- [ ] **06.5 · Support unfamiliar merchant events** — Use a conservative fallback only if a real event, merchant connection and safe action are evident. Preserve exact source meaning. Keep unknown categories neutral. Treat text in updates as untrusted data. An unknown event with no evidence produces a reasoned skip.

**Acceptance tests** — Assert exactly 19 unique merchant registrations. Run one valid and one insufficient-evidence test per kind plus one accepted follow-up. Test two businesses with the same owner name, wrong-weekday offers, sparse history and the five category voices.

**Handoff** — A merchant-ready strategy registry. Phase 07 adds a separate customer namespace using the same contracts, ranking, validation and storage.

## Phase 07 · Complete customer coverage

Add seven customer strategies using the existing decision pipeline and exact sender attribution.

**Input** — Phase 06 passed · All 19 merchant strategies

**Owns** — vera/strategies/customer, vera/content/customer, tests/p07. Each strategy declares its purpose. Phase 04 enforces it.

- [ ] **07.1 · Register all seven purposes** — Cover recall, appointment, refill, bridal follow-up, trial follow-up, soft lapse and hard lapse. Map each to allowed consent scopes in Appendix E. Require verified facts for the purpose. Unrecognized customer events remain blocked until purpose and evidence are known.
- [ ] **07.2 · Apply sender and privacy rules** — Use merchant_on_behalf with the matching business identity. Keep merchant metrics, internal signals and unrelated customers out of the body and rationale. Respect the parent or caregiver channel and disclose only what is necessary. Never infer a diagnosis, price, dose or stock position.
- [ ] **07.3 · Handle appointment choices** — Filter future slots, sort by stated preference, show the most useful one or two, and store the corresponding stable ISO values. On a slot reply, match against the exact original choices and verify that the slot still exists. A preference is never a confirmed booking.
- [ ] **07.4 · Deliver relevant follow-ups** — For a lapsed member, use respectful language and no invented classes. For a trial, reference the known session and appropriate recipient. For bridal follow-up, use the supplied date and avoid invented bundles. Render English, Hindi or the requested language mix where supported.
- [ ] **07.5 · Replay Priya’s case** — At 1 November 2026, present the valid 5 and 6 November slots in Hinglish for the 12 November recall. Avoid incorrect weekday labels and invented extras. Independently replay with promotional consent only, one slot removed, consent revoked after opening and the wrong merchant.

**Acceptance tests** — Assert exactly 7 customer and 19 merchant strategy keys. Each customer kind needs a positive fixture and denied cases for absent purpose, wrong owner and disabled channel. Verify one customer’s STOP does not silence another customer or the merchant.

**Handoff** — All 26 trigger types share one engine. Phase 08 uses the proposal and slot records to continue a conversation without reselecting its topic.

## Phase 08 · Handle full conversations

Make every reply advance the right thread, even when the judge changes intent or conversation ID.

**Input** — Phase 07 passed · All 7 customer strategies

**Owns** — vera/dialogue/intents, vera/dialogue/transitions, vera/dialogue/recovery and tests/p08. Extend the Phase 05 router through its declared interfaces.

- [ ] **08.1 · Resolve identity and turn order** — Look up the conversation, infer omitted IDs and confirm supplied IDs and role. Detect retries before generating a new turn. For a new standalone replay with a known merchant, permit only safe recovery. Never attach a previous customer’s offer by guessing from the last turn.
- [ ] **08.2 · Prioritize the latest intent** — Implement the transition rules in Appendix C. Detect clear opt-outs before approval, including mixed or negated phrases. Separate a topic refusal from a request to stop all outreach. Distinguish a request for time, a concern, a factual question and an approval.
- [ ] **08.3 · Handle automatic messages** — Detect obvious business greetings and repeated boilerplate. Track a normalized signature per recipient across conversation IDs. Wait on the first clear auto-reply, end the repeated loop and never count it as genuine interest. A real question appended to a greeting requires a fresh assessment.
- [ ] **08.4 · Honor commitments immediately** — Execute the pending draft, summary, checklist or selection on acceptance. Recheck the evidence first. If a term changed, show the corrected option. For a standalone yes, ask only for the missing action. Keep proposals separate from any claim that outside work was completed.
- [ ] **08.5 · Recover naturally** — Answer an in-scope question before returning to the proposal. Follow a clear language switch. Redirect an unrelated question once and close persistent abuse. Prevent repeated text by advancing, waiting or ending. Track the last real inbound time and respect the 24-hour window.

**Acceptance tests** — Run all three top-ten replay families for up to five turns, including four canned messages across changing IDs, commitment after two questions, hostility and an unrelated request. Test duplicate turns, a changed slot, stale acceptance, STOP plus YES and one newly injected merchant.

**Handoff** — A complete conversation policy. Phase 09 may improve phrasing and ambiguous classifications only within these existing decisions.

## Phase 09 · Improve language and consistency

Choose a release writing approach with evidence from development cases and a working fallback.

**Input** — Phase 08 passed · Multi-turn behavior and recovery

**Owns** — vera/language, vera/content/variants, tools/compare, tests/p09 and the model decision record. No changes to eligibility or sends.

- [ ] **09.1 · Freeze the deterministic baseline** — Record current decisions, structured plans, bodies and reply behavior on development fixtures only. Tag the version of the wording and rules. Protect the unseen set until Phase 10. Make the baseline useful for every supported strategy before testing any model.
- [ ] **09.2 · Improve the wording** — Prefer one concrete reason, an implication and one easy action. Match names, honorifics and language using the latest explicit preference, meaningful reply, profile preference and then English. Add reviewed variants for Hindi, Hinglish and regional mixes found in the seeds.
- [ ] **09.3 · Evaluate an optional language model** — Use approved facts and permitted actions only. Test a small model offline for ambiguous intent and wording variants. Require structured results. Reject changed facts, embedded instructions and extra asks. No model may authorize a send, change recipients or invent an offer.
- [ ] **09.4 · Choose one runtime path** — Default to deterministic rendering with reviewed variants. Allow a live model only if it measurably improves quality and preserves repeatability on cold runs. Otherwise keep it offline. For live calls, pin the version, limit concurrency and share a six-second request budget. Fall back locally.
- [ ] **09.5 · Prove stable fallback behavior** — Test refusal, rate limit, timeout, malformed output, changed digit, injected URL and language drift. For offline-only builds, test bad variant data and missing translations. Fail closed on an ungrounded answer. Record the actual runtime approach for metadata and README.

**Acceptance tests** — Compare the same development stream in independent fresh processes. Selected recipients, actions, facts and bodies must agree. No loss in safety or accepted-intent behavior is allowed. If a model fails, use the tested baseline and record why.

**Handoff** — One frozen candidate with a declared model policy. Phase 10 evaluates that candidate without tuning on its held-out cases.

## Phase 10 · Run the full evaluation

Measure useful sends, correct silence, adaptations and reply quality through the same public API.

**Input** — Phase 09 passed · One selected language strategy

**Owns** — tools/replay, tools/score, tests/p10 and local evaluation reports. Keep evaluation code outside the deployed application.

- [ ] **10.1 · Run the supplied judge honestly** — Configure a private local copy or launcher with provider, credentials, bot URL and scenario. Use clean sessions for all, phase2_short and full_evaluation. Inspect each warning, message count and scoring method. Report missing credentials or no eligible sends as unscored.
- [ ] **10.2 · Run the independent coverage suite** — Exercise the 30 pairs in isolation with coherent simulated times, then all 100 events. Record at least one expected decision per pair and a reason per skipped case. Supply additional valid examples for missing evidence. Include positive and negative tests for all 26 kinds.
- [ ] **10.3 · Recreate the live hour** — Warm up with 255 records and no triggers. Advance twelve five-minute intervals. Add five new digest items per category, ten metric changes, fifteen fresh triggers and five new customers followed two minutes later by recall triggers. Use the next scheduled tick after each push.
- [ ] **10.4 · Assess unseen examples** — Change names, IDs, prices, dates and intent. Test all five categories and both audiences. Score blind to the candidate version. Use the independent checks in Appendix F, including correct silence. Inspect every low score, unsupported assertion and missed opportunity.
- [ ] **10.5 · Repair at the source** — Assign each failure to its owning component. Add a failing regression before the fix. Rerun the affected tests and all subsequent gates. If tuning used held-out results, convert those cases to regressions and evaluate a newly reserved set. Record remaining limitations honestly.

**Acceptance tests** — Every pair has a decision, all 100 events are exercised and all replay families pass. No unsupported claims, unauthorized sends or malformed responses in the suite. Report actual scores separately from the internal targets. An empty send set cannot count as a quality pass.

**Handoff** — A versioned quality report with test denominators and release blockers. Phase 11 uses the identical candidate and configuration.

## Phase 11 · Prove release reliability

Produce an immutable, tested deployment package that stays responsive during bursts and failures.

**Input** — Phase 10 passed · Coverage and quality report

**Owns** — deploy, tests/p11, tools/load, deployment settings and the operational checklist. Fix application defects in their original modules.

- [ ] **11.1 · Package the exact candidate** — Build one small Docker image with locked dependencies, one Uvicorn worker, no reload and a configured port. Exclude seed data, tests, simulator and secrets. Store the image digest and a rollback reference. Verify startup with the selected runtime mode and actual metadata.
- [ ] **11.2 · Test realistic load** — Send a mixed stream at 10 requests per second, including payloads at the 500 KB limit, repeated events and concurrent replies. Exercise 21 or more independently eligible recipients. Ensure no tick returns over 20 actions. Measure the entire request, including rendering and serialization.
- [ ] **11.3 · Force concurrent changes** — Interleave update and tick, two identical ticks, opt-out and approval, and teardown during rendering. Force the stale snapshot path using a test barrier. Check no old-generation writes escape, no context rollback occurs and no outbound event is recorded twice.
- [ ] **11.4 · Run an endurance test** — Run the service continuously for at least the simulated evaluation workload and a real 60-minute soak. Probe health every 60 seconds. Track latency percentiles, maximum, timeouts, errors, memory growth and decision counts. Test the chosen fallback with the provider unavailable.
- [ ] **11.5 · Rehearse recovery and cleanup** — Check the prior good image locally or on staging. Verify that a restart clears memory. Never assume an in-flight test survives it. Disable sleep, autoscaling, scheduled restarts and deploys during judging. Validate log redaction, teardown, zero counts and a fresh warmup.

**Acceptance tests** — Require zero observed timeouts, broken responses, duplicate sends or failed health probes. Target worst observed times under 2 seconds for GETs, 5 for context and 10 for tick/reply. Fail any call reaching 30 seconds. Retest all changes on the exact release image.

**Handoff** — A tested image, measured performance report, cleanup procedure and rollback instructions. Only this image moves to public deployment.

## Phase 12 · Deploy and verify the final product

Finish with a working, empty, always-on HTTPS service ready for the judge and a complete submission package.

**Input** — Phase 11 passed · Tested release image and rollback procedure

**Owns** — Release configuration, one-page README, handover record and submission checklist. No new business logic belongs here.

- [ ] **12.1 · Deploy the verified image** — Use an always-on host with one replica, one worker, valid TLS and adequate quota. Keep required routes publicly accessible without interactive login. Verify exact route paths, UTF-8 JSON and absence of unexpected redirects. Check release identity against the tested image.
- [ ] **12.2 · Smoke-test externally** — From outside the host, check metadata and empty health. Push a complete synthetic merchant flow, then a customer case. Exercise YES, STOP, a duplicate event and a version change. Verify the selected offer, correct sender and suppressed follow-up. Never contact real people.
- [ ] **12.3 · Clear the rehearsal and freeze** — Wipe rehearsal state before submission. Confirm all four counts return to zero and no conversation, cached answer or suppression survives. Verify health again after 60 seconds. Freeze code and configuration. Do not run any further write tests against a submitted URL.
- [ ] **12.4 · Prepare the handover** — Finish a one-page README with setup, model choice, deterministic fallback, trade-offs, privacy and actual test results. Include bot.py, locked dependencies, image digest, endpoint list, sanitized 30-pair decision report and runbook. Keep credentials out of the package.
- [ ] **12.5 · Submit and monitor** — Use the official form for the solo entrant’s details and the public base URL. Submit only with the entrant’s explicit authorization. Verify receipt. Keep the bot available through evaluation. Monitor read-only health and aggregate errors. Clear state at teardown or confirmed test end. Do not restart during judging except genuine recovery.

**Acceptance tests** — Ready for submission after tasks 12.1–12.4 pass. Submission is complete only after 12.5 has a receipt and a monitoring plan. Record cleanup separately when judging ends. A local test, repository or README alone never establishes public readiness.

**Handoff** — The running product, reproducible source, tested release, submission record and post-test cleanup responsibility. No unassigned implementation work remains.

## Appendix A · Resolve conflicting instructions

Use the official page and PDF for submission and scoring. Use the testing brief for the wire protocol, then explicit examples for gaps. These are the chosen defaults where documents differ.

**Submission** — Submit one public base URL. The older brief also describes bot.py, 30 JSONL messages and a README. Keep a reusable composer and local decision report for all 30. Never force an unsafe live send to fill a file. The current portal governs actual uploads.

**Same version** — The brief calls it a no-op. API example 1.5 explicitly gives 409. Make equal and lower versions non-mutating 409 responses with current_version. A higher version replaces the full record. Isolate this HTTP mapping so clarified guidance would require one change.

**Clock and deadlines** — Use supplied simulated timestamps for message decisions. Use a monotonic clock for uptime and execution budgets. The PDF allows 30 seconds. The supplied client uses 5, 10 and 15 seconds for GET, context and tick/reply. Aim below the stricter example budgets of 2, 5 and 10 seconds.

**Template and links** — Use registered template names and parameters for every proactive opening. Allow free-form replies within 24 hours of genuine inbound contact. Omit body URLs as a conservative choice because API failure example F.4 conflicts with the FAQ. Use plain source names for citations.

**Facts versus examples** — Treat case studies as style examples only. Never copy their text. Use current pushed fields, keeping their scopes and units intact. Prefer a new matching snapshot over a stale label. Omit any unresolved conflict. For a disputed safety-related fact, require verification.

**State and privacy** — One in-memory replica is adequate for this plan if it stays running. A restart loses state. Multiple replicas would require a shared atomic store and new race tests. Retain no judge payloads after the run. No non-LLM external calls with those fields, no scraping or actual outreach.

**Changing a frozen boundary** — Preserve an existing interface or make a separately reviewed version change in its owning phase. Update the specification and consumer test together, then implementation, then all downstream tests. Release only one compatible set. Never introduce a second branch of the business rules.

## Appendix B · Component handoffs

Read each row as an implementation contract. One component owns the output. Consumers may use it but cannot silently redefine its meaning.

**HTTP → store · 02–03** — ContextPush(scope, context_id, version, payload, delivered_at) returns accepted, ack_id and stored_at on 200. Health includes status, uptime_seconds and contexts_loaded. Metadata includes team_name, team_members, model, approach, contact_email, version and submitted_at.

**Store → resolver · 03–04** — read(snapshot_keys) returns immutable records with version stamps and run generation. Recipient is (merchant_id, customer_id or null). Store a separate revision per recipient and conversation. Include missing-record markers when absence affects a choice.

**Resolver → policy · 04** — resolve(snapshot, trigger_id, event_time) returns linked category, merchant, trigger, optional customer and Evidence entries, or a reason. Each entry keeps the value, source path, record version, time window, unit and allowed use. Policy returns permitted or a reason for silence.

**Strategy → ranker · 05–07** — propose(eligible_context) returns Candidate or Skip. Candidate includes recipient, purpose, event, supporting evidence, action, expiry, urgency, follow-up type and suppression key. The ranker produces stable ordered options. It cannot add evidence or authorize an excluded candidate.

**Plan → renderer · 05, 09** — Plan fixes sender, intent, claims, language, template, CTA and promised action. render(plan) returns Draft with body, parameters and rationale. The validator may reject it or request the deterministic fallback once. It cannot edit numbers, select a recipient or widen permissions.

**Engine → judge · 05** — An action contains conversation_id, merchant_id, customer_id, send_as, trigger_id, template_name, template_params, body, cta, suppression_key and rationale. The tick response wraps these in actions. No eligible send gives an empty list. A skip reason stays internal.

**Dialogue → store · 05, 08** — TurnResult carries send with body and CTA, wait with positive wait_seconds, or end. Each includes rationale. Commit the response and associated state changes together. The HTTP adapter serializes only the public fields. A wait schedules no autonomous outbound work.

**Composer boundary · 05** — compose(category, merchant, trigger, customer=None) is a pure draft adapter over the same strategy and renderer. Pass pre-resolved time facts through a copied trigger in the adapter layer when needed. With no time anchor, avoid relative claims. Only tick/reply can commit state.

## Appendix C · Decisions, retries and races

The application owns the ordering. The store alone commits state. These policies distinguish the judge repeating a request from a recipient sending a real second message.

**01  Eligibility before ranking** — Process only unique listed IDs. Block missing joins, wrong scope, opt-out, unauthorized purpose, expiry, wait, duplicates and exhausted nudges. Default to one opener per recipient per tick. Avoid unrelated prompts in an active conversation. A genuinely urgent alert can qualify if all hard checks pass.

**02  Stable ranking** — Order by critical alert, explicit request, imminent need (within 48 hours), useful improvement, then discovery. A renewal 12 days out and an ordinary dip both count as improvements. Break ties by unignored topic, urgency, earliest deadline, evidence strength and finally trigger ID.

**03  Select and backfill** — Validate the leading choice. If it fails, try its safe fallback once and then the next eligible choice. Order the valid winners globally by the same rule and select at most 20. The store checks the whole selection’s dependencies, including competitors. Overflow remains eligible only if listed again.

**04  One atomic commit** — Check every read version, recipient revision and generation under the lock. On change recompute from a fresh snapshot once within budget, otherwise omit stale sends. Never retry across teardown. A fresh STOP is a priority state update. Previously committed responses cannot be recalled.

**05  Identity and duplication** — Use a stable run-local sequence or hash for conversation IDs, with collision checking. Suppress by recipient and suppression key. Memoize normalized tick time and listed IDs. An identical tick retry returns no new actions, even after overflow. Only a new event key can justify a second send. A new version alone cannot.

**06  Reply ordering** — Validate identity first. Use conversation ID, turn number and an input fingerprint. An exact retry reuses the receipt without a new transition, unless a later stop or revocation now bars disclosure. Reject a conflicting duplicate or older turn safely. A verified new opt-out always wins.

**07  Intent precedence** — Hard STOP closes and blocks that recipient. Topic-only no closes that proposal. Canned replies wait then end. A time request waits. A clear approval fulfills the pending action. A question gets an answer. Redirect unrelated asks once. Close persistent abuse. Never convert quoted text into a command.

**08  Changed circumstances** — Re-read before a reply. If a price vanished or a slot moved, explain what changed and offer only an available alternative. Do not switch an agreed slot by position. When an agreed task is fulfilled, mark it delivered and stop asking for agreement. Keep a short record of the promise and outcome.

## Appendix D1 · Merchant signals and urgency

Phase 05 owns the first two kinds. Phase 06 adds the rest. Test a valid send, an evidence failure and a response to approval for each. Extra indicates a gap in the canonical pairs.

| Trigger | Phase | Pairs | Requirement |
|---|---|---|---|
| `perf_dip` | 05 | T24, T25 | Use a verified decline in the same window. No causal claim. Offer a concrete check. |
| `renewal_due` | 05 | Extra | Require current plan and due window. Use a price only when supplied. Check for prior refusal. |
| `perf_spike` | 06 | T26, T27 | Verify the rise. Describe likely drivers as hypotheses and suggest a repeatable step. |
| `seasonal_perf_dip` | 06 | Extra | Confirm the seasonal window and actual dip. Offer a retention draft using a real member count. |
| `review_theme_emerged` | 06 | Extra | Use theme, sentiment and count. Offer a response draft without claiming the issue is fixed. |
| `milestone_reached` | 06 | T22, T23 | Compare current and target values. Distinguish close from achieved. Never request biased reviews. |
| `gbp_unverified` | 06 | T20 | Confirm the profile is unverified. Offer guidance without promising uplift or verification. |
| `dormant_with_vera` | 06 | T16, T17 | Check the last real interaction. Reopen with a useful new fact or skip. |
| `winback_eligible` | 06 | Extra | Confirm lapse and relevant change. Avoid an unsupported claim that expiry caused lost calls. |
| `research_digest` | 06 | Extra | Resolve the cited item. Match audience and source. Offer a summary, never a nonexistent PDF. |

Bharat test • On 26 April, the unanswered renewal topic competes with a 50% weekly decline in calls. Choose a listing checklist. In T25, the placeholder says dip while both available changes are positive. Suppress the unsupported decline.

## Appendix D2 · Merchant actions and timing

Complete the 19 merchant strategies. Extra means this kind is absent from the 30 canonical pairs and needs its own fixture.

| Trigger | Phase | Pairs | Requirement |
|---|---|---|---|
| `regulation_change` | 06 | T30 | Use the supplied source and deadline. Ask for verification when equipment or scope is unknown. |
| `cde_opportunity` | 06 | T06 | Check date, source, credits and fee conditions. Preserve member-only restrictions. |
| `supply_alert` | 06 | Extra | Cite the alert and confirmed batches. Leave disputed manufacturer and impact counts out. |
| `category_seasonal` | 06 | T05 | Tie the current season to a practical action. Keep aggregate demand distinct from store data. |
| `active_planning_intent` | 06 | T01, T02 | Give the requested draft now. Clearly distinguish suggested terms from active offers. |
| `competitor_opened` | 06 | T09, T10 | Verify competitor and location. Separate its price from the merchant’s price. |
| `curious_ask_due` | 06 | T11, T12 | Ask one business-specific question and turn the response into a useful draft. |
| `ipl_match_today` | 06 | T21 | Check date, city and eligible offer days. Avoid extrapolating Saturday figures to Sunday. |
| `festival_upcoming` | 06 | T18, T19 | Require event identity and relevant dates. Avoid false urgency or an invented discount. |

Restaurant test • The match timestamp in T21 falls on Sunday. The pizza offer is valid Tuesday through Thursday. Suggest a neutral delivery reminder before the match, with no unsupported Saturday figures or new price.

## Appendix E · Customer permissions and timing

Phase 07 owns these seven strategies. Names such as recall_reminders are input consent scopes. The shared policy in Phase 04 makes the final eligibility decision.

| Trigger | Phase | Pairs | Requirement |
|---|---|---|---|
| `recall_due` | 07 | T28, T29 | Require recall_reminders and an actual due service. Offer only future supplied slots. |
| `appointment_tomorrow` | 07 | T03, T04 | Require appointment_reminders and a booking for the next local day. A preference is insufficient. |
| `chronic_refill_due` | 07 | T07, T08 | Require refill_reminders, a coherent due date and appropriate business. Use the authorized route. |
| `wedding_package_followup` | 07 | Extra | Require bridal_package_followup and matching relationship. Do not invent prices or capacity. |
| `trial_followup` | 07 | Extra | For a child require kids_program_updates and parent routing. Otherwise verify a purpose covering the actual trial. |
| `customer_lapsed_soft` | 07 | T14, T15 | Require winback_offers and verified lapse. Promotional consent alone cannot license a reminder. |
| `customer_lapsed_hard` | 07 | T13 | Check winback_offers and relationship. Respect evening preference. No guilt or guaranteed result. |

Priya test • On 1 November, ask which of the two supplied November evening times works. Remove the first slot after she sees it. If she chooses the original first slot, explain its removal. Never silently substitute the second one.

## Appendix F · Scoring and release evidence

Use the PDF’s five equally weighted dimensions. Score the helpfulness of sent messages and the correctness of skipped events separately. Neither a target nor a local score guarantees the official outcome.

**Decision quality · 10** — Give the same recipient competing needs. Change the urgency, latest facts and last interaction one at a time. Check that the strongest eligible action wins and the body makes its timing clear. Inspect the internal reason for each skip.

**Specificity · 10** — Map every price, date, quantity, source and comparison to a field or reproducible calculation. Remove a supporting field. Verify the corresponding claim disappears, including from the rationale. Negative tests must include placeholders and contradictory data.

**Category fit · 10** — Review a business and a customer case per category. Check forbidden wording and appropriate vocabulary. Require citations for research and compliance. Keep technical language out of simple customer reminders.

**Merchant fit · 10** — Swap businesses in the same category, use two owners with the same first name, change a language preference and withdraw an offer. The selected facts and wording should adapt. No business or customer may receive another recipient’s information.

**Engagement compulsion · 10** — Test whether a busy recipient can answer in one step. Reply yes and assess the immediate deliverable. Allow a single slot choice, clear binary prompt or short discovery question. Information-only alerts need no manufactured question.

**Report denominators** — Track correct sends / eligible cases and correct skips / ineligible cases from independently labeled fixtures. Record false sends, missed sends and unscored cases by kind, category and audience. Require zero mistakes on explicit must-send and must-skip regression fixtures. Report ambiguous examples separately.

**Internal targets** — Aim for at least 45/50 mean and 8/10 per dimension on eligible scored sends. Treat 48/50 as a stretch goal. Report scores by category and audience. Exclude fallback heuristics. For unscored flows, record a manual rubric review separately. No averaging away privacy, fabricated facts or reliability failures.

**Additional evaluation** — The testing brief describes up to +5 per dimension for adaptation, up to +30 for top-ten replay and up to 20 points deducted for operations. Report them separately. Three consecutive health failures disqualify a slot. No score has been earned by this plan.

Reference set • instructions.pdf, challenge-brief.md, challenge-testing-brief.md, api-call-examples.md, case-studies.md, both engagement notes, category and seed JSON files, generate_dataset.py, judge_simulator.py and the official magicpin challenge page.

[Official challenge and submission page](https://partners.magicpin.in/vera/ai-challenge)
