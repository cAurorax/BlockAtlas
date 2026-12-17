"""Protect model credentials under the local service account."""

import ctypes
import os

from fastapi import HTTPException


class Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("ptr", ctypes.c_void_p)]


def key_blob(raw, decrypt=False):
    """Current-user Windows DPAPI; refuse insecure plaintext persistence elsewhere."""
    if not raw:
        return b""
    if os.name != "nt":
        raise HTTPException(422, "此系统请通过服务端环境变量提供密钥；不会明文保存密钥。")
    data = ctypes.create_string_buffer(raw)
    src = Blob(len(raw), ctypes.cast(data, ctypes.c_void_p))
    dst = Blob()
    crypt = ctypes.windll.crypt32
    fun = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not fun(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(dst)):
        raise HTTPException(503, "本机密钥保护不可用，请使用运行服务的 Windows 账号重新保存密钥。")
    try:
        return ctypes.string_at(dst.ptr, dst.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dst.ptr))
