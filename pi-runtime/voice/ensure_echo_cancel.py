"""Idempotently prepare a JV801P echo-cancel pair before local bot startup.

Routes PulseAudio's default source/sink through the AEC pair, otherwise the
bot's "pulse" capture and pacat playback bypass echo cancellation entirely and
the AEC module has no reference signal to cancel.

NOTE: PulseAudio 17.0 on this Pi rejects the WebRTC AEC3 `delay_agnostic` and
`extended_filter` aec_args (module fails to initialize). Do NOT add them; the
stock `analog_gain_control=0 digital_gain_control=0` args are the only supported
set here. See the echo-cancel module args with `pactl list modules`.
"""
import json
import subprocess

SOURCE_MASTER = "alsa_input.REPLACE_WITH_AUDIO_DEVICE_IDENTIFIER.mono-fallback"
SINK_MASTER = "alsa_output.REPLACE_WITH_AUDIO_DEVICE_IDENTIFIER.analog-stereo"
SOURCE = "voice_agent_aec_source"
SINK = "voice_agent_aec_sink"


def listing(kind):
    result = subprocess.run(["pactl", "--format=json", "list", kind], text=True,
                            capture_output=True, check=True)
    return json.loads(result.stdout)


def _route_defaults():
    """Point PulseAudio's default source/sink at the AEC pair so the bot's
    'pulse' capture and pacat playback actually pass through echo cancellation.

    Also raise the AEC source volume to 100%: the filter source defaults to
    ~33% (-28 dB), which attenuates the user's voice enough that ASR returns
    nothing (bc_no_transcript -> 'I didn't catch that'). The AEC already
    removes the echo; the extra -28 dB just starves the speech signal."""
    subprocess.run(["pactl", "set-default-sink", SINK], check=True)
    subprocess.run(["pactl", "set-default-source", SOURCE], check=True)
    subprocess.run(["pactl", "set-source-volume", SOURCE, "100%"], check=True)


def main():
    sources = {item["name"]: item for item in listing("sources")}
    sinks = {item["name"]: item for item in listing("sinks")}
    if SOURCE_MASTER not in sources or SINK_MASTER not in sinks:
        raise RuntimeError("JV801P source and sink must be available before starting the bot")
    expected = ["source_master=" + SOURCE_MASTER, "sink_master=" + SINK_MASTER,
                "source_name=" + SOURCE, "sink_name=" + SINK, "aec_method=webrtc"]
    if SOURCE in sources or SINK in sinks:
        matches = [item for item in listing("modules") if item["name"] == "module-echo-cancel"
                   and all(value in item.get("argument", "") for value in expected)]
        if len(matches) != 1 or SOURCE not in sources or SINK not in sinks:
            raise RuntimeError("Existing echo-cancel device names do not match the expected JV801P pair")
        # PulseAudio 17's module JSON omits its index; device records retain it.
        module = sources[SOURCE]["owner_module"]
        if sinks[SINK]["owner_module"] != module:
            raise RuntimeError("Echo-cancel source and sink must belong to the same filter module")
        print("JV801P echo-cancel pair ready, module", module)
        _route_defaults()
        return
    # Literal quotes are required inside this argument: pactl joins module
    # arguments before PulseAudio parses them. Disable automatic gain changes.
    module = subprocess.check_output(
        ["pactl", "load-module", "module-echo-cancel", *expected,
         "rate=48000", "channels=1",
         'aec_args="analog_gain_control=0 digital_gain_control=0"'], text=True).strip()
    if SOURCE not in {item["name"] for item in listing("sources")} or SINK not in {item["name"] for item in listing("sinks")}:
        raise RuntimeError("PulseAudio did not create both echo-cancel devices")
    print("Created JV801P echo-cancel pair, module", module)
    _route_defaults()


if __name__ == "__main__":
    main()
