-- Dime accounts & picks. Dime shares Stix's Supabase project, so one sign-in works in both apps (Michael, 2027-01-01).
-- Run once: Supabase > SQL Editor > paste > Run. Safe to re-run. Run it BEFORE the app update that uses it goes live.
--
-- Shared with Stix and NOT changed here: auth.users (sign-in), profiles (21+ and unit size), unit_changes (unit log),
-- admins, delete_my_account(). Deleting an account removes that person's Stix AND Dime data (on delete cascade).
--
-- New, used only by Dime:
--   dime_games     tip time per NBA / college game. Anyone can read; written only through dime_sync_games().
--   dime_picks     each user's picks. A user sees and changes only their own, and only after confirming 21+.
--   dime_devices, dime_events   which screens are opened and which buttons are tapped. Not readable from the app.
--   dime_sync_key  a hash of the one key that may send tip times. That key can do nothing else.
--   Lock           the database refuses adding, changing or deleting a pick once its game has tipped off.

-- ---------- games ----------
create table if not exists public.dime_games (
  game_id    text primary key check (game_id ~ '^[0-9]{1,20}$'),        -- ESPN event id
  sport      text not null check (sport in ('nba', 'cbb')),
  start_at   timestamptz not null,
  updated_at timestamptz not null default now()
);
alter table public.dime_games enable row level security;
revoke all on public.dime_games from anon, authenticated;
grant select on public.dime_games to anon, authenticated;
drop policy if exists "dime games readable by everyone" on public.dime_games;
create policy "dime games readable by everyone" on public.dime_games for select to anon, authenticated using (true);

-- ---------- picks ----------
-- One pick per subject + market per game. Player props: subject_id = ESPN athlete id, side o/u.
-- Team bets (used later): market 'spread' (subject_id = 'spread', side home/away) and 'total' (subject_id = 'total', side o/u).
create table if not exists public.dime_picks (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null default auth.uid() references auth.users (id) on delete cascade,
  game_id      text not null references public.dime_games (game_id),
  subject_id   text not null check (char_length(subject_id) between 1 and 40),
  subject_name text not null check (char_length(subject_name) between 1 and 80),
  market       text not null check (market ~ '^[a-z_]{2,40}$'),
  side         text not null,
  line         numeric(6,1) not null,
  odds         int check (odds is null or abs(odds) between 100 and 100000),
  book         text check (book is null or char_length(book) <= 30),
  source       text not null default 'manual' check (source in ('manual', 'bet_fd', 'bet_dk')),
  line_captured_at timestamptz,
  units        numeric(4,2) not null default 1 check (units = 1),
  picked_at    timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  unique (user_id, game_id, subject_id, market),
  constraint dime_picks_side_ok check (case when market = 'spread' then side in ('home', 'away') else side in ('o', 'u') and line > 0 end)
);
create index if not exists dime_picks_game_idx on public.dime_picks (game_id);
alter table public.dime_picks enable row level security;
revoke all on public.dime_picks from anon, authenticated;
grant select, insert, update, delete on public.dime_picks to authenticated;

create or replace function public.dime_age_ok() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from profiles where id = auth.uid() and age_confirmed_at is not null) $$;
revoke all on function public.dime_age_ok() from public, anon;
grant execute on function public.dime_age_ok() to authenticated;

drop policy if exists "read own dime picks"   on public.dime_picks;
drop policy if exists "add own dime picks"    on public.dime_picks;
drop policy if exists "change own dime picks" on public.dime_picks;
drop policy if exists "delete own dime picks" on public.dime_picks;
create policy "read own dime picks"   on public.dime_picks for select to authenticated using (user_id = auth.uid());
create policy "add own dime picks"    on public.dime_picks for insert to authenticated with check (user_id = auth.uid() and public.dime_age_ok());
create policy "change own dime picks" on public.dime_picks for update to authenticated using (user_id = auth.uid()) with check (user_id = auth.uid() and public.dime_age_ok());
create policy "delete own dime picks" on public.dime_picks for delete to authenticated using (user_id = auth.uid());

-- Lock at tip, by the server's clock. App users only; the SQL Editor can still fix a pick.
create or replace function public.dime_pick_lock() returns trigger
language plpgsql security invoker set search_path = public as $$
declare tip timestamptz;
begin
  if current_user not in ('authenticated', 'anon') then return coalesce(new, old); end if;
  if tg_op in ('UPDATE', 'DELETE') then
    select start_at into tip from dime_games where game_id = old.game_id;
    if tip is null or now() >= tip then
      raise exception 'This pick is locked: the game has started.' using errcode = 'P0001';
    end if;
  end if;
  if tg_op in ('INSERT', 'UPDATE') then
    select start_at into tip from dime_games where game_id = new.game_id;
    if tip is null then raise exception 'This game isn''t ready for picks yet. Try again in a few minutes.' using errcode = 'P0001'; end if;
    if now() >= tip then raise exception 'Too late: the game has started.' using errcode = 'P0001'; end if;
    if tg_op = 'UPDATE' and new.user_id <> old.user_id then
      raise exception 'Not allowed to change who made a pick.' using errcode = 'P0001';
    end if;
    new.picked_at := now();          -- a changed pick is a new pick: its time moves with its line
    new.updated_at := now();
  end if;
  return coalesce(new, old);
end $$;
drop trigger if exists dime_picks_lock on public.dime_picks;
create trigger dime_picks_lock before insert or update or delete on public.dime_picks
  for each row execute function public.dime_pick_lock();

-- ---------- tip times from the data runs ----------
create table if not exists public.dime_sync_key (
  one      boolean primary key default true check (one),
  key_hash text not null,
  made_at  timestamptz not null default now()
);
alter table public.dime_sync_key enable row level security;
revoke all on public.dime_sync_key from anon, authenticated;

-- Makes a new key, stores only its hash and shows the key once. SQL Editor only. Running it again replaces the old key.
create or replace function public.dime_new_sync_key() returns text
language plpgsql security definer set search_path = public as $$
declare k text := 'dime_' || replace(gen_random_uuid()::text || gen_random_uuid()::text, '-', '');
begin
  insert into dime_sync_key (one, key_hash) values (true, encode(sha256(convert_to(k, 'UTF8')), 'hex'))
  on conflict (one) do update set key_hash = excluded.key_hash, made_at = now();
  return k;
end $$;
revoke all on function public.dime_new_sync_key() from public, anon, authenticated;

-- p_rows: [{"game_id", "sport", "start_at"}], at most 2000. Returns how many rows were new or changed.
create or replace function public.dime_sync_games(p_key text, p_rows jsonb) returns integer
language plpgsql security definer set search_path = public as $$
declare n integer;
begin
  if p_key is null or not exists (select 1 from dime_sync_key where key_hash = encode(sha256(convert_to(p_key, 'UTF8')), 'hex')) then
    raise exception 'Not allowed' using errcode = '42501';
  end if;
  if p_rows is null or jsonb_typeof(p_rows) <> 'array' or jsonb_array_length(p_rows) > 2000 then
    raise exception 'Bad rows' using errcode = '22023';
  end if;
  insert into dime_games as g (game_id, sport, start_at)
  select distinct on (x.game_id) x.game_id, x.sport, x.start_at
  from jsonb_to_recordset(p_rows) as x(game_id text, sport text, start_at timestamptz)
  on conflict (game_id) do update set start_at = excluded.start_at, updated_at = now()
    where g.start_at is distinct from excluded.start_at;
  get diagnostics n = row_count;
  return n;
end $$;
revoke all on function public.dime_sync_games(text, jsonb) from public;
grant execute on function public.dime_sync_games(text, jsonb) to anon, authenticated;

-- ---------- usage (same rules as Stix's 005_usage_tracking.sql, kept apart so Stix's numbers don't change) ----------
create table if not exists public.dime_devices (
  device_id  uuid primary key,
  user_id    uuid references auth.users (id) on delete set null,
  platform   text check (platform is null or platform ~ '^[a-z_]{1,20}$'),
  standalone boolean,
  first_seen timestamptz not null default now(),
  last_seen  timestamptz not null default now(),
  linked_at  timestamptz
);
create index if not exists dime_devices_user_idx on public.dime_devices (user_id);
create table if not exists public.dime_events (
  id        bigserial primary key,
  device_id uuid not null references public.dime_devices (device_id) on delete cascade,
  user_id   uuid references auth.users (id) on delete cascade,
  at        timestamptz not null default now(),
  kind      text not null check (kind in ('view', 'tap')),
  name      text not null check (name ~ '^[a-z_]{2,24}$'),
  detail    text check (detail is null or detail ~ '^[A-Za-z0-9 ._:|/=+-]{0,60}$'),
  secs      integer check (secs is null or (secs >= 0 and secs <= 86400))
);
create index if not exists dime_events_at_idx on public.dime_events (at);
create index if not exists dime_events_user_idx on public.dime_events (user_id, at);
create index if not exists dime_events_device_idx on public.dime_events (device_id, at);
alter table public.dime_devices enable row level security;
alter table public.dime_events  enable row level security;
revoke all on public.dime_devices from anon, authenticated;
revoke all on public.dime_events  from anon, authenticated;
revoke all on sequence public.dime_events_id_seq from anon, authenticated;

-- p_events: array (max 50) of {k: view|tap, n: name, d: detail, s: seconds, ago: seconds since}. 3000 per device per day.
create or replace function public.dime_log_events(p_device uuid, p_events jsonb, p_platform text default null, p_standalone boolean default null)
returns integer
language plpgsql security definer set search_path = public as $$
declare
  uid uuid := auth.uid();
  linked uuid;
  today_count integer;
  e jsonb;
  n integer := 0;
begin
  if p_device is null or jsonb_typeof(p_events) is distinct from 'array' or jsonb_array_length(p_events) = 0 then return 0; end if;
  if jsonb_array_length(p_events) > 50 then raise exception 'Too many events' using errcode = 'P0001'; end if;
  insert into dime_devices (device_id, platform, standalone)
  values (p_device, case when p_platform ~ '^[a-z_]{1,20}$' then p_platform end, p_standalone)
  on conflict (device_id) do update set last_seen = now(),
    platform = coalesce(excluded.platform, dime_devices.platform), standalone = coalesce(excluded.standalone, dime_devices.standalone);
  select user_id into linked from dime_devices where device_id = p_device;
  select count(*) into today_count from dime_events where device_id = p_device and at > now() - interval '1 day';
  for e in select * from jsonb_array_elements(p_events) loop
    exit when today_count + n >= 3000;
    begin
      if (e->>'k') in ('view', 'tap') and coalesce(e->>'n', '') ~ '^[a-z_]{2,24}$'
         and (e->>'d' is null or (e->>'d') ~ '^[A-Za-z0-9 ._:|/=+-]{0,60}$') then
        insert into dime_events (device_id, user_id, at, kind, name, detail, secs)
        values (p_device, coalesce(uid, linked),
                now() - make_interval(secs => least(greatest(coalesce((e->>'ago')::numeric, 0), 0), 86400)::double precision),
                e->>'k', e->>'n', nullif(e->>'d', ''),
                case when e ? 's' then least(greatest(round((e->>'s')::numeric), 0), 86400)::int end);
        n := n + 1;
      end if;
    exception when others then null;      -- skip a malformed item
    end;
  end loop;
  delete from dime_events where at < now() - interval '6 months';
  delete from dime_devices d where d.user_id is null and d.last_seen < now() - interval '6 months'
    and not exists (select 1 from dime_events x where x.device_id = d.device_id);
  return n;
end $$;
revoke all on function public.dime_log_events(uuid, jsonb, text, boolean) from public;
grant execute on function public.dime_log_events(uuid, jsonb, text, boolean) to anon, authenticated;

create or replace function public.dime_link_device(p_device uuid) returns void
language plpgsql security definer set search_path = public as $$
declare uid uuid := auth.uid();
begin
  if uid is null then raise exception 'Not signed in.' using errcode = 'P0001'; end if;
  if p_device is null then return; end if;
  insert into dime_devices (device_id, user_id, linked_at) values (p_device, uid, now())
  on conflict (device_id) do update set user_id = uid, linked_at = now(), last_seen = now();
  update dime_events set user_id = uid where device_id = p_device and user_id is null;
end $$;
revoke all on function public.dime_link_device(uuid) from public, anon;
grant execute on function public.dime_link_device(uuid) to authenticated;
