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
    names = {r[0].split("/")[0] for r in on["cove_rows"]}
    edges = ([f"{s}-EDGE-{d}" for s in ("FLR", "CLG") for d in "NSEW"]
             + [f"VERT-{d}" for d in ("NE", "NW", "SE", "SW")])
    assert names == {e + side for e in edges for side in ("-IN", "-OUT")}


def test_every_edge_has_an_inside_and_an_outside_piece_of_the_right_length():
    m, plan = plan_for(corner_joints=True, thickness_override={"floor": 30, "west": 18})
    plan = core.compute_plan(m)
    t = m["t"]
    want = {"FLR-EDGE-N": (m["L"], m["L"] + t["west"] + t["east"]),
            "FLR-EDGE-E": (m["W"], m["W"] + t["south"] + t["north"]),
            "VERT-NE": (m["H"], m["H"] + t["floor"] + t["ceiling"])}
    got = {}
    for r in plan["cove_rows"]:    # runs longer than the stock bar are split into parts
        got[r[0].split("/")[0]] = got.get(r[0].split("/")[0], 0) + r[1]
    for edge, (inner, outer) in want.items():
        assert abs(got[edge + "-IN"] - inner) < 0.1
        assert abs(got[edge + "-OUT"] - outer) < 0.1


def test_cove_run_and_bom_lines():
    m, plan = plan_for(corner_joints=True)
    t = m["t"]
    inner = 4 * m["L"] + 4 * m["W"] + 4 * m["H"]
    outer = (4 * (m["L"] + t["west"] + t["east"]) + 4 * (m["W"] + t["south"] + t["north"])
             + 4 * (m["H"] + t["floor"] + t["ceiling"]))
    assert abs(plan["total_cove"] - (inner + outer)) < 0.01
    bom = {r[0]: r for r in plan["bom"]}
    assert bom["Corner cove (90 degree connector), inside + outside"][3] == plan["cove_bar_count"]
    assert bom["Corner cove total run (inside + outside)"][3] == round((inner + outer) / 1000, 2)
    assert "Corner cove:" in plan["summary"]


def test_cove_bolts_two_per_pitch_interval_through_both_pieces():
    cfg = example()
    cfg["corner_joints"] = True
    cfg["hat_flat"]["screw_pitch"] = 150
    m = core.build(cfg)
    plan = core.compute_plan(m)
    inner = 4 * m["L"] + 4 * m["W"] + 4 * m["H"]
    assert plan["cove_fasteners"] == -(-inner // 150) * 2


def test_3d_cove_is_off_by_default_and_a_switch_turns_it_on():
    cfg = example()
    cfg["corner_joints"] = True
    assert not [s for s in core.solids(core.build(cfg)) if s[0] == "COVE"]
    cfg["corner_cove"] = {"leg": 50, "draw_in_3d": True}
    m = core.build(cfg)
    cove = [b for layer, _, b in core.solids(m) if layer == "COVE"]
    assert len(cove) == 48                      # 12 edges x inside and outside x 2 legs
    assert not [s for s in core.solids(m, explode=300) if s[0] == "COVE"]
    t = m["t"]
    inside = outside = 0
    for x0, y0, z0, x1, y1, z1 in cove:
        in_room = (-1e-6 <= x0 and x1 <= m["L"] + 1e-6 and -1e-6 <= y0 and y1 <= m["W"] + 1e-6
                   and -1e-6 <= z0 and z1 <= m["H"] + 1e-6)
        # outside pieces must not overlap the panels: every one is clear of the shell
        # on at least the axis it is thick in, or lies along its outer face
        in_shell = (x0 >= -t["west"] - 1e-6 and x1 <= m["L"] + t["east"] + 1e-6
                    and y0 >= -t["south"] - 1e-6 and y1 <= m["W"] + t["north"] + 1e-6
                    and z0 >= -t["floor"] - 1e-6 and z1 <= m["H"] + t["ceiling"] + 1e-6)
        inside += in_room
        outside += (not in_room) and not (in_shell and
                                          x0 > -t["west"] + 1e-6 and x1 < m["L"] + t["east"] - 1e-6
                                          and y0 > -t["south"] + 1e-6 and y1 < m["W"] + t["north"] - 1e-6
                                          and z0 > -t["floor"] + 1e-6 and z1 < m["H"] + t["ceiling"] - 1e-6)
    assert inside == 24 and outside == 24


def test_leg_must_be_positive():
    cfg = copy.deepcopy(example())
    cfg["corner_cove"] = {"leg": 0}
    _, issues = core.validate_config(cfg)
    assert any(p == "corner_cove.leg" for p, _ in issues)
