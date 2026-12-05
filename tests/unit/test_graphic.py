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


def use_optimist(window):
    from qgis_etri.main import COMBO_PROC_OPTIMIST

    window.combo_procedure.setCurrentIndex(COMBO_PROC_OPTIMIST)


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
    """Return the threshold lines drawn on the axis of cid, by name"""
    from qgis.PyQt.QtWidgets import QGraphicsLineItem

    x = scene.handle_items[profile][cid].pos().x()
    items = {}
    for item in scene.threshold_items:
        if not isinstance(item, QGraphicsLineItem):
            continue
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
    assert "threshold: 15 (100 to 115)" in items["Indifference"][0].toolTip()

    scene.select_profile(None)
    assert scene.threshold_items == []


def threshold_ends_y(scene, profile, cid):
    """Return the positions of the threshold ends of profile on the
    axis of cid"""
    return [handle.pos().y()
            for (tid, c, sign), handle in scene.threshold_handles.items()
            if c == cid]


# The pessimistic procedure only uses s(a, b), the thresholds act below
# the profiles, on their worse side, whatever the criterion direction
@pytest.mark.parametrize("cid, sign", [
    ('PRICE', 1),        # To minimize
    ('ENVIRONMEN', -1),  # To maximize
])
def test_pessimistic_thresholds_are_below_the_profile(make_window, cid,
                                                      sign):
    window = make_window("ticino")
    scene = make_scene(window)
    scene.select_profile('b1')

    keys = {key for key in scene.threshold_handles if key[1] == cid}
    assert keys == {(tid, cid, sign) for tid in ('q', 'p', 'v')}
    y = scene.handle_items['b1'][cid].pos().y()
    assert all(end > y for end in threshold_ends_y(scene, 'b1', cid))

    bar = thresholds_on_axis(scene, 'b1', cid)["Indifference"][0]
    line = bar.line()
    assert min(line.y1(), line.y2()) == pytest.approx(y)
    assert max(line.y1(), line.y2()) > y


def test_optimistic_thresholds_are_on_both_sides(make_window):
    window = make_window("ticino")
    scene = make_scene(window)
    scene.select_profile('b1')
    assert not window.graph_plot.scene().optimist

    use_optimist(window)

    scene = window.graph_plot.scene()
    assert scene.optimist
    assert scene.selected_profile == 'b1'
    y = scene.handle_items['b1']['PRICE'].pos().y()
    ends = threshold_ends_y(scene, 'b1', 'PRICE')
    assert len(ends) == 6
    assert len([end for end in ends if end < y]) == 3
    items = thresholds_on_axis(scene, 'b1', 'PRICE')
    assert "±15 (85 to 115)" in items["Indifference"][0].toolTip()


def test_indifference_bar_is_centred_on_the_profile(make_window):
    window = make_window("ticino")
    use_optimist(window)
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
    assert "threshold: 20 (100 to 120)" in items["Indifference"][0].toolTip()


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


def price_y(scene, value):
    """Return the position of value on the PRICE axis of Ticino, from
    the positions of b1 (100) and b2 (50)"""
    y100 = scene.handle_items['b1']['PRICE'].pos().y()
    y50 = scene.handle_items['b2']['PRICE'].pos().y()
    return y100 + (value - 100) * (y50 - y100) / -50


def drag_threshold(scene, tid, sign, value):
    handle = scene.threshold_handles[(tid, 'PRICE', sign)]
    handle.drag_to(QPointF(handle.pos().x() + 30, price_y(scene, value)))
    return handle


def threshold_tooltip(scene, name):
    items = thresholds_on_axis(scene, 'b1', 'PRICE')
    return items[name][0].toolTip()


def test_dragging_a_threshold_end_updates_the_table(make_window):
    window = make_window("ticino")
    use_optimist(window)
    scene = make_scene(window)
    scene.select_profile('b1')
    col = [c.id for c in window.criteria].index('PRICE')

    handle = drag_threshold(scene, 'q', 1, 120)

    assert window.qpt['b'].performances['PRICE'] == 20
    assert float(window.table_indiff.item(0, col).text()) == 20
    assert handle.pos().x() == scene.handle_items['b1']['PRICE'].pos().x()
    assert handle.pos().y() == pytest.approx(price_y(scene, 120))
    # The other end follows
    other = scene.threshold_handles[('q', 'PRICE', -1)]
    assert other.pos().y() == pytest.approx(price_y(scene, 80))
    assert "±20 (80 to 120)" in threshold_tooltip(scene, "Indifference")
    assert window.graph_plot.scene() is scene
    assert scene.selected_profile == 'b1'


# On PRICE, b1 is 100, the axis goes from 30 to 150, q = 15, p = 40
# and v = 100 by default
@pytest.mark.parametrize("tid, value, veto, expected", [
    ('q', 30, None, 40),    # q stops at p
    ('p', 100, None, 15),   # p stops at q
    ('p', 30, None, 70),    # p stops at the axis end
    ('p', 30, 50, 50),      # p stops at v
])
def test_thresholds_stay_ordered(make_window, tid, value, veto, expected):
    window = make_window("ticino")
    if veto is not None:
        col = [c.id for c in window.criteria].index('PRICE')
        window.table_veto.item(0, col).setText(str(veto))
    use_optimist(window)
    scene = make_scene(window)
    scene.select_profile('b1')
    pt = {'q': window.qpt, 'p': window.ppt}[tid]

    drag_threshold(scene, tid, -1, value)

    assert pt['b'].performances['PRICE'] == expected
    assert window.qpt['b'].performances['PRICE'] \
        <= window.ppt['b'].performances['PRICE'] \
        <= window.vpt['b'].performances['PRICE']


def show_window(window, tab):
    from qgis.PyQt.QtTest import QTest

    window.resize(1000, 800)
    window.tab_parameters.setCurrentWidget(tab)
    window.show()
    QTest.qWaitForWindowExposed(window)
    return window.graph_plot


def mouse(view, kind, x, y):
    """Send a mouse event of kind at (x, y) in the scene to the view,
    with the left button"""
    from qgis.PyQt.QtCore import QEvent, QPointF, Qt
    from qgis.PyQt.QtGui import QMouseEvent
    from qgis.PyQt.QtWidgets import QApplication

    left = Qt.MouseButton.LeftButton
    none = Qt.MouseButton.NoButton
    button, buttons = {
        QEvent.Type.MouseButtonPress: (left, left),
        QEvent.Type.MouseMove: (none, left),
        QEvent.Type.MouseButtonRelease: (left, none),
    }[kind]
    # QPoint for mapToGlobal(), Qt 5 doesn't take QPointF
    pos = view.mapFromScene(QPointF(x, y))
    event = QMouseEvent(kind, QPointF(pos), QPointF(view.mapToGlobal(pos)),
                        button, buttons, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(view.viewport(), event)


def view_geometry(view):
    return view.mapToGlobal(view.rect().topLeft()), view.size()


def test_dragging_a_threshold_with_the_mouse(make_window):
    from qgis.PyQt.QtCore import QEvent, Qt
    from qgis_etri.table import HIGHLIGHT_COLOR

    window = make_window("ticino")
    view = show_window(window, window.tab_profiles)
    scene = view.scene()
    scene.select_profile('b1')
    handle = scene.threshold_handles[('p', 'PRICE', 1)]
    x = handle.scenePos().x()
    geometry = view_geometry(view)
    item = window.table_pref.item(0, [c.id for c in window.criteria]
                                  .index('PRICE'))

    mouse(view, QEvent.Type.MouseButtonPress, x, handle.scenePos().y())

    # The thresholds are shown as soon as the end is pressed, the
    # graphic doesn't move
    assert window.tab_parameters.currentWidget() is window.tab_plot
    assert window.tab_thresholds.currentWidget() is window.tab_pref
    assert item.background().color() == HIGHLIGHT_COLOR
    assert view.isVisible()
    assert view_geometry(view) == geometry

    # Two moves: the drag goes on after the thresholds are redrawn
    mouse(view, QEvent.Type.MouseMove, x, price_y(scene, 130))
    mouse(view, QEvent.Type.MouseMove, x, price_y(scene, 125))
    mouse(view, QEvent.Type.MouseButtonRelease, x, price_y(scene, 125))

    assert window.ppt['b'].performances['PRICE'] == pytest.approx(25, abs=1)
    assert scene.selected_profile == 'b1'
    # The cell stays selected, its highlight is removed on release
    assert window.table_pref.highlighted is None
    assert window.table_pref.currentItem() is item
    assert item.background().style() == Qt.BrushStyle.NoBrush
    assert window.tab_parameters.currentWidget() is window.tab_plot


def test_dragging_a_profile_with_the_mouse(make_window):
    from qgis.PyQt.QtCore import QEvent
    from qgis_etri.table import HIGHLIGHT_COLOR

    window = make_window("ticino")
    view = show_window(window, window.tab_plot)
    scene = view.scene()
    handle = scene.handle_items['b2']['PRICE']
    x, y = handle.scenePos().x(), handle.scenePos().y()
    geometry = view_geometry(view)
    item = window.table_prof.item(1, [c.id for c in window.criteria]
                                  .index('PRICE'))
    old_value = window.bpt['b2'].performances['PRICE']

    mouse(view, QEvent.Type.MouseButtonPress, x, y)

    assert window.tab_parameters.currentWidget() is window.tab_profiles
    assert window.table_prof.currentItem() is item
    assert item.background().color() == HIGHLIGHT_COLOR
    assert view_geometry(view) == geometry

    mouse(view, QEvent.Type.MouseMove, x, y - 20)
    mouse(view, QEvent.Type.MouseMove, x, y - 40)
    mouse(view, QEvent.Type.MouseButtonRelease, x, y - 40)

    assert window.bpt['b2'].performances['PRICE'] != old_value
    assert float(item.text()) == window.bpt['b2'].performances['PRICE']
    assert item.background().color() != HIGHLIGHT_COLOR
    assert window.graph_plot.scene() is scene


def test_graphic_is_hidden_on_the_criteria_tab(make_window):
    window = make_window("ticino")
    show_window(window, window.tab_criteria)
    assert not window.graph_plot.isVisible()

    for tab in (window.tab_profiles, window.tab_plot):
        window.tab_parameters.setCurrentWidget(tab)
        assert window.graph_plot.isVisible()

    window.tab_parameters.setCurrentWidget(window.tab_criteria)
    assert not window.graph_plot.isVisible()


def threshold_labels(scene, cid='PRICE'):
    """Return the labels of the threshold ends on the axis of cid, by
    text"""
    from qgis.PyQt.QtWidgets import QGraphicsTextItem

    x = scene.handle_items[scene.selected_profile][cid].pos().x()
    labels = {}
    for item in scene.threshold_items:
        if isinstance(item, QGraphicsTextItem) \
                and x < item.pos().x() < x + scene.hspacing / 2:
            labels[item.toPlainText()] = item
    return labels


def label_centre_y(label):
    return label.sceneBoundingRect().center().y()


def test_threshold_ends_are_labelled_with_their_value(make_window):
    window = make_window("ticino")
    use_optimist(window)
    scene = make_scene(window)
    scene.select_profile('b1')

    labels = threshold_labels(scene)
    assert {"q 85", "q 115", "p 60", "p 140", "v 0", "v 200"} \
        <= set(labels)
    for text, sign in (("q 85", -1), ("q 115", 1), ("p 140", 1)):
        handle = scene.threshold_handles[(text[0], 'PRICE', sign)]
        assert label_centre_y(labels[text]) \
            == pytest.approx(handle.pos().y())

    drag_threshold(scene, 'q', 1, 120)
    labels = threshold_labels(scene)
    assert {"q 80", "q 120"} <= set(labels)


def test_threshold_ends_beyond_the_axis_are_shown_at_its_ends(make_window):
    from qgis.PyQt.QtWidgets import QGraphicsPolygonItem
    from qgis_etri.graphic import THRESHOLD_TICK

    window = make_window("ticino")
    use_optimist(window)
    scene = make_scene(window)
    scene.select_profile('b1')

    # PRICE is to minimize: 0 is beyond the top, 200 beyond the bottom
    top = scene.threshold_handles[('v', 'PRICE', -1)]
    bottom = scene.threshold_handles[('v', 'PRICE', 1)]
    assert top.pos().y() == scene.ymax
    assert bottom.pos().y() == scene.ymin
    assert "beyond the top" in top.toolTip()
    assert "beyond the bottom" in bottom.toolTip()

    x = top.pos().x()
    triangles = [item for item in scene.threshold_items
                 if isinstance(item, QGraphicsPolygonItem)
                 and abs(item.polygon().boundingRect().center().x() - x)
                 < 2 * THRESHOLD_TICK]
    assert len(triangles) == 2
    # Pointing outwards
    tips = sorted(min(item.polygon(), key=lambda p: p.y()).y()
                  for item in triangles)
    assert tips[0] < scene.ymax
    assert max(max(p.y() for p in item.polygon())
               for item in triangles) > scene.ymin


def test_labels_of_ends_beyond_the_axis_do_not_overlap(make_window):
    window = make_window("ticino")
    col = [c.id for c in window.criteria].index('PRICE')
    # b1 +- 80 is beyond both axis ends, like the veto
    window.table_pref.item(0, col).setText("80")
    use_optimist(window)
    scene = make_scene(window)
    scene.select_profile('b1')

    labels = threshold_labels(scene)
    p_top, v_top = labels["p 20"], labels["v 0"]
    assert p_top.sceneBoundingRect().center().y() \
        != v_top.sceneBoundingRect().center().y()
    p_bottom, v_bottom = labels["p 180"], labels["v 200"]
    # Piled up in order, the farthest value at the axis end
    assert label_centre_y(v_top) < label_centre_y(p_top)
    assert label_centre_y(v_bottom) > label_centre_y(p_bottom)
    assert label_centre_y(v_top) == pytest.approx(scene.ymax)
    assert label_centre_y(v_bottom) == pytest.approx(scene.ymin)
    for a in labels.values():
        for b in labels.values():
            if a is not b:
                assert not a.sceneBoundingRect().intersects(
                    b.sceneBoundingRect())


def test_dragging_an_end_beyond_the_axis_brings_it_back(make_window):
    window = make_window("ticino")
    scene = make_scene(window)
    scene.select_profile('b1')

    handle = drag_threshold(scene, 'v', 1, 145)

    assert window.vpt['b'].performances['PRICE'] == 45
    assert handle.pos().y() == pytest.approx(price_y(scene, 145))
    assert "beyond" not in handle.toolTip()
    labels = set(threshold_labels(scene))
    assert "v 145" in labels
    # Only the worse side with the pessimistic procedure
    assert "v 55" not in labels


@pytest.mark.parametrize("tid, tab", [
    ('q', 'tab_indiff'),
    ('p', 'tab_pref'),
])
def test_dragging_a_threshold_shows_and_highlights_its_cell(
        make_window, tid, tab):
    from qgis_etri.table import HIGHLIGHT_COLOR

    window = make_window("ticino")
    window.tab_thresholds.setCurrentWidget(window.tab_veto)
    scene = make_scene(window)
    scene.select_profile('b1')
    col = [c.id for c in window.criteria].index('PRICE')
    table = {'q': window.table_indiff, 'p': window.table_pref}[tid]

    handle = scene.threshold_handles[(tid, 'PRICE', 1)]
    scene.threshold_handle_pressed(handle)
    assert window.tab_parameters.currentWidget() is window.tab_plot
    assert window.tab_thresholds.currentWidget() is getattr(window, tab)
    drag_threshold(scene, tid, 1, 112)

    item = table.item(0, col)
    assert table.currentItem() is item
    assert item.background().color() == HIGHLIGHT_COLOR

    # Another cell: the previous one is not highlighted any more
    handle = scene.threshold_handles[(tid, 'TRANSPORT', 1)]
    handle.drag_to(QPointF(handle.pos().x(), handle.pos().y() + 20))
    other = table.item(0, [c.id for c in window.criteria]
                       .index('TRANSPORT'))
    assert table.currentItem() is other
    assert other.background().color() == HIGHLIGHT_COLOR
    assert item.background().color() != HIGHLIGHT_COLOR


@pytest.mark.parametrize("selected", [None, 'b1', 'b2'])
def test_value_labels_do_not_overlap(make_window, selected):
    from qgis.PyQt.QtWidgets import QGraphicsTextItem

    window = make_window("ticino")
    scene = make_scene(window)
    scene.select_profile(selected)

    labels = [item for item in scene.items()
              if isinstance(item, QGraphicsTextItem)
              and item not in scene.axis_text_items.values()]
    # The profile values are labelled
    texts = {label.toPlainText() for label in labels}
    assert {"100", "50", "1000", "500"} <= texts
    for i, a in enumerate(labels):
        for b in labels[i + 1:]:
            assert not a.sceneBoundingRect().intersects(
                b.sceneBoundingRect()), \
                (a.toPlainText(), b.toPlainText())
