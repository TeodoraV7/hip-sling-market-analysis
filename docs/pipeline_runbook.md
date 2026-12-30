# Daily pipeline: setup and operation

Every day at 11:37 Madrid time (12:37 in summer) GitHub Actions runs `python -m pipeline.run load checks`
([workflow](../.github/workflows/daily_pipeline.yml)). GitHub can start it late when it is busy.

1. **Load:** copies four `analytics` views from Supabase into `staging`, in full. A missed day loses nothing.
2. **Checks:** adds one row per check to `marts.pipeline_data_checks`. A failed critical check fails the run;
   warnings only show.

The Actions logs are public. They show counts and check statuses, never rows, and no number of signups.

## First setup

1. **Google Cloud.** Open [Cloud Shell](https://shell.cloud.google.com/?project=nomad-503212) with the account that
   owns the project, and run:

   ```bash
   git clone https://github.com/TeodoraV7/hip-sling-market-analysis.git
   ```
   ```bash
   bash hip-sling-market-analysis/scripts/setup_gcp.sh
   ```

   It ends by printing two values for the next step. No key is created: Google accepts the job only from the `main`
   branch of this repository.

2. **GitHub.** In the repository: Settings → Secrets and variables → Actions → New repository secret, three times.

   | Name | Value |
   |---|---|
   | `GCP_SERVICE_ACCOUNT` | printed by the script |
   | `GCP_WORKLOAD_IDENTITY_PROVIDER` | printed by the script |
   | `SUPABASE_EXPORT_DB_URL` | the value in the local `.env`, after the first `=` |

3. **First runs.** Actions → Daily pipeline → Run workflow, on `main`. When it has passed, **run it once more**: the
   second run shows that the job keeps its access after it has overwritten the tables.

## When a run fails

GitHub sends an email to whoever last changed the schedule, if Actions notifications are on in the GitHub account
settings. Open the run and read the last step.

| Message | Likely cause | What to do |
|---|---|---|
| The Google login step fails | Wrong provider or account secret, or not on `main` | Compare both secrets with the output of the script |
| `Forbidden` | The service account lost access to a table | Run the script again |
| `OperationalError` | Supabase is down, or the database URL is wrong | Run again; then check the secret |
| `aborted_schema` | A view changed in `nomad-web` | Update `pipeline/config.py` on purpose |
| `aborted_email` | An email-like value in the data | Do not load by hand. Find it in Supabase first |
| `aborted_empty` | The exporter role lost its access | Check the grants in `nomad-web` |
| `[critical] …: fail` | The data is wrong | Read the note of the check in `marts.pipeline_data_checks` |

Error details are hidden in the public log. To see them, run the same command on your computer. A table that fails to
load keeps its previous content.

## Update the views

The website views are created from `sql/` by hand, on your computer, after a merge that changes them. The daily job
only fills the tables under them, so the views are always up to date.

1. Check the SQL. This changes nothing: `python -m pipeline.deploy_views --dry-run`
2. Create or replace the views: `python -m pipeline.deploy_views`

Before the A/B test starts, write its dates from v2 of the plan into `sql/intermediate/int_site_experiments.sql` and
run both commands again. Until then no visitor counts as inside the A/B test.

## Pause and resume

Actions → Daily pipeline → ⋯ → Disable workflow, and Enable workflow to resume. GitHub also disables scheduled
workflows by itself after 60 days without activity in a public repository, so check this during the A/B test.

## Change the database password

1. Connect with `psql` as `postgres`, and set a new one with `\password analytics_exporter`. Use letters and digits.
2. Put it into the local `.env`, wait a minute, and run `python -m pipeline.run load --dry-run`.
3. Update the secret `SUPABASE_EXPORT_DB_URL`, and run the workflow once by hand.

## Remove the access

Delete the service account `hipnomad-pipeline` in Google Cloud (IAM & Admin → Service Accounts), and the three secrets
in GitHub.
