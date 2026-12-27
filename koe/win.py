"""Windows の機能を呼ぶための宣言。ほかの部品はここを通して使う。"""
import ctypes as C
from ctypes import wintypes as W

u32 = C.WinDLL("user32", use_last_error=True)
k32 = C.WinDLL("kernel32", use_last_error=True)
LRESULT = C.c_ssize_t
WNDPROC = C.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASS(C.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", C.c_int), ("cbWndExtra", C.c_int),
                ("hInstance", W.HINSTANCE), ("hIcon", W.HANDLE), ("hCursor", W.HANDLE), ("hbrBackground", W.HANDLE),
                ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR)]


class GUITHREADINFO(C.Structure):
    _fields_ = [("cbSize", W.DWORD), ("flags", W.DWORD), ("hwndActive", W.HWND), ("hwndFocus", W.HWND), ("hwndCapture", W.HWND),
                ("hwndMenuOwner", W.HWND), ("hwndMoveSize", W.HWND), ("hwndCaret", W.HWND), ("rcCaret", W.RECT)]


class KEYBDINPUT(C.Structure):
    _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD), ("time", W.DWORD), ("dwExtraInfo", C.c_size_t)]


class MOUSEINPUT(C.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD), ("dwFlags", W.DWORD), ("time", W.DWORD), ("dwExtraInfo", C.c_size_t)]


class INPUT(C.Structure):
    class _U(C.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", W.DWORD), ("u", _U)]


def _sig(lib, name, res, *args):
    f = getattr(lib, name); f.restype = res; f.argtypes = args


for name, res, args in [
    ("DefWindowProcW", LRESULT, (W.HWND, W.UINT, W.WPARAM, W.LPARAM)),
    ("RegisterClassW", W.ATOM, (C.POINTER(WNDCLASS),)),
    ("CreateWindowExW", W.HWND, (W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, W.HMENU, W.HINSTANCE, W.LPVOID)),
    ("DestroyWindow", W.BOOL, (W.HWND,)),
    ("GetForegroundWindow", W.HWND, ()),
    ("GetWindowThreadProcessId", W.DWORD, (W.HWND, C.POINTER(W.DWORD))),
    ("GetGUIThreadInfo", W.BOOL, (W.DWORD, C.POINTER(GUITHREADINFO))),
    ("GetClassNameW", C.c_int, (W.HWND, W.LPWSTR, C.c_int)),
    ("GetAsyncKeyState", C.c_short, (C.c_int,)),
    ("MapVirtualKeyW", W.UINT, (W.UINT, W.UINT)),
    ("SendInput", W.UINT, (W.UINT, C.POINTER(INPUT), C.c_int)),
    ("RegisterHotKey", W.BOOL, (W.HWND, C.c_int, W.UINT, W.UINT)),
    ("UnregisterHotKey", W.BOOL, (W.HWND, C.c_int)),
    ("PostThreadMessageW", W.BOOL, (W.DWORD, W.UINT, W.WPARAM, W.LPARAM)),
    ("PeekMessageW", W.BOOL, (C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT, W.UINT)),
    ("DispatchMessageW", LRESULT, (C.POINTER(W.MSG),)),
    ("MsgWaitForMultipleObjects", W.DWORD, (W.DWORD, W.LPVOID, W.BOOL, W.DWORD, W.DWORD)),
    ("OpenClipboard", W.BOOL, (W.HWND,)), ("CloseClipboard", W.BOOL, ()), ("EmptyClipboard", W.BOOL, ()),
    ("EnumClipboardFormats", W.UINT, (W.UINT,)), ("GetClipboardData", W.HANDLE, (W.UINT,)),
    ("SetClipboardData", W.HANDLE, (W.UINT, W.HANDLE)), ("GetClipboardOwner", W.HWND, ()), ("GetOpenClipboardWindow", W.HWND, ()),
    ("RegisterClipboardFormatW", W.UINT, (W.LPCWSTR,)), ("GetClipboardFormatNameW", C.c_int, (W.UINT, W.LPWSTR, C.c_int)),
]:
    _sig(u32, name, res, *args)
for name, res, args in [
    ("GlobalAlloc", W.HGLOBAL, (W.UINT, C.c_size_t)), ("GlobalLock", W.LPVOID, (W.HGLOBAL,)), ("GlobalUnlock", W.BOOL, (W.HGLOBAL,)),
    ("GlobalSize", C.c_size_t, (W.HGLOBAL,)), ("GlobalFree", W.HGLOBAL, (W.HGLOBAL,)), ("GetCurrentThreadId", W.DWORD, ()),
    ("GetModuleHandleW", W.HMODULE, (W.LPCWSTR,)), ("CreateMutexW", W.HANDLE, (W.LPVOID, W.BOOL, W.LPCWSTR)),
    ("CreateEventW", W.HANDLE, (W.LPVOID, W.BOOL, W.BOOL, W.LPCWSTR)), ("SetEvent", W.BOOL, (W.HANDLE,)), ("WaitForSingleObject", W.DWORD, (W.HANDLE, W.DWORD)),
    ("CreateJobObjectW", W.HANDLE, (W.LPVOID, W.LPCWSTR)), ("SetInformationJobObject", W.BOOL, (W.HANDLE, C.c_int, W.LPVOID, W.DWORD)),
    ("AssignProcessToJobObject", W.BOOL, (W.HANDLE, W.HANDLE)), ("CloseHandle", W.BOOL, (W.HANDLE,)),
]:
    _sig(k32, name, res, *args)


def key_down(vk): return bool(u32.GetAsyncKeyState(vk) & 0x8000)


def send_keys(*strokes):
    """(仮想キー, 押すか) を順に送る。全部受け付けられたら True。"""
    a = (INPUT * len(strokes))()
    for i, (vk, down) in enumerate(strokes):
        a[i].type = 1
        a[i].ki = KEYBDINPUT(vk, u32.MapVirtualKeyW(vk, 0), 0 if down else 2, 0, 0)
    return u32.SendInput(len(a), a, C.sizeof(INPUT)) == len(a)


def pump(ms):
    """このスレッドに届いたメッセージを、最長 ms ミリ秒待って処理し、届いたものを返す。"""
    u32.MsgWaitForMultipleObjects(0, None, False, ms, 0x04FF)
    msg, got = W.MSG(), []
    while u32.PeekMessageW(C.byref(msg), None, 0, 0, 1):
        got.append((msg.message, msg.wParam, msg.lParam))
        u32.DispatchMessageW(C.byref(msg))
    return got
