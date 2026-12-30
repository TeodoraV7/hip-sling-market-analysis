# Hip Sling Carrier Market Validation & Data Analytics Project

## 📋 Project Description

This project is a data-driven validation of a business concept for a premium hip sling carrier, targeting the EU market through an online-only sales model.

The project combines two goals in one workflow:
1. **Entrepreneurial validation** — determining whether this product concept is commercially viable before committing capital, factoring in EU regulatory requirements (EN 13209-2:2015, OEKO-TEX 100, REACH, CE marking) that are mandatory for selling children's products.
2. **Data analytics portfolio piece** — using the validation process as a real-world case study demonstrating survey design, data pipeline construction, statistical analysis, and dashboard reporting.

## 🎯 Motivation & Goal

New parents often face a trade-off between carriers that are comfortable for the wearer and ones that are affordable or stylish. This project asks a simple question with a data-backed answer: **is there a viable market for a premium, ergonomically improved hip sling carrier across the EU, and does the business model hold up once real regulatory and production costs are factored in?**

The end goal is twofold:
- A clear **go / no-go business recommendation**, backed by survey data, willingness-to-pay analysis, and financial modeling (with and without EU certification).
- A **polished, publicly shareable analytical case study** — from raw survey data to a Looker Studio dashboard — that demonstrates end-to-end data analytics skills (Google Forms → BigQuery → Python/Colab → Looker Studio).

## 🗂️ Phases & Status

| Phase | Description | Status |
|-------|-------------|--------|
| 1. Market Research & Survey Design | Design survey (demographics, lifestyle, carrier usage, prototype test) | 🟢 Done |
| 2. [Survey Distribution](https://forms.gle/hWkt5NWEuNFu2fj97) | Distribute to target parent audience across the EU; collection closes 2026-11-15 | 🟢 Done |
| 3. Data Collection & Pipeline | Set up BigQuery for storage, Google Colab (Python) for analysis | 🟢 Done |
| 4. [Data Analysis](https://datastudio.google.com/reporting/44272850-d075-4697-98b8-b6159b20fe7a) | Analyze demographics, usage patterns, and price sensitivity | 🟢 Done |
| 5. Landing Page & Live Tests | Build landing page, then test real behaviour in sequence: soft launch (A/A) → hero A/B test → price test → pre-order campaign. See the [phase 2 test plan](docs/08_ab_test_plan.md); soft launch from 2026-12-22 10:00 (Europe/Madrid), hero A/B test start date to be defined in v2 of the plan, 2027-01-18 at the latest. Soft launch monitoring queries: [`sql/monitoring/soft_launch_monitoring.sql`](sql/monitoring/soft_launch_monitoring.sql) | 🟡 In Progress |
| 6. Financial & Regulatory Modeling | Model costs with/without EU certification (EN 13209-2:2015, OEKO-TEX 100, REACH, CE); evaluate EU-wide grant funding options | 🟡 In Progress |
| 7. Final Recommendation & Dashboard | Build Looker Studio dashboard; produce final go/no-go business recommendation document | ⚪ Not Started |

**Legend:** 🟢 Done · 🟡 In Progress · ⚪ Not Started

## 🛠️ Tools & Stack

- **Survey:** Google Forms
- **Data storage & analysis:** BigQuery, Google Colab (Python), GA4, GCP
- **Reporting:** Looker Studio
- **Project management:** Notion
- **Portfolio hosting:** GitHub

## 📁 Repository Structure

| Path | Contents |
|------|----------|
| [`docs/00_data_architecture.md`](docs/00_data_architecture.md) | Data stack, BigQuery layers (`staging` → `intermediate` → `marts`), conventions, privacy |
| [`docs/01_hypotheses.md`](docs/01_hypotheses.md) | Pre-registered hypotheses, QIR, kill criteria |
| [`docs/02_methodology.md`](docs/02_methodology.md) | Sampling, stopping rule, quota, data pipeline |
| [`docs/03_survey_instrument.md`](docs/03_survey_instrument.md) | Questionnaire as administered |
| [`docs/04_findings.md`](docs/04_findings.md) | Findings (written after collection closes) |
| [`docs/05_competitive_pricing.md`](docs/05_competitive_pricing.md) | Competitor prices and category entry price |
| [`docs/06_analysis_plan.md`](docs/06_analysis_plan.md) | Pre-registered analysis plan |
| [`docs/08_ab_test_plan.md`](docs/08_ab_test_plan.md) | Phase 2 test plan: soft launch (A/A) and hero A/B test (pre-registered) |
| [`notebooks/survey_transformation.ipynb`](notebooks/survey_transformation.ipynb) | Cleans raw survey data: `staging` → `intermediate` |
| [`notebooks/survey_analysis.ipynb`](notebooks/survey_analysis.ipynb) | Hypothesis tests and QIR: `intermediate` → `marts` |
| [`sql/intermediate/`](sql/intermediate) | BigQuery views: `staging` → `intermediate` (competitor benchmark) |
| [`sql/marts/`](sql/marts) | BigQuery views: `intermediate` → `marts` (competitor product mart, survey respondent profile, target customers, importance vs. satisfaction) |
| [`sql/monitoring/soft_launch_monitoring.sql`](sql/monitoring/soft_launch_monitoring.sql) | Supabase queries for monitoring the soft launch: exit criterion (≥ 300 visitors), A/A sample ratio check, daily and per-source traffic, consent rate, data quality |
| [`data/raw/`](data/raw) | Public raw data only (competitor benchmark CSV); survey data is never committed |

## 🔒 Privacy

- Survey contacts with launch consent were exported from BigQuery `staging` straight into Brevo.
- No email list or export query is in the repo or in notebook output; the local CSV was deleted.
