"""Mesh helpers: GLB→OBJ without extra deps; optional FBX via Blender."""

from __future__ import annotations

import json
import logging
import os
import struct
import subprocess
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger(__name__)

_GLB_MAGIC = b"glTF"
_JSON_CHUNK = 0x4E4F534A
_BIN_CHUNK = 0x004E4942
_FLOAT = 5126
_UBYTE = 5121
_USHORT = 5123
_UINT = 5125
_COMPONENT_SIZE = {_UBYTE: 1, _USHORT: 2, _UINT: 4, _FLOAT: 4}
_TYPE_COUNT = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def convert_glb_to_obj(glb_path: str, obj_path: str) -> Optional[str]:
    """Write a triangle OBJ from a GLB. Returns obj_path or None."""
    source = Path(glb_path)
    if not source.is_file():
        return None
    try:
        document, blob = _read_glb(source.read_bytes())
        vertices, faces = _extract_triangles(document, blob)
        if not vertices or not faces:
            logger.warning("GLB has no triangle mesh: %s", glb_path)
            return None
        dest = Path(obj_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        lines = ["# ImageStudio OBJ", f"# vertices {len(vertices)}", f"# faces {len(faces)}"]
        for x, y, z in vertices:
            lines.append(f"v {x:.6f} {y:.6f} {z:.6f}")
        for a, b, c in faces:
            lines.append(f"f {a} {b} {c}")
        dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if dest.stat().st_size <= 0:
            return None
        return str(dest)
    except Exception as exc:
        logger.warning("GLB to OBJ failed: %s", exc)
        return None


def convert_to_fbx(glb_path: str, fbx_path: str, blender_path: Optional[str] = None) -> Optional[str]:
    """Convert GLB to FBX via Blender when available. Never raises."""
    script = Path(__file__).resolve().parent.parent.parent / "scripts" / "convert_fbx.py"
    blender_exe = _resolve_blender_exe(blender_path)

    if blender_exe and script.exists():
        try:
            subprocess.run(
                [blender_exe, "--background", "--python", str(script), "--", glb_path, fbx_path],
                check=True,
                capture_output=True,
                timeout=120,
            )
            if Path(fbx_path).exists() and Path(fbx_path).stat().st_size > 0:
                return fbx_path
        except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired) as exc:
            logger.warning("FBX conversion via Blender exe failed: %s", exc)

    try:
        if _export_fbx_with_bpy(glb_path, fbx_path):
            return fbx_path
    except Exception as exc:
        logger.warning("FBX conversion via bpy failed: %s", exc)

    logger.info("FBX skipped: Blender is not available")
    return None


def _read_glb(data: bytes) -> tuple[dict[str, Any], bytes]:
    if len(data) < 12 or data[:4] != _GLB_MAGIC:
        raise ValueError("not a GLB file")
    _version, length = struct.unpack_from("<II", data, 4)
    if length > len(data):
        raise ValueError("truncated GLB")
    offset = 12
    document: Optional[dict[str, Any]] = None
    blob = b""
    while offset + 8 <= len(data):
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        chunk = data[offset : offset + chunk_len]
        offset += chunk_len
        if chunk_type == _JSON_CHUNK:
            document = json.loads(chunk.decode("utf-8"))
        elif chunk_type == _BIN_CHUNK:
            blob = chunk
    if not isinstance(document, dict):
        raise ValueError("GLB JSON chunk missing")
    return document, blob


def _extract_triangles(document: dict[str, Any], blob: bytes) -> tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]:
    accessors = document.get("accessors") or []
    views = document.get("bufferViews") or []
    vertices: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    vertex_base = 0

    for mesh in document.get("meshes") or []:
        for primitive in mesh.get("primitives") or []:
            if int(primitive.get("mode", 4)) not in {4, 5, 6}:
                continue
            attrs = primitive.get("attributes") or {}
            pos_index = attrs.get("POSITION")
            if pos_index is None:
                continue
            positions = _read_accessor(accessors, views, blob, int(pos_index), expected="VEC3")
            if not positions:
                continue
            index_attr = primitive.get("indices")
            if index_attr is None:
                indices = list(range(len(positions)))
            else:
                raw = _read_accessor(accessors, views, blob, int(index_attr), expected="SCALAR")
                indices = [int(item[0]) for item in raw]
            mode = int(primitive.get("mode", 4))
            tris = _indices_to_triangles(indices, mode)
            for x, y, z, *_rest in positions:
                vertices.append((float(x), float(y), float(z)))
            for a, b, c in tris:
                faces.append((a + vertex_base + 1, b + vertex_base + 1, c + vertex_base + 1))
            vertex_base += len(positions)
    return vertices, faces


def _indices_to_triangles(indices: list[int], mode: int) -> list[tuple[int, int, int]]:
    triangles: list[tuple[int, int, int]] = []
    if mode == 4:
        for i in range(0, len(indices) - 2, 3):
            triangles.append((indices[i], indices[i + 1], indices[i + 2]))
        return triangles
    if mode == 5:
        for i in range(len(indices) - 2):
            a, b, c = indices[i], indices[i + 1], indices[i + 2]
            if i % 2:
                triangles.append((b, a, c))
            else:
                triangles.append((a, b, c))
        return triangles
    if mode == 6 and indices:
        hub = indices[0]
        for i in range(1, len(indices) - 1):
            triangles.append((hub, indices[i], indices[i + 1]))
    return triangles


def _read_accessor(
    accessors: list[dict[str, Any]],
    views: list[dict[str, Any]],
    blob: bytes,
    index: int,
    *,
    expected: str,
) -> list[tuple[float, ...]]:
    if index < 0 or index >= len(accessors):
        return []
    accessor = accessors[index]
    acc_type = accessor.get("type")
    if acc_type != expected:
        return []
    component = int(accessor.get("componentType", _FLOAT))
    count = int(accessor.get("count", 0))
    ncomp = _TYPE_COUNT.get(str(acc_type), 1)
    size = _COMPONENT_SIZE.get(component)
    if not size or count <= 0:
        return []
    view_index = accessor.get("bufferView")
    if view_index is None or int(view_index) >= len(views):
        return []
    view = views[int(view_index)]
    offset = int(view.get("byteOffset", 0)) + int(accessor.get("byteOffset", 0))
    stride = int(view.get("byteStride") or size * ncomp)
    fmt = { _FLOAT: "f", _UINT: "I", _USHORT: "H", _UBYTE: "B" }.get(component)
    if not fmt:
        return []
    values: list[tuple[float, ...]] = []
    unpack = struct.Struct("<" + fmt * ncomp)
    for i in range(count):
        start = offset + i * stride
        chunk = blob[start : start + size * ncomp]
        if len(chunk) < size * ncomp:
            break
        values.append(tuple(float(v) for v in unpack.unpack(chunk)))
    return values


def _resolve_blender_exe(blender_path: Optional[str] = None) -> Optional[str]:
    candidates = []
    if blender_path:
        candidates.append(blender_path)
    candidates.append("blender")
    pf = Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
    candidates.extend(str(p) for p in pf.glob("Blender Foundation/Blender */blender.exe"))
    local = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Blender Foundation"
    if local.exists():
        candidates.extend(str(p) for p in local.glob("Blender */blender.exe"))

    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate)
        if path.is_file():
            return str(path)
        if candidate == "blender":
            try:
                subprocess.run(
                    [candidate, "--version"],
                    capture_output=True,
                    check=True,
                    timeout=15,
                )
                return candidate
            except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
                continue
    return None


def _export_fbx_with_bpy(glb_path: str, fbx_path: str) -> bool:
    try:
        import bpy
    except ImportError:
        return False

    clay_diffuse = (0.91, 0.86, 0.78, 1.0)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=glb_path)

    clay_mat = bpy.data.materials.new(name="Clay")
    clay_mat.diffuse_color = clay_diffuse
    if hasattr(clay_mat, "use_nodes") and clay_mat.use_nodes:
        clay_mat.use_nodes = False

    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        obj.data.materials.clear()
        obj.data.materials.append(clay_mat)

    bpy.ops.export_scene.fbx(
        filepath=fbx_path,
        use_selection=False,
        embed_textures=False,
        path_mode="COPY",
    )
    return Path(fbx_path).exists() and Path(fbx_path).stat().st_size > 0
