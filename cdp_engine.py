import hashlib
import numpy as np
import cv2
from PIL import Image, ImageFilter

def generate_cdp_patch(ticket_id: str, size: int = 180, cell_size: int = 2) -> Image.Image:
    """
    Generates a deterministic, high-frequency Copy Detection Pattern (CDP)
    seeded by ticket_id. Standard printers preserve crisp micro-dots;
    photocopying/scanning degrades high-frequency energy.
    """
    seed_hex = hashlib.sha256(f"RAILGUARD-{ticket_id}".encode("utf-8")).hexdigest()
    seed_int = int(seed_hex[:8], 16)
    rng = np.random.default_rng(seed_int)

    grid_n = size // cell_size
    pattern = rng.choice([0, 255], size=(grid_n, grid_n), p=[0.48, 0.52]).astype(np.uint8)
    cdp_array = np.repeat(np.repeat(pattern, cell_size, axis=0), cell_size, axis=1)

    # Add thin outer calibration border
    cdp_array[:3, :] = 0
    cdp_array[-3:, :] = 0
    cdp_array[:, :3] = 0
    cdp_array[:, -3:] = 0

    return Image.fromarray(cdp_array, mode="L").convert("RGB")

def simulate_photocopy_attack(pil_img: Image.Image) -> Image.Image:
    """
    Simulates optical blurring + contrast shift + halftone noise
    typically introduced by a scanner/photocopier/re-print cycle.
    """
    blurred = pil_img.filter(ImageFilter.GaussianBlur(radius=1.35))
    arr = np.array(blurred, dtype=np.float32)
    noise = np.random.normal(0, 12.0, arr.shape)
    attacked = np.clip(arr * 0.92 + 14.0 + noise, 0, 255).astype(np.uint8)
    return Image.fromarray(attacked)

def analyze_cdp_sharpness(cdp_region_pil: Image.Image, threshold: float = 1800.0):
    """
    Measures high-frequency sharpness of the CDP patch using Laplacian variance.
    Returns (is_original: bool, score: float, verdict: str)
    """
    gray = np.array(cdp_region_pil.convert("L"))
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    if lap_var >= threshold:
        return True, round(lap_var, 2), "ORIGINAL_PRINT"
    return False, round(lap_var, 2), "PHOTOCOPY_DETECTED"
