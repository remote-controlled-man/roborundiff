"""Read only scalar identity and outcome members of transition archives."""

import zipfile
import zlib

from .native import _integer, _text
from .plan import _local
from .schedule import transition_id

ROLES = ("baseline", "world_model")


def _scalar(z, key, np):
    name = key + ".npy"
    if name not in z.namelist() or z.getinfo(name).file_size > 65536:
        raise ValueError(f"missing or oversized {key}")
    # Check shape and primitive dtype before any NumPy allocation. Never read frames.
    with z.open(name) as stream:
        fmt = np.lib.format
        version = fmt.read_magic(stream)
        if version not in ((1, 0), (2, 0)):
            raise ValueError(f"unsupported NPY version for {key}")
        header = fmt.read_array_header_1_0 if version == (1, 0) else fmt.read_array_header_2_0
        shape, _, dtype = header(stream)
        if shape or dtype.kind not in "biuU" or dtype.itemsize <= 0:
            raise ValueError(f"expected primitive scalar {key}")
        data = stream.read(65537)
        if len(data) != dtype.itemsize:
            raise ValueError(f"wrong byte length for {key}")
        return np.frombuffer(data, dtype=dtype).item()


def transitions(path):
    try:
        import numpy as np
    except ImportError as exc:
        raise ValueError("install roborundiff[npz] to read transitions") from exc
    if path.name not in ROLES:
        raise ValueError("expected a baseline or world_model directory")
    files = sorted(path.glob("*.npz"))
    if not files:
        raise ValueError(f"no transition archives in {path}")
    seen = set()
    for p in files:
        try:
            with zipfile.ZipFile(_local(path, p.name)) as z:
                if len(set(z.namelist())) != len(z.namelist()):
                    raise ValueError("duplicate NPZ member")
                if _scalar(z, "controller", np) != path.name:
                    raise ValueError("controller disagrees with directory")
                suite = _text(_scalar(z, "suite", np), "suite")
                if suite == "aggregate":
                    raise ValueError("reserved suite name")
                case = transition_id(
                    suite,
                    *(_integer(_scalar(z, k, np), k) for k in ("task_id", "episode_idx", "seed")),
                )
                ok = _scalar(z, "episode_success", np)
                if type(ok) is not bool:
                    raise ValueError("expected boolean episode_success")
                if case in seen:
                    raise ValueError(f"duplicate case {case}")
                seen.add(case)
        except (
            zipfile.BadZipFile,
            zlib.error,
            ValueError,
            RuntimeError,
            EOFError,
            TypeError,
            OverflowError,
        ) as e:
            raise ValueError(f"{p.name}: invalid transition: {e}") from e
        yield {
            "case_id": case,
            "suite": suite,
            "success": ok,
            "source_ref": f"{path.name}/{p.name}",
        }
