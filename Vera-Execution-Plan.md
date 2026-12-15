# Vera · Execution plan for the magicpin AI Challenge

**Deliver one public HTTPS URL.** The judge supplies business data, advances a simulated clock, and plays both sides of the audience. Vera chooses whom to contact, what would help now, and how to follow through. All messages stay in the simulation.

**Quick route** — build the example below, follow the six steps, then run the release checklist. Use the appendix as a test reference.

## 1. Build one complete conversation first

Start with **Bharat Dental Care** on 26 April 2026. Two equally urgent events arrive. Calls are down 50% over seven days and Pro renewal is due in 12 days. The last renewal pitch got no reply. The Google profile is unverified.

> Dr. Bharat, calls to your Andheri West clinic fell 50% this week. Your Google profile is still unverified. Want a quick checklist to review the listing?

If he says “haan, bhejo”, give the checklist immediately.

> Google profile par pehle clinic ka phone number aur timings check karein. Phir verification status dekhein. Wahan kaunsa option dikh raha hai?

Why this works — a recent problem beats repeating an ignored pitch. The message never claims that verification caused the dip. If a newer snapshot shows calls recovered, withdraw the dip recommendation. If he says STOP, even a new trigger must stay silent.

## 2. Build in this order

| Step | Work | Move on when |
|---|---|---|
| 1 · HTTP contract | Python, FastAPI, Pydantic, one always-on worker. Start with empty, in-memory state. | All five endpoints work. Warmup reaches exactly 5 categories, 50 merchants, 200 customers and 0 triggers. |
| 2 · First conversation | Implement Bharat’s case through the real endpoints. Track the proposed action, history and recipient. | YES produces a checklist, LATER waits, STOP ends. Replaying the same event creates no second send. |
| 3 · Decisions | Join current records, screen candidates, rank competing events, choose one useful action per recipient by default. | A fresh version, a conflict, revoked consent or changed timing can change the decision. |
| 4 · Writing | Cover all five business types, both audiences and 26 trigger kinds. Add shared rules for unfamiliar events. | Every claim has a source, every question has a useful follow-up, and no fixture ID is hardcoded. |
| 5 · Conversation | Handle questions, objections, approvals, language changes, auto-replies and opt-outs. | Five-turn tests preserve the thread and never invent completed work. |
| 6 · Evaluation and deployment | Compare outputs on new cases, fix weak groups, test the public URL under load, clear test state. | Pass the checklist below, submit the base URL, keep the service awake. |

### How the API works

| Route | Responsibility |
|---|---|
| GET `/v1/healthz` | Return status, uptime and unique record counts by scope. Keep independent of the language model. |
| GET `/v1/metadata` | Return team identity, contact, model, approach, version and submission time. |
| POST `/v1/context` | Store by scope and ID. Replace the whole record atomically on a higher version. Equal versions never mutate state. Follow API example 1.5 for equal and older versions with 409 and current version. Use 400 for malformed input. |
| POST `/v1/tick` | Use the judge’s `now` and listed triggers. Return zero to 20 new conversation actions. Generate stable unique IDs and deduplicate by recipient plus suppression key. |
| POST `/v1/reply` | Recover the conversation by ID even if optional IDs are missing. Validate ownership and role. Return `send`, `wait` with seconds, or `end`. Deduplicate retries by conversation and turn. |

Provide optional `POST /v1/teardown` to clear all test state. Clear at test end even if teardown is omitted. Keep raw payloads out of logs. Use synthetic data only. No scraping, real outreach, live Google or WhatsApp integration, or sending payloads to outside non-LLM services.

## 3. Make the decision before writing

1. **Resolve the facts.** Link trigger → merchant → category and, for customer events, the exact matching customer. Use the newest versions on every turn. Resolve cited digest IDs. Keep local conversation state separate from replaceable snapshots.
2. **Check eligibility.** Skip expired, duplicate, mismatched or unsupported events. Check the channel, consent for this purpose, explicit opt-outs, cooldowns and unanswered nudges. Stop after three unanswered nudges. Respect parent and caregiver routing. Never repurpose a customer event as a merchant pitch.
3. **Choose the best reason.** Prioritize urgent alerts and explicit requests, then time-sensitive needs, then useful improvements or curiosity. Compare urgency, deadline, evidence, history and effort. Break ties consistently by ID. If nothing helps, send nothing. Track a reason for each skip.
4. **Prepare one action.** Select the trigger fact, one relevant business or customer fact, a useful next step and its supporting fields. A category catalog inspires suggestions. Only a valid merchant offer can be presented as live. Check day, dates and audience. Never infer a cause from a correlation.
5. **Write and validate.** Use a deterministic function `compose(category, merchant, trigger, customer?)` for the message. Select templates by purpose, category and language. Fill facts in code. Use a small language model for ambiguous replies or polished variants only if it beats the baseline on unseen examples. Limit it to approved facts, use structured output, pin settings and cache by versions, state, time-sensitive facts and prompt version. Keep a deterministic fallback. If repeatability fails, use model-assisted wording offline only.
6. **Recheck before returning.** Verify current versions, consent, numbers, units, dates, names, source attribution, banned phrases, role, one primary ask and no repeated body. Omit unsupported claims. If essential evidence is missing, skip. Reserve the send atomically so concurrent requests cannot double-send.

Each opening action includes conversation, merchant, optional customer and trigger IDs, `send_as`, template name and parameters, body, CTA, suppression key and a short rationale explaining why this step fits. Use `vera` for the merchant and `merchant_on_behalf` for a customer. Use a template on first contact and outside the 24-hour reply window. Prefer a single yes/no ask, one short question for discovery or one slot selection for bookings. Pure information may need no ask. Omit links because the examples and FAQ disagree.

**Voice guide.** Dentists get respectful, sourced language. Salons get warm, practical service ideas. Restaurants get short operational advice. Gyms get supportive coaching without guilt. Pharmacies get precise, privacy-conscious reminders. Match the latest clear language preference, including regional mixes. Use plain language for customers.

**Conversation guide.** A clear yes gets the promised draft or next step immediately. A standalone yes with no known proposal gets one focused clarification. Never claim a post was published, a booking was made or a list was pulled without evidence. Wait on a clear auto-reply and end on repetition. Track repeated boilerplate by recipient across conversations. Politely redirect off-topic requests once. An explicit stop takes priority over every other intent.

### A second flow to prove customer handling

Replay Priya’s reminder on 1 November 2026. The trigger lists two evening slots. The weekday labels disagree with the timestamps, so use the dates and times directly. A reminder does not need a promotion.

> Hi Priya, Dr. Meera’s Dental Clinic se. Aapki six-month cleaning 12 Nov ko due hai. 5 Nov, 6 pm ya 6 Nov, 5 pm — kaunsa time suit karega?

Change her consent to promotions only and replay from a clean state. The expected result is zero reminders. Restore consent and remove one slot. Offer only the remaining slot. This checks whether the system actually uses customer context.

## 4. Test what the judge rewards

| PDF dimension | Test worth passing |
|---|---|
| Decision quality · 10 | Reverse the metric or add an urgent competing trigger. The choice changes appropriately and the message explains why now. |
| Specificity · 10 | Trace each claim to a field or reproducible calculation. Remove a price or source and confirm that the claim disappears. |
| Category fit · 10 | Review all five voices, forbidden phrases and source references. Keep clinical language out of everyday customer reminders. |
| Merchant fit · 10 | Swap two businesses in one category. Their recommendations should reflect their respective history, offers, locality and language. |
| Engagement compulsion · 10 | A recipient can answer easily. A yes delivers something useful in the next turn. |

The testing brief also describes adaptation of up to **+5 per dimension**, top-ten conversation replay of up to **+30**, and operational deductions up to **−20**. These are separate from the PDF’s 50-point base rubric.

### Release checklist

- [ ] Run the supplied simulator in `all`, `phase2_short` and `full_evaluation` modes on clean sessions. Configure the provider securely. Inspect actual messages scored, warnings and individual failures. Discard fallback number-count scores.
- [ ] Independently exercise all 30 pairs in isolation, all 100 triggers and a held-out set with altered names, IDs, facts and events. Record send or skip and why. Check both missed opportunities and unnecessary sends.
- [ ] Replay 60 simulated minutes in five-minute steps. Inject five digest additions per category, ten changed merchant snapshots, fifteen new triggers and five new customers followed by recall events two minutes later. Test revoked consent, stale versions, retries, missing IDs and unrelated updates.
- [ ] Replay repeated auto-replies, commitment after two turns, hostility and off-topic questions. Also test STOP followed by a new trigger, a language switch and an offer withdrawn between proposal and acceptance.
- [ ] Test at 10 requests/second, 500 KB context payloads and over 20 eligible actions. Target under 2 seconds for GETs, 5 for context and 10 for tick/reply, including simulated model failure. Avoid serial model calls. The official ceiling is 30 seconds. Three consecutive failed health checks disqualify the run.
- [ ] Compare the rule-based baseline and any model-assisted version on identical unseen inputs. Aim for a mean of at least 45/50 and no dimension averaging below 8/10 on eligible sends. These are internal targets. Inspect every low score. Require zero unsupported claims, consent violations, duplicate sends, malformed responses or timeouts in the release suite.
- [ ] Repeat the same simulated event stream from empty state and compare decisions and bodies. Test the deployed host, clear it, verify zero counts and keep it online. Keep a one-page README, reusable composer and offline pair report ready. Submit the public base URL through the [official portal](https://partners.magicpin.in/vera/ai-challenge).

## Appendix · What the supplied files actually test

The generator produced **5 categories, 50 merchants, 200 customers and 100 triggers**. Of those triggers, 75 contain placeholder payloads. Of the 30 canonical pairs, 21 are merchant-facing, 9 are customer-facing and 13 have placeholder payloads. Only 18 of 26 trigger kinds appear in the 30.

The uploaded files are flat. Place the five category JSON files under `dataset/categories/`, the three seed files and generator under `dataset/`, and the judge beside that folder. Run `python dataset/generate_dataset.py --seed-dir dataset --out expanded` and read `expanded/test_pairs.json` in the separate runner.

An offline trace of the supplied simulator showed that `all` never calls tick. The full mode lists 25 seed triggers in five batches and pushes no customers. It uses wall-clock time. At 9 pm IST on 14 December 2026, 99 of 100 expanded triggers were already expired. Use the judge’s simulated time in the bot and coherent historical test dates in a separate replay runner. Never disable expiry to improve a test score.

### Suggested checks for all 30 pairs

These are proposed tests for the supplied inputs, not fixed answers. Always apply timing and eligibility first. Re-run skipped cases with the missing evidence supplied.

| Pair | What a good decision looks like |
|---|---|
| T01 | Give Mylari a corporate lunch draft built around its ₹149 weekday thali. Leave bulk terms for approval. |
| T02 | Advance Padma’s kids’ yoga plan with a draft. Keep previously suggested terms provisional. |
| T03, T04 | Skip appointment reminders when only promotional consent exists and booking details are missing. |
| T05 | Tie the summer demand change to one shelf decision. Distinguish market trends from store sales. |
| T06 | Cite the supplied webinar calendar, date and credits. Preserve the member-only fee condition. |
| T07 | Address the authorized family contact in Hindi. Avoid unsupported totals, stock or delivery promises. |
| T08 | Block a placeholder pharmacy refill for a dental customer with promotional consent only. |
| T09 | Keep the competitor’s ₹199 cleaning separate from Dr. Meera’s ₹299 offer. |
| T10 | Omit an unsupported competitor claim. Re-test with a named competitor and verified distance. |
| T11, T12 | Ask a service or menu question tied to that business. Avoid interrupting an active request. |
| T13 | Offer a gentle return to evening training. Do not invent a class or assume trial eligibility. |
| T14, T15 | Verify relevance, lapse and consent. Avoid invented visit intervals or offers. |
| T16, T17 | Acknowledge dormancy only with history. Avoid repeating the expiry pitch or assuming previous contact. |
| T18, T19 | Check festival identity and timing. Avoid manufactured urgency or an invented event. |
| T20 | Offer verification guidance. No guaranteed uplift. |
| T21 | The timestamp falls on Sunday. Exclude the Tuesday–Thursday pizza deal and Saturday-specific statistics. |
| T22 | The café is five reviews short of 150. Congratulating it for reaching 150 is premature. |
| T23 | No milestone value is supplied. Do not invent a threshold. |
| T24 | Use the seven-day calls decline and verification status. Test against the competing renewal. |
| T25 | Suppress the unsupported dip. Views rose 8% and calls rose 2%. |
| T26 | Use the 15% calls increase. Treat the kids’ yoga post as a possible driver only. |
| T27 | Use a verified positive change if meaningful. Avoid overstating a modest increase. |
| T28 | Use a suitable simulated date, the actual slot timestamps and Hinglish. No invented complimentary service. |
| T29 | Skip a placeholder recall with promotional consent only. |
| T30 | Resolve the cited circular, preserve its deadline and avoid assuming the clinic’s equipment. |

**Add the eight missing kinds** — research digest, supply alert, wedding package follow-up, seasonal performance dip, renewal, review theme, trial follow-up and win-back eligibility. Include the pharmacy conflict where manufacturer names disagree and the affected-customer count is absent. Omit disputed facts and request verification.

**Basis** — instructions.pdf, both challenge briefs, API examples, ten case studies, engagement design and research notes, all category and seed JSON files, the supplied generator and simulator, and [magicpin’s challenge page](https://partners.magicpin.in/vera/ai-challenge). The data are synthetic. The plan has been checked against the inputs and rubric. No implemented bot has been scored.
