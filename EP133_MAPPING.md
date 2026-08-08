# EP-133 Capability Mapping

**Generated file -- do not hand-edit.** Source of truth is `schema/ep133-capabilities.json`, produced by `scripts/generate_capability_schema.py`. Regenerate after changing that script.

Firmware of record: EP-133 OS 2.5.1 / EP-40 OS 2.5.1.

## Pad record fields

| Field | Byte offset | Type/Range | Semantics | Writable | Confidence |
|---|---|---|---|---|---|
| `validity_flag` | 0 | u8 | must be 0 -- any nonzero value silences the pad entirely | yes | verified |
| `sample_slot` | [1, 2] | u16LE [0, 999] | 1-999 assigned slot, 0 = unassigned. Riddim supertone pads store sym-1 for synth symbols | yes | verified |
| `midi_channel` | 3 | u8 [0, 15] | 0 = channel 1; N = channel N | yes | verified |
| `trim_start` | [4, 7] | u24-or-u32LE | width disputed (u24 vs u32) -- only 0 tested live | yes | observed |
| `trim_length` | [8, 11] | u32LE | audibly truncates playback, scaled by repitch rate | yes | verified |
| `sample_bpm` | [12, 15] | f32LE | with time-mode 1, playback rate = clockBPM / sampleBPM (follows external clock) | yes | verified |
| `amplitude` | 16 | u8 [0, 200] | dB-domain fader, ~0.5dB/unit below 100, soft +6dB ceiling above | yes | verified |
| `pitch` | 17 | i8 [-12, 12] | whole-semitone resample; stacks with event note-root | yes | verified |
| `pan` | 18 | i8 [-16, 16] | negative = left, constant-power law, +/-16 fully mutes the far channel | yes | verified |
| `attack` | 19 | u8 [0, 255] |  | yes | verified |
| `release` | 20 | u8 [0, 255] | 255 = play-through in every mode; <255 in one-shot decays from note-on; <255 in key/legato = release fade at note-off; 0 chokes to a ~20ms click | yes | verified |
| `time_stretch_mode` | 21 | u8 | modes 1 and 3 audio-verified; mode 2 inconclusive on musical content | yes | partial |
| `mute_group` | 22 | u8 | nonzero = member of the single shared choke group; the value itself is ignored (1 vs 200 choke each other); 0 never participates | yes | verified |
| `play_mode` | 23 | u8 |  | yes | verified |
| `root_note` | 24 | u8 | playback rate = 2^((event_note - root)/12) in every play mode including one-shot | yes | verified |
| `byte25_unknown` | 25 |  | audibly inert at 255; presumed padding | no | observed |
| `pitch_fraction` | 26 | i8 | 27-byte Sample-Tool form only; +50 measured approx +52 cents | yes | verified |

- **record_size**: {'native_bytes': 26, 'sample_tool_bytes': 27, 'riddim_bytes': 29}
- **voice_model**: pads are monophonic -- every same-pad retrigger chokes the previous voice (verified, audio-proven)

## Pattern note event fields

| Field | Byte offset | Type/Range | Semantics | Writable | Confidence |
|---|---|---|---|---|---|
| `position` | [0, 1] | u16LE | free-time micro-offsets are encoded here | yes | verified |
| `pad` | 2 | u8 | (pad_number - 1) * 8, zero-based; NOT the emitted MIDI pitch | yes | verified |
| `note` | 3 | u8 | musical pitch relative to pad root (byte 24 of the pad record) -- repitches the sample even in one-shot mode, and is the MIDI note emitted during playback. 0x3c (60) = unison | yes | verified |
| `velocity` | 4 | u8 [1, 127] | values >=128 emit velocity 1, not plain 8-bit; never encode silent hits as velocity 0 | yes | verified |
| `duration` | [5, 6] | u16LE | audible only in key/legato modes | yes | verified |
| `flag` | 7 | u8 | 0/2/4/6/8/255 audibly identical on isolated hits (playback-inert); write 0 for generated hits -- flag 255 caused a rapid retrigger flood over MIDI in testing | yes | partial |

- **header**: {'byte0': 'must be 0 (firmware-validated)', 'byte1': 'bars, 1-99', 'byte2': 'record count (notes + automation together)', 'byte3': 'unknown, not time signature'}
- **resolution_ppqn**: 96
- **pattern_length_bars_max**: 99

## Pattern automation record fields

| Field | Byte offset | Type/Range | Semantics | Writable | Confidence |
|---|---|---|---|---|---|
| `tick` | [0, 1] | u16LE | 6-tick sampling while the fader moves |  | verified |
| `record_type` | 2 | u8 |  |  | verified |
| `fader_parameter_index` | 3 | u8 [0, 11] | same index space as fader_parameters below |  | verified |
| `value` | [5, 6] | u16LE [0, 32767] | latching -- holds until the next record for that parameter; never scale to 0..65535 (err fader 93) |  | verified |

- **note**: interleaved among pattern note events, counted by the same header record count; separated from note events by pad-byte not being a multiple of 8 below 0x58

## Scenes member fields

| Field | Byte offset | Type/Range | Semantics | Writable | Confidence |
|---|---|---|---|---|---|
| `header` | [0, 6] |  | [0,0,0,0,0,4,4] observed; trailing 4/4 = default time signature, internals otherwise unknown |  | observed |
| `group_patterns` | chunk bytes 0-3, one per chunk (99 chunks) | u8 x4 | 1-based pattern index per group A-D, 0 = none. Scene 1 = the live/current arrangement | yes | verified |
| `time_signature` | chunk bytes 4-5 | u8 numerator, u8 denominator | per-scene, literal values (6/4 -> [6,4]); shared by all 4 groups in a scene. Unused chunks must keep [0,0,0,0,4,4] -- zeroing 4,4 triggers err scene 156 | yes | verified |
| `scene_count_cursor` | trailer byte 3 | u8 | scene count / visible scene count; external MIDI start plays this cursor scene |  | observed |

- **size_bytes**: 712
- **chunk_count**: 99
- **chunk_size_bytes**: 6

## Song fields

| Field | Byte offset | Type/Range | Semantics | Writable | Confidence |
|---|---|---|---|---|---|
| `song_list_length` | scenes-member trailer byte 11 | u8 |  |  | verified |
| `song_entries` | scenes-member trailer bytes 12+ | u8[] | one 1-based scene number per song position, e.g. [1,2,1] -- verified by decode, live song-order playback is not (see _playback_caveat) |  | verified |

- **playback_caveat**: song-order playback via external transport is UNVERIFIED -- after reload, external MIDI start/clock plays the last-counted scene (trailer byte 3) regardless of the song list; only on-device SONG-mode UI is confirmed to follow it
- **confidence_overall**: partial

## Fader parameters

| Index | Name | Label | Range | Confidence |
|---|---|---|---|---|
| 0 | `LVL` | Level | [0, 32767] | verified |
| 1 | `PTC` | Pitch | [0, 32767] | verified |
| 2 | `TIM` | Time | [0, 32767] | observed |
| 3 | `LPF` | Low-pass | [0, 32767] | verified |
| 4 | `HPF` | High-pass | [0, 32767] | verified |
| 5 | `FX` | FX send | [0, 32767] | verified |
| 6 | `ATK` | Attack | [0, 32767] | verified |
| 7 | `REL` | Release | [0, 32767] | verified |
| 8 | `PAN` | Pan | [0, 32767] | verified |
| 9 | `TUNE` | Tune | [0, 32767] | verified |
| 10 | `VEL` | Velocity | [0, 32767] | verified |
| 11 | `MOD` | Modulation | [0, 32767] | verified |

## FX types

| Type | Name | Knob X | Knob Y |
|---|---|---|---|
| 0 | `off` | - | - |
| 1 | `delay` | length | feedback |
| 2 | `reverb` | length | color |
| 3 | `distortion` | drive | color |
| 4 | `chorus` | modulation | feedback |
| 5 | `filter` | cutoff | resonance |
| 6 | `compressor` | drive | speed |
