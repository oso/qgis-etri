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


def thresholds_on_axis(scene, profile, cid):
    """Return the threshold items drawn on the axis of cid, by name"""
    x = scene.handle_items[profile][cid].pos().x()
    items = {}
    for item in scene.threshold_items:
        line = item.line()
        if min(line.x1(), line.x2()) <= x <= max(line.x1(), line.x2()):
            name = item.toolTip().split()[0]
            items.setdefault(name, []).append(item)
    return items


def test_thresholds_are_shown_for_the_selected_profile_only(make_window):
    window = make_window("ticino")
    scene = make_scene(window)
    assert scene.threshold_items == []

    scene.select_profile('b1')
    assert scene.threshold_items
    items = thresholds_on_axis(scene, 'b1', 'PRICE')
    assert set(items) == {"Indifference", "Preference", "Veto"}
    assert "±15 (85 to 115)" in items["Indifference"][0].toolTip()

    scene.select_profile(None)
    assert scene.threshold_items == []


def test_indifference_bar_is_centred_on_the_profile(make_window):
    window = make_window("ticino")
    scene = make_scene(window)
    scene.select_profile('b1')

    handle = scene.handle_items['b1']['PRICE']
    bar = thresholds_on_axis(scene, 'b1', 'PRICE')["Indifference"][0]
    line = bar.line()
    assert (line.y1() + line.y2()) / 2 == pytest.approx(handle.pos().y())
    best = scene.best.performances['PRICE']
    worst = scene.worst.performances['PRICE']
    expected = 2 * 15 / abs(best - worst) * (scene.ymin - scene.ymax)
    assert abs(line.y2() - line.y1()) == pytest.approx(expected)


def test_thresholds_follow_the_dragged_profile(make_window):
    window = make_window("ticino")
    scene = make_scene(window)
    scene.select_profile('b2')

    handle = drag(scene, 'b2', 'PRICE', scene.ymax)

    bar = thresholds_on_axis(scene, 'b2', 'PRICE')["Indifference"][0]
    line = bar.line()
    assert max(line.y1(), line.y2()) > handle.pos().y()
    assert min(line.y1(), line.y2()) == pytest.approx(handle.pos().y())


def test_selection_is_kept_when_a_threshold_is_edited(make_window):
    window = make_window("ticino")
    window.graph_plot.scene().select_profile('b1')
    col = [c.id for c in window.criteria].index('PRICE')

    window.table_indiff.item(0, col).setText("20")

    scene = window.graph_plot.scene()
    assert scene.selected_profile == 'b1'
    items = thresholds_on_axis(scene, 'b1', 'PRICE')
    assert "±20 (80 to 120)" in items["Indifference"][0].toolTip()


def test_mrsort_shows_only_the_veto_thresholds(make_window):
    window = make_window("ticino")
    window.graph_plot.scene().select_profile('b1')

    window.cbox_mrsort.setChecked(True)

    scene = window.graph_plot.scene()
    names = {item.toolTip().split()[0] for item in scene.threshold_items}
    assert names == {"Veto"}

    window.cbox_noveto.setChecked(True)
    assert window.graph_plot.scene().threshold_items == []


def test_clicking_a_dot_selects_its_profile(make_window):
    from qgis.PyQt.QtCore import Qt
    from qgis.PyQt.QtTest import QTest

    window = make_window("ticino")
    window.resize(1000, 800)
    window.tab_parameters.setCurrentWidget(window.tab_profiles)
    window.show()
    QTest.qWaitForWindowExposed(window)
    view = window.graph_plot
    scene = view.scene()
    handle = scene.handle_items['b1']['PRICE']

    point = view.mapFromScene(handle.scenePos())
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton,
                     pos=point)
    assert scene.selected_profile == 'b1'

    # Click far from any dot
    point = view.mapFromScene(handle.scenePos().x() + 50, scene.ymin + 5)
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton,
                     pos=point)
    assert scene.selected_profile is None


def test_clicking_a_profile_line_selects_its_profile(make_window):
    from qgis.PyQt.QtCore import QPointF, Qt
    from qgis.PyQt.QtTest import QTest

    window = make_window("ticino")
    window.resize(1000, 800)
    window.tab_parameters.setCurrentWidget(window.tab_profiles)
    window.show()
    QTest.qWaitForWindowExposed(window)
    view = window.graph_plot
    scene = view.scene()
    criteria = [c.id for c in window.criteria if not c.disabled]
    a = scene.handle_items['b2'][criteria[0]].scenePos()
    b = scene.handle_items['b2'][criteria[1]].scenePos()

    # Middle of the segment between the first two dots of b2
    middle = (a + b) / 2
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton,
                     pos=view.mapFromScene(middle))
    assert scene.selected_profile == 'b2'
    assert scene.profiles_items['b2'].pen().width() == 2

    # Below the line, inside the area the line encloses
    below = middle + QPointF(0, 30)
    assert not scene.profiles_items['b2'].contains(below)
    QTest.mouseClick(view.viewport(), Qt.MouseButton.LeftButton,
                     pos=view.mapFromScene(below))
    assert scene.selected_profile != 'b2'
