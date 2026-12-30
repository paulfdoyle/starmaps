# Galaxy velocities and transparent regions

In Galaxy view, enable **Accuracy & estimates**. **Data → Scientific motion
overlay** contains the two motion layers, the legend and direct destinations for
**Virgo flows** and **Great Attractor flows**. The legend also offers these
destinations. Close the legend to reduce screen clutter; reopen it from Data.
Turn Accuracy & estimates off to return to the natural-colour presentation.

**Display → Transparent region bubbles** controls actual translucent spherical
surfaces. They remain visible when the educational Guide window is closed. Their
centres reuse the existing navigation bookmarks; their sizes are illustrative
orientation scopes, **not measured group boundaries, memberships, virial radii or
flow basins**. The Home scope is 85 kpc around the Milky Way centre; the Local
Group scope is 1.15 Mpc around its existing bookmark. Other guide radii are a
quarter of their bookmark camera scales. No catalogue position is moved and no
galaxy is classified by being inside a bubble.

## Measurements versus reconstruction

**Rings: HECATE heliocentric radial velocities.** The additive cache retains
204,733 original `V` values and quoted `E_V` errors, keyed by PGC. Negative means
approaching the Sun along the line of sight; positive means receding. Blue/orange
rings require the quoted interval to exclude zero. Grey `±` means that interval
crosses zero; grey `?` means an error is unavailable. The quoted interval is not a
guarantee of significance or a statement about total systematic error. Zero
catalogue values remain unresolved. No transverse velocity is invented.

The renderer attaches up to 256 rings to exact PGC links in the current resolved
metadata and named-galaxy list, at their **adopted current map positions**. It does
not load an extra HECATE position cloud, multiply galaxy counts, or silently
replace a NED/GLADE distance with the HECATE distance. Distant and unlinked map
entries need not have rings. Hover a ring for the measurement and quoted error;
a named focused galaxy also displays its measurement in the motion window.

**Mint arrows: Cosmicflows-4 grouped reconstructed peculiar velocity field.**
These are samples of the published CF4gp mean field, with average expansion
removed, in the CMB frame. They are model estimates constrained by velocity and
distance observations, **not direct full 3D measurements of individual galaxies**.
They are not future paths, accelerations or a guarantee of eventual convergence.
A galaxy may recede heliocentrically while its peculiar motion points toward an
overdensity. Signs across the two reference frames cannot be compared directly.

The published scalar uncertainty cube is carried alongside every sampled
vector. Hover an arrow for its speed, ICRS vector and scalar HMC standard
deviation. That scalar is not treated as a speed error, component covariance or
directional confidence cone. It does not include every calibration/modelling
systematic. We neither invent covariance nor replace the cube with a fixed
dispersion.

## Coordinates and resolution

The native velocity FITS is `(3,64,64,64)`, with component and spatial order
`SGZ,SGY,SGX`; the matching scalar error FITS is `(64,64,64)`. The author project's
instructions multiply **both velocities and errors by 52**. The FITS headers
contain no WCS. External registration is explicitly recorded: the pinned
research notebook uses index 32 at the observer, a box of 1000 Mpc/h, spacing
1000/64 Mpc/h and component 2=X, 1=Y, 0=Z. Its later constant-error substitution
and orbit/infall approximations are not used.

We choose `h=0.745` from the grouped reconstruction's reported best-fit Hubble
constant. Thus the grid spacing displayed here is **20.97 Mpc**. This resolution
shows broad regional motion; it **does not resolve Virgo core infall**, satellite
motions, or the Local Group's internal dynamics. Astropy rotates positions and
velocity vectors together from supergalactic Cartesian coordinates into ICRS;
no line-of-sight recession is substituted for a 3D vector. Source-map native
distances and the reconstruction are contextual low-redshift alignments, not a
single precision common-comoving-distance solution.

The raw full 64³ products are preserved. The runtime derivative keeps 7,123 native
nodes within 250 Mpc of the observer. Rendering selects nodes within 60% of the
current view width from the focus, capped at 192 arrows with screen spacing.
There is no sub-grid interpolation, synthetic attractor-directed field or
trajectory integration. The arrow scale is explicit: 1000 km/s is drawn with a
map-space length of 6% of the current view width; this is a glyph convention,
**not a travelled distance or elapsed time**. Perspective foreshortening applies.

The ordinary depth slice applies to node centres. A thin slab can fall between
grid planes and show no vectors. The dedicated flow destinations explicitly
show all depths and a wider context; Back restores the previous navigation state.
The legend explains the difference between the map depth and flow context.

## Sources and reproducibility

- [HECATE column definitions](https://hecate.ia.forth.gr/catalog.php): `V`/`E_V`
  are heliocentric velocities/errors. `V_VIR` is already Virgo-infall corrected
  and is deliberately **not** used for the measured rings.
- [Courtois et al. 2023, A&A 670 L15](https://doi.org/10.1051/0004-6361/202245331):
  the grouped CF4 mean field and matching uncertainty release.
- [Author project download instructions](https://projets.ip2i.in2p3.fr/cosmicflows/):
  storage conventions, velocity/error scaling, and grouped-product identity.
- [Pinned research mirror and registration notebook](https://github.com/Leolardo/Laniakea_Backreaction_nb/tree/c9351d81ea224abec0e75ad4ce03d6a0ed6722b0):
  acquired because the publisher host refused/timed out during this session.
  Source SHA256s and Git blob identities are retained; they are reproducibility
  checks, **not publisher-provided checksums or independent validation**.

`datasets/galaxy-velocities/raw/` holds the new immutable FITS copies and download
receipt. `manifest.json` records sources, transformations, mirror limitations,
counts, error semantics and derivative checksum. `overlay.json.gz` is a 2.1 MB
compressed derivative, loaded only when the scientific motion layer is needed,
on a background thread. Resident vectors/measurements occupy about 8.5 MiB and
participate in the existing cache accounting/release path. No frame scans a raw
CSV/FITS or downloads data. Missing/corrupt caches report an error and offer Retry.

Regenerate without changing source files:

```sh
.venv/bin/python scripts/prepare_galaxy_velocities.py
# Add --download only to retrieve missing pinned CF4gp inputs.
```

Verification is under `datasets/performance/galaxy-motion/`: original inventory
hashes, a 24-stage actual-catalogue Metal walkthrough, snapshots of native field
arrows at Virgo/Great Attractor and after rotation, Local Group radial markers,
and bubble/motion-off comparisons. Tests assert bounded glyph counts, hidden
scientific glyphs in the natural view, preserved camera/source/scene on bubble
toggles, exact source counts and known approaching/receding examples.
