"""Locate active VB-CABLE endpoints by Windows driver identity, not display name."""

import re

from pycaw.constants import DEVICE_STATE, EDataFlow
from pycaw.pycaw import AudioUtilities

PKEY_DEVICE_DESC = "{A45C254E-DF1C-4EFD-8020-67D146A850E0} 2"
PKEY_INF_SECTION = "{A8B865DD-2E3D-4094-AD97-E593A70C75D6} 6"
PKEY_MATCHING_DEVICE_ID = "{A8B865DD-2E3D-4094-AD97-E593A70C75D6} 8"
PKEY_PARENT_PNP = "{B3F8FA53-0004-438E-9003-51A46E139BFC} 2"
PKEY_ADAPTER_NAME = "{B3F8FA53-0004-438E-9003-51A46E139BFC} 6"
PKEY_KS_PATH = "{233164C8-1B2C-4C7D-BC68-B671687A2567} 1"
PKEY_FORM_FACTOR = "{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E} 0"
PKEY_KS_NODETYPE = "{1DA5D803-D492-4EDD-8C23-E0C0FFEE7F0E} 8"

KSNODETYPE_SPEAKER = "{DFF21CE1-F70F-11D0-B917-00A0C9223196}"
_VBCABLE_NAME_RE = re.compile(r"\((?:\d+-\s*)?VB-Audio Virtual Cable\)$", re.IGNORECASE)
_CH16_RE = re.compile(r"16\s*ch", re.IGNORECASE)


def _prop(device, key):
    props = getattr(device, "properties", None) or {}
    return props.get(key)


def _str_prop(device, key):
    val = _prop(device, key)
    return val if isinstance(val, str) else ""


def is_vbcable(device):
    """Return True if an active CoreAudio endpoint belongs to VB-Audio Virtual Cable."""
    if _str_prop(device, PKEY_MATCHING_DEVICE_ID).lower() == "vbaudiovacwdm":
        return True
    if _str_prop(device, PKEY_INF_SECTION).lower().startswith("vbcableinst"):
        return True
    if "vbaudiovacwdm" in _str_prop(device, PKEY_KS_PATH).lower():
        return True
    if _str_prop(device, PKEY_ADAPTER_NAME).lower() == "vb-audio virtual cable":
        return True
    # Last-resort fallback when driver properties are unavailable.
    if not (
        _str_prop(device, PKEY_MATCHING_DEVICE_ID)
        or _str_prop(device, PKEY_INF_SECTION)
        or _str_prop(device, PKEY_KS_PATH)
        or _str_prop(device, PKEY_ADAPTER_NAME)
    ):
        return bool(_VBCABLE_NAME_RE.search(getattr(device, "FriendlyName", "") or ""))
    return False


def _active_endpoints():
    renders = AudioUtilities.GetAllDevices(
        EDataFlow.eRender.value, DEVICE_STATE.ACTIVE.value
    )
    captures = AudioUtilities.GetAllDevices(
        EDataFlow.eCapture.value, DEVICE_STATE.ACTIVE.value
    )
    return renders, captures


def _parent_id(device):
    return _str_prop(device, PKEY_PARENT_PNP).lower()


def _render_rank(device, capture_parents):
    parent = _parent_id(device)
    paired = bool(parent and parent in capture_parents)
    nodetype = _str_prop(device, PKEY_KS_NODETYPE).upper()
    is_speaker = nodetype == KSNODETYPE_SPEAKER or _prop(device, PKEY_FORM_FACTOR) == 1
    desc = _str_prop(device, PKEY_DEVICE_DESC)
    name = getattr(device, "FriendlyName", "") or ""
    not_16ch = not (_CH16_RE.search(desc) or _CH16_RE.search(name))
    default_name = "cable input" in desc.lower() or "cable input" in name.lower()
    return (paired, is_speaker, not_16ch, default_name)


def _capture_rank(device, render_parents):
    parent = _parent_id(device)
    paired = bool(parent and parent in render_parents)
    desc = _str_prop(device, PKEY_DEVICE_DESC)
    name = getattr(device, "FriendlyName", "") or ""
    default_name = "cable output" in desc.lower() or "cable output" in name.lower()
    return (paired, default_name)


def select_endpoints(renders, captures):
    """Pick the best active (render, capture) pair for VB-Audio Virtual Cable."""
    vb_renders = [d for d in renders if is_vbcable(d)]
    vb_captures = [d for d in captures if is_vbcable(d)]
    render_parents = {p for d in vb_renders if (p := _parent_id(d))}
    capture_parents = {p for d in vb_captures if (p := _parent_id(d))}
    shared_parents = sorted(render_parents & capture_parents)
    if shared_parents:
        pairs = []
        for parent in shared_parents:
            r = max(
                (d for d in vb_renders if _parent_id(d) == parent),
                key=lambda d: _render_rank(d, capture_parents),
            )
            c = max(
                (d for d in vb_captures if _parent_id(d) == parent),
                key=lambda d: _capture_rank(d, render_parents),
            )
            pairs.append(
                (
                    (
                        _render_rank(r, capture_parents),
                        _capture_rank(c, render_parents),
                        parent,
                    ),
                    r,
                    c,
                )
            )
        _, render, capture = max(pairs, key=lambda item: item[0])
        return render, capture
    render = (
        max(vb_renders, key=lambda d: _render_rank(d, capture_parents))
        if vb_renders
        else None
    )
    capture = (
        max(vb_captures, key=lambda d: _capture_rank(d, render_parents))
        if vb_captures
        else None
    )
    return render, capture


def capture_endpoint():
    """Return the active VB-CABLE capture CoreAudio device."""
    _, capture = select_endpoints(*_active_endpoints())
    if capture is None:
        raise LookupError("未找到可用的 VB-CABLE 录音设备 (CABLE Output)")
    return capture


def render_endpoint():
    """Return the active VB-CABLE render CoreAudio device."""
    render, _ = select_endpoints(*_active_endpoints())
    if render is None:
        raise LookupError("未找到可用的 VB-CABLE 播放设备 (CABLE Input)")
    return render


def _wasapi_candidates(sd, direction):
    channel_key = (
        "max_output_channels" if direction == "render" else "max_input_channels"
    )
    return [
        d
        for d in sd.query_devices()
        if sd.query_hostapis(d["hostapi"])["name"] == "Windows WASAPI"
        and d.get(channel_key, 0) > 0
    ]


def wasapi_device(sd, direction):
    """Resolve the active VB-CABLE WASAPI device dict for sounddevice."""
    if direction not in ("render", "capture"):
        raise ValueError(f"Unsupported direction: {direction}")
    candidates = _wasapi_candidates(sd, direction)
    try:
        target = render_endpoint() if direction == "render" else capture_endpoint()
    except (LookupError, OSError):
        target = None
    if target is not None and target.FriendlyName:
        for d in candidates:
            if d["name"] == target.FriendlyName:
                return d

    # Fallback when CoreAudio lookup is unavailable (e.g. non-standard driver store).
    named = [d for d in candidates if _VBCABLE_NAME_RE.search(d["name"])]
    if named:
        if direction == "render":
            named.sort(
                key=lambda d: (
                    not bool(_CH16_RE.search(d["name"])),
                    "cable input" in d["name"].lower(),
                ),
                reverse=True,
            )
        else:
            named.sort(
                key=lambda d: "cable output" in d["name"].lower(),
                reverse=True,
            )
        return named[0]
    raise LookupError(f"未找到可用的 VB-CABLE WASAPI {direction} 设备")
