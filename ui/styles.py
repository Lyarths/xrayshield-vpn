"""Windows 11 Fluent Dark QSS — polished with better-ui & frontend-design principles."""

DARK_STYLESHEET = """
/* === Base Fluent Dark Canvas === */
QMainWindow, QWidget {
    background-color: #19191B;
    color: #F3F3F5;
    font-family: "Segoe UI Variable Display", "Segoe UI", "Ubuntu", "Noto Sans", sans-serif;
    font-size: 13px;
}

/* === Elevated Cards: Concentric 14px radius + subtle dark-mode white hairline === */
QFrame#Card {
    background-color: #232327;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 14px;
}

QFrame#HeaderBar {
    background-color: #1D1D20;
    border-bottom: 1px solid rgba(255, 255, 255, 0.07);
}

QFrame#WarningBanner {
    background-color: #3A2C0E;
    border: 1px solid rgba(252, 225, 0, 0.45);
    border-radius: 10px;
}

/* === Typography (Clean sentence case, clear hierarchy) === */
QLabel#TitleLabel {
    font-size: 16px;
    font-weight: 700;
    color: #FFFFFF;
    background: transparent;
}

QLabel#SectionTitle {
    font-size: 13px;
    font-weight: 600;
    color: #E4E4EC;
    background: transparent;
}

QLabel#MutedLabel {
    color: #9A9AA6;
    font-size: 12px;
    background: transparent;
}

QLabel#PillBadge {
    background-color: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 11px;
    padding: 4px 11px;
    color: #D4D4DC;
    font-size: 11.5px;
    font-weight: 600;
}

QLabel#SpeedDownPill {
    background-color: rgba(108, 203, 95, 0.12);
    border: 1px solid rgba(108, 203, 95, 0.30);
    border-radius: 8px;
    padding: 3px 9px;
    color: #6CCB5F;
    font-family: "Cascadia Code", "JetBrains Mono", "Consolas", monospace;
    font-size: 11.5px;
    font-weight: 700;
}

QLabel#SpeedUpPill {
    background-color: rgba(96, 205, 255, 0.12);
    border: 1px solid rgba(96, 205, 255, 0.28);
    border-radius: 8px;
    padding: 3px 9px;
    color: #60CDFF;
    font-family: "Cascadia Code", "JetBrains Mono", "Consolas", monospace;
    font-size: 11.5px;
    font-weight: 700;
}

QLabel#SpeedTotalPill {
    background-color: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 8px;
    padding: 3px 9px;
    color: #D0D0DA;
    font-family: "Cascadia Code", "JetBrains Mono", "Consolas", monospace;
    font-size: 11.5px;
    font-weight: 600;
}

QLabel#IpDisplay {
    background-color: #1B1B1F;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 8px;
    padding: 7px 11px;
    color: #60CDFF;
    font-family: "Cascadia Code", "JetBrains Mono", "Consolas", monospace;
    font-size: 12px;
    font-weight: 600;
}

/* === Fluent Buttons (Optical padding: 2px tighter on leading icon side) === */
QPushButton {
    background-color: rgba(255, 255, 255, 0.06);
    color: #F3F3F5;
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 7px;
    padding: 6px 13px 6px 11px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: rgba(255, 255, 255, 0.10);
    border-color: rgba(255, 255, 255, 0.16);
}

QPushButton:pressed {
    background-color: rgba(255, 255, 255, 0.04);
    color: #CCCCCC;
}

QPushButton:disabled {
    background-color: rgba(255, 255, 255, 0.02);
    color: #5E5E6A;
    border-color: rgba(255, 255, 255, 0.05);
}

QPushButton#PrimaryBtn {
    background-color: #0078D4;
    border: 1px solid rgba(96, 205, 255, 0.45);
    color: #FFFFFF;
}

QPushButton#PrimaryBtn:hover {
    background-color: #1685DC;
    border-color: rgba(96, 205, 255, 0.70);
}

QPushButton#PrimaryBtn:pressed {
    background-color: #006CBE;
}

QPushButton#SubtleBtn {
    background-color: transparent;
    border: 1px solid transparent;
    color: #A8A8B4;
    padding: 5px 10px;
}

QPushButton#SubtleBtn:hover {
    background-color: rgba(255, 255, 255, 0.07);
    border-color: rgba(255, 255, 255, 0.10);
    color: #FFFFFF;
}

QPushButton#DangerBtn {
    background-color: rgba(209, 52, 56, 0.16);
    border: 1px solid rgba(255, 153, 164, 0.25);
    color: #FF99A4;
}

QPushButton#DangerBtn:hover {
    background-color: rgba(209, 52, 56, 0.28);
    border-color: rgba(255, 153, 164, 0.50);
    color: #FFFFFF;
}

QPushButton#PanicBtn {
    background-color: #C42B1C;
    border: 1px solid rgba(255, 153, 164, 0.45);
    color: #FFFFFF;
    font-weight: 700;
    letter-spacing: 0.4px;
    padding: 6px 13px 6px 11px;
}

QPushButton#PanicBtn:hover {
    background-color: #D93A2B;
}

QPushButton#PanicBtn:pressed {
    background-color: #A52317;
}

QPushButton#PortBtn {
    background-color: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 7px;
    padding: 5px 11px;
    font-weight: 700;
    color: #D4D4DC;
    min-width: 50px;
}

QPushButton#PortBtn[active="true"] {
    background-color: rgba(108, 203, 95, 0.16);
    border: 1px solid #6CCB5F;
    color: #8BE07E;
}

QPushButton#PortBtn:hover {
    border-color: #60CDFF;
}

/* === Server List: Concentric 10px container, 4px padding -> 6px items === */
QListWidget {
    background-color: #1B1B1F;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 10px;
    padding: 4px;
    outline: none;
}

QListWidget::item {
    background-color: #242429;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 6px;
    margin: 3px 2px;
    padding: 0px;
}

QListWidget::item:selected {
    background-color: #2A303B;
    border: 1px solid rgba(96, 205, 255, 0.75);
}

QListWidget::item:hover:!selected {
    background-color: #2B2B32;
    border-color: rgba(255, 255, 255, 0.13);
}

/* === Fluent Inputs & Dropdowns (3:1 boundary contrast) === */
QComboBox, QLineEdit {
    background-color: #1B1B1F;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-bottom: 2px solid rgba(255, 255, 255, 0.22);
    border-radius: 7px;
    padding: 6px 10px;
    color: #F3F3F5;
    selection-background-color: #0078D4;
}

QComboBox:hover, QLineEdit:hover {
    background-color: #202025;
    border-color: rgba(255, 255, 255, 0.20);
}

QComboBox:focus, QLineEdit:focus {
    border-color: rgba(255, 255, 255, 0.16);
    border-bottom: 2px solid #60CDFF;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #232327;
    color: #F3F3F5;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 8px;
    padding: 4px;
    selection-background-color: #0078D4;
}

/* === Fluent Checkboxes === */
QCheckBox {
    spacing: 8px;
    color: #E0E0E8;
    font-weight: 500;
    background: transparent;
}

QCheckBox::indicator {
    width: 17px;
    height: 17px;
    border-radius: 4px;
    border: 1px solid rgba(255, 255, 255, 0.25);
    background-color: #1B1B1F;
}

QCheckBox::indicator:hover {
    border-color: #60CDFF;
}

QCheckBox::indicator:checked {
    background-color: #0078D4;
    border-color: #60CDFF;
}

/* === Console Terminal === */
QPlainTextEdit#LogConsole {
    background-color: #141417;
    color: #B4B4BE;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 9px;
    font-family: "Cascadia Code", "JetBrains Mono", "Consolas", "DejaVu Sans Mono", monospace;
    font-size: 11.5px;
    padding: 8px;
}

/* === Progress Bar === */
QProgressBar {
    background-color: rgba(255, 255, 255, 0.08);
    border: none;
    border-radius: 3px;
    height: 5px;
    text-align: center;
    color: transparent;
}

QProgressBar::chunk {
    background-color: #60CDFF;
    border-radius: 3px;
}

/* === Fluent Splitter & Scrollbar === */
QSplitter::handle {
    background-color: transparent;
}

QScrollBar:vertical {
    background: transparent;
    width: 7px;
    margin: 3px 1px;
}

QScrollBar::handle:vertical {
    background: rgba(255, 255, 255, 0.18);
    border-radius: 3px;
    min-height: 26px;
}

QScrollBar::handle:vertical:hover {
    background: rgba(255, 255, 255, 0.30);
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}
"""
