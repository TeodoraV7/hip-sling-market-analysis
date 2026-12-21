-- Soft launch monitoring (T20, used in T26)
-- Supabase SQL editor: select ONE query and run it (the editor shows only the last result).
-- Window of the soft launch is set in each query (p.start, p.end_at). Days are counted in Europe/Madrid.
-- Soft launch window: 2026-12-22 10:00 to 2027-01-04 00:00 (Europe/Madrid); end_at is exclusive.
-- Experiment: soft_launch_aa_v1 (08_ab_test_plan.md, section 6).
-- Primary population (08_ab_test_plan.md, section 5): enrolled, not internal, not survey, not portfolio.
-- UTM values are compared in lower case.


-- 1. Exit criterion: >= 300 visitors in the primary population (plus a rough signup rate)
with p as (select timestamptz '2026-12-22 10:00:00 Europe/Madrid' as start,
                  timestamptz '2027-01-04 00:00:00 Europe/Madrid' as end_at),
pop as (
  select e.visitor_id, e.exposed_at
  from ab_exposures e, p
  where e.experiment_id = 'soft_launch_aa_v1'
    and e.exposed_at >= p.start and e.exposed_at < p.end_at
    and not e.is_internal
    and coalesce(lower(e.utm_source), '') <> 'survey'
    and coalesce(lower(e.utm_campaign), '') <> 'portfolio'
),
signed as (
  select distinct s.visitor_id
  from signup_attribution s, p
  where s.visitor_id is not null
    and s.experiment_id = 'soft_launch_aa_v1'
    and not s.is_internal
    and s.created_at >= p.start and s.created_at < p.end_at
)
select count(distinct pop.visitor_id)                                    as visitors,
       greatest(0, 300 - count(distinct pop.visitor_id))                 as remaining_to_300,
       count(distinct g.visitor_id)                                      as signed_up,
       round(100.0 * count(distinct g.visitor_id)
             / nullif(count(distinct pop.visitor_id), 0), 1)             as signup_rate_pct,
       min(pop.exposed_at at time zone 'Europe/Madrid')                  as first_exposure,
       max(pop.exposed_at at time zone 'Europe/Madrid')                  as last_exposure
from pop
left join signed g on g.visitor_id = pop.visitor_id;


-- 2. SRM A1/A2 (chi-square, df = 1). Flag when chi2 > 6.635, i.e. p < 0.01 (as pre-registered).
with p as (select timestamptz '2026-12-22 10:00:00 Europe/Madrid' as start,
                  timestamptz '2027-01-04 00:00:00 Europe/Madrid' as end_at),
c as (
  select count(distinct e.visitor_id) filter (where e.variant = 'A1') as a1,
         count(distinct e.visitor_id) filter (where e.variant = 'A2') as a2
  from ab_exposures e, p
  where e.experiment_id = 'soft_launch_aa_v1'
    and e.exposed_at >= p.start and e.exposed_at < p.end_at
    and not e.is_internal
    and coalesce(lower(e.utm_source), '') <> 'survey'
    and coalesce(lower(e.utm_campaign), '') <> 'portfolio'
),
x as (
  select a1, a2,
         (power(a1 - (a1 + a2) / 2.0, 2) + power(a2 - (a1 + a2) / 2.0, 2))
           / nullif((a1 + a2) / 2.0, 0) as chi2
  from c
)
select a1, a2, a1 + a2 as total,
       round(a1::numeric / nullif(a1 + a2, 0), 3) as share_a1,
       round(chi2, 2) as chi2,
       case when chi2 > 6.635 then 'SRM - check' else 'ok' end as srm
from x;


-- 3. By day: visitors in the primary population and how many of them signed up
with p as (select timestamptz '2026-12-22 10:00:00 Europe/Madrid' as start,
                  timestamptz '2027-01-04 00:00:00 Europe/Madrid' as end_at),
pop as (
  select e.visitor_id, (e.exposed_at at time zone 'Europe/Madrid')::date as day
  from ab_exposures e, p
  where e.experiment_id = 'soft_launch_aa_v1'
    and e.exposed_at >= p.start and e.exposed_at < p.end_at
    and not e.is_internal
    and coalesce(lower(e.utm_source), '') <> 'survey'
    and coalesce(lower(e.utm_campaign), '') <> 'portfolio'
),
signed as (
  select distinct s.visitor_id
  from signup_attribution s, p
  where s.visitor_id is not null
    and s.experiment_id = 'soft_launch_aa_v1'
    and not s.is_internal
    and s.created_at >= p.start and s.created_at < p.end_at
)
select day,
       count(distinct pop.visitor_id) as visitors,
       count(distinct g.visitor_id)   as signed_up
from pop
left join signed g on g.visitor_id = pop.visitor_id
group by day
order by day;


-- 4a. By source: enrolled visitors (all segments, not internal)
with p as (select timestamptz '2026-12-22 10:00:00 Europe/Madrid' as start,
                  timestamptz '2027-01-04 00:00:00 Europe/Madrid' as end_at),
signed as (
  select distinct s.visitor_id
  from signup_attribution s, p
  where s.visitor_id is not null
    and s.experiment_id = 'soft_launch_aa_v1'
    and not s.is_internal
    and s.created_at >= p.start and s.created_at < p.end_at
)
select case
         when lower(e.utm_source) = 'survey'      then 'survey'
         when lower(e.utm_campaign) = 'portfolio' then 'portfolio'
         when e.utm_source is not null            then lower(e.utm_source) || ' / ' || coalesce(lower(e.utm_medium), '-')
         when e.referrer_domain is not null       then 'ref: ' || e.referrer_domain
         else 'direct'
       end                          as source,
       count(distinct e.visitor_id) as visitors,
       count(distinct g.visitor_id) as signed_up
from ab_exposures e
cross join p
left join signed g on g.visitor_id = e.visitor_id
where e.experiment_id = 'soft_launch_aa_v1'
  and e.exposed_at >= p.start and e.exposed_at < p.end_at
  and not e.is_internal
group by 1
order by 2 desc;


-- 4b. By source: all signups, including visitors without analytics consent
-- Signups without consent have no visitor_id and may have no experiment_id, so those are kept.
with p as (select timestamptz '2026-12-22 10:00:00 Europe/Madrid' as start,
                  timestamptz '2027-01-04 00:00:00 Europe/Madrid' as end_at)
select case
         when lower(s.utm_source) = 'survey'      then 'survey'
         when lower(s.utm_campaign) = 'portfolio' then 'portfolio'
         when s.utm_source is not null            then lower(s.utm_source) || ' / ' || coalesce(lower(s.utm_medium), '-')
         when s.referrer is not null              then 'ref: ' || s.referrer
         else 'direct'
       end                                          as source,
       count(*)                                     as signups,
       count(*) filter (where s.visitor_id is null) as without_consent
from signup_attribution s, p
where (s.experiment_id = 'soft_launch_aa_v1' or s.experiment_id is null)
  and s.created_at >= p.start and s.created_at < p.end_at
  and not s.is_internal
group by 1
order by 2 desc;


-- 5. Consent rate (decisions, not unique visitors)
-- The consent log is not tied to an experiment, so it is filtered by the time window only.
with p as (select timestamptz '2026-12-22 10:00:00 Europe/Madrid' as start,
                  timestamptz '2027-01-04 00:00:00 Europe/Madrid' as end_at)
select count(*) filter (where decision = 'accept') as accepted,
       count(*) filter (where decision = 'reject') as rejected,
       round(100.0 * count(*) filter (where decision = 'accept') / nullif(count(*), 0), 1) as accept_rate_pct
from cookie_consent_log c, p
where c.created_at >= p.start and c.created_at < p.end_at
  and not c.is_internal;


-- 6. Data quality: both must be 0
with p as (select timestamptz '2026-12-22 10:00:00 Europe/Madrid' as start,
                  timestamptz '2027-01-04 00:00:00 Europe/Madrid' as end_at)
select
  (select count(*)
     from signup_attribution s
     cross join p
     left join ab_exposures e
       on e.visitor_id = s.visitor_id and e.experiment_id = s.experiment_id
    where s.visitor_id is not null
      and s.experiment_id = 'soft_launch_aa_v1'
      and s.created_at >= p.start and s.created_at < p.end_at
      and not s.is_internal
      and e.visitor_id is null)                                        as signups_without_exposure,
  (select count(*)
     from signup_attribution s
     cross join p
    where s.consent_analytics
      and s.visitor_id is null
      and s.created_at >= p.start and s.created_at < p.end_at
      and not s.is_internal)                                           as variant_mismatch;
