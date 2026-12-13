# Living Room of Memories

A PICO Spatial SDK (Kotlin) app for the PICO Space Program "Build with AI" hackathon. You sit in a virtual living room. A loved one's avatar walks in, sits on the couch facing you and talks, with lip-sync.

## Current state (test scene, 2026-12-13)
- Full-space stage (`pico.spatial.stage.style = 3`). The room is lit with a prefiltered image-based lighting map, `ibl.ktx`, taken from PICO's WelcomeSpace sample (Apache-2.0).
- `room.glb` is a procedural living room made by `tools/blender/build_room.py`.
- `tia.glb` is the test avatar: a purchased, licensed asset that is **not committed** (see below).
  - It has 6 skeletal clips: walk, stand_idle, sit_down, sit_idle, sit_talk and stand_up.
  - It has 21 face blend shapes: ARKit blinks, smile, jaw and brows, plus 15 visemes.
- `LivingRoomDirector` runs the scene:
  1. Tia walks in from the hallway along a path in front of the couch.
  2. She turns to face the user, sits, and blinks.
  3. She says three test lines.
- Speech plays as PICO spatial audio from her mouth position (`ObjectAudioComponent`). Mouth shapes are driven by viseme cues plus a loudness envelope.

## Rebuilding assets
Blender 5.2 runs headless for all three Tia stages:

| Stage | Script | Input → output | What it does |
|---|---|---|---|
| 1 | `tia_stage1_prep.py` | raw .blend → `tia_stage1.blend` | Bakes the hair, trims the shape keys and simplifies the materials. |
| 2 | `tia_stage2_anim.py` | → `tia_stage2.blend` | Authors the clips on the original rig's controllers. |
| 3 | `tia_stage3_export.py` | → `tia.glb` | Builds a clean 157-bone deform skeleton, bakes the clips onto it and exports. |

Other asset tools:
- `build_room.py` makes `room.glb`.
- `tools/voice/make_lines.ps1` renders the test lines with Windows SAPI and records viseme timing.
- `tools/voice/build_lipsync.py` turns that timing into `voice/lipsync.json`. Then ffmpeg converts the WAVs to OGG.

## Notes learned on the PICO emulator (SDK 6.3.4)
- **Audio:** `AudioResource.load(..., LoadType.FROM_ASSETS)` needs the `asset://` prefix (`asset://voice/line1.ogg`). A bare relative path fails with "Illegal file type".
- **glTF materials:** the loader rejects `texCoord: -1`, which Blender writes for a textured material on a mesh without UVs.
- **Blend shapes:** add a `BlendShapeControllerComponent()` to each skinned mesh entity, then call `setBlendShapeWeights(List<Float>)`. The weights come back exactly as set.
- **Animation clip names:** `getAnimationResources()` on the skeleton root returns the glTF animation names.

## Licensed assets: do not commit
`app/src/main/assets/tia.glb` is gitignored. Copy it in from `V:\PICO\assets-src\tia\out\tia.glb` before building.
