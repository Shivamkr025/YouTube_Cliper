"""
AI 3D Character & Element Generator (glTF 2.0 Binary .GLB Exporter)
Supports:
1. Smart 3D Prompt Enhancer + Multi-Part 3D Blueprint via Gemini 3.5 Flash
2. Pure-Python Binary .GLB Exporter (zero external C++/DLL dependencies)
3. Pluggable Adapters for Tripo3D API (TRIPO_API_KEY) & Meshy AI API (MESHY_API_KEY)
"""

import os
import re
import json
import time
import math
import struct
import shutil
import base64
import logging
from typing import Dict, Any, List, Optional, Tuple
from urllib.parse import quote

import numpy as np
import requests

logger = logging.getLogger(__name__)


def _extract_json(raw: str) -> Any:
    text = (raw or "").strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    first_obj = text.find("{")
    first_arr = text.find("[")
    starts = [i for i in (first_obj, first_arr) if i != -1]
    if starts:
        start = min(starts)
        end = max(text.rfind("}"), text.rfind("]"))
        if end > start:
            text = text[start:end + 1]
    text = re.sub(r",\s*([}\]])", r"\1", text)
    return json.loads(text)


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")
    return s[:45] or f"model_{int(time.time())}"


def _hex_to_rgba(hex_str: str) -> List[float]:
    h = (hex_str or "#6366f1").strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        return [0.39, 0.4, 0.95, 1.0]
    try:
        r = int(h[0:2], 16) / 255.0
        g = int(h[2:4], 16) / 255.0
        b = int(h[4:6], 16) / 255.0
        return [round(r, 4), round(g, 4), round(b, 4), 1.0]
    except Exception:
        return [0.39, 0.4, 0.95, 1.0]


# ----------------------------------------------------------------------
# PURE-PYTHON PROCEDURAL MESH PRIMITIVES + BINARY .GLB (glTF 2.0) WRITER
# ----------------------------------------------------------------------
def _make_box() -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    # 24 vertices (4 per face for crisp flat normals)
    p = 0.5
    faces = [
        (([ -p,-p, p], [ p,-p, p], [ p, p, p], [-p, p, p]), [0, 0, 1]),
        (([  p,-p,-p], [-p,-p,-p], [-p, p,-p], [ p, p,-p]), [0, 0,-1]),
        (([ -p, p, p], [ p, p, p], [ p, p,-p], [-p, p,-p]), [0, 1, 0]),
        (([ -p,-p,-p], [ p,-p,-p], [ p,-p, p], [-p,-p, p]), [0,-1, 0]),
        (([  p,-p, p], [ p,-p,-p], [ p, p,-p], [ p, p, p]), [1, 0, 0]),
        (([ -p,-p,-p], [-p,-p, p], [-p, p, p], [-p, p,-p]), [-1,0, 0]),
    ]
    verts, norms, idxs = [], [], []
    for fi, (quad, n) in enumerate(faces):
        base = fi * 4
        for v in quad:
            verts.append(v)
            norms.append(n)
        idxs.extend([base, base + 1, base + 2, base, base + 2, base + 3])
    return np.array(verts, dtype=np.float32), np.array(norms, dtype=np.float32), np.array(idxs, dtype=np.uint16)


def _make_sphere(rings: int = 14, sectors: int = 20) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    verts, norms, idxs = [], [], []
    for r in range(rings + 1):
        phi = math.pi * r / rings
        y = 0.5 * math.cos(phi)
        rad = 0.5 * math.sin(phi)
        for s in range(sectors + 1):
            theta = 2.0 * math.pi * s / sectors
            x = rad * math.cos(theta)
            z = rad * math.sin(theta)
            nx, ny, nz = (x * 2.0, y * 2.0, z * 2.0)
            verts.append([x, y, z])
            norms.append([nx, ny, nz])
    for r in range(rings):
        for s in range(sectors):
            a = r * (sectors + 1) + s
            b = a + sectors + 1
            idxs.extend([a, b, a + 1, a + 1, b, b + 1])
    return np.array(verts, dtype=np.float32), np.array(norms, dtype=np.float32), np.array(idxs, dtype=np.uint16)


def _make_cylinder(sectors: int = 20, top_radius: float = 0.5) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    verts, norms, idxs = [], [], []
    # Side wall
    for i in range(sectors + 1):
        th = 2.0 * math.pi * i / sectors
        cx, cz = math.cos(th), math.sin(th)
        verts.append([0.5 * cx, -0.5, 0.5 * cz])
        norms.append([cx, 0.0, cz])
        verts.append([top_radius * cx, 0.5, top_radius * cz])
        norms.append([cx, 0.0, cz])
    for i in range(sectors):
        b = i * 2
        idxs.extend([b, b + 1, b + 2, b + 1, b + 3, b + 2])
    # Bottom cap
    bot_center = len(verts)
    verts.append([0.0, -0.5, 0.0]); norms.append([0.0, -1.0, 0.0])
    for i in range(sectors + 1):
        th = 2.0 * math.pi * i / sectors
        verts.append([0.5 * math.cos(th), -0.5, 0.5 * math.sin(th)])
        norms.append([0.0, -1.0, 0.0])
    for i in range(sectors):
        idxs.extend([bot_center, bot_center + 1 + i, bot_center + 2 + i])
    # Top cap
    if top_radius > 0.001:
        top_center = len(verts)
        verts.append([0.0, 0.5, 0.0]); norms.append([0.0, 1.0, 0.0])
        for i in range(sectors + 1):
            th = 2.0 * math.pi * i / sectors
            verts.append([top_radius * math.cos(th), 0.5, top_radius * math.sin(th)])
            norms.append([0.0, 1.0, 0.0])
        for i in range(sectors):
            idxs.extend([top_center, top_center + 2 + i, top_center + 1 + i])
    return np.array(verts, dtype=np.float32), np.array(norms, dtype=np.float32), np.array(idxs, dtype=np.uint16)


def _make_torus(major_r: float = 0.38, minor_r: float = 0.12, seg_u: int = 22, seg_v: int = 12) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    verts, norms, idxs = [], [], []
    for u in range(seg_u + 1):
        tu = 2.0 * math.pi * u / seg_u
        cu, su = math.cos(tu), math.sin(tu)
        for v in range(seg_v + 1):
            tv = 2.0 * math.pi * v / seg_v
            cv, sv = math.cos(tv), math.sin(tv)
            r = major_r + minor_r * cv
            x = r * cu
            y = minor_r * sv
            z = r * su
            nx = cv * cu
            ny = sv
            nz = cv * su
            verts.append([x, y, z])
            norms.append([nx, ny, nz])
    for u in range(seg_u):
        for v in range(seg_v):
            a = u * (seg_v + 1) + v
            b = a + seg_v + 1
            idxs.extend([a, b, a + 1, a + 1, b, b + 1])
    return np.array(verts, dtype=np.float32), np.array(norms, dtype=np.float32), np.array(idxs, dtype=np.uint16)


def _euler_deg_to_quat(rx: float, ry: float, rz: float) -> List[float]:
    rx, ry, rz = math.radians(rx), math.radians(ry), math.radians(rz)
    cx, sx = math.cos(rx / 2), math.sin(rx / 2)
    cy, sy = math.cos(ry / 2), math.sin(ry / 2)
    cz, sz = math.cos(rz / 2), math.sin(rz / 2)
    qx = sx * cy * cz - cx * sy * sz
    qy = cx * sy * cz + sx * cy * sz
    qz = cx * cy * sz - sx * sy * cz
    qw = cx * cy * cz + sx * sy * sz
    return [round(qx, 6), round(qy, 6), round(qz, 6), round(qw, 6)]


def build_glb_from_parts(parts: List[Dict[str, Any]], out_glb_path: str):
    """Compiles a list of 3D parts into a valid glTF 2.0 binary .GLB file."""
    shape_cache: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray]] = {
        "box": _make_box(),
        "sphere": _make_sphere(),
        "cylinder": _make_cylinder(top_radius=0.5),
        "cone": _make_cylinder(top_radius=0.0),
        "torus": _make_torus(),
    }

    bin_chunks = bytearray()
    buffer_views = []
    accessors = []
    materials = []
    meshes = []
    nodes = []

    def _pad4(b: bytearray):
        while len(b) % 4 != 0:
            b.append(0)

    for idx, part in enumerate(parts):
        shape_name = (part.get("shape") or "box").lower()
        if shape_name not in shape_cache:
            shape_name = "box"
        verts, norms, idxs = shape_cache[shape_name]

        # Append positions
        _pad4(bin_chunks)
        pos_offset = len(bin_chunks)
        pos_bytes = verts.tobytes()
        bin_chunks.extend(pos_bytes)
        pos_bv = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": pos_offset, "byteLength": len(pos_bytes), "target": 34962})
        pos_acc = len(accessors)
        vmin = verts.min(axis=0).tolist()
        vmax = verts.max(axis=0).tolist()
        accessors.append({
            "bufferView": pos_bv, "componentType": 5126, "count": len(verts),
            "type": "VEC3", "min": [float(x) for x in vmin], "max": [float(x) for x in vmax],
        })

        # Append normals
        _pad4(bin_chunks)
        norm_offset = len(bin_chunks)
        norm_bytes = norms.tobytes()
        bin_chunks.extend(norm_bytes)
        norm_bv = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": norm_offset, "byteLength": len(norm_bytes), "target": 34962})
        norm_acc = len(accessors)
        accessors.append({
            "bufferView": norm_bv, "componentType": 5126, "count": len(norms), "type": "VEC3",
        })

        # Append indices
        _pad4(bin_chunks)
        idx_offset = len(bin_chunks)
        idx_bytes = idxs.tobytes()
        bin_chunks.extend(idx_bytes)
        idx_bv = len(buffer_views)
        buffer_views.append({"buffer": 0, "byteOffset": idx_offset, "byteLength": len(idx_bytes), "target": 34963})
        idx_acc = len(accessors)
        accessors.append({
            "bufferView": idx_bv, "componentType": 5123, "count": len(idxs), "type": "SCALAR",
        })

        mat_idx = len(materials)
        materials.append({
            "name": part.get("name", f"mat_{idx}"),
            "pbrMetallicRoughness": {
                "baseColorFactor": _hex_to_rgba(part.get("color", "#6366f1")),
                "metallicFactor": float(max(0.0, min(1.0, part.get("metallic", 0.15)))),
                "roughnessFactor": float(max(0.05, min(1.0, part.get("roughness", 0.55)))),
            },
            "doubleSided": True,
        })

        mesh_idx = len(meshes)
        meshes.append({
            "name": part.get("name", f"part_{idx}"),
            "primitives": [{
                "attributes": {"POSITION": pos_acc, "NORMAL": norm_acc},
                "indices": idx_acc,
                "material": mat_idx,
            }],
        })

        pos = [float(x) for x in (part.get("pos") or [0, 0, 0])[:3]]
        scale = [float(x) for x in (part.get("scale") or [1, 1, 1])[:3]]
        rot = [float(x) for x in (part.get("rot") or [0, 0, 0])[:3]]
        nodes.append({
            "name": part.get("name", f"node_{idx}"),
            "mesh": mesh_idx,
            "translation": pos,
            "rotation": _euler_deg_to_quat(rot[0], rot[1], rot[2]),
            "scale": scale,
        })

    _pad4(bin_chunks)
    gltf_json = {
        "asset": {"version": "2.0", "generator": "CraftFlow AI 3D Studio"},
        "scene": 0,
        "scenes": [{"nodes": list(range(len(nodes)))}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "accessors": accessors,
        "bufferViews": buffer_views,
        "buffers": [{"byteLength": len(bin_chunks)}],
    }
    json_bytes = bytearray(json.dumps(gltf_json, separators=(",", ":")).encode("utf-8"))
    while len(json_bytes) % 4 != 0:
        json_bytes.extend(b" ")

    total_len = 12 + 8 + len(json_bytes) + 8 + len(bin_chunks)
    with open(out_glb_path, "wb") as f:
        # GLB Header
        f.write(struct.pack("<III", 0x46546C67, 2, total_len))
        # JSON Chunk
        f.write(struct.pack("<II", len(json_bytes), 0x4E4F534A))
        f.write(json_bytes)
        # BIN Chunk
        f.write(struct.pack("<II", len(bin_chunks), 0x004E4942))
        f.write(bin_chunks)


class Studio3DGenerator:
    """Generates game/web-ready .glb 3D models using Gemini + Built-in GLB / Tripo3D / Meshy adapters."""

    def __init__(self, models_dir: str):
        self.models_dir = os.path.abspath(models_dir)
        os.makedirs(self.models_dir, exist_ok=True)
        self.meta_file = os.path.join(self.models_dir, "models_meta.json")

    def _call_gemini(self, prompt: str, json_mode: bool = True) -> str:
        from google import genai
        keys = [
            os.getenv("GEMINI_API_KEY", "").strip(),
            os.getenv("GEMINI_API_KEY_BACKUP", "").strip(),
        ]
        keys = [k for k in keys if k]
        if not keys:
            raise RuntimeError("GEMINI_API_KEY is not configured. Please add it in API Keys & Cookies.")

        candidate_models = ["gemini-3.5-flash-lite", "gemini-3.5-flash", "gemini-3.8-flash"]
        cfg = {"response_mime_type": "application/json"} if json_mode else None
        last_err = None
        for idx, key in enumerate(keys):
            client = genai.Client(api_key=key)
            for model_name in candidate_models:
                for attempt in range(2):
                    try:
                        kwargs = {"model": model_name, "contents": prompt}
                        if cfg:
                            kwargs["config"] = cfg
                        resp = client.models.generate_content(**kwargs)
                        if resp.text:
                            return resp.text
                    except Exception as e:
                        last_err = e
                        err_s = str(e)
                        if ("503" in err_s or "429" in err_s) and attempt == 0:
                            time.sleep(1.5)
                            continue
                        break
        raise RuntimeError(f"Gemini API error: {last_err}")

    def enhance_prompt(self, user_prompt: str, style: str = "Low-Poly Game Ready") -> str:
        prompt = f"""
You are a Senior 3D Technical Artist.
Enhance this short user prompt into an optimized 3D asset generation prompt specifying clean topology, neutral studio lighting, centered pivot, and T-pose/A-pose if it's a character.
User prompt: "{user_prompt}"
Target style: "{style}"
Return ONLY a concise 1-2 sentence enhanced 3D prompt (no markdown).
"""
        try:
            return self._call_gemini(prompt, json_mode=False).strip()
        except Exception:
            return f"{user_prompt}, {style}, clean topology, centered pivot, game-ready 3D asset"

    def _generate_builtin_glb(self, enhanced_prompt: str, style: str, out_glb: str) -> Dict[str, Any]:
        """Uses Gemini to design a multi-part 3D assembly and compiles a real binary .GLB file."""
        prompt = f"""
You are a 3D Modeler. Design a detailed, recognizable, colorful multi-part 3D model for:
Prompt: "{enhanced_prompt}"
Style: "{style}"

Construct the 3D asset using 8 to 20 well-proportioned primitive parts (`box`, `sphere`, `cylinder`, `cone`, `torus`).
Coordinate rules:
- Y is UP (`pos: [x, y, z]`), ground is at `y = 0`, center X=0, Z=0.
- For characters: include legs/feet (y ~ 0.0-0.5), torso (y ~ 0.7-1.2), arms on sides (x ~ ±0.45), head (y ~ 1.55), eyes, and signature accessories (e.g. chef hat, apron, crown, headphones, sword, spatula, etc.)!
- For objects/icons (rocket, coin, chest, tree, car): build detailed layered parts with distinct vibrant hex colors.
- `rot` is Euler degrees `[rx, ry, rz]`, `scale` is `[sx, sy, sz]`.

Return ONLY valid JSON:
{{
  "model_name": "Short clean title",
  "parts": [
    {{
      "name": "torso",
      "shape": "cylinder",
      "pos": [0, 0.9, 0],
      "rot": [0, 0, 0],
      "scale": [0.65, 0.85, 0.5],
      "color": "#ffffff",
      "metallic": 0.1,
      "roughness": 0.6
    }}
  ]
}}
"""
        raw = self._call_gemini(prompt, json_mode=True)
        bp = _extract_json(raw)
        parts = bp.get("parts", [])
        if not parts:
            raise ValueError("Gemini returned empty 3D parts blueprint.")
        build_glb_from_parts(parts, out_glb)
        return {"model_name": bp.get("model_name", "AI 3D Model"), "parts_count": len(parts)}

    def _generate_concept_image(self, enhanced_prompt: str, out_png: str) -> Optional[str]:
        """Generates a clean Pixar-style 3D concept image on a neutral studio background via Pollinations (free)."""
        try:
            styled = f"{enhanced_prompt}, Pixar Disney 3D character render style, full body centered, soft studio lighting, plain solid dark grey background, no text, ultra detailed"
            url = f"https://image.pollinations.ai/prompt/{quote(styled)}?width=768&height=768&nologo=true"
            r = requests.get(url, timeout=45)
            if r.status_code == 200 and len(r.content) > 5000:
                with open(out_png, "wb") as f:
                    f.write(r.content)
                return out_png
        except Exception as e:
            logger.warning(f"Concept image generation notice: {e}")
        return None

    def _generate_via_huggingface(self, image_path: str, out_glb: str) -> Dict[str, Any]:
        """Converts a 2D Pixar/reference image to a real sculpted .GLB via HuggingFace Hunyuan3D-2 / TripoSR."""
        from gradio_client import Client, handle_file
        hf_token = os.getenv("HF_TOKEN", "").strip() or None

        def _extract_glb_from_res(res_obj) -> Optional[str]:
            if isinstance(res_obj, str) and res_obj.lower().endswith((".glb", ".gltf")) and os.path.exists(res_obj):
                return res_obj
            if isinstance(res_obj, dict):
                val = res_obj.get("value") or res_obj.get("path") or res_obj.get("url")
                if val:
                    return _extract_glb_from_res(val)
            if isinstance(res_obj, (list, tuple)):
                for item in res_obj:
                    found = _extract_glb_from_res(item)
                    if found:
                        return found
            return None

        # Try Tencent Hunyuan3D-2 first, then TripoSR
        spaces = [
            ("tencent/Hunyuan3D-2", "shape_generation"),
            ("stabilityai/TripoSR", "run"),
        ]
        last_err = None
        for space_id, fn_name in spaces:
            try:
                client = Client(space_id, token=hf_token)
                if space_id == "tencent/Hunyuan3D-2":
                    res = client.predict(image=handle_file(image_path), api_name=f"/{fn_name}")
                else:
                    res = client.predict(handle_file(image_path), True, 0.85, 256, api_name=f"/{fn_name}")
                glb_src = _extract_glb_from_res(res)
                if glb_src and os.path.exists(glb_src):
                    shutil.copy2(glb_src, out_glb)
                    return {"model_name": f"HF {space_id.split('/')[-1]} 3D", "parts_count": 1}
            except Exception as e:
                last_err = e
                logger.warning(f"HuggingFace Space '{space_id}' notice: {e}")
        raise RuntimeError(f"HuggingFace free GPU busy/unavailable ({last_err}). Add TRIPO_API_KEY or MESHY_API_KEY in Settings for instant Pixar-grade 3D!")

    def _generate_via_tripo3d(self, enhanced_prompt: str, out_glb: str, image_path: Optional[str] = None) -> Dict[str, Any]:
        key = os.getenv("TRIPO_API_KEY", "").strip()
        if not key:
            raise RuntimeError("TRIPO_API_KEY missing in .env / Settings.")

        task_payload: Dict[str, Any] = {"type": "text_to_model", "prompt": enhanced_prompt[:1000]}
        if image_path and os.path.exists(image_path):
            with open(image_path, "rb") as img_f:
                up = requests.post(
                    "https://api.tripo3d.ai/v2/openapi/upload",
                    headers={"Authorization": f"Bearer {key}"},
                    files={"file": (os.path.basename(image_path), img_f, "image/png")},
                    timeout=30,
                )
            if up.status_code == 200 and up.json().get("data", {}).get("image_token"):
                task_payload = {
                    "type": "image_to_model",
                    "file": {"type": "png", "file_token": up.json()["data"]["image_token"]},
                }

        r = requests.post(
            "https://api.tripo3d.ai/v2/openapi/task",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=task_payload,
            timeout=20,
        )
        r.raise_for_status()
        task_id = r.json()["data"]["task_id"]
        for _ in range(45):
            time.sleep(3)
            poll = requests.get(
                f"https://api.tripo3d.ai/v2/openapi/task/{task_id}",
                headers={"Authorization": f"Bearer {key}"},
                timeout=15,
            ).json()
            st = poll.get("data", {}).get("status")
            if st == "success":
                glb_url = poll["data"]["output"].get("pbr_model") or poll["data"]["output"].get("model")
                dl = requests.get(glb_url, timeout=60)
                with open(out_glb, "wb") as f:
                    f.write(dl.content)
                return {"model_name": enhanced_prompt[:40], "parts_count": 1}
            if st in ("failed", "cancelled"):
                raise RuntimeError(f"Tripo3D task failed: {poll}")
        raise TimeoutError("Tripo3D generation timed out.")

    def _generate_via_meshy(self, enhanced_prompt: str, out_glb: str, image_path: Optional[str] = None) -> Dict[str, Any]:
        key = os.getenv("MESHY_API_KEY", "").strip()
        if not key:
            raise RuntimeError("MESHY_API_KEY missing in .env / Settings.")

        if image_path and os.path.exists(image_path):
            with open(image_path, "rb") as f:
                b64 = base64.b64encode(f.read()).decode("utf-8")
            endpoint = "https://api.meshy.ai/v1/image-to-3d"
            payload = {"image_url": f"data:image/png;base64,{b64}", "enable_pbr": True}
        else:
            endpoint = "https://api.meshy.ai/v2/text-to-3d"
            payload = {"mode": "preview", "prompt": enhanced_prompt[:600], "art_style": "sculpture"}

        r = requests.post(
            endpoint,
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json=payload,
            timeout=20,
        )
        r.raise_for_status()
        task_id = r.json()["result"]
        for _ in range(45):
            time.sleep(3)
            poll = requests.get(
                f"{endpoint}/{task_id}",
                headers={"Authorization": f"Bearer {key}"},
                timeout=15,
            ).json()
            if poll.get("status") == "SUCCEEDED":
                glb_url = poll["model_urls"]["glb"]
                dl = requests.get(glb_url, timeout=60)
                with open(out_glb, "wb") as f:
                    f.write(dl.content)
                return {"model_name": enhanced_prompt[:40], "parts_count": 1}
            if poll.get("status") in ("FAILED", "EXPIRED"):
                raise RuntimeError(f"Meshy task failed: {poll}")
        raise TimeoutError("Meshy generation timed out.")

    def generate_model(
        self,
        user_prompt: str,
        style: str = "Stylized Character",
        engine: str = "huggingface",
        ref_image_path: Optional[str] = None,
    ) -> Dict[str, Any]:
        enhanced = self.enhance_prompt(user_prompt, style)
        slug = _slugify(user_prompt)
        ts = int(time.time())
        filename = f"{slug}_{ts}.glb"
        out_glb = os.path.join(self.models_dir, filename)
        concept_filename = f"{slug}_{ts}_concept.png"
        concept_path = os.path.join(self.models_dir, concept_filename)

        active_img = ref_image_path if (ref_image_path and os.path.exists(ref_image_path)) else None
        if active_img:
            shutil.copy2(active_img, concept_path)
        elif engine in ("huggingface", "tripo3d", "meshy"):
            active_img = self._generate_concept_image(enhanced, concept_path)

        used_engine = engine
        notice = ""
        if engine == "tripo3d" and os.getenv("TRIPO_API_KEY", "").strip():
            info = self._generate_via_tripo3d(enhanced, out_glb, image_path=active_img)
        elif engine == "meshy" and os.getenv("MESHY_API_KEY", "").strip():
            info = self._generate_via_meshy(enhanced, out_glb, image_path=active_img)
        elif engine == "huggingface" and active_img:
            try:
                info = self._generate_via_huggingface(active_img, out_glb)
            except Exception as hf_err:
                used_engine = "builtin_fallback"
                notice = str(hf_err)
                info = self._generate_builtin_glb(enhanced, style, out_glb)
        else:
            used_engine = "builtin"
            info = self._generate_builtin_glb(enhanced, style, out_glb)

        size_kb = max(1, os.path.getsize(out_glb) // 1024)
        entry = {
            "filename": filename,
            "model_url": f"/media/models/{filename}",
            "concept_image_url": f"/media/models/{concept_filename}" if os.path.exists(concept_path) else None,
            "name": info.get("model_name", user_prompt[:45]),
            "prompt": user_prompt,
            "enhanced_prompt": enhanced,
            "style": style,
            "engine": used_engine,
            "notice": notice,
            "parts_count": info.get("parts_count", 1),
            "size_kb": size_kb,
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        self._save_meta(entry)
        return entry

    def _load_meta(self) -> List[Dict[str, Any]]:
        if os.path.exists(self.meta_file):
            try:
                with open(self.meta_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return []

    def _save_meta(self, entry: Dict[str, Any]):
        items = [x for x in self._load_meta() if x.get("filename") != entry["filename"]]
        items.insert(0, entry)
        with open(self.meta_file, "w", encoding="utf-8") as f:
            json.dump(items[:100], f, indent=2, ensure_ascii=False)

    def list_models(self) -> List[Dict[str, Any]]:
        meta_map = {m["filename"]: m for m in self._load_meta()}
        out = []
        if not os.path.exists(self.models_dir):
            return out
        files = [f for f in os.listdir(self.models_dir) if f.lower().endswith(".glb")]
        files.sort(key=lambda x: os.path.getmtime(os.path.join(self.models_dir, x)), reverse=True)
        for f in files:
            m = meta_map.get(f, {})
            out.append({
                "filename": f,
                "model_url": f"/media/models/{f}",
                "name": m.get("name", f.replace(".glb", "")),
                "prompt": m.get("prompt", ""),
                "enhanced_prompt": m.get("enhanced_prompt", ""),
                "style": m.get("style", "Low-Poly Game Ready"),
                "engine": m.get("engine", "builtin"),
                "size_kb": max(1, os.path.getsize(os.path.join(self.models_dir, f)) // 1024),
                "created_at": m.get("created_at", ""),
            })
        return out

    def delete_model(self, filename: str) -> bool:
        safe = os.path.basename(filename)
        path = os.path.join(self.models_dir, safe)
        if os.path.exists(path):
            os.remove(path)
            items = [x for x in self._load_meta() if x.get("filename") != safe]
            with open(self.meta_file, "w", encoding="utf-8") as f:
                json.dump(items, f, indent=2, ensure_ascii=False)
            return True
        return False
