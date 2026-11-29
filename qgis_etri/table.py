from qgis.PyQt import QtCore
from qgis.PyQt.QtGui import QBrush, QColor, QRegularExpressionValidator
from qgis.PyQt.QtWidgets import (QCheckBox, QComboBox, QItemDelegate,
                                 QLineEdit, QMessageBox, QTableWidget,
                                 QTableWidgetItem)
from qgis_etri.mcda.types import Criterion

COMBO_INDEX_MAX = 0
COMBO_INDEX_MIN = 1
COL_NAME = 0
COL_DIRECTION = 1
COL_WEIGHT = 2
COL_EXPORT = 3

HIGHLIGHT_COLOR = QColor(255, 230, 100)


def _parse_number(text):
    """Parse a number typed in a table cell, as an int when possible.

    Raises ValueError if text is not a number."""
    try:
        return int(text)
    except ValueError:
        return float(text)


class float_delegate(QItemDelegate):

    def __init__(self, parent=None, columns=None):
        super(float_delegate, self).__init__(parent)
        self.columns = columns

    def createEditor(self, parent, option, index):
        if self.columns is None or index.column() in self.columns:
            line = QLineEdit(parent)
            expr = QtCore.QRegularExpression(r"[0-9]*\.?[0-9]*")
            line.setValidator(QRegularExpressionValidator(expr, self))
            return line
        else:
            QItemDelegate.createEditor(self, parent, option, index)


class qt_criteria_table(QTableWidget):

    criterion_direction_changed = QtCore.pyqtSignal(Criterion)
    criterion_state_changed = QtCore.pyqtSignal(Criterion)

    def __init__(self, parent=None):
        super(qt_criteria_table, self).__init__(parent)

        self.row_crit = {}
        self.export_enabled = True
        self.export_active = False

        self.setColumnCount(4)
        self.setShowGrid(False)
        self.setDragEnabled(False)
        self.__add_headers()
        self.verticalHeader().setVisible(False)
        self.verticalHeader().setSortIndicatorShown(False)
        self.horizontalHeader().setHighlightSections(False)

        self.cellChanged.connect(self.__cell_changed)
        self.setItemDelegate(float_delegate(self, [COL_WEIGHT]))

    def __cell_changed(self, row, col):
        if col != COL_WEIGHT or row not in self.row_crit:
            return

        c, cv = self.row_crit[row]
        item = self.item(row, col)
        if item is None:
            return

        value = item.text()
        if value == '':
            # The weight cell of a disabled criterion is emptied, keep
            # its weight. For an active criterion, an empty cell means 0.
            if not c.disabled:
                cv.value = 0
            return

        try:
            cv.value = _parse_number(value)
        except ValueError:
            QMessageBox.warning(self,
                                "Criterion [%s] %s"
                                % (c.id, c.name),
                                "Invalid weight value")
            # Emits cellChanged again, which sets the weight to 0
            item.setText("0")

    def reset_table(self):
        self.clearContents()
        self.setRowCount(0)
        self.row_crit = {}

    def __add_headers(self):
        item = QTableWidgetItem()
        item.setText("Criterion")
        item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignLeft)
        self.setHorizontalHeaderItem(COL_NAME, item)

        item = QTableWidgetItem()
        item.setText("Direction")
        item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignLeft)
        self.setHorizontalHeaderItem(COL_DIRECTION, item)

        item = QTableWidgetItem()
        item.setText("Weight")
        item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        self.setHorizontalHeaderItem(COL_WEIGHT, item)

        self.setColumnWidth(COL_WEIGHT, 50)

        item = QTableWidgetItem()
        item.setText("Export")
        item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight)
        self.setHorizontalHeaderItem(COL_EXPORT, item)

        self.setColumnWidth(COL_EXPORT, 50)

    def __on_criterion_direction_changed(self, row):
        c, cv = self.row_crit[row]
        item = self.cellWidget(row, 1)
        if item.currentIndex() == 0:
            c.direction = 1
        else:
            c.direction = -1
        self.criterion_direction_changed.emit(c)

    def __on_criterion_state_changed(self, row):
        c, cv = self.row_crit[row]
        item = self.cellWidget(row, COL_NAME)
        combo_dir = self.cellWidget(row, COL_DIRECTION)
        item_cv = self.item(row, COL_WEIGHT)
        if item.isChecked() is True:
            c.disabled = False
            item_cv.setText("0")
            combo_dir.setDisabled(False)
            item_cv.setFlags(item_cv.flags()
                             | QtCore.Qt.ItemFlag.ItemIsEnabled)
        else:
            c.disabled = True
            item_cv.setText("")
            combo_dir.setDisabled(True)
            item_cv.setFlags(item_cv.flags()
                             & ~QtCore.Qt.ItemFlag.ItemIsEnabled)
        if self.export_active:
            self.cellWidget(row, COL_EXPORT).setChecked(item.isChecked())
        self.criterion_state_changed.emit(c)

    def __add_combo_signal(self, combo, row):
        combo.currentIndexChanged.connect(
            lambda _index, row=row: self.__on_criterion_direction_changed(row))

    def __add_cbox_signal(self, cbox, row):
        cbox.stateChanged.connect(
            lambda _state, row=row: self.__on_criterion_state_changed(row))

    def add_criterion(self, c, cv):
        row = self.rowCount()
        self.insertRow(row)

        self.row_crit[row] = (c, cv)

        # Add first cell with name and checkbox
        item = QTableWidgetItem()
        item.setFlags(QtCore.Qt.ItemFlag.ItemIsAutoTristate)
        self.setItem(row, COL_NAME, item)

        cbox = QCheckBox(self)
        if c.disabled is not True:
            cbox.setCheckState(QtCore.Qt.CheckState.Checked)
        if c.name:
            cbox.setText(c.name)
        else:
            cbox.setText(c.id)
        self.__add_cbox_signal(cbox, row)
        self.setCellWidget(row, COL_NAME, cbox)

        # Add direction cell
        item = QTableWidgetItem()
        item.setFlags(QtCore.Qt.ItemFlag.ItemIsAutoTristate)
        self.setItem(row, COL_DIRECTION, item)
        combo = QComboBox(self)
        combo.addItem("Max")
        combo.addItem("Min")
        if c.direction == -1:
            combo.setCurrentIndex(1)
        if c.disabled is True:
            combo.setDisabled(True)
        self.__add_combo_signal(combo, row)
        self.setCellWidget(row, COL_DIRECTION, combo)

        # Add weight column
        item = QTableWidgetItem()
        item.setTextAlignment(QtCore.Qt.AlignmentFlag.AlignRight
                              | QtCore.Qt.AlignmentFlag.AlignVCenter)
        if c.disabled is True:
            item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEnabled)
        else:
            item.setText(str(cv.value))
        self.setItem(row, COL_WEIGHT, item)

        # Add export check box
        item = QTableWidgetItem()
        # item.setFlags(QtCore.Qt.ItemFlag.ItemIsAutoTristate)
        self.setItem(row, COL_EXPORT, item)

        cbox = QCheckBox(self)
        # item.setFlags(QtCore.Qt.ItemFlag.ItemIsAutoTristate)
        # cbox.setTristate(False)
        if self.export_active is False or c.disabled is not True:
            cbox.setCheckState(QtCore.Qt.CheckState.Checked)
        cbox.setLayoutDirection(QtCore.Qt.LayoutDirection.RightToLeft)
        cbox.setEnabled(self.export_enabled and not self.export_active)
        self.setCellWidget(row, COL_EXPORT, cbox)

    def add_criteria(self, cs, cvs):
        for c in cs:
            cv = cvs[c.id]
            self.add_criterion(c, cv)

    def get_export_fields(self):
        return [self.row_crit[r][0].id
                for r in range(self.rowCount())
                if self.cellWidget(r, COL_EXPORT).isChecked()]

    def set_export_fields(self, fields):
        for r in range(self.rowCount()):
            checked = self.row_crit[r][0].id in fields
            self.cellWidget(r, COL_EXPORT).setChecked(checked)

    def __update_export_fields_state(self):
        enable = self.export_enabled and not self.export_active
        for r in range(self.rowCount()):
            self.cellWidget(r, COL_EXPORT).setEnabled(enable)

    def enable_export_fields(self, enable=True):
        self.export_enabled = enable
        self.__update_export_fields_state()

    def set_export_active_criteria(self, active=True):
        """When active, the fields to export follow the active criteria
        and can't be selected manually."""
        self.export_active = active
        if active:
            for r in range(self.rowCount()):
                checked = self.cellWidget(r, COL_NAME).isChecked()
                self.cellWidget(r, COL_EXPORT).setChecked(checked)
        self.__update_export_fields_state()

    def set_all_criteria(self, checked=False):
        for r in range(self.rowCount()):
            self.cellWidget(r, COL_NAME).setChecked(checked)


class profiles_table(QTableWidget):

    def __init__(self, parent=None, criteria=None, profiles=None):
        super(profiles_table, self).__init__(parent)
        self.parent = parent
        self.col_crit = {}

        self.setItemDelegate(float_delegate(self))

        if criteria is not None:
            for criterion in criteria:
                self.add_criterion(criterion)

        if profiles is not None:
            for profile in profiles:
                self.add(profile)

    def reset_table(self):
        self.clear()
        self.setRowCount(0)
        self.setColumnCount(0)

    def add_criteria(self, criteria):
        for criterion in criteria:
            self.add_criterion(criterion)

    def add_criterion(self, criterion):
        col = self.columnCount()
        self.insertColumn(col)
        item = QTableWidgetItem()
        self.setHorizontalHeaderItem(col, item)
        if criterion.name:
            self.horizontalHeaderItem(col).setText(criterion.name)
        else:
            self.horizontalHeaderItem(col).setText(criterion.id)
        if criterion.disabled:
            self.setColumnHidden(col, True)
        self.col_crit[col] = criterion

    def add(self, profile):
        row = self.rowCount()
        self.insertRow(row)
        for col, crit in self.col_crit.items():
            item = QTableWidgetItem()
            if crit in profile.performances:
                item.setText(str(profile.performances[crit]))
            self.setItem(row, col, item)

    def __get_criterion_col(self, criterion):
        crit_col = dict([[v, k] for k, v in self.col_crit.items()])
        return crit_col[criterion]

    def disable_criterion(self, criterion):
        self.setColumnHidden(self.__get_criterion_col(criterion),
                             criterion.disabled)


class threshold_table(profiles_table):
    pass


class qt_performance_table(QTableWidget):

    def __init__(self, parent=None, criteria=None, alternatives=None, pt=None):
        super(qt_performance_table, self).__init__(parent)
        self.parent = parent
        self.col_crit = {}
        self.row_alt = []
        self.row_altp = []
        self.allownovalue = True
        # (alternative id, criterion id) of the highlighted cell
        self.highlighted = None

        self.setItemDelegate(float_delegate(self))

        if criteria is not None:
            self.add_criteria(criteria)

        if alternatives is not None and pt is not None:
            self.add_pt(alternatives, pt)

        self.cellChanged.connect(self.__cell_changed)

    def reset_table(self):
        self.clear()
        self.setRowCount(0)
        self.setColumnCount(0)
        self.col_crit = {}
        self.row_alt = []
        self.row_altp = []
        self.highlighted = None

    def add_criteria(self, criteria):
        for crit in criteria:
            self.add_criterion(crit)

    def add_criterion(self, criterion):
        col = self.columnCount()
        self.insertColumn(col)
        item = QTableWidgetItem()
        self.setHorizontalHeaderItem(col, item)
        if criterion.name:
            self.horizontalHeaderItem(col).setText(criterion.name)
        else:
            self.horizontalHeaderItem(col).setText(criterion.id)
        if criterion.disabled is True:
            self.setColumnHidden(col, True)
        self.col_crit[col] = criterion

    def add_assignments(self, assignments, category_colors=None,
                        top=False):
        if top is True:
            col = 0
        else:
            col = self.columnCount()
        self.insertColumn(col)
        item = QTableWidgetItem()
        self.setHorizontalHeaderItem(col, item)
        self.horizontalHeaderItem(col).setText('Category')
        for aa in assignments:
            item = QTableWidgetItem()
            item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
            item.setText(str(aa.category_id))
            row = self.__get_alternative_row_by_id(aa.id)
            if category_colors is not None:
                item.setBackground(category_colors[aa.category_id])
            self.setItem(row, col, item)

    def __get_alternative_row_by_id(self, alternative_id):
        for i, alt in enumerate(self.row_alt):
            if alt.id == alternative_id:
                return i

        return None

    def __get_criterion_col(self, criterion):
        crit_col = dict([[v, k] for k, v in self.col_crit.items()])
        return crit_col[criterion]

    def disable_criterion(self, criterion):
        self.setColumnHidden(self.__get_criterion_col(criterion),
                             criterion.disabled)

    def add_pt(self, alternatives, pt, editable=True):
        for alternative in alternatives:
            self.add(alternative, pt[alternative.id], editable)

    def add(self, alternative, alt_perfs, editable=True):
        row = self.rowCount()
        self.insertRow(row)

        item = QTableWidgetItem()
        self.setVerticalHeaderItem(row, item)
        if alternative.name:
            self.verticalHeaderItem(row).setText(alternative.name)
        else:
            self.verticalHeaderItem(row).setText(alternative.id)
        self.row_alt.append(alternative)

        performances = alt_perfs.performances
        for col, crit in self.col_crit.items():
            item = QTableWidgetItem()
            if crit.id in performances and \
               performances[crit.id] is not None:
                item.setText(str(performances[crit.id]))
            if editable is False:
                item.setFlags(item.flags()
                              & ~QtCore.Qt.ItemFlag.ItemIsEditable)
            self.setItem(row, col, item)
        self.row_altp.append(alt_perfs)

    def __get_item(self, alternative_id, criterion_id):
        """Return the item of the cell of alternative_id on
        criterion_id, created if empty, or None if there is no such
        cell"""
        row = self.__get_alternative_row_by_id(alternative_id)
        if row is None:
            return None

        for col, crit in self.col_crit.items():
            if crit.id == criterion_id:
                break
        else:
            return None

        item = self.item(row, col)
        if item is None:
            item = QTableWidgetItem()
            self.setItem(row, col, item)

        return item

    def set_performance(self, alternative_id, criterion_id, value):
        item = self.__get_item(alternative_id, criterion_id)
        if item is not None:
            item.setText(str(value))

    def highlight(self, alternative_id, criterion_id):
        """Highlight the cell of alternative_id on criterion_id, select
        it and scroll to it"""
        if self.highlighted == (alternative_id, criterion_id):
            return

        self.clear_highlight()
        item = self.__get_item(alternative_id, criterion_id)
        if item is None:
            return

        item.setBackground(QBrush(HIGHLIGHT_COLOR))
        self.highlighted = (alternative_id, criterion_id)
        self.setCurrentItem(item)
        self.scrollToItem(item)

    def clear_highlight(self):
        """Remove the highlight color, the cell stays selected"""
        if self.highlighted is None:
            return

        item = self.__get_item(*self.highlighted)
        self.highlighted = None
        if item is not None:
            item.setBackground(QBrush())

    def remove_all(self):
        self.highlighted = None
        for i in range(len(self.row_alt)):
            self.removeRow(0)
            self.row_alt.pop(0)
            self.row_altp.pop(0)

    def remove(self, alternative_id):
        row = self.__get_alternative_row_by_id(alternative_id)
        self.removeRow(row)
        self.row_alt.pop(row)
        self.row_altp.pop(row)

    def __cell_changed(self, row, col):
        if (col in self.col_crit) is False or \
                row >= len(self.row_altp) or row < 0:
            return

        alt = self.row_alt[row]
        altp = self.row_altp[row]
        crit = self.col_crit[col]

        item = self.item(row, col)
        if item is None:
            return

        value = item.text()
        if value == '' and self.allownovalue:
            altp.performances[crit.id] = None
            return

        try:
            altp.performances[crit.id] = _parse_number(value)
        except ValueError:
            QMessageBox.warning(self,
                                "Alternative [%s] %s"
                                % (alt.id, alt.name),
                                "Invalid evaluation")


class qt_threshold_table(QTableWidget):

    def __init__(self, parent=None, criteria=None):
        super(qt_threshold_table, self).__init__(parent)
        self.parent = parent
        self.col_crit = {}
        self.row_threshid = {}

        self.setItemDelegate(float_delegate(self))

        if criteria is not None:
            self.add_criteria(criteria)

        self.cellChanged.connect(self.__cell_changed)

    def reset_table(self):
        self.clear()
        self.setRowCount(0)
        self.setColumnCount(0)

    def add_criteria(self, criteria):
        for crit in criteria:
            self.add_criterion(crit)

    def add_criterion(self, criterion):
        col = self.columnCount()
        self.insertColumn(col)
        item = QTableWidgetItem()
        self.setHorizontalHeaderItem(col, item)
        if criterion.name:
            self.horizontalHeaderItem(col).setText(criterion.name)
        else:
            self.horizontalHeaderItem(col).setText(criterion.id)
        if criterion.disabled:
            self.setColumnHidden(col, True)
        self.col_crit[col] = criterion

    def __get_criterion_col(self, criterion):
        crit_col = dict([[v, k] for k, v in self.col_crit.items()])
        return crit_col[criterion]

    def disable_criterion(self, criterion):
        self.setColumnHidden(self.__get_criterion_col(criterion),
                             criterion.disabled)

    def add_threshold(self, threshold_id, threshold_name):
        row = self.rowCount()
        self.insertRow(row)

        item = QTableWidgetItem()
        self.setVerticalHeaderItem(row, item)
        if threshold_name:
            self.verticalHeaderItem(row).setText(threshold_name)
        else:
            self.verticalHeaderItem(row).setText(threshold_id)
        self.row_threshid[row] = threshold_id

        for col, crit in self.col_crit.items():
            item = QTableWidgetItem()
            if crit.thresholds.has_threshold(threshold_id):
                t = crit.thresholds[threshold_id]
                # FIXME: handle other types
                if t.values.value is not None:
                    item.setText(str(t.values.value))

            self.setItem(row, col, item)

    def __cell_changed(self, row, col):
        if (col in self.col_crit) is False or \
                (row in self.row_threshid) is False:
            return

        crit = self.col_crit[col]
        thresholds = crit.thresholds
        threshold_id = self.row_threshid[row]

        if thresholds.has_threshold(threshold_id) is False:
            return

        threshold = thresholds[threshold_id]

        item = self.item(row, col)
        if item is None:
            return

        # FIXME: Handle other types than constant
        try:
            value = item.text()
            if value == '':
                threshold.values.value = None
            else:
                threshold.values.value = _parse_number(value)
        except ValueError:
            QMessageBox.warning(self,
                                "Criterion [%s] %s"
                                % (crit.id, crit.name),
                                "Invalid threshold value")
