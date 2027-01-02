-- Dime admin page (Michael, 2027-01-02): Dime's traffic, and the people who have used Dime while signed in.
-- Run once: Supabase > SQL Editor > paste > Run, after 001. Safe to re-run. Adds three read-only functions; changes no data and nothing of Stix's.
--
-- Uses Stix's existing admins table and is_admin() (NFL-Odds-Tracker supabase/006_admin.sql), so a Stix admin is a Dime admin.
-- The page is public code. The data is protected here: each function refuses anyone who isn't an admin.

-- Traffic for the last p_days days (1-180), by Central-time day. Admins' own visits are left out unless p_include_admins.
create or replace function public.dime_admin_traffic(p_days integer default 7, p_include_admins boolean default false)
returns jsonb
language plpgsql stable security definer set search_path = public as $$
declare
  d integer := least(greatest(coalesce(p_days, 7), 1), 180);
  today date := (now() at time zone 'America/Chicago')::date;
  since timestamptz := (today - (d - 1))::timestamp at time zone 'America/Chicago';
  out jsonb;
begin
  if not is_admin() then raise exception 'Not allowed' using errcode = '42501'; end if;
  with ev as (
    select e.*, (e.at at time zone 'America/Chicago')::date as day from dime_events e
    left join dime_devices v on v.device_id = e.device_id
    where e.at >= since and (coalesce(p_include_admins, false) or not exists (select 1 from admins a where a.user_id in (e.user_id, v.user_id)))
  ), pk as (
    select p.* from dime_picks p
    where p.picked_at >= since and (coalesce(p_include_admins, false) or p.user_id not in (select a.user_id from admins a))
  )
  select jsonb_build_object(
    'visitors', (select count(distinct device_id) from ev),
    'signed_in', (select count(distinct user_id) from ev),
    'views', (select count(*) from ev where kind = 'view'),
    'secs', (select coalesce(sum(secs), 0) from ev where kind = 'view'),
    'picks', (select count(*) from pk),
    'pickers', (select count(distinct user_id) from pk),
    'per_day', (select jsonb_agg(jsonb_build_object('day', g.day::date,
                  'visitors', (select count(distinct device_id) from ev where ev.day = g.day::date),
                  'views', (select count(*) from ev where ev.day = g.day::date and kind = 'view')) order by g.day)
                from generate_series(today - (d - 1), today, interval '1 day') as g(day)),
    'screens', coalesce((select jsonb_agg(to_jsonb(s) order by s.visitors desc, s.views desc, s.name) from (
        select name, count(distinct device_id) as visitors, count(*) as views, coalesce(sum(secs), 0) as secs
        from ev where kind = 'view' group by name) s), '[]'::jsonb),
    'taps', coalesce((select jsonb_agg(to_jsonb(s) order by s.visitors desc, s.count desc, s.name) from (
        select name, count(distinct device_id) as visitors, count(*) as count from ev where kind = 'tap' group by name) s), '[]'::jsonb),
    'players', coalesce((select jsonb_agg(to_jsonb(s) order by s.visitors desc, s.views desc, s.id) from (
        select detail as id, count(distinct device_id) as visitors, count(*) as views
        from ev where kind = 'view' and name = 'player' and detail is not null
        group by detail order by 2 desc, 3 desc, 1 limit 15) s), '[]'::jsonb),
    'teams', coalesce((select jsonb_agg(to_jsonb(s) order by s.visitors desc, s.views desc, s.id) from (
        select detail as id, count(distinct device_id) as visitors, count(*) as views
        from ev where kind = 'view' and name = 'cbb_team' and detail is not null
        group by detail order by 2 desc, 3 desc, 1 limit 15) s), '[]'::jsonb),
    'platforms', coalesce((select jsonb_agg(to_jsonb(s) order by s.visitors desc, s.platform) from (
        select coalesce(v.platform, 'unknown') as platform, coalesce(v.standalone, false) as home_screen, count(*) as visitors
        from dime_devices v where v.device_id in (select device_id from ev) group by 1, 2) s), '[]'::jsonb)
  ) into out;
  return out;
end $$;

-- Accounts that have used Dime: signed in on a browser here, or saved a Dime pick. Stix-only accounts are not listed.
create or replace function public.dime_admin_users()
returns table (user_id uuid, email text, is_admin boolean, created_at timestamptz, age_confirmed boolean, first_seen timestamptz,
               last_active timestamptz, picks bigint, devices bigint, views bigint, secs bigint)
language plpgsql stable security definer set search_path = public as $$
begin
  if not public.is_admin() then raise exception 'Not allowed' using errcode = '42501'; end if;
  return query
  select u.id, u.email::text, exists (select 1 from admins a where a.user_id = u.id), u.created_at,
         exists (select 1 from profiles p where p.id = u.id and p.age_confirmed_at is not null),
         least(v.first, k.first), greatest(v.last, e.last, k.last), k.n, v.n, e.n, e.secs
  from auth.users u
  cross join lateral (select count(*) as n, min(x.first_seen) as first, max(x.last_seen) as last from dime_devices x where x.user_id = u.id) v
  cross join lateral (select count(*) as n, min(x.picked_at) as first, max(x.picked_at) as last from dime_picks x where x.user_id = u.id) k
  cross join lateral (select count(*) filter (where x.kind = 'view') as n, coalesce(sum(x.secs) filter (where x.kind = 'view'), 0)::bigint as secs, max(x.at) as last
                      from dime_events x where x.user_id = u.id) e
  where v.n > 0 or k.n > 0
  order by greatest(v.last, e.last, k.last) desc nulls last;
end $$;

-- One person's latest 100 screens and taps.
create or replace function public.dime_admin_user_activity(p_user uuid)
returns table (at timestamptz, kind text, name text, detail text, secs integer)
language plpgsql stable security definer set search_path = public as $$
begin
  if not public.is_admin() then raise exception 'Not allowed' using errcode = '42501'; end if;
  return query select e.at, e.kind, e.name, e.detail, e.secs from dime_events e where e.user_id = p_user order by e.at desc, e.id desc limit 100;
end $$;

revoke all on function public.dime_admin_traffic(integer, boolean) from public, anon;
revoke all on function public.dime_admin_users() from public, anon;
revoke all on function public.dime_admin_user_activity(uuid) from public, anon;
grant execute on function public.dime_admin_traffic(integer, boolean) to authenticated;
grant execute on function public.dime_admin_users() to authenticated;
grant execute on function public.dime_admin_user_activity(uuid) to authenticated;

select count(*) as admins_now from public.admins;      -- should be 1 or more
