import json

from nba_tracker import accounts


class Resp:
    def __init__(self, code): self.status_code, self.ok, self.text = code, code < 400, "2"


def setup(tmp_path, monkeypatch, codes):
    for folder, gid in (("latest", "1"), ("cbb/latest", "2")):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "games_today.json").write_text(json.dumps({"rows": [{"game_id": gid, "start_utc": "2027-01-02T00:00Z"}, {"game_id": gid + "9"}]}))
    sent = []
    monkeypatch.setattr(accounts.requests, "post", lambda url, **k: sent.append(k["json"]) or Resp(codes[len(sent) - 1]))
    return sent


def test_sends_both_sports(tmp_path, monkeypatch):
    sent = setup(tmp_path, monkeypatch, [503, 200])
    monkeypatch.setenv("DIME_SYNC_KEY", "k")
    assert accounts.main(tmp_path) == 0 and len(sent) == 2
    assert [(r["game_id"], r["sport"]) for r in sent[1]["p_rows"]] == [("1", "nba"), ("2", "cbb")]


def test_no_key_sends_nothing_and_bad_key_warns(tmp_path, monkeypatch, capsys):
    sent = setup(tmp_path, monkeypatch, [401])
    monkeypatch.delenv("DIME_SYNC_KEY", raising=False)
    assert accounts.main(tmp_path) == 0 and not sent
    monkeypatch.setenv("DIME_SYNC_KEY", "secret-k")
    assert accounts.main(tmp_path) == 1 and len(sent) == 1
    assert "secret-k" not in capsys.readouterr().out
