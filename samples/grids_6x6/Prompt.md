Gemini Web Prompt — Universal Style Transfer (6x6 Grid)



Upload style\_reference.png + ONE grid\_XXX.png (or reply in your existing Gemini chat attaching the new style\_reference.png):



Apply the exact visual style, material finish, color palette, contrast, shading, and lighting direction of the attached style\_reference.png across all 36 glyphs in the 6x6 grid.



STRICT RULES:

1\. Keep the EXACT 6x6 grid layout, row/column positions, proportions, and recognizable silhouette of all 36 app icons.

2\. STYLE \& LIGHTING CONSISTENCY: Strictly inherit the exact light source direction, highlight and shadow placement, surface texture, and edge treatment directly from style\_reference.png — apply it uniformly across all 36 glyphs without inventing extra colors, materials, or lighting angles.

3\. Output as a true transparent-background RGBA PNG (NO black background, NO white background, NO gray fill, NO checkerboard — enclosed cutouts must also be transparent, never JPG).

4\. DO NOT draw any squircle, base plate, card, frame, grid lines, dividers, text labels, or wide outer glow/mist/drop shadows around the icons.

---

### Matching Base Plate (`icon_base_reference.png` -> `icon_pattern.png`)

To keep **unthemed fallback icons** on the exact same base plate as themed icons (e.g., water, glass, clay, or matte styles):
1. Also attach `icon_base_reference.png` (`512x512` RGBA, generated directly from `samples/icons_svg/bases/squircle.svg`) with your `style_reference.png` and restyle it into the **exact same material/lighting** with zero glyph inside (keep flush edge-to-edge transparency outside the silhouette).
2. Save the restyled plate as `themes/<slug>/icon_pattern.png` and reference it in both `slice_grid.py --plate themes/<slug>/icon_pattern.png` and `theme.json`'s `"iconPattern"`.





