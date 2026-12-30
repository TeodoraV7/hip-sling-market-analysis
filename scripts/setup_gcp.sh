#!/usr/bin/env bash
# Gives the daily GitHub Actions job keyless access to BigQuery. Run once, in Cloud Shell, as an
# owner of the project (docs/pipeline_runbook.md). Safe to run again.
#
# The job gets write access to the pipeline's own tables only. staging also holds the survey
# responses with their email addresses, so it gets no read access to the dataset as a whole.
set -euo pipefail

PROJECT=nomad-503212
REPO_ID=1310391853  # TeodoraV7/hip-sling-market-analysis; unlike the name, it cannot be reused
GA4_DATASET=analytics_570326280
ACCOUNT=hipnomad-pipeline
POOL=github
PROVIDER=hip-sling-market-analysis
ROLE=hipnomadTableCreator
TABLES=(
  staging.stg_ab_exposures
  staging.stg_waitlist_signups
  staging.stg_cookie_consent
  staging.stg_supabase_data_quality
  staging.stg_load_log
  marts.pipeline_data_checks
)

EMAIL="$ACCOUNT@$PROJECT.iam.gserviceaccount.com"
gcloud config set project "$PROJECT" --quiet
NUMBER=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')

echo "1/5 APIs"
gcloud services enable iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com \
  bigquery.googleapis.com

echo "2/5 Service account"
if ! gcloud iam service-accounts describe "$EMAIL" >/dev/null 2>&1; then
  gcloud iam service-accounts create "$ACCOUNT" --display-name="Hip NOMAD daily pipeline"
  sleep 20  # a new account is not visible everywhere at once
fi

echo "3/5 Login from GitHub, this repository and main only"
if ! gcloud iam workload-identity-pools describe "$POOL" --location=global >/dev/null 2>&1; then
  gcloud iam workload-identity-pools create "$POOL" --location=global --display-name="GitHub Actions"
fi
if ! gcloud iam workload-identity-pools providers describe "$PROVIDER" --location=global \
    --workload-identity-pool="$POOL" >/dev/null 2>&1; then
  gcloud iam workload-identity-pools providers create-oidc "$PROVIDER" --location=global \
    --workload-identity-pool="$POOL" \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository_id=assertion.repository_id" \
    --attribute-condition="assertion.repository_id == '$REPO_ID' && assertion.ref == 'refs/heads/main'"
fi
POOL_PATH="projects/$NUMBER/locations/global/workloadIdentityPools/$POOL"
gcloud iam service-accounts add-iam-policy-binding "$EMAIL" --format=none \
  --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/$POOL_PATH/attribute.repository_id/$REPO_ID"

echo "4/5 Permission to run BigQuery jobs"
gcloud projects add-iam-policy-binding "$PROJECT" --format=none --condition=None \
  --role=roles/bigquery.jobUser --member="serviceAccount:$EMAIL"
# Load jobs ask for tables.create on the dataset, even when they overwrite an existing table.
# This role gives that and nothing else: no reading, no changing of existing tables.
if ! gcloud iam roles describe "$ROLE" --project="$PROJECT" >/dev/null 2>&1; then
  gcloud iam roles create "$ROLE" --project="$PROJECT" --title="Hip NOMAD table creator" \
    --permissions=bigquery.tables.create --stage=GA --format=none
fi

echo "5/5 Access to data"
SQL=""
for dataset in staging marts; do
  SQL+="GRANT \`projects/$PROJECT/roles/$ROLE\` ON SCHEMA \`$PROJECT.$dataset\` TO 'serviceAccount:$EMAIL';"
done
for dataset in intermediate "$GA4_DATASET"; do
  SQL+="GRANT \`roles/bigquery.dataViewer\` ON SCHEMA \`$PROJECT.$dataset\` TO 'serviceAccount:$EMAIL';"
done
for table in "${TABLES[@]}"; do
  SQL+="GRANT \`roles/bigquery.dataEditor\` ON TABLE \`$PROJECT.$table\` TO 'serviceAccount:$EMAIL';"
done
bq --quiet --location=EU query --use_legacy_sql=false "$SQL" >/dev/null

cat <<EOF

Done. Add these two as repository secrets in GitHub:

GCP_SERVICE_ACCOUNT
$EMAIL

GCP_WORKLOAD_IDENTITY_PROVIDER
$POOL_PATH/providers/$PROVIDER
EOF
