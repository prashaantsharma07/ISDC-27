"""Pick the best compute device on this laptop.

NVIDIA (CUDA) is used for everything that can run on it: the live cleanup,
object names and the depth obstacle model, in FP16 on cards with fast FP16
(compute capability 7.0+: GTX 16xx, RTX). Older cards (GTX 9xx / 10xx, Pascal)
run FP16 at a small fraction of FP32 speed, so they stay in FP32. Intel Arc / recent
Intel iGPUs work through PyTorch "xpu" if that build is installed. Without
a usable GPU, everything falls back to the CPU automatically.
"""
_dev = None


def torch_device(pref="auto"):
    """'cuda' / 'xpu' / 'mps' / 'cpu' (or None if PyTorch is not installed)."""
    global _dev
    if pref not in ("auto", None):
        return pref
    if _dev is not None:
        return _dev
    try:
        import torch
    except Exception:
        _dev = None
        return None
    if torch.cuda.is_available():
        torch.backends.cudnn.benchmark = True
        _dev = "cuda"
    elif hasattr(torch, "xpu") and torch.xpu.is_available():
        _dev = "xpu"
    elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        _dev = "mps"
    else:
        _dev = "cpu"
    return _dev


def fp16_ok():
    """True only on NVIDIA cards whose FP16 is actually fast (compute capability >= 7.0)."""
    if torch_device() != "cuda":
        return False
    import torch
    return torch.cuda.get_device_capability(0) >= (7, 0)


def precision():
    return "FP16" if fp16_ok() else "FP32"


def describe():
    d = torch_device()
    if d is None:
        return "PyTorch not installed: CPU only"
    import torch
    if d == "cuda":
        cc = torch.cuda.get_device_capability(0)
        return "NVIDIA %s (CUDA, sm_%d%d, %s)" % (torch.cuda.get_device_name(0), cc[0], cc[1], precision())
    if d == "xpu":
        return "Intel GPU (xpu)"
    if d == "mps":
        return "Apple GPU (mps)"
    return "no usable GPU: CPU"
