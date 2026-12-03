"""VibePet Studio: visual settings window for Skins, Monologues/Phrases, Behavior, and Plugins."""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .. import paths

if TYPE_CHECKING:
    from ..app import VibePetApp

SCALES = [0.5, 0.75, 1.0, 1.25]


class StudioDialog(QDialog):
    """Tabbed settings and customization studio for VibePet."""

    def __init__(self, companion: "VibePetApp", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.companion = companion
        self.setWindowTitle("VibePet Studio")
        self.resize(680, 500)

        root = QVBoxLayout(self)
        self.tabs = QTabWidget(self)
        root.addWidget(self.tabs)

        self.tabs.addTab(self._build_skins_tab(), "Skins")
        self.tabs.addTab(self._build_phrases_tab(), "Monologues")
        self.tabs.addTab(self._build_behavior_tab(), "Behavior")
        self.tabs.addTab(self._build_plugins_tab(), "Features & Plugins")

        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)

        self.refresh_all()

    # ---- Skins Tab -------------------------------------------------------------------------

    def _build_skins_tab(self) -> QWidget:
        w = QWidget()
        layout = QHBoxLayout(w)

        left = QVBoxLayout()
        self.skin_list = QListWidget()
        self.skin_list.currentRowChanged.connect(self._on_skin_selected)
        left.addWidget(self.skin_list)

        btns = QHBoxLayout()
        self.btn_use_skin = QPushButton("Activate")
        self.btn_use_skin.clicked.connect(self._activate_selected_skin)
        self.btn_import_skin = QPushButton("Import Skin...")
        self.btn_import_skin.clicked.connect(self._import_skin)
        self.btn_export_skin = QPushButton("Export...")
        self.btn_export_skin.clicked.connect(self._export_selected_skin)
        self.btn_delete_skin = QPushButton("Delete")
        self.btn_delete_skin.clicked.connect(self._delete_selected_skin)
        for b in (self.btn_use_skin, self.btn_import_skin, self.btn_export_skin, self.btn_delete_skin):
            btns.addWidget(b)
        left.addLayout(btns)
        layout.addLayout(left, 2)

        right = QVBoxLayout()
        self.skin_preview = QLabel("No preview")
        self.skin_preview.setAlignment(Qt.AlignCenter)
        self.skin_preview.setMinimumSize(180, 240)
        self.skin_preview.setStyleSheet("border: 1px solid #444; border-radius: 6px; padding: 6px;")
        right.addWidget(self.skin_preview)

        self.skin_meta = QLabel("")
        self.skin_meta.setWordWrap(True)
        right.addWidget(self.skin_meta)

        theme_row = QHBoxLayout()
        theme_row.addWidget(QLabel("Theme:"))
        self.theme_combo = QComboBox()
        self.theme_combo.setToolTip("Clip theme of the active skin, e.g. a seasonal outfit")
        self.theme_combo.activated.connect(self._on_theme_chosen)
        theme_row.addWidget(self.theme_combo, 1)
        right.addLayout(theme_row)

        open_skins_btn = QPushButton("Open Skins Folder")
        open_skins_btn.clicked.connect(self._open_skins_folder)
        right.addWidget(open_skins_btn)
        right.addStretch(1)
        layout.addLayout(right, 1)
        return w

    def _refresh_skins(self) -> None:
        self.skin_list.clear()
        self._skins = self.companion.skins.discover()
        active_id = self.companion.active_skin.skin_id if self.companion.active_skin else ""
        active_row = 0
        for idx, s in enumerate(self._skins):
            tag = " [active]" if s.skin_id == active_id else ""
            origin = "built-in" if s.bundled else "custom"
            item = QListWidgetItem(f"{s.name} ({origin}){tag}")
            item.setData(Qt.UserRole, s.skin_id)
            self.skin_list.addItem(item)
            if s.skin_id == active_id:
                active_row = idx
        if self._skins:
            self.skin_list.setCurrentRow(active_row)
        self._refresh_themes()

    def _refresh_themes(self) -> None:
        """Fill the theme switch with the active skin's themes; disabled when it has none."""
        self.theme_combo.blockSignals(True)
        self.theme_combo.clear()
        self.theme_combo.addItem("Off", "")
        themes = self.companion.skins.themes(self.companion.active_skin) if self.companion.active_skin else []
        for t in themes:
            self.theme_combo.addItem(t.name, t.theme_id)
        idx = self.theme_combo.findData(self.companion.active_theme())
        self.theme_combo.setCurrentIndex(max(0, idx))
        self.theme_combo.setEnabled(bool(themes))
        self.theme_combo.blockSignals(False)

    def _on_theme_chosen(self, _index: int) -> None:
        theme_id = self.theme_combo.currentData() or ""
        if theme_id == self.companion.active_theme():
            return
        ok, msg = self.companion.set_theme(theme_id)
        if not ok:
            QMessageBox.warning(self, "Theme Switch Failed", msg)
            self._refresh_themes()
        # On success the combo keeps the choice; refresh_all() runs when background frame unpacking ends.

    def _selected_skin(self):
        row = self.skin_list.currentRow()
        if 0 <= row < len(getattr(self, "_skins", [])):
            return self._skins[row]
        return None

    def _on_skin_selected(self, _row: int) -> None:
        skin = self._selected_skin()
        if skin is None:
            self.skin_preview.setText("No skin selected")
            self.skin_meta.setText("")
            self.btn_delete_skin.setEnabled(False)
            return
        if skin.preview_path and skin.preview_path.is_file():
            pix = QPixmap(str(skin.preview_path)).scaled(180, 240, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.skin_preview.setPixmap(pix)
        else:
            self.skin_preview.setPixmap(QPixmap())
            self.skin_preview.setText(skin.name)
        desc = f"\n{skin.description}" if skin.description else ""
        self.skin_meta.setText(f"<b>{skin.name}</b><br>ID: {skin.skin_id}<br>Author: {skin.author} · v{skin.version}{desc}")
        self.btn_delete_skin.setEnabled(not skin.bundled)

    def _activate_selected_skin(self) -> None:
        skin = self._selected_skin()
        if skin is None:
            return
        ok, msg = self.companion.switch_skin(skin.skin_id)
        if not ok:
            QMessageBox.warning(self, "Skin Switch Failed", msg)
        self._refresh_skins()
        self._refresh_phrases()

    def _import_skin(self) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Import Skin Package",
            str(Path.home()),
            "VibePet Skins (*.vibepet-skin *.zip);;All Files (*)",
        )
        if not file_path:
            return
        try:
            info = self.companion.skins.import_skin(Path(file_path))
            QMessageBox.information(self, "Skin Imported", f"Imported '{info.name}' ({info.skin_id}).")
            self._refresh_skins()
        except Exception as exc:
            QMessageBox.critical(self, "Import Failed", str(exc))

    def _export_selected_skin(self) -> None:
        skin = self._selected_skin()
        if skin is None:
            return
        dest, _ = QFileDialog.getSaveFileName(
            self,
            "Export Skin Package",
            str(Path.home() / f"{skin.skin_id}.vibepet-skin"),
            "VibePet Skin (*.vibepet-skin);;Zip Archive (*.zip)",
        )
        if not dest:
            return
        try:
            self.companion.skins.export_skin(skin.skin_id, Path(dest))
            QMessageBox.information(self, "Skin Exported", f"Saved to {dest}")
        except Exception as exc:
            QMessageBox.critical(self, "Export Failed", str(exc))

    def _delete_selected_skin(self) -> None:
        skin = self._selected_skin()
        if skin is None or skin.bundled:
            return
        reply = QMessageBox.question(self, "Delete Skin", f"Delete custom skin '{skin.name}'?")
        if reply != QMessageBox.Yes:
            return
        if self.companion.active_skin and self.companion.active_skin.skin_id == skin.skin_id:
            QMessageBox.warning(self, "Cannot Delete Active Skin", "Switch to another skin before deleting this one.")
            return
        self.companion.skins.delete_skin(skin.skin_id)
        self._refresh_skins()

    def _open_skins_folder(self) -> None:
        d = self.companion.skins.user_dir
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    # ---- Monologues / Phrases Tab ----------------------------------------------------------

    def _build_phrases_tab(self) -> QWidget:
        w = QWidget()
        layout = QHBoxLayout(w)

        left = QVBoxLayout()
        self.cat_list = QListWidget()
        self.cat_list.currentTextChanged.connect(self._on_category_selected)
        left.addWidget(QLabel("Categories"))
        left.addWidget(self.cat_list)

        add_row = QHBoxLayout()
        self.new_cat_input = QLineEdit()
        self.new_cat_input.setPlaceholderText("new_category")
        btn_add_cat = QPushButton("+")
        btn_add_cat.setMaximumWidth(36)
        btn_add_cat.clicked.connect(self._add_phrase_category)
        add_row.addWidget(self.new_cat_input)
        add_row.addWidget(btn_add_cat)
        left.addLayout(add_row)
        layout.addLayout(left, 1)

        right = QVBoxLayout()
        right.addWidget(QLabel("Lines (one per line):"))
        self.phrase_editor = QPlainTextEdit()
        right.addWidget(self.phrase_editor)

        actions = QHBoxLayout()
        btn_save = QPushButton("Save Monologues")
        btn_save.clicked.connect(self._save_phrases)
        btn_test = QPushButton("Say Preview")
        btn_test.clicked.connect(self._test_phrase)
        actions.addWidget(btn_save)
        actions.addWidget(btn_test)
        actions.addStretch(1)
        right.addLayout(actions)
        layout.addLayout(right, 2)
        return w

    def _refresh_phrases(self) -> None:
        self._phrase_cache = self.companion.engine.phrases.to_dict()
        self.cat_list.clear()
        for cat in sorted(self._phrase_cache.keys()):
            self.cat_list.addItem(cat)
        if self.cat_list.count() > 0:
            self.cat_list.setCurrentRow(0)

    def _on_category_selected(self, cat: str) -> None:
        if not cat:
            self.phrase_editor.setPlainText("")
            return
        lines = self._phrase_cache.get(cat, [])
        self.phrase_editor.setPlainText("\n".join(lines))

    def _add_phrase_category(self) -> None:
        cat = self.new_cat_input.text().strip().lower().replace(" ", "_")
        if not cat:
            return
        self._phrase_cache.setdefault(cat, [])
        self.new_cat_input.clear()
        self.cat_list.clear()
        for c in sorted(self._phrase_cache.keys()):
            self.cat_list.addItem(c)
        items = self.cat_list.findItems(cat, Qt.MatchExactly)
        if items:
            self.cat_list.setCurrentItem(items[0])

    def _save_phrases(self) -> None:
        cat = self.cat_list.currentItem().text() if self.cat_list.currentItem() else ""
        if cat:
            lines = [ln.strip() for ln in self.phrase_editor.toPlainText().splitlines() if ln.strip()]
            self._phrase_cache[cat] = lines
        self.companion.update_user_phrases(self._phrase_cache)
        QMessageBox.information(self, "Saved", "Monologues updated and saved.")

    def _test_phrase(self) -> None:
        lines = [ln.strip() for ln in self.phrase_editor.toPlainText().splitlines() if ln.strip()]
        if lines:
            self.companion.stage.show_bubble(lines[0])

    # ---- Behavior Tab ----------------------------------------------------------------------

    def _build_behavior_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        form = QFormLayout()

        self.ed_name = QLineEdit()
        self.ed_name.setPlaceholderText("(use active skin name)")
        form.addRow("Companion Name:", self.ed_name)

        self.cb_lang = QComboBox()
        self.cb_lang.addItem("English", "en")
        self.cb_lang.addItem("Українська", "uk")
        form.addRow("Default Language:", self.cb_lang)

        self.cb_scale = QComboBox()
        for s in SCALES:
            self.cb_scale.addItem(f"{round(s * 100)}%", s)
        form.addRow("Avatar Size:", self.cb_scale)

        self.cb_chatter = QComboBox()
        self.cb_chatter.addItem("Off", 0)
        self.cb_chatter.addItem("Rare", 1)
        self.cb_chatter.addItem("Often", 2)
        form.addRow("Speech Bubbles:", self.cb_chatter)

        self.chk_flirt = QCheckBox("Enable flirt mode")
        self.chk_autonomy = QCheckBox("Enable free will (idle animations)")
        self.chk_awareness = QCheckBox("Desk awareness (cursor, idle, fullscreen, window switch)")
        self.chk_ontop = QCheckBox("Always on top")
        self.chk_ghost = QCheckBox("Click-through (ghost mode)")
        self.chk_autostart = QCheckBox("Start at login")
        for chk in (self.chk_flirt, self.chk_autonomy, self.chk_awareness, self.chk_ontop, self.chk_ghost, self.chk_autostart):
            form.addRow("", chk)

        self.sp_away = QSpinBox()
        self.sp_away.setRange(1, 120)
        self.sp_away.setSuffix(" min")
        form.addRow("Away / Idle after:", self.sp_away)

        self.sp_break = QSpinBox()
        self.sp_break.setRange(10, 360)
        self.sp_break.setSuffix(" min")
        form.addRow("Break reminder every:", self.sp_break)

        self.sp_win_cd = QSpinBox()
        self.sp_win_cd.setRange(5, 300)
        self.sp_win_cd.setSuffix(" s")
        form.addRow("Window-switch cooldown:", self.sp_win_cd)

        layout.addLayout(form)
        btn_apply = QPushButton("Apply Behavior Settings")
        btn_apply.clicked.connect(self._apply_behavior)
        layout.addWidget(btn_apply)
        layout.addStretch(1)
        return w

    def _refresh_behavior(self) -> None:
        cfg = self.companion.config
        self.ed_name.setText(cfg.get("companionName") or "")
        idx = self.cb_lang.findData(cfg.get("language", "en"))
        if idx >= 0:
            self.cb_lang.setCurrentIndex(idx)
        idx = self.cb_scale.findData(cfg.get("scale", 0.75))
        if idx >= 0:
            self.cb_scale.setCurrentIndex(idx)
        idx = self.cb_chatter.findData(cfg.get("chatter", 1))
        if idx >= 0:
            self.cb_chatter.setCurrentIndex(idx)
        self.chk_flirt.setChecked(bool(cfg.get("flirt", True)))
        self.chk_autonomy.setChecked(bool(cfg.get("autonomy", True)))
        self.chk_awareness.setChecked(bool(cfg.get("awareness", True)))
        self.chk_ontop.setChecked(bool(cfg.get("onTop", True)))
        self.chk_ghost.setChecked(bool(cfg.get("ghost", False)))
        self.chk_autostart.setChecked(self.companion.platform.autostart_enabled())
        beh = cfg.get("behavior") or {}
        self.sp_away.setValue(int(beh.get("awayMinutes", 5)))
        self.sp_break.setValue(int(beh.get("breakMinutes", 90)))
        self.sp_win_cd.setValue(int(beh.get("windowCooldownSeconds", 12)))

    def _apply_behavior(self) -> None:
        patch = {
            "companionName": self.ed_name.text().strip(),
            "language": self.cb_lang.currentData(),
            "scale": self.cb_scale.currentData(),
            "chatter": self.cb_chatter.currentData(),
            "flirt": self.chk_flirt.isChecked(),
            "autonomy": self.chk_autonomy.isChecked(),
            "awareness": self.chk_awareness.isChecked(),
            "onTop": self.chk_ontop.isChecked(),
            "ghost": self.chk_ghost.isChecked(),
            "behavior": {
                "awayMinutes": self.sp_away.value(),
                "breakMinutes": self.sp_break.value(),
                "windowCooldownSeconds": self.sp_win_cd.value(),
            },
        }
        self.companion.apply_config(patch)
        self.companion.platform.set_autostart(self.chk_autostart.isChecked())
        self._refresh_phrases()
        QMessageBox.information(self, "Applied", "Behavior settings saved.")

    # ---- Plugins Tab -----------------------------------------------------------------------

    def _build_plugins_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.addWidget(QLabel("Installed Plugins (drop .py modules or folders into the plugins directory):"))
        self.plugin_list = QListWidget()
        self.plugin_list.itemChanged.connect(self._on_plugin_toggled)
        layout.addWidget(self.plugin_list)

        row = QHBoxLayout()
        btn_open = QPushButton("Open Plugins Folder")
        btn_open.clicked.connect(self._open_plugins_folder)
        row.addWidget(btn_open)
        row.addStretch(1)
        layout.addLayout(row)
        return w

    def _refresh_plugins(self) -> None:
        self.plugin_list.blockSignals(True)
        self.plugin_list.clear()
        for pid, rec in sorted(self.companion.plugins.loaded.items()):
            desc = f" — {rec.plugin.description}" if rec.plugin.description else ""
            item = QListWidgetItem(f"{rec.plugin.name} v{rec.plugin.version}{desc}")
            item.setData(Qt.UserRole, pid)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if rec.enabled else Qt.Unchecked)
            self.plugin_list.addItem(item)
        if not self.companion.plugins.loaded:
            empty = QListWidgetItem("(No external plugins installed)")
            empty.setFlags(Qt.NoItemFlags)
            self.plugin_list.addItem(empty)
        self.plugin_list.blockSignals(False)

    def _on_plugin_toggled(self, item: QListWidgetItem) -> None:
        pid = item.data(Qt.UserRole)
        if not pid:
            return
        on = item.checkState() == Qt.Checked
        self.companion.set_plugin_enabled(pid, on)

    def _open_plugins_folder(self) -> None:
        d = paths.user_plugins_dir()
        d.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(d)))

    def refresh_all(self) -> None:
        self._refresh_skins()
        self._refresh_phrases()
        self._refresh_behavior()
        self._refresh_plugins()
