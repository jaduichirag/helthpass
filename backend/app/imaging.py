"""DICOM helpers for the scan viewer: read headers at upload, decode pixels on view.

Pixels are decoded on the server (pydicom, with pylibjpeg for JPEG, JPEG-LS and
JPEG 2000 scans), so the browser only gets plain numbers and the viewer works
with any scan a CD or PACS exports. The browser adjusts brightness and contrast
(window/level) itself, so dragging is instant.
"""
from __future__ import annotations

import gzip
import io
import json
import struct

DICOMDIR_SOP_CLASS = "1.2.840.10008.1.3.10"
MAGIC = b"CMBI"


class NotDicom(ValueError):
    pass


def _text(v, limit: int = 255) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    return s[:limit] or None


def _num(v):
    try:
        if v is None or v == "":
            return None
        if hasattr(v, "__len__") and not isinstance(v, (str, bytes)):
            v = v[0]
        return float(v)
    except (TypeError, ValueError, IndexError):
        return None


def read_header(content: bytes) -> dict:
    """Validate one DICOM file and return what the database needs. Raises NotDicom."""
    if len(content) < 132 or content[128:132] != b"DICM":
        raise NotDicom("Not a DICOM file")
    import pydicom
    try:
        ds = pydicom.dcmread(io.BytesIO(content), stop_before_pixels=False)
    except Exception as e:  # noqa: BLE001 - any parse failure means unusable
        raise NotDicom("The DICOM file could not be read") from e
    sop_class = str(getattr(ds, "SOPClassUID", "") or ds.file_meta.get("MediaStorageSOPClassUID", ""))
    if sop_class == DICOMDIR_SOP_CLASS:
        raise NotDicom("DICOMDIR index file (not an image)")
    if "PixelData" not in ds and "FloatPixelData" not in ds and "DoubleFloatPixelData" not in ds:
        raise NotDicom("No image in this DICOM file (report or other object)")
    sop = _text(getattr(ds, "SOPInstanceUID", None), 128)
    if not sop:
        raise NotDicom("The DICOM file has no instance ID")
    z = _num(getattr(ds, "SliceLocation", None))
    if z is None:
        ipp = getattr(ds, "ImagePositionPatient", None)
        z = _num(ipp[2]) if ipp is not None and len(ipp) >= 3 else None
    num = _num(getattr(ds, "InstanceNumber", None))
    sn = _num(getattr(ds, "SeriesNumber", None))
    return {
        "sop_uid": sop,
        "study_uid": _text(getattr(ds, "StudyInstanceUID", None), 128),
        "series_uid": _text(getattr(ds, "SeriesInstanceUID", None), 128) or sop,
        "series_number": int(sn) if sn is not None else None,
        "series_description": _text(getattr(ds, "SeriesDescription", None)),
        "study_description": _text(getattr(ds, "StudyDescription", None)),
        "modality": _text(getattr(ds, "Modality", None), 20),
        "body_part": _text(getattr(ds, "BodyPartExamined", None), 100),
        "study_date": _text(getattr(ds, "StudyDate", None), 8),
        "patient_name": _text(str(getattr(ds, "PatientName", "") or "").replace("^", " "), 120),
        "instance_number": int(num) if num is not None else None,
        "slice_location": z,
        "rows": int(getattr(ds, "Rows", 0) or 0) or None,
        "cols": int(getattr(ds, "Columns", 0) or 0) or None,
        "frames": int(_num(getattr(ds, "NumberOfFrames", 1)) or 1),
        "transfer_syntax": _text(ds.file_meta.get("TransferSyntaxUID"), 64),
    }


def _window(ds, arr, mono: bool) -> tuple[float, float]:
    wc, ww = _num(getattr(ds, "WindowCenter", None)), _num(getattr(ds, "WindowWidth", None))
    if wc is not None and ww and ww > 1:
        return wc, ww
    import numpy as np
    if not mono:
        return 127.5, 256.0
    lo, hi = (float(x) for x in np.percentile(arr, [1, 99]))
    if hi <= lo:
        lo, hi = float(arr.min()), float(arr.max()) + 1
    return (lo + hi) / 2, max(hi - lo, 2.0)


def render_frame(content: bytes, frame: int = 0) -> bytes:
    """Decode one frame to the viewer's format: MAGIC, JSON header length, JSON, pixels.

    Greyscale images have the rescale (e.g. CT Hounsfield units) already applied and
    come as int16 when they fit, else float32. Colour images come as RGB bytes.
    """
    import numpy as np
    import pydicom
    from pydicom.pixels import apply_color_lut, apply_modality_lut

    from pydicom.pixels import pixel_array

    ds = pydicom.dcmread(io.BytesIO(content), stop_before_pixels=True)
    frames = int(_num(getattr(ds, "NumberOfFrames", 1)) or 1)
    if frame < 0 or frame >= frames:
        raise ValueError("No such frame")
    # Decode only the frame asked for: a long ultrasound clip can be hundreds of frames.
    arr = pixel_array(io.BytesIO(content), index=frame if frames > 1 else None)
    photometric = str(getattr(ds, "PhotometricInterpretation", "MONOCHROME2")).upper()
    samples = int(getattr(ds, "SamplesPerPixel", 1) or 1)
    if photometric == "PALETTE COLOR":
        arr = apply_color_lut(arr, ds)
        if arr.dtype != np.uint8:
            arr = (arr / 257).astype(np.uint8)
        samples = 3
    mono = samples == 1
    if mono:
        arr = apply_modality_lut(arr, ds)
        if np.issubdtype(arr.dtype, np.integer) or np.all(np.mod(arr, 1) == 0):
            if arr.min() >= -32768 and arr.max() <= 32767:
                arr, dtype = arr.astype("<i2"), "int16"
            else:
                arr, dtype = arr.astype("<f4"), "float32"
        else:
            arr, dtype = arr.astype("<f4"), "float32"
    else:
        if arr.dtype != np.uint8:
            arr = np.clip(arr / (arr.max() / 255.0 if arr.max() > 255 else 1), 0, 255).astype(np.uint8)
        dtype = "uint8"
    wc, ww = _window(ds, arr, mono)
    spacing = getattr(ds, "PixelSpacing", None) or getattr(ds, "ImagerPixelSpacing", None)
    meta = {
        "rows": int(arr.shape[0]), "cols": int(arr.shape[1]), "dtype": dtype, "samples": 3 if not mono else 1,
        "wc": wc, "ww": ww, "invert": photometric == "MONOCHROME1",
        "spacing": [float(spacing[0]), float(spacing[1])] if spacing is not None and len(spacing) >= 2 else None,
        "min": float(arr.min()), "max": float(arr.max()),
    }
    head = json.dumps(meta).encode()
    head += b" " * (-len(head) % 8)  # keep the pixel data 8-byte aligned for typed arrays
    return MAGIC + struct.pack("<I", len(head)) + head + np.ascontiguousarray(arr).tobytes()


def gzip_fast(data: bytes) -> bytes:
    return gzip.compress(data, compresslevel=1)
