"""Synthetic DICOM files for tests and the demo: a small chest-CT-like phantom.

It is drawn, not a real patient: an elliptical body (soft tissue), two lungs (air),
a heart, a spine and ribs (bone), changing slightly along the body.
"""
from __future__ import annotations

import io

import numpy as np
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import CTImageStorage, ExplicitVRLittleEndian, RLELossless, generate_uid


def phantom_slice(n: int, total: int, size: int = 128) -> np.ndarray:
    y, x = np.mgrid[0:size, 0:size].astype(np.float32) / size * 2 - 1
    t = n / max(total - 1, 1)
    img = np.full((size, size), -1000.0, dtype=np.float32)            # air
    body = (x / 0.86) ** 2 + ((y - 0.02) / 0.62) ** 2 < 1
    img[body] = 30                                                     # soft tissue
    img[(x / 0.83) ** 2 + ((y - 0.02) / 0.59) ** 2 > 1] = np.where(body, -90, -1000)[
        (x / 0.83) ** 2 + ((y - 0.02) / 0.59) ** 2 > 1]                # fat under the skin
    lung_r = 0.30 + 0.08 * np.sin(np.pi * t)
    for cx in (-0.38, 0.38):
        lung = ((x - cx) / lung_r) ** 2 + ((y + 0.02) / (0.42 + 0.05 * np.sin(np.pi * t))) ** 2 < 1
        img[lung & body] = -820
        vessels = lung & (np.sin(x * 40 + n * .3) * np.sin(y * 37) > 0.93)
        img[vessels] = -350
    heart = ((x + 0.08) / (0.2 + 0.1 * t)) ** 2 + ((y + 0.05) / (0.22 + 0.06 * t)) ** 2 < 1
    img[heart] = 45
    spine = (x / 0.1) ** 2 + ((y - 0.45) / 0.1) ** 2 < 1
    img[spine] = 700
    img[(x / 0.05) ** 2 + ((y - 0.45) / 0.05) ** 2 < 1] = 250
    ring = np.abs(np.hypot(x / 0.8, (y - 0.02) / 0.57) - 1) < 0.025
    ribs = ring & (np.cos(np.arctan2(y, x) * 9 + t * 4) > 0.2)
    img[ribs & body] = 600
    noise = np.random.default_rng(n).normal(0, 12, img.shape)
    return np.clip(img + noise, -1024, 3071)


def make_ct(n: int, total: int, *, study_uid: str, series_uid: str, patient: str = "PATEL^RAVI",
            size: int = 128, compress: bool = False, description: str = "CT Chest") -> bytes:
    hu = phantom_slice(n, total, size)
    raw = (hu + 1024).astype(np.uint16)                                 # stored values, intercept -1024
    meta = FileMetaDataset()
    meta.MediaStorageSOPClassUID = CTImageStorage
    meta.MediaStorageSOPInstanceUID = generate_uid()
    meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds = Dataset()
    ds.file_meta = meta
    ds.SOPClassUID, ds.SOPInstanceUID = CTImageStorage, meta.MediaStorageSOPInstanceUID
    ds.StudyInstanceUID, ds.SeriesInstanceUID = study_uid, series_uid
    ds.PatientName, ds.PatientID = patient, "DEMO-001"
    ds.Modality, ds.BodyPartExamined = "CT", "CHEST"
    ds.StudyDescription, ds.SeriesDescription = description, "Axial 5 mm"
    ds.StudyDate, ds.SeriesNumber, ds.InstanceNumber = "20261224", 2, n + 1
    ds.SliceLocation = -150 + n * 5.0
    ds.ImagePositionPatient = [-170, -170, ds.SliceLocation]
    ds.PixelSpacing = [340 / size, 340 / size]
    ds.SliceThickness = 5
    ds.Rows = ds.Columns = size
    ds.SamplesPerPixel, ds.PhotometricInterpretation = 1, "MONOCHROME2"
    ds.BitsAllocated, ds.BitsStored, ds.HighBit, ds.PixelRepresentation = 16, 12, 11, 0
    ds.RescaleIntercept, ds.RescaleSlope = -1024, 1
    ds.WindowCenter, ds.WindowWidth = 40, 400
    ds.PixelData = raw.tobytes()
    if compress:
        ds.compress(RLELossless, raw)
    buf = io.BytesIO()
    ds.save_as(buf, enforce_file_format=True)
    return buf.getvalue()


def ct_series(count: int = 6, **kw) -> list[bytes]:
    study, series = generate_uid(), generate_uid()
    return [make_ct(i, count, study_uid=study, series_uid=series, **kw) for i in range(count)]
