-- Soft launch monitoring (T20, used in T26)
-- Supabase SQL editor: select ONE query and run it (the editor shows only the last result).
-- Start of the soft launch is set in each query (p.start). Days are counted in Europe/Madrid.
-- Primary population (08_ab_test_plan.md, section 5): enrolled, not internal, not survey, not portfolio.


-- 1. Exit criterion: >= 300 visitors in the primary population (plus a rough signup rate)
with p as (select timestamptz '2026-12-22 00:00:00 Europe/Madrid' as start),
pop as (
  select e.visitor_id, e.exposed_at
  from ab_exposures e, p
  where e.exposed_at >= p.start
    and not e.is_internal
    and coalesce(e.utm_source, '') <> 'survey'
    and coalesce(e.utm_campaign, '') <> 'portfolio'
),
signed as (select distinct visitor_id from signup_attribution where visitor_id is not null)
select count(*)                                                    as visitors,
       greatest(0, 300 - count(*))                                 as remaining_to_300,
       count(g.visitor_id)                                         as signed_up,
       round(100.0 * count(g.visitor_id) / nullif(count(*), 0), 1) as signup_rate_pct,
       min(pop.exposed_at at time zone 'Europe/Madrid')            as first_exposure,
       max(pop.exposed_at at time zone 'Europe/Madrid')            as last_exposure
from pop
left join signed g on g.visitor_id = pop.visitor_id;


-- 2. SRM A1/A2 (chi-square, df = 1). Flag when chi2 > 6.635, i.e. p < 0.01 (as pre-registered).
with p as (select timestamptz '2026-12-22 00:00:00 Europe/Madrid' as start),
c as (
  select count(*) filter (where variant = 'A1') as a1,
         count(*) filter (where variant = 'A2') as a2
  from ab_exposures e, p
  where e.exposed_at >= p.start
    and not e.is_internal
    and coalesce(e.utm_source, '') <> 'survey'
    and coalesce(e.utm_campaign, '') <> 'portfolio'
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
with p as (select timestamptz '2026-12-22 00:00:00 Europe/Madrid' as start),
pop as (
  select e.visitor_id, (e.exposed_at at time zone 'Europe/Madrid')::date as day
  from ab_exposures e, p
  where e.exposed_at >= p.start
    and not e.is_internal
    and coalesce(e.utm_source, '') <> 'survey'
    and coalesce(e.utm_campaign, '') <> 'portfolio'
),
signed as (select distinct visitor_id from signup_attribution where visitor_id is not null)
select day,
       count(*)            as visitors,
       count(g.visitor_id) as signed_up
from pop
left join signed g on g.visitor_id = pop.visitor_id
group by day
order by day;


-- 4a. By source: enrolled visitors (all segments, not internal)
with p as (select timestamptz '2026-12-22 00:00:00 Europe/Madrid' as start),
signed as (select distinct visitor_id from signup_attribution where visitor_id is not null)
select case
         when e.utm_source = 'survey'       then 'survey'
         when e.utm_campaign = 'portfolio'  then 'portfolio'
         when e.utm_source is not null      then e.utm_source || ' / ' || coalesce(e.utm_medium, '-')
         when e.referrer_domain is not null then 'ref: ' || e.referrer_domain
         else 'direct'
       end                 as source,
       count(*)            as visitors,
       count(g.visitor_id) as signed_up
from ab_exposures e
cross join p
left join signed g on g.visitor_id = e.visitor_id
where e.exposed_at >= p.start and not e.is_internal
group by 1
order by 2 desc;


-- 4b. By source: all signups, including visitors without analytics consent
with p as (select timestamptz '2026-12-22 00:00:00 Europe/Madrid' as start)
select case
         when s.utm_source = 'survey'      then 'survey'
         when s.utm_campaign = 'portfolio' then 'portfolio'
         when s.utm_source is not null     then s.utm_source || ' / ' || coalesce(s.utm_medium, '-')
         when s.referrer is not null       then 'ref: ' || s.referrer
         else 'direct'
       end                                          as source,
       count(*)                                     as signups,
       count(*) filter (where s.visitor_id is null) as without_consent
from signup_attribution s, p
where s.created_at >= p.start and not s.is_internal
group by 1
order by 2 desc;


-- 5. Consent rate (decisions, not unique visitors)
with p as (select timestamptz '2026-12-22 00:00:00 Europe/Madrid' as start)
select count(*) filter (where decision = 'accept') as accepted,
       count(*) filter (where decision = 'reject') as rejected,
       round(100.0 * count(*) filter (where decision = 'accept') / nullif(count(*), 0), 1) as accept_rate_pct
from cookie_consent_log c, p
where c.created_at >= p.start and not c.is_internal;


-- 6. Data quality: both must be 0
select
  (select count(*)
     from signup_attribution s
     left join ab_exposures e
       on e.visitor_id = s.visitor_id and e.experiment_id = s.experiment_id
    where s.visitor_id is not null and e.visitor_id is null)          as signups_without_exposure,
  (select count(*)
     from signup_attribution
    where consent_analytics and visitor_id is null and not is_internal) as variant_mismatch;
