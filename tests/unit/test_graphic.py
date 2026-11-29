import pytest
from qgis.PyQt.QtCore import QPointF, QSize


def first_point(item):
    element = item.path().elementAt(0)
    return element.x, element.y


def test_categories_are_drawn_between_their_limits(make_window):
    window = make_window("ticino")
    scene = window.graph_plot.scene()
    model = scene.model
    limits = ['worst'] + model.profiles + ['best']

    assert len(scene.category_items) == len(model.categories) == 3
    for i, category in enumerate(model.categories):
        # The category path starts with its upper limit
        upper = scene.profiles_items[limits[i + 1]]
        assert first_point(scene.category_items[category]) \
            == first_point(upper)


def make_scene(window):
    # The window is not shown, give the graph a realistic size
    scene = window.graph_plot.scene()
    scene.update(QSize(800, 600))
    return scene


def drag(scene, profile, cid, y):
    handle = scene.handle_items[profile][cid]
    handle.drag_to(QPointF(handle.pos().x() + 50, y))
    return handle


def test_dragging_a_profile_handle_updates_the_table(make_window):
    window = make_window("ticino")
    scene = make_scene(window)
    criteria = [c.id for c in window.criteria if not c.disabled]
    cid = criteria[0]
    col = criteria.index(cid)
    old_value = window.bpt['b2'].performances[cid]

    # Drag b2 above the top of the axis, it stops at the best value
    handle = drag(scene, 'b2', cid, scene.ymax - 100)

    assert handle.pos().x() == first_point(scene.profiles_items['b2'])[0]
    assert handle.pos().y() == scene.ymax
    best = scene.best.performances[cid]
    assert window.bpt['b2'].performances[cid] == best != old_value
    assert float(window.table_prof.item(1, col).text()) == best
    assert first_point(scene.profiles_items['b2'])[1] == scene.ymax
    # The scene was updated in place, not rebuilt
    assert window.graph_plot.scene() is scene


@pytest.mark.parametrize("profile, y, neighbour", [
    ('b1', -10000, 'b2'),
    ('b2', 10000, 'b1'),
])
def test_dragging_a_profile_handle_stops_at_its_neighbours(
        make_window, profile, y, neighbour):
    window = make_window("ticino")
    scene = make_scene(window)
    for c in window.criteria:
        if c.disabled:
            continue
        handle = drag(scene, profile, c.id, y)

        neighbour_handle = scene.handle_items[neighbour][c.id]
        assert handle.pos().y() == neighbour_handle.pos().y()
        assert window.bpt[profile].performances[c.id] \
            == window.bpt[neighbour].performances[c.id]


def test_dragging_the_lowest_profile_stops_at_the_worst_value(make_window):
    window = make_window("ticino")
    scene = make_scene(window)
    cid = [c.id for c in window.criteria if not c.disabled][0]

    handle = drag(scene, 'b1', cid, 10000)

    assert handle.pos().y() == scene.ymin
    assert window.bpt['b1'].performances[cid] \
        == scene.worst.performances[cid]


def test_dragging_a_profile_handle_rounds_the_value(make_window):
    window = make_window("ticino")
    scene = make_scene(window)
    cid = [c.id for c in window.criteria if not c.disabled][0]
    handle = scene.handle_items['b1'][cid]

    # Between the worst value and b2, at an arbitrary position
    upper = scene.handle_items['b2'][cid].pos().y()
    handle.drag_to(QPointF(handle.pos().x(),
                           (2 * scene.ymin + upper) / 3 + 0.37))

    value = window.bpt['b1'].performances[cid]
    worst = scene.worst.performances[cid]
    b2 = window.bpt['b2'].performances[cid]
    assert min(worst, b2) < value < max(worst, b2)
    assert len(("%g" % value).replace("-", "").replace(".", "")
               .lstrip("0")) <= 4
