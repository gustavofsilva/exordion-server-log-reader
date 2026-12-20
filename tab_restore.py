"""Locate the chat tabs and restore Server Log only when Default is selected."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class TabState:
    selected: str = "unknown"
    point: tuple[int, int] | None = None


def _white_text_fraction(image, bounds):
    import numpy as np

    left, top, right, bottom = bounds
    height, width = image.shape[:2]
    pixels = image[max(0, top):min(height, bottom), max(0, left):min(width, right), :3]
    if not pixels.size:
        return 0.0
    channels = pixels.astype(np.int16)
    white = (channels.min(axis=2) >= 200) & (channels.max(axis=2) - channels.min(axis=2) <= 25)
    return float(white.mean())


def identify_tabs(image, texts, boxes, scores=None):
    """Boxes are in client/frame pixels. Accept individual or merged OCR labels."""
    labels = {"default": [], "server": []}
    for index, (text, box) in enumerate(zip(texts, boxes)):
        if scores is not None and float(scores[index]) < 0.70:
            continue
        text = str(text).strip()
        # Do not mistake sentences in the log for the actual tab strip.
        if not re.fullmatch(r"(?:Default|Server\s*Log|Loot|Local\s*Chat|\s|[|:])+", text, re.IGNORECASE):
            continue
        left = min(float(p[0]) for p in box)
        right = max(float(p[0]) for p in box)
        top = int(min(float(p[1]) for p in box))
        bottom = int(max(float(p[1]) for p in box)) + 1
        for name, pattern in (("default", r"\bDefault\b"), ("server", r"\bServer\s*Log\b")):
            for match in re.finditer(pattern, text, re.IGNORECASE):
                x1 = int(left + (right - left) * match.start() / len(text))
                x2 = int(left + (right - left) * match.end() / len(text)) + 1
                labels[name].append((x1, top, x2, bottom))
    for default in labels["default"]:
        for server in labels["server"]:
            dx1, dy1, dx2, dy2 = default
            sx1, sy1, sx2, sy2 = server
            if not (sx1 >= dx2 - 5 and sx1 - dx2 < max(40, image.shape[1] * .06)):
                continue
            if abs((dy1 + dy2 - sy1 - sy2) / 2) > max(8, (dy2 - dy1) * .7):
                continue
            default_white = _white_text_fraction(image, default)
            server_white = _white_text_fraction(image, server)
            point = (round((sx1 + sx2) / 2), round((sy1 + sy2) / 2))
            if default_white >= .06 and server_white < .03:
                return TabState("default", point)
            if server_white >= .06 and default_white < .03:
                return TabState("server", point)
    return TabState()


def inspect_tabs(image, crop, ocr):
    import cv2

    height, width = image.shape[:2]
    # Tabs sit just above the selected message area; include a margin for DPI,
    # varying console heights and window sizes without scanning the game scene.
    x1 = max(0, int(width * (crop[0] / 100 - .025)))
    x2 = min(width, int(width * crop[2] / 100))
    y1 = max(int(height * .50), int(height * (crop[1] / 100 - .12)))
    y2 = min(height, int(height * (crop[1] / 100 + .035)))
    band = image[y1:y2, x1:x2, :3]
    if not band.size:
        return TabState()
    scale = 3
    result = ocr(cv2.resize(band, None, fx=scale, fy=scale), use_cls=False)
    if result is None or result.boxes is None or result.txts is None:
        return TabState()
    boxes = [[(float(p[0]) / scale + x1, float(p[1]) / scale + y1) for p in box]
             for box in result.boxes]
    return identify_tabs(image, result.txts, boxes, getattr(result, "scores", None))


class TabRestorer:
    def __init__(self, ocr, click, check_interval=3, cooldown=15):
        self.ocr = ocr
        self.click = click
        self.check_interval = check_interval
        self.cooldown = cooldown
        self.next_check = 0.0
        self.last_click = float("-inf")
        self.default_count = 0
        self.suppress_messages = False
        self.last_notice = ""

    def update(self, image, crop, now):
        """Return (read_messages, notice). At most one click per cooldown."""
        if now < self.next_check:
            return not self.suppress_messages, ""
        self.next_check = now + self.check_interval
        state = inspect_tabs(image, crop, self.ocr)
        notice = ""
        if state.selected == "server":
            self.default_count = 0
            if self.suppress_messages:
                notice = "Server Log selecionado; leitura retomada."
            self.suppress_messages = False
        elif state.selected == "default":
            self.default_count += 1
            self.suppress_messages = True
            notice = "Default selecionado; aguardando confirmar a troca para Server Log."
            if self.default_count >= 2 and now - self.last_click >= self.cooldown:
                self.last_click = now
                if self.click(state.point, (image.shape[1], image.shape[0])):
                    notice = "Default selecionado; clique enviado ao Server Log. Aguardando confirmação."
                else:
                    notice = "Não consegui clicar na aba. Deixe a janela do jogo visível, sem outras janelas por cima."
        else:
            self.default_count = 0
            if self.suppress_messages:
                notice = "Aguardando reconhecer a aba Server Log. Se necessário, selecione-a manualmente."
        if notice == self.last_notice:
            notice = ""
        elif notice:
            self.last_notice = notice
        return not self.suppress_messages, notice
