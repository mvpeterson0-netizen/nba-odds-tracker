"""The database rules in supabase/001_dime_accounts.sql, run on a throwaway local Postgres with Supabase's roles faked.
Skipped where Postgres isn't installed."""
import glob
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SQL = Path(__file__).resolve().parents[1] / "supabase" / "001_dime_accounts.sql"
BINS = sorted(glob.glob("/usr/lib/postgresql/*/bin"))
pytestmark = pytest.mark.skipif(not BINS or not shutil.which("psql"), reason="Postgres not installed")

A, B, KID = ("00000000-0000-4000-8000-00000000000" + c for c in "123")
STUB = f"""
create role anon; create role authenticated;
create schema auth; grant usage on schema auth, public to anon, authenticated;
create table auth.users (id uuid primary key, email text);
create function auth.uid() returns uuid language sql stable as $$ select nullif(current_setting('test.uid', true), '')::uuid $$;
alter default privileges in schema public grant all on tables to anon, authenticated;
alter default privileges in schema public grant all on functions to anon, authenticated;
create table public.profiles (id uuid primary key references auth.users (id) on delete cascade, age_confirmed_at timestamptz);
insert into auth.users values ('{A}'), ('{B}'), ('{KID}');
insert into public.profiles values ('{A}', now()), ('{B}', now()), ('{KID}', null);
"""


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    d = tmp_path_factory.mktemp("pg")
    as_pg = ["runuser", "-u", "postgres", "--"] if os.geteuid() == 0 else []
    if as_pg:
        for p in [d, *d.parents][:3]:
            p.chmod(0o755)
        shutil.chown(d, "postgres")
    ctl = [*as_pg, f"{BINS[-1]}/pg_ctl", "-D", f"{d}/data", "-w"]
    subprocess.run([*as_pg, f"{BINS[-1]}/initdb", "-D", f"{d}/data", "-U", "postgres", "-A", "trust"], check=True, capture_output=True, cwd="/")
    subprocess.run([*ctl, "-l", f"{d}/log", "-o", f"-k {d} -c listen_addresses= -c fsync=off", "start"], check=True, stdout=subprocess.DEVNULL, cwd="/")

    def q(sql, uid=None, role=None):
        pre = f"set test.uid = '{uid or ''}';" + (f"set role {role or 'authenticated'};" if uid or role else "")
        r = subprocess.run(["psql", "-h", str(d), "-U", "postgres", "-qAt", "-v", "ON_ERROR_STOP=1"], input=pre + sql, text=True, capture_output=True)
        if r.returncode:
            raise RuntimeError(r.stderr)
        return r.stdout.strip()

    try:
        q(STUB)
        q(SQL.read_text())
        q(SQL.read_text())                       # safe to re-run
        q("insert into dime_games values ('1', 'nba', now() + interval '1 hour'), ('2', 'nba', now() - interval '1 minute'), ('3', 'cbb', now() + interval '1 day')")
        yield q
    finally:
        subprocess.run([*ctl, "-m", "immediate", "stop"], stdout=subprocess.DEVNULL, cwd="/")


def add(game="1", subj="99", market="player_points", side="o", line=20.5, extra_cols="", extra_vals=""):
    return (f"insert into dime_picks (game_id, subject_id, subject_name, market, side, line{extra_cols}) "
            f"values ('{game}', '{subj}', 'Some Player', '{market}', '{side}', {line}{extra_vals})")


def refused(db, sql, words, **kw):
    with pytest.raises(RuntimeError, match=words):
        db(sql, **kw)


def test_picks_are_private_and_need_21(db):
    db(add(), uid=A)
    assert db("select count(*) from dime_picks", uid=A) == "1"
    assert db("select count(*) from dime_picks", uid=B) == "0"
    db("delete from dime_picks; update dime_picks set side = 'u'", uid=B)          # touches nothing
    assert db("select side from dime_picks") == "o"
    refused(db, add(), "row-level security", uid=KID)
    refused(db, add(), "permission denied", role="anon")
    refused(db, add(subj="5", extra_cols=", user_id", extra_vals=f", '{A}'"), "row-level security", uid=B)


def test_lock_at_tip(db):
    refused(db, add(game="2"), "Too late", uid=A)
    refused(db, add(game="77"), "ready for picks", uid=A)
    db(add(subj="lock", extra_cols=", picked_at", extra_vals=", '2020-01-01'"), uid=A)
    assert db("select picked_at > now() - interval '1 minute' from dime_picks where subject_id = 'lock'") == "t"
    db("update dime_picks set side = 'u', line = 21.5 where subject_id = 'lock'", uid=A)
    refused(db, "update dime_picks set game_id = '2' where subject_id = 'lock'", "Too late", uid=A)
    db("update dime_games set start_at = now() - interval '1 second' where game_id = '1'")
    try:
        refused(db, "update dime_picks set side = 'o' where subject_id = 'lock'", "locked", uid=A)
        refused(db, "update dime_picks set game_id = '3' where subject_id = 'lock'", "locked", uid=A)
        refused(db, "delete from dime_picks where subject_id = 'lock'", "locked", uid=A)
    finally:
        db("update dime_games set start_at = now() + interval '1 hour' where game_id = '1'")


def test_sides_and_values(db):
    db(add(game="3", subj="spread", market="spread", side="home", line=-3.5), uid=A)
    db(add(game="3", subj="total", market="total", side="o", line=150.5), uid=A)
    refused(db, add(game="3", subj="x", market="spread", side="o"), "side_ok", uid=A)
    refused(db, add(game="3", subj="x", side="home"), "side_ok", uid=A)
    refused(db, add(game="3", subj="x", line=-1), "side_ok", uid=A)
    refused(db, add(game="3", subj="x", extra_cols=", units", extra_vals=", 5"), "units", uid=A)
    refused(db, add(game="3", subj="x", extra_cols=", odds", extra_vals=", 50"), "odds", uid=A)


def test_sync_key_only_writes_games(db):
    rows = json.dumps([{"game_id": "500", "sport": "nba", "start_at": "2027-01-05T00:00Z"}])
    call = lambda k: f"select dime_sync_games('{k}', '{rows}')"
    refused(db, call("guess"), "Not allowed", role="anon")
    for who in ({"role": "anon"}, {"uid": A}):
        refused(db, "select dime_new_sync_key()", "permission denied", **who)
        refused(db, "select * from dime_sync_key", "permission denied", **who)
        refused(db, "update dime_games set start_at = now()", "permission denied", **who)
    key = db("select dime_new_sync_key()")
    assert key.startswith("dime_") and len(key) > 60
    assert db(f"select count(*) from dime_sync_key where key_hash like '%{key}%'") == "0"
    assert db(call(key), role="anon") == "1"
    assert db(call(key), role="anon") == "0"           # unchanged
    new = db("select dime_new_sync_key()")
    refused(db, call(key), "Not allowed", role="anon")
    assert db(call(new), role="anon") == "0"


def test_usage_and_account_deletion(db):
    dev = "00000000-0000-4000-8000-0000000000aa"
    ev = json.dumps([{"k": "view", "n": "board", "s": 12.4, "ago": 3}, {"k": "nope", "n": "x"}, {"k": "tap", "n": "pick", "d": "<bad>"}, {"k": "tap", "n": "pick", "s": "abc"}])
    assert db(f"select dime_log_events('{dev}', '{ev}', 'iphone', true)", role="anon") == "1"
    refused(db, "select * from dime_events", "permission denied", uid=B)
    refused(db, f"select dime_link_device('{dev}')", "permission denied", role="anon")
    db(f"select dime_link_device('{dev}')", uid=B)
    assert db("select user_id, secs from dime_events") == f"{B}|12"
    db(add(subj="del"), uid=B)
    db(f"delete from auth.users where id = '{B}'")
    assert db(f"select (select count(*) from dime_picks where user_id = '{B}') + (select count(*) from dime_events)") == "0"
