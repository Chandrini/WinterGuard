# WinterGuard 2.3A — frozen asset manifest

19 December 2026 · Vector → Codex · `feature/vector-2.3a` · baseline `a088a64f284a65da2e632728351f830a7bb54987`

**Approval is visual only.** Nine static resources are staged for later integration. No application bindings, model state, physics or topology changes. See the [placement decision](vector-2.3a-four-well-placement.md) and [integration guide](vector-2.3a-integration.md).

## Equipment

Binary glTF 2.0, Y up, metres, identity transforms and local site pivot. Each has one node and one mesh. Opaque finish primitives use indexed triangles, POSITION, NORMAL and COLOR_0 with material metallic/roughness factors. No external buffers, images, animations, skins or cameras. Bounds include accessories; never rescale to the nominal equipment size or use these as engineering dimensions.

| Asset | Current targets | XYZ extent (m) | Triangles | Primitives |
|---|---|---:|---:|---:|
| [blower.glb](../../web/public/assets/vector-2.3a/blower.glb) | `blower` including chamber | 6.080 × 4.430 × 3.890 | 6,984 | 3 |
| [lp-01.glb](../../web/public/assets/vector-2.3a/lp-01.glb) | `lp-01` transfer pump | 5.870 × 2.390 × 2.050 | 3,868 | 3 |
| [ls-01.glb](../../web/public/assets/vector-2.3a/ls-01.glb) | `ls-01` sump | 4.300 × 2.350 × 1.870 | 816 | 2 |
| [lt-01.glb](../../web/public/assets/vector-2.3a/lt-01.glb) | `lt-01` tank | 4.180 × 4.865 × 4.253 | 4,688 | 3 |
| [trap-a.glb](../../web/public/assets/vector-2.3a/trap-a.glb) | `trap-a` | 0.660 × 1.450 × 0.660 | 488 | 3 |
| [well-a.glb](../../web/public/assets/vector-2.3a/well-a.glb) | `well-a`, `well-b` (one shared source) | 1.131 × 8.858 × 0.760 | 4,764 | 3 |

## Textures

All sRGB. Estimates assume RGBA8 storage and a full mip chain. File compression is not a GPU memory measurement.

| Map | Use | Pixels | Estimated MiB |
|---|---|---:|---:|
| [strata-cell.jpg](../../web/public/assets/vector-2.3a/strata-cell.jpg) | RGB cut-face colour; full-site variant | 3072 × 1024 | 16.00 |
| [windpack.jpg](../../web/public/assets/vector-2.3a/windpack.jpg) | RGB snow colour | 1536 × 1536 | 12.00 |
| [spruce-atlas.png](../../web/public/assets/vector-2.3a/spruce-atlas.png) | RGBA, four horizontal tiles | 1024 × 512 | 2.67 |

**Budget:** 2,943,743 bytes total; 21,608 unique equipment triangles. With two wells: 26,372 triangles across seven roots and up to 20 main-pass submissions for this equipment, replacing existing batches. Four wells would bring these to 35,900 triangles and 26 submissions before any new feeder or shadow passes, without instancing. Texture replacements: about 30.67 MiB combined; keeping originals and replacements resident may double this. Hardware profiling is outstanding.

## Integrity

Copies matched the source kit by SHA-256. Binary header/chunks, local transforms, finite geometry, valid index ranges, colour stream lengths, texture decode and dimensions checked offline. Paths resolve relative to the repository. Verify the binary assets against this table before integration.

| Runtime resource | Bytes | SHA-256 |
|---|---:|---|
| [blower.glb](../../web/public/assets/vector-2.3a/blower.glb) | 349,384 | `ca578aa8733aff79bd2e8687fb95418535532ae627a86d99630235bc30ab920d` |
| [lp-01.glb](../../web/public/assets/vector-2.3a/lp-01.glb) | 201,360 | `190826b1008dd2f2eddbdf6fde094032e9310a08442632c23f38310096db408c` |
| [ls-01.glb](../../web/public/assets/vector-2.3a/ls-01.glb) | 64,824 | `0bd4afa298156d84f16d36714524ee69918e127010bcd5e43488a35f75a0e076` |
| [lt-01.glb](../../web/public/assets/vector-2.3a/lt-01.glb) | 279,288 | `35b19c20dc7c83ad15d2164584e32bae223412fc570949a4a27855990d55957d` |
| [spruce-atlas.png](../../web/public/assets/vector-2.3a/spruce-atlas.png) | 442,376 | `d4ae32c3536d6015de3a9957435d7a0c1336b631c0c6c188e0dd3180aae813d2` |
| [strata-cell.jpg](../../web/public/assets/vector-2.3a/strata-cell.jpg) | 914,992 | `3255f1a5495fa6fd812ea29f7daf7b336c5ca817a9cb902b793397cb5509aa9c` |
| [trap-a.glb](../../web/public/assets/vector-2.3a/trap-a.glb) | 24,536 | `87be805b5534c6634a82b6a752ed4cfe7a089e86eb94cdbb5a78ec9304950410` |
| [well-a.glb](../../web/public/assets/vector-2.3a/well-a.glb) | 229,352 | `ad814ac2c7f20894ce7a21f632c21771f3170cb79846555b6d3ecf903cdf595b` |
| [windpack.jpg](../../web/public/assets/vector-2.3a/windpack.jpg) | 437,631 | `71b8a65af17aa72a09738449ed2b837bcd2f1b5cdf3b174c81027c4586f2f7c2` |

## Separate local handoff (not in Git or the web build)

Saved Blender 5.3.1 documents: Branch A, full two-well cell, four-well concept. Reference PNGs: two matched overview compositions and six equipment views. The approved image is the four-well composition; the two-well image is the integration control. These are illustrative Blender renders, not captures of simulated data. Request the ZIPs separately from the asset owner.

| Package | Members | Bytes | SHA-256 |
|---|---:|---:|---|
| `vector-2.3a-blender-sources.zip` | 3 | 18,180,021 | `429de63cc4299617eb2560aec26f63d60e9e257817315c876d06b5c167d31a2f` |
| `vector-2.3a-reference-renders.zip` | 8 | 18,167,509 | `f29de470bb2118caff3b6ce74992f8d9eb278dd1596ae50cea67df46d4b0f5ae` |

Project-specific geometry and procedural artwork based on the synthetic 2.2 scene. No third-party reference-image pixels or new runtime dependencies included. Existing project ownership applies; no separate licensing grant is implied.
