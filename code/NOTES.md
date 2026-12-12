# Dataset and reference analysis

## Corpus

- `marketing_requests.csv`: 500 scored requests, 30 campaigns, sparse/non-sequential case IDs.
- `sample_marketing_requests.csv` and `sample_output.csv`: 37 matched worked examples.
- Campaign briefs: 30 Markdown files; each maps one `campaign_id` to goal, qualifying event, budget, testing allowance, and deadline.
- SQLite stores: `case_scopes` (1,239), `ads` (221), `delivery_report` (2,155), `outcome_reports` (4,571), `secondary_reports` (2,193), `ad_limits` (792), `ab_tests` (210), and `video_segment_metrics` (594).
- Media: 221 catalog references. Most are JPG/MP4; some catalog fields contain newline-separated carousel paths and are split before inspection.

## Schema and evidence rules

`case_scopes` joins cases to market, audience, platform, placement/channel, device, OS, language, eligibility, and scope spend caps. Client scopes are selected by `case_id`; peer/reference scopes may have a null case ID and are never fundable. `delivery_report` joins `scope_id` and `ad_id` through `delivery_id`. Outcome and secondary reports join delivery IDs and are filtered by `reported_on <= as_of`; a report with a later `settles_on` or a null count at the cutoff remains pending. The latest eligible report for a delivery/event or delivery/metric is selected by `reported_on`.

`outcome_reports` has `funnel` and `outcome` stages and many campaign-specific event names. `secondary_reports` stores numerator, denominator, metric, review window, and reporting/settlement dates. `ad_limits` supplies effective/reported dates and ad-by-scope spend ceilings. `ab_tests` maps comparison IDs and arm IDs to deliveries and records the changed element and held-fixed text. `video_segment_metrics` stores millisecond windows and CTA/playback counts.

`ad_limits.remaining_capacity` is a count of remaining qualifying units, stock, appointments, or similar operational capacity rather than USD. The cap implementation converts it to a spend ceiling only when a confirmed observed spend-per-qualifying-outcome rate is available, then takes the minimum with present USD limits. Missing caps remain unlimited; an explicit zero remains zero. This avoids silently treating missing limits as zero.

## Raw-row checks against worked examples

- `case_01`: the raw delivery rows show `delivery_01`/`ad_13` and `delivery_02`/`ad_12` in Boston, plus Seattle deliveries. The worked plan uses Boston text at the signed ad cap because Boston video is cheaper but its secondary uninstall rate fails; it uses Seattle video because the text secondary report is pending at the cutoff. The sample pools qualifying counts and computes cost as pooled spend divided by pooled outcomes, while preserving pending status.
- `case_02`: Chicago contains a high-volume but ineligible audience. The worked plan rejects that delivery and funds eligible `ad_04` in Chicago and `ad_05` in New York, applying scope/ad caps and selecting only settled rejection rates at or below 8%.
- `case_30`: the output includes two settled, limit-passing placements and one completed A/B comparison plus a proposed copy test. The comparison is cited only for the isolated opening-line change; the new test keeps audience, offer, placement, and CTA fixed.
- `case_32`: the completed CHAGEE comparison has two arms with equal spend and a pooled primary/secondary readout. The output credits the one-cup framing only as a test idea because flavor also varied, and cites the exact image/creative record rather than claiming a single-element causal effect.

## Implementation implications

The planner must retrieve by IDs and cutoff, never by hardcoded case/brand labels. It ranks only eligible, settled, secondary-limit-passing ad/scope options; allocates by verified capacity and efficiency; leaves unsupported budget unallocated; and records source IDs for every claim. LLM/VLM calls are optional enrichments behind a cache, while SQL retrieval, arithmetic, schema validation, and final safety checks are deterministic.
