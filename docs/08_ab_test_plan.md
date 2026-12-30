# 08 — Phase 2 test plan: soft launch and hero A/B test

**Status:** Pre-registration v1 (methodology). Parameters are fixed in v2, after the soft launch and before the A/B test starts.
**Committed:** 2026-12-17 (the commit timestamp is the pre-registration date)

| Version | When | Content |
|---|---|---|
| v1 | Before the soft launch | Methodology, metrics, decision rules |
| v2 | After the soft launch, before the A/B test | Baseline, final MDE, sample size, final hypothesis wording |

---

## 1. Purpose

Phase 1 (survey, n = 99) triggered the kill criterion: QIR 7% against a 10% floor, failing on price rather than on
interest ([`07_website_inputs.md`](https://github.com/TeodoraV7/nomad-web/blob/main/docs/07_website_inputs.md), website repo). Phase 2 continues as an explicit follow-up test: can
positioning lift qualified intent in real behaviour?

This plan covers the first two steps of phase 2: a soft launch and a hero-message A/B test. The A/B result decides which
message leads the site. It is **not** the go/no-go signal; that remains total waitlist size and pre-orders against the
break-even point.

## 2. Phases

| Phase | Visitors see | Experiment | Goal |
|---|---|---|---|
| 1. Soft launch | Current site (A) | A/A: `A1` vs `A2`, identical | Baseline, traffic estimate, bug fixing, tracking check |
| 2. A/B test | A or B | `A` vs `B` | Which hero message drives more waitlist signups |

**Calendar:** soft launch from 2026-12-22 10:00 (Europe/Madrid); A/B test from 2027-01-11, after v2 is committed (section 6).
**Superseded on 2026-12-30:** the A/B start date is to be defined, 2027-01-18 at the latest (note in section 6).

## 3. Hypothesis (phase 2)

> If the hero message changes from **A: parent comfort** (current hero) to **B: ease of use** (quick on/off,
> one-handed adjustment), the waitlist signup rate will differ by at least the MDE.

- H0: no difference in signup rate between A and B. Two-sided test.
- Rationale: among current carrier users (n = 63), ease of use has the largest importance–satisfaction gap
  (4.67 vs 4.11, gap 0.56), followed by parent comfort (4.49 vs 4.16, gap 0.33). Shoulder comfort is already claimed
  by Ergobaby Upsie and Tushbaby Liftoff.
- Survey segment results are exploratory. This test checks them; it does not confirm them. Final wording is fixed in v2.

**Not tested here:** colours (effects too small for this traffic) and launch-price promos (they would inflate the
waitlist as a demand signal). Price is held at €79 until a separate price test.

## 4. Metrics

**Unit of analysis:** enrolled visitor (`visitor_id`), not session.

| Type | Metric | Definition | Source |
|---|---|---|---|
| Primary | Waitlist signup rate | Enrolled visitors with ≥ 1 non-duplicate signup / enrolled visitors | Supabase |
| Secondary | CTA click rate | Visitors with ≥ 1 `cta_click` / visitors | GA4 |
| Secondary | Reached waitlist section | Visitors with `section_view` = `waitlist` / visitors | GA4 |
| Secondary | Form start rate | Visitors with `waitlist_form_start` / visitors | GA4 |
| Guardrail | Sample ratio (SRM) | Chi-square on enrolled visitors per variant; flag if p < 0.01. Diagnostic only, not part of the verdict | Supabase |
| Guardrail | Engagement rate | GA4 engaged sessions per variant | GA4 |
| Guardrail | Email confirmation rate | Confirmed / signups (if double opt-in is used) | Email tool |

Also reported: consent rate (accepts / all consent decisions; against Cloudflare visit counts if enabled) and daily
enrolled visitors by traffic source.

## 5. Population and exclusions (pre-registered)

Excluded from the primary analysis:
- Internal traffic (`is_internal = true`).
- Visitors without analytics consent (not enrolled). See D1.
- Survey traffic (`utm_source = survey`). Reported as a separate segment; their signups count toward total waitlist size.
- Portfolio traffic (`utm_campaign = portfolio`, first touch): posts aimed at the professional network (LinkedIn, tech
  communities), whose visitors are mostly not parents of young children. Reported as a separate segment; their signups
  count toward total waitlist size.
- In phase 2: visitors first seen during the soft launch (`first_seen_at` before the phase 2 start).
- Duplicate emails: only the first signup counts.

Rules are applied symmetrically to all rows and are never edited by hand.

## 6. Phase 1: soft launch

- **Experiment:** `soft_launch_aa_v1`, variants `A1` / `A2`; both render the current site.
- **Calendar** (fixed before launch):

| Step | Date |
|---|---|
| Soft launch starts; site shared on the planned channels | 2026-12-22 10:00 (Europe/Madrid) |
| Earliest end (7 full days) | 2026-12-28; exit criteria checked on 2026-12-29 |
| Hard stop (14 days) | 2027-01-04 at the latest |
| v2 committed | before the A/B test starts |
| A/B test starts | 2027-01-11 (superseded, see the note of 2026-12-30 below) |

  The A/B test starts on 2027-01-11 (was 2027-01-08): there is no work time from 2026-12-31 to 2027-01-06, and a
  Monday start gives full weekly cycles. If the exit criteria are not met by 2026-12-29, the soft launch runs to the
  hard stop and the A/B start moves later; the new date is recorded in v2.

- **Note of 2026-12-30** (added during the soft launch, before any analysis of outcomes): the exit criterion of 300
  visitors was not met on 2026-12-29. As planned above, the soft launch runs to the hard stop, 2027-01-04 00:00.
  - The A/B start date is **to be defined** and is recorded in v2. The latest start is **2027-01-18**.
  - The start does not have to be a Monday. Full weekly cycles come from a duration in whole weeks.
  - No paid ads run during the soft launch, so it can end below 300 visitors. The baseline is then less precise, and
    its lower Wilson bound (section 7) lower.

- **Known limitation: holidays.** The soft launch runs over Christmas and New Year (Spain to 6 January, Serbia to
  7 January), so its traffic may differ from a normal January week. Mitigations:
  - The baseline used for the sample size is the lower bound of the 95% Wilson CI, not the point estimate (section 7).
  - The A/B test compares A and B over the same days, so the holidays do not bias its verdict.
  - Exploratory check: the soft-launch baseline is compared with the signup rate of arm A in the first 7 days of
    phase 2, and the difference is reported.
- **Known limitation: monitoring.** Monitoring runs on 2026-12-22, 2026-12-28 and 2026-12-29 only; there are no checks
  from 2026-12-23 to 2026-12-27.
- **Known limitation: GA4 undercounts.** Ad blockers block GA4 requests. The primary metric and SRM come only from
  Supabase; GA4 is used for secondary metrics.
- **Exit criteria** (all must hold):
  - ≥ 300 enrolled visitors who are not survey, portfolio or internal traffic.
  - ≥ 7 full days (one weekly cycle). Hard stop at 14 days.
  - No open critical bugs.
  - Data verified end to end (Supabase → BigQuery).
- **Why 300:** single-proportion precision, n = z² · p(1 − p) / E². With p = 0.10, E = 0.034 and z = 1.96, n ≈ 300.
- **A/A check:** sample ratio between `A1` and `A2`. The difference in signup rate is expected to be inconclusive
  (diagnostic only; small n).
- **Outputs (go into v2):** baseline signup rate with a 95% Wilson CI; consent rate; daily traffic by source; bug log.
- **Traffic plan:** the survey launch email goes to 48 contacts (50 exported from `staging`, 48 imported into Brevo).
  One English email to all, sent 2026-12-22 12:00 CET via Brevo from hello@hipnomad.com, with the link
  `https://hipnomad.com/?utm_source=survey&utm_medium=email&utm_campaign=soft_launch` (the site redirects to the
  visitor's language and keeps the UTM). Only as many other channels as needed to reach 300 visitors
  go into the soft launch; the remaining warm channels are saved for phase 2. Every post to the professional network
  carries `utm_campaign=portfolio`.

## 7. Phase 2: sample size

**Accepted parameters**

| Parameter | Value | Note |
|---|---|---|
| Baseline (p_A) | Lower bound of the 95% Wilson CI from the soft launch | Launch week has the warmest traffic, and the soft launch runs over the holidays, so the point estimate is likely too high |
| MDE | +30% to +50% relative | At a 10% baseline: +3 to +5 pp. Final value in v2 |
| Confidence (1 − α) | 95%, z = 1.96 | 90% is acceptable (hero copy is cheap to reverse); default 95% |
| Power (1 − β) | 80%, z = 0.84 | |
| Sides | Two-sided | |
| Allocation | 50/50 | |

**Formula** (two-proportion z-test, pooled variance under H0):

```
n per group = [ z_α/2 · √(2 · p̄(1 − p̄)) + z_β · √(p_A(1 − p_A) + p_B(1 − p_B)) ]² / (p_B − p_A)²

p̄ = (p_A + p_B) / 2
```

**Illustrative sizes** (per group; replaced by the real numbers in v2):

| Baseline | MDE +30% rel. | MDE +50% rel. |
|---|---|---|
| 5% | 3,780 | 1,471 |
| 10% | 1,774 | 686 |
| 20% | 772 | 294 |

**Cross-check:** Evan Miller's calculator uses p_A instead of p̄ in the H0 term and returns 6–13% smaller n
(20% → 25%: 1,030 vs 1,094 per group). With that n, the real power under this plan's analysis is about 74–78%.
This plan uses the pooled formula.

## 8. Phase 2: duration and stopping

- Minimum 14 days (two weekly cycles); maximum 56 days.
- Stop at the pre-registered n or at the maximum duration, whichever comes first. If the maximum comes first, the result
  is reported as underpowered.
- No interim looks at the difference between variants. Daily SRM and volume checks are allowed, because they do not look
  at the outcome.

## 9. Analysis and verdict

- **Estimate:** difference in signup rate (p_B − p_A) with a 95% Newcombe (hybrid score) CI
  (`statsmodels` `confint_proportions_2indep(..., compare='diff', method='newcomb')`).
- **Verdict** (same three-outcome system as the survey):
  - B wins if the whole 95% CI is above 0.
  - A wins if the whole 95% CI is below 0.
  - Otherwise inconclusive.
  - No p-values are reported for the verdict.
- **Exploratory only:** language, device, traffic source.
- Deviations from this plan are logged in the phase 2 findings document, following the rule used for `04_findings.md`.

## 10. Data pipeline

```
Supabase (ab_exposures, waitlist, consent_log)
  → analytics.* views (no email)
  → CSV export at the end of each phase
  → BigQuery staging → intermediate (exclusions applied) → marts (soft-launch monitor, A/B results)
  → Looker Studio

GA4 → BigQuery daily export (analytics_<property_id>) → secondary metrics
```

- BigQuery datasets stay in one location (EU), so GA4 and Supabase data can be joined.
- Daily monitoring queries live in [`sql/monitoring/soft_launch_monitoring.sql`](../sql/monitoring/soft_launch_monitoring.sql).
- The GA4 internal-traffic filter is Active since 2026-12-21.
- Variant assignment can be recomputed from `visitor_id` (FNV-1a, see the [`nomad-web` tracking spec](https://github.com/TeodoraV7/nomad-web/blob/main/docs/soft_launch_tracking_spec.md)) to audit the split.

## 11. Validation before the A/B test

- **Evan Miller calculator:** cross-check of the sample size.
- **Python (`statsmodels`):** sample size and CI functions agree with the hand formula.
- **Monte Carlo simulation of the full procedure** (baseline estimate → n → stopping rule → verdict):
  - power ≈ 80% when the true effect equals the MDE;
  - false-winner rate ≤ 5% when there is no effect;
  - share of inconclusive results;
  - false-winner inflation caused by daily peeking.
- **Synthetic-data self-test** of the analysis code, as in the survey module.

## 12. Open decisions

| ID | Decision | Default | Decided in |
|---|---|---|---|
| D1 | Visitors without consent, and mid-visit consent, in phase 2 | Not enrolled; they see the control | v2 |
| D2 | Confidence 95% vs 90% | 95% | v2 |
| D3 | Final MDE within +30% to +50% | – | v2 |
| D4 | Variant B copy | – | v2 |

## 13. Privacy

- Email addresses never leave Supabase or BigQuery `staging`; exports use the `analytics.*` views.
- The survey email list goes from `staging` straight into the email tool, never into the repo or notebook output.
- No personal data in GA4 or the `dataLayer`.
