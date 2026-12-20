from __future__ import annotations

import argparse
import faulthandler
import json
import queue
import sys
import time
from collections import Counter


def emit(kind, value=""):
    print("@@EVENT@@" + json.dumps([kind, value], ensure_ascii=False), flush=True)


def run(title: str, crop_text: str, interval: float, backend="auto", restore_tab=False):
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    faulthandler.dump_traceback_later(30, repeat=True)
    # Blocking stdin readers can deadlock NumPy initialization on Windows.
    emit("loading", "Carregando OCR/captura no processo separado.")
    try:
        import cv2
        import numpy as np
        from rapidocr import RapidOCR
        from screen_capture import grab_client, click_server_tab
        from tab_restore import TabRestorer

        crop = tuple(float(value) for value in crop_text.split(","))
        if len(crop) != 4:
            raise ValueError("Recorte invalido; sao necessarias quatro porcentagens.")
        ocr = RapidOCR(params={
            "EngineConfig.onnxruntime.intra_op_num_threads": 2,
            "EngineConfig.onnxruntime.inter_op_num_threads": 1,
        })
        emit("loading", "Carregando modelos OCR e verificando o reconhecimento...")
        ocr(np.zeros((64, 320, 3), dtype=np.uint8))
        previous_visible = None
        frames = queue.Queue(maxsize=1)
        desktop = backend == "desktop"
        control = None
        paused = False
        tab_restorer = TabRestorer(
            ocr, lambda point, size: click_server_tab(title, point, size, desktop=desktop)
        ) if restore_tab else None

        def fallback():
            emit("capture_mode", "Modo compativel de tela ativo. Mantenha o jogo visivel, sem janelas por cima, e a sessao Windows/VM ativa.")

        if not desktop:
            try:
                from windows_capture import WindowsCapture
                capture = WindowsCapture(cursor_capture=False, draw_border=None,
                                         minimum_update_interval=500, window_name=title)

                @capture.event
                def on_frame_arrived(frame, capture_control):
                    # Copy native memory; keep OCR out of the graphics callback.
                    try:
                        frames.get_nowait()
                    except queue.Empty:
                        pass
                    frames.put_nowait(frame.frame_buffer.copy())

                @capture.event
                def on_closed():
                    pass

                emit("loading", "OCR pronto. Conectando a janela do Exordion...")
                control = capture.start_free_threaded()
            except Exception:
                desktop = True
        if desktop:
            fallback()

        while True:
            scan_start = time.monotonic()
            if desktop:
                try:
                    image = grab_client(title)
                except OSError:
                    if not paused:
                        emit("capture_paused", "Captura pausada: o Windows não forneceu a imagem da tela. Mantenha a sessão da VM/RDP ativa e desbloqueada. Tentando novamente a cada 3 segundos; alertas ficam indisponíveis enquanto não houver imagem.")
                    paused = True
                    time.sleep(3)
                    continue
                if paused:
                    emit("capture_resumed", "Captura retomada; leitura do Server Log ativa.")
                    paused = False
            else:
                try:
                    image = frames.get(timeout=8)
                except queue.Empty:
                    if previous_visible is not None and not control.is_finished():
                        continue
                    # Some VMs expose WGC without ever delivering frames.
                    desktop = True
                    fallback()
                    continue
            if tab_restorer is not None:
                read_messages, notice = tab_restorer.update(image, crop, time.monotonic())
                if notice:
                    emit("tab_status", notice)
                if not read_messages:
                    time.sleep(max(.25, interval - (time.monotonic() - scan_start)))
                    continue
            height, width = image.shape[:2]
            left, top, right, bottom = crop
            x1, y1 = int(width * left / 100), int(height * top / 100)
            x2, y2 = int(width * right / 100), int(height * bottom / 100)
            region = cv2.cvtColor(image[y1:y2, x1:x2], cv2.COLOR_BGRA2BGR)
            result = ocr(region)
            lines = []
            if result is not None and result.boxes is not None and result.txts is not None:
                for box, recognized in zip(result.boxes, result.txts):
                    text = " ".join(str(recognized).split())
                    if text:
                        y = sum(point[1] for point in box) / len(box)
                        lines.append((y, text))
            lines.sort(key=lambda item: item[0])
            emit("visible", [text for _, text in lines])
            current = Counter(text for _, text in lines)
            if previous_visible is None:
                emit("started", "Captura iniciada.")
                emit("baseline", "Server Log reconhecido; aguardando mensagens novas.")
                faulthandler.cancel_dump_traceback_later()
            else:
                old = previous_visible.copy()
                for _, text in lines:
                    if old[text] > 0:
                        old[text] -= 1
                    else:
                        emit("line", text)
            previous_visible = current
            time.sleep(max(0, interval - (time.monotonic() - scan_start)))
    except Exception as exc:
        emit("error", f"{type(exc).__name__}: {exc}")
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", nargs=3, metavar=("WINDOW_TITLE", "CROP", "INTERVAL"))
    parser.add_argument("--backend", choices=("auto", "desktop"), default="auto")
    parser.add_argument("--restore-tab", action="store_true")
    args = parser.parse_args()
    if args.worker:
        try:
            run(args.worker[0], args.worker[1], float(args.worker[2]), args.backend, args.restore_tab)
        except Exception:
            sys.exit(1)
