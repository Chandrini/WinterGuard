# Scientific sources and notice register — public redistribution not cleared

This is an attribution and decision record, not a license, legal opinion or release approval. The local integration retains the source constants, numerical ranges and benchmark rows unchanged. Do not infer sublicensing rights from public access, mathematical reproducibility or earlier GitHub publication. No overall license was added. Resolve the following with the project owner and a qualified rights reviewer before publishing.

## GRI-Mech 3.0 — July 1999 thermodynamic data

[GRI-Mech](http://combustion.berkeley.edu/gri-mech/overview.html) · [thermo30.dat](http://combustion.berkeley.edu/gri-mech/version30/files30/thermo30.dat) · [source notice](http://combustion.berkeley.edu/gri-mech/version30/files30/readme30.dat).

[Gas properties](../physics/gas/properties.py#L47) `_NASA7_LOW` uses the first five low-range NASA-7 heat-capacity coefficients for methane, carbon dioxide, oxygen, nitrogen and water vapour. The recorded ranges are 200–1000 K except nitrogen, 300–1000 K; the lower nitrogen approximation is a separate model. Argon is not a copied coefficient set. Preserve the GRI-Mech name, release, authorship, sponsorship, data link, published ranges and originating notice. The overview's use/citation guidance is not treated as project-specific permission to republish or relicense these data. Confirm conditions for these particular subsets. Source notice (line wrapping normalized):

> LEGAL NOTICE These files, both the ones intended for use
> as computer input as well as those comprising documentation,
> were prepared by Stanford University, SRI International,
> The University of California, Berkeley, and The University of
> Texas at Austin as a result of research sponsored by the
> Gas Research Institute (GRI).
> Neither GRI, members of GRI, nor any person acting on behalf of
> either:
> a. Makes any warranty or representation, express or implied,
> with respect to the accuracy, completeness, or usefulness
> of the information contained in these files, or that the use
> of any data, method, or process disclosed in these files
> may not infringe privately owned rights; or
> b. Assumes any liability with respect to the use of, or for
> damages resulting from the use of, any information,
> data, method or process disclosed in these files.

## NIST Chemistry WebBook, Standard Reference Database 69

[DOI 10.18434/T4D303](https://doi.org/10.18434/T4D303) · [Thermophysical Properties of Fluid Systems](https://webbook.nist.gov/chemistry/fluid/) — Eric W. Lemmon, Ian H. Bell, Marcia L. Huber and Mark O. McLinden. Cite the database, contributors, property source, species, units, conditions and confirmed retrieval date/edition. Exact original export date and release are unverified; do not guess.

[Gas transport models](../physics/gas/properties.py#L36) use Sutherland parameters checked against WebBook values and conductivity fits. The [physics regression table](../tests/test_phase2_remediation_physics.py#L49) contains one-bar isobars for nitrogen, methane, carbon dioxide, oxygen and argon with temperature in K, dynamic viscosity in µPa·s, conductivity in W/(m·K), and heat capacity in J/(mol·K). Distinguish raw rows from fitted coefficients. Water transport is not independently verified by those rows. The archived analytical review did not reverify argon.

**HOLD:** [NIST SRD policy](https://www.nist.gov/srd/public-law) specifically requires prior permission for reproduction. Obtain and record applicable written clearance or other reviewed lawful basis for the excerpts; separately assess rights in the fits. Do not apply general US government public-domain assumptions. [NIST notice guidance](https://www.nist.gov/open/license) gives this **template**, not a completed notice or permission:

> NIST Standard Reference Data (SRD); ©Copyright [©YEAR] by the U.S. Secretary of Commerce on behalf of the United States of America. All rights reserved.

Use the actual approved year and any required text from the source/permission before release. Neither a notice nor a citation substitutes for clearance.

## Air-property comparisons and other methods

[Air-property function](../physics/thermal/model.py) `_dry_air_properties` references Incropera et al., *Fundamentals of Heat and Mass Transfer*, Table A.4. [Regression rows](../tests/test_phase2_remediation_physics.py#L290) compare dry-air kinematic viscosity (m²/s), conductivity (W/(m·K)) and Prandtl number at 200, 250, 300 and 350 K, one atmosphere. The earlier analytical review (retained locally) identifies a University of Waterloo ME 353 secondary reference (Yovanovich), citing Incropera & DeWitt, fourth edition, 1996. Primary edition, page, table numbering and reproduction rights are not confirmed. **HOLD** the excerpt for publisher/rights-holder review (including Wiley); retain author, title, verified edition, table, units, copyright and any authorized credit line. Do not claim permission or endorsement.

Preserve separate method citations to Sutherland and White, *Viscous Fluid Flow*, and the [Buck humidity model](../physics/condensate/model.py). The earlier review distinguishes Buck's 1981 paper from the 1996 coefficients; the primary CR-1A manual was not verified. Equations, reference rows and verbatim source text are different review items.

## Release decisions outstanding

- Establish ownership/contributor authority and project licensing intent. Team labels and commit authors are not grants. Retain the actual permissions, conditions, notice text and human decisions outside the public payload.
- Check the [Hansville source list](../data%20reference/data-sources.md), extracts and operational examples separately for site privacy and redistribution. Prior inclusion does not settle reuse. No field validation or site endorsement is implied.
- Do not stage the entire tree. Exclude private evidence, logs and workstation references. If a substitute is required, obtain separate authorization and requalify scientific equivalence and all tests; no such substitution was performed.
