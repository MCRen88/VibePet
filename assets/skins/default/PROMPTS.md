# VibePet Default Skin ("Midnight Rebel") — Production Plan & Prompt Pack

Target: transparent always-on-top desktop companion avatar (`VibePet/assets/skins/default`, 9:16, 720x1280 canonical green screen, 24 fps, silent).

## Character Invariants (anchor to reference keyframes in every prompt)

- **Identity:** Adult anime woman in her early 20s, high-end theatrical anime movie illustration style with crisp dark lineart, rich volumetric body shadows, and cool cyan-white cinematic rim light.
- **Hair & Face:** Glossy jet-black layered long hair with subtle crimson inner strands and wispy bangs; striking amber-gold eyes; confident slight smirk/smile.
- **Outfit (ZERO green anywhere):** Cropped matte-black leather biker jacket with silver zippers worn open over a fitted cream-white rib-knit crop top; high-waisted asymmetric black pleated mini skirt with a slim silver waist chain; glossy black over-the-knee heeled boots.

## Technical Baseline (all green-screen keyframes & clips)

- **Background:** Perfectly flat, uniform solid chroma-key green (`#00FF00`) from edge to edge. No room, no floor, no cast shadow, no vignette, no gradient, no green spill on hair, jacket, skin, skirt, or boots.
- **Camera:** Locked-off tripod shot, 9:16 vertical framing, full body visible from head to boots with generous margin at top and bottom. Zero zoom, pan, tilt, dolly, shake, or cuts.
- **Audio:** Completely silent. No voice, dialogue, music, SFX, or ambient sound.
- **Chaining rule:** Every standing clip starts and ends on `stand_neutral_gs.png` (Start + End frames attached in Flow) unless it is a posture transition (`stand_to_back`).

---

## Core Pilot Clips (Flow / Veo, 9:16, 720p, 8s, 24fps)

### 1. `stand.idle` (Start=`stand_neutral_gs.png`, End=`stand_neutral_gs.png`)
```text
Animate the attached illustrated anime woman smoothly from the start frame back to the identical end frame on a flat solid chroma-key green screen (#00FF00). Keep her exact constant body proportions, face, jet-black layered hair with crimson inner strands, amber-gold eyes, cropped black leather biker jacket worn open over a cream-white rib-knit crop top, high-waisted asymmetric black pleated mini skirt with slim silver waist chain, glossy black over-the-knee heeled boots, and rich cinematic volumetric body shadows with subtle cool rim light.

ACTION (8 seconds): Subtle living idle. Gentle natural breathing, micro weight shift from one boot to the other, slow natural blink around 2.5s, brief curious glance slightly to the side then back to the viewer with a faint confident smile at 4-6s, soft natural sway of her long hair strands and pleated skirt hem. Smoothly returns to the exact neutral standing pose of the end frame.

TECHNICAL: Single continuous 24fps locked-off tripod shot, zero camera zoom, pan, tilt, or shake. Perfectly flat uniform #00FF00 chroma-key green screen, zero floor, zero cast shadow, zero green spill. AUDIO: completely silent.
```

### 2. `stand.wave` (Start=`stand_neutral_gs.png`, End=`stand_neutral_gs.png`)
```text
Animate the attached illustrated anime woman smoothly from the start frame back to the identical end frame on a flat solid chroma-key green screen (#00FF00). Keep her exact character design, jet-black and crimson hair, black leather biker jacket, cream crop top, asymmetric black pleated mini skirt with silver chain, glossy thigh-high boots, and cinematic volumetric shadows.

ACTION (8 seconds): 0-1s neutral stance. 1-5s she brightens with a warm playful smile, tilts her head slightly, raises her right hand near shoulder height and gives a relaxed, friendly wave to the viewer while her left hand rests lightly on her hip. 5-8s she lowers her hands smoothly, hair and jacket lapels settle, and she returns to the exact neutral standing pose of the end frame.

TECHNICAL: Single continuous 24fps locked-off tripod shot, zero camera movement. Perfectly flat uniform #00FF00 chroma-key green screen, zero floor, zero cast shadow, zero green spill. AUDIO: completely silent.
```

### 3. `stand.wind` (Start=`stand_neutral_gs.png`, End=`stand_neutral_gs.png`)
```text
Animate the attached illustrated anime woman smoothly from the start frame back to the identical end frame on a flat solid chroma-key green screen (#00FF00). Keep her exact character design, jet-black and crimson hair, black leather biker jacket, cream crop top, asymmetric black pleated mini skirt with silver chain, glossy thigh-high boots, and cinematic volumetric shadows.

ACTION (8 seconds): 0-1s she stands still. 1-4.5s a sudden crisp gust of wind sweeps across from the left, blowing her long jet-black and crimson hair, jacket lapels, and asymmetric pleated mini skirt lively to the right with dynamic anime fabric physics (modest dark undershorts beneath if skirt lifts slightly). 3.5-5.5s with a composed playful glance at the viewer, she calmly brushes a loose strand of hair back and steadies her fluttering skirt hem with one hand. 6-8s the wind dies down, hair and fabric settle smoothly, and she returns to the exact neutral standing pose of the end frame.

TECHNICAL: Single continuous 24fps locked-off tripod shot, zero camera movement. Perfectly flat uniform #00FF00 chroma-key green screen, zero floor, zero cast shadow, zero green spill, NO visible white wind lines, NO air streaks, NO particles. AUDIO: completely silent.
```

### 4. `stand.wink` (Start=`stand_neutral_gs.png`, End=`stand_neutral_gs.png`)
```text
Animate the attached illustrated anime woman smoothly from the start frame back to the identical end frame on a flat solid chroma-key green screen (#00FF00). Keep her exact character design, outfit, and cinematic volumetric shading.

ACTION (8 seconds): 0-1.5s neutral stance. 1.5-5.5s she leans slightly forward at the waist with a teasing confident smirk, rests one hand on her hip, raises her other hand to playfully tuck a lock of hair behind her ear, and gives a crisp charming wink at the viewer. 5.5-8s she straightens smoothly back into the exact neutral standing pose of the end frame.

TECHNICAL: Single continuous 24fps locked-off tripod shot, zero camera movement. Perfectly flat uniform #00FF00 chroma-key green screen, zero floor, zero cast shadow, zero green spill. AUDIO: completely silent.
```

### 5. `stand.think` (Start=`stand_neutral_gs.png`, End=`stand_neutral_gs.png`)
```text
Animate the attached illustrated anime woman smoothly from the start frame back to the identical end frame on a flat solid chroma-key green screen (#00FF00). Keep her exact character design, outfit, and cinematic volumetric shading.

ACTION (8 seconds): 0-1s neutral stance. 1-5.5s she crosses her left arm beneath her chest, raises her right hand to tap her chin thoughtfully while tilting her head and glancing upward in concentration, then gives a subtle knowing nod as an idea clicks. 5.5-8s she lowers her arms smoothly and returns to the exact neutral standing pose of the end frame.

TECHNICAL: Single continuous 24fps locked-off tripod shot, zero camera movement. Perfectly flat uniform #00FF00 chroma-key green screen, zero floor, zero cast shadow, zero green spill. AUDIO: completely silent.
```

### 6. `stand_to_back` (Start=`stand_neutral_gs.png`, End=`stand_back_gs.png`)
```text
Animate the attached illustrated anime woman smoothly from the front standing start frame to the 180-degree back standing end frame on a flat solid chroma-key green screen (#00FF00). Keep her exact constant body proportions, jet-black layered hair with crimson inner strands, cropped black leather biker jacket, asymmetric black pleated mini skirt, glossy black over-the-knee heeled boots, and cinematic volumetric shading.

ACTION (8 seconds): 0-1s front standing pose. 1-5.5s she pivots gracefully 180 degrees on her heels to face away from the viewer, her long hair and pleated skirt swinging naturally with the turn, briefly glancing back over her shoulder with a playful smirk around 4.5s before facing fully away. 5.5-8s she settles smoothly into the exact back standing pose of the end frame.

TECHNICAL: Single continuous 24fps locked-off tripod shot, zero camera movement. Perfectly flat uniform #00FF00 chroma-key green screen, zero floor, zero cast shadow, zero green spill. AUDIO: completely silent.
```

---

## Build Pipeline (after downloading MP4 clips to `source/`)

```bash
python3 -I tools/build_clips.py \
  --src assets/skins/default/source \
  --out assets/skins/default
python3 -I tools/check_seams.py --assets assets/skins/default
```
