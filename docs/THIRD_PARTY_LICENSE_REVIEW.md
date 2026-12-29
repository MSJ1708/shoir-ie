# Third-Party Software and Asset Licence Review

**Assessment date:** October 21, 2026  
**Status:** **Incomplete — do not describe the software supply chain as fully cleared.**

Shoir-IE's root LICENSE states that the repository's own code is proprietary and reserves rights to the named copyright holder. That notice does **not** replace, override or satisfy licence obligations for separately licensed code, transitive dependencies, bundled assets, icons, fonts, datasets, screenshots or other third-party materials.

## Direct packages declared in requirements.txt

The current declaration includes:

- streamlit
- pulp[cbc]==3.3.2
- folium
- streamlit-folium
- pandas
- numpy
- plotly
- Pillow
- scipy
- openpyxl
- xlsxwriter
- reportlab
- python-pptx
- scikit-learn
- requests
- kaleido>=1.0.0
- playwright
- pytest>=9.0.3,<10
- psycopg2-binary>=2.9,<3
- paho-mqtt>=2,<3
- duckdb>=1.0,<2
- xlrd>=2.0.1,<3

This is a source-level list of direct requirements, not a complete licence audit. Transitive dependencies, optional extras, solver binaries, JavaScript/TypeScript imports, fonts, images and other assets need to be inventoried separately. Their exact resolved versions can differ between environments.

## Required before a paid production launch

1. Resolve and pin the installed Python and JavaScript/TypeScript dependency graph for the deployed build.
2. Generate an SPDX or CycloneDX Software Bill of Materials (SBOM) and machine-readable licence report from that exact build.
3. Review each direct and transitive package licence for distribution, hosted use, modification, attribution, source-disclosure and notice obligations.
4. Preserve third-party licence/copyright notices wherever required. Review the solver/runtime components pulled by optional dependencies such as pulp[cbc].
5. Build an asset inventory for app icons, fonts, logos, images, illustrations, charts, datasets, documentation, sample workbooks and copied or generated content. Record source, ownership, licence and permission evidence.
6. Verify that AI outputs, user uploads or externally sourced material used in examples, benchmark reports or marketing collateral are not represented as owned third-party content without appropriate rights.
7. Scan repository history and current files for copied proprietary material, accidentally committed secrets and assets with unclear provenance; remove or rotate any exposed secrets as required.
8. Keep a notice bundle and SBOM with each release, and repeat this review after material dependency or asset changes.

## Copyright and branding

The Saudi Authority for Intellectual Property (SAIP) provides an optional registration service for computer software and applications. Registration may help document authorship, but it does not cure copied code or third-party licence violations. Keep dated source/version records, contribution or contractor assignments and proof of asset permissions. Check the Shoir-IE name, logo and relevant marks for conflicts before broad commercial use.

Official reference: [SAIP software and application copyright registration](https://www.saip.gov.sa/en/services/copyrights/copyr1).

## Check of 2026-12-29: the SBOM against the installed packages, and streamlit-folium

Checked at commit 462b2a53 in the virtual environment that the tests use. This does not clear the supply chain; it covers the tested set only, and the live app installs the unpinned `requirements.txt` (ARC-09).

- **SBOM against packages.** `docs/enterprise/SBOM.cdx.json` lists 71 components. `requirements.txt` and `requirements-tested.txt` together name 71 packages. None is missing from the SBOM, and none has a version that differs between the SBOM and the installed package.
- **Licences in the SBOM.** 70 of the 71 components carry a licence from the installed package's metadata. One does not: `streamlit-folium` 0.29.0. `scripts/build_sbom.py` takes licences only from installed metadata, so the SBOM stays empty for it on purpose.
- **streamlit-folium, three sources.** (1) The installed package states no licence: no `License`, no `License-Expression`, no licence classifier, and no licence file of its own (the only licence text in it covers bundled JavaScript: `object-assign` and React, MIT notices). (2) PyPI's published metadata for 0.29.0 states none either. (3) The upstream repository's `LICENSE` at tag `v0.29.0`, read from raw.githubusercontent.com on 2026-12-29, opens with "Copyright (c) 2020-2022 Randy Zwitch" and the standard MIT permission text. I read the first lines only. So the licence is known from the upstream repository file and not from package metadata.
- **Still open.** Counsel confirms the licence set (V11A-12.31). The rest of the list above, "Required before a paid production launch", is not done.
