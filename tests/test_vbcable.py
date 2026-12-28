from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import vbcable as vb


def _device(
    friendly_name,
    *,
    matching_id="",
    inf_section="",
    adapter_name="",
    parent="",
    ks_path="",
    form_factor=None,
    nodetype="",
    desc="",
):
    props = {}
    if matching_id:
        props[vb.PKEY_MATCHING_DEVICE_ID] = matching_id
    if inf_section:
        props[vb.PKEY_INF_SECTION] = inf_section
    if adapter_name:
        props[vb.PKEY_ADAPTER_NAME] = adapter_name
    if parent:
        props[vb.PKEY_PARENT_PNP] = parent
    if ks_path:
        props[vb.PKEY_KS_PATH] = ks_path
    if form_factor is not None:
        props[vb.PKEY_FORM_FACTOR] = form_factor
    if nodetype:
        props[vb.PKEY_KS_NODETYPE] = nodetype
    if desc:
        props[vb.PKEY_DEVICE_DESC] = desc
    return SimpleNamespace(FriendlyName=friendly_name, properties=props)


class VBCableDiscoveryTests(TestCase):
    def test_renamed_localized_and_numbered_endpoints(self):
        """Matches '扬声器 (2- VB-Audio Virtual Cable)' & 'CABLE Output (2- ...)'."""
        speaker = _device(
            "扬声器 (2- VB-Audio Virtual Cable)",
            matching_id="VBAudioVACWDM",
            inf_section="VBCableInst.NTamd64",
            adapter_name="VB-Audio Virtual Cable",
            parent="{1}.ROOT\\MEDIA\\0000",
            form_factor=1,
            nodetype=vb.KSNODETYPE_SPEAKER,
            desc="扬声器",
        )
        in_16ch = _device(
            "CABLE In 16 Ch (2- VB-Audio Virtual Cable)",
            matching_id="VBAudioVACWDM",
            inf_section="VBCableInst.NTamd64",
            adapter_name="VB-Audio Virtual Cable",
            parent="{1}.ROOT\\MEDIA\\0000",
            form_factor=2,
            nodetype="{DFF21FE3-F70F-11D0-B917-00A0C9223196}",
            desc="CABLE In 16 Ch",
        )
        other_render = _device(
            "LG HDR 4K (NVIDIA High Definition Audio)",
            matching_id="HDAUDIO\\FUNC_01&VEN_10DE&DEV_00A6",
            parent="{1}.HDAUDIO\\0001",
            form_factor=1,
        )
        capture = _device(
            "CABLE Output (2- VB-Audio Virtual Cable)",
            matching_id="VBAudioVACWDM",
            inf_section="VBCableInst.NTamd64",
            adapter_name="VB-Audio Virtual Cable",
            parent="{1}.ROOT\\MEDIA\\0000",
            form_factor=2,
            desc="CABLE Output",
        )

        render, cap = vb.select_endpoints([other_render, in_16ch, speaker], [capture])
        self.assertIs(render, speaker)
        self.assertIs(cap, capture)

    def test_user_custom_renamed_devices_still_match_by_hardware_id(self):
        """User manually renames both endpoints with no VB-Audio/CABLE text."""
        custom_in = _device(
            "遥控器播放通道",
            matching_id="VBAudioVACWDM",
            parent="{1}.ROOT\\MEDIA\\0000",
            form_factor=1,
            nodetype=vb.KSNODETYPE_SPEAKER,
            desc="遥控器播放通道",
        )
        custom_out = _device(
            "遥控器麦克风",
            matching_id="VBAudioVACWDM",
            parent="{1}.ROOT\\MEDIA\\0000",
            form_factor=2,
            desc="遥控器麦克风",
        )
        render, cap = vb.select_endpoints([custom_in], [custom_out])
        self.assertIs(render, custom_in)
        self.assertIs(cap, custom_out)

    def test_ignores_voicemeeter_and_vb_cable_a_b(self):
        """Must not pick Voicemeeter or VB-Cable A/B when VB-CABLE is absent."""
        vm = _device(
            "VoiceMeeter Input (VB-Audio VoiceMeeter VAIO)",
            matching_id="VBAudioVMVAIO",
            adapter_name="VB-Audio VoiceMeeter VAIO",
            parent="{1}.ROOT\\MEDIA\\0002",
            form_factor=1,
        )
        cable_a = _device(
            "CABLE-A Input (VB-Audio Cable A)",
            matching_id="VBAudioVACAWDM",
            adapter_name="VB-Audio Cable A",
            parent="{1}.ROOT\\MEDIA\\0003",
            form_factor=1,
        )
        render, cap = vb.select_endpoints([vm, cable_a], [vm, cable_a])
        self.assertIsNone(render)
        self.assertIsNone(cap)

    def test_falls_back_to_16ch_when_primary_speaker_endpoint_disabled(self):
        in_16ch = _device(
            "CABLE In 16 Ch (2- VB-Audio Virtual Cable)",
            matching_id="VBAudioVACWDM",
            parent="{1}.ROOT\\MEDIA\\0000",
            form_factor=2,
            desc="CABLE In 16 Ch",
        )
        capture = _device(
            "CABLE Output (2- VB-Audio Virtual Cable)",
            matching_id="VBAudioVACWDM",
            parent="{1}.ROOT\\MEDIA\\0000",
            form_factor=2,
            desc="CABLE Output",
        )
        render, cap = vb.select_endpoints([in_16ch], [capture])
        self.assertIs(render, in_16ch)
        self.assertIs(cap, capture)

    def test_pairs_render_and_capture_on_same_parent_pnp_instance(self):
        orphan_render = _device(
            "CABLE Input (VB-Audio Virtual Cable)",
            matching_id="VBAudioVACWDM",
            parent="{1}.ROOT\\MEDIA\\0001",
            form_factor=1,
            nodetype=vb.KSNODETYPE_SPEAKER,
            desc="CABLE Input",
        )
        paired_render = _device(
            "扬声器 (2- VB-Audio Virtual Cable)",
            matching_id="VBAudioVACWDM",
            parent="{1}.ROOT\\MEDIA\\0000",
            form_factor=1,
            nodetype=vb.KSNODETYPE_SPEAKER,
            desc="扬声器",
        )
        paired_capture = _device(
            "CABLE Output (2- VB-Audio Virtual Cable)",
            matching_id="VBAudioVACWDM",
            parent="{1}.ROOT\\MEDIA\\0000",
            form_factor=2,
            desc="CABLE Output",
        )
        render, cap = vb.select_endpoints(
            [orphan_render, paired_render], [paired_capture]
        )
        self.assertIs(render, paired_render)
        self.assertIs(cap, paired_capture)

    def test_wasapi_device_maps_coreaudio_friendly_name_and_fallback(self):
        devices = [
            dict(
                index=1,
                hostapi=0,
                name="扬声器 (2- VB-Audio Virtual Cable)",
                max_input_channels=0,
                max_output_channels=2,
            ),
            dict(
                index=2,
                hostapi=1,
                name="CABLE In 16 Ch (2- VB-Audio Virtual Cable)",
                max_input_channels=0,
                max_output_channels=2,
            ),
            dict(
                index=3,
                hostapi=1,
                name="遥控器播放通道",
                max_input_channels=0,
                max_output_channels=2,
            ),
            dict(
                index=4,
                hostapi=1,
                name="CABLE Output (2- VB-Audio Virtual Cable)",
                max_input_channels=2,
                max_output_channels=0,
            ),
        ]
        hostapis = [{"name": "MME"}, {"name": "Windows WASAPI"}]
        fake_sd = SimpleNamespace(
            query_devices=lambda: devices,
            query_hostapis=lambda i: hostapis[i],
        )

        # CoreAudio finds user-renamed render device -> exact WASAPI match.
        with patch.object(
            vb, "render_endpoint", return_value=_device("遥控器播放通道")
        ):
            self.assertEqual(vb.wasapi_device(fake_sd, "render")["index"], 3)

        # CoreAudio unavailable -> regex fallback still skips MME and finds WASAPI.
        with patch.object(vb, "capture_endpoint", side_effect=LookupError("none")):
            self.assertEqual(vb.wasapi_device(fake_sd, "capture")["index"], 4)

        # No matching devices raises LookupError.
        empty_sd = SimpleNamespace(
            query_devices=lambda: [],
            query_hostapis=lambda i: hostapis[i],
        )
        with (
            patch.object(vb, "render_endpoint", side_effect=LookupError("none")),
            self.assertRaises(LookupError),
        ):
            vb.wasapi_device(empty_sd, "render")
