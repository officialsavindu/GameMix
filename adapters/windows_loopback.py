"""Isolated WASAPI *process* loopback capture (Windows 10 build 20348+ / Windows 11).

Captures ONLY the audio rendered by one process tree (Discord), via
ActivateAudioInterfaceAsync("VAD\\Process_Loopback") with
AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK. There is deliberately NO
fallback to system-wide loopback: if this API is unavailable the detector
reports "Unsupported" instead of listening to everything.

Audio is converted to 16 kHz mono float in memory and handed to the VAD;
nothing is written to disk.
"""
from __future__ import annotations

import ctypes
import functools
import logging
import sys
import threading
from ctypes import POINTER, byref, c_int32, c_uint16, c_uint32, c_uint64, c_ushort, c_void_p, wintypes
from typing import Optional

import numpy as np

from core.discord_detector import CaptureUnsupportedError
from core.vad import resample, to_mono_float

log = logging.getLogger("gamemix.loopback")

MIN_BUILD = 20348
VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK = "VAD\\Process_Loopback"
AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK = 1
PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE = 0
VT_BLOB = 65
AUDCLNT_SHAREMODE_SHARED = 0
AUDCLNT_STREAMFLAGS_LOOPBACK = 0x00020000
AUDCLNT_STREAMFLAGS_EVENTCALLBACK = 0x00040000
AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY = 0x08000000
AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM = 0x80000000
AUDCLNT_BUFFERFLAGS_SILENT = 0x2
WAVE_FORMAT_PCM = 1
WAIT_OBJECT_0 = 0
BUFFER_DURATION_HNS = 200_000  # 20 ms, as in Microsoft's ApplicationLoopback sample

# Formats to try, best-known first (Microsoft's sample uses 16-bit stereo PCM).
CAPTURE_FORMATS = [(48000, 2, 16), (44100, 2, 16), (16000, 1, 16)]


def process_loopback_supported() -> bool:
    if sys.platform != "win32":
        return False
    try:
        return sys.getwindowsversion().build >= MIN_BUILD
    except Exception:
        return False


class WAVEFORMATEX(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("wFormatTag", c_uint16), ("nChannels", c_uint16),
        ("nSamplesPerSec", c_uint32), ("nAvgBytesPerSec", c_uint32),
        ("nBlockAlign", c_uint16), ("wBitsPerSample", c_uint16), ("cbSize", c_uint16),
    ]


class AUDIOCLIENT_PROCESS_LOOPBACK_PARAMS(ctypes.Structure):
    _fields_ = [("TargetProcessId", c_uint32), ("ProcessLoopbackMode", ctypes.c_int32)]


class AUDIOCLIENT_ACTIVATION_PARAMS(ctypes.Structure):
    _fields_ = [("ActivationType", ctypes.c_int32), ("ProcessLoopbackParams", AUDIOCLIENT_PROCESS_LOOPBACK_PARAMS)]


class BLOB(ctypes.Structure):
    _fields_ = [("cbSize", c_uint32), ("pBlobData", c_void_p)]


class PROPVARIANT(ctypes.Structure):
    _fields_ = [("vt", c_ushort), ("r1", c_ushort), ("r2", c_ushort), ("r3", c_ushort), ("blob", BLOB)]


@functools.lru_cache(maxsize=1)
def _define_interfaces():
    """Build comtypes interface classes lazily (comtypes is Windows-only)."""
    from ctypes import HRESULT  # Windows-only ctypes type

    from comtypes import GUID, STDMETHOD, IUnknown

    class IAgileObject(IUnknown):
        _iid_ = GUID("{94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90}")
        _methods_ = []

    class IActivateAudioInterfaceAsyncOperation(IUnknown):
        _iid_ = GUID("{72A22D78-CDE4-431D-B8CC-843A71199B6D}")
        _methods_ = [STDMETHOD(HRESULT, "GetActivateResult", [POINTER(c_int32), POINTER(POINTER(IUnknown))])]

    class IActivateAudioInterfaceCompletionHandler(IUnknown):
        _iid_ = GUID("{41D949AB-9862-444A-80F6-C261334DA5EB}")
        _methods_ = [STDMETHOD(HRESULT, "ActivateCompleted", [POINTER(IActivateAudioInterfaceAsyncOperation)])]

    class IAudioCaptureClient(IUnknown):
        _iid_ = GUID("{C8ADBD64-E71E-48A0-A4DE-185C395CD317}")
        _methods_ = [
            STDMETHOD(HRESULT, "GetBuffer", [POINTER(POINTER(ctypes.c_byte)), POINTER(c_uint32),
                                             POINTER(wintypes.DWORD), POINTER(c_uint64), POINTER(c_uint64)]),
            STDMETHOD(HRESULT, "ReleaseBuffer", [c_uint32]),
            STDMETHOD(HRESULT, "GetNextPacketSize", [POINTER(c_uint32)]),
        ]

    class IAudioClient(IUnknown):
        _iid_ = GUID("{1CB9AD4C-DBFA-4C32-B178-C2F568A703B2}")
        _methods_ = [
            STDMETHOD(HRESULT, "Initialize", [ctypes.c_int, wintypes.DWORD, ctypes.c_longlong, ctypes.c_longlong,
                                              POINTER(WAVEFORMATEX), POINTER(GUID)]),
            STDMETHOD(HRESULT, "GetBufferSize", [POINTER(c_uint32)]),
            STDMETHOD(HRESULT, "GetStreamLatency", [POINTER(ctypes.c_longlong)]),
            STDMETHOD(HRESULT, "GetCurrentPadding", [POINTER(c_uint32)]),
            STDMETHOD(HRESULT, "IsFormatSupported", [ctypes.c_int, POINTER(WAVEFORMATEX), POINTER(POINTER(WAVEFORMATEX))]),
            STDMETHOD(HRESULT, "GetMixFormat", [POINTER(POINTER(WAVEFORMATEX))]),
            STDMETHOD(HRESULT, "GetDevicePeriod", [POINTER(ctypes.c_longlong), POINTER(ctypes.c_longlong)]),
            STDMETHOD(HRESULT, "Start", []),
            STDMETHOD(HRESULT, "Stop", []),
            STDMETHOD(HRESULT, "Reset", []),
            STDMETHOD(HRESULT, "SetEventHandle", [wintypes.HANDLE]),
            STDMETHOD(HRESULT, "GetService", [POINTER(GUID), POINTER(c_void_p)]),
        ]

    return IAgileObject, IActivateAudioInterfaceAsyncOperation, IActivateAudioInterfaceCompletionHandler, IAudioCaptureClient, IAudioClient


class ProcessLoopbackCapture:
    """open/read/close must all be called from the same (detector) thread."""

    def __init__(self, pid: int, include_tree: bool = True) -> None:
        if not process_loopback_supported():
            raise CaptureUnsupportedError(
                f"Per-app audio capture needs Windows 10 build {MIN_BUILD}+ or Windows 11"
            )
        self.pid = pid
        self.include_tree = include_tree
        self._client = None
        self._capture = None
        self._event = None
        self._format: Optional[tuple[int, int, int]] = None
        self._com = False
        self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._k32.CreateEventW.restype = wintypes.HANDLE
        self._k32.CreateEventW.argtypes = [c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        self._k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self._k32.WaitForSingleObject.restype = wintypes.DWORD
        self._k32.CloseHandle.argtypes = [wintypes.HANDLE]

    # ---------------------------------------------------------- activation
    def _activate_client(self):
        import comtypes
        from comtypes import COMObject

        (IAgileObject, IAsyncOp, ICompletionHandler, _, IAudioClient) = _define_interfaces()

        done = threading.Event()

        class CompletionHandler(COMObject):
            _com_interfaces_ = [ICompletionHandler, IAgileObject]

            def ActivateCompleted(self, this, operation):  # raw signature (has 'this')
                done.set()
                return 0

        params = AUDIOCLIENT_ACTIVATION_PARAMS()
        params.ActivationType = AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK
        params.ProcessLoopbackParams.TargetProcessId = self.pid
        params.ProcessLoopbackParams.ProcessLoopbackMode = PROCESS_LOOPBACK_MODE_INCLUDE_TARGET_PROCESS_TREE
        prop = PROPVARIANT()
        prop.vt = VT_BLOB
        prop.blob.cbSize = ctypes.sizeof(params)
        prop.blob.pBlobData = ctypes.cast(byref(params), c_void_p)

        handler = CompletionHandler()
        handler_ptr = handler.QueryInterface(ICompletionHandler)
        op = POINTER(IAsyncOp)()
        mmdevapi = ctypes.WinDLL("Mmdevapi.dll")
        fn = mmdevapi.ActivateAudioInterfaceAsync
        fn.argtypes = [wintypes.LPCWSTR, POINTER(comtypes.GUID), POINTER(PROPVARIANT),
                       POINTER(ICompletionHandler), POINTER(POINTER(IAsyncOp))]
        fn.restype = ctypes.HRESULT
        fn(VIRTUAL_AUDIO_DEVICE_PROCESS_LOOPBACK, byref(IAudioClient._iid_), byref(prop), handler_ptr, byref(op))
        if not done.wait(5):
            raise RuntimeError("Timed out activating process-loopback audio client")
        hr = c_int32()
        unk = POINTER(comtypes.IUnknown)()
        op.GetActivateResult(byref(hr), byref(unk))
        if hr.value < 0:
            raise OSError(f"Process-loopback activation failed (HRESULT 0x{hr.value & 0xFFFFFFFF:08X})")
        return unk.QueryInterface(IAudioClient)

    def open(self) -> None:
        try:
            self._open()
        except BaseException:
            self.close()
            raise

    def _open(self) -> None:
        import comtypes

        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            self._com = True
        except OSError as exc:  # thread already in another apartment: still usable (handler is agile)
            log.debug("CoInitializeEx(MTA) skipped", extra={"fields": {"error": exc}})
        _, _, _, IAudioCaptureClient, _ = _define_interfaces()
        flags = (AUDCLNT_STREAMFLAGS_LOOPBACK | AUDCLNT_STREAMFLAGS_EVENTCALLBACK
                 | AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY)
        last_error: Optional[BaseException] = None
        for rate, channels, bits in CAPTURE_FORMATS:
            try:
                client = self._activate_client()
                fmt = WAVEFORMATEX()
                fmt.wFormatTag = WAVE_FORMAT_PCM
                fmt.nChannels = channels
                fmt.nSamplesPerSec = rate
                fmt.wBitsPerSample = bits
                fmt.nBlockAlign = channels * bits // 8
                fmt.nAvgBytesPerSec = rate * fmt.nBlockAlign
                fmt.cbSize = 0
                client.Initialize(AUDCLNT_SHAREMODE_SHARED, flags, BUFFER_DURATION_HNS, 0, byref(fmt), None)
            except Exception as exc:  # try next format
                last_error = exc
                log.debug("loopback format rejected", extra={"fields": {"rate": rate, "ch": channels, "error": exc}})
                continue
            self._client = client
            self._format = (rate, channels, bits)
            break
        if self._client is None:
            raise OSError(f"Could not initialise Discord loopback capture: {last_error}")

        self._event = self._k32.CreateEventW(None, False, False, None)
        self._client.SetEventHandle(self._event)
        raw = c_void_p()
        self._client.GetService(byref(IAudioCaptureClient._iid_), byref(raw))
        self._capture = ctypes.cast(raw, POINTER(IAudioCaptureClient))
        self._client.Start()
        log.info("process loopback started", extra={"fields": {"pid": self.pid, "format": self._format}})

    # ---------------------------------------------------------------- read
    def read(self, timeout_ms: int) -> Optional[np.ndarray]:
        if self._capture is None or self._format is None:
            raise OSError("capture not open")
        if self._k32.WaitForSingleObject(self._event, timeout_ms) != WAIT_OBJECT_0:
            return None
        rate, channels, bits = self._format
        block = channels * bits // 8
        chunks: list[bytes] = []
        packet = c_uint32()
        self._capture.GetNextPacketSize(byref(packet))
        while packet.value:
            data = POINTER(ctypes.c_byte)()
            frames = c_uint32()
            flags = wintypes.DWORD()
            self._capture.GetBuffer(byref(data), byref(frames), byref(flags), None, None)
            n = frames.value * block
            if flags.value & AUDCLNT_BUFFERFLAGS_SILENT or not data:
                chunks.append(bytes(n))
            else:
                chunks.append(ctypes.string_at(data, n))
            self._capture.ReleaseBuffer(frames.value)
            self._capture.GetNextPacketSize(byref(packet))
        if not chunks:
            return None
        mono = to_mono_float(b"".join(chunks), channels, bits)
        return resample(mono, rate)

    def close(self) -> None:
        try:
            if self._client is not None:
                self._client.Stop()
        except Exception:
            pass
        self._capture = None
        self._client = None
        if self._event:
            self._k32.CloseHandle(self._event)
            self._event = None
        if self._com:
            import comtypes

            comtypes.CoUninitialize()
            self._com = False


def find_discord_root_pid(names: tuple[str, ...]) -> Optional[int]:
    """Root Discord.exe of the process tree (its children render the voice audio)."""
    from adapters.process_monitor import find_root_processes

    roots = find_root_processes(names)
    return roots[0].pid if roots else None
