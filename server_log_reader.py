from __future__ import annotations

import ctypes
import argparse
import base64
import json
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, ttk
from alert_tracker import AlertTracker, RAID_PATTERN

ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
LOG_DIR = ROOT / "logs"
WHATSAPP_CONFIG = ROOT / "whatsapp.json"
DISCORD_CONFIG = ROOT / "discord.json"

try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except (AttributeError, OSError):
    pass


def send_whatsapp_alert(message: str, events: queue.Queue):
    try:
        config = json.loads(WHATSAPP_CONFIG.read_text(encoding="utf-8"))
        if not config.get("enabled", True):
            return
        sid = config["account_sid"].strip()
        token = config["auth_token"].strip()
        sender = config["from"].strip()
        recipient = config["to"].strip()
        if not all((sid, token, sender, recipient)):
            raise ValueError("Preencha account_sid, auth_token, from e to em whatsapp.json.")
        if not sender.startswith("whatsapp:") or not recipient.startswith("whatsapp:"):
            raise ValueError("Os campos from e to devem começar com whatsapp:+ e o número com código do país.")
        endpoint = f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json"
        fields = {"From": sender, "To": recipient}
        content_sid = config.get("content_sid", "").strip()
        if content_sid:
            fields["ContentSid"] = content_sid
            fields["ContentVariables"] = json.dumps({"1": message}, ensure_ascii=False)
        else:
            fields["Body"] = message
        body = urllib.parse.urlencode(fields).encode()
        credentials = base64.b64encode(f"{sid}:{token}".encode()).decode()
        request = urllib.request.Request(endpoint, data=body, headers={"Authorization": f"Basic {credentials}"})
        with urllib.request.urlopen(request, timeout=15) as response:
            response.read()
        events.put(("whatsapp", "Aviso WhatsApp enviado."))
    except FileNotFoundError:
        events.put(("whatsapp_setup", "Alerta detectado. Configure whatsapp.json para habilitar o WhatsApp."))
    except Exception as exc:
        events.put(("alert_error", f"Falha ao enviar WhatsApp: {type(exc).__name__}. Verifique a configuração."))


def validate_discord_webhook(url):
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc != "discord.com"
            or not re.fullmatch(r"/api(?:/v\d+)?/webhooks/\d+/[\w-]+", parsed.path)):
        raise ValueError("Cole a URL do webhook do Discord (https://discord.com/api/webhooks/…).")


def extract_server_name(window_title: str) -> str:
    names = re.findall(r"\(([^()]*)\)", window_title)
    return names[-1].strip() if names else ""


def discord_payloads(message: str, server: str = ""):
    """Use native embed colors, supported by Discord desktop and mobile."""
    color = None
    if re.search(r"\bboss\s*raid\b", message, re.IGNORECASE):
        color = 0xE74C3C
    elif re.search(r"\belite\s*raid\b", message, re.IGNORECASE):
        color = 0x2ECC71
    tag_pattern = r"\[(?:elite|boss)\s*raid\]"
    formatted = re.sub(tag_pattern, lambda match: f"**{match.group()}**",
                       message, flags=re.IGNORECASE)
    # Keep highlighted labels together at Discord's 4096-character embed limit.
    tokens = re.finditer(r"\*\*" + tag_pattern + r"\*\*|[\s\S]", formatted, re.IGNORECASE)
    parts, length = [], 0
    for token in tokens:
        value = token.group()
        if length + len(value) > 4096:
            yield _discord_embed_payload("".join(parts), server, color)
            parts, length = [], 0
        parts.append(value)
        length += len(value)
    if parts:
        yield _discord_embed_payload("".join(parts), server, color)


def _discord_embed_payload(description, server, color):
    embed = {"description": description}
    if server:
        embed["title"] = server[:256]
    if color is not None:
        embed["color"] = color
    return {"embeds": [embed], "allowed_mentions": {"parse": []}}


def send_discord_alert(message: str, events: queue.Queue, server: str = ""):
    try:
        config = json.loads(DISCORD_CONFIG.read_text(encoding="utf-8"))
        if not config.get("enabled", True):
            return
        url = config["webhook_url"].strip()
        validate_discord_webhook(url)
        parsed = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(parsed.query)
        query["wait"] = ["true"]
        url = urllib.parse.urlunsplit(parsed._replace(query=urllib.parse.urlencode(query, doseq=True)))
        for payload in discord_payloads(message, server):
            request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"),
                                             headers={"Content-Type": "application/json", "User-Agent": "ExordionLogReader/1.0"})
            with urllib.request.urlopen(request, timeout=15) as response:
                response.read()
        events.put(("discord", "Aviso Discord enviado."))
    except Exception as exc:
        # Network exceptions may include the webhook token in their URL.
        events.put(("alert_error", f"Falha ao enviar Discord: {type(exc).__name__}. Verifique o webhook e a conexão."))


def send_alerts(message: str, events: queue.Queue, server: str = ""):
    configured = False
    whatsapp_message = f"{server}\n{message}" if server else message
    for path, sender, args in (
        (WHATSAPP_CONFIG, send_whatsapp_alert, (whatsapp_message, events)),
        (DISCORD_CONFIG, send_discord_alert, (message, events, server)),
    ):
        if path.exists():
            configured = True
            threading.Thread(target=sender, args=args, daemon=True).start()
    if not configured:
        events.put(("alert_error", "Raid detectado. Configure um canal no botão Alertas…"))


def exordion_windows() -> list[str]:
    user32 = ctypes.windll.user32
    titles: list[str] = []
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def visit(hwnd, _):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        title = buffer.value.strip()
        if is_game_window_title(title) and title not in titles:
            titles.append(title)
        return True

    user32.EnumWindows(callback_type(visit), 0)
    return sorted(titles)


def is_game_window_title(title):
    lowered = title.casefold()
    return ("exordion" in lowered and "leitor do server log" not in lowered
            and not re.search(r"(?:discord|google chrome|microsoft edge|mozilla firefox|brave|opera)\s*$", lowered))


def capture_client_area(title: str):
    user32 = ctypes.windll.user32
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    match = {"hwnd": None}

    def visit(hwnd, _):
        length = user32.GetWindowTextLengthW(hwnd)
        if not length:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        if buffer.value.strip() == title:
            match["hwnd"] = hwnd
            return False
        return True

    user32.EnumWindows(callback_type(visit), 0)
    hwnd = match["hwnd"]
    if not hwnd:
        raise RuntimeError("Não encontrei a janela selecionada. Atualize a lista de janelas.")

    class Rect(ctypes.Structure):
        _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                    ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

    class Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    rect = Rect()
    origin = Point(0, 0)
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)) or not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        raise RuntimeError("Não consegui localizar a área de jogo da janela.")
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width <= 0 or height <= 0:
        raise RuntimeError("A janela do Exordion está minimizada ou sem área visível.")
    return origin.x, origin.y, width, height


class Reader:
    def __init__(self, title: str, crop: tuple[int, int, int, int], interval: float,
                 events: queue.Queue, backend="auto", restore_tab=True):
        self.title = title
        self.crop = crop
        self.interval = interval
        self.events = events
        self.backend = backend
        self.restore_tab = restore_tab
        self.control = None
        self.process = None
        self.stop_requested = threading.Event()
        self.ready = threading.Event()
        self.capture_paused = threading.Event()
        self.failure = None
        self.alert_tracker = AlertTracker()
        self.lock = threading.Lock()
        LOG_DIR.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        safe_title = "".join(c if c.isalnum() or c in "-_ " else "_" for c in title).strip()
        self.log_path = LOG_DIR / f"Server-Log-{safe_title}-{stamp}.txt"

    def start(self):
        threading.Thread(target=self._run, name="ExordionServerLogReader", daemon=True).start()

    def stop(self):
        self.stop_requested.set()
        # Imports, model loading and native capture startup may not read stdin.
        # Terminate the isolated worker so stopping always works at those stages.
        if self.process and self.process.poll() is None:
            try:
                self.process.terminate()
            except OSError:
                pass

    def _watch_startup(self):
        deadline = time.monotonic() + 120
        while self.process.poll() is None:
            if self.stop_requested.wait(0.25):
                self.stop()
                return
            if self.ready.is_set():
                return
            if self.capture_paused.is_set():
                deadline = time.monotonic() + 120
                continue
            if time.monotonic() >= deadline:
                self.failure = (
                    "A inicialização não concluiu em 120 segundos. "
                    "Deixe o jogo aberto e sem minimizar. Consulte o diagnóstico em "
                    f"{self.log_path.with_suffix('.diagnostic.txt')}"
                )
                self.process.terminate()
                return

    def _run(self):
        try:
            crop = ",".join(str(value) for value in self.crop)
            worker_path = ROOT / "server_log_worker.py"
            worker_command = ([sys.executable] if getattr(sys, "frozen", False)
                              else [sys.executable, "-u", str(worker_path)])
            worker_args = ["--worker", self.title, crop, str(self.interval), "--backend", self.backend]
            if self.restore_tab:
                worker_args.append("--restore-tab")
            self.process = subprocess.Popen(
                worker_command + worker_args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            threading.Thread(target=self._watch_startup, daemon=True).start()
            for raw_line in self.process.stdout:
                line = raw_line.rstrip("\r\n")
                if not line.startswith("@@EVENT@@"):
                    with self.log_path.with_suffix('.diagnostic.txt').open('a', encoding='utf-8') as diagnostic:
                        diagnostic.write(line + '\n')
                    if line.strip() and not self.ready.is_set():
                        self.events.put(("loading", line[-600:]))
                    continue
                try:
                    kind, value = json.loads(line[len("@@EVENT@@"):])
                except (ValueError, TypeError):
                    continue
                if kind == "visible":
                    latest = self.alert_tracker.update(value)
                    if latest:
                        send_alerts(latest, self.events, server=extract_server_name(self.title))
                elif kind == "line":
                    self._write_new_message(value)
                else:
                    if kind == "capture_paused":
                        self.capture_paused.set()
                    elif kind == "capture_resumed":
                        self.capture_paused.clear()
                    if kind == "baseline":
                        self.ready.set()
                    if kind == "started":
                        value = str(self.log_path)
                    self.events.put((kind, value))
            code = self.process.wait()
            if self.stop_requested.is_set():
                self.events.put(("stopped", "Leitura encerrada."))
            elif self.failure:
                self.events.put(("error", self.failure))
            elif code:
                self.events.put(("error", f"Processo de captura terminou com código {code}."))
        except Exception as exc:
            self.events.put(("error", str(exc)))

    def _write_new_message(self, text):
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self.lock, self.log_path.open("a", encoding="utf-8") as log:
            log.write(f"[{stamp}] {text}\n")
        self.events.put(("line", text))

class App:
    def __init__(self, root):
        self.root = root
        self.root.title("Leitor do Server Log — Exordion")
        self.root.geometry("660x430")
        self.events: queue.Queue = queue.Queue()
        self.reader = None
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self.refresh_windows()
        self.root.after(200, self._drain_events)

    def _build(self):
        pad = {"padx": 10, "pady": 5}
        frame = ttk.Frame(self.root, padding=10)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="Janela do jogo:").grid(row=0, column=0, sticky="w", **pad)
        self.window_var = tk.StringVar()
        self.window_box = ttk.Combobox(frame, textvariable=self.window_var, state="readonly", width=58)
        self.window_box.grid(row=0, column=1, sticky="ew", **pad)
        ttk.Button(frame, text="Atualizar", command=self.refresh_windows).grid(row=0, column=2, **pad)

        ttk.Label(frame, text="Área do Server Log (%) — esquerda, topo, direita, base:").grid(
            row=1, column=0, columnspan=2, sticky="w", **pad)
        self.crop_vars = [tk.StringVar(value=value) for value in ("18.5", "87", "81", "98")]
        crop_frame = ttk.Frame(frame)
        crop_frame.grid(row=2, column=0, columnspan=3, sticky="w", **pad)
        for label, var in zip(("Esq.", "Topo", "Dir.", "Base"), self.crop_vars):
            ttk.Label(crop_frame, text=label).pack(side="left", padx=(0, 4))
            ttk.Entry(crop_frame, textvariable=var, width=5).pack(side="left", padx=(0, 12))
        ttk.Button(frame, text="Selecionar área…", command=self.select_area).grid(
            row=2, column=2, sticky="w", **pad)

        ttk.Label(frame, text="Intervalo de leitura (segundos):").grid(row=3, column=0, sticky="w", **pad)
        self.interval_var = tk.StringVar(value="1.0")
        ttk.Entry(frame, textvariable=self.interval_var, width=8).grid(row=3, column=1, sticky="w", **pad)
        self.desktop_mode = tk.BooleanVar(value=False)
        ttk.Checkbutton(frame, text="Modo VM / tela", variable=self.desktop_mode).grid(row=3, column=2, **pad)

        buttons = ttk.Frame(frame)
        buttons.grid(row=4, column=0, columnspan=3, sticky="w", **pad)
        self.start_button = ttk.Button(buttons, text="Iniciar leitura", command=self.start)
        self.start_button.pack(side="left", padx=(0, 8))
        self.stop_button = ttk.Button(buttons, text="Parar", command=self.stop, state="disabled")
        self.stop_button.pack(side="left")
        ttk.Button(buttons, text="Alertas…", command=self.configure_alerts).pack(side="left", padx=8)
        self.restore_tab_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(buttons, text="Restaurar Server Log", variable=self.restore_tab_var).pack(side="left", padx=8)

        self.status = tk.StringVar(value="Selecione a janela e deixe o Server Log aberto no jogo.")
        ttk.Label(frame, textvariable=self.status, wraplength=620).grid(
            row=5, column=0, columnspan=3, sticky="w", **pad)
        self.progress = ttk.Progressbar(frame, mode="indeterminate")
        self.progress.grid(row=6, column=0, columnspan=3, sticky="ew", **pad)
        self.progress.grid_remove()
        self.output = tk.Text(frame, height=12, wrap="word", state="disabled")
        self.output.grid(row=7, column=0, columnspan=3, sticky="nsew", **pad)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(7, weight=1)

    def _set_loading(self, loading):
        if loading:
            self.progress.grid()
            self.progress.start(15)
        else:
            self.progress.stop()
            self.progress.grid_remove()

    def configure_alerts(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Alertas de Boss Raid / Elite Raid / transferred")
        dialog.transient(self.root)
        notebook = ttk.Notebook(dialog)
        notebook.pack(fill="both", expand=True, padx=12, pady=12)
        specs = (
            ("Discord", DISCORD_CONFIG, (("webhook_url", "URL do webhook", True),)),
            ("WhatsApp (Twilio)", WHATSAPP_CONFIG, (
                ("account_sid", "Account SID", False), ("auth_token", "Auth Token", True),
                ("from", "Remetente (whatsapp:+…)", False), ("to", "Destino (whatsapp:+…)", False),
                ("content_sid", "Content SID (opcional)", False))),
        )
        for name, path, fields in specs:
            tab = ttk.Frame(notebook, padding=12)
            notebook.add(tab, text=name)
            try:
                config = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                config = {}
            enabled = tk.BooleanVar(value=config.get("enabled", bool(config)))
            ttk.Checkbutton(tab, text="Habilitar este canal", variable=enabled).pack(anchor="w")
            variables = {}
            for key, label, secret in fields:
                ttk.Label(tab, text=label).pack(anchor="w", pady=(8, 2))
                var = tk.StringVar(value=config.get(key, ""))
                ttk.Entry(tab, textvariable=var, show="*" if secret else "", width=65).pack(fill="x")
                variables[key] = var
            hint = ("No Discord: configurações do canal → Integrações → Webhooks → Novo webhook → Copiar URL."
                    if path == DISCORD_CONFIG else "Use uma conta Twilio habilitada para WhatsApp. Templates aprovados exigem Content SID.")
            ttk.Label(tab, text=hint, wraplength=460).pack(anchor="w", pady=10)

            def save(test=False, path=path, enabled=enabled, variables=variables):
                try:
                    values = {key: var.get().strip() for key, var in variables.items()}
                    values["enabled"] = enabled.get()
                    if values["enabled"]:
                        if path == DISCORD_CONFIG:
                            validate_discord_webhook(values["webhook_url"])
                        elif not all(values[key] for key in ("account_sid", "auth_token", "from", "to")):
                            raise ValueError("Preencha SID, token, remetente e destino.")
                    if test and not values["enabled"]:
                        raise ValueError("Habilite o canal para testar.")
                    path.write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
                    self._append("[alertas] Configuração salva.")
                    if test:
                        sender = send_discord_alert if path == DISCORD_CONFIG else send_whatsapp_alert
                        server = extract_server_name(self.window_var.get())
                        message = f"{datetime.now():%H:%M} [Elite Raid] Teste de alerta do leitor."
                        args = ((message, self.events, server) if path == DISCORD_CONFIG
                                else (f"{server}\n{message}" if server else message, self.events))
                        threading.Thread(target=sender, args=args, daemon=True).start()
                except Exception as exc:
                    messagebox.showerror("Alertas", str(exc), parent=dialog)

            buttons = ttk.Frame(tab)
            buttons.pack(anchor="w")
            ttk.Button(buttons, text="Salvar", command=save).pack(side="left")
            ttk.Button(buttons, text="Salvar e enviar teste", command=lambda save=save: save(True)).pack(side="left", padx=8)

    def refresh_windows(self):
        titles = exordion_windows()
        self.window_box["values"] = titles
        if titles and self.window_var.get() not in titles:
            self.window_var.set(titles[0])
        if not titles:
            self.status.set("Nenhuma janela Exordion encontrada.")

    def select_area(self):
        title = self.window_var.get().strip()
        if not title:
            messagebox.showerror("Selecionar área", "Selecione primeiro uma janela Exordion.")
            return
        self.status.set("Capturando a janela do jogo para selecionar a região…")
        self.root.withdraw()

        def capture_later():
            try:
                client_left, client_top, client_width, client_height = capture_client_area(title)
                self._show_area_selector(client_left, client_top, client_width, client_height)
            except Exception as exc:
                self.root.deiconify()
                self.status.set(str(exc))
                messagebox.showerror("Selecionar área", str(exc))

        self.root.after(500, capture_later)

    def _show_area_selector(self, client_left, client_top, client_width, client_height):
        dialog = tk.Toplevel(self.root)
        user32 = ctypes.windll.user32
        virtual_left = user32.GetSystemMetrics(76)
        virtual_top = user32.GetSystemMetrics(77)
        virtual_width = user32.GetSystemMetrics(78)
        virtual_height = user32.GetSystemMetrics(79)
        dialog.overrideredirect(True)
        dialog.geometry(f"{virtual_width}x{virtual_height}{virtual_left:+d}{virtual_top:+d}")
        dialog.attributes("-topmost", True)
        dialog.attributes("-alpha", 0.18)
        dialog.configure(bg="#000000", cursor="crosshair")
        dialog.update_idletasks()
        display_width, display_height = virtual_width, virtual_height
        canvas = tk.Canvas(dialog, width=display_width, height=display_height,
                           bg="#000000", highlightthickness=0, cursor="crosshair")
        canvas.pack(fill="both", expand=True)
        canvas.create_text(20, 20, anchor="nw", fill="#ffffff",
                           text="Arraste sobre o Server Log. Esc cancela.", font=("Segoe UI", 16, "bold"))
        selection = {"start": None, "rect": None, "box": None}

        def on_press(event):
            x, y = max(0, min(display_width, event.x)), max(0, min(display_height, event.y))
            selection["start"] = (x, y)
            if selection["rect"]:
                canvas.delete(selection["rect"])
            selection["rect"] = canvas.create_rectangle(x, y, x, y, outline="#00ff66", width=2)

        def on_drag(event):
            if selection["start"] is None:
                return
            x, y = max(0, min(display_width, event.x)), max(0, min(display_height, event.y))
            x0, y0 = selection["start"]
            canvas.coords(selection["rect"], x0, y0, x, y)

        def on_release(event):
            if selection["start"] is None:
                return
            x, y = max(0, min(display_width, event.x)), max(0, min(display_height, event.y))
            x0, y0 = selection["start"]
            selection["box"] = (min(x0, x), min(y0, y), max(x0, x), max(y0, y))

        canvas.bind("<Button-1>", on_press)
        canvas.bind("<B1-Motion>", on_drag)
        canvas.bind("<ButtonRelease-1>", on_release)

        def use_area():
            box = selection["box"]
            if not box or box[2] - box[0] < 8 or box[3] - box[1] < 8:
                messagebox.showinfo("Selecionar área", "Arraste para marcar a região das mensagens.", parent=dialog)
                return
            x1, y1 = virtual_left + box[0], virtual_top + box[1]
            x2, y2 = virtual_left + box[2], virtual_top + box[3]
            x1, x2 = max(x1, client_left), min(x2, client_left + client_width)
            y1, y2 = max(y1, client_top), min(y2, client_top + client_height)
            if x2 <= x1 or y2 <= y1:
                messagebox.showinfo("Selecionar área", "Marque uma região dentro da janela do Exordion.", parent=dialog)
                return
            self.crop_vars[0].set(f"{(x1 - client_left) / client_width * 100:.2f}")
            self.crop_vars[1].set(f"{(y1 - client_top) / client_height * 100:.2f}")
            self.crop_vars[2].set(f"{(x2 - client_left) / client_width * 100:.2f}")
            self.crop_vars[3].set(f"{(y2 - client_top) / client_height * 100:.2f}")
            self.status.set("Área definida. Clique em Iniciar leitura para acompanhar somente essa região.")
            dialog.destroy()
            self.root.deiconify()

        dialog.bind("<Escape>", lambda _event: (dialog.destroy(), self.root.deiconify()))
        canvas.bind("<ButtonRelease-1>", lambda event: (on_release(event), use_area()))

    def start(self):
        try:
            title = self.window_var.get().strip()
            if not title:
                raise ValueError("Selecione uma janela Exordion.")
            if not is_game_window_title(title):
                raise ValueError("Selecione a janela do jogo Exordion, não a do Discord ou navegador.")
            crop = tuple(float(var.get()) for var in self.crop_vars)
            if not (0 <= crop[0] < crop[2] <= 100 and 0 <= crop[1] < crop[3] <= 100):
                raise ValueError("A área precisa estar em porcentagens válidas (0 a 100).")
            interval = float(self.interval_var.get())
            if interval < 0.25:
                raise ValueError("Use um intervalo de pelo menos 0,25 segundo.")
            self.reader = Reader(title, crop, interval, self.events,
                                 backend="desktop" if self.desktop_mode.get() else "auto",
                                 restore_tab=self.restore_tab_var.get())
            self.reader.start()
            self.status.set("Iniciando; o OCR pode levar um pouco na primeira vez.")
            self._set_loading(True)
            self.start_button.configure(state="disabled")
            self.stop_button.configure(state="normal")
        except Exception as exc:
            messagebox.showerror("Leitor do Server Log", str(exc))

    def stop(self):
        self._set_loading(False)
        if self.reader:
            self.reader.stop()
        self.stop_button.configure(state="disabled")

    def close(self):
        if self.reader:
            self.reader.stop()
        self.root.destroy()

    def _append(self, text):
        self.output.configure(state="normal")
        self.output.insert("end", text + "\n")
        self.output.see("end")
        self.output.configure(state="disabled")

    def _drain_events(self):
        while True:
            try:
                kind, value = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "started":
                self._set_loading(False)
                self.status.set(f"Lendo em segundo plano. Arquivo: {value}")
                self._append(f"[iniciado] Salvando em {value}")
            elif kind == "loading":
                self.status.set(value)
            elif kind in ("capture_mode", "capture_paused", "capture_resumed", "tab_status"):
                self._append(f"[captura] {value}")
                self.status.set(value)
                if kind == "capture_paused":
                    self._set_loading(False)
            elif kind == "line":
                self._append(value)
            elif kind == "baseline":
                self._set_loading(False)
                self.status.set(value)
            elif kind in ("whatsapp", "whatsapp_setup", "discord", "alert_error"):
                self.status.set(value)
                self._append(f"[{kind}] {value}")
            elif kind == "error":
                self._set_loading(False)
                self.status.set(f"Erro: {value}")
                self._append(f"[erro] {value}")
                self.start_button.configure(state="normal")
                self.stop_button.configure(state="disabled")
            elif kind in ("closed", "stopped"):
                self._set_loading(False)
                self.status.set(value)
                self.start_button.configure(state="normal")
                self.stop_button.configure(state="disabled")
        self.root.after(200, self._drain_events)


if __name__ == "__main__":
    if len(sys.argv) >= 5 and sys.argv[1] == "--worker":
        from server_log_worker import run
        parser = argparse.ArgumentParser()
        parser.add_argument("--worker", nargs=3)
        parser.add_argument("--backend", choices=("auto", "desktop"), default="auto")
        parser.add_argument("--restore-tab", action="store_true")
        args = parser.parse_args()
        run(args.worker[0], args.worker[1], float(args.worker[2]), args.backend, args.restore_tab)
    else:
        window = tk.Tk()
        App(window)
        window.mainloop()
