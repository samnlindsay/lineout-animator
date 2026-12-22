from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from src.call_spec import ColdMaul, DummyJump, FlybyPod, HotPass, LiftAndJump, Move, Throw, load_call_spec, parse_call_spec, with_bang
from src.spec_choreography import build_call_timeline


SPEC_PATH = Path(__file__).resolve().parents[1] / "call_specs" / "5man-split-2-cold.yaml"
SHORTHAND_PATH = SPEC_PATH.with_name("5man-split-cold-shorthand.yaml")
SQUEEZE_12_PATH = SPEC_PATH.with_name("5man-squeeze-12-cold.yaml")
HOT_PATH = SPEC_PATH.with_name("5man-split-2-hot.yaml")
SQUEEZE_HOT_PATH = SPEC_PATH.with_name("5man-squeeze-1-hot.yaml")
FLYBY_PATH = SPEC_PATH.with_name("5man-split-2-flyby.yaml")
SEVEN_SQUEEZE_PATH = SPEC_PATH.with_name("7man-squeeze-1-cold.yaml")
SEVEN_SQUEEZE_2_PLUS_PATH = SPEC_PATH.with_name("7man-squeeze-2plus-cold.yaml")
SPLIT_20_PATH = SPEC_PATH.with_name("5man-split-20-cold.yaml")
BANG_PATH = SPEC_PATH.parent.parent / "bang_specs" / "5-man-squeeze-cold.yaml"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda data: data["walk_in"].update(cue_fraction=0), "cue_fraction"),
        (lambda data: data["walk_in"].update(cue_fraction=1), "cue_fraction"),
        (lambda data: data["walk_in"].update(speed=True), "walk_in.speed"),
        (lambda data: data["walk_in"]["prepare"].update(J2="2.jumper"), "cannot move the trigger"),
        (lambda data: data["walk_in"]["cue"].update(speaker="missing"), "unknown role"),
        (lambda data: data["sequence"][0]["parallel"][1].update(on_trigger_arrival="yes"), "on_trigger_arrival"),
        (lambda data: data["sequence"][0]["parallel"][1].update(speed=6), "on_trigger_arrival"),
        (lambda data: data.pop("walk_in"), "on_trigger_arrival requires walk_in"),
    ],
)
def test_invalid_walk_in_and_arrival_throw_are_rejected(change, message):
    with BANG_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    change(data)
    with pytest.raises(ValueError, match=message):
        parse_call_spec(data)


def test_bang_rejects_an_unsupported_trigger():
    spec = load_call_spec(SPEC_PATH)

    with pytest.raises(ValueError, match="Bang is not supported"):
        with_bang(replace(spec, trigger="J1"))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda data: data["sequence"][1]["parallel"][0].update(supporter="J3"), "must differ"),
        (lambda data: data["sequence"][1]["parallel"][0].update(overlap_next="yes"), "overlap_next"),
        (lambda data: data["sequence"][2]["parallel"][0].update(binders=["L1", "L1"]), "must be distinct"),
        (lambda data: data["sequence"][2]["parallel"][1].update(to="J3"), "catcher in the same phase"),
        (lambda data: data["sequence"][2]["parallel"][1].update(arrive_at="jump_peak"), "jumper in the same phase"),
        (lambda data: data["sequence"][3]["parallel"][0].update(rear_after_support="yes"), "rear_after_support"),
        (lambda data: data["sequence"][3]["parallel"][0].update(
            rear_after_support=True, late_support={"R": "rear_right"}), "late_support"),
        (lambda data: data["sequence"][3]["parallel"][0].update(rear_speed=True), "rear_speed"),
        (lambda data: data["sequence"][3]["parallel"][0].update(rear_speed=0), "rear_speed"),
        (lambda data: data["sequence"][3]["parallel"][0].update(rear_speed=float("inf")), "rear_speed"),
        (lambda data: data["sequence"][3]["parallel"][0].update(support_order="unknown"), "support_order"),
        (lambda data: data["sequence"][3]["parallel"][0].update(support_speeds={"J1": 0}), "support_speeds"),
        (lambda data: data["sequence"][3]["parallel"][0].update(support_speeds={"L2": 1}), "support_speeds"),
    ],
)
def test_ground_catch_and_late_rear_validation(change, message):
    with SPLIT_20_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["sequence"].insert(1, {"parallel": [
        {"action": "grounded_feint", "jumper": "J3", "supporter": "J1", "target": "2"}
    ]})
    change(data)
    with pytest.raises(ValueError, match=message):
        parse_call_spec(data)


def test_rear_after_support_requires_a_rear_player():
    with SPLIT_20_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    action = data["sequence"][2]["parallel"][0]
    action["rear_after_support"] = True
    action.pop("rear")
    with pytest.raises(ValueError, match="rear_after_support"):
        parse_call_spec(data)


@pytest.mark.parametrize(
    ("field", "message"),
    [
        (None, "expected a mapping"),
        ({"J1": True}, "expected a finite number"),
        ({"J1": float("inf")}, "expected a finite number"),
        ({"J9": 0.1}, "unknown role"),
        ({"hooker": 0.1}, "requires a lineout player"),
        ({"J1": -10}, "outside the lineout"),
        ({"J1": 0.8}, "player clearance"),
    ],
)
def test_invalid_formation_offsets_are_rejected(field, message):
    with SEVEN_SQUEEZE_2_PLUS_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["formation_offsets"] = field
    with pytest.raises(ValueError, match=message):
        build_call_timeline(parse_call_spec(data))


@pytest.mark.parametrize("change", [
    {"backwards": "yes"},
    {"backwards": True, "via": "arrival"},
    {"backwards": True, "constant_speed": True},
])
def test_invalid_backwards_movement_is_rejected(change):
    with SEVEN_SQUEEZE_2_PLUS_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["sequence"][0]["parallel"][0].update(change)
    with pytest.raises(ValueError, match="backwards"):
        parse_call_spec(data)


def test_constant_speed_movement_requires_a_boolean():
    with SEVEN_SQUEEZE_2_PLUS_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["sequence"][0]["parallel"][0]["constant_speed"] = "yes"
    with pytest.raises(ValueError, match="constant_speed"):
        parse_call_spec(data)


@pytest.mark.parametrize("value", [True, 0, -0.5, 1.01, float("inf"), float("nan")])
def test_invalid_trigger_walk_fraction_is_rejected(value):
    with SQUEEZE_12_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["trigger_walk_fraction"] = value
    with pytest.raises(ValueError, match="trigger_walk_fraction"):
        parse_call_spec(data)


def test_partial_trigger_walk_requires_a_trigger():
    with SQUEEZE_12_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data.pop("trigger")
    data["trigger_walk_fraction"] = 0.5
    with pytest.raises(ValueError, match="trigger_walk_fraction: requires a trigger"):
        parse_call_spec(data)


@pytest.mark.parametrize(
    ("value", "message"),
    [(None, "expected a mapping"), ({"J1": True}, "expected a finite number"),
     ({"J1": float("inf")}, "expected a finite number"), ({"J9": 90}, "unknown role"),
     ({"hooker": 90}, "requires a lineout player")],
)
def test_invalid_formation_facings_are_rejected(value, message):
    with SQUEEZE_12_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["formation_facings"] = value
    with pytest.raises(ValueError, match=message):
        build_call_timeline(parse_call_spec(data))


@pytest.mark.parametrize("change", [{"smooth_turn": "yes"}, {"smooth_turn": True, "turn_while_moving": False}])
def test_invalid_smooth_turn_is_rejected(change):
    with SQUEEZE_12_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["sequence"][0]["parallel"][0].update(change)
    with pytest.raises(ValueError, match="smooth_turn"):
        parse_call_spec(data)


@pytest.mark.parametrize("change", [{"dummy_jump": "yes"}, {"dummy_jump": True}])
def test_invalid_moving_dummy_is_rejected(change):
    with SQUEEZE_12_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["sequence"][0]["parallel"][0].update(change)
    with pytest.raises(ValueError, match="dummy_jump"):
        parse_call_spec(data)


@pytest.mark.parametrize("value", [None, "false", 0])
def test_fit_players_at_end_requires_a_boolean(value):
    with FLYBY_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["fit_players_at_end"] = value
    with pytest.raises(ValueError, match="fit_players_at_end: expected a boolean"):
        parse_call_spec(data)


@pytest.mark.parametrize("value", [True, False])
def test_fit_players_at_end_override_reaches_timeline(value):
    with FLYBY_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["fit_players_at_end"] = value
    assert build_call_timeline(parse_call_spec(data))["fit_players_at_end"] is value


def test_split_2_cold_call_loads_with_simultaneous_movements_and_catch():
    spec = load_call_spec(SPEC_PATH)

    assert (spec.formation, spec.call, spec.play) == ("5-man-split", "2", "cold")
    assert spec.trigger == "J2"
    assert spec.shorthand and spec.huddle_call is None
    assert spec.phases[0].cue.text == "Set"
    assert spec.phases[0].actions == (
        Move("J1", "2.front_lifter", "attack_side", turn_while_moving=True, smooth_turn=True),
        Move("J2", "front_bailout", after_movement="J1"),
        Move("J3", "2.jumper"),
        Move("L2", "2.back_lifter"),
    )
    assert spec.phases[1].actions == (
        LiftAndJump("J3", ("J1", "L2"), "2"),
        Throw("hooker", "J3", "jump_peak"),
    )
    assert spec.phases[2].actions == (
        ColdMaul("J3", "R", "throw_release", (("J2", "attack_side_wide"), ("hooker", "attack_side")), "hooker"),
    )


def test_shorthand_infers_split_default_call():
    spec = load_call_spec(SHORTHAND_PATH)
    assert spec.shorthand
    assert spec.call == "2"
    assert spec.huddle_call is None


@pytest.mark.parametrize("path", [SPEC_PATH, HOT_PATH, FLYBY_PATH, SQUEEZE_HOT_PATH,
                                   SPEC_PATH.with_name("5man-squeeze-cold-shorthand.yaml")])
@pytest.mark.parametrize("bang", [False, True])
def test_five_man_default_calls_always_use_shorthand(path, bang):
    spec = load_call_spec(path)
    if bang:
        spec = with_bang(spec)
    timeline = build_call_timeline(spec)
    assert spec.shorthand and spec.huddle_call is None
    assert not any(event["type"] == "huddle_gathered" for event in timeline["events"])
    formation = "Split" if spec.formation.endswith("split") else "Squeeze"
    assert timeline["speech"][0]["text"] == f"{formation} {spec.play.title()}"


def test_seven_man_squeeze_one_retains_huddle():
    spec = load_call_spec(SEVEN_SQUEEZE_PATH)
    timeline = build_call_timeline(spec)
    assert not spec.shorthand and spec.huddle_call == "7-man Squeeze 1 Cold"
    assert any(event["type"] == "huddle_gathered" for event in timeline["events"])


@pytest.mark.parametrize("huddle_call", [None, "5-man Split 2 Cold"])
def test_five_man_default_call_rejects_non_shorthand_opening(huddle_call):
    with SPEC_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["shorthand"] = False
    if huddle_call:
        data["huddle_call"] = huddle_call
    with pytest.raises(ValueError, match="must use shorthand"):
        parse_call_spec(data)


def test_squeeze_12_spec_describes_overlapping_dummy_and_throw():
    spec = load_call_spec(SQUEEZE_12_PATH)
    assert (spec.call, spec.play) == ("12", "cold")
    assert spec.phases[1].actions == (DummyJump("J1", "J2", "1", overlap_next=True),)
    assert spec.phases[3].actions == (
        LiftAndJump("J3", ("L1", "L2"), "2"),
        Throw("hooker", "J3", "jump_peak", after_players=("J1", "J2")),
    )
    assert spec.phases[4].actions[0].preserve_order


def test_hot_spec_loads_running_receiver_and_support():
    spec = load_call_spec(HOT_PATH)
    assert spec.play == "hot"
    assert spec.phases[2].actions == (HotPass("J3", "9", ("J2", "L1"), "hooker"),)


def test_squeeze_hot_spec_loads_without_followers():
    spec = load_call_spec(SQUEEZE_HOT_PATH)
    assert (spec.formation, spec.call, spec.play) == ("5-man-squeeze", "1", "hot")
    assert spec.receiver_join == "manual"
    assert spec.phases[0].actions[-1] == Move(
        "9", "1.receiver", "direct_arrival", after_movement="J1",
        turn_while_moving=True, speed=2.4, start_delay=0.2, overlap_next=True,
    )
    assert spec.phases[1].actions[-1] == Throw("hooker", "J1", "jump_peak", speed=5.0)
    assert spec.phases[2].actions == (HotPass("J1", "9", (), "hooker"),)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda data: data.update(receiver_join="later"), "receiver_join: expected"),
        (lambda data: data["sequence"][0]["parallel"].pop(), "manual requires a move for 9"),
        (lambda data: data["sequence"][0]["parallel"][-1].update(start_delay=-1), "start_delay"),
        (lambda data: data["sequence"][0]["parallel"][-1].update(speed=4.1), "speed"),
        (lambda data: data["sequence"][0]["parallel"][-1].update(overlap_next="yes"), "overlap_next"),
        (lambda data: data["sequence"][1]["parallel"][-1].update(speed=4), "speed"),
    ],
)
def test_invalid_manual_receiver_walk_in_is_rejected(change, message):
    with SQUEEZE_HOT_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    change(data)
    with pytest.raises(ValueError, match=message):
        parse_call_spec(data)


def test_flyby_spec_loads_maul_support_and_pod():
    spec = load_call_spec(FLYBY_PATH)
    assert spec.play == "flyby"
    assert spec.phases[2].actions == (
        ColdMaul("J3", "R", "ball_passes", (("J2", "direct"),), support=("J2",),
                 support_turn_while_moving=True, support_speed=2.4),
    )
    assert spec.phases[3].actions == (FlybyPod("R", "L1", "hooker"),)


@pytest.mark.parametrize(
    ("late_support", "message"),
    [
        ({"F": "unknown"}, "expected rear_right or behind_rear"),
        ({"F": "rear_right", "9": "rear_right"}, "positions must be distinct"),
        ({"J3": "rear_right"}, "distinct support roles"),
    ],
)
def test_invalid_late_maul_support_is_rejected(late_support, message):
    with SEVEN_SQUEEZE_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["sequence"][2]["parallel"][0]["late_support"] = late_support
    with pytest.raises(ValueError, match=message):
        parse_call_spec(data)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda data: data.update(play="cold"), "flyby_pod requires the flyby play"),
        (lambda data: data["sequence"][3]["parallel"][0].update(link="L1"), "pod players must be distinct"),
        (lambda data: data["sequence"][3]["parallel"][0].update(finish="unknown"), "unknown flyby finish"),
        (lambda data: data["sequence"][3]["parallel"][0].update(lead_start="unknown"), "lead_start: expected"),
        (lambda data: data["sequence"][3]["parallel"][0].update(link_approach="unknown"), "link_approach: expected"),
        (lambda data: data["sequence"][3]["parallel"][0].update(cleaner="R"), "pod players must be distinct"),
        (lambda data: data["sequence"][3]["parallel"][0].update(cleaner="J2", pull="J2"), "pod players must be distinct"),
        (lambda data: data["sequence"][3]["parallel"][0].update(pull="J9"), "unknown role"),
        (lambda data: data["sequence"][2]["parallel"][0].update(support=["R"]), "support players must be distinct"),
        (lambda data: data["sequence"][2]["parallel"][0].update(support="L1"), "support: expected a list"),
        (lambda data: data["sequence"][2]["parallel"][0].update(support_targets=[]), "support_targets: expected a mapping"),
        (lambda data: data["sequence"][2]["parallel"][0].update(support_targets={"L1": "1.jumper"}), "targets must name support players"),
        (lambda data: data["sequence"][2]["parallel"][0].update(support_turn_while_moving="yes"), "expected a boolean"),
        (lambda data: data["sequence"][2]["parallel"][0].update(support_speed=-1), "expected a positive speed"),
        (lambda data: data["sequence"][2]["parallel"][0].update(receiver_start_with="R"), "expected a different player"),
    ],
)
def test_invalid_flyby_is_rejected(change, message):
    with FLYBY_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    change(data)
    with pytest.raises(ValueError, match=message):
        parse_call_spec(data)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda data: data.update(play="cold"), "hot_pass requires the hot play"),
        (lambda data: data["sequence"][2]["parallel"][0].update(followers=["J2", "9"]), "participants must be distinct"),
        (lambda data: data["sequence"][2]["parallel"][0].update(followers=None), "followers: expected a list"),
    ],
)
def test_invalid_hot_pass_is_rejected(change, message):
    with HOT_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    change(data)
    with pytest.raises(ValueError, match=message):
        parse_call_spec(data)


@pytest.mark.parametrize(
    ("phase", "action", "change", "message"),
    [
        (1, 0, {"lifter": "J1"}, "dummy jumper and lifter must differ"),
        (1, 0, {"overlap_next": "yes"}, "expected a boolean"),
        (3, 1, {"after_staging": "yes"}, "expected a boolean"),
        (4, 0, {"preserve_order": "yes"}, "expected a boolean"),
        (0, 2, {"speed": -1}, "positive speed"),
        (2, 2, {"avoid": ["J2"]}, "expected distinct"),
    ],
)
def test_invalid_squeeze_12_options_are_rejected(phase, action, change, message):
    with SQUEEZE_12_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["sequence"][phase]["parallel"][action].update(change)
    with pytest.raises(ValueError, match=message):
        parse_call_spec(data)


def test_shorthand_infers_squeeze_default_call():
    with SHORTHAND_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    data["formation"] = "5-man-squeeze"
    data["sequence"][1]["parallel"][0]["target"] = "1"
    assert parse_call_spec(data).call == "1"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda data: data.update(call="3"), "defaults to call 2"),
        (lambda data: data.update(huddle_call="Split 2 Cold"), "cannot include huddle_call"),
        (lambda data: data.pop("trigger"), "requires a trigger"),
        (lambda data: data["sequence"][1]["parallel"][0].update(target="1"), "one jump at default call 2"),
        (lambda data: data.update(formation="7-man-split"), "no default call"),
    ],
)
def test_invalid_shorthand_calls_are_rejected(change, message):
    with SHORTHAND_PATH.open(encoding="utf-8") as file:
        data = yaml.safe_load(file)
    change(data)
    with pytest.raises(ValueError, match=message):
        parse_call_spec(data)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda data: data["sequence"][0]["parallel"][0].update(actor="J9"), "unknown role"),
        (lambda data: data.update(trigger="J9"), "unknown role"),
        (lambda data: data.pop("trigger"), "shorthand requires a trigger"),
        (lambda data: data["sequence"][0]["parallel"][0].update(speeed=2), "unknown fields"),
        (lambda data: data["sequence"][0]["parallel"][0].update(turn_while_moving="yes"), "expected a boolean"),
        (lambda data: data["sequence"][0]["parallel"][1].update(actor="J1"), "depend on their own"),
        (lambda data: data["sequence"][0]["parallel"][1].update(after_movement="L1"), "same phase"),
        (lambda data: data["sequence"][1]["parallel"][0].update(lifters=["J1", "J1"]), "distinct lifters"),
        (lambda data: data["sequence"][1]["parallel"][1].update(to="J2"), "jumper in the same phase"),
        (lambda data: data["sequence"][2]["parallel"][0].update(rear="R"), "rear player must differ"),
        (lambda data: data.update(play="hot"), "cold_maul requires the cold play"),
    ],
)
def test_invalid_specs_are_rejected_with_context(change, message):
    with SPEC_PATH.open(encoding="utf-8") as file:
        data = deepcopy(yaml.safe_load(file))
    change(data)
    with pytest.raises(ValueError, match=message):
        parse_call_spec(data)
