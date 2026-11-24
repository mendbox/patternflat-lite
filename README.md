# PatternFlat Lite — free Blender add-on: 3D model to a real-size paper or EVA foam pattern (PDF)

Website: https://mendboxstudio.com/addons/patternflat · Full manual: https://mendboxstudio.com/docs/patternflat

[![Blender 4.2+](https://img.shields.io/badge/Blender-4.2%2B-orange)](https://github.com/mendbox/patternflat-lite/releases/latest)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/mendbox/patternflat-lite)](https://github.com/mendbox/patternflat-lite/releases/latest)

**Full version — darts, notches and edge labels, the strain colour map, SVG for cutting machines, multi-page A4/Letter tiling with an assembly overview page, Fabric and Cardboard presets, any number of pieces, plus everything in Lite → [Gumroad](https://mendbox.gumroad.com/l/patternflat) | [Etsy](https://www.etsy.com/listing/4623692261)**

PatternFlat Lite is a free, open-source Blender add-on that turns a 3D model into a flat pattern you can print at real size and cut out of paper, cardboard or EVA foam. Select a mesh, press **Generate pattern**: the add-on finds the seams by itself, unfolds the surface into flat pieces with low distortion, and writes a one-page A4 or US Letter PDF with the 50 mm and 2 in calibration squares. Made for cosplay masks, small armor parts, props and papercraft. For Blender 4.2 LTS, 4.5 LTS and 5.x.

Works on Windows, macOS and Linux.

[Download the latest release](https://github.com/mendbox/patternflat-lite/releases/latest) · [Trailer of the full version on YouTube](https://youtu.be/CRMbryLlH5Y) · [Short](https://youtube.com/shorts/DJsBwWCorCw)

![Blender unfold a 3D helmet into a flat foam pattern: automatic seams, pieces unfold flat](docs/media/patternflat-unfold-helmet.webp)
*Automatic seams, then every piece unfolds flat. (This clip is from the full version, which makes all 9 pieces of this helmet. Lite unfolds the same way, up to 3 pieces per model.)*

## What Lite does

| Step | What it does |
|---|---|
| **Check model** | Size in mm, faces, seams and problems of the selected mesh. Changes nothing. |
| **Automatic seams** | No seams on the mesh? PatternFlat Lite cuts it into pieces by itself for this run. Or press **Suggest seams** to mark them on the mesh as normal Blender seams you can edit. Your own seams are used as they are. |
| **Unfold to flat pieces** | Every piece is flattened with low stretch. The Result panel shows the strain of each piece in percent against the limit (3 % for foam). |
| **Real size** | Scene units are read, or type the size of the longest side in mm (**Target size**). Material thickness, seam allowance and hem are taken into account. |
| **One-page PDF** | A4 or US Letter, printed at 100 %, with the 50 mm and 2 in calibration squares and a 100 mm / 4 in ruler on the same page. |
| **Simplify copy** | Dense sculpts and AI meshes: one click makes a lighter copy with a Decimate modifier; your original stays as it is. |

## Lite vs Full

| Feature | Lite (free) | Full (paid) |
|---|:---:|:---:|
| Automatic seams, Suggest seams, your own seams | yes | yes |
| Unfold to flat pieces, strain per piece in the Result panel | yes | yes |
| Real size, thickness, seam allowance, hem | yes | yes |
| PDF at real size with calibration squares | one A4 / Letter page | any number of pages |
| Pieces per model | up to 3 | any number |
| **Darts and relief cuts** (curved pieces lie flat with less stretch) | no | yes |
| **Notches and edge labels** (A1 joins A1, matching marks along every seam) | no | yes |
| **Strain colour map** on the model and on the layout preview | no | yes |
| **SVG export** (Cricut, Silhouette, laser cutters, Inkscape) | no | yes |
| **Multi-page tiling** with overlap and join marks, **overview page** with numbered model views | no | yes |
| **Fabric and Cardboard presets** (Lite: Foam and your own values) | no | yes |
| Plotter sheet (one long page, 36 in roll) | no | yes |

Lite stays free and complete for everything marked "yes". Get the full version on [Gumroad](https://mendbox.gumroad.com/l/patternflat).

## Gallery (Lite features)

![Blender real-size foam pattern PDF: one A4 page with two mask pieces and 50 mm calibration squares](docs/media/patternflat-lite-a4-page.png)
*A real Lite export: a mask unfolded into 2 pieces on one A4 page, with the 50 mm and 2 in squares to check the print scale.*

![Blender wolf mask papercraft pattern: the mask is cut into pieces and unfolded flat](docs/media/patternflat-unfold-wolf-mask.webp)
*Unfold any mesh. (Full version clip: this wolf mask needs 14 pieces, more than the 3 of Lite. Raise the strain limit or use a simpler model to stay within 3.)*

![Blender shoulder armor EVA foam template: pauldron unfolded into flat pieces](docs/media/patternflat-unfold-shoulder-armor.webp)
*Armor parts such as a pauldron unfold into a few large pieces. (Full version clip.)*

## Gallery (Full version only)

These need the full version, they are not in Lite.

![Blender strain colour map of a foam pattern: blue compress, orange stretch, red over the limit](docs/media/patternflat-full-strain-map.jpg)
*Strain colour map on the model: white fits, blue compresses, orange stretches, red is over the limit and needs a seam or a dart.*

![Blender pattern sheet with notches, edge labels and a dart, printed at real size](docs/media/patternflat-full-sheet-notches-labels.png)
*Notches and edge labels (A1 to A1) on every seam, and darts where a curved piece would stretch.*

![Blender cosplay pattern overview page: model views with numbered pieces and the assembly index](docs/media/patternflat-full-overview-page.png)
*Overview page: front and side views with the numbered pieces, the sheet of every piece and the seam index. Big pieces are tiled over several A4 or Letter pages.*

## Install (Blender 4.2 and newer)

1. Download the zip from the [Releases](https://github.com/mendbox/patternflat-lite/releases/latest) page. **Do not unzip it.**
2. In Blender open **Edit > Preferences > Get Extensions**, click the small arrow menu at the top right and choose **Install from Disk**, then pick the zip.
3. In the 3D viewport select your model in Object Mode, press `N` and open the **PatternFlat Lite** tab.

PatternFlat Lite and the full PatternFlat can be enabled at the same time: they have their own tabs and settings.

## How to use

1. Save the .blend file (the PDF goes to a `patternflat_lite` folder next to it), or set an absolute folder under **Export**.
2. Select the model in Object Mode. Press `N`, open the **PatternFlat Lite** tab and press **Check model**.
3. **Model:** turn on **Target size** and type the longest side in mm if the scene units are not real millimetres.
4. **Material:** Foam (5 mm EVA, 3 % strain limit) or your own values: thickness, seam allowance, hem.
5. Press **Generate pattern**. The Result panel lists every piece with its strain.
6. **Page:** choose A4 or Letter, then press **Export PDF**. Print at 100 % ("Actual size"), measure the 50 mm square, cut on the black line.

If the model needs more than 3 pieces or more than one page, Lite says so and tells you what to change: a higher strain limit, a smaller Target size, or the full version.

## When to use it

- Cosplay masks, small armor plates, bracers, gauntlet parts and prop details made of EVA foam.
- Papercraft and cardboard models from a low-poly mesh.
- Checking how a 3D design unfolds before you buy foam.
- Learning pattern making: see how seams change the flat shape.

## FAQ

### How do I make a foam armor pattern from a 3D model in Blender?
Select the model, open the **PatternFlat Lite** tab and press **Generate pattern**. Seams are made automatically, every piece is unfolded, and **Export PDF** writes a real-size A4 or Letter page you print at 100 % and trace onto the foam.

### Is it a Pepakura alternative?
For simple models, yes: it unfolds a mesh into printable pieces inside Blender, with real size, material thickness and calibration squares. Lite prints one page of up to 3 pieces; the full version tiles any number of pieces over many pages and adds edge labels, notches and an assembly overview. Pepakura Designer is a trademark of Tama Software; PatternFlat is not affiliated.

### Why does Lite say the pattern needs more pieces?
At the 3 % foam strain limit a strongly curved model is cut into many pieces. Lite makes up to 3 per model. Raise the **Strain limit** (foam stretches a little, paper does not), set **Pieces wanted**, use a simpler model, or get the [full version](https://mendbox.gumroad.com/l/patternflat), which has no piece limit and adds darts.

### Why does Lite say the pattern needs more pages?
The pieces at real size do not fit one A4 or Letter page. Lite prints one page, and checks it at Generate and again at Export; make the model smaller with **Target size**, reduce the margin, gap, seam allowance or hem, or get the full version, which tiles big pieces over several pages with overlap and join marks.

### Can I export SVG for Cricut, Silhouette or a laser cutter?
Not in Lite. SVG export is in the full version: [Gumroad](https://mendbox.gumroad.com/l/patternflat).

### Does it work with Blender 5.x?
Yes. The test suite (56 checks: automatic seams on a mask, a flat plate measured at real size in the PDF, the piece and page limits at Generate and at Export, A4 and Letter PDF structure, calibration squares, panels, both add-ons enabled together, a file saved by the full version) passes on Blender 4.2.23, 4.5.14 and 5.2.2 on macOS; its first 45 checks were also run on Windows 11 (x86-64) and Linux (x86-64).

### Does it phone home or need extra libraries?
No. Pure Python with Blender's own modules, no internet access, no dependencies. The only link is the **Get the full version** button, which opens the product page in your browser when you click it.

## Limitations

- One A4 or US Letter page per export, up to 3 pieces per model.
- No darts, notches, edge labels, strain colours, SVG or overview page (full version).
- Generate time grows with mesh detail: use **Simplify copy** for dense sculpts and AI meshes.
- Tested on macOS, Windows 11 (x86-64) and Linux (x86-64).

## Development

`tests/run_all_versions.sh <output folder>` runs the assertion suite on Blender 4.2, 4.5 and 5.2 (adjust the paths in the script). `build.sh` builds and validates the extension zip. Bug reports and pull requests are welcome, please attach a small `.blend` that shows the problem.

## Credits

Models in the wolf and shoulder images: Wolf Mask (Free) by coolalext (<https://sketchfab.com/3d-models/wolf-maskfree-99d11417507f482095c0c047db1bf75d>) and Armor shoulder by senseimitz (<https://sketchfab.com/3d-models/armor-shoulder-cb5c336c7ae74edc996ab4b01b9843ed>), both CC BY 4.0 (<https://creativecommons.org/licenses/by/4.0/>), cleaned and scaled; patterns made by PatternFlat. Pepakura Designer is a trademark of Tama Software; PatternFlat is not affiliated.

## License

GPL-3.0-or-later, see [LICENSE](LICENSE). Support: support@mendboxstudio.com

---

**Get the full version: darts, notches, edge labels, strain map, SVG, multi-page tiling, overview page, any number of pieces → [Gumroad](https://mendbox.gumroad.com/l/patternflat) | [Etsy](https://www.etsy.com/listing/4623692261)**

*Keywords: Blender add-on, Blender extension, foam armor pattern, EVA foam template, cosplay pattern from 3D model, papercraft unfold, Pepakura alternative, mesh unfold, printable pattern PDF, real size pattern, A4 pattern, US Letter pattern, cardboard pattern, cosplay mask template.*
