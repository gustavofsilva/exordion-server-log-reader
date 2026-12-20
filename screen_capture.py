"""Visible-desktop fallback for systems without Windows Graphics Capture."""
import ctypes
from ctypes import wintypes

try:
    ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
except (AttributeError, OSError):
    pass


def grab_client(title):
    from PIL import ImageGrab
    import cv2
    import numpy as np

    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    hwnd = user32.FindWindowW(None, title)
    if not hwnd:
        raise RuntimeError('A janela selecionada foi fechada ou mudou de nome.')
    if user32.IsIconic(hwnd):
        raise RuntimeError('Restaure a janela do jogo para capturar a tela.')
    rect, origin = wintypes.RECT(), wintypes.POINT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)) or not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        raise RuntimeError('Não foi possível localizar a área do jogo.')
    if rect.right <= 0 or rect.bottom <= 0:
        raise RuntimeError('A janela do jogo está sem área visível.')
    image = ImageGrab.grab(bbox=(origin.x, origin.y, origin.x + rect.right,
                               origin.y + rect.bottom), all_screens=True)
    return cv2.cvtColor(np.asarray(image), cv2.COLOR_RGB2BGRA)


def click_server_tab(title, point, frame_size, desktop=True):
    """Post a click to the exact game window without moving the user's cursor."""
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    user32.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user32.FindWindowW.restype = wintypes.HWND
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL
    hwnd = user32.FindWindowW(None, title)
    if not hwnd or user32.IsIconic(hwnd):
        return False
    rect, origin = wintypes.RECT(), wintypes.POINT()
    if not user32.GetClientRect(hwnd, ctypes.byref(rect)) or not user32.ClientToScreen(hwnd, ctypes.byref(origin)):
        return False
    x, y = point
    if frame_size != (rect.right, rect.bottom):
        if desktop:
            return False  # The window changed size after the screenshot.
        bounds = wintypes.RECT()
        dwm = ctypes.WinDLL('dwmapi')
        dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        if dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(bounds), ctypes.sizeof(bounds)) != 0:
            return False
        if frame_size != (bounds.right - bounds.left, bounds.bottom - bounds.top):
            return False  # Unknown capture geometry: never guess a click.
        x += bounds.left - origin.x
        y += bounds.top - origin.y
    if not (0 <= x < rect.right and 0 <= y < rect.bottom):
        return False
    # A covered tab may belong to another application's pixels in desktop mode.
    hit = user32.WindowFromPoint(wintypes.POINT(origin.x + x, origin.y + y))
    if not hit or user32.GetAncestor(hit, 2) != hwnd:
        return False
    coords = (int(y) << 16) | int(x)
    for message, buttons in ((0x0200, 0), (0x0201, 1), (0x0202, 0)):
        if not user32.PostMessageW(hwnd, message, buttons, coords):
            return False
    return True
