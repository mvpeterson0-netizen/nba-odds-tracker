from nba_tracker.build import _read, norm_name
from nba_tracker.names import clean_player
from nba_tracker.propline import normalize


def test_team_tag_is_dropped():
    assert clean_player("Ace Buckner (CLEM)") == "Ace Buckner"
    assert clean_player("Some Guard (TA&M)") == "Some Guard"
    assert clean_player("Naz Reid") == "Naz Reid"
    assert norm_name("Paul McNeil Jr. (NCST)") == norm_name("Paul McNeil Jr.")


def test_nickname_alias():
    assert norm_name("Kameron Taylor (FSU)") == norm_name("Kam Taylor")


def test_saved_rows_and_new_pulls_are_cleaned(tmp_path):
    f = tmp_path / "caps.csv"
    f.write_text("player,point\nSam Lewis (UVA),15.5\n")
    assert _read(f)[0]["player"] == "Sam Lewis"
    ev = {"bookmakers": [{"key": "fanduel", "markets": [{"key": "player_points", "outcomes": [
        {"name": "Over", "description": "Sam Lewis (UVA)", "price": -110, "point": 15.5}]}]}]}
    assert normalize(ev)["bookmakers"][0]["markets"][0]["outcomes"][0]["description"] == "Sam Lewis"
