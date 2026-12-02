"""Corner cove: the 90 degree connector on the 12 edges, always part of the build.

Every edge has a pair, one piece inside and one outside, with the panels held in the
gap between them and bolted through."""
import copy

from chamber import core
from helpers import example


def plan_for(**changes):
    cfg = example()
    cfg.update(changes)
    m = core.build(cfg)
    return m, core.compute_plan(m)


EDGES = ([f"{s}-EDGE-{d}" for s in ("FLR", "CLG") for d in "NSEW"]
         + [f"VERT-{d}" for d in ("NE", "NW", "SE", "SW")])


def test_the_12_edges_are_cove_not_hat_and_flat():
    _, plan = plan_for()
    assert {r[0].split("/")[0] for r in plan["cove_rows"]} == {e + side for e in EDGES for side in ("-IN", "-OUT")}
    assert not any("EDGE" in r[0] or "VERT" in r[0] for r in plan["hatflat_rows"])
    assert any(r[0].startswith("Corner cove") for r in plan["bom"])


def test_an_old_config_with_corner_joints_still_builds_the_same():
    _, new = plan_for()
    _, old = plan_for(corner_joints=False)
    assert old["bom"] == new["bom"] and old["cove_rows"] == new["cove_rows"]


def test_every_edge_has_an_inside_and_an_outside_piece_of_the_right_length():
    m, plan = plan_for(thickness_override={"floor": 30, "west": 18})
    t = m["t"]
    trim = 2 * m["cfg"]["corner_cove"]["leg"]     # both ends stop short of the corner cap
    want = {"FLR-EDGE-N": (m["L"] - trim, m["L"] + t["west"] + t["east"] - trim),
            "FLR-EDGE-E": (m["W"] - trim, m["W"] + t["south"] + t["north"] - trim),
            "VERT-NE": (m["H"] - trim, m["H"] + t["floor"] + t["ceiling"] - trim)}
    got = {}
    for r in plan["cove_rows"]:    # runs longer than the stock bar are split into parts
        got[r[0].split("/")[0]] = got.get(r[0].split("/")[0], 0) + r[1]
    for edge, (inner, outer) in want.items():
        assert abs(got[edge + "-IN"] - inner) < 0.1
        assert abs(got[edge + "-OUT"] - outer) < 0.1


def test_cove_run_and_bom_lines():
    m, plan = plan_for()
    t = m["t"]
    inner = 4 * m["L"] + 4 * m["W"] + 4 * m["H"] - 12 * 2 * 50
    outer = (4 * (m["L"] + t["west"] + t["east"]) + 4 * (m["W"] + t["south"] + t["north"])
             + 4 * (m["H"] + t["floor"] + t["ceiling"])) - 12 * 2 * 50
    assert abs(plan["total_cove"] - (inner + outer)) < 0.01
    bom = {r[0]: r for r in plan["bom"]}
    assert bom["Corner cove (90 degree connector), inside + outside"][3] == plan["cove_bar_count"]
    assert bom["Corner cove total run (inside + outside)"][3] == round((inner + outer) / 1000, 2)
    assert "Corner cove:" in plan["summary"]
    assert bom["Corner cap (where 3 cove pieces meet), inside + outside"][3] == 16


def test_end_trim_defaults_to_the_leg_and_can_be_set():
    _, default = plan_for()
    _, by_leg = plan_for(corner_cove={"leg": 50, "end_trim": 50})
    _, none = plan_for(corner_cove={"leg": 50, "end_trim": 0})
    _, more = plan_for(corner_cove={"leg": 50, "end_trim": 80})
    assert default["total_cove"] == by_leg["total_cove"]
    assert abs(none["total_cove"] - default["total_cove"] - 24 * 2 * 50) < 0.01
    assert abs(default["total_cove"] - more["total_cove"] - 24 * 2 * 30) < 0.01


def test_3d_pieces_stop_short_of_the_corners():
    m = core.build(example())
    xs = [b for layer, _, b in core.solids(m) if layer == "COVE" and b[4] - b[1] < 60 and b[5] - b[2] < 60]
    inside = [b for b in xs if b[1] >= 0 and b[4] <= m["W"] and b[0] >= 0]
    assert all(b[0] == 50 and b[3] == m["L"] - 50 for b in inside)


def test_cove_bolts_two_per_pitch_interval_through_both_pieces():
    m, plan = plan_for()
    inner = 4 * m["L"] + 4 * m["W"] + 4 * m["H"] - 12 * 2 * 50
    assert plan["cove_fasteners"] == -(-inner // 150) * 2


def test_3d_has_both_pieces_on_every_edge_and_each_leg_is_labelled_with_its_surface():
    m = core.build(example())
    cove = [(label, b) for layer, label, b in core.solids(m) if layer == "COVE"]
    assert len(cove) == 48                      # 12 edges x inside and outside x 2 legs
    assert {label for label, _ in cove} <= set(core.SURFACES)
    inside = 0
    for _, (x0, y0, z0, x1, y1, z1) in cove:
        inside += (-1e-6 <= x0 and x1 <= m["L"] + 1e-6 and -1e-6 <= y0 and y1 <= m["W"] + 1e-6
                   and -1e-6 <= z0 and z1 <= m["H"] + 1e-6)
    assert inside == 24


def test_cove_explodes_with_the_surface_it_lies_against():
    m = core.build(example())
    flat = [(lab, b) for layer, lab, b in core.solids(m) if layer == "COVE"]
    blown = [(lab, b) for layer, lab, b in core.solids(m, explode=300) if layer == "COVE"]
    axis = {"floor": (2, -1), "ceiling": (2, 1), "north": (1, 1), "south": (1, -1),
            "east": (0, 1), "west": (0, -1)}
    for (lab, a), (lab2, b) in zip(flat, blown):
        assert lab == lab2
        i, sign = axis[lab]
        for k in range(6):
            want = a[k] + (300 * sign if k % 3 == i else 0)
            assert abs(b[k] - want) < 1e-6


def test_leg_must_be_positive():
    cfg = copy.deepcopy(example())
    cfg["corner_cove"] = {"leg": 0}
    _, issues = core.validate_config(cfg)
    assert any(p == "corner_cove.leg" for p, _ in issues)


def _overlap(a, b):
    return all(min(a[i + 3], b[i + 3]) - max(a[i], b[i]) > 1e-6 for i in range(3))


def test_hat_and_flat_stops_short_of_the_cove():
    from helpers import variants
    for name in ("example", "door_north", "door_west", "no_door", "straight", "corners"):
        m = core.build(variants()[name])
        solids = core.solids(m)
        cove = [b for layer, _, b in solids if layer == "COVE"]
        hf = [b for layer, _, b in solids if layer in ("HAT", "FLAT")]
        assert not [1 for c in cove for h in hf if _overlap(c, h)], name


def test_seams_are_shortened_only_at_the_surface_edge():
    m = core.build(example())
    leg = m["cfg"]["corner_cove"]["leg"]
    south = m["surfaces"]["east"]            # no wall thickness offset on east/west walls
    for seam in south["seams"]:
        a, b = core.seam_span(m, "east", seam)
        full_a, full_b = seam[2], seam[3]
        extent = south["h"] if seam[0] == "V" else south["w"]
        assert a == (full_a + leg if full_a <= 0.5 else full_a)
        assert b == (full_b - leg if full_b >= extent - 0.5 else full_b)
