#!/usr/bin/env python3
"""Jianying 5.9 editable-draft builder with simple edits and reference-video color matching."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import pymediainfo
from PIL import Image

try:
    import pyJianYingDraft as draft
except Exception as exc:  # pragma: no cover - shown to the agent
    print(json.dumps({"ok": False, "error": f"pyJianYingDraft import failed: {exc}"}, ensure_ascii=False))
    raise SystemExit(1)

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
TARGET_JIANYING = "5.9"
DEFAULT_DRAFT_ROOTS = [
    Path(r"D:\jianying\JianyingPro Drafts"),
    Path(os.environ.get("LOCALAPPDATA", "")) / "JianyingPro/User Data/Projects/com.lveditor.draft",
]
LUT_SIZE = 33


def emit(data):
    print(json.dumps(data, ensure_ascii=False, indent=2))


def die(message, **extra):
    emit({"ok": False, "error": message, **extra})
    raise SystemExit(1)


def parse_seconds(value, default=None):
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if not text:
        return default
    if ":" in text:
        parts = text.split(":")
        if len(parts) not in (2, 3):
            raise ValueError(f"bad time value: {value!r}")
        parts = [float(p) for p in parts]
        return parts[0] * 3600 + parts[1] * 60 + parts[2] if len(parts) == 3 else parts[0] * 60 + parts[1]
    return float(text)


def run(cmd, cwd=None):
    result = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise RuntimeError(f"command failed ({result.returncode}): {detail[-1200:]}")
    return result


def probe_media(path):
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"media file not found: {path}")
    gen = imageio_ffmpeg.read_frames(str(path), pix_fmt="rgb24")
    try:
        meta = next(gen)
    finally:
        gen.close()
    duration = float(meta.get("duration") or 0)
    # pyJianYingDraft uses MediaInfo's video-track duration, which can be a few
    # milliseconds shorter than ffmpeg's container duration. Use the same source
    # of truth so draft source/target ranges never overshoot the material.
    try:
        info = pymediainfo.MediaInfo.parse(str(path), mediainfo_options={"File_TestContinuousFileNames": "0"})
        video_track = info.video_tracks[0] if info.video_tracks else None
        general_track = info.general_tracks[0] if info.general_tracks else None
        if video_track is not None:
            exact_ms = getattr(video_track, "duration", None) or getattr(general_track, "duration", None)
            if exact_ms:
                duration = round(float(exact_ms) * 1000) / 1_000_000
    except Exception:
        pass
    if duration <= 0:
        raise ValueError(f"media duration is not available: {path}")
    size = meta.get("size") or meta.get("source_size") or (0, 0)
    return {
        "path": str(path),
        "duration": duration,
        "durationUs": int(round(duration * 1_000_000)),
        "fps": float(meta.get("fps") or 30),
        "width": int(size[0]),
        "height": int(size[1]),
        "rotate": int(meta.get("rotate") or 0),
        "audio_codec": meta.get("audio_codec") or None,
    }


# --- sRGB <-> CIELAB (D65), enough for global statistical matching -------------

def srgb_to_linear(rgb):
    rgb = np.asarray(rgb, dtype=np.float64)
    return np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(rgb):
    rgb = np.clip(np.asarray(rgb, dtype=np.float64), 0.0, 1.0)
    return np.where(rgb <= 0.0031308, rgb * 12.92, 1.055 * (rgb ** (1 / 2.4)) - 0.055)


def rgb_to_lab(rgb):
    linear = srgb_to_linear(np.clip(rgb, 0.0, 1.0))
    x = 0.4124564 * linear[..., 0] + 0.3575761 * linear[..., 1] + 0.1804375 * linear[..., 2]
    y = 0.2126729 * linear[..., 0] + 0.7151522 * linear[..., 1] + 0.0721750 * linear[..., 2]
    z = 0.0193339 * linear[..., 0] + 0.1191920 * linear[..., 1] + 0.9503041 * linear[..., 2]
    x, y, z = x / 0.95047, y / 1.0, z / 1.08883
    eps, kappa = 0.008856, 903.3
    fx = np.where(x > eps, np.cbrt(x), (kappa * x + 16) / 116)
    fy = np.where(y > eps, np.cbrt(y), (kappa * y + 16) / 116)
    fz = np.where(z > eps, np.cbrt(z), (kappa * z + 16) / 116)
    return np.stack((116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)), axis=-1)


def lab_to_rgb(lab):
    lab = np.asarray(lab, dtype=np.float64)
    fy = (lab[..., 0] + 16) / 116
    fx = fy + lab[..., 1] / 500
    fz = fy - lab[..., 2] / 200
    eps, kappa = 0.008856, 903.3
    x = np.where(fx ** 3 > eps, fx ** 3, (116 * fx - 16) / kappa) * 0.95047
    y = np.where(fy ** 3 > eps, fy ** 3, (116 * fy - 16) / kappa)
    z = np.where(fz ** 3 > eps, fz ** 3, (116 * fz - 16) / kappa) * 1.08883
    r = 3.2404542 * x - 1.5371385 * y - 0.4985314 * z
    g = -0.9692660 * x + 1.8760108 * y + 0.0415560 * z
    b = 0.0556434 * x - 0.2040259 * y + 1.0572252 * z
    return np.clip(linear_to_srgb(np.stack((r, g, b), axis=-1)), 0.0, 1.0)


def extract_frame(video, at_seconds, out_png, width=256):
    cmd = [
        FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{max(0.0, at_seconds):.3f}", "-i", str(video),
        "-frames:v", "1", "-vf", f"scale={width}:-2:flags=bilinear", str(out_png),
    ]
    run(cmd)


def sample_stats(video, start, duration, fractions, temp_parent):
    Path(temp_parent).mkdir(parents=True, exist_ok=True)
    # Do not use tempfile.mkdtemp here: on this Windows sandbox its restrictive
    # directory permissions prevent ffmpeg from writing the extracted frames.
    tmp = Path(temp_parent) / f"jy-frames-{os.getpid()}-{uuid.uuid4().hex[:8]}"
    tmp.mkdir(parents=True, exist_ok=False)
    arrays = []
    try:
        for index, fraction in enumerate(fractions):
            t = start + duration * fraction
            frame_path = tmp / f"frame-{index}.png"
            extract_frame(video, t, frame_path)
            with Image.open(frame_path) as image:
                arr = np.asarray(image.convert("RGB"), dtype=np.float64) / 255.0
            arrays.append(arr.reshape(-1, 3))
        pixels = np.concatenate(arrays, axis=0)
        lab = rgb_to_lab(pixels)
        return {
            "mean": [round(float(v), 4) for v in lab.mean(axis=0)],
            "std": [round(float(v), 4) for v in lab.std(axis=0)],
            "frames": len(fractions),
            "pixels": int(pixels.shape[0]),
            "fractions": fractions,
        }
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def fractions_for(duration, count=5):
    if duration < 0.6:
        count = min(count, 2)
    return [float(round(v, 4)) for v in np.linspace(0.12, 0.88, count)]


def match_lab(lab, target_stats, reference_stats, strength):
    tmean = np.asarray(target_stats["mean"], dtype=np.float64)
    tstd = np.asarray(target_stats["std"], dtype=np.float64)
    rmean = np.asarray(reference_stats["mean"], dtype=np.float64)
    rstd = np.asarray(reference_stats["std"], dtype=np.float64)
    scale = np.clip(rstd / np.maximum(tstd, 0.5), 0.25, 4.0)
    mapped = (lab - tmean) * scale + rmean
    joined = lab + strength * (mapped - lab)
    joined[..., 0] = np.clip(joined[..., 0], 0.0, 100.0)
    joined[..., 1:] = np.clip(joined[..., 1:], -128.0, 127.0)
    return joined


def write_cube(path, title, target_stats, reference_stats, strength):
    size = LUT_SIZE
    values = np.linspace(0.0, 1.0, size)
    b, g, r = np.meshgrid(values, values, values, indexing="ij")
    rgb = np.stack((r, g, b), axis=-1).reshape(-1, 3)
    lab = rgb_to_lab(rgb)
    mapped = lab_to_rgb(match_lab(lab, target_stats, reference_stats, strength))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="ascii", newline="\n") as handle:
        handle.write(f'TITLE "{title}"\n')
        handle.write(f"LUT_3D_SIZE {size}\n")
        handle.write("DOMAIN_MIN 0.0 0.0 0.0\n")
        handle.write("DOMAIN_MAX 1.0 1.0 1.0\n")
        for row in mapped:
            handle.write(f"{row[0]:.6f} {row[1]:.6f} {row[2]:.6f}\n")
    return path


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name)).strip().strip(".")
    if not name:
        raise ValueError("draftName is empty after sanitizing")
    return name[:120]


def find_ffmpeg():
    return FFMPEG


def detect_draft_root(requested=None):
    candidates = []
    if requested:
        candidates.append(Path(requested))
    env = os.environ.get("JY_DRAFT_ROOT")
    if env:
        candidates.append(Path(env))
    candidates.extend(DEFAULT_DRAFT_ROOTS)
    for candidate in candidates:
        try:
            if candidate.is_dir():
                return candidate.resolve()
        except OSError:
            continue
    return None


def jianying_versions():
    found = []
    old_root = Path(r"D:\jianying\JianyingPro")
    if old_root.is_dir():
        for child in old_root.iterdir():
            if child.is_dir() and re.match(r"^\d+(?:\.\d+)+", child.name):
                found.append({"path": str(old_root), "version": child.name, "target": child.name.startswith(TARGET_JIANYING + ".")})
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "JianyingPro/Apps"
    if local.is_dir():
        for child in local.iterdir():
            if child.is_dir() and re.match(r"^\d+(?:\.\d+)+", child.name):
                found.append({"path": str(local), "version": child.name, "target": False})
    return found


def cmd_doctor(args):
    py_version = sys.version.split()[0]
    deps = {}
    for package in ("pyJianYingDraft", "numpy", "Pillow", "imageio-ffmpeg"):
        try:
            deps[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            deps[package] = None
    root = detect_draft_root(args.draft_root)
    versions = jianying_versions()
    ok = all(deps.values()) and root is not None and Path(FFMPEG).is_file()
    emit({
        "ok": bool(ok),
        "python": py_version,
        "dependencies": deps,
        "ffmpeg": FFMPEG,
        "draftRoot": str(root) if root else None,
        "jianyingVersions": versions,
        "targetJianying": TARGET_JIANYING,
        "notes": [
            "Target is the old Jianying Pro 5.9 draft format (draft_content.json).",
            "Opening a newly generated draft in Jianying fills metadata and registers it; auto-save is expected.",
        ],
    })


def cmd_probe(args):
    emit({"ok": True, "media": [probe_media(path) for path in args.paths]})


def cmd_build(args):
    request_path = Path(args.request)
    if not request_path.is_file():
        die(f"request file not found: {request_path}")
    try:
        request = json.loads(request_path.read_text(encoding="utf-8"))
    except Exception as exc:
        die(f"invalid request JSON: {exc}")

    job_dir = Path(args.job_dir or request.get("jobDir") or Path.cwd() / ".jianying-jobs" / datetime.now().strftime("%Y%m%d-%H%M%S")).resolve()
    job_dir.mkdir(parents=True, exist_ok=True)
    looks_dir = job_dir / "looks"
    graded_dir = job_dir / "graded"
    looks_dir.mkdir(exist_ok=True)
    graded_dir.mkdir(exist_ok=True)

    draft_root = detect_draft_root(args.draft_root or request.get("draftRoot"))
    if draft_root is None:
        die("could not find a Jianying drafts directory; pass --draft-root", jobDir=str(job_dir))

    clips = request.get("clips")
    if not isinstance(clips, list) or not clips:
        die("request.clips must be a non-empty list", jobDir=str(job_dir))

    draft_name = safe_name(request.get("draftName") or "JY_Edit_" + datetime.now().strftime("%Y%m%d_%H%M%S"))
    reference_path = request.get("referenceVideo")
    color_cfg = request.get("color") or {}
    color_enabled = bool(color_cfg.get("enabled", bool(reference_path)))
    color_strength = float(color_cfg.get("strength", 0.8))
    if not 0.0 <= color_strength <= 1.0:
        die("color.strength must be between 0 and 1", jobDir=str(job_dir))
    if color_enabled and not reference_path:
        die("color.enabled is true but referenceVideo is missing", jobDir=str(job_dir))

    resolved_clips = []
    for index, raw in enumerate(clips, 1):
        if not isinstance(raw, dict) or not raw.get("path"):
            die(f"clips[{index - 1}] needs a path", jobDir=str(job_dir))
        media = Path(raw["path"])
        if not media.is_file():
            die(f"clip not found: {media}", jobDir=str(job_dir))
        meta = probe_media(media)
        start = parse_seconds(raw.get("in"), 0.0)
        end = parse_seconds(raw.get("out"), meta["duration"])
        if start < 0 or end <= start or end > meta["duration"] + 0.05:
            die(f"invalid in/out for {media}: in={start} out={end} duration={meta['duration']}", jobDir=str(job_dir))
        resolved_clips.append({
            "path": str(media.resolve()),
            "probe": meta,
            "in": float(start),
            "out": float(min(end, meta["duration"])),
            "duration": float(min(end, meta["duration"]) - start),
            "label": raw.get("label") or f"clip-{index}",
        })

    reference_meta = None
    reference_stats = None
    if color_enabled:
        reference_path = Path(reference_path)
        if not reference_path.is_file():
            die(f"reference video not found: {reference_path}", jobDir=str(job_dir))
        reference_meta = probe_media(reference_path)
        reference_stats = sample_stats(reference_path, 0.0, reference_meta["duration"], fractions_for(reference_meta["duration"], 8), job_dir)
        with (job_dir / "analysis.json").open("w", encoding="utf-8") as handle:
            json.dump({"reference": {"path": str(reference_path), "stats": reference_stats}}, handle, ensure_ascii=False, indent=2)

    width = int(request.get("width") or resolved_clips[0]["probe"]["width"])
    height = int(request.get("height") or resolved_clips[0]["probe"]["height"])
    fps = int(round(float(request.get("fps") or resolved_clips[0]["probe"]["fps"] or 30)))

    processed = []
    for index, clip in enumerate(resolved_clips, 1):
        duration = clip["duration"]
        item = {
            "label": clip["label"],
            "source": clip["path"],
            "in": clip["in"],
            "out": clip["out"],
            "requestedDuration": duration,
            "graded": False,
        }
        if color_enabled:
            stats = sample_stats(clip["path"], clip["in"], duration, fractions_for(duration, 5), job_dir)
            lut_path = looks_dir / f"clip-{index:02d}.cube"
            write_cube(lut_path, f"JY reference match {index:02d}", stats, reference_stats, color_strength)
            graded_path = graded_dir / f"clip-{index:02d}.mp4"
            lut_rel = str(lut_path.relative_to(job_dir)).replace("\\", "/")
            cmd = [
                FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{clip['in']:.3f}", "-i", clip["path"], "-t", f"{duration:.3f}",
                "-map", "0:v:0", "-map", "0:a?",
                "-vf", f"format=rgb24,lut3d={lut_rel},format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
                "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                "-movflags", "+faststart", str(graded_path),
            ]
            try:
                run(cmd, cwd=job_dir)
            except Exception as exc:
                die(f"grading failed for {clip['path']}: {exc}", jobDir=str(job_dir))
            graded_meta = probe_media(graded_path)
            timeline_duration = min(duration, graded_meta["duration"])
            clip["timeline_duration"] = timeline_duration
            graded_stats = sample_stats(graded_path, 0.0, timeline_duration, fractions_for(timeline_duration, 4), job_dir)
            mean_gap = lambda s: round(sum(abs(s["mean"][k] - reference_stats["mean"][k]) for k in range(3)) / 3.0, 4)
            item.update({
                "graded": True,
                "gradedPath": str(graded_path),
                "lut": str(lut_path),
                "gradedDuration": graded_meta["duration"],
                "timelineDuration": timeline_duration,
                "targetStats": stats,
                "gradedStats": graded_stats,
                "beforeMeanGapLab": mean_gap(stats),
                "afterMeanGapLab": mean_gap(graded_stats),
            })
            clip["timeline_path"] = str(graded_path)
        else:
            clip["timeline_path"] = clip["path"]
            clip["timeline_duration"] = duration
            item["timelineDuration"] = duration
        item["timelinePath"] = clip["timeline_path"]
        processed.append(item)

    # Final timeline positions must use the actual material durations. The
    # re-encoded graded clip can be a few milliseconds shorter than ffmpeg's
    # container duration; overshooting it makes pyJianYingDraft reject the range.
    cursor = 0.0
    for item, clip in zip(processed, resolved_clips):
        item["duration"] = clip["timeline_duration"]
        item["start"] = cursor
        item["timelineDuration"] = clip["timeline_duration"]
        cursor += clip["timeline_duration"]

    if reference_stats is not None:
        analysis_path = job_dir / "analysis.json"
        analysis = json.loads(analysis_path.read_text(encoding="utf-8"))
        analysis["clips"] = processed
        analysis["colorStrength"] = color_strength
        analysis_path.write_text(json.dumps(analysis, ensure_ascii=False, indent=2), encoding="utf-8")

    subtitles = request.get("subtitles")
    sub_path = None
    if subtitles:
        sub_path = Path(subtitles)
        if not sub_path.is_file():
            die(f"subtitle file not found: {sub_path}", jobDir=str(job_dir))

    folder = draft.DraftFolder(str(draft_root))
    if folder.has_draft(draft_name):
        die(f"draft already exists: {draft_name}", jobDir=str(job_dir))
    draft_path = draft_root / draft_name
    created = False
    try:
        script = folder.create_draft(draft_name, width, height, fps, allow_replace=False)
        created = True
        script.append_track(draft.TrackSpec(draft.TrackType.video, "video"))
        cursor = 0.0
        for clip in resolved_clips:
            target_range = draft.trange_seconds(cursor, duration=clip["timeline_duration"])
            if color_enabled:
                segment = draft.VideoSegment(str(clip["timeline_path"]), target_range)
            else:
                source_range = draft.trange_seconds(clip["in"], duration=clip["duration"])
                segment = draft.VideoSegment(str(clip["timeline_path"]), target_range, source_timerange=source_range)
            script.add_segment(segment, "video")
            cursor += clip["timeline_duration"]
        if sub_path is not None:
            script.import_srt(str(sub_path), track_name="subtitle")
        script.save()
        content_path = draft_path / "draft_content.json"
        if not content_path.is_file():
            raise RuntimeError("draft file was not written")
        content = json.loads(content_path.read_text(encoding="utf-8"))
    except Exception as exc:
        if created:
            shutil.rmtree(draft_path, ignore_errors=True)
        die(f"draft creation failed: {exc}", jobDir=str(job_dir))

    manifest = {
        "ok": True,
        "draftName": draft_name,
        "draftRoot": str(draft_root),
        "draftPath": str(draft_path),
        "jobDir": str(job_dir),
        "durationSeconds": cursor,
        "fps": fps,
        "canvas": {"width": width, "height": height},
        "clips": processed,
        "color": {
            "enabled": color_enabled,
            "strength": color_strength,
            "method": "LAB mean/std transfer baked into intermediates" if color_enabled else None,
            "referenceVideo": str(reference_path) if color_enabled else None,
            "referenceStats": reference_stats,
            "note": "Global statistical look match, not Jianying's AI color clone; review visually." if color_enabled else None,
        },
        "subtitles": request.get("subtitles"),
        "contentTracks": [{"type": t.get("type"), "segments": len(t.get("segments", [])), "name": t.get("name")} for t in content.get("tracks", [])],
        "verification": {
            "draftFilesWritten": True,
            "jianyingOpened": False,
            "note": "Open the new draft in the old Jianying 5.9 app to refresh metadata/register it and review; auto-save on open is expected.",
        },
    }
    (job_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    emit(manifest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    doctor = sub.add_parser("doctor")
    doctor.add_argument("--draft-root")
    doctor.set_defaults(func=cmd_doctor)
    probe = sub.add_parser("probe")
    probe.add_argument("paths", nargs="+")
    probe.set_defaults(func=cmd_probe)
    build = sub.add_parser("build")
    build.add_argument("--request", required=True)
    build.add_argument("--job-dir")
    build.add_argument("--draft-root")
    build.set_defaults(func=cmd_build)
    args = parser.parse_args()
    try:
        args.func(args)
    except SystemExit:
        raise
    except Exception as exc:
        die(str(exc))


if __name__ == "__main__":
    main()
