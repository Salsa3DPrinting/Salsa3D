# 3D soldier viewer for the shop

- `sections/soldier-viewer.liquid`: Shopify section. On a product page it follows the variant picker (Gender, Skin tone)
  and changes it, starts with the item the product comes with, and links to the matching product with the other item
  (`<handle>` and `<handle>-with-candy-cane`).
- `assets/soldier-viewer.js`: everything else in one file (three.js, the model, the controls). Generated, don't edit.
- `viewer/viewer.js`: source of the `<soldier-viewer>` element. `preview/index.html`: stand-alone page.

## Personalized writing

Shoppers can change the front, top and back lines of the base. Changed text goes on the cart line and the order as
"Base front", "Base top" and "Base back". To make the print file for an order (`(no writing)` on the order = `""`):

    python -m cad.soldier_figure --front "SMITH FAMILY" --top "2026" --back ""

The page draws the letters from the same outlines, spacing and limits (`TEXTS`, `MIN_FIT` in `cad/soldier_figure.py`).
The section's settings hold the standard text and can turn the fields off. If the standard text there differs from
`TEXTS`, pass all three lines when printing.

## Rebuild and install

Rebuild after changing the model or the viewer:

    python -m cad.soldier_viewer
    cd shopify/viewer && npm install && npm run build

Install by hand: in Shopify admin, Online Store > Themes > Edit code, add both files under the same folders, then in the
theme editor add the "3D soldier viewer" section to a product template used only by the soldiers.
