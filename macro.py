# -*- coding: utf-8 -*-
"""
Macro para minigame de ritmo (estilo Guitar Hero) no Roblox.

Como funciona
-------------
Para cada pista (E, D, J, K) o macro olha uma faixa fina de pixels logo ACIMA
do botao. Quando a cor da nota daquela pista entra nessa faixa, ele aperta a
tecla; quando a nota sai, ele solta (assim notas longas tambem funcionam).
Cada pista e verificada separadamente, entao as cores podem ate ser iguais.

Uso
---
  python macro.py calibrar      -> tira um print do jogo e voce clica nas pistas e nas notas
  python macro.py               -> roda o macro
  python macro.py --debug       -> roda o macro mostrando uma janela com o que esta sendo detectado

Atalhos (globais, funcionam com o jogo em foco)
-----------------------------------------------
  F6        liga / pausa o macro (ele comeca pausado)
  F7        fecha o macro (salva o ajuste de tempo no config.json)
  + / -     aperta mais cedo / mais tarde. O "-" soma 10 ms de atraso; o "+" tira o atraso
            e, se ja estiver em 0, sobe a faixa 2px. A faixa nunca desce para cima do botao.
  F8        (so na calibracao) tira o print da tela

Caixinha ON/OFF
---------------
Enquanto o macro roda aparece uma caixinha na tela: VERDE = ON, VERMELHA = OFF.
Arraste com o mouse para mudar de lugar (a posicao fica salva). Ela nao rouba o
foco do jogo. Para esconder, coloque "mostrar_caixinha": false no config.json.

O contador de fps fica em ~60 (ou na taxa do seu monitor): e o maximo que o Windows
entrega, e o jogo tambem so muda a tela nessa taxa, entao nenhum quadro e perdido.

Ajustes do config.json
----------------------
  largura_faixa          largura (px) da faixa de deteccao (calculada na calibracao)
  altura_faixa           altura (px) da faixa de deteccao
  antecipacao_px         sobe a faixa = aperta antes. Negativo desce (cuidado para nao encostar no botao)
  atraso_ms              espera X ms depois de detectar a nota antes de apertar
  tolerancia             diferenca maxima por canal RGB (0-255) para um pixel contar como "cor da nota"
  fracao_minima          fracao de uma linha da faixa que precisa ter a cor da nota (0-1)
  linhas_minimas         quantas linhas da faixa precisam ter a nota para contar como detectada
  segurar_min_ms         tempo minimo que a tecla fica apertada
  segurar_max_ms         seguranca: solta a tecla se a pista ficar "acesa" por mais tempo que isso
  somente_com_roblox_em_foco   so aperta teclas se a janela ativa for o Roblox
"""
import argparse
import ctypes
import json
import os
import sys
import time
from collections import deque
from ctypes import wintypes

try:
    import cv2
    import mss
    import numpy as np
except ImportError as e:
    print(f"Falta a biblioteca '{e.name}'. Instale com:\n  pip install mss numpy opencv-python")
    sys.exit(1)

# Coordenadas em pixels reais da tela, mesmo com escala do Windows (125%, 150%...)
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

def abrir_captura():
    # mss >= 10 usa mss.MSS; versoes antigas so tem mss.mss
    return mss.MSS() if hasattr(mss, "MSS") else mss.mss()


PASTA = os.path.dirname(os.path.abspath(__file__))
CONFIG_PADRAO = os.path.join(PASTA, "config.json")
TECLAS_PADRAO = ["E", "D", "J", "K"]
FONTE = cv2.FONT_HERSHEY_SIMPLEX

PADRAO = {
    "pistas": [],
    "largura_faixa": 50,
    "altura_faixa": 10,
    "antecipacao_px": 0,
    "atraso_ms": 0,
    "tolerancia": 40,
    "fracao_minima": 0.5,
    "linhas_minimas": 2,
    "segurar_min_ms": 40,
    "segurar_max_ms": 3000,
    "somente_com_roblox_em_foco": True,
    "mostrar_caixinha": True,
    "caixinha_x": 20,
    "caixinha_y": 120,
}

# ----------------------------------------------------------------------------
# Windows: teclado (SendInput com scancode, que o Roblox aceita) e atalhos
# ----------------------------------------------------------------------------
user32 = ctypes.WinDLL("user32", use_last_error=True)

VK_F6, VK_F7, VK_F8 = 0x75, 0x76, 0x77
VK_ADD, VK_SUBTRACT, VK_OEM_PLUS, VK_OEM_MINUS = 0x6B, 0x6D, 0xBB, 0xBD
VK_MENU = 0x12

INPUT_KEYBOARD = 1
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _UNIAO(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _UNIAO)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
user32.VkKeyScanW.restype = ctypes.c_short
user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
user32.MapVirtualKeyW.restype = wintypes.UINT
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
user32.FindWindowW.restype = wintypes.HWND
user32.SetForegroundWindow.argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_size_t]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = wintypes.LONG
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LONG]
user32.SetWindowLongW.restype = wintypes.LONG
GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

VK_NOMES = {"SPACE": 0x20, "ESPACO": 0x20, "ENTER": 0x0D, "TAB": 0x09, "SHIFT": 0x10,
            "CTRL": 0x11, "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25, "RIGHT": 0x27}
VK_ESTENDIDAS = {0x25, 0x26, 0x27, 0x28}


def scancode_da_tecla(nome):
    """'E' -> (scancode, estendida). Aceita letras, numeros e os nomes em VK_NOMES."""
    nome = str(nome).strip()
    if nome.upper() in VK_NOMES:
        vk = VK_NOMES[nome.upper()]
    elif len(nome) == 1:
        r = user32.VkKeyScanW(nome.lower())
        if r == -1:
            raise ValueError(f"Tecla desconhecida: {nome!r}")
        vk = r & 0xFF
    else:
        raise ValueError(f"Tecla desconhecida: {nome!r}")
    sc = user32.MapVirtualKeyW(vk, 0)  # MAPVK_VK_TO_VSC
    if not sc:
        raise ValueError(f"Sem scancode para a tecla {nome!r}")
    return sc, vk in VK_ESTENDIDAS


def enviar_tecla(scan, estendida, soltar):
    flags = KEYEVENTF_SCANCODE
    if estendida:
        flags |= KEYEVENTF_EXTENDEDKEY
    if soltar:
        flags |= KEYEVENTF_KEYUP
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.ki = KEYBDINPUT(0, scan, flags, 0, 0)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


class Atalhos:
    """Detecta o momento em que uma tecla e apertada (borda de subida), em qualquer janela."""

    def __init__(self):
        self.antes = {}

    def apertou(self, *vks):
        resultado = False
        for vk in vks:
            agora = bool(user32.GetAsyncKeyState(vk) & 0x8000)
            if agora and not self.antes.get(vk, False):
                resultado = True
            self.antes[vk] = agora
        return resultado


def titulo_janela_ativa():
    hwnd = user32.GetForegroundWindow()
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def trazer_para_frente(titulo):
    hwnd = user32.FindWindowW(None, titulo)
    if hwnd:
        # Um toque no ALT libera o SetForegroundWindow (o Windows bloqueia roubar o foco)
        user32.keybd_event(VK_MENU, 0, 0, 0)
        user32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)


class Caixinha:
    """Caixinha sempre por cima de tudo: VERDE = ON, VERMELHA = OFF. Arraste para mover."""

    VERDE, VERMELHO = "#1fa83d", "#d62828"

    def __init__(self, x, y):
        import tkinter as tk
        janela_anterior = user32.GetForegroundWindow()
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.overrideredirect(True)          # sem borda / barra de titulo
        self.root.attributes("-topmost", True)    # sempre por cima
        self.label = tk.Label(self.root, text="OFF", width=5, font=("Segoe UI", 14, "bold"),
                              fg="white", bg=self.VERMELHO, padx=6, pady=2, cursor="fleur")
        self.label.pack()
        self.root.geometry(f"+{int(x)}+{int(y)}")
        self.label.bind("<ButtonPress-1>", self._inicio_arrasto)
        self.label.bind("<B1-Motion>", self._arrastar)
        self.root.update_idletasks()
        # Nao rouba o foco do Roblox ao clicar/arrastar e nao aparece na barra de tarefas
        hwnd = int(self.root.wm_frame(), 16)
        estilo = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, estilo | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        self.root.deiconify()
        self.root.update()
        if janela_anterior:  # o Windows ativa a janela nova ao mostrar: devolve o foco
            user32.SetForegroundWindow(janela_anterior)
        self.hwnd = hwnd
        self.ligado = False

    def _inicio_arrasto(self, e):
        self._dx = e.x_root - self.root.winfo_x()
        self._dy = e.y_root - self.root.winfo_y()

    def _arrastar(self, e):
        self.root.geometry(f"+{e.x_root - self._dx}+{e.y_root - self._dy}")

    def mostrar(self, ligado):
        if ligado != self.ligado:
            self.ligado = ligado
            self.label.config(text="ON" if ligado else "OFF", bg=self.VERDE if ligado else self.VERMELHO)
            self.atualizar()

    def atualizar(self):
        try:
            self.root.update()
        except Exception:
            pass

    def posicao(self):
        return self.root.winfo_x(), self.root.winfo_y()

    def fechar(self):
        try:
            self.root.destroy()
        except Exception:
            pass


# ----------------------------------------------------------------------------
# Config
# ----------------------------------------------------------------------------
def carregar_config(caminho):
    cfg = dict(PADRAO)
    if os.path.exists(caminho):
        with open(caminho, "r", encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg


def salvar_config(caminho, cfg):
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


def largura_automatica(xs):
    """Largura da faixa = 45% da distancia entre pistas (as notas ocupam ~60%)."""
    xs = sorted(xs)
    if len(xs) < 2:
        return PADRAO["largura_faixa"]
    espaco = float(np.median(np.diff(xs)))
    return max(8, int(espaco * 0.45))


# ----------------------------------------------------------------------------
# Deteccao
# ----------------------------------------------------------------------------
def detectar(faixa, cor_bgr, tolerancia, fracao_minima):
    """faixa: pixels BGR(A). Retorna (linhas_com_nota, mascara)."""
    pix = faixa[:, :, :3].astype(np.int16)
    mascara = np.abs(pix - cor_bgr).max(axis=2) <= tolerancia
    if mascara.size == 0:
        return 0, mascara
    linhas = int(np.count_nonzero(mascara.mean(axis=1) >= fracao_minima))
    return linhas, mascara


class Pista:
    def __init__(self, dados):
        self.nome = str(dados["tecla"]).upper()
        self.scan, self.estendida = scancode_da_tecla(dados["tecla"])
        self.x = int(dados["x"])
        self.y = int(dados["y"])
        r, g, b = dados["cor"]
        self.cor_bgr = np.array([b, g, r], dtype=np.int16)
        self.fila = deque()          # eventos agendados: (quando, apertar?)
        self.det_ant = False
        self.pressionada = False
        self.bloqueada = False
        self.t_down = 0.0
        self.notas = 0
        self.travamentos = 0
        self.linhas = 0
        self.mascara = None

    def _apertar(self, t):
        if not self.pressionada:
            enviar_tecla(self.scan, self.estendida, False)
            self.pressionada = True
            self.t_down = t

    def _soltar(self):
        if self.pressionada:
            enviar_tecla(self.scan, self.estendida, True)
            self.pressionada = False

    def resetar(self):
        self.fila.clear()
        self.bloqueada = False
        self._soltar()

    def atualizar(self, det, t, atraso, seg_min, seg_max):
        if self.bloqueada:  # ficou "acesa" tempo demais: espera apagar antes de voltar a funcionar
            if not det:
                self.bloqueada = False
            self.det_ant = False
            return

        if det and not self.det_ant:
            self.fila.append((t + atraso, True))
            self.notas += 1
        elif not det and self.det_ant:
            self.fila.append((t + atraso, False))
        self.det_ant = det

        while self.fila and self.fila[0][0] <= t:
            _, apertar = self.fila[0]
            if apertar:
                self._apertar(t)
            else:
                if self.pressionada and t - self.t_down < seg_min:
                    break  # ainda nao cumpriu o tempo minimo apertada
                self._soltar()
            self.fila.popleft()

        if self.pressionada and t - self.t_down > seg_max:
            self._soltar()
            self.fila.clear()
            self.bloqueada = det
            self.travamentos += 1


def montar_geometria(pistas, cfg, antecip, extra_cima, extra_baixo, tela):
    """Regiao unica de captura que cobre as faixas de todas as pistas + fatias de cada pista."""
    meia = int(cfg["largura_faixa"]) // 2
    h = int(cfg["altura_faixa"])
    caixas = []
    for p in pistas:
        y1 = p.y - antecip
        caixas.append((p.x - meia, y1 - h, p.x + meia, y1))
    esq = max(min(c[0] for c in caixas), tela["left"])
    topo = max(min(c[1] for c in caixas) - extra_cima, tela["top"])
    dir_ = min(max(c[2] for c in caixas), tela["left"] + tela["width"])
    base = min(max(c[3] for c in caixas) + extra_baixo, tela["top"] + tela["height"])
    regiao = {"left": esq, "top": topo, "width": max(1, dir_ - esq), "height": max(1, base - topo)}
    fatias = [(max(0, y0 - topo), max(0, y1 - topo), max(0, x0 - esq), max(0, x1 - esq))
              for (x0, y0, x1, y1) in caixas]
    return regiao, fatias


def mostrar_debug(img, pistas, fatias, regiao):
    vis = np.array(img[:, :, :3])
    for p, (y0, y1, x0, x1) in zip(pistas, fatias):
        if p.mascara is not None and p.mascara.size:
            vis[y0:y1, x0:x1][p.mascara] = (255, 0, 255)
        cor = (0, 255, 0) if p.det_ant else (200, 200, 200)
        cv2.rectangle(vis, (x0 - 1, y0 - 1), (x1, y1), cor, 1)
        yb = p.y - regiao["top"]
        cv2.line(vis, (x0, yb), (x1 - 1, yb), (0, 200, 255), 1)
        cv2.putText(vis, f"{p.nome} {p.linhas}", (x0, max(12, y0 - 5)), FONTE, 0.4, cor, 1)
    if vis.shape[1] < 700:
        vis = cv2.resize(vis, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST)
    cv2.imshow("Macro - debug (ESC fecha)", vis)


# ----------------------------------------------------------------------------
# Modo: rodar
# ----------------------------------------------------------------------------
def rodar(caminho_cfg, debug=False):
    cfg = carregar_config(caminho_cfg)
    if not cfg["pistas"]:
        print("Nenhuma calibracao encontrada. Rode primeiro:  python macro.py calibrar")
        return
    pistas = [Pista(p) for p in cfg["pistas"]]
    tol = int(cfg["tolerancia"])
    fmin = float(cfg["fracao_minima"])
    lmin = int(cfg["linhas_minimas"])
    atraso_ms = int(cfg["atraso_ms"])
    atraso_ms_inicial = atraso_ms
    seg_min = cfg["segurar_min_ms"] / 1000.0
    seg_max = cfg["segurar_max_ms"] / 1000.0
    so_roblox = bool(cfg["somente_com_roblox_em_foco"])
    antecip = int(cfg["antecipacao_px"])
    antecip_inicial = antecip
    extra_cima, extra_baixo = (160, 40) if debug else (0, 0)

    atalhos = Atalhos()
    atalhos.apertou(VK_F6, VK_F7, VK_ADD, VK_SUBTRACT, VK_OEM_PLUS, VK_OEM_MINUS)

    print("Macro carregado:", "  ".join(f"{p.nome}@({p.x},{p.y})" for p in pistas))
    print("F6 = liga/pausa  |  F7 = sair  |  + / - = apertar mais cedo / mais tarde")
    if so_roblox:
        print("So aperta teclas com a janela do Roblox em foco.")
    print()

    ativo = False
    foco_ok = True
    t_foco = 0.0
    quadros = 0
    t_fps = time.perf_counter()

    caixa = None
    if cfg["mostrar_caixinha"]:
        try:
            caixa = Caixinha(cfg["caixinha_x"], cfg["caixinha_y"])
        except Exception as e:
            print(f"(Nao consegui abrir a caixinha ON/OFF: {e})")
    pos_caixa_inicial = pos_caixa = caixa.posicao() if caixa else None
    t_caixa = 0.0

    def soltar_todas():
        for p in pistas:
            p.resetar()

    with abrir_captura() as sct:
        tela = sct.monitors[0]
        regiao, fatias = montar_geometria(pistas, cfg, antecip, extra_cima, extra_baixo, tela)
        try:
            while True:
                t = time.perf_counter()

                if atalhos.apertou(VK_F7):
                    break
                if atalhos.apertou(VK_F6):
                    ativo = not ativo
                    if not ativo:
                        soltar_todas()
                    if caixa:
                        caixa.mostrar(ativo)
                if caixa and t - t_caixa > 0.03:  # mantem a caixinha respondendo (arrastar etc.)
                    t_caixa = t
                    caixa.atualizar()
                # Um eixo so de tempo: ... faixa +4px, +2px, 0 | atraso 10 ms, 20 ms ...
                # O "-" nunca desce a faixa abaixo da calibracao (ela encostaria no botao).
                passo = 0
                if atalhos.apertou(VK_ADD, VK_OEM_PLUS):       # mais cedo
                    if atraso_ms > 0:
                        atraso_ms = max(0, atraso_ms - 10)
                    else:
                        passo = 2
                if atalhos.apertou(VK_SUBTRACT, VK_OEM_MINUS):  # mais tarde
                    if antecip > 0:
                        passo = -min(2, antecip)
                    else:
                        atraso_ms += 10
                if passo:
                    antecip += passo
                    regiao, fatias = montar_geometria(pistas, cfg, antecip, extra_cima, extra_baixo, tela)
                atraso = atraso_ms / 1000.0

                if so_roblox and t - t_foco > 0.25:
                    t_foco = t
                    novo = "roblox" in titulo_janela_ativa().lower()
                    if foco_ok and not novo:
                        soltar_todas()
                    foco_ok = novo

                img = np.asarray(sct.grab(regiao))
                pode = ativo and foco_ok
                for p, (y0, y1, x0, x1) in zip(pistas, fatias):
                    p.linhas, mascara = detectar(img[y0:y1, x0:x1], p.cor_bgr, tol, fmin)
                    if debug:
                        p.mascara = mascara
                    det = p.linhas >= lmin
                    if pode:
                        p.atualizar(det, t, atraso, seg_min, seg_max)
                    else:
                        p.det_ant = det

                if debug:
                    mostrar_debug(img, pistas, fatias, regiao)
                    if cv2.waitKey(1) & 0xFF == 27:
                        break

                quadros += 1
                if t - t_fps >= 0.5:
                    fps = quadros / (t - t_fps)
                    quadros, t_fps = 0, t
                    estado = "ATIVO" if ativo else "PAUSADO"
                    if ativo and not foco_ok:
                        estado = "SEM FOCO"
                    notas = " ".join(f"{p.nome}:{p.notas}" for p in pistas)
                    aviso = ""
                    if antecip < 0:
                        aviso += " | faixa abaixo do clique!"
                    if any(p.travamentos for p in pistas):
                        aviso += " | AVISO: pista ficou acesa direto (fundo com cor parecida?)"
                    print(f"\r[{estado:^8}] {fps:5.0f} fps | faixa {antecip:+d}px atraso {atraso_ms}ms"
                          f" | notas {notas}{aviso}     ", end="", flush=True)
        except KeyboardInterrupt:
            pass
        finally:
            soltar_todas()
            if caixa:
                pos_caixa = caixa.posicao()
                caixa.fechar()
            if debug:
                cv2.destroyAllWindows()

    print("\nMacro encerrado.")
    mudancas = {}
    if antecip != antecip_inicial:
        mudancas["antecipacao_px"] = antecip
        print(f"antecipacao_px = {antecip} salvo em {caminho_cfg}")
    if atraso_ms != atraso_ms_inicial:
        mudancas["atraso_ms"] = atraso_ms
        print(f"atraso_ms = {atraso_ms} salvo em {caminho_cfg}")
    if pos_caixa and pos_caixa != pos_caixa_inicial:
        mudancas["caixinha_x"], mudancas["caixinha_y"] = pos_caixa
    if mudancas:
        cfg = carregar_config(caminho_cfg)
        cfg.update(mudancas)
        salvar_config(caminho_cfg, cfg)


# ----------------------------------------------------------------------------
# Modo: calibrar
# ----------------------------------------------------------------------------
JANELA = "Calibracao do macro"
QUADROS_PRINT = 8


def esperar_print(sct):
    print("\n>> Va para o jogo. Quando houver notas de TODAS as cores na tela, aperte F8.  (F7 cancela)")
    atalhos = Atalhos()
    atalhos.apertou(VK_F8, VK_F7)
    while True:
        if atalhos.apertou(VK_F8):
            break
        if atalhos.apertou(VK_F7):
            return None
        time.sleep(0.01)
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    mon = sct.monitors[1]
    for m in sct.monitors[1:]:
        if m["left"] <= pt.x < m["left"] + m["width"] and m["top"] <= pt.y < m["top"] + m["height"]:
            mon = m
            break
    # Varios prints seguidos: uma nota passando perto do botao em um deles nao atrapalha
    quadros = []
    for _ in range(QUADROS_PRINT):
        quadros.append(np.array(np.asarray(sct.grab(mon))[:, :, :3]))
        time.sleep(0.05)
    print("   Print tirado! Agora clique na janela de calibracao (se ela nao aparecer, use Alt+Tab).")
    return quadros, mon


def amostrar_cor(img, x, y):
    """Mediana de um quadrado 5x5 em volta do clique -> [R, G, B]."""
    patch = img[max(0, y - 2):y + 3, max(0, x - 2):x + 3].reshape(-1, 3)
    b, g, r = np.median(patch, axis=0)
    return [int(r), int(g), int(b)]


def faixa_acima_do_botao(img, x, y, cor_nota_rgb, cfg, folga=2, max_subida=80):
    """Clique no botao -> y (coordenada da img) onde a faixa termina, logo ACIMA dele.

    Sobe a faixa a partir do clique ate nenhuma linha dela ter a cor da nota (o botao costuma ter
    a cor da nota) e deixa 'folga' px de margem. Retorna None se precisar subir mais que
    'max_subida': o clique nao foi no botao, ou tem nota/fundo da mesma cor logo acima dele.
    """
    h = int(cfg["altura_faixa"])
    tol, fmin = int(cfg["tolerancia"]), float(cfg["fracao_minima"])
    meia = int(cfg["largura_faixa"]) // 2
    r, g, b = cor_nota_rgb
    cor = np.array([b, g, r], dtype=np.int16)
    x0, x1 = max(0, x - meia), x + meia
    for subida in range(max_subida + 1):
        yy = y - subida
        if yy - h < 0:
            break
        linhas, _ = detectar(img[yy - h:yy, x0:x1], cor, tol, fmin)
        if linhas == 0:
            return max(h, yy - folga) if subida else yy
    return None


def desenhar_texto(tela, linhas):
    escala, esp = 0.7, 2
    larg = max(cv2.getTextSize(t, FONTE, escala, esp)[0][0] for t, _ in linhas) + 30
    alt = 34 * len(linhas) + 14
    cv2.rectangle(tela, (0, 0), (larg, alt), (0, 0, 0), -1)
    for k, (texto, cor) in enumerate(linhas):
        cv2.putText(tela, texto, (15, 32 + 34 * k), FONTE, escala, cor, esp, cv2.LINE_AA)


def desenhar_calibracao(img, mon, teclas, passos, respostas, cfg):
    tela = img.copy()
    h = int(cfg["altura_faixa"])
    xs = [r["x"] for (tipo, _), r in zip(passos, respostas) if tipo == "pos"]
    meia = largura_automatica(xs) // 2 if len(xs) >= 2 else 25
    for (tipo, i), r in zip(passos, respostas):
        x, y = r["x"] - mon["left"], r["y"] - mon["top"]
        if tipo == "pos":
            cor = (0, 0, 255) if r.get("aviso") else (0, 255, 0)
            cv2.rectangle(tela, (x - meia, y - h), (x + meia, y), cor, 2)
            cv2.circle(tela, (x, r["y_clique"] - mon["top"]), 4, cor, -1)
            cv2.putText(tela, teclas[i], (x - 8, y - h - 8), FONTE, 0.8, cor, 2, cv2.LINE_AA)
        else:
            rr, gg, bb = r["cor"]
            cv2.circle(tela, (x, y), 7, (255, 0, 255), 2)
            cv2.rectangle(tela, (x + 12, y - 12), (x + 36, y + 12), (bb, gg, rr), -1)
            cv2.rectangle(tela, (x + 12, y - 12), (x + 36, y + 12), (255, 255, 255), 1)
            cv2.putText(tela, teclas[i], (x + 40, y + 7), FONTE, 0.7, (255, 0, 255), 2, cv2.LINE_AA)

    total = len(passos)
    if any(r.get("aviso") for r in respostas):
        msg = "Faixa VERMELHA: nao achei o espaco acima do botao. Z = desfazer e clicar de novo, R = outro print"
        cor_msg = (0, 0, 255)
    elif len(respostas) < total:
        tipo, i = passos[len(respostas)]
        n = len(respostas) + 1
        if tipo == "pos":
            msg = f"Passo {n}/{total}: clique NO MEIO do botao [{teclas[i]}] (a faixa verde vai sozinha para cima dele)"
        else:
            msg = f"Passo {n}/{total}: clique no MEIO de uma nota da pista [{teclas[i]}] (fora da linha vertical)"
        cor_msg = (0, 255, 255)
    else:
        msg, cor_msg = "Pronto! Confira se as faixas verdes estao logo ACIMA dos botoes e aperte ENTER", (0, 255, 0)
    desenhar_texto(tela, [(msg, cor_msg),
                          ("Z = desfazer   R = tirar outro print   ESC = cancelar", (255, 255, 255))])
    return tela


def janela_cliques(quadros, mon, teclas, passos, respostas, cfg):
    img = quadros[0]
    estado = {"clique": None}

    def mouse(evento, x, y, flags, param):
        if evento == cv2.EVENT_LBUTTONDOWN:
            estado["clique"] = (x, y)

    cv2.namedWindow(JANELA, cv2.WINDOW_NORMAL)
    cv2.moveWindow(JANELA, mon["left"], mon["top"])
    cv2.resizeWindow(JANELA, mon["width"], mon["height"])
    cv2.setWindowProperty(JANELA, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)
    cv2.setMouseCallback(JANELA, mouse)
    primeiro = True
    try:
        while True:
            if estado["clique"] is not None:
                cx, cy = estado["clique"]
                estado["clique"] = None
                if len(respostas) < len(passos) and not any(r.get("aviso") for r in respostas):
                    tipo, i = passos[len(respostas)]
                    r = {"x": cx + mon["left"], "y": cy + mon["top"]}
                    if tipo == "pos":
                        r["y_clique"] = r["y"]
                        cor_nota = respostas[passos.index(("cor", i))]["cor"]
                        # Uma nota em cima do botao so faz a faixa subir: fica a mais baixa dos prints
                        ys = [faixa_acima_do_botao(q, cx, cy, cor_nota, cfg) for q in quadros]
                        ys = [v for v in ys if v is not None]
                        if not ys:
                            r["aviso"] = True  # nao achou o espaco acima do botao
                        else:
                            r["y"] = max(ys) + mon["top"]
                    if tipo == "cor":
                        r["cor"] = amostrar_cor(img, cx, cy)
                    respostas.append(r)

            cv2.imshow(JANELA, desenhar_calibracao(img, mon, teclas, passos, respostas, cfg))
            if primeiro:
                cv2.waitKey(1)
                trazer_para_frente(JANELA)
                primeiro = False
            k = cv2.waitKey(20) & 0xFF
            if k == 27:
                return "cancelar"
            if k in (ord("z"), ord("Z"), 8) and respostas:
                respostas.pop()
            if k in (ord("r"), ord("R")):
                return "refazer"
            if k in (13, 10) and len(respostas) == len(passos) and not any(r.get("aviso") for r in respostas):
                return "salvar"
            if cv2.getWindowProperty(JANELA, cv2.WND_PROP_VISIBLE) < 1:
                return "cancelar"
    finally:
        cv2.destroyWindow(JANELA)
        cv2.waitKey(1)


def calibrar(caminho_cfg, teclas_arg=None):
    cfg = carregar_config(caminho_cfg)
    if teclas_arg:
        teclas = [t.upper() for t in teclas_arg]
    elif cfg["pistas"]:
        teclas = [str(p["tecla"]).upper() for p in cfg["pistas"]]
    else:
        teclas = list(TECLAS_PADRAO)
    for t in teclas:
        scancode_da_tecla(t)  # valida antes de comecar

    print(f"Calibracao de {len(teclas)} pistas: {' '.join(teclas)}")
    print("Voce vai clicar em 2 coisas por pista, num print congelado do jogo:")
    print("  1) no meio de uma nota de cada pista (para pegar a cor)")
    print("  2) no meio de cada botao (a faixa de deteccao e colocada sozinha logo acima dele)")
    print("Tire o print com o minigame ja PARADO na tela (nao durante a animacao de entrada).")

    passos = [("cor", i) for i in range(len(teclas))] + [("pos", i) for i in range(len(teclas))]
    respostas = []
    with abrir_captura() as sct:
        while True:
            shot = esperar_print(sct)
            if shot is None:
                print("Calibracao cancelada.")
                return
            quadros, mon = shot
            acao = janela_cliques(quadros, mon, teclas, passos, respostas, cfg)
            if acao == "refazer":
                continue
            if acao == "cancelar":
                print("Calibracao cancelada.")
                return
            break

    n = len(teclas)
    cfg["pistas"] = [{"tecla": teclas[i], "x": respostas[n + i]["x"], "y": respostas[n + i]["y"],
                      "cor": respostas[i]["cor"]} for i in range(n)]
    cfg["largura_faixa"] = largura_automatica([p["x"] for p in cfg["pistas"]])
    salvar_config(caminho_cfg, cfg)

    print(f"\nSalvo em {caminho_cfg}:")
    for p in cfg["pistas"]:
        print(f"  {p['tecla']}: posicao ({p['x']}, {p['y']})  cor RGB {tuple(p['cor'])}")
    print(f"  largura da faixa: {cfg['largura_faixa']}px")

    # Checagem: faixa acesa em TODOS os prints = fundo/botao com a cor da nota (nota passando nao conta)
    h, meia = int(cfg["altura_faixa"]), cfg["largura_faixa"] // 2
    for p in cfg["pistas"]:
        x, y = p["x"] - mon["left"], p["y"] - mon["top"]
        cor = np.array(p["cor"][::-1], dtype=np.int16)
        acesa = all(detectar(q[max(0, y - h):max(0, y), max(0, x - meia):max(0, x + meia)], cor,
                             int(cfg["tolerancia"]), float(cfg["fracao_minima"]))[0] >= int(cfg["linhas_minimas"])
                    for q in quadros)
        if acesa:
            print(f"  ATENCAO pista {p['tecla']}: a faixa fica 'acesa' mesmo sem nota (fundo com a cor da nota)."
                  f" Calibre de novo e confira com  3_iniciar_debug.bat")
    print("\nAgora rode:  python macro.py   (ou  python macro.py --debug  para ver a deteccao)")


# ----------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="Macro para minigame de ritmo no Roblox")
    ap.add_argument("modo", nargs="?", default="rodar", choices=["rodar", "calibrar"])
    ap.add_argument("--debug", action="store_true", help="mostra uma janela com a deteccao")
    ap.add_argument("--teclas", nargs="+", help="teclas das pistas na calibracao (padrao: E D J K)")
    ap.add_argument("--config", default=CONFIG_PADRAO, help="arquivo de configuracao")
    args = ap.parse_args()
    if args.modo == "calibrar":
        calibrar(args.config, args.teclas)
    else:
        rodar(args.config, args.debug)


if __name__ == "__main__":
    main()
