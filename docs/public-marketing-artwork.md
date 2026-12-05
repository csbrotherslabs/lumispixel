# MP7.4 — dimensional product artwork

The former thirteen flat product/hero SVGs are removed. The actively used
editorial contour SVG remains. Six WebP concept illustrations are shared by
the Products cards and mobile heroes; no separate hero binaries are required.

## Asset installation (required before MP7.4 visual acceptance)
The generated asset bundle contains six 512×512 WebP files in
`static/img/marketing/products/`. Extract the archive at the repository root,
then stage and commit all six files together. Until installed, the templates
use existing repository-owned photographic/illustrative assets so the branch
remains runnable. No production deployment is implied by the code commit.

In production, the preferred assets are selected from the collected static
manifest. Run collectstatic using the deployment settings after installation.
Check that every image on the Products page and mobile heroes loads the
new `img/marketing/products/*.webp` artwork, not a fallback.

The mockups are illustrative product concepts, not verified screenshots;
AI and marketplace release notices and the rest of the existing copy remain.
