import math
from itertools import combinations
from qgis.PyQt import QtCore
from qgis.PyQt.QtCore import QPointF, Qt
from qgis.PyQt.QtGui import (QBrush, QColor, QFont, QPainterPathStroker,
                             QPen, QPolygonF, QTransform)
from qgis.PyQt.QtWidgets import (QGraphicsEllipseItem, QGraphicsLineItem,
                                 QGraphicsPathItem, QGraphicsPolygonItem,
                                 QGraphicsRectItem, QGraphicsScene,
                                 QGraphicsTextItem, QGraphicsView)

HANDLE_RADIUS = 4
# Distance between an axis and the labels of its values
LABEL_OFFSET = 7
# Width of the clickable area around a profile line
PROFILE_LINE_PICK_WIDTH = 8
THRESHOLD_TICK = 5

THRESHOLD_NAMES = {
    'q': "Indifference",
    'p': "Preference",
    'v': "Veto",
}
# Thresholds from the smallest to the largest
THRESHOLD_ORDER = ['q', 'p', 'v']

THRESHOLD_COLORS = {
    'q': QColor(45, 65, 150),
    'p': QColor(70, 110, 170),
    'v': QColor(120, 50, 120),
}

PROFILE_COLOR = QColor(170, 40, 40)
PROFILE_BORDER_COLOR = QColor(110, 20, 20)
# Border of the points of the selected profile
SELECTED_COLOR = QColor(45, 65, 150)


class _MyGraphicsview(QGraphicsView):

    def __init__(self, parent=None):
        super().__init__(parent)

    def resizeEvent(self, event):
        scene = self.scene()
        if scene is None:
            return

        scene.update(self.size())
        self.resetCachedContent()


class _DraggableHandle:
    """Item which can be dragged with the mouse, the scene deciding of
    the position it can take.

    Qt movable items aren't used: they need itemChange() to constrain
    the position, and overriding it crashes PyQt5 when the item is
    removed from the scene, because PyQt5 can't convert the scene
    change value."""

    draggable = True

    def mousePressEvent(self, event):
        # Accepted to receive the mouse moves
        event.accept()
        self.__offset = self.pos() - event.scenePos()
        self.pressed()

    def mouseMoveEvent(self, event):
        if self.draggable:
            self.drag_to(event.scenePos() + self.__offset)

    def mouseReleaseEvent(self, event):
        self.scene().drag_finished.emit()

    def drag_to(self, pos):
        """Move the handle as close to pos as the scene allows it"""
        self.setPos(self.moved(pos))

    def pressed(self):
        pass

    def moved(self, pos):
        """Return the position the handle can take when dragged to
        pos"""
        raise NotImplementedError


class _ProfileHandle(_DraggableHandle, QGraphicsEllipseItem):
    """Point of a profile on a criterion axis, which can be dragged
    vertically to change the profile performance on that criterion."""

    def __init__(self, profile, criterion_id, x, y):
        r = HANDLE_RADIUS
        super().__init__(-r, -r, 2 * r, 2 * r)
        self.profile = profile
        self.criterion_id = criterion_id
        self.setPos(x, y)
        self.setBrush(QBrush(PROFILE_COLOR))
        self.setPen(QPen(PROFILE_BORDER_COLOR))
        self.setZValue(2)
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.setToolTip("Click to show the thresholds of %s, drag to "
                        "change its value" % profile)

    def pressed(self):
        scene = self.scene()
        scene.select_profile(self.profile)
        scene.profile_pressed.emit(self.profile, self.criterion_id)

    def moved(self, pos):
        return self.scene().handle_moved(self, pos)


class _ThresholdHandle(_DraggableHandle, QGraphicsRectItem):
    """End of a threshold of the selected profile on a criterion axis,
    which can be dragged to change the threshold. sign is -1 for the
    end below the profile value, +1 for the end above it."""

    def __init__(self, tid, criterion_id, sign):
        w = 2 * THRESHOLD_TICK + 4
        h = 6
        super().__init__(-w / 2, -h / 2, w, h)
        self.tid = tid
        self.criterion_id = criterion_id
        self.sign = sign
        self.setPen(QPen(Qt.PenStyle.NoPen))
        self.setBrush(QBrush(QColor(0, 0, 0, 0)))
        # The largest threshold on top, so that equal thresholds can
        # be separated by dragging the largest one away
        self.setZValue(1.6 + THRESHOLD_ORDER.index(tid) / 10)
        self.setCursor(Qt.CursorShape.SizeVerCursor)

    def key(self):
        return (self.tid, self.criterion_id, self.sign)

    def pressed(self):
        self.scene().threshold_handle_pressed(self)

    def moved(self, pos):
        return self.scene().threshold_handle_moved(self, pos)


class _ValueLabel(QGraphicsTextItem):
    """Value of a profile or of a threshold end, on a light background
    to stay readable over the categories."""

    def __init__(self, text, color, size=6):
        super().__init__(text)
        self.document().setDocumentMargin(1)
        self.setDefaultTextColor(color)
        font = QFont()
        font.setBold(True)
        font.setPointSize(size)
        self.setFont(font)
        self.setZValue(1.5)

    def paint(self, painter, option, widget=None):
        painter.fillRect(self.boundingRect(), QColor(255, 255, 255, 200))
        super().paint(painter, option, widget)


class _ProfileLine(QGraphicsPathItem):
    """Line of a profile, which can be clicked to select it."""

    def __init__(self, profile):
        super().__init__()
        self.profile = profile
        self.setZValue(1)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Click to show the thresholds of %s" % profile)

    def shape(self):
        # Only the line is clickable, not the area it encloses
        stroker = QPainterPathStroker()
        stroker.setWidth(PROFILE_LINE_PICK_WIDTH)
        return stroker.createStroke(self.path())

    def boundingRect(self):
        return super().boundingRect().united(self.shape().boundingRect())

    def mousePressEvent(self, event):
        self.scene().select_profile(self.profile)
        event.accept()


class QGraphicsSceneEtri(QGraphicsScene):

    # Emitted when a profile value is changed by dragging its handle,
    # with the profile id, the criterion id and the new value
    profile_changed = QtCore.pyqtSignal(str, str, object)
    # Emitted when a threshold is changed by dragging one of its ends,
    # with the threshold id ('q', 'p' or 'v'), the id of the row of
    # the threshold table, the criterion id and the new value
    threshold_changed = QtCore.pyqtSignal(str, str, str, object)
    # Emitted when a profile point is pressed, with the profile id and
    # the criterion id
    profile_pressed = QtCore.pyqtSignal(str, str)
    # Emitted when a threshold end is pressed, with the threshold id,
    # the id of the row of the threshold table and the criterion id
    threshold_pressed = QtCore.pyqtSignal(str, str, str)
    # Emitted when a profile point or a threshold end is released
    drag_finished = QtCore.pyqtSignal()

    def __init__(self, model, worst, best, size, criteria_order=None,
                 selected_profile=None, optimist=False, parent=None):
        super(QGraphicsSceneEtri, self).__init__(parent)
        self.model = model
        # The pessimistic procedure only compares the alternatives to
        # the profiles, s(a, b), the thresholds only matter on the worse
        # side of the profiles. The optimistic one also uses s(b, a),
        # with the thresholds on the better side.
        self.optimist = optimist
        if criteria_order:
            self.criteria_order = criteria_order
        else:
            self.criteria_order = list(self.model.criteria.keys())
            self.criteria_order.sort()
        self.worst = worst
        self.best = best

        self.ap_items = {}
        self.handle_items = {}
        self.threshold_items = []
        self.threshold_handles = {}
        self.threshold_labels = {}
        self.selected_profile = selected_profile
        self.__dragged_threshold = None

        self.update(size)

    def update(self, size):
        self.size = size
        self.axis_height = self.size.height() - 60
        self.ymax = -self.axis_height + 25 / 2
        self.ymin = -25 / 2

        self.hspacing = size.width() / len(self.model.criteria)
        if self.hspacing < 100:
            self.hspacing = 100

        self.clear()
        self.__plot_axis()
        self.__plot_profiles()
        self.__plot_thresholds()
        self.__plot_categories()
        self.__higlight_intersections()
        self.__plot_alternatives()
        self.setSceneRect(self.itemsBoundingRect())

    def __create_axis(self, xmin, xmax, ymin, ymax, direction):
        item = QGraphicsPathItem()

        path = item.path()
        path.moveTo(xmin, ymin)
        path.lineTo(xmax, ymax)

        if direction == -1:
            x = xmin
            y = ymin
        else:
            x = xmax
            y = ymax

        path.moveTo(x, y)
        path.lineTo(x - 3, y + direction * 6)
        path.lineTo(x + 3, y + direction * 6)
        path.closeSubpath()

        pen = QPen()
        pen.setWidth(2)
        item.setPen(pen)

        brush = QBrush(QColor("black"))
        item.setBrush(brush)

        item.setPath(path)

        return item

    def __plot_axis(self):
        self.axis_text_items = {}
        self.axis_items = {}

        criteria = [c for c in self.criteria_order
                    if self.model.criteria[c].disabled is False]
        for i, id in enumerate(criteria):
            criterion = self.model.criteria[id]
            x = i * self.hspacing

            axis = self.__create_axis(x, x, 0, -self.axis_height,
                                      criterion.direction)
            axis.setZValue(1)
            self.addItem(axis)
            self.axis_items[id] = axis

            if criterion.name:
                txt = "%s\n(%g)" % (criterion.name, self.model.cv[id].value)
            else:
                txt = "%s (%g)" % (criterion.id, self.model.cv[id].value)

            text = QGraphicsTextItem()
            text.setHtml("<div align=\"center\">%s</div>" % txt)
            text.setTextWidth(text.boundingRect().width())
            font = QFont()
            font.setBold(True)
            text.setFont(font)
            text.setZValue(1)
            text.setPos(x - text.boundingRect().width() / 2, 0)
            self.addItem(text)

            self.axis_text_items[criterion] = text

    def __compute_y(self, ap, id):
        return self.__value_to_y(ap.performances.get(id), id)

    def __in_range(self, value, id):
        best = self.best.performances[id]
        worst = self.worst.performances[id]
        return min(best, worst) <= value <= max(best, worst)

    def __value_to_y(self, value, id, clip=True):
        """Return the position of value on the axis of criterion id,
        clipped to the axis ends unless clip is False. No value is
        drawn at the best one."""
        direction = self.model.criteria[id].direction
        if value is not None:
            p = value * direction
        else:
            p = None

        best = self.best.performances[id] * direction
        worst = self.worst.performances[id] * direction
        if p is None or (clip and p > best):
            p = best
        elif clip and p < worst:
            p = worst

        num = p - worst
        den = best - worst

        if num == 0 or den == 0:
            return self.ymin

        return self.ymin + num / den * (self.ymax - self.ymin)

    def __compute_value(self, y, id):
        """Return the performance on criterion id matching the
        position y on its axis, rounded to 3 significant digits of
        the axis range"""
        direction = self.model.criteria[id].direction
        best = self.best.performances[id] * direction
        worst = self.worst.performances[id] * direction

        p = worst + (y - self.ymin) / (self.ymax - self.ymin) \
            * (best - worst)

        return self.__round(p * direction, id)

    def __round(self, value, id):
        """Round value to 1/1000 of the range of criterion id"""
        best = self.best.performances[id]
        worst = self.worst.performances[id]
        digits = 2 - math.floor(math.log10(abs(best - worst)))
        value = round(value, digits)
        if digits <= 0:
            value = int(value)

        return value

    def __clamp_to_axis(self, y):
        top, bottom = sorted((self.ymax, self.ymin))
        return min(max(y, top), bottom)

    def __is_editable(self, id):
        return self.best.performances[id] != self.worst.performances[id]

    def __neighbours(self, profile, cid):
        """Return the profiles below and above profile which have a
        value on criterion cid, defaulting to worst and best"""
        profiles = self.model.profiles
        i = profiles.index(profile)

        def has_value(ap):
            return ap.performances.get(cid) is not None

        below = [self.model.bpt[p] for p in profiles[:i]]
        below = [ap for ap in below if has_value(ap)]
        above = [self.model.bpt[p] for p in profiles[i + 1:]]
        above = [ap for ap in above if has_value(ap)]

        return (below[-1] if below else self.worst,
                above[0] if above else self.best)

    def handle_moved(self, handle, pos):
        """Called when a profile handle is dragged to pos, update the
        profile and return the position the handle is allowed to
        take: on its axis, between the neighbouring profiles"""
        cid = handle.criterion_id
        if not self.__is_editable(cid):
            return handle.pos()

        below, above = self.__neighbours(handle.profile, cid)
        x = handle.pos().x()
        top, bottom = sorted((self.__compute_y(below, cid),
                              self.__compute_y(above, cid)))
        y = min(max(pos.y(), top), bottom)
        value = self.__compute_value(y, cid)

        # Rounding must not move the profile past its neighbours
        d = self.model.criteria[cid].direction
        value = max(value * d, below.performances[cid] * d) * d
        value = min(value * d, above.performances[cid] * d) * d

        ap = self.model.bpt[handle.profile]
        if ap.performances.get(cid) != value:
            ap.performances[cid] = value
            self.update_profile(handle.profile, handle)
            if handle.profile == self.selected_profile:
                self.update_thresholds()
            self.update_categories()
            self.profile_changed.emit(handle.profile, cid, value)

        # Stick to the line, which is drawn at the rounded value
        return QPointF(x, self.__compute_y(ap, cid))

    def __create_profile(self, ap, print_values=False,
                         color=PROFILE_COLOR, selectable=False):
        if selectable:
            item = _ProfileLine(ap.id)
        else:
            item = QGraphicsPathItem()

        pen = QPen()
        pen.setBrush(color)
        item.setPen(pen)

        text_items = []

        path = item.path()
        criteria = [c for c in self.criteria_order
                    if self.model.criteria[c].disabled is False]
        for i, cid in enumerate(criteria):
            y = self.__compute_y(ap, cid)

            if i == 0:
                x = 0
                path.moveTo(0, y)
            else:
                x += self.hspacing
                path.lineTo(x, y)

            if print_values is True and cid in ap.performances:
                txt = "%g" % ap.performances[cid]
                txtitem = _ValueLabel(txt, QColor("black"), 7)
                txtitem.criterion_id = cid
                # Vertically placed by __layout_axes_labels()
                txtitem.setPos(x + LABEL_OFFSET, y)
                text_items.append(txtitem)

        item.setPath(path)

        return item, text_items

    def __create_handles(self, profile, path):
        handles = {}
        criteria = [c for c in self.criteria_order
                    if self.model.criteria[c].disabled is False]
        for i, cid in enumerate(criteria):
            element = path.elementAt(i)
            handle = _ProfileHandle(profile, cid, element.x, element.y)
            if not self.__is_editable(cid):
                handle.draggable = False
                handle.setCursor(Qt.CursorShape.ArrowCursor)
                handle.setToolTip("Click to show the thresholds of %s"
                                  % profile)
            self.addItem(handle)
            handles[cid] = handle

        return handles

    def __plot_profiles(self):
        self.profiles_items = {}
        self.profiles_text_items = {}
        self.handle_items = {}

        bpt = self.model.bpt
        for profile in self.model.profiles:
            item, text_items = self.__create_profile(bpt[profile], True,
                                                     selectable=True)
            self.addItem(item)
            self.profiles_items[profile] = item
            self.profiles_text_items[profile] = text_items
            for txtitem in text_items:
                self.addItem(txtitem)
            self.handle_items[profile] = \
                self.__create_handles(profile, item.path())

        for profile in [self.worst, self.best]:
            item, text_items = self.__create_profile(profile)
            self.addItem(item)
            self.profiles_items[profile.id] = item
            self.profiles_text_items[profile.id] = text_items
            for txtitem in text_items:
                self.addItem(txtitem)

    def __threshold_table(self, tid):
        return {'q': self.model.indifference,
                'p': self.model.preference,
                'v': self.model.veto}[tid]

    def __threshold_row(self, tid, profile):
        """Return the row of the threshold table tid used for profile,
        or None if there is none"""
        pt = self.__threshold_table(tid)
        if pt is None:
            return None

        if profile in pt:
            return pt[profile]
        elif len(pt) == 1:
            # Same thresholds for all profiles
            return next(pt.itervalues())

        return None

    def __threshold(self, tid, profile, cid):
        """Return the threshold tid of profile on criterion cid, or
        None if there is none"""
        row = self.__threshold_row(tid, profile)
        if row is None:
            return None

        return row.performances.get(cid)

    def __threshold_bounds(self, tid, profile, cid):
        """Return the range allowed for the threshold tid, keeping
        0 <= q <= p <= v"""
        i = THRESHOLD_ORDER.index(tid)
        lower = [self.__threshold(t, profile, cid)
                 for t in THRESHOLD_ORDER[:i]]
        lower = [t for t in lower if t is not None]
        upper = [self.__threshold(t, profile, cid)
                 for t in THRESHOLD_ORDER[i + 1:]]
        upper = [t for t in upper if t is not None]

        return (lower[-1] if lower else 0,
                upper[0] if upper else math.inf)

    def threshold_handle_pressed(self, handle):
        tid, cid, sign = handle.key()
        row = self.__threshold_row(tid, self.selected_profile)
        self.threshold_pressed.emit(tid, row.id, cid)

    def threshold_handle_moved(self, handle, pos):
        """Called when a threshold end is dragged to pos, update the
        threshold and return the position the end is allowed to take"""
        profile = self.selected_profile
        tid, cid, sign = handle.key()
        b = self.model.bpt[profile].performances[cid]

        end = self.__compute_value(self.__clamp_to_axis(pos.y()), cid)
        threshold = self.__round(sign * (end - b), cid)
        lower, upper = self.__threshold_bounds(tid, profile, cid)
        threshold = min(max(threshold, lower), upper)

        row = self.__threshold_row(tid, profile)
        if row.performances.get(cid) != threshold:
            row.performances[cid] = threshold
            self.__dragged_threshold = handle
            self.update_thresholds()
            self.__dragged_threshold = None
            self.threshold_changed.emit(tid, row.id, cid, threshold)

        return QPointF(handle.pos().x(),
                       self.__value_to_y(b + sign * threshold, cid))

    def __create_line(self, x1, y1, x2, y2, pen):
        item = QGraphicsLineItem(x1, y1, x2, y2)
        item.setPen(pen)
        return item

    def __threshold_signs(self, cid):
        """Return the signs of the threshold ends to show on the axis
        of cid, -1 below the profile value and 1 above it: the end on
        the worse side, and the one on the better side with the
        optimistic procedure"""
        worse = -self.model.criteria[cid].direction
        if self.optimist:
            return (worse, -worse)
        return (worse,)

    def __threshold_ends(self, value, threshold, cid):
        """Return the lowest and highest values of the threshold
        shown around value on the axis of cid"""
        ends = [value + sign * threshold
                for sign in self.__threshold_signs(cid)]
        if len(ends) == 1:
            ends.append(value)
        return min(ends), max(ends)

    def __create_threshold(self, tid, x, value, threshold, cid):
        """Return the lines showing the threshold tid of a profile
        having value on the axis of criterion cid at x, clipped to the
        axis"""
        ends = self.__threshold_ends(value, threshold, cid)
        y1, y2 = [self.__value_to_y(v, cid) for v in ends]

        if tid == 'q':
            color = QColor(THRESHOLD_COLORS[tid])
            color.setAlpha(160)
            pen = QPen(color, 6)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        elif tid == 'p':
            pen = QPen(THRESHOLD_COLORS[tid], 2)
        else:
            pen = QPen(THRESHOLD_COLORS[tid], 1, Qt.PenStyle.DotLine)

        return [self.__create_line(x, y1, x, y2, pen)]

    def __clip_direction(self, value, cid):
        """Return -1 if value is beyond the top of the axis of cid, 1 if
        it is beyond the bottom, 0 if it is on the axis"""
        if self.__in_range(value, cid):
            return 0

        y = self.__value_to_y(value, cid)
        top, bottom = sorted((self.ymax, self.ymin))
        return -1 if y == top else 1

    def __create_threshold_marker(self, tid, x, y, clipped):
        """Return the items marking an end of the threshold tid at
        (x, y), or a triangle pointing outwards if the end is beyond
        the axis"""
        color = THRESHOLD_COLORS[tid]
        r = THRESHOLD_TICK - 1
        if clipped:
            # Beside the axis, not to be mistaken for its arrow
            xt = x - THRESHOLD_TICK - r
            item = QGraphicsPolygonItem(QPolygonF([
                QPointF(xt, y + clipped * 2 * r),
                QPointF(xt - r, y),
                QPointF(xt + r, y)]))
            item.setPen(QPen(color))
            item.setBrush(QBrush(color))
            return [item]

        pen = QPen(color, 2)
        if tid == 'q':
            return []
        elif tid == 'p':
            return [self.__create_line(x - THRESHOLD_TICK, y,
                                       x + THRESHOLD_TICK, y, pen)]

        return [self.__create_line(x - r, y - r, x + r, y + r, pen),
                self.__create_line(x - r, y + r, x + r, y - r, pen)]

    def __layout_labels(self, labels):
        """Place the labels (label, y) on the right of an axis, as
        close as possible to y without overlapping and without going
        past the axis ends. y is the position of the label value on an
        axis without ends, so that the labels of the values beyond an
        end are piled up in order."""
        if not labels:
            return

        labels = sorted(labels, key=lambda label: label[1])
        hs = [label.boundingRect().height() for label, _ in labels]
        top, bottom = sorted((self.ymax, self.ymin))
        ys = [min(max(y, top), bottom) for label, y in labels]
        # Push down the labels overlapping the one above, then push up
        # the ones going past the bottom of the axis
        for i in range(1, len(ys)):
            ys[i] = max(ys[i], ys[i - 1] + (hs[i - 1] + hs[i]) / 2)
        ys[-1] = min(ys[-1], bottom)
        for i in range(len(ys) - 2, -1, -1):
            ys[i] = min(ys[i], ys[i + 1] - (hs[i] + hs[i + 1]) / 2)

        for (label, _), y, h in zip(labels, ys, hs):
            label.setPos(label.pos().x(), y - h / 2)

    def __layout_axes_labels(self):
        """Place the labels of the profiles values and of the threshold
        ends of each axis so that they don't overlap"""
        threshold_labels = self.threshold_labels
        for cid in self.criteria_order:
            labels = list(threshold_labels.get(cid, []))
            for profile in self.model.profiles:
                for label in self.profiles_text_items.get(profile, []):
                    if label.criterion_id != cid:
                        continue
                    value = self.model.bpt[profile].performances.get(cid)
                    labels.append((label,
                                   self.__value_to_y(value, cid, clip=False)))
            self.__layout_labels(labels)

    def __plot_thresholds(self):
        self.threshold_items = []
        self.threshold_handles = {}
        self.threshold_labels = {}

        profile = self.selected_profile
        if profile not in self.model.profiles:
            self.selected_profile = None
            self.__highlight_selection()
            self.__layout_axes_labels()
            return

        ap = self.model.bpt[profile]
        for cid, handle in self.handle_items[profile].items():
            value = ap.performances.get(cid)
            if value is None:
                continue

            x = handle.pos().x()
            labels = []
            for tid in THRESHOLD_ORDER:
                threshold = self.__threshold(tid, profile, cid)
                if threshold is None:
                    continue

                signs = self.__threshold_signs(cid)
                tooltip = "%s threshold: %s%g (%g to %g)" \
                    % ((THRESHOLD_NAMES[tid],
                        "\u00b1" if len(signs) > 1 else "", threshold)
                       + self.__threshold_ends(value, threshold, cid))
                for item in self.__create_threshold(tid, x, value,
                                                    threshold, cid):
                    self.__add_threshold_item(item, tooltip)

                for sign in signs:
                    labels.append(self.__plot_threshold_end(
                        tid, cid, sign, x, value, threshold))

            self.threshold_labels[cid] = labels

        self.__highlight_selection()
        self.__layout_axes_labels()

    def __add_threshold_item(self, item, tooltip):
        item.setToolTip(tooltip)
        item.setZValue(1.5)
        self.addItem(item)
        self.threshold_items.append(item)

    def __plot_threshold_end(self, tid, cid, sign, x, value, threshold):
        """Plot an end of the threshold tid and return its label with
        the position it should be centred on"""
        end = value + sign * threshold
        y = self.__value_to_y(end, cid)
        clipped = self.__clip_direction(end, cid)

        tooltip = "%s threshold: %g (%g)" \
            % (THRESHOLD_NAMES[tid], threshold, end)
        if clipped:
            tooltip += ", beyond the %s of the axis" \
                % ("top" if clipped < 0 else "bottom")

        for item in self.__create_threshold_marker(tid, x, y, clipped):
            self.__add_threshold_item(item, tooltip)
        label = _ValueLabel("%s %g" % (tid, end), THRESHOLD_COLORS[tid])
        label.setPos(x + LABEL_OFFSET, 0)
        self.__add_threshold_item(label, tooltip)

        tooltip += ", drag to change it"

        key = (tid, cid, sign)
        dragged = self.__dragged_threshold
        if dragged is not None and dragged.key() == key:
            # Being dragged, it is already in the scene
            handle = dragged
        else:
            handle = _ThresholdHandle(tid, cid, sign)
            handle.setPos(x, y)
            self.addItem(handle)
        handle.setToolTip(tooltip)
        self.threshold_handles[key] = handle

        return label, self.__value_to_y(end, cid, clip=False)

    def __highlight_selection(self):
        for profile, handles in self.handle_items.items():
            selected = profile == self.selected_profile
            if selected:
                pen = QPen(SELECTED_COLOR, 2)
            else:
                pen = QPen(PROFILE_BORDER_COLOR)
            for handle in handles.values():
                handle.setPen(pen)

            line = self.profiles_items[profile]
            pen = line.pen()
            pen.setWidth(2 if selected else 1)
            line.setPen(pen)

    def update_thresholds(self):
        for item in self.threshold_items:
            self.removeItem(item)
        for handle in self.threshold_handles.values():
            if handle is not self.__dragged_threshold:
                self.removeItem(handle)
        self.__plot_thresholds()

    def select_profile(self, profile):
        """Show the thresholds of profile, or of no profile if None"""
        if profile == self.selected_profile:
            return

        self.selected_profile = profile
        self.update_thresholds()

    def mousePressEvent(self, event):
        item = self.itemAt(event.scenePos(), QTransform())
        keep = (_ProfileHandle, _ProfileLine, _ThresholdHandle)
        if not isinstance(item, keep) and item not in self.threshold_items:
            self.select_profile(None)

        super().mousePressEvent(event)

    def __get_category_color(self, i):
        n = len(self.model.categories)
        g = int(255 - 220 * (n - i) / n)
        return QColor(0, g, 0)

    def __create_category(self, i, path_below, path_above):
        item = QGraphicsPathItem()

        path = item.path()
        path.addPath(path_above)
        path.connectPath(path_below.toReversed())
        path.closeSubpath()

        color = self.__get_category_color(i)
        item.setBrush(color)

        item.setPath(path)

        return item

    def __plot_categories(self):
        self.category_items = {}
        for i, category in enumerate(self.model.categories):
            if i == 0:
                lower = self.profiles_items['worst']
            else:
                lower = self.profiles_items[self.model.profiles[i - 1]]
            if i == len(self.model.profiles):
                upper = self.profiles_items['best']
            else:
                upper = self.profiles_items[self.model.profiles[i]]

            item = self.__create_category(i, lower.path(), upper.path())
            self.addItem(item)

            self.category_items[category] = item

    def __clear_intersections(self):
        for item in self.intersection_items:
            self.removeItem(item)
        self.intersection_items = []

    def __higlight_intersections(self):
        self.intersection_items = []
        combis = list(combinations(self.category_items.values(), r=2))
        for combi in combis:
            a = combi[0].path()
            b = combi[1].path()
            c = a.intersected(b)

            item = QGraphicsPathItem(c)
            brush = QBrush(QColor("yellow"))
            item.setBrush(brush)
            self.addItem(item)

            self.intersection_items.append(item)

    def update_intersections(self):
        self.__clear_intersections()
        self.__higlight_intersections()

    def __plot_alternatives(self):
        for ap, item in self.ap_items.items():
            item, text_items = self.__create_profile(ap)
            self.addItem(item)

    def __update_category(self, i, cat, ap_below, ap_above):
        item = self.category_items[cat]
        path = item.path()

        criteria = [c for c in self.criteria_order
                    if self.model.criteria[c].disabled is False]
        for i, cid in enumerate(criteria):
            y_above = self.__compute_y(ap_above, cid)
            y_below = self.__compute_y(ap_below, cid)

            i2 = 2 * len(criteria) - 1 - i
            if i == 0:
                x = 0
            else:
                x += self.hspacing

            path.setElementPositionAt(i, x, y_above)
            path.setElementPositionAt(i2, x, y_below)

        item.setPath(path)

    def update_categories(self):
        ncat = len(self.model.categories)
        for i, cat in enumerate(self.model.categories):
            if i == 0:
                ap_below = self.worst
            else:
                ap_below = self.model.bpt[self.model.profiles[i - 1]]

            if i == ncat - 1:
                ap_above = self.best
            else:
                ap_above = self.model.bpt[self.model.profiles[i]]

            self.__update_category(i, cat, ap_below, ap_above)

        self.update_intersections()

    def update_profile(self, profile, dragged_handle=None):
        item = self.profiles_items[profile]
        handles = self.handle_items.get(profile, {})
        text_items = self.profiles_text_items[profile]
        if profile == 'worst':
            ap = self.worst
        elif profile == 'best':
            ap = self.best
        else:
            ap = self.model.bpt[profile]

        path = item.path()

        criteria = [c for c in self.criteria_order
                    if self.model.criteria[c].disabled is False]
        for i, cid in enumerate(criteria):
            y = self.__compute_y(ap, cid)

            if i == 0:
                x = 0
            else:
                x += self.hspacing

            path.setElementPositionAt(i, x, y)

            handle = handles.get(cid)
            if handle is not None and handle is not dragged_handle:
                handle.setPos(x, y)

            if len(text_items) > 0:
                txtitem = text_items[i]
                txtitem.setPlainText("%g" % ap.performances[cid])

        item.setPath(path)
        self.__layout_axes_labels()

    def update_profiles(self):
        for profile in self.profiles_items.keys():
            self.update_profile(profile)

    def plot_alternative_performances(self, ap):
        item, text_items = self.__create_profile(ap)
        self.addItem(item)

        self.ap_items[ap] = item
