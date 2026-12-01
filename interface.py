"""PONTE | Interface gráfica com webcam, tradução pelo Gemini e voz local.

Execute com: python interface.py (ou Iniciar_PONTE.bat no Windows).
Usa AIService do ai_service.py e as dependências do requirements.txt.
Vídeos só são enviados ao Gemini mediante acionamento da tradução manual
ou ativação explícita da tradução automática.
"""

from __future__ import annotations

import sys
import tempfile

import cv2
import numpy as np
from datetime import datetime
from pathlib import Path
from time import monotonic

from PySide6.QtCore import Qt, QRectF, QSettings, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QImage, QPainter, QPainterPath, QPixmap
from PySide6.QtTextToSpeech import QTextToSpeech
from PySide6.QtWidgets import (
    QApplication, QBoxLayout, QCheckBox, QFrame, QHBoxLayout, QLabel, QMainWindow,
    QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget, QInputDialog,
)

if sys.platform == "win32":
    from cv2_enumerate_cameras import enumerate_cameras

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"

# Paleta de cores escolhida para manter a identidade do mockup.
C = {
    "navy": "#083f4d",
    "teal": "#006875",
    "green": "#008675",
    "bg": "#f2f7fa",
    "text": "#133747",
    "muted": "#637c88",
    "border": "#d7e4e9",
    "light": "#e9f5f4",
}

STYLESHEET = f"""
QMainWindow, #root, QScrollArea {{ background-color: {C['bg']}; }}
QWidget {{ font-family: 'Segoe UI', 'Arial', sans-serif; color: {C['text']}; }}
QFrame#card {{
    background-color: white;
    border: 1px solid {C['border']};
    border-radius: 18px;
}}
QFrame#header {{ background-color: transparent; border: none; }}
QFrame#pill {{
    background-color: #e8f7f2;
    border: 1px solid #c8e7db;
    border-radius: 16px;
}}
QFrame#demoPill {{
    background-color: #f2f8fa;
    border: 1px solid {C['border']};
    border-radius: 12px;
}}
QFrame#translationHead {{
    background-color: {C['teal']};
    border-top-left-radius: 14px;
    border-top-right-radius: 14px;
}}
QFrame#exampleBox {{
    background-color: #f6fafb;
    border: 1px solid {C['border']};
    border-radius: 12px;
}}
QFrame#historyItem {{
    background-color: #eef4f7;
    border-radius: 10px;
    border: none;
}}
QFrame#timeBox {{ background-color: #dff4f0; border-radius: 12px; }}
QFrame#bottomBar {{ background-color: #dce8ed; border-radius: 16px; border: none; }}
QPushButton {{
    background-color: #f7fbfc;
    color: {C['text']};
    border: 1px solid #b6cbd4;
    border-radius: 12px;
    padding: 11px 18px;
    font-size: 14px;
    font-weight: 650;
}}
QPushButton:hover {{ background-color: #ebf6f8; border-color: {C['teal']}; }}
QPushButton:pressed {{ background-color: #d5e9ed; }}
QPushButton:disabled {{ color: #889aa3; background-color: #e7edf0; border-color: #d2dfe4; }}
QPushButton#primary {{
    background-color: {C['green']};
    color: white;
    border: 1px solid #006f66;
}}
QPushButton#primary:hover {{ background-color: #006f64; }}
QPushButton#primary:disabled {{ background-color: #90b7af; border-color: #90b7af; }}
QPushButton#simulate {{
    background-color: #e4f4f2;
    border: 1px solid #baded7;
    color: {C['teal']};
}}
QPushButton#simulate:hover {{ background-color: #d2ebe5; }}
QPushButton#simulate:disabled {{ background-color: #eff3f4; color: #91a4a9; }}
"""


def text_label(text: str, size: int = 12, bold: bool = False, color: str | None = None) -> QLabel:
    """Cria um rótulo de texto com uma tipografia consistente."""
    lbl = QLabel(text)
    font = QFont("Segoe UI", size)
    font.setBold(bold)
    lbl.setFont(font)
    if color:
        lbl.setStyleSheet(f"color: {color}; background: transparent; border: none;")
    return lbl


def card_layout(spacing: int = 12, margins: tuple[int, int, int, int] = (18, 18, 18, 18)):
    """Monta um cartão visual padronizado e seu layout vertical."""
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return frame, layout


def section_title(title: str, extra: str = "") -> QWidget:
    area = QWidget()
    row = QHBoxLayout(area)
    row.setContentsMargins(0, 0, 0, 0)
    heading = text_label(title, 16, True, C["navy"])
    row.addWidget(heading)
    if extra:
        row.addStretch()
        row.addWidget(text_label(extra, 10, False, C["muted"]))
    return area


def status_pill(emoji: str, label: str) -> tuple[QFrame, QLabel]:
    pill = QFrame()
    pill.setObjectName("pill")
    r = QHBoxLayout(pill)
    r.setContentsMargins(12, 8, 12, 8)
    r.setSpacing(8)
    ico = text_label(emoji, 13, True, C["teal"])
    val = text_label(label, 10, True, C["navy"])
    r.addWidget(ico)
    r.addWidget(val)
    return pill, val


class CameraPreview(QWidget):
    """Quadros da câmera, ajustados sem cortar mãos ou rosto."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pixmap = QPixmap()
        self.live = False
        self.message = "Câmera desligada\nClique em Iniciar para exibir a imagem."
        self.setMinimumHeight(285)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def show_frame(self, frame):
        self.pixmap = QPixmap.fromImage(frame)
        self.live = True
        self.update()

    def show_placeholder(self, message: str):
        self.pixmap = QPixmap()
        self.live = False
        self.message = message
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        path = QPainterPath()
        path.addRoundedRect(rect, 13, 13)
        painter.setClipPath(path)
        painter.fillRect(rect, QColor("#e0ecef"))

        if not self.pixmap.isNull():
            # KeepAspectRatio: não recorta as mãos, importantes para Libras.
            width, height = self.width(), self.height()
            ratio = min(width / self.pixmap.width(), height / self.pixmap.height())
            display_w = self.pixmap.width() * ratio
            display_h = self.pixmap.height() * ratio
            target = QRectF((width - display_w) / 2, (height - display_h) / 2,
                            display_w, display_h)
            painter.fillRect(rect, QColor("#142f37"))
            painter.drawPixmap(target, self.pixmap, QRectF(self.pixmap.rect()))
        else:
            painter.setPen(QColor(C["muted"]))
            painter.setFont(QFont("Segoe UI", 13))
            flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            painter.drawText(rect.adjusted(12, 0, -12, 0), int(flags), self.message)

        if self.live:
            badge = QRectF(self.width() - 134, 12, 122, 34)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(5, 67, 76, 225))
            painter.drawRoundedRect(badge, 16, 16)
            painter.setPen(QColor("#ffffff"))
            font = QFont("Segoe UI", 10)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, "●  AO VIVO")
        painter.end()


def camera_candidates(index):
    if sys.platform != "win32":
        yield (max(index, 0), cv2.CAP_ANY, f"Dispositivo {max(index, 0)}", False)
        return
    if index >= 0:
        for backend in (cv2.CAP_DSHOW, cv2.CAP_ANY):
            yield index, backend, f"Dispositivo {index}", False
        return

    candidates = []
    for backend in (cv2.CAP_DSHOW, cv2.CAP_MSMF):
        try:
            devices = enumerate_cameras(backend)
        except (RuntimeError, OSError):
            continue
        for device in devices:
            name = device.name.casefold()
            path = (device.path or "").casefold()
            if "droidcam" in name:
                priority = 2
            elif any(word in name for word in ("obs virtual", "iriun", "camo", "manycam", "snap camera")):
                continue
            elif (any(word in name for word in ("phone link", "link to windows", "vincular ao windows",
                                                "connected camera", "câmera conectada", "mobile device camera"))
                  or "vcamdevapi" in path or "crossdevice" in path):
                priority = 1
            elif "virtual" in name or path.startswith(r"\\?\root#"):
                continue
            else:
                priority = 0
            backend_order = backend != (cv2.CAP_MSMF if priority == 1 else cv2.CAP_DSHOW)
            candidates.append((priority, backend_order, device))
    for priority, _, device in sorted(candidates, key=lambda candidate: candidate[:2]):
        yield device.index, device.backend, device.name, priority > 0


class CameraWorker(QThread):
    frame_ready = Signal(QImage)
    failed = Signal(str)
    trying = Signal(str)

    def __init__(self, index, parent):
        super().__init__(parent)
        self.index = index

    def run(self):
        found_device = False
        for index, backend, name, virtual in camera_candidates(self.index):
            if self.isInterruptionRequested():
                return
            found_device = True
            self.trying.emit(name)
            self._capture(index, backend, virtual)
        if not self.isInterruptionRequested():
            self.failed.emit(
                "As câmeras encontradas não enviaram imagem."
                if found_device else "Nenhuma webcam, câmera vinculada ou DroidCam foi encontrada."
            )

    def _capture(self, index, backend, virtual):
        capture = None
        try:
            capture = cv2.VideoCapture(index, backend)
            if not capture.isOpened():
                return
            deadline = monotonic() + (8 if virtual else 3)
            while not self.isInterruptionRequested():
                success, frame = capture.read()
                if success and frame is not None and frame.size and not (virtual and self._green_frame(frame)):
                    deadline = monotonic() + 2
                    height, width = frame.shape[:2]
                    image = QImage(
                        frame.data, width, height, frame.strides[0], QImage.Format.Format_BGR888
                    ).copy()
                    self.frame_ready.emit(image)
                elif monotonic() >= deadline:
                    return
                self.msleep(25)
        except cv2.error:
            return
        finally:
            if capture is not None:
                capture.release()

    @staticmethod
    def _green_frame(frame):
        sample = frame[::32, ::32]
        return bool(((sample[..., 1] >= 230) & (sample[..., 0] <= 25) & (sample[..., 2] <= 25)).all())


def image_as_array(image, image_format, channels):
    """Copia pixels do QImage respeitando o alinhamento das linhas do Qt."""
    converted = image.convertToFormat(image_format)
    rows = np.frombuffer(converted.constBits(), dtype=np.uint8).reshape(
        converted.height(), converted.bytesPerLine()
    )
    return rows[:, :converted.width() * channels].reshape(
        converted.height(), converted.width(), channels
    ).copy()


class VideoRecordingError(RuntimeError):
    pass


def write_video(path, frames, duration):
    """Cria um MP4 com duração próxima à captura; nunca usa um nome compartilhado."""
    if len(frames) < 3:
        raise VideoRecordingError("Poucos quadros capturados.")
    width = frames[0].width() // 2 * 2
    height = frames[0].height() // 2 * 2
    if width < 2 or height < 2:
        raise VideoRecordingError("Imagem inválida.")
    fps = max(1.0, min(30.0, len(frames) / max(duration, 0.1)))
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (width, height))
    try:
        if not writer.isOpened():
            raise VideoRecordingError("Não foi possível criar o vídeo.")
        for image in frames:
            frame = image_as_array(image, QImage.Format.Format_BGR888, 3)
            if frame.shape[:2] != (height, width):
                frame = cv2.resize(frame, (width, height))
            writer.write(frame)
    finally:
        writer.release()
    if not path.is_file() or path.stat().st_size == 0:
        raise VideoRecordingError("O vídeo não foi gravado.")


def safe_ai_error(exc):
    """Não exibe mensagens brutas do SDK, que podem conter credenciais."""
    name = type(exc).__name__
    code = str(getattr(exc, "code", ""))
    if isinstance(exc, ModuleNotFoundError) or isinstance(exc, ImportError):
        return "Dependências da IA ausentes. Execute Iniciar_PONTE.bat."
    if isinstance(exc, VideoRecordingError):
        return "Não foi possível gravar o vídeo local. Confira a câmera e o OpenCV."
    if isinstance(exc, ValueError):
        return "Confira a configuração da IA e o GEMINI_API_TOKEN no arquivo .env."
    if code in ("400", "401", "403"):
        return "Requisição rejeitada. Confira chave, permissões e configuração do Gemini."
    if code == "404":
        return "Modelo Gemini indisponível. Confira o modelo em ai_service.py."
    if code == "429":
        return "Limite de uso da API atingido. Tente novamente mais tarde."
    return f"Falha na comunicação com a IA ({name}). Confira rede e configuração."


class AIWorker(QThread):
    completed = Signal(bool, str, float)

    def __init__(self, parent, frames=None, duration=0.0):
        super().__init__(parent)
        self.frames = frames
        self.duration = duration

    def run(self):
        started = monotonic()
        service = None
        ok, result = False, "Falha na IA."
        try:
            # Importação tardia: a interface abre mesmo sem SDK ou sem token.
            from ai_service import AIService
            service = AIService()
            if self.frames is None:
                response = service.client.models.generate_content(
                    model=service.model, contents="Responda apenas: OK"
                )
                ok = bool(response.text and response.text.strip())
                result = "Gemini respondeu." if ok else "O Gemini não retornou texto."
            else:
                with tempfile.TemporaryDirectory(prefix="ponte_") as folder:
                    path = Path(folder) / "sinal.mp4"
                    write_video(path, self.frames, self.duration)
                    response = service.translate_sign_language_video(str(path))
                    result = response.strip() if isinstance(response, str) else ""
                    ok = bool(result) and not result.casefold().startswith("erro")
                    if not ok:
                        # AIService pode devolver uma exceção em texto: nunca mostrá-la.
                        result = "Não foi possível traduzir. Confira a chave, a cota e o modelo do Gemini."
        except Exception as exc:
            result = safe_ai_error(exc)
        finally:
            self.frames = None
            if service is not None:
                try:
                    service.client.close()
                except Exception:
                    pass
        self.completed.emit(ok, result, monotonic() - started)


class PonteWindow(QMainWindow):

    RECORD_SECONDS = 3.0
    SAMPLE_FPS = 12.0
    AUTO_COOLDOWN = 2.0

    def __init__(self):
        super().__init__()
        self.setWindowTitle("PONTE — Tradutor de Libras com IA (Interface)")
        self.setWindowIcon(QIcon(str(ASSETS_DIR / "ponte_icon.png")))
        self.setMinimumSize(800, 480)
        self.resize(1200, 760)
        self.history: list[tuple[str, str]] = []
        self.ai_worker = None
        self.ai_ready = False
        self.recording = False
        self.record_frames = []
        self.record_started = 0.0
        self.last_sample = 0.0
        self.last_motion_sample = 0.0
        self.previous_gray = None
        self.motion_hits = 0
        self.next_auto_at = 0.0
        self.record_timer = QTimer(self)
        self.record_timer.setSingleShot(True)
        self.record_timer.timeout.connect(self._finish_recording)
        self.settings = QSettings("PONTE", "PONTE")
        self.camera_index = self.settings.value("camera/selection", -1, type=int)
        self.camera_name = ""
        self.camera_worker = None
        self.camera_error = ""
        self.closing = False
        self._build_ui()
        self.voice = QTextToSpeech(self)
        if (sys.platform == "win32" and self.voice.state() == QTextToSpeech.State.Error
                and "sapi" in QTextToSpeech.availableEngines()):
            self.voice.setEngine("sapi")
        self.voice.stateChanged.connect(self._refresh_demo_controls)
        self.voice.errorOccurred.connect(self._voice_error)
        for locale in self.voice.availableLocales():
            if locale.name() == "pt_BR":
                self.voice.setLocale(locale)
                break
        self._refresh_history()
        self._refresh_demo_controls()
        if self.voice.state() == QTextToSpeech.State.Error:
            self.voice_info.setText("Confira as vozes instaladas no sistema.")
        self._refresh_ai_controls()
        QTimer.singleShot(0, self.check_ai)

    def _build_ui(self):
        root = QWidget()
        root.setObjectName("root")
        scroll_area = QScrollArea()
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setWidgetResizable(True)
        scroll_area.setWidget(root)
        self.setCentralWidget(scroll_area)
        all_layout = QVBoxLayout(root)
        all_layout.setContentsMargins(20, 18, 20, 18)
        all_layout.setSpacing(16)

        # CABEÇALHO ---------------------------------------------------------
        header = QFrame()
        header.setObjectName("header")
        self.header_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, header)
        self.header_layout.setContentsMargins(6, 0, 6, 0)
        self.header_layout.setSpacing(12)
        header_row = QHBoxLayout()
        header_row.setSpacing(14)
        self.header_layout.addLayout(header_row, 1)

        logo = QLabel()
        logo.setPixmap(QPixmap(str(ASSETS_DIR / "ponte_icon.png")).scaled(
            62, 62, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        ))
        header_row.addWidget(logo)
        brand = QWidget()
        brand_col = QVBoxLayout(brand)
        brand_col.setContentsMargins(0, 0, 0, 0)
        brand_col.setSpacing(0)
        brand_col.addWidget(text_label("PONTE", 28, True, C["teal"]))
        brand_col.addWidget(text_label("Tradutor de Libras com IA", 12, False, C["text"]))
        header_row.addWidget(brand)
        header_row.addStretch(1)
        camera_pill, self.camera_status_text = status_pill("◉", "Câmera: desligada")
        ai_pill, self.ai_status_text = status_pill("◇", "IA: não verificada")
        voice_pill, self.voice_status_text = status_pill("♪", "Voz: local")
        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        status_row.addWidget(camera_pill)
        status_row.addWidget(ai_pill)
        status_row.addWidget(voice_pill)
        self.header_layout.addLayout(status_row)
        all_layout.addWidget(header)

        # CONTEÚDO: DIVISÃO ESQUERDA/DIREITA -------------------------------
        columns = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.columns = columns
        columns.setSpacing(15)
        all_layout.addLayout(columns, 1)

        # LADO ESQUERDO: PRÉVIA DE CÂMERA ---------------------------------
        camera_card, camera_col = card_layout(spacing=12)
        camera_col.addWidget(section_title("▣  Pré-visualização da câmera"))
        self.camera = CameraPreview()
        camera_col.addWidget(self.camera, 1)
        self.camera_info = text_label(self._camera_selection_text(), 10, False, C["muted"])
        self.camera_info.setTextFormat(Qt.TextFormat.PlainText)
        self.camera_info.setWordWrap(True)
        camera_col.addWidget(self.camera_info)
        columns.addWidget(camera_card, 47)

        # LADO DIREITO: TRADUÇÃO, ÁUDIO, HISTÓRICO -------------------------
        right = QVBoxLayout()
        right.setSpacing(14)
        columns.addLayout(right, 53)

        translation_card, translation_col = card_layout(0, (0, 0, 0, 0))
        translation_head = QFrame()
        translation_head.setObjectName("translationHead")
        head_row = QHBoxLayout(translation_head)
        head_row.setContentsMargins(22, 13, 20, 13)
        head_row.addWidget(text_label("Tradução", 18, True, "white"))
        head_row.addStretch()
        head_row.addWidget(text_label("GEMINI • LIBRAS", 9, True, "#d6fbf4"))
        translation_col.addWidget(translation_head)

        translation_area = QVBoxLayout()
        translation_area.setContentsMargins(22, 20, 22, 16)
        translation_area.setSpacing(8)
        self.translation_text = text_label("Aguardando tradução...", 24, True, C["navy"])
        self.translation_text.setWordWrap(True)
        self.translation_text.setTextFormat(Qt.TextFormat.PlainText)
        self.translation_text.setMinimumHeight(60)
        translation_area.addWidget(self.translation_text)
        self.translation_hint = text_label("Verificando o Gemini…", 10, False, C["muted"])
        self.translation_hint.setWordWrap(True)
        self.translation_hint.setTextFormat(Qt.TextFormat.PlainText)
        translation_area.addWidget(self.translation_hint)
        control_row = QHBoxLayout()
        self.connect_button = QPushButton("Testar IA")
        self.connect_button.clicked.connect(self.check_ai)
        control_row.addWidget(self.connect_button)
        self.translate_button = QPushButton("▶  Traduzir sinal")
        self.translate_button.setObjectName("simulate")
        self.translate_button.clicked.connect(self.start_recording)
        control_row.addWidget(self.translate_button, 1)
        translation_area.addLayout(control_row)
        self.auto_checkbox = QCheckBox("Traduzir automaticamente ao detectar movimento")
        self.auto_checkbox.toggled.connect(self._auto_toggled)
        translation_area.addWidget(self.auto_checkbox)
        privacy = text_label("A tradução envia um vídeo de 3 segundos ao Gemini. Ative somente com autorização de quem aparece na câmera.", 9, False, C["muted"])
        privacy.setWordWrap(True)
        translation_area.addWidget(privacy)
        translation_col.addLayout(translation_area)
        right.addWidget(translation_card, 4)

        audio_card, audio_row_holder = card_layout(spacing=6, margins=(18, 14, 18, 14))
        audio_row = QHBoxLayout()
        audio_row.setSpacing(12)
        audio_icon = text_label("♪", 26, True, C["teal"])
        audio_row.addWidget(audio_icon)
        audio_info = QVBoxLayout()
        audio_info.setSpacing(2)
        audio_info.addWidget(text_label("Saída de voz", 15, True, C["navy"]))
        self.voice_info = text_label("Leitura da frase pelo sistema", 10, False, C["muted"])
        self.voice_info.setWordWrap(True)
        audio_info.addWidget(self.voice_info)
        audio_row.addLayout(audio_info)
        audio_row.addStretch()
        self.voice_button = QPushButton("▶  Reproduzir")
        self.voice_button.clicked.connect(self.reproduce)
        audio_row.addWidget(self.voice_button)
        audio_row_holder.addLayout(audio_row)
        right.addWidget(audio_card, 1)

        info_row = QHBoxLayout()
        info_row.setSpacing(14)
        right.addLayout(info_row, 4)

        history_card, history_col = card_layout(spacing=10)
        history_col.addWidget(section_title("◷  Histórico", "Últimas traduções"))
        self.history_container = QVBoxLayout()
        self.history_container.setSpacing(7)
        history_col.addLayout(self.history_container)
        history_col.addStretch()
        info_row.addWidget(history_card, 65)

        time_card, time_col = card_layout(spacing=12)
        time_col.addWidget(section_title("◴  Tempo de resposta"))
        time_frame = QFrame()
        time_frame.setObjectName("timeBox")
        time_layout = QVBoxLayout(time_frame)
        time_layout.setContentsMargins(12, 12, 12, 12)
        self.time_label = text_label("—", 27, True, C["teal"])
        self.time_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        time_layout.addWidget(self.time_label)
        time_col.addWidget(time_frame)
        time_col.addStretch()
        time_col.addWidget(text_label("Envio e processamento", 9, False, C["muted"]))
        info_row.addWidget(time_card, 35)

        # AÇÕES PRINCIPAIS -------------------------------------------------
        controls = QFrame()
        controls.setObjectName("bottomBar")
        controls_row = QHBoxLayout(controls)
        controls_row.setContentsMargins(14, 12, 14, 12)
        controls_row.setSpacing(12)

        self.start_button = QPushButton("▶  Iniciar")
        self.start_button.setObjectName("primary")
        self.start_button.clicked.connect(self.start_camera)
        self.pause_button = QPushButton("Ⅱ  Pausar")
        self.pause_button.setEnabled(False)
        self.pause_button.clicked.connect(self.pause_camera)
        self.clear_button = QPushButton("⌫  Limpar")
        self.clear_button.clicked.connect(self.clear_demo)
        self.settings_button = QPushButton("⚙  Configurações")
        self.settings_button.clicked.connect(self.show_settings)
        for b, stretch in [
            (self.start_button, 2),
            (self.pause_button, 2),
            (self.clear_button, 2),
            (self.settings_button, 2),
        ]:
            b.setMinimumHeight(51)
            controls_row.addWidget(b, stretch)
        all_layout.addWidget(controls)

        notice = text_label(
            "Tradução estimada por IA; pode conter erros. Confira o resultado antes de usar.",
            9, False, C["muted"]
        )
        notice.setAlignment(Qt.AlignmentFlag.AlignCenter)
        all_layout.addWidget(notice)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        direction = (QBoxLayout.Direction.LeftToRight if event.size().width() >= 1080
                     else QBoxLayout.Direction.TopToBottom)
        if hasattr(self, "header_layout") and hasattr(self, "columns"):
            self.header_layout.setDirection(direction)
            self.columns.setDirection(direction)

    def _refresh_history(self):
        # Remove widgets antigos; cria linhas a partir do histórico atual.
        while self.history_container.count():
            item = self.history_container.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        if not self.history:
            empty = text_label("As traduções aparecerão aqui.", 10, False, C["muted"])
            empty.setWordWrap(True)
            self.history_container.addWidget(empty)
            return
        for phrase, moment in self.history:
            row = QFrame()
            row.setObjectName("historyItem")
            line = QHBoxLayout(row)
            line.setContentsMargins(12, 9, 10, 9)
            line.setSpacing(8)
            txt = text_label(phrase, 11, False, C["text"])
            txt.setWordWrap(True)
            txt.setTextFormat(Qt.TextFormat.PlainText)
            line.addWidget(txt, 1)
            line.addWidget(text_label(moment, 9, False, C["muted"]))
            self.history_container.addWidget(row)

    def start_camera(self):
        if self.camera_worker is not None:
            return
        self.camera_error = ""
        self._reset_motion()
        self.camera_worker = CameraWorker(self.camera_index, self)
        self.camera_worker.trying.connect(self._trying_camera)
        self.camera_worker.frame_ready.connect(self._show_camera_frame)
        self.camera_worker.failed.connect(self._camera_failed)
        self.camera_worker.finished.connect(self._camera_finished)
        self.start_button.setEnabled(False)
        self.pause_button.setEnabled(True)
        self.settings_button.setEnabled(False)
        self.camera_status_text.setText("Câmera: conectando")
        self.camera_info.setText("Procurando câmeras…")
        self.camera.show_placeholder("Conectando à câmera…")
        self.camera_worker.start()

    def _trying_camera(self, name):
        if not self.pause_button.isEnabled():
            return
        self._cancel_recording("Gravação interrompida: câmera reconectando.")
        self._reset_motion()
        self.camera_name = name
        self.camera_status_text.setText("Câmera: conectando")
        self.camera_info.setText(f"Testando {name}…")
        self.camera.show_placeholder("Conectando à câmera…")
        self._refresh_ai_controls()

    def _show_camera_frame(self, frame):
        if not self.pause_button.isEnabled() or self.camera_error:
            return
        first_frame = not self.camera.live
        if first_frame:
            self.camera_status_text.setText("Câmera: conectada")
            self.camera_info.setText(f"Ao vivo • {self.camera_name}")
        self.camera.show_frame(frame)
        if first_frame:
            self._refresh_ai_controls()
        self._process_frame(frame)

    def pause_camera(self):
        if self.camera_worker is None:
            return
        self.camera_worker.requestInterruption()
        self._cancel_recording("Gravação cancelada.")
        self.auto_checkbox.setChecked(False)
        self._reset_motion()
        self.pause_button.setEnabled(False)
        self.camera_status_text.setText("Câmera: pausando")
        self.camera_info.setText("Liberando o dispositivo…")
        self.camera.show_placeholder("Pausando a câmera…")
        self._refresh_ai_controls()

    def _camera_failed(self, message):
        if self.pause_button.isEnabled():
            self.camera_error = message

    def _camera_finished(self):
        self.camera_worker.deleteLater()
        self.camera_worker = None
        self._cancel_recording("Gravação interrompida.")
        self.auto_checkbox.setChecked(False)
        self._reset_motion()
        if self.closing:
            if self.ai_worker is None:
                self.close()
            return
        self.start_button.setEnabled(True)
        self.pause_button.setEnabled(False)
        self.settings_button.setEnabled(True)
        if self.camera_error:
            self.camera_status_text.setText("Câmera: indisponível")
            self.camera_info.setText(self.camera_error)
            self.camera.show_placeholder("Confira a conexão ou escolha outra câmera.\nClique em Iniciar para tentar de novo.")
        else:
            self.camera_status_text.setText("Câmera: pausada")
            self.camera_info.setText("Captura pausada • dispositivo liberado")
            self.camera.show_placeholder("Câmera pausada\nClique em Iniciar para retomar.")
        self._refresh_ai_controls()

    def _refresh_ai_controls(self):
        live = self.camera.live and self.camera_worker is not None and self.pause_button.isEnabled()
        idle = self.ai_worker is None and not self.recording and not self.closing
        self.connect_button.setEnabled(idle)
        self.translate_button.setEnabled(live and self.ai_ready and idle)
        # Permite desmarcar durante uma tradução, sem cancelar o envio em curso.
        self.auto_checkbox.setEnabled((live and self.ai_ready and not self.closing)
                                      or self.auto_checkbox.isChecked())
        self.clear_button.setEnabled(bool(self.history) and idle)

    def check_ai(self):
        if self.ai_worker is not None or self.recording or self.closing:
            return
        self.ai_ready = False
        self.auto_checkbox.setChecked(False)
        self.ai_status_text.setText("IA: verificando")
        self.translation_hint.setText("Testando a conexão com o Gemini…")
        self._launch_ai()

    def _launch_ai(self, frames=None, duration=0.0):
        self.ai_worker = AIWorker(self, frames, duration)
        self.ai_worker.completed.connect(self._ai_completed)
        self.ai_worker.finished.connect(self._ai_finished)
        self._refresh_ai_controls()
        self.ai_worker.start()

    def _ai_completed(self, ok, result, elapsed):
        if self.closing:
            return
        if not ok:
            self.ai_ready = False
            self.auto_checkbox.setChecked(False)
            self.ai_status_text.setText("IA: falha")
            self.translation_hint.setText(result + " Use Testar IA para tentar novamente.")
            return
        self.ai_ready = True
        self.ai_status_text.setText("IA: conectada")
        if self.ai_worker.duration <= 0:
            self.translation_hint.setText("Gemini conectado. Inicie a câmera e clique em Traduzir sinal.")
            return
        self.voice.stop()
        self.translation_text.setText(result)
        self.translation_hint.setText("Resultado gerado pelo Gemini. Confira a tradução.")
        self.time_label.setText(f"{elapsed:.1f} s".replace(".", ","))
        self.history.insert(0, (result, datetime.now().strftime("%H:%M")))
        del self.history[3:]
        self._refresh_history()
        self._refresh_demo_controls()

    def _ai_finished(self):
        self.ai_worker.deleteLater()
        self.ai_worker = None
        self._reset_motion()
        self.next_auto_at = monotonic() + self.AUTO_COOLDOWN
        if self.closing:
            if self.camera_worker is None:
                self.close()
            return
        self._refresh_ai_controls()

    def _reset_motion(self):
        self.previous_gray = None
        self.motion_hits = 0
        self.last_motion_sample = 0.0

    def _auto_toggled(self, enabled):
        self._reset_motion()
        if enabled:
            self.next_auto_at = monotonic() + 1.0
            if not self.recording and self.ai_worker is None:
                self.translation_hint.setText("Modo automático ativo. Faça o sinal diante da câmera.")
        elif not self.recording and self.ai_worker is None and self.ai_ready:
            self.translation_hint.setText("Modo manual. Clique em Traduzir sinal.")
        self._refresh_ai_controls()

    def start_recording(self):
        if (not self.ai_ready or self.ai_worker is not None or self.recording
                or self.camera_worker is None or not self.camera.live
                or not self.pause_button.isEnabled() or self.closing):
            return
        self.record_frames = []
        self.record_started = monotonic()
        self.last_sample = 0.0
        self.recording = True
        self.ai_status_text.setText("IA: gravando")
        self.translation_hint.setText("Gravando 3 segundos… Faça o sinal agora.")
        self.record_timer.start(int(self.RECORD_SECONDS * 1000))
        self._refresh_ai_controls()

    def _process_frame(self, frame):
        now = monotonic()
        if self.recording:
            if (len(self.record_frames) < int(self.RECORD_SECONDS * self.SAMPLE_FPS) + 1
                    and now - self.last_sample >= 1.0 / self.SAMPLE_FPS):
                scaled = frame.scaled(960, 720, Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation)
                self.record_frames.append(scaled)
                self.last_sample = now
            return
        if (not self.auto_checkbox.isChecked() or not self.ai_ready or self.ai_worker is not None
                or now < self.next_auto_at or now - self.last_motion_sample < 0.1):
            return
        self.last_motion_sample = now
        # Detecção aproximada de movimento, não de sinais: a interpretação é do Gemini.
        reduced = frame.scaled(160, 120, Qt.AspectRatioMode.IgnoreAspectRatio)
        gray = image_as_array(reduced, QImage.Format.Format_Grayscale8, 1)[:, :, 0]
        gray = cv2.GaussianBlur(gray, (5, 5), 0)
        if self.previous_gray is not None:
            diff = cv2.absdiff(self.previous_gray, gray)
            changed = np.count_nonzero(diff > 25) / diff.size
            self.motion_hits = self.motion_hits + 1 if changed > 0.04 else 0
        self.previous_gray = gray
        if self.motion_hits >= 2:
            self._reset_motion()
            self.start_recording()

    def _finish_recording(self):
        if not self.recording:
            return
        duration = monotonic() - self.record_started
        frames, self.record_frames = self.record_frames, []
        self.recording = False
        if len(frames) < 3:
            self.ai_status_text.setText("IA: conectada")
            self.translation_hint.setText("Poucos quadros capturados. Confira a câmera e tente novamente.")
            self.next_auto_at = monotonic() + self.AUTO_COOLDOWN
            self._refresh_ai_controls()
            return
        self.ai_status_text.setText("IA: traduzindo")
        self.translation_hint.setText("Enviando o vídeo e aguardando a tradução…")
        self._launch_ai(frames, duration)

    def _cancel_recording(self, message):
        if not self.recording:
            return
        self.record_timer.stop()
        self.recording = False
        self.record_frames.clear()
        self.ai_status_text.setText("IA: conectada" if self.ai_ready else "IA: não verificada")
        self.translation_hint.setText(message)
        self._refresh_ai_controls()

    def clear_demo(self):
        if self.recording or self.ai_worker is not None:
            return
        self.voice.stop()
        self.voice_info.setText("Leitura da frase pelo sistema")
        self.history.clear()
        self.translation_text.setText("Aguardando tradução...")
        self.translation_hint.setText("Clique em Traduzir sinal." if self.ai_ready else "Use Testar IA para conectar.")
        self.time_label.setText("—")
        self._refresh_history()
        self._refresh_demo_controls()

    def _refresh_demo_controls(self):
        state = self.voice.state()
        available = state != QTextToSpeech.State.Error
        playing = state in (QTextToSpeech.State.Speaking, QTextToSpeech.State.Synthesizing)
        self.voice_status_text.setText("Voz: local" if available else "Voz: indisponível")
        self.voice_button.setText("■  Parar" if playing else "▶  Reproduzir")
        self.voice_button.setEnabled(available and bool(self.history))
        self._refresh_ai_controls()

    def _voice_error(self, _reason, _message):
        self.voice_info.setText("Falha na reprodução. Confira as vozes instaladas no sistema.")

    def reproduce(self):
        if self.voice.state() in (QTextToSpeech.State.Speaking, QTextToSpeech.State.Synthesizing):
            self.voice.stop()
        elif self.history:
            self.voice_info.setText("Leitura da frase pelo sistema")
            self.voice.say(self.history[0][0])

    def show_settings(self):
        if self.camera_worker is not None:
            return
        options = ["Automática"] + [f"Dispositivo {index}" for index in range(10)]
        selected, confirmed = QInputDialog.getItem(
            self, "Configurações da câmera",
            "Seleção da câmera:", options, self.camera_index + 1, False
        )
        if confirmed:
            self.camera_index = options.index(selected) - 1
            self.settings.setValue("camera/selection", self.camera_index)
            self.camera_status_text.setText("Câmera: desligada")
            self.camera_info.setText(self._camera_selection_text())
            self.camera.show_placeholder("Câmera desligada\nClique em Iniciar para exibir a imagem.")

    def _camera_selection_text(self):
        if self.camera_index == -1:
            return "Automática • webcam do PC, câmera vinculada, DroidCam"
        return f"Dispositivo {self.camera_index} selecionado"

    def closeEvent(self, event):
        self.voice.stop()
        self.closing = True
        self._cancel_recording("Gravação cancelada.")
        if self.camera_worker is not None or self.ai_worker is not None:
            self.auto_checkbox.setChecked(False)
            if self.camera_worker is not None and not self.camera_worker.isInterruptionRequested():
                self.pause_camera()
            if self.ai_worker is not None:
                self.translation_hint.setText("Encerrando após a requisição em andamento…")
            self.centralWidget().setEnabled(False)
            event.ignore()
            return
        super().closeEvent(event)



def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)
    window = PonteWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
