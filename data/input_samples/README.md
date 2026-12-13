# THADAM Input Samples (`data/input_samples`)

This directory holds reference input media for testing THADAM's forensic pipeline and distinguishing **authentic/original** images from **AI-generated** images.

## Directory Structure

- `original/` — Authentic photographs (with intact camera/source metadata where available).
- `ai_generated/` — AI-generated or synthetic images for deepfake/synthetic media detection testing.

## How to Test in THADAM

1. Open the THADAM web console (or call `POST /api/media/upload` / `POST /api/investigations`).
2. Upload an image from `original/` and an image from `ai_generated/`.
3. Compare the **Visual Forensics** (ELA, noise/resampling, perceptual hash), **Media Provenance** (EXIF/XMP/C2PA), and **Verdict & Confidence** outputs.
