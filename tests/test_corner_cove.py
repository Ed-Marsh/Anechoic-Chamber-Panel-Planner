"""Corner cove: the 90 degree connector on the 12 edges, instead of hat & flat."""
import copy

from chamber import core
from helpers import example


def plan_for(**changes):
    cfg = example()
    cfg.update(changes)
    m = core.build(cfg)
    return m, core.compute_plan(m)


def test_corners_off_has_no_cove():
    m, plan = plan_for()
    assert plan["cove_rows"] == []
    assert not any("cove" in r[0].lower() for r in plan["bom"])
    assert not any(layer == "COVE" for layer, _, _ in core.solids(m))


def test_corners_on_moves_the_12_edges_out_of_hat_and_flat():
    _, off = plan_for()
    _, on = plan_for(corner_joints=True)
    assert on["total_hf"] == off["total_hf"]
    assert on["hatflat_rows"] == off["hatflat_rows"]
    assert len(on["cove_rows"]) >= 12
    assert {r[0].split("/")[0] for r in on["cove_rows"]} == {
        "FLR-EDGE-N", "FLR-EDGE-S", "FLR-EDGE-E", "FLR-EDGE-W",
        "CLG-EDGE-N", "CLG-EDGE-S", "CLG-EDGE-E", "CLG-EDGE-W",
        "VERT-NE", "VERT-NW", "VERT-SE", "VERT-SW"}


def test_cove_run_and_bom_lines():
    m, plan = plan_for(corner_joints=True)
    f, w = m["surfaces"]["floor"]["w"], m["surfaces"]["floor"]["h"]
    expected = 4 * f + 4 * w + 4 * m["H"]
    assert abs(plan["total_cove"] - expected) < 0.01
    bom = {r[0]: r for r in plan["bom"]}
    assert bom["Corner cove (90 degree connector)"][3] == plan["cove_bar_count"]
    assert bom["Corner cove total run"][3] == round(expected / 1000, 2)
    assert "Corner cove:" in plan["summary"]


def test_cove_fasteners_two_per_pitch_interval():
    cfg = example()
    cfg["corner_joints"] = True
    cfg["hat_flat"]["screw_pitch"] = 150
    plan = core.compute_plan(core.build(cfg))
    assert plan["cove_fasteners"] == -(-plan["total_cove"] // 150) * 2


def test_3d_cove_is_off_by_default_and_a_switch_turns_it_on():
    cfg = example()
    cfg["corner_joints"] = True
    assert not [s for s in core.solids(core.build(cfg)) if s[0] == "COVE"]
    cfg["corner_cove"] = {"leg": 50, "draw_in_3d": True}
    m = core.build(cfg)
    cove = [s for s in core.solids(m) if s[0] == "COVE"]
    assert len(cove) == 24                      # 12 edges x 2 legs
    assert not [s for s in core.solids(m, explode=300) if s[0] == "COVE"]
    for _, _, (x0, y0, z0, x1, y1, z1) in cove:   # all inside the internal volume
        assert -1e-6 <= x0 < x1 <= m["L"] + 1e-6
        assert -1e-6 <= y0 < y1 <= m["W"] + 1e-6
        assert -1e-6 <= z0 < z1 <= m["H"] + 1e-6


def test_leg_must_be_positive():
    cfg = copy.deepcopy(example())
    cfg["corner_cove"] = {"leg": 0}
    _, issues = core.validate_config(cfg)
    assert any(p == "corner_cove.leg" for p, _ in issues)
